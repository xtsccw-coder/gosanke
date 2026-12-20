"""CLI 与本地工作台共用的业务入口。只接收服务端加载的 cfg 和解析过的 Topic。

capabilities(cfg) 返回可 JSON 化的白名单视图。apply_overrides(cfg, overrides) 校验覆盖并返回新配置，
完整配置仅供服务端使用。preview_topic / create_topic 使用同一组参数，分别返回预览字典 / Topic。
actions(topic) 返回待办和状态版本。decide 在运行锁内重新核对版本，返回消息和阶段，释放锁后
由调用方按需调用 start_topic。网页必须回传 pending_id 或 state_revision。CLI 可直接处理当前待办。
HTTP 鉴权、预览确认、请求去重和审计由 web_api 负责。参数错误抛 ValueError，写锁忙抛 TopicLocked。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from ..config import apply_overrides
from ..magpie import static_risks
from ..orchestrator import REPLY_ACTIONS, Orchestrator, restore_member_wait
from ..protocol import canonical_id
from ..registry import EFFORTS, INTERFACES, KINDS, ModelRegistry
from ..topic import MODE_TEXT, POLICY_TEXT, Topic, append_index
from .launch import LaunchResult, start_topic
from .settings import preview_settings, sanitized_settings, save_settings

__all__ = ["actions", "apply_overrides", "capabilities", "create_topic", "decide", "preview_topic",
           "project_path", "start_topic", "LaunchResult", "preview_settings", "sanitized_settings", "save_settings"]


def capabilities(cfg: dict) -> dict:
    reg = ModelRegistry.from_config(cfg)
    return {
        **static_risks(cfg, reg),
        "schema_version": 2, "kinds": [*KINDS, "default"], "efforts": list(EFFORTS),
        "interfaces": {k: sorted(v) for k, v in INTERFACES.items()},
        "brains": list(reg.brains), "workers": list(reg.workers), "brain_count": reg.brain_count,
        "executors": list(reg.executors), "candidates": list(reg.candidates), "chair_order": list(reg.chair_order),
        "finalizer_order": list(reg.finalizer_order), "reviewers": list(reg.reviewers),
        "models": {i: {"display": entry.settings.get("display", i), "interface": entry.interface,
                       "enabled": entry.enabled, "max_calls": entry.settings.get("max_calls"),
                       "capabilities": sorted(entry.capabilities)}
                   for i, entry in reg.models.items()},
    }


def project_path(raw: str) -> Path:
    """联接、短路径、符号链接按最终目标校验，不限制项目所在盘符。"""
    if not raw or not str(raw).strip():
        raise ValueError("项目目录不能为空")
    path = Path(raw).expanduser()
    try:
        real = path.resolve(strict=True)
    except (OSError, RuntimeError) as e:
        raise ValueError(f"项目目录不存在或无法解析：{path}") from e
    if not real.is_dir() or real == real.parent:
        raise ValueError("项目目录必须是现有目录，不能使用磁盘根目录")
    system = ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
    if any(real.is_relative_to(Path(os.environ[k]).resolve()) for k in system if os.environ.get(k)):
        raise ValueError("项目不能位于系统目录")
    sensitive = {".ssh", ".aws", ".azure", ".kube", ".gnupg", ".claude", ".codex", ".gemini",
                 ".gosanke", ".config", ".docker"}
    windows_secrets = any(real.is_relative_to(Path(os.environ[k]).resolve() / "Microsoft" / folder)
                          for k in ("LOCALAPPDATA", "APPDATA") if os.environ.get(k)
                          for folder in ("Credentials", "Vault", "Protect", "Crypto"))
    if windows_secrets or real == Path.home().resolve() or any(p.casefold() in sensitive for p in real.parts):
        raise ValueError("项目不能位于凭据目录或用户主目录")
    return real


def _prepare(cfg, title, project_dir, brief_text, overrides, fast):
    if not title.strip() or not brief_text.strip():
        raise ValueError("标题和议题内容不能为空")
    project = project_path(project_dir)
    over = dict(overrides or {})
    effective = apply_overrides(cfg, over)
    reg = ModelRegistry.from_config(effective)
    if fast:
        over["critique"] = False
        if "brains" not in over:
            # 原始覆盖已通过混写校验。追加 v2 名单前转写旧字段，保留 v1 力工开关的生效结果。
            if "members" in over:
                over["models"] = over.pop("members")
            labor = over.get("labor", {})
            if (over.get("schema_version", 1) == 1 and "workers" not in over
                    and ("workers" in labor or "enabled" in labor)):
                over["workers"] = effective["workers"]
                over["labor"] = {k: v for k, v in labor.items() if k != "workers"}
            over["schema_version"] = 2
            over["brains"] = list(reg.fast_brains(effective.get("reviewer_of", {})))
        effective = apply_overrides(cfg, over)
        reg = ModelRegistry.from_config(effective)
    available = reg.available_brains()
    if len(available) < 2:
        raise ValueError("至少需要两家可用大脑才能协商。")
    if effective.get("finalizer") and effective["finalizer"] not in available:
        raise ValueError(f"收尾核验人 {effective['finalizer']} 未启用或无效")
    if "chair" in over and over["chair"] not in reg.brains:
        raise ValueError("指定主席须为已启用大脑")
    chair = next(i for i in reg.chair_order if i in available)
    if chair != effective.get("chair"):
        over["chair"] = chair
    mode, policy = effective.get("mode", "work"), effective.get("policy", "plan")
    if mode not in MODE_TEXT or policy not in POLICY_TEXT:
        raise ValueError("议题模式或策略无效")
    preview = dict(title=title, project_dir=str(project), mode=mode, policy=policy, chair=chair,
                   finalizer=effective.get("finalizer") or chair, brains=list(reg.brains), workers=list(reg.workers),
                   executors=list(reg.executors), reviewers=list(reg.reviewers), max_calls=effective.get("max_calls", 40),
                   critique=effective.get("critique", True), call_retries=effective.get("call_retries", 1),
                   invalid_json_retries=effective.get("invalid_json_retries", 1),
                   discussion_calls=reg.discussion_calls(effective.get("critique", True)))
    preview.update(static_risks(effective, reg))
    # Each brain proposes, optionally critiques, then either synthesizes or votes.
    preview["call_plan"] = [
        dict(member=mid, expected=2 + int(bool(preview["critique"])) + int(mid == preview["finalizer"]),
             limit=reg.models[mid].settings.get("max_calls")) for mid in available
    ]
    preview["critique_peers"] = effective.get("critique_peers") if preview["critique"] else None
    return preview, over


def preview_topic(cfg: dict, *, title: str, project_dir: str, brief_text: str, overrides=None, fast=False) -> dict:
    return _prepare(cfg, title, project_dir, brief_text, overrides, fast)[0]


def create_topic(cfg: dict, *, title: str, project_dir: str, brief_text: str, overrides=None, fast=False,
                 include_local=None) -> Topic:
    preview, over = _prepare(cfg, title, project_dir, brief_text, overrides, fast)
    return Topic.create(cfg, title=title, project_dir=preview["project_dir"], brief_text=brief_text,
                        mode=preview["mode"], policy=preview["policy"], chair=preview["chair"],
                        overrides=over, include_local=include_local)


def _actions(topic, state):
    raw = json.dumps([os.path.normcase(str(topic.dir)), state], sort_keys=True, ensure_ascii=False)
    version = hashlib.sha256(raw.encode()).hexdigest()
    pending = state.get("pending_human") if state["phase"] == "await_human" else None
    allowed = sorted(REPLY_ACTIONS.get(pending["kind"], ())) if pending else []
    if pending and pending["kind"] == "scope_violation" and not pending.get("task"):
        allowed.remove("skip")
    if state["phase"] not in ("done", "cancelled"):
        allowed.extend(["revive", "cancel"])
    return {"actions": allowed, "pending_id": version if pending else None, "state_revision": version}


def actions(topic: Topic, *, state=None) -> dict:
    return _actions(topic, topic.load_state() if state is None else state)


def decide(topic: Topic, action: str, *, text="", member_id=None, pending_id=None, state_revision=None) -> dict:
    topic.acquire()
    try:
        st = topic.load_state()
        current = _actions(topic, st)
        if ((pending_id is not None and pending_id != current["pending_id"])
                or (state_revision is not None and state_revision != current["state_revision"])):
            raise ValueError("待办或议题状态已过期，请刷新后重试")
        if action not in current["actions"]:
            raise ValueError("当前议题状态不允许该操作")
        if action == "revive":
            reg = ModelRegistry.from_config(topic.config())
            if member_id:
                mid = canonical_id(member_id, reg.models, reg.workers)
                if mid not in reg.participants:
                    raise ValueError("要恢复的成员未启用或不存在")
                gone = [mid]
            else:
                gone = list(st["absent"])
            for mid in gone:
                st["absent"].pop(mid, None)
            pending = st.get("pending_human") or {}
            message = f"已恢复：{'、'.join(gone) or '无'}"
            if st["phase"] == "await_human" and pending.get("kind") == "members":
                if len(reg.available_brains(st)) >= 2:
                    st["phase"], st["pending_human"] = restore_member_wait(st, pending), None
                    message += "，已解除成员等待，可用 start 继续推进。"
                else:
                    message += "，可用成员仍不足两家，保留等待状态。"
            topic.save_state(st)
            topic.note(f"- 主人恢复了成员：{'、'.join(gone) or '（本来就没有缺席）'}")
        elif action == "cancel":
            cfg = topic.config()
            st["phase"], st["pending_human"] = "cancelled", None
            topic.save_state(st)
            topic.note("主人取消了议题。", heading="已取消")
            append_index(cfg, topic, "取消", st["mode"], "已取消", st["project_dir"])
            message = "已取消。"
        else:
            orchestrator = Orchestrator(topic)
            try:
                message = orchestrator.resolve(action, text)
            except SystemExit as e:
                raise ValueError(str(e)) from e
            st = orchestrator.st
        return {"message": message, "phase": st["phase"], **_actions(topic, st)}
    finally:
        topic.release()
