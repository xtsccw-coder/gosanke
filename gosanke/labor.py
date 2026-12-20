"""力工（可选）：本地代理（如 magpie）或任意 OpenAI 兼容接口。只在成员请求、计划指派或用户要求时使用。

- text：纯文本问答（查资料、整理、批量生成），直接走 HTTP；
- read / agent：v2 内置驱动或显式配置的旧脚本，按任务权限执行。
力工的结果一律当作不可信材料，由独立审查者核验。
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from types import SimpleNamespace

from . import magpie
from .agents import CallResult, CallSpec, MagpieMember, Member
from .config import per_kind
from .registry import ModelRegistry
from .winutil import expand, run_process, usable_script


# 保留 v1 调用方替换 labor.urllib.request.urlopen 的入口，仅指向本模块的安全传输层。
urllib = SimpleNamespace(request=magpie)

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
        self.registry = ModelRegistry.from_config(cfg) if "models" in cfg else None
        self.risk = magpie.policy(cfg)
        if not self.registry and "risk" not in cfg and "exclude" not in self.cfg:
            self.risk["block"] = DEFAULT_EXCLUDE
        self.enabled = bool(self.registry.workers) if self.registry else bool(self.cfg.get("enabled", True))
        self.workers = {w["id"]: w for w in self.cfg.get("workers", []) if w.get("enabled", True) and w.get("id")}

    def with_legacy_workers(self, cfg: dict) -> dict:
        """旧调用者可单独传入 v1 力工池。仅为池内独立的旧身份补登记。"""
        if self.registry or cfg.get("workers") or not self.ids():
            return cfg
        models = dict(cfg["models"])
        workers = []
        for wid in self.ids():
            row = self.workers[wid]
            mid = "labor:" + wid
            workers.append(mid)
            models[mid] = {**row, "interface": "magpie" if row.get("kind") == "magpie" else "openai-api",
                           "access": "agent" if self.supports_agent(row) else "text"}
        return {**cfg, "models": models, "workers": workers, "_legacy_workers": workers}

    # ---------- 描述（写进提示） ----------
    def ids(self) -> list[str]:
        """所有启用力工的 id（支持纯文本 text 问答）。"""
        return list(self.workers) if self.enabled else []

    def supports_agent(self, worker: dict) -> bool:
        """只有 v2 明确授权的内置驱动、仍可用的兼容脚本具备工具能力。"""
        if worker.get("kind") != "magpie":
            return False
        if self.registry and worker.get("adapter") == "builtin":
            return worker.get("access") == "agent"
        return (worker.get("access", "agent") == "agent" and worker.get("adapter", "script") == "script"
                and usable_script(worker.get("task_script")))

    def agent_ids(self) -> list[str]:
        """具备 read / write agent 执行能力的力工 id（可用于任务 owner 与只读 agent 请求）。"""
        if not self.enabled:
            return []
        return [wid for wid, w in self.workers.items() if self.supports_agent(w)]

    def excluded(self, model: str) -> str | None:
        """命中安全排除规则就返回那条规则。"""
        for pat in self.risk["block"]:
            if re.search(pat, model or "", re.I):
                return pat
        return None

    def describe(self) -> str:
        if not self.enabled or not self.workers:
            return "本议题不启用力工。"
        lines = []
        for w in self.workers.values():
            has_agent = self.supports_agent(w)
            kinds = "text、read" if has_agent else "text"
            lines.append(f"- `{w['id']}`：{w.get('display', w['id'])}，模型 {w.get('model', '?')}，支持 {kinds}")
        if self.risk["block"]:
            lines.append("- 命中代理安全阻断规则的模型一律不用。")
        return "\n".join(lines)

    def pick(self, worker_id: str = "") -> dict | None:
        if not self.enabled or not self.workers:
            return None
        if worker_id:
            return self.workers.get(worker_id)
        return next(iter(self.workers.values()))

    # ---------- magpie ----------
    def magpie_models(self, w: dict) -> list[str]:
        try:
            return magpie.list_models(w)
        except magpie.GatewayError:
            return []

    def resolve_model(self, w: dict, wanted: str = "", *, models: list[str] | None = None) -> tuple[str, str]:
        """保留 v1 的 (型号, 错误) 返回值。"""
        spec = wanted or per_kind(w.get("model"), "assist", "")
        try:
            if w.get("kind") != "magpie":
                hits = magpie.assess(w, spec, self.risk)
                if hits and not hits[0]["allowed"]:
                    return "", magpie.describe(hits[0])
                return spec, "" if spec else "没配置模型"
            if models is None:
                models = self.magpie_models(w)
            choice = magpie.resolve_model(w, spec, risk=self.risk, models=models)
            return choice.model, choice.error
        except magpie.GatewayError as e:
            return "", str(e)

    # ---------- 纯文本 ----------
    def ask(self, prompt: str, worker_id: str = "", model: str = "") -> LaborAnswer:
        w = self.pick(worker_id)
        if not w:
            return LaborAnswer(False, "", "", f"找不到力工 {worker_id}" if worker_id else "没有可用的力工")
        mid, err = self.resolve_model(w, model)
        if err:
            return LaborAnswer(False, "", mid, err)
        t0 = time.monotonic()
        try:
            text = magpie.generate(w, mid, prompt, int(self.cfg.get("timeout_sec", 900)),
                                   openai=w.get("kind") != "magpie")
        except magpie.GatewayError as e:
            return LaborAnswer(False, "", mid, str(e), time.monotonic() - t0)
        return LaborAnswer(True, text, mid, elapsed=time.monotonic() - t0)

    # ---------- agent（可选自定义脚本） ----------
    def run_agent(self, spec: CallSpec, worker_id: str, mode: str) -> CallResult:
        w = self.pick(worker_id)
        if not w or w.get("kind") != "magpie":
            return CallResult(False, error=f"力工 {worker_id or '(默认)'} 不能当 agent（只有配置了脚本的本地代理类可以）")
        if not self.supports_agent(w):
            return CallResult(False, error=f"力工 {w['id']} 未配置可用的 task_script，不支持 {mode} 模式（仅支持 text）")
        if w.get("adapter") == "builtin":
            return MagpieMember(worker_id, w, risk=self.risk).call(spec)
        mid, err = self.resolve_model(w, spec.resolved_model or per_kind(w.get("model"), spec.kind, ""),
                                      models=[spec.resolved_model] if spec.resolved_model else None)
        if err:
            return CallResult(False, error=err)
        if spec.report_risk:
            for hit in magpie.assess(w, mid, self.risk):
                spec.report_risk(hit)
        return run_script(w, spec, mid, mode, int(self.cfg.get("timeout_sec", 900)))


def run_script(w: dict, spec: CallSpec, mid: str, mode: str, read_timeout: int) -> CallResult:
    """脚本只执行已选定的模型，不能用来查询或回退到另一种工具驱动。"""
    script = expand(w.get("task_script") or "").strip()
    if not usable_script(script):
        return CallResult(False, error="task_script 已失效", retryable=False)
    log_root = spec.topic_dir / "派活记录" / "magpie"
    log_root.mkdir(parents=True, exist_ok=True)
    timeout = read_timeout if mode == "read" else 3600
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Dir", spec.cwd,
           "-PromptFile", str(spec.prompt_file), "-Model", mid, "-Title", spec.title,
           "-Mode", "write" if mode == "write" else "read", "-TimeoutSec", str(timeout), "-LogRoot", str(log_root)]
    if spec.session_id:
        cmd += ["-Resume", spec.session_id]
    effort = per_kind(w.get("effort"), spec.kind)
    if effort in ("medium", "high", "xhigh", "max"):
        cmd += ["-Effort", effort]
    r = run_process(cmd, cwd=spec.cwd, timeout=timeout + 300)
    # 脚本诊断可能回显密钥。只提取脱敏后的交付与工具记录，不复制原始 stdout/stderr。
    key = magpie.api_key(w) if w.get("api_key_env") or w.get("api_key_dpapi") or w.get("desktop_key") else ""
    out = magpie.redact(r.stdout, key)
    sid = re.search(r"^会话ID:\s*(\S*)", out, re.M)
    text = out.split("----- 模型汇报 -----", 1)[1].strip() if "----- 模型汇报 -----" in out else ""
    tools = ""
    if "----- 实际执行的工具调用 -----" in out:
        tools = out.split("----- 实际执行的工具调用 -----", 1)[1].split("-----", 1)[0].strip()
    ok = r.returncode == 0 and bool(text)
    usage = {"model": mid, "resolved_model": mid, "tools": tools[:4000], "out_of_bounds": "⚠越界" in tools}
    return CallResult(ok, text=text if ok else "", session_id=(sid.group(1) if sid and sid.group(1) else spec.session_id),
                      elapsed=r.elapsed, error="" if ok else "代理脚本执行失败或未返回汇报", usage=usage)


class LaborMember(Member):
    """旧力工传输适配器。重试、校验、会话、扣次和现场保护均由调度器负责。"""

    def __init__(self, mid: str, pool: LaborPool):
        self.worker = mid.removeprefix("labor:")
        self.pool = pool
        super().__init__(mid, pool.workers[self.worker])

    def call(self, spec: CallSpec, *, write: bool = False) -> CallResult:
        if spec.phase == "assist" or self.cfg.get("access") == "text" or self.cfg.get("kind") != "magpie":
            model = spec.resolved_model or per_kind(self.cfg.get("model"), spec.kind, "")
            ans = self.pool.ask(spec.prompt, self.worker, model)
            if spec.report_risk and ans.model:
                for hit in magpie.assess(self.cfg, ans.model, self.pool.risk):
                    spec.report_risk(hit)
            return CallResult(ans.ok, text=ans.text, error=ans.error, elapsed=ans.elapsed,
                              usage={"model": ans.model, "resolved_model": ans.model})
        return self.pool.run_agent(spec, self.worker, "write" if write else "read")
