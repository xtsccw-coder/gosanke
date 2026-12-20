"""成员适配器。原生 CLI 使用文件交付，代理可通过 HTTP 或隔离的工具进程交付回复。"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import magpie, transports
from .config import PROMPTS, apply_overrides, per_kind
from .registry import EFFORTS, ModelRegistry
from .protocol import _top_level_objects
from .winutil import (NamedMutex, authenticode, codex_store_paths, dpapi_secret, expand, open_shortcut,
                      port_open, run_process, usable_script)


_QUOTA = re.compile(r"usage[ _-]?limit|rate[ _-]?limit|quota|resource[ _-]?exhausted|too many requests|"
                    r"\b429\b|hit your limit|limit (?:reached|exceeded)|额度用完|超出配额|限流|请求过于频繁", re.I)
_RESUME = re.compile(r"\b(?:conversation|session|thread)\b.{0,60}\b(?:not found|expired|invalid|does not exist|404)\b|"
                     r"\bno\s+(?:(?:such|matching|valid|existing)\s+)?(?:conversation|session|thread)\b|"
                     r"\b(?:unknown|invalid|missing|failed to resume)\b.{0,25}\b(?:conversation|session|thread)\b|"
                     r"model provider.{0,40}(?:mismatch|does not match|different)|找不到.{0,10}会话|会话.{0,10}(?:失效|不存在)", re.I)


@dataclass
class CallSpec:
    key: str
    phase: str
    kind: str                 # deliberate / execute / review / assist
    prompt: str
    prompt_file: Path
    output_file: Path
    cwd: str
    add_dirs: list[str]
    title: str
    session_id: str | None
    log_dir: Path
    raw_prefix: str
    topic_dir: Path
    cancel_queue: threading.Event | None = None
    is_fix: bool = False
    task_kind: str = ""
    resolved_model: str = ""
    report_risk: Callable[[dict], None] | None = None

    @property
    def writable(self) -> bool:
        return self.phase == "execute" and self.task_kind == "write"


@dataclass
class CallResult:
    ok: bool
    text: str = ""
    session_id: str | None = None
    elapsed: float = 0.0
    error: str = ""
    usage: dict = field(default_factory=dict)
    raw_file: str = ""
    resume_failed: bool = False
    retryable: bool = True    # 额度用完这类错误重试也没用，别再去试探
    fresh_session: bool = False  # 实际执行了新开会话（非续接），避免调用方在缺少新 SID 时误继承旧会话


class Member:
    id = "member"

    def __init__(self, mid: str, cfg: dict):
        self.id = mid
        self.cfg = cfg
        self.display = cfg.get("display", mid)

    def setting(self, key: str, kind: str, default=None):
        return per_kind(self.cfg.get(key), kind, default)

    def timeout(self, kind: str) -> int:
        return int(self.setting("timeout_sec", kind, 1800))

    def check(self) -> tuple[bool, str]:
        return True, ""

    def call(self, spec: CallSpec) -> CallResult:  # pragma: no cover - 子类实现
        raise NotImplementedError

    def _save_raw(self, spec: CallSpec, cmd: list[str], r) -> str:
        f = spec.log_dir / f"{spec.raw_prefix}.raw.txt"
        try:
            shown = [c if len(c) < 400 else c[:200] + "…（提示正文略）" for c in cmd]
            f.write_text(
                f"命令：{json.dumps(shown, ensure_ascii=False)}\n工作目录：{spec.cwd}\n退出码：{r.returncode}"
                f"{'（超时被终止）' if r.timed_out else ''}\n用时：{r.elapsed:.0f}s\n\n"
                f"===== stdout =====\n{r.stdout}\n\n===== stderr =====\n{r.stderr[-20000:]}\n",
                encoding="utf-8")
        except OSError:
            pass
        return str(f)


# ---------------------------------------------------------------- Claude
def _reported_settings(data):
    """Keep only structured model identifiers and known effort levels, never arbitrary CLI text."""
    result = {}
    model = data.get("model")
    if isinstance(model, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,159}", model) and magpie._valid_id(model):
        result["reported_model"] = model
    level = data.get("effort") or data.get("reasoning_effort")
    if level and level in EFFORTS:
        result["reported_effort"] = level
    return result


class ClaudeMember(Member):
    """官方 claude -p。清掉继承来的会话变量，不加载用户级设置（用户级 CLAUDE.md、全局钩子）。"""

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
        tok_file = self.cfg.get("oauth_token_dpapi")
        if tok_file:
            tok = dpapi_secret(tok_file)
            if tok:
                env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
        return env

    def exe(self) -> str:
        """定位 claude 可执行文件：显式配置的现存路径 → PATH → ~/.local/bin/claude.exe → 显式原路径。"""
        configured = expand(self.cfg.get("exe") or "").strip()
        if configured and os.path.exists(configured):
            return configured
        found = shutil.which("claude") or shutil.which("claude.exe")
        if found:
            return found
        default_bin = expand("~/.local/bin/claude.exe")
        if os.path.exists(default_bin):
            return default_bin
        return configured or default_bin

    def check(self) -> tuple[bool, str]:
        exe = self.exe()
        if not os.path.exists(exe):
            return False, f"找不到 {exe}"
        try:
            r = run_process([exe, "auth", "status", "--text"], env=self.env(), timeout=60)
        except OSError as e:
            return False, f"启动失败（{exe}）：{e}"
        out = r.stdout + r.stderr
        m = re.search(r"Login method:\s*(.+)", out)
        ends = re.search(r"Sign-in ends:\s*(.+)", out)
        if r.returncode != 0 or not m:
            return False, "命令行 claude 没登录（在终端运行 claude 登录，或配置 oauth_token_dpapi）"
        return True, f"{m.group(1).strip()}" + (f"，登录到期：{ends.group(1).strip()}" if ends else "")

    def call(self, spec: CallSpec) -> CallResult:
        exe = self.exe()
        cmd = [exe, "-p", "--output-format", "json", "--dangerously-skip-permissions",
               "--setting-sources", self.cfg.get("setting_sources", "project,local"),
               "--append-system-prompt-file", str(PROMPTS / "system.md")]
        if not spec.writable:
            deny = "Write,Edit,MultiEdit,NotebookEdit"
            if self.cfg.get("readonly_no_shell"):
                deny += ",Bash"
            cmd += ["--disallowedTools", deny]
        model = self.setting("model", spec.kind)
        if model:
            cmd += ["--model", model]
        effort = self.setting("effort", spec.kind)
        if effort and effort != "none":
            cmd += ["--effort", effort]
        for d in spec.add_dirs:
            cmd += ["--add-dir", d]
        if spec.session_id:
            cmd += ["--resume", spec.session_id]
        r = run_process(cmd, cwd=spec.cwd, env=self.env(), input_text=spec.prompt, timeout=self.timeout(spec.kind))
        raw = self._save_raw(spec, cmd, r)
        if r.timed_out:
            return CallResult(False, elapsed=r.elapsed, error=f"超时（{self.timeout(spec.kind)}s）", raw_file=raw)
        env = None
        try:
            env = json.loads(r.stdout.strip())
        except json.JSONDecodeError:
            objs = _top_level_objects(r.stdout)
            env = objs[-1] if objs else None
        if not isinstance(env, dict):
            err = (r.stdout + "\n" + r.stderr).strip()[-600:]
            return CallResult(False, elapsed=r.elapsed, error=f"没有拿到 JSON 结果（退出码 {r.returncode}）：{err}",
                              raw_file=raw, retryable=not _QUOTA.search(err),
                              resume_failed=bool(spec.session_id and _RESUME.search(err)))
        usage = {k: env.get(k) for k in ("total_cost_usd", "num_turns", "duration_ms", "usage") if k in env}
        usage.update(_reported_settings(env))
        models = env.get("modelUsage")
        if "reported_model" not in usage and isinstance(models, dict) and len(models) == 1:
            usage.update(_reported_settings({"model": next(iter(models))}))
        text = str(env.get("result") or "")
        ok = (r.returncode == 0 and not env.get("is_error") and not str(env.get("subtype", "")).startswith("error")
              and (bool(text.strip()) or (spec.output_file.is_file() and spec.output_file.stat().st_size > 0)))
        err = "" if ok else (text.strip() or str(env.get("error") or r.stderr or env.get("subtype") or "Claude 空回复"))[:600]
        detail = f"{err} {env.get('error', '')} {env.get('subtype', '')} {r.stderr}"
        return CallResult(ok, text=text, session_id=env.get("session_id") or spec.session_id, elapsed=r.elapsed,
                          error=err, usage=usage, raw_file=raw, retryable=ok or not _QUOTA.search(detail),
                          resume_failed=bool(spec.session_id and not ok and _RESUME.search(detail)))


# ---------------------------------------------------------------- Codex
class CodexMember(Member):
    """支持两种适配器：默认 exec（直接调用官方 codex exec --json）；可选 script（调用自定义派活脚本与可选网关）。"""

    def __init__(self, mid: str, cfg: dict):
        super().__init__(mid, cfg)
        if cfg.get("disable_fast_mode") is False:
            logging.getLogger(__name__).warning('%s 忽略 disable_fast_mode=false，强制 service_tier="default"', mid)
        self._exe_cache: str | None = None
        self._last_find_error: str = ""
        self._session_sandbox: dict[str, str] = {}

    def remember_session_sandbox(self, sid: str, sandbox: str) -> None:
        if sid and sandbox and sandbox != "inherited":
            self._session_sandbox[sid] = sandbox

    def adapter(self) -> str:
        raw = str(self.cfg.get("adapter") or "").strip().lower()
        if raw:
            return raw
        return "script" if self.cfg.get("task_script") else "exec"

    def _uses_gateway(self) -> bool:
        via = str(self.cfg.get("via") or "direct").strip().lower()
        return bool(via and via != "direct")

    def find_exe(self, *, allow_shell=True) -> str:
        """定位 codex 可执行文件：显式配置的现存路径 → PATH → Store 版按版本降序检查候选。"""
        self._last_find_error = ""
        configured = expand(self.cfg.get("exe") or "").strip()
        if configured and os.path.isfile(configured):
            return configured
        if self._exe_cache and os.path.isfile(self._exe_cache):
            return self._exe_cache
        found = shutil.which("codex") or shutil.which("codex.exe")
        if found:
            self._exe_cache = found
            return found
        for candidate in codex_store_paths():
            if os.path.isfile(candidate):
                self._exe_cache = candidate
                return candidate
        if allow_shell and os.name == "nt":
            ps = ("Get-AppxPackage -Name 'OpenAI.Codex' | Sort-Object Version -Descending | "
                  "ForEach-Object { if ($_.InstallLocation) { Join-Path $_.InstallLocation 'app\\resources\\codex.exe' } }")
            try:
                r = run_process(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30)
            except OSError as e:
                self._last_find_error = f"Store 探测失败：{e}"
                return ""
            for line in (r.stdout or "").splitlines():
                cand = line.strip()
                if cand and os.path.isfile(cand):
                    self._exe_cache = cand
                    return cand
        return ""

    def gateway_url(self) -> str:
        conf = expand(self.cfg.get("gateway_conf", ""))
        if conf and os.path.exists(conf):
            try:
                u = json.loads(Path(conf).read_text(encoding="utf-8-sig")).get("url")
                if u:
                    return str(u).rstrip("/")
            except Exception:  # noqa: BLE001
                pass
        return str(self.cfg.get("gateway_default_url") or "").rstrip("/")

    def ensure_gateway(self) -> str:
        """走可选网关时先确认网关在跑；没开且配了快捷方式时拉起。返回说明文字。"""
        if not self._uses_gateway():
            return "直连"
        url = self.gateway_url()
        if not url:
            return "未配置网关地址（将按脚本设置退回直连）"
        if port_open(url):
            return "网关在线"
        if not open_shortcut(self.cfg.get("gateway_launcher", "")):
            return "网关不通，也没有可用的网关快捷方式（将按脚本设置退回直连）"
        for _ in range(20):
            time.sleep(2)
            if port_open(url):
                return "网关原本没开，已拉起网关"
        return "已尝试拉起网关，但端口 40 秒内没起来"

    def script(self) -> str:
        return expand(self.cfg.get("task_script") or "").strip()

    @staticmethod
    def _read_tail_lines(path: Path, *, max_lines: int = 60, max_bytes: int = 262144) -> list[str]:
        """以只读方式读取文件末尾有界字节窗口，避免整文件读入内存。"""
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            start = max(0, size - max_bytes)
            f.seek(start)
            data = f.read(size - start)
        lines = data.decode("utf-8", errors="replace").splitlines()
        if start > 0 and b"\n" in data and lines:
            lines = lines[1:]
        return lines[-max_lines:]

    @staticmethod
    def _turn_settings(sid, cwd, started, finished):
        """Only the matching local turn can identify the CLI default. Never infer it from warning text."""
        if not isinstance(sid, str) or not re.fullmatch(r"[a-fA-F0-9-]{36}", sid):
            return {}
        try:
            home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
            root = home / "sessions"
            paths = list(root.glob(f"*/*/*/rollout-*-{sid}.jsonl"))
            if len(paths) != 1 or not paths[0].resolve().is_relative_to(root.resolve()):
                return {}
            # Bound access even on long resumed sessions. Ambiguous or unavailable metadata is optional.
            matches = []
            for line in CodexMember._read_tail_lines(paths[0], max_lines=8192, max_bytes=4*1024*1024):
                if '"turn_context"' not in line or len(line) > 65536:
                    continue
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict) or event.get("type") != "turn_context":
                        continue
                    stamp = datetime.fromisoformat(event["timestamp"])
                    payload = event["payload"]
                    if (stamp.tzinfo and started - 0.002 <= stamp.timestamp() <= finished + 0.002
                            and isinstance(payload, dict) and Path(payload["cwd"]) == Path(cwd)):
                        matches.append(payload)
                except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
                    continue
            if len(matches) == 1:
                return _reported_settings(matches[0])
        except (OSError, ValueError, RuntimeError):
            pass
        return {}

    @staticmethod
    def session_error(sid: str) -> tuple[str, str]:
        """失败时尝试只读 Codex 自己的会话日志末尾有界窗口（至多 256 KiB / 60 行）取出真实原因。绝不修改 ~/.codex。

        返回（报错文字, 错误类型），找不到就是两个空串。
        """
        if not sid or not re.fullmatch(r"[0-9a-fA-F-]{8,}", sid):
            return "", ""
        base = Path.home() / ".codex" / "sessions"
        try:
            files = sorted(base.glob(f"*/*/*/rollout-*{sid}.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return "", ""
        if not files:
            return "", ""
        try:
            lines = CodexMember._read_tail_lines(files[0], max_lines=60, max_bytes=262144)
        except OSError:
            return "", ""
        for line in reversed(lines):
            try:
                p = json.loads(line).get("payload") or {}
            except json.JSONDecodeError:
                continue
            err = p.get("error") if isinstance(p.get("error"), dict) else None
            if p.get("type") == "task_complete" and err:
                return str(err.get("message") or ""), str(err.get("codex_error_info") or "")
            if p.get("type") in ("error", "stream_error") and p.get("message"):
                return str(p["message"]), str(p.get("codex_error_info") or "")
        return "", ""

    @staticmethod
    def _parse_exec_jsonl(stdout: str) -> tuple[str | None, str, str, dict, bool]:
        """解析 codex exec --json 的 JSONL 事件流。

        返回（thread_id, 最终回复, 错误, usage, 是否以 turn.failed 终止）。
        若早期出现临时错误但后续收到 turn.completed，不视为终止失败。
        """
        sid: str | None = None
        messages: list[str] = []
        errors: list[str] = []
        usage: dict = {}
        terminal_failed = False
        terminal_error = ""
        for line in (stdout or "").splitlines():
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue
            etype = str(ev.get("type") or "")
            if ev.get("thread_id"):
                sid = str(ev["thread_id"])
            elif ev.get("session_id") and not sid:
                sid = str(ev["session_id"])
            if etype in ("thread.started", "turn.started", "turn.completed"):
                usage.update(_reported_settings(ev))
            if etype == "item.completed" and isinstance(ev.get("item"), dict):
                item = ev["item"]
                itype = str(item.get("type") or "")
                if itype in ("agent_message", "message"):
                    if isinstance(item.get("text"), str) and item["text"].strip():
                        messages.append(item["text"].strip())
                    elif isinstance(item.get("content"), list):
                        parts = [c.get("text", "") for c in item["content"]
                                 if isinstance(c, dict) and isinstance(c.get("text"), str)]
                        joined = "".join(parts).strip()
                        if joined:
                            messages.append(joined)
            elif etype == "turn.completed":
                if isinstance(ev.get("usage"), dict):
                    usage.update({k: v for k, v in ev["usage"].items()
                                  if k not in ("reported_model", "reported_effort", "resolved_model")})
                terminal_failed = False
                terminal_error = ""
                errors.clear()
            elif etype in ("error", "stream_error", "turn.failed"):
                err_obj = ev.get("error")
                msg = ""
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    msg = str(err_obj["message"])
                elif ev.get("message"):
                    msg = str(ev["message"])
                elif etype == "turn.failed":
                    msg = "turn.failed"
                if msg:
                    errors.append(msg)
                if etype == "turn.failed":
                    terminal_failed = True
                    terminal_error = msg
        err_text = terminal_error if terminal_failed else (errors[-1] if errors else "")
        return sid, (messages[-1] if messages else ""), err_text, usage, terminal_failed

    def _missing_exe_msg(self) -> str:
        configured = expand(self.cfg.get("exe") or "").strip()
        parts = []
        if configured and not os.path.exists(configured):
            parts.append(f"配置的 {configured} 不存在")
        if self._last_find_error:
            parts.append(self._last_find_error)
        detail = f"（{'；'.join(parts)}）" if parts else ""
        return (f"找不到 codex 可执行文件{detail}"
                "（请安装 Codex CLI / Microsoft Store 版 Codex，或在 config.local.json 指定 members.codex.exe）")

    def check(self) -> tuple[bool, str]:
        configured = expand(self.cfg.get("exe") or "").strip()
        fallback_note = ""
        if self.adapter() == "script":
            s = self.script()
            if not s or not os.path.exists(s):
                return False, f"找不到派活脚本 {s or '（未配置 task_script）'}"
            exe = self.find_exe()
            if not exe or not os.path.exists(exe):
                return False, self._missing_exe_msg()
            if configured and not os.path.exists(configured):
                fallback_note = f"；配置的 {configured} 不存在，已回退"
            if self._uses_gateway():
                url = self.gateway_url()
                gw = ("网关在线" if url and port_open(url)
                      else ("未配置网关地址" if not url else "网关没开（派活前会自动尝试拉起）"))
                return True, f"{exe}；{gw}{fallback_note}"
            return True, f"{exe}（script 适配器，直连{fallback_note}）"
        exe = self.find_exe()
        if not exe or not os.path.exists(exe):
            return False, self._missing_exe_msg()
        if configured and not os.path.exists(configured):
            fallback_note = f"；配置的 {configured} 不存在，已回退"
        try:
            r = run_process([exe, "--version"], timeout=30)
        except OSError as e:
            return False, f"启动失败（{exe}）：{e}"
        ver = (r.stdout.strip() or r.stderr.strip())[:120]
        return r.returncode == 0, f"{ver}（{exe}{fallback_note}）" if r.returncode == 0 else f"执行失败：{ver}"

    def call(self, spec: CallSpec) -> CallResult:
        if self.adapter() == "script":
            return self._call_script(spec)
        return self._call_exec(spec)

    def _call_exec(self, spec: CallSpec) -> CallResult:
        exe = self.find_exe()
        if not exe:
            return CallResult(False, error=self._missing_exe_msg(), retryable=False)
        timeout = self.timeout(spec.kind)
        model = self.setting("model", spec.kind)
        effort = self.setting("effort", spec.kind)
        sandbox = self.setting("sandbox", spec.kind, "workspace-write") or "workspace-write"
        resume_sid = spec.session_id
        known_sb = self._session_sandbox.get(resume_sid) if resume_sid else None
        if resume_sid and known_sb is not None and known_sb != sandbox:
            # 阶段沙箱权限要求变化：codex exec resume 不接受 -s，新开会话确保按目标沙箱执行。
            resume_sid = None
        elif resume_sid and known_sb is None and sandbox == "read-only":
            # 原会话沙箱未知且当前要求只读：避免静默沿用更高权限会话。
            resume_sid = None
        last_msg = spec.log_dir / f"{spec.raw_prefix}.last.md"
        if resume_sid:
            # codex exec resume 不支持 -s / -C / --add-dir，工作目录通过 cwd 传入，沙箱沿用原会话。
            cmd = [exe, "exec", "resume", "--json", "--skip-git-repo-check", "-o", str(last_msg)]
        else:
            cmd = [exe, "exec", "--json", "--skip-git-repo-check", "-s", sandbox, "-C", spec.cwd,
                   "-o", str(last_msg)]
        if model:
            cmd += ["-m", model]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        cmd += ["-c", 'service_tier="default"']
        if not resume_sid:
            for d in spec.add_dirs:
                cmd += ["--add-dir", d]
            cmd.append("-")
        else:
            cmd += [resume_sid, "-"]
        try:
            started = time.time()
            r = run_process(cmd, cwd=spec.cwd, input_text=spec.prompt, timeout=timeout)
            finished = time.time()
            raw = self._save_raw(spec, cmd, r)
            sid, msg_json, err_json, usage, terminal_failed = self._parse_exec_jsonl(r.stdout)
            text = ""
            if last_msg.is_file():
                try:
                    text = last_msg.read_text(encoding="utf-8", errors="replace").strip()
                except OSError:
                    text = ""
            if not text:
                text = msg_json
        finally:
            last_msg.unlink(missing_ok=True)
        is_fresh = not bool(resume_sid)
        final_sid = sid if is_fresh else (sid or resume_sid)
        if not r.timed_out and not terminal_failed and not r.returncode and "reported_model" not in usage:
            usage.update(self._turn_settings(final_sid, spec.cwd, started, finished))
        if is_fresh and final_sid:
            self._session_sandbox[final_sid] = sandbox
        elif not is_fresh and final_sid and known_sb:
            self._session_sandbox[final_sid] = known_sb
        if resume_sid:
            usage = {**usage, "adapter": "exec", "sandbox": "inherited", "session_mode": "resumed"}
            if known_sb:
                usage["session_sandbox"] = known_sb
        else:
            usage = {**usage, "adapter": "exec", "sandbox": sandbox, "session_mode": "fresh"}
        if r.timed_out:
            return CallResult(False, text=text, session_id=final_sid, elapsed=r.elapsed,
                              error=f"超时（{timeout}s）", usage=usage, raw_file=raw, fresh_session=is_fresh)
        has_output = bool(text) or (spec.output_file.is_file() and spec.output_file.stat().st_size > 0)
        ok = r.returncode == 0 and has_output and not terminal_failed and not (err_json and not text)
        err = "" if ok else (
            err_json or text or r.stderr.strip() or r.stdout.strip()
            or f"Codex 未返回有效输出（退出码 {r.returncode}）"
        )[-600:]
        retryable = True
        if not ok:
            msg, info = self.session_error(final_sid or "")
            if msg and not err_json:
                err = f"{msg}（{info}）" if info else msg
            detail = f"{err} {msg} {info} {r.stderr}"
            if _QUOTA.search(detail) or "insufficient" in info.lower():
                retryable = False
                err = f"额度用完：{err}"
        resume_failed = bool(resume_sid and not ok and retryable and _RESUME.search(f"{err} {r.stderr}"))
        return CallResult(ok, text=text, session_id=final_sid, elapsed=r.elapsed, error=err,
                          usage=usage, raw_file=raw, resume_failed=resume_failed, retryable=retryable,
                          fresh_session=is_fresh)

    def _call_script(self, spec: CallSpec) -> CallResult:
        script = self.script()
        if not script:
            return CallResult(False, error="Codex 已配置 script 适配器但未指定 task_script", retryable=False)
        gw = self.ensure_gateway()
        effort = self.setting("effort", spec.kind) or "medium"
        timeout = self.timeout(spec.kind)
        log_root = spec.topic_dir / "派活记录" / "codex"
        log_root.mkdir(parents=True, exist_ok=True)
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
               "-Dir", spec.cwd, "-PromptFile", str(spec.prompt_file), "-Title", spec.title,
               "-Mode", "full", "-Effort", effort, "-TimeoutSec", str(timeout),
               "-LogRoot", str(log_root), "-Via", self.cfg.get("via", "direct")]
        model = self.setting("model", spec.kind)
        if model:
            cmd += ["-Model", model]
        if spec.session_id:
            cmd += ["-Resume", spec.session_id]
        r = run_process(cmd, cwd=spec.cwd, timeout=timeout + 300)
        raw = self._save_raw(spec, cmd, r)
        out = r.stdout
        sid = None
        m = re.search(r"^会话ID:\s*(\S*)", out, re.M)
        if m and m.group(1):
            sid = m.group(1)
        route = re.search(r"^线路:\s*(.+)$", out, re.M)
        text = out.split("----- Codex 汇报 -----", 1)[1].strip() if "----- Codex 汇报 -----" in out else ""
        usage = {"adapter": "script", "gateway": gw, "route": route.group(1).strip() if route else ""}
        if r.timed_out:
            return CallResult(False, text=text, session_id=sid, elapsed=r.elapsed,
                              error=f"超时（{timeout + 300}s）", usage=usage, raw_file=raw)
        ok = r.returncode == 0 and bool(text) and not text.startswith("(没有拿到最终消息")
        err = "" if ok else (text or r.stderr.strip() or out.strip())[-600:]
        retryable = True
        if not ok:
            msg, info = self.session_error(sid or "")
            if msg:
                err = f"{msg}（{info}）" if info else msg
            if _QUOTA.search(f"{err} {msg} {info}") or "insufficient" in info.lower():
                retryable = False
                err = f"额度用完：{err}"
        resume_failed = bool(spec.session_id and not ok and retryable and _RESUME.search(err))
        return CallResult(ok, text=text, session_id=sid or spec.session_id, elapsed=r.elapsed, error=err,
                          usage=usage, raw_file=raw, resume_failed=resume_failed, retryable=retryable)


# ---------------------------------------------------------------- 反重力
class AntigravityMember(Member):
    """Antigravity 官方命令行 agy -p，等于主人自己在终端里敲命令，不算反代。

    安全做法：只调用 Google 签名的官方 agy.exe；不读、不抽、不转发它的登录凭据（~/.gemini 一概不碰）；
    不走 magpie 或任何代理；同一时间只跑一个 agy（跨议题、跨进程），两次调用之间留间隔，像人一条条敲命令。
    """

    MUTEX = "Local\\gosanke-antigravity"

    def __init__(self, mid: str, cfg: dict):
        super().__init__(mid, cfg)
        self._sig: tuple[tuple, bool, str] | None = None

    def exe(self) -> str:
        return expand(self.cfg.get("exe") or r"%LOCALAPPDATA%\agy\bin\agy.exe")

    @staticmethod
    def _fingerprint(exe: str):
        with open(exe, "rb") as f:
            stat = os.fstat(f.fileno())
            return (exe, stat.st_mtime_ns, stat.st_size, hashlib.file_digest(f, "sha256").digest())

    def signature_ok(self) -> tuple[bool, str]:
        """缓存命中也核对完整内容，首次验签前后必须是同一个文件。"""
        exe = self.exe()
        try:
            identity = self._fingerprint(exe)
            if self._sig and self._sig[0] == identity:
                return self._sig[1], self._sig[2]
            status, subject = authenticode(exe)
            if self._fingerprint(exe) != identity:
                return False, "验签期间程序文件发生变化"
        except OSError as e:
            return False, f"无法读取 {exe}：{e}"
        if not status or status in ("Error", "UnknownError"):
            return False, "无法完成签名检查，请检查 Windows PowerShell 后重试"
        # 只比较完整组织字段，忽略引号内或转义的逗号。
        fields = re.findall(r'(?:\\.|"(?:[^"]|"")*"|[^,"\\])+', subject)
        orgs = [f.strip() for f in fields if f.strip().startswith("O=")]
        ok = status == "Valid" and orgs == ["O=Google LLC"]
        info = f"签名 {status}，签名者 {subject or '无'}"
        self._sig = (identity, ok, info) if ok else None
        return ok, info

    def check(self) -> tuple[bool, str]:
        exe = self.exe()
        if not os.path.exists(exe):
            return False, f"找不到 {exe}"
        sig_ok, sig = self.signature_ok()
        if not sig_ok:
            return False, sig
        try:
            r = run_process([exe, "--version"], timeout=60)
        except OSError as e:
            return False, f"启动失败（{exe}）：{e}"
        return r.returncode == 0 and sig_ok, f"{(r.stdout.strip() or r.stderr.strip())[:100]}；{sig}"

    def _last_file(self) -> Path:
        # 避开 MSIX 应用对 LocalAppData 的重定向，桌面应用与外部终端共用同一记录。
        runtime = self.cfg.get("runtime_dir")
        d = Path(expand(runtime)) if runtime else Path.home() / ".gosanke"
        d.mkdir(parents=True, exist_ok=True)
        return d / "antigravity-last-call.txt"

    def call(self, spec: CallSpec) -> CallResult:
        mutex = NamedMutex(self.MUTEX)
        try:
            raw_qt = self.cfg.get("queue_timeout_sec", 4 * 3600)
            try:
                qt = float(raw_qt) if not isinstance(raw_qt, bool) else float(4 * 3600)
            except (TypeError, ValueError):
                qt = float(4 * 3600)
            if not math.isfinite(qt) or qt < 0:
                qt = float(4 * 3600)
            end = time.monotonic() + qt
            announced = False
            while not mutex.acquire(max(0, min(0.5, end - time.monotonic()))):
                if spec and spec.cancel_queue and spec.cancel_queue.is_set():
                    raise KeyboardInterrupt
                if not announced:
                    print("正在排队等别的议题的反重力调用", flush=True)
                    announced = True
                if time.monotonic() >= end:
                    return CallResult(False, error="排队等别的议题的反重力调用太久，超时")
            if spec and spec.cancel_queue and spec.cancel_queue.is_set():
                raise KeyboardInterrupt
            raw_gap = self.cfg.get("min_interval_sec", 10)
            try:
                gap = float(raw_gap) if not isinstance(raw_gap, bool) else 10.0
            except (TypeError, ValueError):
                gap = 10.0
            if not math.isfinite(gap) or gap < 10:
                gap = 10.0
            try:
                last_file = self._last_file()
                try:
                    raw_last = last_file.read_text(encoding="utf-8").strip()
                except FileNotFoundError:
                    wait = 0
                else:
                    last = float(raw_last)
                    if not math.isfinite(last) or last < 0:
                        raise ValueError("时间记录无效")
                    wait = min(gap, last + gap - time.time())
            except (OSError, ValueError) as e:
                print(f"⚠ 无法读取反重力时间记录，保守等待 {gap:g} 秒：{e}", flush=True)
                wait = gap
            if wait > 0:
                if spec and spec.cancel_queue:
                    if spec.cancel_queue.wait(wait):
                        raise KeyboardInterrupt
                else:
                    time.sleep(wait)
            # 排队和限速期间文件可能被替换，在实际调用前验签。
            ok, info = self.signature_ok()
            if not ok:
                return CallResult(False, error=f"未能确认 agy.exe 的 Google 签名，已停止调用（{info}）",
                                  retryable=False)
            try:
                return self._call(spec)
            finally:
                try:
                    self._last_file().write_text(str(time.time()), encoding="utf-8")
                except OSError as e:
                    print(f"⚠ 无法保存反重力时间记录，释放互斥量前等待 {gap:g} 秒：{e}", flush=True)
                    time.sleep(gap)
        finally:
            mutex.close()

    def _model_args(self, kind: str) -> list[str]:
        return self.model_args(self.cfg, kind)

    @staticmethod
    def model_args(cfg, kind: str) -> list[str]:
        """预览与实际执行共用同一解析，不探测账号或调用 agy。"""
        model = per_kind(cfg.get("model"), kind) or ""
        effort = per_kind(cfg.get("effort"), kind) or ""
        if effort not in EFFORTS:
            raise ValueError("agy 的 effort 无效")
        labels = cfg.get("model_labels", {})
        if effort and effort in labels:
            return ["--model", labels[effort]]
        if effort == "none":
            effort = ""
        suffix = re.search(r"\((none|low|medium|high|xhigh|max)\)\s*$", model, re.I)
        if suffix and effort and suffix[1].lower() != effort:
            raise ValueError("agy 型号标签与 effort 冲突，请使用基名或提供对应 model_labels")
        args = ["--model", model] if model else []
        if effort and not suffix:
            args += ["--effort", effort]
        return args

    def _call(self, spec: CallSpec) -> CallResult:
        exe = self.exe()
        delivery = ("按任务文件的“交付”要求保留原正文，只修正输出文件末尾的 JSON 代码块，不要重新执行任务。"
                    if spec.is_fix else "按文件里“交付”一节把结果写进指定的输出文件。")
        short = (f"请完整阅读并严格执行这个任务文件：{spec.prompt_file} 。文件里的规矩必须遵守。"
                 f"{delivery}最后的回复用简体中文，并贴上同一个 json 代码块。")
        cmd = [exe, "-p", short, "--dangerously-skip-permissions", "--output-format", "json",
               "--print-timeout", "0s"]
        try:
            cmd += self._model_args(spec.kind)
        except ValueError as e:
            return CallResult(False, error=str(e), retryable=False)
        for d in spec.add_dirs:
            cmd += ["--add-dir", d]
        if spec.session_id:
            cmd += ["--conversation", spec.session_id]
        timeout = self.timeout(spec.kind)
        r = run_process(cmd, cwd=spec.cwd, timeout=timeout)
        raw = self._save_raw(spec, cmd, r)
        if r.timed_out:
            return CallResult(False, elapsed=r.elapsed, error=f"超时（{timeout}s）", raw_file=raw)
        j = None
        try:
            j = json.loads(r.stdout.strip())
        except json.JSONDecodeError:
            objs = _top_level_objects(r.stdout)
            j = objs[-1] if objs else None
        if not isinstance(j, dict):
            err = (r.stdout + "\n" + r.stderr).strip()[-600:]
            return CallResult(False, elapsed=r.elapsed, error=f"没有拿到 JSON 结果（退出码 {r.returncode}）：{err}",
                              raw_file=raw, retryable=not _QUOTA.search(err),
                              resume_failed=bool(spec.session_id and _RESUME.search(err)))
        text = str(j.get("response") or "")
        status = str(j.get("status") or "")
        err = str(j.get("error") or "")
        ok = r.returncode == 0 and not err and bool(text) and status.lower() not in ("error", "failed", "cancelled")
        usage = {k: v for k, v in j.items() if k not in ("response", "reported_model", "reported_effort")}
        usage.update(_reported_settings(j))
        detail = f"{err} {status} {text} {r.stderr}"
        return CallResult(ok, text=text, session_id=j.get("conversation_id") or spec.session_id, elapsed=r.elapsed,
                          error="" if ok else (err or text or r.stderr or f"状态 {status or '未知'}，退出码 {r.returncode}")[:600],
                          usage=usage, raw_file=raw, retryable=ok or not _QUOTA.search(detail),
                          resume_failed=bool(spec.session_id and not ok and _RESUME.search(detail)))


class ClaudeCodeGatewayRunner(Member):
    """只用指定网关和密钥的 Claude Code 外壳。与官方登录适配器完全分开。"""

    def __init__(self, mid, cfg, *, risk=None):
        super().__init__(mid, cfg)
        self.risk = risk if risk is not None else magpie.policy(cfg)

    def _clean_env(self):
        source = str(self.cfg.get("api_key_env") or "").upper()
        return {k: v for k, v in os.environ.items()
                if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))
                and k.upper() not in (source, "ENABLE_TOOL_SEARCH", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
                and not re.search(r"(?:API_?KEY|TOKEN|PASSWORD|SECRET|CREDENTIAL)", k, re.I)}

    def _bare_exe(self):
        configured = expand(self.cfg.get("claude_exe") or "").strip()
        exe = configured if configured and os.path.isfile(configured) else None
        if configured and not exe:
            exe = shutil.which(configured)
        if not exe:
            exe = shutil.which("claude") or shutil.which("claude.exe")
        if not exe:
            exe = expand("~/.local/bin/claude.exe")
            if not os.path.isfile(exe):
                raise magpie.GatewayError("找不到 claude，无法使用 --bare 工具模式")
        exe = os.path.abspath(exe)
        try:
            probe = run_process([exe, "--help"], env=self._clean_env(), timeout=30)
        except OSError:
            raise magpie.GatewayError("无法启动 claude 检查 --bare 支持，拒绝启动工具模式") from None
        if (probe.returncode or probe.timed_out
                or not re.search(r"(?<![\w-])--bare(?![\w-])", probe.stdout + "\n" + probe.stderr)):
            raise magpie.GatewayError("无法确认 claude 支持 --bare，拒绝启动工具模式")
        return exe

    def env(self, model):
        env = self._clean_env()
        env.update(ANTHROPIC_BASE_URL=magpie.base_url(self.cfg), ANTHROPIC_API_KEY=magpie.api_key(self.cfg),
                   ANTHROPIC_MODEL=model, ANTHROPIC_DEFAULT_OPUS_MODEL=model, ANTHROPIC_DEFAULT_SONNET_MODEL=model,
                   ANTHROPIC_DEFAULT_HAIKU_MODEL=model, CLAUDE_CODE_MAX_CONTEXT_TOKENS="200000",
                   ENABLE_TOOL_SEARCH="false", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        caps = self.cfg.get("model_capabilities")
        if caps:
            env["CLAUDE_CODE_MODEL_CAPABILITIES"] = caps if isinstance(caps, str) else json.dumps(caps)
        return env

    def _run(self, spec, exe, model):
        cmd = [exe, "-p", "--bare", "--output-format", "json", "--dangerously-skip-permissions",
               "--append-system-prompt-file", str(PROMPTS / "system.md"), "--model", model]
        if spec.writable:
            for directory in spec.add_dirs:
                cmd += ["--add-dir", directory]
        else:
            # 开放 shell 时没有强目录沙箱，依靠 snapshot.py 事后检测与 auto 越界熔断。
            deny = "Write,Edit,MultiEdit,NotebookEdit"
            if self.cfg.get("readonly_no_shell"):
                deny += ",Bash"
            cmd += ["--disallowedTools", deny]
        effort = self.setting("effort", spec.kind)
        if effort and effort != "none":
            cmd += ["--effort", effort]
        if spec.session_id:
            cmd += ["--resume", spec.session_id]
        env = self.env(model)
        proc = run_process(cmd, cwd=spec.cwd, env=env, input_text=spec.prompt, timeout=self.timeout(spec.kind))
        # 原始 stderr、错误正文和命令可能含网关凭据，不归档、不透传。
        try:
            obj = json.loads(proc.stdout)
        except json.JSONDecodeError:
            objects = _top_level_objects(proc.stdout)
            obj = objects[-1] if objects else None
        if not isinstance(obj, dict):
            obj = {}
        text = obj.get("result")
        if (proc.returncode or proc.timed_out or obj.get("is_error") or str(obj.get("subtype")).startswith("error")
                or not (isinstance(text, str) and text.strip() or spec.writable and spec.output_file.is_file())):
            detail = proc.stdout + proc.stderr
            return CallResult(False, elapsed=proc.elapsed, error="网关工具调用超时" if proc.timed_out else "网关工具调用失败",
                              retryable=not _QUOTA.search(detail),
                              resume_failed=bool(spec.session_id and _RESUME.search(detail)))
        explicit = self.cfg.get("api_key_env") or self.cfg.get("api_key_dpapi")
        secret = env["ANTHROPIC_API_KEY"] if explicit else ""
        sid = obj.get("session_id")
        if not isinstance(sid, str) or not re.fullmatch(r"[\w-]+", sid) or (secret and secret in sid):
            sid = None
        text = text if isinstance(text, str) else ""
        text = magpie.redact(text, secret)
        usage = {k: obj[k] for k in ("total_cost_usd", "num_turns", "duration_ms") if type(obj.get(k)) in (int, float)}
        return CallResult(True, text=text, session_id=sid, elapsed=proc.elapsed, usage=usage)

    def _engine(self, spec):
        if spec.phase == "assist" or self.cfg.get("access", "agent") != "agent":
            return "text"
        if self.cfg.get("adapter", "builtin") != "builtin":
            raise magpie.GatewayError("未授权内置工具驱动")
        return "builtin"

    def call(self, spec: CallSpec) -> CallResult:
        usage = {}
        try:
            engine = self._engine(spec)
            magpie.base_url(self.cfg)
            magpie.validate_sources(self.cfg)
            wanted = spec.resolved_model or self.setting("model", spec.kind, "")
            if not wanted or spec.resolved_model.startswith("pick:"):
                raise magpie.GatewayError("本阶段缺少有效的模型 ID")
            hits = magpie.assess(self.cfg, wanted, self.risk)
            if hits and not hits[0]["allowed"]:
                if spec.report_risk:
                    for hit in hits:
                        spec.report_risk(hit)
                return CallResult(False, error=magpie.describe(hits[0]), retryable=False, usage={"proxy_risks": hits})
            exe = self._bare_exe() if engine == "builtin" else None
            # 补交只对锁定型号复检风险，不能重新查询或改选其他型号。
            locked = [wanted] if spec.resolved_model else None
            choice = magpie.resolve_model(self.cfg, wanted, risk=self.risk, models=locked)
            if choice.risks:
                usage["proxy_risks"] = list(choice.risks)
                if spec.report_risk:
                    for hit in choice.risks:
                        spec.report_risk(hit)
            if choice.error:
                raise magpie.GatewayError(choice.error)
            model = choice.model
            usage.update(model=model, resolved_model=model)
            if engine == "text":
                start = time.monotonic()
                text = magpie.generate(self.cfg, model, spec.prompt, self.timeout(spec.kind), usage=usage)
                result = CallResult(True, text=text, elapsed=time.monotonic() - start, fresh_session=True)
            elif engine == "script":
                from .labor import run_script
                result = run_script(self.cfg, spec, model, "write" if spec.writable else "read",
                                    self.timeout(spec.kind))
            else:
                result = self._run(spec, exe, model)
            result.usage.update(usage)
            return result
        except magpie.GatewayError as e:
            return CallResult(False, error=str(e), retryable=e.retryable, usage=usage)
        except (OSError, ValueError, TypeError):
            return CallResult(False, error="网关启动失败或配置无效", retryable=False, usage=usage)


class MagpieMember(ClaudeCodeGatewayRunner):
    def _engine(self, spec):
        if self.cfg.get("adapter") == "script":
            if (spec.phase != "assist" and self.cfg.get("access") == "agent"
                    and usable_script(self.cfg.get("task_script"))):
                return "script"
            return "text"
        return super()._engine(spec)


class _APIMember(Member):
    """固定型号的 API 不查询 magpie 目录。首次请求、重试和补交均复核实际线路。"""

    def __init__(self, mid, cfg, *, risk=None):
        super().__init__(mid, {**cfg, "interface": self.interface})
        self.risk = risk if risk is not None else magpie.policy(cfg)

    def _generate(self, spec, model):
        start = time.monotonic()
        text, tokens = transports.generate(self.cfg, model, spec.kind, spec.prompt, self.timeout(spec.kind))
        return CallResult(True, text=text, usage=tokens, elapsed=time.monotonic() - start, fresh_session=True)

    def call(self, spec):
        usage = {}
        try:
            transports.validate(self.cfg)
            magpie.validate_sources(self.cfg)
            magpie.base_url(self.cfg)
            model = spec.resolved_model or self.setting("model", spec.kind)
            if not magpie._valid_id(model):
                raise magpie.GatewayError("本阶段缺少有效的模型 ID")
            hits = magpie.assess(self.cfg, model, self.risk)
            if hits:
                usage["proxy_risks"] = hits
                if spec.report_risk:
                    for hit in hits:
                        spec.report_risk(hit)
                if not hits[0]["allowed"]:
                    raise magpie.GatewayError(magpie.describe(hits[0]))
            usage.update(model=model, resolved_model=model)
            result = self._generate(spec, model)
            result.usage.update(usage)
            return result
        except magpie.GatewayError as e:
            return CallResult(False, error=str(e), usage=usage, retryable=e.retryable)
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            return CallResult(False, error="API 配置无效或请求失败", usage=usage, retryable=False)


class OpenAIAPIMember(_APIMember):
    interface = "openai-api"


class AnthropicAPIMember(_APIMember):
    interface = "anthropic-api"

    def __init__(self, mid, cfg, *, risk=None):
        super().__init__(mid, cfg, risk=risk)
        if self.cfg.get("base_url") in (None, ""):
            self.cfg["base_url"] = transports.ANTHROPIC

    def gateway(self):
        return ClaudeCodeGatewayRunner(self.id, self.cfg, risk=self.risk)

    def _generate(self, spec, model):
        if self.cfg.get("driver") == "claude-code":
            runner = self.gateway()
            return runner._run(spec, runner._bare_exe(), model)
        return super()._generate(spec, model)


MEMBER_CLASSES = {"claude-cli": ClaudeMember, "codex-cli": CodexMember, "agy": AntigravityMember,
                  "magpie": MagpieMember, "openai-api": OpenAIAPIMember, "anthropic-api": AnthropicAPIMember}


def make_members(cfg: dict) -> dict[str, Member]:
    if "models" not in cfg:
        cfg = apply_overrides(cfg)
    registry = ModelRegistry.from_config(cfg)
    out = {}
    for mid in registry.participants:
        mc = cfg["models"][mid]
        cls = MEMBER_CLASSES.get(mc["interface"])
        if cls in (MagpieMember, OpenAIAPIMember, AnthropicAPIMember):
            if mid in registry.legacy_limits:
                mc = {"timeout_sec": cfg.get("labor", {}).get("timeout_sec", 900), **mc}
            out[mid] = cls(mid, mc, risk=magpie.policy(cfg))
        elif cls is not None:
            if cls is AntigravityMember and cfg.get("runtime_dir"):
                mc = {**mc, "runtime_dir": cfg["runtime_dir"]}
            out[mid] = cls(mid, mc)
    return out
