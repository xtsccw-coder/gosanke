"""状态机：propose → critique → synthesize → vote →（主人批准）→ execute ⇄ review → finalize → done。

每次调用都有唯一的 key，输出文件名由 key 决定；进程随时被杀，续跑时已完成的调用直接复用。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import traceback
from collections import ChainMap
from collections.abc import Mapping
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from pathlib import Path

from . import magpie, materials, reports, snapshot
from .agents import CallResult, CallSpec, ClaudeMember, CodexMember, Member, make_members
from .config import config_changes, config_summary, per_kind
from .labor import LaborMember, LaborPool
from .protocol import (PHASE_INFO, TASK_ID, bullet, can_execute, can_review, canonical_id, extract_json,
                       has_blocking_issue, independent_reviewer, local_review, normalize, render, task_kind,
                       valid_project_path)
from .registry import ModelRegistry
from .topic import MODE_TEXT, POLICY_TEXT, Topic, append_index, stamp
from .winutil import expand, run_process

KIND_TEXT = {
    "approve_plan": "批准计划", "questions": "回答主席的问题", "escalation": "裁决分歧", "members": "成员不足",
    "budget": "调用次数到预算上限", "approve_task": "批准任务开工", "task_blocked": "任务卡住",
    "local_review": "主人本地核验", "human_task": "主人亲自做的任务", "scope_violation": "越界改动暂停",
}
OUTCOME_TEXT = {"success": "完成", "partial": "部分完成", "failed": "失败"}
REPLY_ACTIONS = {
    "scope_violation": {"approve", "answer", "skip"},
    "local_review": {"approve", "reject"}, "approve_plan": {"approve", "reject"}, "approve_task": {"approve", "skip"},
    "human_task": {"approve", "skip"}, "task_blocked": {"answer", "skip"},
    "questions": {"answer"}, "escalation": {"answer"}, "members": {"answer"}, "budget": {"answer"},
}
TASK_STATUS_TEXT = {"pending": "待做", "reviewing": "待审查", "rework": "待返工", "done": "完成", "skipped": "跳过",
                    "failed": "失败", "blocked": "卡住"}


class BudgetExceeded(Exception):
    pass


class MemberBudget(Exception):
    pass


def reply_hint(kind: str, name: str) -> str:
    q = f'"{name}"'
    return {
        "scope_violation": (f"未自动回滚，请先核对改动。确认继续：gosanke approve {q} [附言]\n"
                            f'给指示：gosanke answer {q} "指示"\n仅有关联任务时可跳过：gosanke skip {q}'),
        "local_review": f'核验通过：gosanke approve {q} [附言]\n打回重做：gosanke reject {q} "意见"',
        "approve_plan": f"批准：gosanke approve {q} [附言]\n打回修订：gosanke reject {q} \"意见\"",
        "questions": f"回答：gosanke answer {q} \"你的回答\"",
        "escalation": f"按主席计划：gosanke answer {q} \"A\"\n采纳反提案：gosanke answer {q} \"B\"（按选项字母）\n自己裁决：gosanke answer {q} \"裁决内容\"",
        "members": f"处理好之后重试（清除缺席标记）：gosanke answer {q} \"重试\"",
        "budget": f"追加调用次数（正整数）：gosanke answer {q} \"20\"\n或放弃：gosanke cancel {q}",
        "approve_task": f"开工：gosanke approve {q} [附言]\n跳过这个任务：gosanke skip {q}",
        "task_blocked": f"按待办提示给指示后重试：gosanke answer {q} \"指示\"\n跳过这个任务：gosanke skip {q}",
        "human_task": f"做完后：gosanke approve {q} \"说明\"\n不做了：gosanke skip {q}",
    }.get(kind, f"gosanke answer {q} \"...\"")


def restore_member_wait(st: dict, pending: dict) -> str:
    """两种恢复成员的入口共用同一规则，兼容没有任务编号的旧待办。"""
    resume = pending.get("resume") or "propose"
    if resume == "execute":
        task = st["tasks"].get(pending.get("task"))
        if task is None:
            task = next((st["tasks"][tid] for tid in st["task_order"]
                         if st["tasks"][tid]["status"] in ("pending", "rework")
                         and st["tasks"][tid].get("review_skip")), None)
        if task:
            task["review_skip"] = []
    return resume


def _clear_block(task: dict) -> None:
    for key in ("retry_review", "skipped_dependency", "block_reason"):
        task.pop(key, None)


def _legacy_review_wait(task: dict) -> bool:
    # 旧版在任务上记原因。若最近一次执行本身卡住，不沿用更早的重审标记。
    history = task.get("history") or []
    return (task["status"] == "blocked" and not (history and history[-1].get("status") == "blocked")
            and (task.get("retry_review") or str(task.get("block_reason", "")).startswith("没有可用的审查者")))


class Orchestrator:
    def __init__(self, topic: Topic, *, members: dict[str, Member] | None = None, labor: LaborPool | None = None,
                 log=None):
        self.t = topic
        self.cfg = topic.config()
        self.st = topic.load_state()
        self.labor = labor if labor is not None else LaborPool(self.cfg)
        # 旧议题单独把立项时选定的主席写入 state，继续尊重这一选择。
        effective = {**self.cfg, "chair": self.st.get("chair") or self.cfg.get("chair")}
        if hasattr(self.labor, "with_legacy_workers"):
            effective = self.labor.with_legacy_workers(effective)
        self.registry = reg = ModelRegistry.from_config(effective)
        self.legacy_workers = set(effective.get("_legacy_workers", ())) & set(reg.workers)
        self.assist_enabled = bool(reg.workers and self.labor.cfg.get("enabled", True))
        self.team_name = self.cfg.get("team_name") or "gosanke 协商组"
        self.max_parallel = self.cfg.get("max_parallel", 4)
        if type(self.max_parallel) is not int or self.max_parallel <= 0:
            raise ValueError("max_parallel 必须是正整数")
        peers = self.cfg.get("critique_peers")
        if peers not in (None, "all") and (type(peers) is not int or peers <= 0):
            raise ValueError("critique_peers 必须是 null、all 或正整数")
        # 两种角色共用一个实例。外部注入的旧力工池仍负责其自己的 worker。
        self.members = dict(members) if members is not None else make_members(effective)
        adapters = {}
        for mid in reg.workers:
            wid = mid.removeprefix("labor:")
            if labor is not None and wid in labor.ids() and mid not in (members or {}) and mid not in reg.brains:
                self.members.pop(mid, None)
            if mid not in self.members and wid in self.labor.ids() and (
                    labor is not None or mid in self.legacy_workers or wid in self.labor.agent_ids()):
                adapters[mid] = LaborMember(mid, self.labor)
        self.runners = ChainMap(self.members, adapters)
        self._migrate_counts()
        self.log = log or (lambda s: print(f"[{stamp()}] {s}", flush=True))
        self.mutex = threading.RLock()
        self.cancel_queue = threading.Event()
        self._blind_notes: list[str] | None = None

    # ================================================================ 基础
    @property
    def project(self) -> str:
        return self.st["project_dir"]

    @property
    def mode(self) -> str:
        return self.st.get("mode", "work")

    def save(self) -> None:
        with self.mutex:
            self.t.save_state(self.st)

    def disp(self, m: str | None) -> str:
        if not m:
            return "（无）"
        if m.startswith("labor:"):
            return f"力工 {m[6:]}"
        if m == "human":
            return "主人"
        mem = self.runners.get(m)
        return mem.display if mem else self.cfg["models"].get(m, {}).get("display", m)

    def _migrate_counts(self) -> None:
        counts = self.st["counters"]["members"]
        if "labor_usage" not in self.st:
            usage = {}
            for req in self.st["labor"]:
                if req.get("ran"):
                    phase = req.get("phase", "assist")
                    usage[phase] = usage.get(phase, 0) + 1
            total = sum(n for m, n in counts.items() if m.startswith("labor:"))
            usage["execute"] = max(0, total - sum(usage.values()))
            if total or any(usage.values()):
                self.st["labor_usage"] = usage
        for mid in list(counts):
            canonical = self.canonical(mid)
            if mid.startswith("labor:") and canonical in self.registry.workers and canonical != mid:
                counts[canonical] = counts.get(canonical, 0) + counts.pop(mid)

    def canonical(self, mid: str) -> str | None:
        return canonical_id(mid, self.registry.models, self.registry.workers)

    def usable(self, mid: str) -> bool:
        if mid not in self.runners or mid in self.st["absent"] or mid not in self.registry.models:
            return False
        runner = self.runners[mid]
        if (isinstance(runner, LaborMember) and "read" in self.registry.models[mid].capabilities
                and runner.worker not in self.labor.agent_ids()):
            return False
        limit = self.registry.models[mid].settings.get("max_calls")
        return limit is None or self.st["counters"]["members"].get(mid, 0) < limit

    def candidates(self) -> list[str]:
        return [m for m in self.registry.executors if self.usable(m)]

    def available(self) -> list[str]:
        return [m for m in self.registry.brains if self.usable(m)]

    def refresh_limits(self) -> None:
        for m in self.registry.brains:
            limit = self.registry.models[m].settings.get("max_calls")
            if limit is not None and self.st["counters"]["members"].get(m, 0) >= int(limit):
                self.mark_absent(m, f"已到本议题个人调用上限 {limit}")

    def has_quorum(self, phase: str, task: str | None = None) -> bool:
        self.refresh_limits()
        if len(self.available()) >= 2:
            return True
        self.pend("members", f"可用成员不足两家，暂不能{PHASE_INFO[phase]['name']}。缺席情况："
                  + json.dumps(self.st["absent"], ensure_ascii=False), resume=phase, task=task)
        return False

    def plan_author(self) -> str | None:
        # 旧议题从本版综合记录恢复作者，避免主席复席后换掉投票人。
        record = self.st["results"].get(f"synthesize:r{self.st['revision']}", {})
        return self.st.get("plan_author") or record.get("member") or self.chair()

    def chair(self) -> str | None:
        return next((m for m in self.registry.chair_order if self.usable(m)), None)

    def startup_warnings(self) -> None:
        # 续跑时全局阻断规则可能已收紧，不能只看旧的 startup_checked。
        for rows in magpie.static_risks(self.cfg, self.registry).values():
            for hit in rows:
                self._proxy_risk(hit)
        if self.st.get("startup_checked"):
            return
        n = self.registry.brain_count
        base = self.registry.discussion_calls(self.cfg.get("critique", True))
        limit = self.st["max_calls"]
        if base + n > limit:
            self.warn(f"预算预警：{n} 个大脑预计需要 {base} 次调用，一轮修订另需 {n} 次，"
                      f"合计 {base + n} 次，超过本议题上限 {limit}。")
        seen = {}
        for mid in self.registry.participants:
            entry = self.registry.models[mid]
            mc = entry.settings
            route = str(mc.get("base_url") or mc.get("gateway_default_url") or mc.get("gateway_conf")
                        or mc.get("via") or "").rstrip("/")
            kind = "deliberate" if mid in self.registry.brains else "execute"
            configured = mc.get("model")
            model = per_kind(configured, kind)
            if model is None and isinstance(configured, Mapping):
                model = tuple(sorted(configured.items()))
            key = (entry.interface, route, model)
            if key in seen:
                self.warn(f"独立性提醒：{seen[key]} 和 {mid} 的接口、路由与型号相同，意见可能相关。")
            else:
                seen[key] = mid
        self.st["startup_checked"] = True
        self.save()

    def _note_warning(self, line: str) -> None:
        with self.mutex:
            if self._blind_notes is not None:
                self._blind_notes.append(line)
            else:
                self.t.note(line)

    def mark_absent(self, m: str, reason: str) -> None:
        with self.mutex:
            if m in self.st["absent"]:
                return
            self.st["absent"][m] = reason
        self._note_warning(f"- ⚠ **{self.disp(m)}** 本议题暂时缺席：{reason}（恢复：gosanke revive）")
        self.log(f"{self.disp(m)} 缺席：{reason}")

    def warn(self, text: str, **fields) -> None:
        with self.mutex:
            self.st["warnings"].append({"time": stamp(), "text": text, **fields})
        self._note_warning(f"- ⚠ {text}")

    def _proxy_risk(self, hit: dict) -> None:
        with self.mutex:
            keys = ("code", "route", "model", "category")
            existing = next((w for w in self.st["warnings"] if isinstance(w, dict)
                             and all(w.get(k) == hit[k] for k in keys)), None)
            text = magpie.describe(hit)
            if existing is None:
                self.warn(text, **hit)
            elif existing.get("allowed") and not hit["allowed"]:
                existing.update(hit, time=stamp(), text=text)
                self._note_warning(f"- ⚠ {text}")
            else:
                return
            self.log("⚠ " + text)
            self.save()

    def count_call(self, m: str, *, key="", path: Path | None = None, labor_phase: str | None = None,
                   active: dict | None = None, request: dict | None = None, fix: int = 0, retry: int = 0) -> dict:
        """扣次、全局唯一尝试号和现场一次落盘，之后才允许调用适配器。"""
        with self.mutex:
            m = self.canonical(m) or m
            c = self.st["counters"]
            if c["total"] >= int(self.st.get("max_calls", self.cfg.get("max_calls", 40))):
                raise BudgetExceeded(f"本议题已调用 {c['total']} 次，到了上限 {self.st.get('max_calls')}")
            lim = self.registry.models[m].settings.get("max_calls")
            used = c["members"].get(m, 0)
            if lim is not None and used >= lim:
                raise MemberBudget(f"本议题调用 {used} 次，到了这一家的上限 {lim}（额度保护）")
            if labor_phase:
                if self.labor_full(labor_phase):
                    raise MemberBudget("已达到力工总限额或阶段限额，未派活")
                usage = self.st.setdefault("labor_usage", {})
                usage[labor_phase] = usage.get(labor_phase, 0) + 1
            c["total"] += 1
            c["members"][m] = used + 1
            seq = c["total"]
            attempt = dict(n=seq, member=m, key=key, file=str(path or ""), fix=fix, retry=retry, labor_phase=labor_phase)
            self.st.setdefault("call_attempts", []).append(attempt)
            if request is not None:
                request["attempt"] = seq
                self.st["labor"].append(request)
            if active is not None:
                if fix:
                    active["fixes"] = fix
                else:
                    active.update(stage="started", file=str(path))
                active["call_attempt"] = seq
                self.st["active_execution"] = active
            self.save()
            return attempt

    def _metered_call(self, attempt: dict, member: Member, spec: CallSpec) -> CallResult:
        started = time.monotonic()
        result = self._call_member(member, spec)
        elapsed_ms = max(0, round((time.monotonic() - started) * 1000))
        with self.mutex:
            attempt["meter"] = reports.meter(result.usage)
            attempt["identity"] = reports.identity(self.registry.models[attempt["member"]].settings,
                                                   spec.phase, result.usage)
            attempt.update(returned=bool(result.ok), elapsed_ms=elapsed_ms)
            self.save()
        return result

    def human_block(self) -> str:
        items = self.st.get("human_inputs") or []
        if not items:
            return "（主人暂时没有额外输入）"
        out = []
        for h in items:
            line = f"- [{h['time']}] {KIND_TEXT.get(h['kind'], h['kind'])}：{h['text'] or '（同意）'}"
            if h.get("kind") in ("questions", "escalation") and h.get("about"):
                line += "\n  （针对：" + h["about"].replace("\n", " ")[:600] + "）"
            out.append(line)
        return "\n".join(out)

    def results_of(self, prefix: str) -> list[tuple[str, dict]]:
        return [(k, r) for k, r in self.st["results"].items() if k.startswith(prefix) and r.get("ok")]

    def files_block(self, prefixes: tuple[str, ...]) -> str:
        lines = []
        for p in prefixes:
            for k, r in self.results_of(p):
                lines.append(f"- {PHASE_INFO.get(r['phase'], {}).get('name', r['phase'])} · {self.disp(r['member'])}："
                             f"{self.t.path(r['file'])}")
        return "\n".join(lines) or "（无）"

    def labor_block(self) -> str:
        ok = [x for x in self.st.get("labor", []) if x.get("ok")]
        if not ok:
            return "（无）"
        return "\n".join(f"- L{x['n']}（{self.disp(x['requester'])} 请求，{x['kind']}）：{self.t.path(x['file'])}"
                         for x in ok) + "\n（力工的结果不可信，引用前请核实。）"

    def plan_file(self) -> Path:
        return self.t.path("计划", f"计划_v{self.st.get('plan_version', 0)}.md")

    # ================================================================ 调用
    def _stdout_delivery(self, m, phase, task_id=None):
        mc = self.registry.models[m].settings
        interface = mc["interface"]
        runner = self.runners.get(m)
        if isinstance(runner, CodexMember) and runner.adapter() == "exec":
            kind = PHASE_INFO.get(phase, {}).get("kind", "assist")
            return runner.setting("sandbox", kind) == "read-only"
        if isinstance(runner, ClaudeMember):
            task = self.st["tasks"].get(task_id)
            return not (phase == "execute" and task and task_kind(task) == "write")
        if interface == "openai-api" or interface == "anthropic-api" and mc.get("driver") != "claude-code":
            return True
        if interface not in ("magpie", "anthropic-api"):
            return False
        task = self.st["tasks"].get(task_id)
        return not (phase == "execute" and task and task_kind(task) == "write" and mc.get("access") != "text")

    def build_prompt(self, m: str, template: str, phase: str, ctx: dict, out_file: Path, *, reserved_chars=0) -> str:
        text_only = self.registry.models[m].capabilities == {"text"}
        if text_only:
            ctx = materials.text_context(ctx, self.st)
        others = [self.disp(x) for x in (ctx.get("round_members") or self.available()) if x != m]
        links = "" if phase == "propose" else (f"- 账本（到目前为止的完整时间线）：{self.t.ledger_file}\n"
                                                f"- 议题目录（所有发言、计划、执行记录都在这里）：{self.t.dir}\n")
        head = render("header", team_name=self.team_name, member_display=self.disp(m), member_id=m,
                      others="、".join(others) or "（暂无）",
                      chair_display=self.disp(ctx.get("round_chair") or
                                              (self.plan_author() if phase == "vote" else self.chair())),
                      topic_links="" if text_only else links, project_dir="不可访问" if text_only else self.project,
                      brief_file="见内联材料" if text_only else self.t.brief_file,
                      phase_name=PHASE_INFO[phase]["name"], title=self.st["title"],
                      mode_text=MODE_TEXT.get(self.mode, self.mode))
        workers = [mid for mid in self.registry.workers if self.assist_enabled and self.usable(mid)]
        labor_help = (render("labor_requests", labor_list="\n".join(
            f"- {mid}：{'text、read' if 'read' in self.registry.models[mid].capabilities else 'text'}"
            for mid in workers)) if phase in ("propose", "critique") and workers else "")
        settings = reports.identity_text(reports.identity(self.registry.models[m].settings, phase))
        head += f"\n- 本阶段请求参数：{settings}。成员 ID 只用于调度，不是型号。未记录的参数请勿猜测。\n"
        common = render("common", labor_help=labor_help)
        body = render(template, **ctx)
        if phase == "execute" and m in self.registry.workers and m not in self.registry.brains:
            body += render("labor_agent_extra")
        stdout = self._stdout_delivery(m, phase, ctx.get("task_id"))
        deliver = render("deliver_stdout" if stdout else "deliver", output_file=out_file)
        prompt = "\n\n".join([head, common, body, deliver])
        if text_only or (stdout and isinstance(self.runners.get(m), CodexMember) and
                         phase in ("propose", "critique", "synthesize", "vote", "finalize")):
            return materials.inline(prompt, self.t, self.st, self.registry, m, phase, ctx,
                                    reserved_chars=reserved_chars, local_read=not text_only)
        return prompt

    def parse(self, phase: str, text: str, member: str | None = None, peers: list | None = None) -> tuple[dict | None, list, list]:
        raw = extract_json(text)
        if phase not in ("propose", "critique") and raw and raw.get("labor_requests"):
            self.t.note(f"- {self.disp(member)} · {PHASE_INFO[phase]['name']}：本阶段不处理力工请求。")
        submitted = None
        if phase == "critique":
            submitted = self._submitted()
            if peers is None:
                peers = self.st.get("critique_assignments", {}).get(member, [m for m in submitted if m != member])
        enabled = [m for m in self.registry.participants if self.usable(m)]
        return normalize(phase, raw, mode=self.mode, enabled=enabled, registry=self.registry,
                         reviewer_of=self.cfg.get("reviewer_of", {}), peers=peers, submitted=submitted, member=member)

    def _spec(self, m: str, key: str, phase: str, prompt: str, prompt_file: Path, out_file: Path,
              session: str | None, raw_prefix: str, *, task_id=None) -> CallSpec:
        task = self.st["tasks"].get(task_id) if phase == "execute" else None
        stdout = self._stdout_delivery(m, phase, task_id)
        return CallSpec(key=key, phase=phase, kind=PHASE_INFO[phase]["kind"], prompt=prompt, prompt_file=prompt_file,
                        output_file=out_file, cwd=self.project, add_dirs=[] if stdout else [str(self.t.dir)],
                        title=f"{self.team_name}·{self.st['title'][:14]}·{PHASE_INFO[phase]['name']}", session_id=session,
                        log_dir=out_file.parent, raw_prefix=raw_prefix, topic_dir=self.t.dir,
                        cancel_queue=self.cancel_queue, task_kind=task_kind(task) if task else "",
                        report_risk=lambda hit: self._proxy_risk(dict(hit, member=m)))

    def record(self, key: str, m: str, phase: str, ok: bool, data: dict | None, out_file: Path, elapsed: float,
               warnings: list | None = None, error: str = "", extra: dict | None = None) -> None:
        rel = out_file.relative_to(self.t.dir).as_posix() if out_file.is_relative_to(self.t.dir) else str(out_file)
        with self.mutex:
            rec = {
                "member": m, "phase": phase, "ok": ok, "file": rel, "time": stamp(), "elapsed": round(elapsed),
                "summary": (data or {}).get("summary", ""), "data": data, "warnings": warnings or [], "error": error,
                **(extra or {}),
            }
            rec["identity"] = reports.identity({} if rec.get("reused") else self.registry.models[m].settings,
                                                phase, rec.get("usage"))
            self.st["results"][key] = rec
            if not ok:
                failed = self.st.setdefault("failed_attempts", [])
                if not any(x.get("key") == key and x.get("member") == m and x.get("phase") == phase for x in failed):
                    failed.append({"key": key, "member": m, "phase": phase, "time": rec["time"], "error": error})
        self.save()

    @staticmethod
    def _attempt_file(final: Path, member: str) -> Path:
        """每次调用独立留档，失败、换人和续跑都不覆盖前一次尝试。"""
        stem = f"{final.stem}.{member.replace(':', '-')}"
        n = 1
        while True:
            path = final.with_name(f"{stem}.try{n}.md")
            if not path.exists() and not path.with_suffix(".prompt.md").exists():
                return path
            n += 1

    @contextmanager
    def readonly_check(self, label: str, enabled: bool = True):
        before = snapshot.take(self.project, exclude=[str(self.t.dir)]) if enabled else None
        try:
            yield
        finally:
            if before is not None:
                after = snapshot.take(self.project, exclude=[str(self.t.dir)])
                touched = snapshot.all_touched(snapshot.diff(before, after))
                if touched:
                    detail = f"⚠越界：{label}（只读）期间项目文件被改动：" + "、".join(touched)
                    self.warn(detail)
                    if self.st["policy"] == "auto":
                        self.st.setdefault("readonly_violations", []).append(detail)
                        self.save()

    def safe_point_text(self) -> str:
        point = self.st.get("git_safe_point")
        if not point:
            return "Git 安全点：无（尚未开工、非 Git 目录或 Git 不可用）"
        backup = point["stash"] or "无"
        return f"Git 安全点：HEAD {point['head'] or '无首次提交'}（未提交备份 {backup}，dirty={point['dirty']}）"

    def pause_readonly(self) -> bool:
        # 在调用退出后暂停，避免 finally 覆盖预算中断等异常。恢复时复用已校验的结果。
        violations = self.st.pop("readonly_violations", [])
        if not violations:
            return False
        self.pend("scope_violation", "\n".join(violations + [self.safe_point_text(), "调度器不自动回滚。"]),
                  resume=self.st["phase"])
        return True

    def _session_result(self, scope: str | None, result: CallResult, session: str | None) -> str | None:
        # 审查和收尾只在本次调用内保留会话，供补交使用。
        # 若适配器实际新开了会话，绝不回退沿用旧 session；未返回新 SID 时必须同步清除旧 SID 与权限记录。
        fresh = bool(getattr(result, "fresh_session", False))
        if result.resume_failed:
            session = None
        elif result.ok:
            session = result.session_id if fresh else (result.session_id or session)
        elif fresh:
            session = None
        if scope and (result.ok or result.resume_failed or fresh):
            with self.mutex:
                sessions = self.st["sessions"]
                sandboxes = self.st.setdefault("session_sandboxes", {})
                if scope.startswith("deliberate:"):
                    sessions.pop(scope.split(":")[1], None)
                if session:
                    sessions[scope] = session
                    sb = (result.usage or {}).get("sandbox")
                    if isinstance(sb, str) and sb and sb != "inherited":
                        sandboxes[scope] = sb
                    elif fresh:
                        sandboxes.pop(scope, None)
                else:
                    sessions.pop(scope, None)
                    sandboxes.pop(scope, None)
                if result.resume_failed or (fresh and not session):
                    self.save()
        return session

    def invoke(self, m: str, phase: str, key: str, ctx: dict, out_rel: str, template: str | None = None,
               guard_project: bool = True, active: dict | None = None) -> dict | None:
        m = self.canonical(m) or m
        if phase in ("execute", "review"):
            tid = ctx.get("task_id") or (key.split(":")[1] if ":" in key else None)
            task = self.st["tasks"].get(tid)
            if phase == "review":
                if m not in self.registry.reviewers:
                    return None
                if task and not can_review(task, m, self.canonical(task.get("executor") or task["owner"]), self.registry):
                    return None
            elif m not in self.registry.executors or (task and not can_execute(task, self.registry.models[m].capabilities)):
                return None
        elif m not in self.registry.brains or (phase == "vote" and m == self.plan_author()):
            return None
        with self.readonly_check(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}", guard_project):
            return self._invoke(m, phase, key, ctx, out_rel, template, active=active)

    def _record_blocked(self, key, member, phase, data, path, elapsed, extra):
        reason = " ".join(materials.redact(data["summary"]).split())[:240]
        error = f"{PHASE_INFO[phase]['name']}受阻，未计入：{reason}"
        self.mark_absent(member, error)
        self.record(key, member, phase, False, data, path, elapsed, error=error, extra=extra)

    def _invoke(self, m: str, phase: str, key: str, ctx: dict, out_rel: str, template: str | None = None,
                active: dict | None = None) -> dict | None:
        """调用成员 m 完成一个阶段，返回规范化后的 JSON。失败返回 None（调用失败的成员已标缺席）。"""
        with self.mutex:
            done = self.st["results"].get(key)
        peers = ctx.get("assigned_peers")
        if done and done.get("ok") and done["member"] == m:
            if phase != "critique" or peers is None:
                return done["data"]
            # 旧议题可能只有一条有效评语，不能据此跳过本轮其他已分配对象。
            data, errors, warns = normalize(phase, done["data"], peers=peers, submitted=self._submitted(), member=m)
            if not errors:
                with self.mutex:
                    done["data"] = data
                    done["warnings"] = list(dict.fromkeys([*done.get("warnings", []), *warns]))
                return data
        final = self.t.path(out_rel)
        final.parent.mkdir(parents=True, exist_ok=True)
        text_only = self.registry.models[m].capabilities == {"text"}
        # 兼容早期按成员命名的提案和评审。共享的计划、结论文件无法证明作者。
        if not text_only and not done and phase in ("propose", "critique", "vote", "review") and final.exists():
            data, errors, warns = self.parse(phase, final.read_text(encoding="utf-8", errors="replace"), m, peers)
            if data is not None and not errors:
                if phase in ("propose", "vote") and data.get("status") == "blocked":
                    return self._record_blocked(key, m, phase, data, final, 0, {"reused": True})
                self.record(key, m, phase, True, data, final, 0, warns, extra={"reused": True})
                self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：复用已有发言 {final.name}")
                return data
        member = self.runners[m]
        # v2 的力工池只限制临时求助。旧力工的正式执行继续受原池上限约束。
        labor_phase = phase if m in self.registry.legacy_limits and m not in self.registry.brains else None
        scope = None
        tid = None
        if phase == "execute":
            tid = ctx.get("task_id") or key.split(":")[1]
            ctx = {**ctx, "task_id": tid}
            scope = f"execute:{tid}:{m}"
        elif PHASE_INFO[phase]["kind"] == "deliberate":
            scope = f"deliberate:{m}"
            # 并行协商时可能有多家同时卡在补交预算，分别保存原稿和锁定型号。
            with self.mutex:
                pending = self.st.get("pending_gateway_fixes", {})
                if pending.get(key, {}).get("member") == m:
                    active = pending.pop(key)
        else:
            # 只读补交因预算中断时只存文件和错误，绝不存会话。
            pending_fix = self.st.get("pending_read_fix", {})
            if (pending_fix.get("key"), pending_fix.get("member")) == (key, m):
                active = self.st.pop("pending_read_fix")
        fixing = active and active.get("stage") == "fix"
        stdout = self._stdout_delivery(m, phase, tid)
        out_file = Path(active["file"]) if fixing else final
        fresh_retry = bool(active and active.get("extra_fix"))

        limit = self.registry.models[m].settings.get("inline_max_chars", materials.DEFAULT_LIMIT)
        tries = 1 if phase == "execute" or ctx.get("preview_diff") else 1 + int(self.cfg.get("call_retries", 1))
        with self.mutex:
            sessions = self.st["sessions"]
            session = sessions.get(scope) if scope else None
            if scope == f"deliberate:{m}" and scope not in sessions:
                session = sessions.get(m)
            saved_sb = self.st.get("session_sandboxes", {}).get(scope) if scope else None
        if session and saved_sb and hasattr(member, "remember_session_sandbox"):
            member.remember_session_sandbox(session, saved_sb)
        result = CallResult(True, usage=active["usage"], raw_file=active["raw"]) if fixing else None
        locked = result.usage.get("resolved_model", "") if fixing else ""
        elapsed = active["elapsed"] if fixing else 0.0
        i = 0
        while not fixing and i < tries:
            i += 1
            with self.mutex:
                out_file = self._attempt_file(final, m)
                prompt = self.build_prompt(m, template or phase, phase, ctx, out_file)
                prompt_file = out_file.with_suffix(".prompt.md")
                prompt_file.write_text(prompt, encoding="utf-8")
                try:
                    attempt = self.count_call(m, key=key, path=out_file, labor_phase=labor_phase,
                                              active=active, retry=i - 1)
                except MemberBudget as e:
                    self.mark_absent(m, str(e))
                    self.record(key, m, phase, False, None, out_file, elapsed, error=str(e))
                    return None
            self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：开始（{'续接会话' if session else '新会话'}，"
                     f"第 {i} 次）")
            resumed = bool(session)
            spec = self._spec(m, key, phase, prompt, prompt_file, out_file, session, out_file.stem, task_id=tid)
            spec.resolved_model = locked
            result = self._metered_call(attempt, member, spec)
            locked = result.usage.get("resolved_model", locked)
            elapsed += result.elapsed
            session = self._session_result(scope, result, session)
            if result.ok:
                break
            self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：失败（{result.error[:200]}）")
            if not result.retryable:  # 额度用完之类，重试只是白白试探
                break
            if resumed and result.resume_failed and not fresh_retry:
                # 明确续接失败才额外尝试一次。可写任务若已有改动或现场不完整，交主人核实。
                if active:
                    after = snapshot.take(self.project, watch=ctx["watch"], exclude=[str(self.t.dir)])
                    delta = snapshot.diff(active["before"], after)
                    if (delta.get("truncated") or snapshot.all_touched(delta) or out_file.exists()
                            or after["kind"] == "none" or after["kind"] != active["before"]["kind"]):
                        break
                    active["stage"] = "retry_session"
                    self.save()
                tries += 1
                fresh_retry = True
            if i < tries and self.registry.models[m].interface in ("openai-api", "anthropic-api", "magpie"):
                time.sleep(min(8, 2 ** min(i - 1, 3)))
            session = None  # 重试一律新开会话
        if not result.ok:
            self.mark_absent(m, f"{PHASE_INFO[phase]['name']}时调用失败：{result.error[:300]}")
            self.record(key, m, phase, False, None, out_file, elapsed, error=result.error[:1000],
                        extra={"usage": result.usage})
            return None

        prompt_file = out_file.with_suffix(".prompt.md")
        draft_digest = None
        if text_only:
            draft_digest = active.get("draft_digest") if fixing else materials.digest(result.text)
        if text_only and fixing:
            # 中断前已确认原稿不合格，恢复时不可把事后换入的文件重新解析成有效计划或审查结论。
            data, errors, warns = None, active.get("errors") or ["原稿需补交"], []
        else:
            data, errors, warns = self._read_output(phase, out_file, result.text, member=m, peers=peers,
                                                    stdout=stdout and not fixing)
        if fixing and errors:
            errors = active.get("errors") or errors
        fixes = active.get("fixes", 0) if active else 0
        if active and (data is None or errors) and not fixing:
            active.update(stage="fix", errors=errors, elapsed=elapsed, usage=result.usage, raw=result.raw_file,
                          draft_digest=draft_digest)
            self.save()
        draft = out_file
        fix_limit = int(self.cfg.get("invalid_json_retries", 1)) + int(bool(active and active.get("extra_fix")))
        while (data is None or errors) and fixes < fix_limit:
            fixes += 1
            self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：JSON 不合格，要求补交（{'; '.join(errors)[:200]}）")
            fix_out = out_file.with_name(out_file.stem + f".fix{fixes}.md")
            if text_only:
                previous = materials.draft_text(draft, draft_digest, limit, repair=True)
                previous = materials.bounded(previous, limit // 3)
                # 校验错误可能带有模型返回的任意内容，避免从错误信息绕过材料过滤。
                fix_prompt = render("fix_json_stdout", errors="请按本阶段格式核对必填字段、枚举值和 JSON 语法。",
                                    draft=previous or "（原稿不可安全引用，请根据下方材料补交）",
                                    phase_name=PHASE_INFO[phase]["name"])
                # 先扣除补交说明和原稿，让内联逻辑按剩余额度为交付要求、授权差异留位。
                context = self.build_prompt(m, template or phase, phase, ctx, fix_out,
                                            reserved_chars=len(fix_prompt) + 1)
                fix_prompt = materials.bounded(fix_prompt + "\n" + context, limit)
            elif stdout:
                previous = draft.read_text(encoding="utf-8", errors="replace") if draft.is_file() else ""
                fix_prompt = render("fix_json_stdout", errors=bullet(errors), draft=previous,
                                    phase_name=PHASE_INFO[phase]["name"])
            else:
                if out_file.exists():
                    shutil.copyfile(out_file, fix_out)
                fix_prompt = render("fix_json", errors=bullet(errors), output_file=fix_out,
                                    phase_name=PHASE_INFO[phase]["name"], prompt_file=prompt_file)
            fix_file = fix_out.with_suffix(".prompt.md")
            fix_file.write_text(fix_prompt, encoding="utf-8")
            try:
                attempt = self.count_call(m, key=key, path=fix_out, labor_phase=labor_phase, fix=fixes,
                                          active=active if phase == "execute" else None)
            except BudgetExceeded:
                if scope is None or (stdout and locked and phase != "execute"):
                    pending = dict(key=key, member=m, stage="fix", file=str(draft), elapsed=elapsed,
                                   usage=result.usage, raw=result.raw_file, errors=errors,
                                   fixes=fixes - 1, extra_fix=fresh_retry, draft_digest=draft_digest)
                    with self.mutex:
                        if scope is None:
                            self.st["pending_read_fix"] = pending
                        else:
                            self.st.setdefault("pending_gateway_fixes", {})[key] = pending
                        self.save()
                raise
            except MemberBudget as e:
                self.mark_absent(m, str(e))
                break
            spec = self._spec(m, key, phase, fix_prompt, fix_file, fix_out, session, fix_out.stem, task_id=tid)
            spec.is_fix = True
            spec.resolved_model = locked
            r2 = self._metered_call(attempt, member, spec)
            elapsed += r2.elapsed
            session = self._session_result(scope, r2, session)
            if not r2.ok and not r2.retryable:
                self.mark_absent(m, r2.error or "补交失败，不能重试")
                self.record(key, m, phase, False, None, fix_out if fix_out.exists() else draft,
                            elapsed, error=r2.error, extra={"usage": result.usage})
                return None
            if spec.session_id and r2.resume_failed and not fresh_retry:
                fresh_retry = True
                fix_limit += 1
                if active:
                    active["extra_fix"] = True
                    self.save()
                continue
            if r2.ok:
                data, errors, warns = self._read_output(phase, fix_out, r2.text, from_fix=True, member=m,
                                                        peers=peers, stdout=stdout)
                if stdout:
                    draft = fix_out
                    if text_only:
                        draft_digest = materials.digest(r2.text)
                if active and errors:
                    active["errors"] = errors
                    if text_only:
                        active.update(file=str(draft), draft_digest=draft_digest)
                if data is not None and not errors:
                    out_file = fix_out
            if phase == "finalize" and fix_out.is_file() and not draft.is_file():
                draft = fix_out
        if data is None or errors:
            out_file = draft
            self.warn(f"{self.disp(m)} 的{PHASE_INFO[phase]['name']}发言格式不合格：{'; '.join(errors)[:300]}"
                      f"（[发言]({self.t.rel(out_file)})）")
            self.record(key, m, phase, False, None, out_file, elapsed, error="; ".join(errors),
                        extra={"bad_json": True, "usage": result.usage})
            self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：失败（JSON 不合格，补交用尽）")
            return None
        if phase in ("propose", "vote") and data.get("status") == "blocked":
            return self._record_blocked(key, m, phase, data, out_file, elapsed,
                                        {"usage": result.usage, "raw": result.raw_file})
        # The host supplies attribution after validation. The unmodified attempt is retained.
        if phase == "propose":
            details = reports.identity_text(reports.identity(self.registry.models[m].settings, phase, result.usage))
            text = out_file.read_text(encoding="utf-8", errors="replace")
            self._publish_text(final, f"> 提案 · {self.disp(m)} · {details}\n\n{text}")
        elif stdout:
            self._publish_text(final, out_file.read_text(encoding="utf-8"))
        else:
            shutil.copyfile(out_file, final)
        extra = {"usage": result.usage, "raw": result.raw_file, "attempt_file": str(out_file)}
        if text_only:
            extra["stdout_digest"] = draft_digest
        self.record(key, m, phase, True, data, final, elapsed, warns, extra=extra)
        self.log(f"{self.disp(m)} · {PHASE_INFO[phase]['name']}：完成（{elapsed:.0f}s）{data.get('summary', '')[:80]}")
        return data

    def _call_member(self, member: Member, spec: CallSpec) -> CallResult:
        try:
            entry = self.registry.models.get(member.id)
            if entry is None:
                # 替身的内部 ID 可与调度名不同，仍按登记的线路执行风险策略。
                mid = next((mid for mid, runner in self.runners.items() if runner is member), None)
                entry = self.registry.models.get(mid)
            mc = entry.settings if entry is not None else getattr(member, "cfg", {})
            name = spec.resolved_model or per_kind(mc.get("model"), spec.kind, "")
            hits = magpie.assess(mc, name, magpie.policy(self.cfg))
            for hit in hits:
                self._proxy_risk(dict(hit, member=entry.id if entry else member.id))
            if hits and not hits[0]["allowed"]:
                return CallResult(False, error=magpie.describe(hits[0]), retryable=False, usage={"proxy_risks": hits})
            if isinstance(member, LaborMember):
                result = member.call(spec, write=spec.writable)
            else:
                result = member.call(spec)
            if (result.usage or {}).get("out_of_bounds"):
                detail = f"⚠越界：{self.disp(member.id)} 在 {spec.key} 里写了工作目录以外的文件。"
                self.warn(detail)
                if self.st["policy"] == "auto":
                    self.st.setdefault("readonly_violations", []).append(detail)
                    self.save()
            return result
        except magpie.GatewayError as e:
            return CallResult(False, error=str(e), retryable=False)
        except OSError as e:
            return CallResult(False, error=f"成员调用出错：{e}", retryable=False)

    @staticmethod
    def _publish_text(path: Path, text: str) -> None:
        # 同目录原子替换，不跟随模型预先放置的同名文件链接。
        f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
        try:
            with f:
                f.write(text)
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)

    def _read_output(self, phase: str, out_file: Path, text: str, *,
                     from_fix: bool = False, member: str | None = None, peers: list | None = None,
                     stdout: bool = False) -> tuple[dict | None, list, list]:
        if stdout:
            self._publish_text(out_file, text)
            return self.parse(phase, text, member, peers)
        best = (None, ["没有找到合法的 json 代码块"], [])
        original = ""
        if out_file.exists():
            original = out_file.read_text(encoding="utf-8", errors="replace")
            best = self.parse(phase, original, member, peers)
            if best[0] is not None and not best[1]:
                return best
            if not from_fix and best[0] is None and re.search(r"(?im)^[ \t]*`{3,}[ \t]*jsonc?\b", original):
                return best
        if text:
            alt = self.parse(phase, text, member, peers)
            if alt[0] is not None and not alt[1]:
                # 首次回复不能抹去文件中的否决或阻塞问题。补交时文件可能仍是原来的错误副本。
                if (phase == "review" and not from_fix and best[0] and alt[0]["verdict"] == "pass"
                        and (best[0].get("verdict") == "fail" or has_blocking_issue(best[0]))):
                    return best
                if not out_file.exists():
                    out_file.write_text(text, encoding="utf-8")
                else:  # 文件里的 JSON 不合格、最后回复里的合格：附上，让人读的记录和调度器用的数据一致
                    extra = "\n\n---\n\n（以下是它最后回复的内容，调度器以这里的 json 为准）\n\n" + text + "\n"
                    # 回复可能只带裸 JSON，重新读取时不能再选中旧代码块。
                    if extract_json(original + extra) != extract_json(text):
                        extra += "\n```json\n" + json.dumps(alt[0], ensure_ascii=False, indent=2) + "\n```\n"
                    with open(out_file, "a", encoding="utf-8") as f:
                        f.write(extra)
                return alt
            if best[0] is None:
                best = alt
        return best

    def parallel(self, jobs: list[tuple]) -> dict[str, dict | None]:
        blind = bool(jobs and jobs[0][1] == "propose")
        if blind:
            self._blind_notes = []
        try:
            return self._run_jobs(jobs)
        finally:
            # 线程池退出后所有写入者都已结束，预算中断也要公布整轮告警。
            if blind:
                notes, self._blind_notes = self._blind_notes, None
                if notes:
                    self.t.note("\n".join(sorted(notes)))

    def _run_jobs(self, jobs: list[tuple]) -> dict[str, dict | None]:
        out: dict[str, dict | None] = {}
        if not self.cfg.get("parallel", True) or len(jobs) <= 1:
            for job in jobs:
                out[job[0]] = self.invoke(*job)
            return out
        budget_err = None
        # 并行时各家同时在跑，单个调用的前后快照分不清是谁改的；改成整轮统一拍一次
        label = PHASE_INFO[jobs[0][1]]["name"] + "（多家并行，无法区分修改者）"
        self.cancel_queue.clear()
        with self.readonly_check(label), ThreadPoolExecutor(max_workers=min(self.max_parallel, len(jobs))) as ex:
            futs = {ex.submit(self.invoke, *job, guard_project=False): job[0] for job in jobs}
            # Windows 的 Ctrl+C 先到主线程，退出线程池之前要先通知正排队的工作线程。
            try:
                while futs:
                    completed, _ = wait(futs, timeout=0.5, return_when=FIRST_COMPLETED)
                    for f in completed:
                        m = futs.pop(f)
                        try:
                            out[m] = f.result()
                        except BudgetExceeded as e:
                            budget_err = e
                            out[m] = None
                        except Exception as e:  # noqa: BLE001
                            out[m] = None
                            self.mark_absent(m, f"调度器调用它时出错：{type(e).__name__}：{e}")
            except KeyboardInterrupt:
                self.cancel_queue.set()
                for future in futs:
                    future.cancel()
                raise
        # 等所有并行调用都结束后再处理预算暂停。
        if budget_err:
            raise budget_err
        return out

    def _format_round_line(self, m: str, d: dict | None, r: dict | None) -> str:
        if d and r:
            extra = ""
            if d.get("vote"):
                vote_text = {"agree": "同意", "amend": "修改后同意", "dissent": "反对"}.get(d["vote"], d["vote"])
                extra = f" **{vote_text}**"
            details = reports.identity_text(reports.result_identity(self.cfg, r))
            return (f"- **{self.disp(m)}**{extra}（{r['elapsed']}s）[发言]({self.t.rel(self.t.path(r['file']))}) · {details}："
                    f"{d.get('summary', '')}")
        why = (r or {}).get("error") or self.st["absent"].get(m, "没有有效发言")
        return f"- **{self.disp(m)}**：没有有效发言（{why[:200]}）"

    def note_round(self, heading: str, results: dict[str, dict | None], prefix: str) -> None:
        lines = []
        for m, d in results.items():
            r = next((rv for k, rv in self.st["results"].items() if k.startswith(prefix) and rv["member"] == m), None)
            lines.append(self._format_round_line(m, d, r))
        self.t.note("\n".join(lines), heading=heading)

    def _note_phase_round(self, phase_key: str, heading: str, results: dict[str, dict | None],
                          prefix: str, *, mark_done: bool = True) -> None:
        """首次记账写完整小节标题；同阶段续跑不再重复标题，但补记恢复成员新增的有效发言。"""
        noted_rounds = self.st.setdefault("noted_rounds", [])
        noted_members = self.st.setdefault("noted_members", {})
        if phase_key not in noted_rounds:
            self.note_round(heading, results, prefix)
            if mark_done:
                noted_rounds.append(phase_key)
                sigs: dict[str, str] = {}
                for m, d in results.items():
                    r = next((rv for k, rv in self.st["results"].items()
                              if k.startswith(prefix) and rv["member"] == m), None)
                    if d and r:
                        sigs[m] = f"ok:{r.get('time', '')}:{r.get('file', '')}"
                    else:
                        sigs[m] = "fail"
                noted_members[phase_key] = sigs
                self.save()
            return
        sigs = noted_members.setdefault(phase_key, {})
        new_lines = []
        for m, d in results.items():
            r = next((rv for k, rv in self.st["results"].items() if k.startswith(prefix) and rv["member"] == m), None)
            if d and r:
                sig = f"ok:{r.get('time', '')}:{r.get('file', '')}"
                if sigs.get(m) != sig:
                    new_lines.append(self._format_round_line(m, d, r))
                    sigs[m] = sig
        if new_lines:
            self.t.note("\n".join(new_lines))
            self.save()

    # ================================================================ 主人
    def pend(self, kind: str, text: str, options: list[str] | None = None, resume: str | None = None,
             *, task: str | None = None, mismatch: bool = False, retry_review: bool = False,
             skipped_dependency: str | None = None) -> None:
        with self.mutex:
            self.st["pending_human"] = {"kind": kind, "text": text, "options": options or [],
                                        "resume": resume or self.st["phase"], "since": stamp()}
            if task:
                self.st["pending_human"]["task"] = task
            if mismatch:
                self.st["pending_human"]["execution_mismatch"] = True
            if kind == "task_blocked":
                self.st["pending_human"].update(retry_review=retry_review, skipped_dependency=skipped_dependency)
            self.st["phase"] = "await_human"
        opts = ("\n\n选项：\n" + "\n".join(f"- {o}" for o in options)) if options else ""
        self.t.note(f"{text}{opts}\n\n回复方式：\n```\n{reply_hint(kind, self.t.dir.name)}\n```",
                    heading=f"⏸ 等待主人：{KIND_TEXT.get(kind, kind)}")
        self.save()
        self.notify(f"等待主人：{KIND_TEXT.get(kind, kind)}", text)

    def resolve(self, action: str, text: str = "") -> str:
        """主人回复。action：approve / answer / reject / skip。返回说明文字。"""
        p = self.st.get("pending_human")
        if not p:
            raise SystemExit("这个议题现在没有等待主人处理的事。")
        kind, resume = p["kind"], p.get("resume") or "propose"
        text = (text or "").strip()
        hint = reply_hint(kind, self.t.dir.name)
        if action not in REPLY_ACTIONS.get(kind, ()) or (action in ("answer", "reject") and not text):
            raise SystemExit(f"操作不适用或缺少回复内容。请使用：\n{hint}")
        if kind == "scope_violation" and not p.get("task") and action == "skip":
            raise SystemExit("只读越界没有关联任务，请使用 approve 或 answer。")
        if action == "skip" and text:
            raise SystemExit(f"跳过任务不接受附言。请使用：\n{hint}")
        if kind == "members" and text != "重试":
            raise SystemExit(f"恢复成员请明确回复“重试”。\n{hint}")
        if kind == "budget":
            try:
                add = int(text) if re.fullmatch(r"[0-9]+", text) else 0
            except ValueError:
                add = 0
            if add <= 0:
                raise SystemExit(f"追加次数必须是正整数。\n{hint}")
        choose_chair = False
        if kind == "escalation":
            choose_chair = text in {"按主席计划", "按主席的来", "就这样", "同意", "可以"}
            choice = re.fullmatch(r"(?:选\s*)?([A-Za-z])[.。]?", text)
            if choice:
                letter = choice[1].upper()
                opt = next((s for s in p.get("options", []) if s.startswith(letter + ".")), None)
                if letter == "A":
                    choose_chair = True
                elif opt:
                    text = f"选 {opt}"
                else:
                    raise SystemExit(f"没有这个裁决选项。\n{hint}")
        if kind in ("approve_task", "task_blocked", "human_task", "local_review") or (kind == "scope_violation" and p.get("task")):
            tid = p.get("task")
            if tid not in self.st["tasks"]:
                raise SystemExit("待办缺少有效的任务编号，未记录回复。")
            t = self.st["tasks"][tid]
        self.st["human_inputs"].append({"time": stamp(), "kind": kind, "action": action, "text": text,
                                        "about": p.get("text", "")[:1500]})
        msg = ""
        if kind == "scope_violation":
            msg = "已确认只读阶段的改动，继续推进。"
            if p.get("task"):
                if text:
                    t.setdefault("human_notes", []).append(text)
                if action == "skip":
                    t["status"] = "skipped"
                    msg = f"已跳过任务 {tid}。"
                elif t["reviews"][-1]["verdict"] == "fail":
                    self._after_failed_review(t)
                    msg = f"任务 {tid} 已确认越界，按审查意见处理。"
                elif action == "answer":
                    t.update(status="pending", review_skip=[], attempt_base=t["attempt"])
                    msg = f"任务 {tid} 按主人指示重做。"
                else:
                    t["status"] = "done"
                    msg = f"已放行任务 {tid}。"
            self._go(resume)
        elif kind == "local_review":
            passed = action == "approve"
            t.setdefault("reviews", []).append({"attempt": t["attempt"], "reviewer": "human",
                                                "verdict": "pass" if passed else "fail", "note": text})
            t.setdefault("human_notes", []).append(text or "主人已在本地核验通过")
            if passed:
                t["status"] = "done"
                msg = f"任务 {tid} 经主人本地核验通过。"
            else:
                t.pop("last_review_file", None)
                t.update(status="rework", review_skip=[], attempt_base=t["attempt"])
                msg = f"任务 {tid} 已打回重做，完成后须重新核验。"
            self._go("execute")
        elif kind == "approve_plan":
            if action == "approve":
                self.init_tasks()
                self._go("execute")
                msg = "已批准计划，开始执行。"
            else:
                self.st["revision"] += 1
                self.st["vote_revisions"] = 0
                self._go("synthesize")
                msg = "已打回，主席会按主人意见修订计划。"
        elif kind in ("questions", "escalation"):
            if choose_chair:
                msg = "已裁决：按主席计划。"
                self._consensus_reached(by_human=True)
            else:
                self.st["revision"] += 1
                self.st["vote_revisions"] = 0
                self._go("synthesize")
                msg = "已记下，主席会据此修订。"
        elif kind == "members":
            self.st["absent"] = {}
            self._go(restore_member_wait(self.st, p))
            msg = "已清除缺席标记，重试所有成员。"
        elif kind == "budget":
            # 已在写入主人记录之前校验正整数。
            self.st["max_calls"] = int(self.st.get("max_calls", 40)) + add
            self._go(resume)
            msg = f"调用上限提高到 {self.st['max_calls']}。"
        elif kind in ("approve_task", "task_blocked", "human_task"):
            retry_review = False
            dep = None
            if kind == "task_blocked" and p.get("execution_mismatch"):
                # 只有主人明确回复后才归档现场，避免复用旧的尝试编号或再次进入同一待办。
                active = self.st.pop("active_execution")
                self.st.setdefault("archived_executions", []).append(active)
                match = re.fullmatch(r"execute:(.+):a([0-9]+)", active.get("key", ""))
                if match and match[1] == tid:
                    t["attempt"] = max(t["attempt"], int(match[2]))
            elif kind == "task_blocked" and action == "answer":
                retry_review = p["retry_review"] if "retry_review" in p else _legacy_review_wait(t)
                dep_id = p.get("skipped_dependency", t.get("skipped_dependency"))
                if dep_id in t["depends"] and self.st["tasks"].get(dep_id, {}).get("status") == "skipped":
                    dep = self.st["tasks"][dep_id]
            _clear_block(t)
            if action == "skip":
                t["status"] = "skipped"
                msg = f"已跳过任务 {tid}。"
            elif kind == "approve_task":
                t["approved"] = True
                if text:
                    t.setdefault("human_notes", []).append(text)
                msg = f"任务 {tid} 开工。"
            elif kind == "human_task":
                t["status"] = "done"
                t.setdefault("human_notes", []).append(text or "主人已完成")
                msg = f"任务 {tid} 记为主人已完成。"
            elif retry_review:
                t.update(status="reviewing", review_skip=[])
                t.setdefault("human_notes", []).append(text)
                msg = f"任务 {tid} 只重新审查，保留执行结果。"
            elif dep:
                _clear_block(dep)
                dep.update(status="pending", approved=False, review_skip=[], attempt_base=dep["attempt"])
                dep.setdefault("human_notes", []).append(text)
                msg = f"恢复前置任务 {dep['id']}，完成后再继续 {tid}。"
            else:
                t["status"] = "pending"
                t["review_skip"] = []
                t["attempt_base"] = t.get("attempt", 0)
                t.setdefault("human_notes", []).append(text)
                msg = f"任务 {tid} 按主人指示重做。"
            self._go("execute")
        else:
            self._go(resume)
        if self.st["phase"] == "await_human" and self.st.get("pending_human") is p:
            self.st["pending_human"] = None
        self.t.note(f"主人（{action}）：{text or '（无附言）'} → {msg}", heading=f"主人回复：{KIND_TEXT.get(kind, kind)}")
        self.save()
        return msg

    def _go(self, phase: str) -> None:
        self.st["pending_human"] = None
        self.st["phase"] = phase

    def notify(self, subject: str, body: str) -> None:
        n = self.cfg.get("notify", {}) or {}
        if not n.get("email"):
            return
        script = expand(n.get("mail_script", ""))
        try:
            f = self.t.path("通知正文.txt")
            f.write_text(f"议题：{self.st['title']}\n目录：{self.t.dir}\n\n{body}\n", encoding="utf-8")
            run_process(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                         "-Subject", f"{self.team_name}：{subject}", "-BodyFile", str(f)], timeout=120)
        except Exception:  # noqa: BLE001
            pass

    # ================================================================ 力工
    def labor_full(self, phase: str) -> bool:
        usage = self.st.get("labor_usage", {})
        total, used = sum(usage.values()), usage.get(phase, 0)
        return total >= int(self.labor.cfg.get("max_total", 10)) or used >= int(self.labor.cfg.get("max_per_phase", 3))

    def run_labor_requests(self, phase: str, results: dict[str, dict | None]) -> None:
        if phase not in ("propose", "critique"):
            if any(d and d.get("labor_requests") for d in results.values()):
                self.t.note("- 本阶段不处理力工请求。")
            return
        if not self.assist_enabled:
            return
        reqs = [(m, r) for m, d in results.items() if d for r in d.get("labor_requests", [])]
        if not reqs:
            return
        lines = []
        try:
            self._dispatch_labor(phase, reqs, lines)
        finally:
            if lines:
                self.t.note("\n".join(lines), heading="力工")

    def _dispatch_labor(self, phase: str, reqs: list[tuple[str, dict]], lines: list[str]) -> None:
        for m, r in reqs:
            lkey = f"{phase}:{m}:" + hashlib.sha1(r["prompt"].encode("utf-8")).hexdigest()[:10]
            if any(x.get("key") == lkey for x in self.st["labor"]):
                continue
            wid = r["worker"]
            if wid:
                mid = self.canonical(wid)
                if mid not in self.registry.workers:
                    mid = self.canonical("labor:" + wid.removeprefix("labor:"))
            else:
                mid = next((w for w in self.registry.workers if self.usable(w)
                            and r["kind"] in self.registry.models[w].capabilities), None)
            reason = ""
            if mid not in self.registry.workers:
                reason = f"找不到可用力工 {wid}" if wid else f"找不到支持 {r['kind']} 模式的可用力工"
            elif not self.usable(mid):
                limit = self.registry.models[mid].settings.get("max_calls")
                if limit is not None and self.st["counters"]["members"].get(mid, 0) >= limit:
                    reason = f"力工 {mid} 已到本议题个人调用上限 {limit}"
                else:
                    reason = f"力工 {mid} 不可用"
            elif r["kind"] not in self.registry.models[mid].capabilities:
                reason = f"力工 {mid} 不支持 {r['kind']} 模式"
            elif self.labor_full(phase):
                reason = "超出力工限额"
            if reason:
                self.st["labor"].append({"key": lkey, "n": len(self.st["labor"]) + 1, "phase": phase, "requester": m,
                                         "kind": r["kind"], "ok": False, "ran": False, "why": r["why"],
                                         "file": "", "skipped": reason})
                lines.append(f"- {self.disp(m)} 的请求没执行（{reason}）：{r['prompt'][:80]}")
                continue
            n = len(self.st["labor"]) + 1
            f = self.t.path("力工", f"L{n}_{phase}_{m}.md")
            entry = {"key": lkey, "n": n, "phase": phase, "requester": m, "kind": r["kind"],
                     "worker": mid, "ok": False, "ran": True, "counted": True, "file": str(f),
                     "why": r["why"], "error": "已派发，未收到完整结果"}
            read = r["kind"] == "read"
            prompt = render("labor_read" if read else "labor_text", title=self.st["title"], requester=self.disp(m),
                            why=r["why"], prompt=r["prompt"], project_dir=self.project)
            target = self.registry.models[mid]
            if not read and (target.capabilities == {"text"} or target.interface == "magpie"):
                prompt = materials.bounded(materials.prose(prompt), target.settings.get(
                    "inline_max_chars", materials.DEFAULT_LIMIT))
            if read and self._stdout_delivery(mid, "assist_read"):
                prompt += "\n" + render("deliver_stdout")
            pf = f.with_suffix(".prompt.md")
            pf.write_text(prompt, encoding="utf-8")
            spec = self._spec(mid, f"labor:{lkey}", "assist", prompt, pf, f, None, f.stem)
            spec.add_dirs = []
            if read:
                spec.phase = "assist_read"
            label = mid.removeprefix("labor:")
            with self.readonly_check(f"只读力工 L{n}"):
                attempt = self.count_call(mid, key=spec.key, path=f, labor_phase=phase, request=entry)
                self.log(f"力工 {label} · 资料：开始（L{n}，{r['kind']}）")
                res = self._metered_call(attempt, self.runners[mid], spec)
            ok, text, model, err = res.ok, res.text, (res.usage or {}).get("model", ""), res.error
            f.write_text(f"# 力工 L{n}\n\n- 请求方：{self.disp(m)}（{phase}）\n- 理由：{r['why'] or '（没写）'}\n"
                         f"- 方式：{r['kind']} | 力工：{r['worker'] or '默认'} | 模型：{model or '?'} | "
                         f"状态：{'完成' if ok else '失败：' + err[:300]}\n\n## 请求\n\n{r['prompt']}\n\n"
                         f"## 回复（不可信，引用前请核实）\n\n{text}\n", encoding="utf-8")
            entry.update(model=model, ok=ok, error=err)
            self.log(f"力工 {label} · 资料：{'完成' if ok else '失败'}（L{n}）")
            lines.append(f"- L{n}：{self.disp(m)} 请求（{r['kind']}，{model or '?'}）→ "
                         f"{'完成' if ok else '失败'} [记录]({self.t.rel(f)})")
            self.save()
            if self.st.get("readonly_violations"):
                break

    # ================================================================ 阶段
    def phase_propose(self) -> None:
        if not self.has_quorum("propose"):
            return
        avail = self.available()
        ctx = {"member_ids": " / ".join(avail), "round_members": avail, "round_chair": self.chair(),
               "mode_note": ("本议题只讨论、不执行：第 5 条改为给出行动建议，tasks 可以留空。" if self.mode == "discuss"
                             else "本议题讨论通过后会分工执行，请把任务拆到可以独立验收的粒度。")}
        res = self.parallel([(m, "propose", f"propose:{m}", ctx, f"发言/propose_{m}.md") for m in avail])
        if self.pause_readonly():
            return
        ok = {m: d for m, d in res.items() if d}
        self._note_phase_round("propose", "第 1 步 · 各自出方案（盲写）", res, "propose:", mark_done=len(ok) >= 2)
        if len(ok) < 2:
            return self.pend("members", "有效方案不足两份，没法协商。看账本里各家的失败原因。", resume="propose")
        self.run_labor_requests("propose", ok)
        if self.pause_readonly():
            return
        self.st["phase"] = "critique" if self.cfg.get("critique", True) else "synthesize"

    def _submitted(self) -> list[str]:
        return [m for m in self.registry.brains if self.st["results"].get(f"propose:{m}", {}).get("ok")]

    def _critique_assignments(self, submitted: list[str], online: list[str]) -> dict:
        if "critique_assignments" not in self.st:
            n = len(submitted)
            k = self.cfg.get("critique_peers")
            if k is None:
                k = n - 1 if n <= 4 else 2
            k = n - 1 if k == "all" else min(k, n - 1)
            table = {m: (submitted * 2)[i + 1:i + 1 + k] for i, m in enumerate(submitted)}
            # 已知缺席在首批调用前补齐，一位评审者只收一批。
            covered = {target for m in online for target in table.get(m, [])}
            for target in submitted:
                if target not in covered:
                    chosen = min((m for m in online if m != target), key=lambda m: len(table.get(m, [])), default=None)
                    if chosen:
                        table.setdefault(chosen, []).append(target)
            self.st["critique_assignments"] = table
            self.save()
        return self.st["critique_assignments"]

    def _critique_gaps(self, submitted: list[str]) -> list[str]:
        covered = {r["of"] for _, rec in self.results_of("critique:")
                   for r in (rec.get("data") or {}).get("reviews", [])
                   if isinstance(r, dict) and r.get("of") in submitted and r["of"] != rec["member"]}
        return [m for m in submitted if m not in covered]

    def phase_critique(self) -> None:
        if not self.has_quorum("critique"):
            return
        submitted = self._submitted()
        online = self.available()
        table = self._critique_assignments(submitted, online)
        absent_text = self.member_list(m for m in self.registry.brains if m not in submitted)
        missing = [m for m in submitted if m not in online]
        if missing:
            note = f"已提交方案但本轮缺席互评：{self.member_list(missing)}（仍须评审其方案）"
            absent_text = note if absent_text == "无" else f"{absent_text}；{note}"
        ctx = {"proposal_files": self.files_block(("propose:",)), "absent_members": absent_text}

        def job(m, targets, suffix=""):
            details = dict(ctx, review_targets=self.member_list(targets), assigned_peers=targets)
            key = f"critique:{m}" + (f":{suffix}" if suffix else "")
            return (m, "critique", key, details, f"发言/critique_{m}{suffix}.md")

        res = self.parallel([job(m, table[m]) for m in online if table.get(m)])
        if self.pause_readonly():
            return
        self._note_phase_round("critique", "第 2 步 · 交叉评审", res, "critique:")
        # 只有开跑后才发现的缺席才需额外请求。补派也先冻结，重启复用相同 key。
        rounds = self.st.setdefault("critique_supplements", [])
        for index in range(len(submitted) + 1):
            gaps = self._critique_gaps(submitted)
            if not gaps:
                break
            if index == len(rounds):
                loads = {m: len(table.get(m, [])) for m in self.registry.brains}
                for batch in rounds:
                    for m, targets in batch.items():
                        loads[m] = loads.get(m, 0) + len(targets)
                batch = {}
                for target in gaps:
                    eligible = (m for m in online if m != target and self.usable(m) and (m not in res or res[m])
                                and target not in table.get(m, []) and not any(target in b.get(m, []) for b in rounds))
                    chosen = min(eligible, key=loads.get, default=None)
                    if chosen:
                        batch.setdefault(chosen, []).append(target)
                        loads[chosen] += 1
                if not batch:
                    break
                rounds.append(batch)
                self.save()
            suffix = f".extra{index + 1}"
            self.parallel([job(m, targets, suffix) for m, targets in rounds[index].items() if self.usable(m)])
            if self.pause_readonly():
                return
        gaps = self._critique_gaps(submitted)
        if gaps and self.st.get("critique_uncovered") != gaps:
            self.warn("以下方案无人完成独立交评，请主席核实：" + self.member_list(gaps))
        self.st["critique_uncovered"] = gaps
        # 续跑时可能跳过整轮补派，仍从已落盘的有效评审中收集请求，由派发端按 lkey 去重。
        requests = {}
        for _, rec in self.results_of("critique:"):
            items = (rec.get("data") or {}).get("labor_requests", [])
            if items:
                requests.setdefault(rec["member"], {"labor_requests": []})["labor_requests"].extend(items)
        self.run_labor_requests("critique", requests)
        if not self.pause_readonly():
            self.st["phase"] = "synthesize"

    def member_list(self, members) -> str:
        return "、".join(f"{m}（{self.disp(m)}）" for m in members) or "无"

    def participation_block(self) -> str:
        lines = ["实际参与核对的成员（调度器记录）。列举提案时请保留具体型号、思考强度和来源，勿用成员 ID 充当型号。"]
        if self.st.get("critique_uncovered"):
            lines.append("- 未被独立交评覆盖的方案：" + self.member_list(self.st["critique_uncovered"]))
        stages = [("propose:", "提案"), ("critique:", "交叉评审")]
        for rev in range(self.st["revision"] + 1):
            if any(k.startswith(f"vote:r{rev}:") for k in self.st["results"]):
                stages.append((f"vote:r{rev}:", f"第 {rev + 1} 版表决"))
        missing = {m: [] for m in self.st["absent"]}
        for prefix, label in stages:
            participants = {r["member"] for _, r in self.results_of(prefix)}
            if prefix == "critique:" and not participants and not self.cfg.get("critique", True):
                lines.append("- 交叉评审：已跳过")
                continue
            descriptions = []
            for _, rec in sorted(self.results_of(prefix), key=lambda pair: pair[1]["member"]):
                details = reports.identity_text(reports.result_identity(self.cfg, rec))
                descriptions.append(f"{self.disp(rec['member'])} · {details}")
            lines.append(f"- {label}：" + "、".join(descriptions or ["无"]))
            exempt: set[str] = set()
            if prefix.startswith("vote:r"):
                rev_num = int(prefix[6:-1])
                synth = self.st["results"].get(f"synthesize:r{rev_num}", {})
                author = synth.get("member")
                if not author and rev_num == self.st.get("revision"):
                    author = self.st.get("plan_author")
                if author:
                    exempt.add(author)
            for m in missing:
                if m not in participants and m not in exempt:
                    missing[m].append(label)
        planned = {t.get("id"): t for t in ((self.st.get("plan") or {}).get("tasks") or []) if isinstance(t, dict)}
        task_executors: dict[str, set[str]] = {}
        task_reviewers: dict[str, set[str]] = {}
        task_exec_attempts: dict[tuple[str, int], set[str]] = {}
        task_review_attempts: dict[tuple[str, int], set[str]] = {}
        for tid, task in self.st["tasks"].items():
            orig = planned.get(tid, {})
            executors = {e.get("executor") for e in task.get("history", [])}
            reviewers = {r.get("reviewer") for r in task.get("reviews", [])}
            task_executors[tid] = executors
            task_reviewers[tid] = reviewers
            for entry in task.get("history", []):
                attempt = int(entry.get("attempt") or 0)
                if entry.get("executor"):
                    task_exec_attempts.setdefault((tid, attempt), set()).add(entry["executor"])
                review = next((r for r in task.get("reviews", []) if r["attempt"] == attempt), None)
                who = self.disp(review["reviewer"]) + " " + review["verdict"] if review else "未核验"
                lines.append(f"- {tid} 第 {attempt} 次执行：{self.disp(entry['executor'])}（{entry['status']}），审查：{who}")
            for rv in task.get("reviews", []):
                rv_att = int(rv.get("attempt") or 0)
                if rv.get("reviewer"):
                    task_review_attempts.setdefault((tid, rv_att), set()).add(rv["reviewer"])
            if not task.get("history"):
                lines.append(f"- {tid}：{TASK_STATUS_TEXT.get(task['status'], task['status'])}，无成员执行或审查记录")
            for m in missing:
                if orig.get("owner") == m and m not in executors:
                    missing[m].append(f"{tid} 执行")
                if orig.get("reviewer") == m and m not in reviewers:
                    missing[m].append(f"{tid} 审查")
        fin_rec = self.st["results"].get("finalize", {})
        failed_sources = [
            (key, rec.get("member")) for key, rec in self.st["results"].items() if not rec.get("ok")
        ] + [
            (str(item.get("key") or ""), item.get("member"))
            for item in (self.st.get("failed_attempts") or []) if isinstance(item, dict)
        ]
        for key, m in failed_sources:
            if m not in missing:
                continue
            tag = ""
            m_exec = re.fullmatch(r"execute:([^:]+):a(\d+)", key)
            m_rev = re.fullmatch(r"review:([^:]+):a(\d+)", key)
            if m_exec:
                tid, att = m_exec.group(1), int(m_exec.group(2))
                if m not in task_exec_attempts.get((tid, att), set()):
                    tag = f"{tid} 执行" if att == 1 else f"{tid} 第 {att} 次执行"
            elif key.startswith("execute:"):
                tid = key.split(":")[1]
                if m not in task_executors.get(tid, set()):
                    tag = f"{tid} 执行"
            elif m_rev:
                tid, att = m_rev.group(1), int(m_rev.group(2))
                if m not in task_review_attempts.get((tid, att), set()):
                    tag = f"{tid} 审查" if att == 1 else f"{tid} 第 {att} 次审查"
            elif key.startswith("review:"):
                tid = key.split(":")[1]
                if m not in task_reviewers.get(tid, set()):
                    tag = f"{tid} 审查"
            elif key == "finalize":
                if not (fin_rec.get("ok") and fin_rec.get("member") == m):
                    tag = "收尾核验"
            if tag and tag not in missing[m]:
                missing[m].append(tag)
        designated = self.canonical(self.st.get("finalizer") or self.cfg.get("finalizer"))
        if (designated and designated in missing and self.st.get("phase") in ("finalize", "done")
                and not (fin_rec.get("ok") and fin_rec.get("member") == designated)):
            if "收尾核验" not in missing[designated]:
                missing[designated].append("收尾核验")
        absent = [f"{self.disp(m)}（{self.st['absent'][m]}，未核环节：{'、'.join(dict.fromkeys(gaps)) or '无'}）"
                  for m, gaps in missing.items()]
        lines.append("- 缺席未核项：" + ("；".join(absent) or "无"))
        return "\n".join(lines)

    def model_roster(self) -> str:
        reg, counts = self.registry, self.st["counters"]
        lines = ["|规范 ID|显示名|角色|接口|配置型号 / 已解析型号|文|读|写|命令|本阶段强度|已用|上限|剩余|可领执行任务|状态备注|",
                 "|" + "---|" * 15]
        for mid in reg.participants:
            entry = reg.models[mid]
            mc = entry.settings
            role = ("兼任（大脑/力工）" if mid in reg.brains and mid in reg.workers else
                    "大脑" if mid in reg.brains else "力工")
            caps = ["是" if k in entry.capabilities else "否" for k in ("text", "read", "write", "commands")]
            used, limit = counts["members"].get(mid, 0), mc.get("max_calls")
            remaining = "不限" if limit is None else max(0, limit - used)
            status = ("已到上限" if remaining == 0 else "缺席" if mid in self.st["absent"] else
                      "驱动不可用" if mid not in self.runners else "可用")
            if mc.get("note"):
                status += "，" + str(mc["note"])
            stage = "propose" if mid in reg.brains else "execute"
            proposed = self.st["results"].get(f"propose:{mid}", {})
            info = reports.result_identity(self.cfg, proposed) if proposed.get("ok") else reports.identity(mc, stage)
            model = per_kind(mc.get("model"), PHASE_INFO[stage]["kind"], "") or "默认"
            chosen = info["model"] if info["model_source"] in ("reported", "selected") else "未知"
            row = [mid, mc.get("display", mid), role, entry.interface, f"{model} / {chosen}",
                   *caps, info["effort"] or "未记录", used, "不限" if limit is None else limit,
                   remaining, "是" if mid in reg.executors and self.usable(mid) else "否", status]
            lines.append("|" + "|".join(str(v).replace("|", "｜").replace("\n", " ") for v in row) + "|")
        total, limit = counts["total"], self.st["max_calls"]
        usage = self.st.get("labor_usage", {})
        pool = int(self.labor.cfg.get("max_total", 10))
        cap = int(self.labor.cfg.get("max_per_phase", 3))
        active = "开启" if self.assist_enabled else "关闭"
        lines.append(f"本议题总预算已用 {total}/{limit}，剩余 {max(0, limit - total)}。"
                     f"力工池剩余 {max(0, pool - sum(usage.values()))}/{pool}，临时求助{active}，"
                     f"每阶段最多 {cap} 次。外部厂商账户订阅余额：未知。")
        return "\n".join(lines)

    def phase_synthesize(self) -> None:
        if not self.has_quorum("synthesize"):
            return
        rev = self.st["revision"]
        previous = self.st["results"].get(f"synthesize:r{rev}", {})
        chair = previous["member"] if previous.get("ok") else self.chair()
        ver = rev + 1
        prev_votes = ""
        if rev > 0:
            prev_votes = self.files_block((f"vote:r{rev - 1}:",))
        is_work = self.mode == "work"
        ctx = {
            "plan_version": ver,
            "participation_block": self.participation_block(),
            "available_members": self.member_list(self.available()),
            "absent_members": self.member_list(self.st["absent"]),
            "labor_ids": " / ".join(m if m.removeprefix("labor:") in self.registry.brains else m.removeprefix("labor:")
                                    for m in self.registry.workers if self.usable(m)) or "无",
            "model_roster": self.model_roster(),
            "reviewer_ids": " / ".join(m for m in self.registry.reviewers if self.usable(m)) or "无",
            "policy_question_note": ("普通成员的问题只交主席汇总。"
                                     + ("auto 下 questions_for_user 不会暂停，记录默认假设，不得把未获回答写成主人已批准。"
                                        if self.st["policy"] == "auto" else
                                        f"{self.st['policy']} 下主席填写 questions_for_user 会暂停问主人，最多 3 轮。")),
            "plan_kind": "执行计划" if is_work else "结论草案",
            "materials": self.files_block(("propose:", "critique:")),
            "labor_block": self.labor_block(),
            "human_block": self.human_block(),
            "prev_plan": str(self.t.path("计划", f"计划_v{rev}.md")) if rev > 0 else "（无）",
            "prev_votes": prev_votes or "（无）",
            "revision_note": ("" if rev == 0 else
                              f"这是第 {ver} 版。上一版：{self.t.path('计划', f'计划_v{rev}.md')}；"
                              f"上一版的表决意见见材料里的“上一版表决”。请逐条回应修改意见和反对意见"
                              f"（采纳就改，不采纳要说理由），写进 changes_from_previous。"),
            "owner_choices": " / ".join(self.candidates() + ["human"]),
            "member_ids": " / ".join(self.available()),
        }
        data = self.invoke(chair, "synthesize", f"synthesize:r{rev}", ctx, f"计划/计划_v{ver}.md",
                           template="synthesize_work" if is_work else "synthesize_discuss")
        if self.pause_readonly():
            return
        if data is None:
            if chair not in self.st["absent"]:
                self.mark_absent(chair, "连续交了不合格的计划，换主席")
            return  # 下一轮循环换主席
        self.st["plan"] = data
        self.st["plan_version"] = ver
        self.t.path("计划", f"plan_v{ver}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
        r = self.st["results"][f"synthesize:r{rev}"]
        chair = self.st["plan_author"] = r["member"]
        tasks_line = ""
        if is_work:
            tasks_line = "\n" + "\n".join(f"  - {t['id']} {t['title']}（{self.disp(t['owner'])} 做，"
                                          f"{self.disp(t.get('reviewer'))} 审）" for t in data["tasks"])
        warn = ("\n- 调度器修正：" + "；".join(r["warnings"])) if r.get("warnings") else ""
        self.t.note(f"- 主席 **{self.disp(chair)}**（{r['elapsed']}s）[第 {ver} 版]({self.t.rel(self.t.path(r['file']))})："
                    f"{data.get('summary', '')}{tasks_line}{warn}", heading=f"第 3 步 · 主席综合（第 {ver} 版）")
        qs = data.get("questions_for_user") or []
        rounds = int(self.st.get("question_rounds", 0))
        if qs and self.st["policy"] != "auto" and rounds < 3:
            self.st["question_rounds"] = rounds + 1
            return self.pend("questions", f"主席在第 {ver} 版里有问题要问主人：\n" + bullet(qs), resume="synthesize")
        self.st["phase"] = "vote"

    def phase_vote(self) -> None:
        if not self.has_quorum("vote"):
            return
        chair = self.plan_author()
        rev, ver = self.st["revision"], self.st["plan_version"]
        expected = [m for m in self.registry.brains if m != chair]
        # 续跑时已投出的有效票仍然计入，哪怕该成员刚用完最后一次额度。
        voters = [m for m in expected if m in self.available()
                  or self.st["results"].get(f"vote:r{rev}:{m}", {}).get("ok")]
        revisions, limit = self.st.get("vote_revisions", 0), int(self.cfg.get("max_revisions", 3))
        status = f"当前为{'初版' if rev == 0 else '修订版'}表决，已修订 {revisions} / {limit} 次。"
        if revisions >= limit:
            status += "本轮已达修订上限。若无 dissent，仅剩 amend 将视为通过，仍有 dissent 将交主人裁决。"
        ctx = {"revision_status": status, "plan_version": ver, "plan_kind": "执行计划" if self.mode == "work" else "结论草案",
               "plan_file": self.plan_file(), "chair_display": self.disp(chair),
               "materials": self.files_block(("propose:", "critique:")), "human_block": self.human_block()}
        res = self.parallel([(m, "vote", f"vote:r{rev}:{m}", ctx, f"发言/vote_v{ver}_{m}.md") for m in voters])
        if self.pause_readonly():
            return
        valid = {m: d for m, d in res.items() if d}
        invalid = [m for m in voters if m not in valid
                   and self.st["results"].get(f"vote:r{rev}:{m}", {}).get("bad_json")]
        absent = [m for m in expected if m not in valid and m not in invalid]
        self.note_round(f"第 4 步 · 表决（第 {ver} 版）", {m: res.get(m) for m in expected}, f"vote:r{rev}:")
        for m in absent:
            if m not in voters and self.st["results"].get(f"vote:r{rev}:{m}", {}).get("bad_json"):
                limit = self.registry.models[m].settings.get("max_calls")
                if limit is not None and self.st["counters"]["members"].get(m, 0) >= int(limit):
                    self.t.note(f"- {self.disp(m)} 此前投过无效票，已达个人调用上限，本轮按缺席处理。")
        self.t.note(f"- 应投 {len(expected)}，实投 {len(valid) + len(invalid)}，有效 {len(valid)}，"
                    f"无效 {len(invalid)}，缺席 {len(absent)}。")
        if invalid or not valid or len(self.available()) < 2:
            return self.pend("members", "表决人数不足或存在无效票，请查看账本后重试。", resume="vote")
        dissent = [m for m, d in valid.items() if d["vote"] == "dissent"]
        amend = [m for m, d in valid.items() if d["vote"] == "amend"]
        if not dissent and not amend:
            result = f"有效票均同意，{len(absent)} 家缺席" if absent else "全票同意"
            return self._consensus_reached(reason=f"第 {ver} 版{result}")
        if revisions < limit:
            self.st["vote_revisions"] = revisions + 1
            self.st["revision"] = rev + 1
            self.st["phase"] = "synthesize"
            self.t.note(f"- 有{'反对' if dissent else '修改意见'}，主席出第 {ver + 1} 版。")
            return
        if not dissent:
            return self._consensus_reached(reason=f"修订已达上限 {revisions} 次，只剩修改意见（大方向同意），视为通过；"
                                                  f"修改意见记在各家的表决发言里")
        self._escalate(valid, dissent)

    def _escalate(self, valid: dict, dissent: list[str]) -> None:
        ver = self.st["plan_version"]
        lines = [f"# 分歧备忘（第 {ver} 版）\n", f"主席 {self.disp(self.plan_author())} 的版本：{self.plan_file()}\n"]
        options = [f"A. 按主席第 {ver} 版执行（异议记录在案）"]
        for i, m in enumerate(dissent):
            d = valid[m]["dissent"]
            lines.append(f"## {self.disp(m)} 反对\n\n- 反对点：{d.get('point', '')}\n- 失败模式：{d.get('failure_mode', '')}\n"
                         f"- 反提案：{d.get('counter_proposal', '')}\n")
            options.append(f"{chr(ord('B') + i)}. 采纳 {self.disp(m)} 的反提案：{str(d.get('counter_proposal', ''))[:120]}")
        options.append("或者直接写你的裁决")
        memo = self.t.path("计划", f"分歧_v{ver}.md")
        memo.write_text("\n".join(lines), encoding="utf-8")
        self.pend("escalation", f"表决修订 {self.st.get('vote_revisions', 0)} 次后仍有反对，请主人裁决。分歧备忘：{memo}", options,
                  resume="synthesize")

    def _consensus_reached(self, reason: str = "", by_human: bool = False) -> None:
        if reason:
            self.t.note(f"- ✅ {reason}")
        if self.mode == "discuss":
            self._go("finalize")
        elif self.st["policy"] == "auto" or by_human:
            self.init_tasks()
            self._go("execute")
        else:
            self.pend("approve_plan", f"第 {self.st['plan_version']} 版计划已通过表决，请主人过目后批准执行：{self.plan_file()}",
                      resume="execute")

    def init_tasks(self) -> None:
        self._ensure_safe_point()
        if self.st.get("tasks_plan_version") == self.st.get("plan_version") and self.st.get("tasks"):
            return
        tasks, order = {}, []
        for t in (self.st.get("plan") or {}).get("tasks", []):
            # 只接受计划字段，模型不能把 executor、历史记录或审批标记夹带进新任务。
            fields = {k: t[k] for k in ("id", "title", "owner", "reviewer", "files", "depends",
                                        "instructions", "acceptance") if k in t}
            tasks[t["id"]] = {**fields, "kind": task_kind(t), "requires_commands": t.get("requires_commands", False),
                              "status": "pending", "attempt": 0, "attempt_base": 0, "history": [],
                              "approved": False, "human_notes": [], "review_skip": []}
            order.append(t["id"])
        self.st["tasks"], self.st["task_order"] = tasks, order
        self.st["tasks_plan_version"] = self.st.get("plan_version")

    # ---------------------------------------------------------------- 执行
    def _ensure_safe_point(self) -> None:
        if "git_safe_point" not in self.st:
            self.st["git_safe_point"] = snapshot.git_safe_point(self.project)
            if self.st["git_safe_point"]:
                self.t.note(f"- 🛡 {self.safe_point_text()}。调度器绝不自动回滚。")

    def phase_execute(self) -> None:
        self._ensure_safe_point()  # 兼容已经开工的旧议题
        tasks, order = self.st["tasks"], self.st["task_order"]
        # 老议题可能已经通过旧校验，不能直接用不合规编号生成归档路径。
        seen = set()
        for tid in order:
            if tasks[tid]["status"] == "skipped":
                continue
            if (tasks[tid].get("id") != tid or not TASK_ID.fullmatch(tid) or tid.lower() in seen):
                return self.pend("task_blocked", f"原计划任务 {tid} 的编号不合规或重名，不能继续派活。"
                                 "请跳过该任务，或取消后重新立项。", resume="execute", task=tid)
            seen.add(tid.lower())
        for tid in order:
            t = tasks[tid]
            if t["status"] in ("done", "skipped"):
                continue
            if t["status"] in ("failed", "blocked"):
                return self._pend_task("task_blocked", t, f"任务 {tid}「{t['title']}」卡住了：{t.get('block_reason', '')}",
                                       retry_review=_legacy_review_wait(t))
            skipped = next((d for d in t["depends"] if tasks[d]["status"] == "skipped"), None)
            if skipped:
                return self._pend_task("task_blocked", t, f"前置任务 {skipped} 已跳过，不能开工 {tid}。"
                                       f"回复指示会恢复 {skipped}，或跳过 {tid}。", skipped_dependency=skipped)
            if not all(tasks[d]["status"] == "done" for d in t["depends"]):
                continue
            if t["status"] in ("pending", "rework"):
                return self.execute_step(t)
            if t["status"] == "reviewing":
                return self.review_step(t)
        if all(tasks[x]["status"] in ("done", "skipped") for x in order):
            self.st["phase"] = "finalize"
            return
        waiting = [x for x in order if tasks[x]["status"] not in ("done", "skipped")]
        t = tasks[waiting[0]]
        self._pend_task("task_blocked", t, f"剩下的任务依赖没满足：{', '.join(waiting)}")

    def _pend_task(self, kind: str, t: dict, text: str, *, retry_review: bool = False,
                   skipped_dependency: str | None = None) -> None:
        self.pend(kind, text + "\n\n" + self.task_block(t), resume="execute", task=t["id"],
                  retry_review=retry_review, skipped_dependency=skipped_dependency)

    def task_block(self, t: dict) -> str:
        notes = t.get("human_notes") or []
        return "\n".join([
            f"- 任务：{t['id']} {t['title']}",
            f"- 类型：{task_kind(t)}，需要命令：{'是' if t.get('requires_commands') else '否'}",
            f"- 执行者：{self.disp(t.get('executor') or t['owner'])} | 审查者：{self.disp(t.get('reviewer'))}",
            "- 允许修改的文件：" + ("（只读任务，不许改文件）" if not t["files"] else ""),
            *[f"  - {f}" for f in t["files"]],
            f"- 依赖：{', '.join(t['depends']) or '无'}",
            "- 具体做什么：",
            *["  " + line for line in t["instructions"].splitlines()],
            "- 验收标准：",
            *([f"  - {a}" for a in t["acceptance"]] or ["  - （计划里没写，按任务目标自行判断）"]),
            *(["- 主人的补充意见："] + [f"  - {n}" for n in notes] if notes else []),
        ])

    def resolve_owner(self, t: dict) -> str | None:
        o = self.canonical(t.get("executor") or t["owner"])
        if o == "human":
            return o
        if o not in self.registry.executors or not can_execute(t, self.registry.models[o].capabilities):
            return None
        if self.usable(o):
            return o
        if self.cfg.get("executors") is None:
            # 旧议题只在大脑缺席时顺延给其他大脑。
            if o not in self.registry.brains:
                return None
            available = self.available()
        else:
            available = self.candidates()
        order = [*self.cfg.get("executor_order", []), *available]
        candidates = [m for m in order if m in available and can_execute(t, self.registry.models[m].capabilities)]
        if not candidates:
            return None
        m = next((c for c in candidates if c != t.get("reviewer")), candidates[0])
        self.t.note(f"- {t['id']} 的执行者 {self.disp(o)} 缺席，改派给 {self.disp(m)}")
        t["executor"] = m
        return m

    def resolve_reviewer(self, t: dict, executor: str) -> str | None:
        executor = self.canonical(executor) or executor
        cands = [t.get("reviewer"), self.cfg.get("reviewer_of", {}).get(executor),
                 *self.cfg.get("executor_order", []), *self.registry.reviewers]
        for mid in cands:
            c = self.canonical(mid)
            if (c and self.usable(c) and c not in t.get("review_skip", [])
                    and can_review(t, c, executor, self.registry)
                    and (c not in self.registry.legacy_limits or c in self.registry.brains or not self.labor_full("review"))):
                return c
        return None

    def _local_verification(self, t: dict) -> None:
        t.update(reviewer="human", requires_local_approval=True)
        lines = [f"任务 {t['id']} 缺少独立本地审查者。请主人在本地核验改动和验收命令后批准，或打回重做。",
                 f"执行汇报：{t.get('last_exec_file', '')}", f"改动清单：{t.get('last_diff_file', '')}"]
        preview = self._preview(t)
        if preview:
            lines.append(preview)
        if t.get("last_outside"):
            lines.extend(["⚠ 清单外改动：" + "、".join(t["last_outside"]), self.safe_point_text(), "调度器不自动回滚。"])
        self._pend_task("local_review", t, "\n".join(lines))

    def _preview(self, t: dict) -> str:
        """辅助意见走独立记账键，不进入正式审查的 pass、越界放行或任务完成分支。"""
        history = t.get("history") or []
        if not history or history[-1].get("attempt") != t["attempt"]:
            return ""
        touched = history[-1].get("touched")
        if not touched or any(self.registry.models[m].capabilities != {"text"} for m in self.available()):
            return ""
        tid, attempt = t["id"], t["attempt"]
        key = f"preview:{tid}:a{attempt}"
        rec = self.st["results"].get(key)
        pending = self.st.get("pending_read_fix", {})
        dispatched = any(a["key"] == key for a in self.st.get("call_attempts", []))
        if not rec and (not dispatched or pending.get("key") == key):
            executor = self.canonical(t.get("executor") or t["owner"])
            for mid in self.registry.reviewers:
                entry = self.registry.models[mid]
                if (entry.capabilities != {"text"} or not self.usable(mid) or mid in t.get("review_skip", [])
                        or dispatched and pending.get("member") != mid
                        or not independent_reviewer(t, mid, executor, self.registry)):
                    continue
                diff = materials.authorized_diff(self.project, self.t.dir, touched, entry.settings)
                if not diff:
                    continue
                ctx = dict(task_id=tid, task_block=self.task_block(t), owner_display=self.disp(executor),
                           exec_file="仅提供状态", diff_file="仅提供授权部分", scope_warning="", preview_diff=diff)
                out = f"审查/{tid}_a{attempt}_{mid}_preview.md"
                # 上限太小，连首个差异正文都放不下时，不消耗一次远程调用。
                prompt = self.build_prompt(mid, "review", "review", ctx, self.t.path(out))
                if not materials.has_diff(prompt):
                    continue
                with self.readonly_check(f"{self.disp(mid)} · 辅助预审"):
                    self._invoke(mid, "review", key, ctx, out)
                rec = self.st["results"].get(key)
                break
        if rec and rec.get("ok"):
            verdict = rec["data"]["verdict"]
            t["last_preview_file"] = str(self.t.path(rec["file"]))
            return f"远程辅助预审 {verdict}（不能替代人工核验）：{t['last_preview_file']}"
        return ""

    def _safe_task(self, t: dict) -> bool:
        if task_kind(t) not in ("text", "read", "write") or type(t.get("requires_commands", False)) is not bool:
            return False
        if not isinstance(t["files"], list) or (task_kind(t) != "write" and t["files"]):
            return False
        root = Path(self.project).resolve()
        for path in t["files"]:
            if not valid_project_path(path):
                return False
            try:
                if not (root / path).resolve().is_relative_to(root):
                    return False
            except (OSError, RuntimeError, ValueError):
                return False
        return True

    def execute_step(self, t: dict) -> None:
        tid = t["id"]
        attempt = t["attempt"] + 1
        key = f"execute:{tid}:a{attempt}"
        active = self.st.get("active_execution") or {}
        if active and active.get("key") != key:
            old_key = active.get("key", "")
            match = re.fullmatch(r"execute:(.+):a([0-9]+)", old_key)
            scene = f"任务 {match[1]} 第 {match[2]} 次尝试" if match else f"执行记录 {old_key or '编号缺失'}"
            target = self.st["tasks"].get(match[1]) if match else None
            if not target or target["status"] in ("done", "skipped"):
                target = t
            return self.pend("task_blocked",
                             f"{scene} 的现场尚未核实，与当前任务 {tid} 第 {attempt} 次尝试不符，未派活。\n"
                             f"请检查项目和执行记录 {active.get('file') or self.t.path('执行')}。"
                             f"核实后，回复指示将归档旧现场并重做 {target['id']}，跳过则归档并跳过 {target['id']}。"
                             f"\n\n{self.task_block(target)}", resume="execute", task=target["id"], mismatch=True)
        saved = self.st["results"].get(key, {})
        if not self._safe_task(t):
            return self._pend_task("task_blocked", t, "任务类型、命令要求或文件范围不安全，请核实项目与现场。")
        if active.get("stage"):
            owner = self.canonical(active["member"]) or active["member"]
        else:
            if not self.has_quorum("execute", task=tid):
                return
            owner = self.resolve_owner(t)
            if not owner:
                t.update(status="blocked", block_reason=f"执行者 {t['owner']} 不可用或能力不足，请核对任务。")
                return
            if owner != "human":
                reviewer = self.resolve_reviewer(t, owner)
                if not reviewer and (not local_review(t) or self.resolve_reviewer({**t, "review_skip": []}, owner)):
                    return self.pend("members", f"任务 {tid} 缺少执行者或独立审查者，尚未开工。", resume="execute", task=tid)
                if not reviewer:
                    t["requires_local_approval"] = True
                t["reviewer"] = "human" if t.get("requires_local_approval") else reviewer
            if owner != "human" and self.st["policy"] == "strict" and not t.get("approved") and t["status"] == "pending":
                return self._pend_task("approve_task", t, f"任务 {tid}「{t['title']}」准备开工"
                                       f"（{self.disp(owner)} 做，{self.disp(t.get('reviewer'))} 审）。")
            if owner == "human":
                return self._pend_task("human_task", t, f"任务 {tid}「{t['title']}」分给了主人亲自做。")
        slug = owner.replace(":", "-")
        out_rel = f"执行/{tid}_a{attempt}_{slug}.md"
        rework_note = ""
        if attempt > 1 and t.get("last_review_file"):
            rework_note = (f"## 这是第 {attempt} 次尝试（返工）\n\n上一次的审查报告：{t['last_review_file']}\n"
                           f"请先读审查报告，逐条修掉问题（不同意的要在汇报里说明理由），再重新跑验收。\n"
                           f"上一次你的执行汇报：{t.get('last_exec_file', '')}")
        elif t.get("human_notes") and attempt > 1:
            rework_note = "## 主人看过后让你重做，主人的意见见任务里的“主人的补充意见”。"
        if not active.get("stage"):
            if saved or self.t.path(out_rel).exists():
                # 旧版中断现场没有执行前快照，不能重新派活或宣称没有改动。
                t.update(status="blocked", attempt=attempt, block_reason="旧执行记录缺少原快照，请核实项目后再决定是否重做。")
                return
            active = {
                "key": key, "member": owner,
                "before": snapshot.take(self.project, watch=t["files"], exclude=[str(self.t.dir)]),
            }
        before = active["before"]
        if active.get("stage") == "retry_session":
            current = snapshot.take(self.project, watch=t["files"], exclude=[str(self.t.dir)])
            delta = snapshot.diff(before, current)
            if (delta["truncated"] or before["kind"] != current["kind"] or current["kind"] == "none"
                    or snapshot.all_touched(delta) or self.t.path(active["file"]).exists()):
                active["stage"] = "started"  # 预算暂停期间现场变化，不能再自动派活。
        ctx = {"task_id": tid, "task_block": self.task_block(t), "plan_file": self.plan_file(), "watch": t["files"],
               "rework_note": rework_note, "human_block": self.human_block()}
        if saved.get("ok"):
            data = saved["data"]
        elif active.get("stage") == "started" or saved:
            data = None  # 上一次已经派活，回执不完整，先核实改动。
        elif (owner not in self.registry.executors or owner not in self.runners
              or not can_execute(t, self.registry.models[owner].capabilities)):
            data = None  # 恢复时权限收紧，保留现场交主人核实。
        else:
            if active.get("stage") and not self.has_quorum("execute", task=tid):
                return
            data = self.invoke(owner, "execute", key, ctx, out_rel, guard_project=False, active=active)
        after = snapshot.take(self.project, watch=t["files"], exclude=[str(self.t.dir)])
        d = snapshot.diff(before, after)
        touched = snapshot.all_touched(d)
        outside = snapshot.outside_scope(touched, t["files"])
        diff_file = self.t.path("执行", f"{tid}_a{attempt}_diff.md")
        dtext = snapshot.git_diff_text(self.project, touched) if touched else ""
        diff_file.write_text(
            f"# {tid} 第 {attempt} 次执行的改动\n\n执行者：{self.disp(owner)}\n\n## 改动的文件\n\n"
            + (bullet(touched) if touched else "（没有检测到改动）")
            + (f"\n\n## ⚠ 不在“允许修改的文件”里的改动\n\n{bullet(outside)}" if outside else "")
            + ("\n\n（快照文件数超上限，改动清单可能不全）" if d.get("truncated") else "")
            + (f"\n\n## diff\n\n```diff\n{dtext}\n```\n" if dtext else
               "\n\n（不是 git 仓库或没有可显示的 diff，请直接读上面列出的文件）\n"), encoding="utf-8")
        if data is None:
            record = self.st["results"].get(key, {})
            reason = record.get("error") or "中断后未取得完整回执"
            data = {"summary": f"执行结果待核实：{reason}。请先查看改动清单 {diff_file}，再决定是否重做。",
                    "status": "blocked", "changed_files": touched}
            out_rel = active.get("file", out_rel)
            if not self.t.path(out_rel).exists():
                self.t.path(out_rel).write_text(data["summary"], encoding="utf-8")
        self.st.pop("active_execution", None)
        t["attempt"] = attempt
        t["executor"] = owner
        t["last_exec_file"] = str(self.t.path(out_rel))
        t["last_diff_file"] = str(diff_file)
        t["last_outside"] = outside
        t["history"].append({"attempt": attempt, "executor": owner, "status": data["status"], "touched": touched,
                             "outside": outside, "time": stamp()})
        if data["status"] == "blocked":
            t["status"] = "blocked"
            t["block_reason"] = data.get("needs_human") or data.get("summary", "执行者报告卡住")
        else:
            t["status"] = "reviewing"
        warn = f"\n  - ⚠清单外改动：{'、'.join(outside[:20])}" if outside else ""
        self.t.note(f"- {tid}「{t['title']}」第 {attempt} 次 · {self.disp(owner)}：{data['status']}，"
                    f"改了 {len(touched)} 个文件 [汇报]({self.t.rel(self.t.path(out_rel))}) [改动]({self.t.rel(diff_file)})"
                    f"：{data.get('summary', '')}{warn}", heading=f"执行 {tid}")

    def invoke_labor_agent(self, worker: str, key: str, ctx: dict, out_rel: str, active: dict) -> dict | None:
        """兼容旧入口。仅转发已有写权限的力工，不能借旧前缀扩大权限。"""
        mid = self.canonical("labor:" + worker)
        if (mid not in self.registry.workers or mid not in self.registry.executors or not self.usable(mid)
                or "write" not in self.registry.models[mid].capabilities):
            return {"status": "blocked", "summary": f"力工 {worker} 不可用或没有写权限"}
        return self.invoke(mid, "execute", key, ctx, out_rel, guard_project=False, active=active)

    def review_step(self, t: dict) -> None:
        tid, attempt = t["id"], t["attempt"]
        executor = self.canonical(t.get("executor") or t["owner"])
        if t.get("requires_local_approval"):
            return self._local_verification(t)
        reviewer = self.resolve_reviewer(t, executor)
        if reviewer is None:
            if local_review(t) and not self.resolve_reviewer({**t, "review_skip": []}, executor):
                return self._local_verification(t)
            t["status"] = "blocked"
            return self._pend_task("task_blocked", t, f"任务 {tid} 没有可用的独立审查者。恢复成员后回复指示，"
                                   "只重试审查。", retry_review=True)
        if not self.has_quorum("execute", task=tid):
            return
        t["reviewer"] = reviewer
        key = f"review:{tid}:a{attempt}"
        out_rel = f"审查/{tid}_a{attempt}_{reviewer.replace(':', '-')}.md"
        outside = t.get("last_outside") or []
        ctx = {"task_id": tid, "task_block": self.task_block(t), "owner_display": self.disp(executor),
               "exec_file": t.get("last_exec_file", ""), "diff_file": t.get("last_diff_file", ""),
               "scope_warning": ("⚠ 调度器检测到执行者改了“允许修改的文件”以外的文件：" + "、".join(outside[:30])
                                 + "。请判断这些改动是否必要、是否有害。") if outside else ""}
        data = self.invoke(reviewer, "review", key, ctx, out_rel)
        if (not outside or data is None) and self.pause_readonly():
            return
        if data is None:
            if reviewer not in self.st["absent"]:
                t.setdefault("review_skip", []).append(reviewer)
            return  # 下一轮换审查者
        r = self.st["results"][key]
        t.setdefault("reviews", []).append({"attempt": attempt, "reviewer": reviewer, "verdict": data["verdict"],
                                            "file": str(self.t.path(out_rel))})
        n_issue = len(data.get("issues") or [])
        self.t.note(f"- {tid} 第 {attempt} 次 · 审查 {self.disp(reviewer)}（{r['elapsed']}s）："
                    f"**{'通过' if data['verdict'] == 'pass' else '不通过'}**，{n_issue} 个问题 "
                    f"[审查报告]({self.t.rel(self.t.path(out_rel))})：{data.get('summary', '')}")
        if data["verdict"] == "pass" and (t.get("requires_local_approval") or r["member"] != reviewer
                                          or not can_review(t, r["member"], executor, self.registry)):
            return self._local_verification(t)
        if data["verdict"] == "fail":
            t["last_review_file"] = str(self.t.path(out_rel))
        if outside and self.st["policy"] == "auto":
            details = [f"{tid} 清单外改动：" + "、".join(outside), f"改动清单：{t['last_diff_file']}",
                       f"审查结论：{data['verdict']}，{data.get('summary', '')}。报告：{self.t.path(out_rel)}",
                       *self.st.pop("readonly_violations", []), self.safe_point_text(), "调度器不自动回滚。",
                       ("批准后放行，回复指示则重做。" if data["verdict"] == "pass" else
                        "批准或回复指示后按审查意见返工，达到返工上限时仍需主人处理。")]
            return self.pend("scope_violation", "\n".join(details), resume="execute", task=tid)
        if data["verdict"] == "pass":
            t["status"] = "done"
            return
        self._after_failed_review(t)

    def _after_failed_review(self, t: dict) -> None:
        if t["attempt"] - int(t.get("attempt_base", 0)) >= 1 + int(self.cfg.get("max_rework", 2)):
            t["status"] = "failed"
            t["block_reason"] = f"返工 {self.cfg.get('max_rework', 2)} 次后审查仍不通过，最后一次审查：{t['last_review_file']}"
            return
        t["status"] = "rework"
        t["review_skip"] = []

    # ---------------------------------------------------------------- 收尾
    def task_results(self) -> str:
        lines = []
        for tid in self.st.get("task_order", []):
            t = self.st["tasks"][tid]
            rv = (t.get("reviews") or [{}])[-1]
            lines.append(f"- {tid} {t['title']}：{TASK_STATUS_TEXT.get(t['status'], t['status'])}，"
                         f"执行 {self.disp(t.get('executor') or t['owner'])} {t['attempt']} 次，"
                         f"最后审查 {self.disp(rv.get('reviewer'))}：{rv.get('verdict', '无')}；"
                         f"汇报 {t.get('last_exec_file', '')}；审查 {rv.get('file', '')}")
        return "\n".join(lines) or "（没有任务）"

    def finalizer(self) -> str | None:
        chosen = self.canonical(self.st.get("finalizer") or self.cfg.get("finalizer"))
        chair = next((mid for mid in self.registry.finalizer_order if self.usable(mid)), None)
        if not chosen or chosen == chair:
            return chair
        if chair:
            self.t.note(f"- ⚠ 指定的收尾核验人 {self.disp(chosen)} 不可用，回退由主席 {self.disp(chair)} 收尾")
        return chair

    def phase_finalize(self) -> None:
        if not self.has_quorum("finalize"):
            return
        chair = self.chair()
        finalizer = self.finalizer()
        out_rel = "结论.md"
        data = None
        if finalizer:
            is_work = self.mode == "work"
            role = "主席" if finalizer == chair else f"独立收尾核验人（本议题主席为 {self.disp(chair)}）"
            ctx = {"finalize_role": role, "participation_block": self.participation_block(),
                   "plan_file": self.plan_file(), "plan_version": self.st.get("plan_version"),
                   "task_results": self.task_results(), "human_block": self.human_block(),
                   "materials": self.files_block(("propose:", "critique:", "vote:")), "labor_block": self.labor_block()}
            data = self.invoke(finalizer, "finalize", "finalize", ctx, out_rel,
                               template="finalize_work" if is_work else "finalize_discuss",
                               guard_project=True)
            if self.pause_readonly():
                return
            if data is None and finalizer != chair:
                self.mark_absent(finalizer, "未提交有效收尾报告")
            if data is None and finalizer in self.st["absent"] and self.chair():
                return  # 下一轮回退到可用的主席
        if data is None:
            f = self.t.path(out_rel)
            draft = self.st["results"].get("finalize", {}).get("file")
            if draft and not f.exists() and self.t.path(draft).is_file():
                shutil.copyfile(self.t.path(draft), f)
            with f.open("a", encoding="utf-8") as report:
                report.write(f"\n\n# 结论（调度器兜底汇总，主席未提交有效结果）\n\n计划：{self.plan_file()}\n\n"
                             f"## 任务\n\n{self.task_results()}\n\n## 留痕摘要\n\n{self.participation_block()}\n")
            data = {"outcome": "partial", "summary": "主席没能写出结论，调度器兜底汇总"}
        self.st["outcome"] = data.get("outcome", "partial")
        skipped = [tid for tid, task in self.st["tasks"].items() if task["status"] == "skipped"]
        if skipped and self.st["outcome"] == "success":
            self.st["outcome"] = "partial"
            reason = "以下任务已跳过，按部分完成记录：" + "、".join(skipped)
            self.warn(reason)
            with self.t.path(out_rel).open("a", encoding="utf-8") as report:
                report.write("\n\n**调度器核对**：" + reason + "\n")
        self.st["phase"] = "done"
        self.st["finished"] = stamp()
        self.t.note(f"- 结论：**{OUTCOME_TEXT.get(self.st['outcome'], self.st['outcome'])}** "
                    f"[结论.md](<结论.md>)：{data.get('summary', '')}\n- 调用统计：{self.usage_line()}",
                    heading="收尾")
        append_index(self.cfg, self.t, "完结", self.mode, OUTCOME_TEXT.get(self.st["outcome"], self.st["outcome"]),
                     self.project)
        self.notify(f"完结（{OUTCOME_TEXT.get(self.st['outcome'])}）", data.get("summary", ""))

    def usage_line(self) -> str:
        c = self.st["counters"]
        usage = reports.usage(self.st)
        per = "，".join(f"{self.disp(m)} {n} 次" for m, n in c["members"].items())
        return f"共 {c['total']} 次（{per}）" + (f"，已报价 {usage['priced']} 次，折算 ${usage['usd']:.4f}"
                                               if usage["priced"] else "")

    # ================================================================ 主循环
    def run(self) -> str:
        self.t.acquire()
        try:
            self.st = self.t.load_state()
            self._migrate_counts()
        except BaseException:
            self.t.release()
            raise
        try:
            if self.st["phase"] not in ("done", "cancelled", "await_human"):
                self.startup_warnings()
            changes = config_changes(self.t.dir, include_local=self.t.include_local)
            if changes:
                summary = config_summary(changes)
                self.log(summary)
                fingerprint = hashlib.sha256(json.dumps(changes, sort_keys=True).encode()).hexdigest()
                if self.st.get("last_config_diff") != fingerprint:
                    self.t.note(summary)
                    self.st["last_config_diff"] = fingerprint
                    self.save()
            elif self.st.pop("last_config_diff", None):
                self.save()
            self.log(f"开始推进议题：{self.st['title']}（阶段 {self.st['phase']}）")
            for _ in range(1000):
                ph = self.st["phase"]
                if ph in ("done", "cancelled"):
                    break
                if ph == "await_human":
                    p = self.st.get("pending_human") or {}
                    self.log(f"暂停，等待主人：{KIND_TEXT.get(p.get('kind'), p.get('kind'))}\n{p.get('text', '')}\n"
                             f"{reply_hint(p.get('kind', ''), self.t.dir.name)}")
                    break
                if self.pause_readonly():  # 上次异常或预算暂停时留下的越界记录
                    continue
                handler = getattr(self, f"phase_{ph}", None)
                if handler is None:
                    raise RuntimeError(f"未知阶段：{ph}")
                try:
                    handler()
                except BudgetExceeded as e:
                    self.pend("budget", str(e), resume=ph)
                self.save()
            else:
                raise RuntimeError("状态机循环次数过多，可能卡在某个阶段")
            if self.st["phase"] == "done":
                self.log(f"议题完结：{OUTCOME_TEXT.get(self.st.get('outcome'), self.st.get('outcome'))}。"
                         f"结论：{self.t.path('结论.md')}")
            return self.st["phase"]
        except Exception as e:
            self.t.note(f"```\n{traceback.format_exc()[-3000:]}\n```\n状态停在 {self.st['phase']}，"
                        f"修好后用 gosanke start 续跑。", heading=f"❌ 调度器出错：{type(e).__name__}")
            self.save()
            raise
        finally:
            self.t.release()
