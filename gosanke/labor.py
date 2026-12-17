"""力工（可选）：本地代理（如 magpie）或任意 OpenAI 兼容接口。只在成员请求、计划指派或用户要求时使用。

- text：纯文本问答（查资料、整理、批量生成），直接走 HTTP；
- read / agent：当本地代理 worker 显式配置了 task_script 时，以只读/可写 agent 方式执行。
力工的结果一律当作不可信材料，由三家之一审核。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .agents import CallResult, CallSpec
from .winutil import dpapi_secret, expand, run_process


# 安全排除：来源不明、可能是拿 Antigravity/Google 凭据反代出来的 Gemini 渠道，以及会吃 GPT 订阅额度的渠道。
# 正则，不区分大小写。config.json 的 labor.exclude 可以覆盖；命中的模型一律不用，三家点名也不用。
DEFAULT_EXCLUDE = [r"gemini", r"google", r"antigravity", r"vertex", r"^auto/", r"^openai/"]


@dataclass
class LaborAnswer:
    ok: bool
    text: str
    model: str
    error: str = ""
    elapsed: float = 0.0


class LaborPool:
    def __init__(self, cfg: dict):
        self.cfg = cfg.get("labor", {}) or {}
        self.enabled = bool(self.cfg.get("enabled", True))
        self.workers = {w["id"]: w for w in self.cfg.get("workers", []) if w.get("enabled", True) and w.get("id")}

    # ---------- 描述（写进提示） ----------
    def ids(self) -> list[str]:
        """所有启用力工的 id（支持纯文本 text 问答）。"""
        return list(self.workers) if self.enabled else []

    def supports_agent(self, worker: dict) -> bool:
        """仅显式配置了现存 task_script 的本地代理类力工支持 read / write agent 执行。"""
        if worker.get("kind") != "magpie":
            return False
        script = expand(worker.get("task_script") or "").strip()
        return bool(script and os.path.exists(script))

    def agent_ids(self) -> list[str]:
        """具备 read / write agent 执行能力的力工 id（可用于任务 owner 与只读 agent 请求）。"""
        if not self.enabled:
            return []
        return [wid for wid, w in self.workers.items() if self.supports_agent(w)]

    def excluded(self, model: str) -> str | None:
        """命中安全排除规则就返回那条规则。"""
        for pat in self.cfg.get("exclude", DEFAULT_EXCLUDE):
            if re.search(pat, model or "", re.I):
                return pat
        return None

    def describe(self) -> str:
        if not self.enabled or not self.workers:
            return "本议题不启用力工。"
        lines = []
        for w in self.workers.values():
            has_agent = self.supports_agent(w)
            kinds = "text、read、可当任务执行者（labor:%s）" % w["id"] if has_agent else "text"
            lines.append(f"- `{w['id']}`：{w.get('display', w['id'])}，模型 {w.get('model', '?')}，支持 {kinds}")
        lines.append("- 安全规则：Gemini / Google 系、来源不明的 auto/ 渠道、openai/ 渠道的模型一律不能当力工"
                     "（有被判定为反代、或挤占订阅额度的风险），点名也不行。")
        return "\n".join(lines)

    def pick(self, worker_id: str = "") -> dict | None:
        if not self.enabled or not self.workers:
            return None
        if worker_id:
            return self.workers.get(worker_id)
        return next(iter(self.workers.values()))

    # ---------- magpie ----------
    def magpie_models(self, w: dict) -> list[str]:
        base = w.get("base_url", "http://127.0.0.1:3425")
        models: list[str] = []
        try:
            req = urllib.request.Request(base.rstrip("/") + "/v1/models", headers={"x-api-key": "magpie"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                models = [m["id"] for m in json.loads(resp.read().decode("utf-8")).get("data", [])
                          if isinstance(m, dict) and isinstance(m.get("id"), str)]
        except (TypeError, AttributeError):
            return []
        except (OSError, ValueError, KeyError):
            # 可选：若显式配置了本地拉起脚本且存在，则通过脚本查询模型列表
            script = expand(w.get("task_script") or "").strip()
            if script and os.path.exists(script):
                r = run_process(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                                 "-ListModels"], timeout=90)
                models = re.findall(r"^\s*\d+\.\s+(\S+)\s*$", r.stdout, re.M)
        return models

    def resolve_model(self, w: dict, wanted: str = "", *, models: list[str] | None = None) -> tuple[str, str]:
        """返回（模型 ID, 错误）。magpie 的模型每次现查；pick:关键字1,关键字2 按先后挑名字含关键字的第一个。"""
        spec = wanted or w.get("model", "")
        bad = self.excluded(spec) if spec and not spec.startswith("pick:") else None
        if bad:
            return "", f"模型 {spec} 命中安全排除规则「{bad}」（来源不明、可能被判定为反代或挤占订阅额度），不用"
        if w.get("kind") != "magpie":
            return spec, "" if spec else "没配置模型"
        if models is None:
            models = self.magpie_models(w)
        if not models:
            return "", "连不上 magpie，或它现在没有模型"
        allowed = [m for m in models if not self.excluded(m)]
        if not allowed:
            return "", "magpie 里的模型全部命中安全排除规则，没有能用的力工"
        if spec.startswith("pick:"):
            # pick:deepseek,kimi —— 按关键字先后挑，都没有就报错（不悄悄退到别的模型）
            kws = [k.strip().lower() for k in spec[5:].split(",") if k.strip()]
            for kw in kws:
                hit = next((m for m in allowed if kw in m.lower()), None)
                if hit:
                    return hit, ""
            return "", (f"magpie 里没有名字含 {'、'.join(kws)} 的可用模型；能用的：{', '.join(allowed[:20])}"
                        "（改 config.json 的 labor.workers 或点名模型）")
        if spec in models:
            return spec, ""
        return "", f"magpie 现在没有模型 {spec}；能用的：{', '.join(allowed[:20])}"

    # ---------- 纯文本 ----------
    def ask(self, prompt: str, worker_id: str = "", model: str = "") -> LaborAnswer:
        import time
        w = self.pick(worker_id)
        if not w:
            return LaborAnswer(False, "", "", f"找不到力工 {worker_id}" if worker_id else "没有可用的力工")
        mid, err = self.resolve_model(w, model)
        if err:
            return LaborAnswer(False, "", mid, err)
        t0 = time.monotonic()
        timeout = int(self.cfg.get("timeout_sec", 900))
        try:
            if w.get("kind") == "magpie":
                body = {"model": mid, "max_tokens": 16000, "messages": [{"role": "user", "content": prompt}]}
                req = urllib.request.Request(w.get("base_url", "http://127.0.0.1:3425").rstrip("/") + "/v1/messages",
                                             data=json.dumps(body).encode("utf-8"), method="POST",
                                             headers={"content-type": "application/json", "x-api-key": "magpie",
                                                      "anthropic-version": "2023-06-01"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    j = json.loads(resp.read().decode("utf-8"))
                text = "".join(c.get("text", "") for c in j.get("content", []) if c.get("type") == "text")
            else:
                key = os.environ.get(w.get("api_key_env") or "", "") if w.get("api_key_env") else ""
                if not key and w.get("api_key_dpapi"):
                    key = dpapi_secret(w["api_key_dpapi"])
                if not key:
                    return LaborAnswer(False, "", mid, "没有拿到 API 密钥（api_key_env 或 api_key_dpapi）")
                body = {"model": mid, "messages": [{"role": "user", "content": prompt}]}
                req = urllib.request.Request(w["base_url"].rstrip("/") + "/chat/completions",
                                             data=json.dumps(body).encode("utf-8"), method="POST",
                                             headers={"content-type": "application/json",
                                                      "authorization": f"Bearer {key}"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    j = json.loads(resp.read().decode("utf-8"))
                text = j["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:400]
            return LaborAnswer(False, "", mid, f"HTTP {e.code}：{detail}", time.monotonic() - t0)
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            return LaborAnswer(False, "", mid, f"{type(e).__name__}：{e}", time.monotonic() - t0)
        if not isinstance(text, str):
            return LaborAnswer(False, "", mid, "力工回复内容不是文本", time.monotonic() - t0)
        return LaborAnswer(bool(text.strip()), text, mid, "" if text.strip() else "回复为空", time.monotonic() - t0)

    # ---------- agent（可选自定义脚本） ----------
    def run_agent(self, spec: CallSpec, worker_id: str, mode: str) -> CallResult:
        w = self.pick(worker_id)
        if not w or w.get("kind") != "magpie":
            return CallResult(False, error=f"力工 {worker_id or '(默认)'} 不能当 agent（只有配置了脚本的本地代理类可以）")
        script = expand(w.get("task_script") or "").strip()
        if not script or not os.path.exists(script):
            return CallResult(False, error=f"力工 {w['id']} 未配置可用的 task_script，不支持 {mode} 模式（仅支持 text）")
        mid, err = self.resolve_model(w)
        if err:
            return CallResult(False, error=err)
        log_root = spec.topic_dir / "派活记录" / "magpie"
        log_root.mkdir(parents=True, exist_ok=True)
        timeout = int(self.cfg.get("timeout_sec", 900)) if mode == "read" else 3600
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Dir", spec.cwd,
               "-PromptFile", str(spec.prompt_file), "-Model", mid, "-Title", spec.title,
               "-Mode", "write" if mode == "write" else "read", "-TimeoutSec", str(timeout), "-LogRoot", str(log_root)]
        if spec.session_id:
            cmd += ["-Resume", spec.session_id]
        r = run_process(cmd, cwd=spec.cwd, timeout=timeout + 300)
        out = r.stdout
        raw = spec.log_dir / f"{spec.raw_prefix}.raw.txt"
        try:
            raw.write_text(out + "\n\n===== stderr =====\n" + r.stderr[-20000:], encoding="utf-8")
        except OSError:
            pass
        sid = re.search(r"^会话ID:\s*(\S*)", out, re.M)
        text = out.split("----- 模型汇报 -----", 1)[1].strip() if "----- 模型汇报 -----" in out else ""
        tools = ""
        if "----- 实际执行的工具调用 -----" in out:
            tools = out.split("----- 实际执行的工具调用 -----", 1)[1].split("-----", 1)[0].strip()
        ok = r.returncode == 0 and bool(text)
        usage = {"model": mid, "tools": tools[:4000], "out_of_bounds": "⚠越界" in tools}
        return CallResult(ok, text=text, session_id=(sid.group(1) if sid and sid.group(1) else spec.session_id),
                          elapsed=r.elapsed, error="" if ok else (text or r.stderr or out)[-600:], usage=usage,
                          raw_file=str(raw))
