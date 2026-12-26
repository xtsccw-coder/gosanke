"""本地工作台的显式路由。HTTP 不接收命令、脚本、配置路径或待探测的地址。"""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote

from . import __version__, cli, config, magpie, materials, reports, services, updates, vault
from .agents import AntigravityMember, ClaudeMember, CodexMember
from .labor import LaborPool
from .registry import KINDS, ModelRegistry
from .winutil import expand, run_process, usable_script
from .services import settings, teams
from .topic import TopicLocked
from .web_security import (PREVIEW_TTL, Conflict, Previews, RequestError, audit, check_audit, idempotency_key,
                           read_request, validate_project_dir)

_PREFIX = "/api/v1/"
_ACTION = re.compile(r"topics/([^/]+)/(start|approve|reject|answer|skip|revive|cancel|report)")
_CONNECTION = re.compile(r"connections/([^/]+)/(check|refresh|verify)")
_TEAM_WRITES = {"settings/teams/save", "settings/teams/delete"}
_MUTATIONS = {"settings/save", "topics"} | _TEAM_WRITES
_POST = _MUTATIONS | {"session/exchange", "credentials/manage", "updates", "welcome", "demo", "topics/follow-up", "models/ollama", "settings/preview", "settings/backups", "settings/restore-preview", "models/validate",
                      "models/preview", "models/magpie", "projects/validate", "topics/preview", "settings/teams", "settings/teams/resolve"}


def _only(data, allowed, required=()):
    if not isinstance(data, dict) or data.keys() - allowed or not set(required) <= data.keys():
        raise RequestError(400, "缺少必要字段或包含未授权的字段")
    for name in ("start", "resume", "fast", "confirm_new_dir"):
        if name in data and type(data[name]) is not bool:
            raise RequestError(400, "开关必须是布尔值")


def _command(args, start):
    # 只供复制，不执行。正文不放进命令行历史，使用同内容的议题.md。
    def quote(value):
        return "'" + re.sub(r"['‘’]", lambda m: m[0] * 2, value) + "'"

    parts = ["gosanke new", "--title", quote(args["title"]), "--dir", quote(args["project_dir"]),
             "--brief", "'议题.md'"]
    for key, value in args["overrides"].items():
        if key == "schema_version":
            continue
        parts.extend(["--set", quote(key + "=" + json.dumps(value, ensure_ascii=False, separators=(",", ":")))])
    if args["fast"]:
        parts.append("--fast")
    if start:
        parts.append("--start")
    return " ".join(parts)


def _magpie_listener():
    """Only inspect the Windows IPv4 listener table. No network request, login or process launch."""
    if sys.platform != "win32":
        return False
    try:
        table = ctypes.windll.iphlpapi.GetTcpTable
        size = ctypes.c_ulong()
        if table(None, ctypes.byref(size), False) != 122 or not 4 <= size.value <= 16 * 1024 * 1024:
            return False
        buf = ctypes.create_string_buffer(size.value)
        if table(buf, ctypes.byref(size), False):
            return False
        count, = struct.unpack_from("<I", buf)
        # MIB_TCPROW is five DWORDs. Address and port use network byte order.
        for i in range(count):
            state, addr, port = struct.unpack_from("<I4s2s", buf, 4 + 20 * i)
            if state == 2 and addr in (b"\x7f\0\0\1", bytes(4)) and int.from_bytes(port, "big") == 3425:
                return True
    except (OSError, AttributeError, struct.error):
        pass
    return False


def _welcome(cfg, local_path):
    """只查本地环境。不执行外部程序，不探测供应商、密钥或登录状态。"""
    registry = ModelRegistry.from_config(cfg)
    configured = local_path is not None and Path(local_path).is_file()
    if local_path is not None and local_path in config._local_config_paths(config.DEFAULT_CONFIG):
        configured |= any(p.is_file() for p in config._local_config_paths(config.DEFAULT_CONFIG))
    records = Path(expand(cfg["record_root"]))
    parent = next((p for p in (records, *records.parents) if p.exists()), None)
    tools = {}
    names = {}
    for mid, mc in cfg["models"].items():
        kind = mc["interface"]
        label = mc.get("display") or mid
        if kind == "magpie" and isinstance(mc.get("model"), str) and mc["model"]:
            label = mc["model"]
        names[mid] = materials.redact(str(label))
        if (kind not in ("claude-cli", "codex-cli", "agy") or mc.get("enabled") is False
                or mc.get("max_calls") == 0):
            continue
        if kind == "codex-cli":
            member = CodexMember(mid, mc)
            found = bool(member.find_exe(allow_shell=False))
            if member.adapter() == "script":
                found = found and usable_script(member.script())
        elif kind == "agy":
            found = Path(AntigravityMember(mid, mc).exe()).is_file()
        else:
            found = Path(ClaudeMember(mid, mc).exe()).is_file()
        tools[mid] = bool(found)
    return dict(version=__version__, python=sys.version.split()[0], configured=configured,
                magpie_listener=_magpie_listener(),
                tool_types={mid: cfg["models"][mid]["interface"] for mid in tools},
                member_names={mid: names[mid] for mid in registry.available_brains()},
                read_only=local_path is None, records_writable=bool(parent and parent.is_dir() and os.access(parent, os.W_OK)),
                powershell=bool(shutil.which("powershell")), git=bool(shutil.which("git")),
                brains=list(registry.available_brains()), workers=list(registry.workers), tools=tools)


def _snapshot(topic, latest):
    frozen, _, _, effective = config._topic_config(topic.dir, latest)
    snapshot = settings.public_config(frozen or effective)
    current, actual = settings.public_config(latest), settings.public_config(effective)
    changes = []
    # 直接从三个白名单视图取值，避免整个模型增删时把嵌套脚本或密钥带回。
    for row in config.config_changes(topic.dir, latest=latest):
        path = row["path"].replace("members.", "models.", 1)
        if path == "labor.exclude":
            path = "risk.block"

        def lookup(obj):
            for key in path.split("."):
                obj = obj.get(key) if isinstance(obj, dict) else None
            return obj

        before, after, used = map(lookup, (snapshot, current, actual))
        if before != after or before != used:
            changes.append(dict(path=path, snapshot=before, latest=after, effective=used, effect=row["effect"]))
    return dict(snapshot=snapshot, settings=actual, config_changes=changes,
                config_summary=config.config_summary(changes) if changes else "", scope="frozen_topic")


def _magpie_directory(cfg, *, ollama=False):
    """首次接入只允许读默认本机目录。不能由请求指定地址、凭据或启动程序。"""
    mc = (dict(interface="openai-api", base_url=magpie.OLLAMA_URL, allow_empty_key=True) if ollama
          else dict(interface="magpie", base_url=magpie.DEFAULT_URL, access="text"))
    try:
        names = magpie.ollama_models() if ollama else magpie.list_models(mc)
    except magpie.GatewayError:
        if ollama:
            raise RequestError(502, "请先启动本机 Ollama，再读取型号") from None
        raise RequestError(502, "无法连接本地代理，未能刷新模型目录") from None
    risk = magpie.policy(cfg)
    rows = []
    for name in dict.fromkeys(names):
        if not magpie._valid_id(name) or materials.redact(name) != name:
            continue
        hits = magpie.assess(mc, name, risk)
        rows.append(dict(model=name, blocked=any(not h["allowed"] for h in hits), risks=hits))
    return dict(base_url=mc["base_url"], entries=rows)


def _model_preview(cfg, data):
    """只接收型号和强度。网关地址、密钥、标签映射一律取自服务端。"""
    _only(data, {"id", "model", "effort"}, {"id", "model"})
    mid = data["id"]
    if not isinstance(mid, str):
        raise ValueError("模型 ID 无效")
    old = cfg["models"].get(mid) if mid else {"interface": "agy"}
    if not old or old["interface"] not in ("agy", "magpie"):
        raise RequestError(404, "没有可预览的接口")
    fields = {k: data[k] for k in ("model", "effort") if k in data}
    settings._validate_model(old, fields, True)
    mc = {**old, **fields}
    if mc["interface"] == "agy":
        rows = []
        for kind in KINDS:
            try:
                args = AntigravityMember.model_args(mc, kind)
            except ValueError:
                raise RequestError(400, "agy 强度无效或与标签冲突。请使用基名或匹配的强度。") from None
            label = args[1] if "--model" in args else ""
            if not isinstance(label, str):
                raise ValueError("标签无效")
            rows.append(dict(stage=kind, model=label, effort=args[-1] if "--effort" in args else ""))
        return dict(stages=rows)
    try:
        directory = magpie.list_models(mc)
    except magpie.GatewayError:
        raise RequestError(502, "无法查询模型目录") from None
    return dict(models=directory, **_matches(cfg, mid, mc, directory, _model_names(mc)))


def _model_names(mc):
    specs = mc.get("model", "")
    return list(dict.fromkeys(specs.values() if isinstance(specs, dict) else [specs]))


def _matches(cfg, mid, mc, directory, names):
    matches, blocks, warnings = [], [], []
    for name in names:
        if not name:
            continue
        result = magpie.resolve_model(mc, name, risk=magpie.policy(cfg), models=directory)
        matches.append(dict(member=mid, rule=name, model=result.model))
        for hit in result.risks:
            (warnings if hit["allowed"] else blocks).append(dict(hit, member=mid))
    return dict(matches=matches, risk_blocks=blocks, risk_warnings=warnings)


def _topic_preview(cfg, args):
    preview = services.preview_topic(cfg, **args)
    effective = config.apply_overrides(cfg, args["overrides"])
    preview["matches"] = []
    for mid in dict.fromkeys(preview["brains"] + preview["workers"]):
        mc = effective["models"][mid]
        if mc["interface"] != "magpie":
            continue
        rules = [s for s in _model_names(mc) if s.startswith("pick:")]
        if not rules:
            continue
        try:
            directory = magpie.list_models(mc)
        except magpie.GatewayError:
            directory = []
        result = _matches(effective, mid, mc, directory, rules)
        for key in result:
            preview[key].extend(result[key])
    preview["proposals"] = []
    for entry in preview["call_plan"]:
        mid = entry["member"]
        mc = effective["models"][mid]
        requested = config.per_kind(mc.get("model"), "deliberate", "")
        route = next((r["model"] for r in preview["matches"]
                      if r["member"] == mid and r["rule"] == requested), "")
        info = reports.identity(mc, "propose", {"resolved_model": route})
        if info["model_source"] == "selected":
            info["model_source"] = "estimated"
        preview["proposals"].append(dict(member=mid, **info))
    return preview


def _key_status(mc):
    if mc.get("desktop_key"):
        try:
            return "stored" if vault.exists(mc) else "missing"
        except (OSError, ValueError):
            return "inaccessible"
    if mc.get("api_key_dpapi"):
        return "external"
    if mc.get("api_key_env"):
        return "environment"
    return "none"


def _verify_directory(mc, names):
    if mc["interface"] not in ("openai-api", "anthropic-api"):
        raise RequestError(400, "仅 HTTP 模型支持此检查")
    try:
        directory = magpie.list_models(mc)
    except magpie.GatewayError as e:
        status = getattr(e, "http_status", None)
        reason = {401: "unauthorized", 403: "forbidden", 404: "no_directory", 429: "rate_limit"}.get(status)
        if not reason:
            reason = "credential" if getattr(e, "credential", False) else "unreachable"
        return dict(ok=False, status=reason)
    selected = set(filter(None, names))
    return dict(ok=True, status="listed" if selected and selected.issubset(directory) else "unlisted",
                count=len(directory))


def _connection(cfg, mid, action):
    mc = cfg["models"].get(mid)
    if not mc:
        raise RequestError(404, "没有这个模型")
    names = _model_names(mc)
    if action == "verify":
        return _verify_directory(mc, names)
    try:
        live = mc["interface"] == "magpie" or action == "refresh" and mc["interface"] in ("openai-api", "anthropic-api")
        directory = magpie.list_models(mc) if live else None
        if action == "refresh":
            if mc["interface"] == "agy":
                names.extend(x for x in mc.get("model_labels", {}).values() if isinstance(x, str))
            return dict(models=directory if live else list(dict.fromkeys(m for m in names if m)),
                        source="live" if live else "configured")
        ok, diagnostic = cli._doctor_check(mid, mc, LaborPool(cfg), False, models=directory)
    except magpie.GatewayError:
        if action == "refresh":
            if mc["interface"] == "magpie":
                raise RequestError(502, "无法连接本地代理，未能刷新模型目录") from None
            raise RequestError(502, "服务商目录不可用，仍可手动填写型号") from None
        # 空目录阻止 pick: 再次联网，静态型号仍按当前策略评估风险。
        directory, ok, diagnostic = [], False, ""
    risks = []
    for name in names:
        if directory is not None and name.startswith("pick:"):
            risks.extend(magpie.resolve_model(mc, name, risk=magpie.policy(cfg), models=directory).risks)
        else:
            risks.extend(magpie.assess(mc, name, magpie.policy(cfg)))
    # doctor 的原始诊断可能包含账号、路径或第三方输出。
    evidence = {"claude-cli": "auth", "codex-cli": "tool", "agy": "signature", "magpie": "catalog"}.get(mc["interface"], "local")
    if mc["interface"] == "agy" and not ok and diagnostic.startswith("无法完成签名检查"):
        evidence = "signature_unavailable"
    if mc["interface"] == "codex-cli" and mc.get("adapter", "exec") == "script":
        evidence = "script"
    elif mc["interface"] == "codex-cli" and ok:
        evidence = "codex_auth"
        try:
            result = run_process([CodexMember(mid, mc).find_exe(), "login", "status"], timeout=15)
            ok = result.returncode == 0 and not result.timed_out
        except OSError:
            ok = False
    return dict(ok=ok, status="available" if ok else "unavailable", evidence=evidence,
                risk_blocks=[r for r in risks if not r["allowed"]], risk_warnings=[r for r in risks if r["allowed"]])


def _launch(t):
    result = services.start_topic(t)
    return dict(started=result.status == "running", status=result.status, pid=result.pid, ok=result.code == 0)


def _launch_after_commit(t):
    """立项或决策已经落盘，后续启动单独报告，避免客户端重复提交。"""
    try:
        result = _launch(t)
    except Exception:
        return dict(started=False, status="failed", pid=0, launch_ok=False)
    result["launch_ok"] = result.pop("ok")
    return result


class Workbench:
    def __init__(self, server, local_path):
        self.server = server
        self.local_path = Path(local_path) if local_path is not None else None
        self.lock = threading.RLock()
        self.previews = Previews()
        self.replays = {}
        self.demo_lock = threading.Lock()
        self.credential_exe = None
        self.credential_lock = threading.Lock()
        self.updates = updates.Manager(config.ROOT, local_path is not None)

    @property
    def cfg(self):
        return self.server.cfg

    def config_snapshot(self):
        with self.lock:
            return config.snapshot_config(self.cfg)

    def revision(self):
        return settings.revision(self.cfg, settings._read(self.local_path) if self.local_path else None)

    def projects(self):
        # 先按议题更新时间排序。每次请求单独核对目录，不跨请求复用许可或路径解析结果。
        entries = sorted(self.server.topic_entries(), key=lambda item: item[1].st_mtime_ns, reverse=True)
        checked, recent = set(), {}
        for path, _ in entries:
            try:
                raw = config.read_json(path / "state.json")["project_dir"]
                if not isinstance(raw, str) or raw in checked:
                    continue
                checked.add(raw)
                project = validate_project_dir(raw, ())["path"]
                recent[project] = None
                if len(recent) == 50:
                    break
            except (OSError, KeyError, ValueError, TypeError, RecursionError):
                continue
        return list(recent)

    def topic(self, name):
        topic = self.server.find_topic(name)
        if topic is None:
            raise RequestError(404, "找不到这个议题")
        return topic

    def get(self, route):
        if route == "updates":
            return self.updates.status()
        if route == "capabilities":
            return {**services.capabilities(self.config_snapshot()),
                    "features": {"settings": True, "topic_preview": True, "decisions": True, "connections": True}}
        if route == "settings":
            with self.lock:
                desktop = self.credential_exe is not None and self.local_path is not None
                return dict(read_only=self.local_path is None, native_keys=desktop,
                            key_states={k: _key_status(mc) for k, mc in self.cfg["models"].items()
                                        if mc["interface"] in ("openai-api", "anthropic-api")} if desktop else {},
                            **services.sanitized_settings(self.cfg, self.local_path))
        if route == "projects":
            return {"projects": self.projects()}
        match = re.fullmatch(r"topics/([^/]+)/(settings|actions|report)", route)
        if match:
            t = self.topic(match[1])
            if match[2] == "report":
                return reports.preview(t)
            return services.actions(t) if match[2] == "actions" else _snapshot(t, self.config_snapshot())
        raise RequestError(404, "没有这个接口")

    def preview(self, data):
        _only(data, settings.COMMON | {"title", "project_dir", "brief_text", "brief", "overrides",
                                       "fast", "start", "settings_revision"}, {"title", "project_dir"})
        title = data["title"]
        brief = data.get("brief_text", data.get("brief"))
        if isinstance(brief, dict):
            _only(brief, {"text"}, {"text"})
            brief = brief["text"]
        if (not isinstance(title, str) or not title.strip() or not title.isprintable() or len(title) > 200
                or not isinstance(brief, str) or not brief.strip() or "\0" in brief or len(brief) > 120000
                or "brief" in data and "brief_text" in data):
            raise RequestError(400, "标题或议题书为空、过长或格式不正确")
        with self.lock:
            rev = self.revision()
            cfg = config.snapshot_config(self.cfg)
        if data.get("settings_revision", rev) != rev:
            raise Conflict()
        project = validate_project_dir(data["project_dir"], self.projects())
        over = data.get("overrides", {})
        _only(over, settings.COMMON)
        direct = {k: data[k] for k in settings.COMMON if k in data}
        if over.keys() & direct.keys():
            raise RequestError(400, "议题设置重复")
        args = dict(title=title.strip(), project_dir=project["path"], brief_text=brief, fast=data.get("fast", False),
                    overrides=settings.topic_overrides(cfg, {**over, **direct}))
        # 查询目录可能超时。预览不占用写锁，签发预览 ID 前重新核对版本。
        preview = _topic_preview(cfg, args)
        start = data.get("start", False)
        confirm = project["requires_confirmation"]
        with self.lock:
            if rev != self.revision():
                raise Conflict()
            key = self.previews.put((rev, args, confirm, start, preview))
        return dict(**preview, preview_id=key, expires_in=PREVIEW_TTL, requires_new_dir_confirmation=confirm,
                    start=start, cli_command=_command(args, start), settings_revision=rev)

    def create(self, data, record):
        _only(data, {"preview_id", "confirm_new_dir", "start"}, {"preview_id"})
        key = data["preview_id"]
        rev, args, confirm, start, preview = self.previews.get(key)
        if rev != self.revision():
            raise Conflict()
        if preview["risk_blocks"]:
            raise RequestError(422, "代理风险阻断，不能立项")
        path = validate_project_dir(args["project_dir"], self.projects())
        if path["path"] != args["project_dir"]:
            raise Conflict("目录目标已改变，请重新预览")
        if (confirm or path["requires_confirmation"]) and not data.get("confirm_new_dir"):
            raise RequestError(400, "请明确确认新项目目录")
        current = _topic_preview(self.cfg, args)
        if current["matches"] != preview["matches"]:
            raise Conflict("自动匹配的型号已变化，请重新预览并确认风险")
        if current != preview:
            raise Conflict("议题配置发生变化，请重新预览")
        if data.get("start", start) and any(not row["model"] for row in preview["matches"]):
            raise RequestError(422, "自动选模暂不可用，请刷新目录或仅创建")
        del self.previews.items[key]
        t = services.create_topic(self.cfg, **args, include_local=self.server.include_local)
        record.update(topic=t.dir.name, after_phase="propose", config_revision=rev)
        result = _launch_after_commit(t) if data.get("start", start) else dict(started=False, pid=0, status="created")
        return dict(name=t.dir.name, **result)

    def mutate(self, route, data, record):
        if route in _TEAM_WRITES:
            delete = route == "settings/teams/delete"
            required = {"name", "base_revision", "teams_revision"}
            if not delete:
                required.add("roles")
            _only(data, required if delete else required | {"previous"}, required)
            result = teams.change(self.cfg, self.local_path, delete=delete, **data)
            record["config_revision"] = result["teams_revision"]
            return result
        if route == "settings/save":
            _only(data, {"preview_id", "base_revision"}, {"preview_id", "base_revision"})
            return services.save_settings(self.cfg, self.local_path, idempotency_key=record["key"], **data)
        if route == "topics":
            return self.create(data, record)
        match = _ACTION.fullmatch(route)
        t, action = self.topic(match[1]), match[2]
        record.update(topic=t.dir.name, before_phase=t.load_state()["phase"])
        if action == "report":
            _only(data, {"digest"}, {"digest"})
            current = reports.preview(t)
            if current["digest"] != data["digest"]:
                raise Conflict("议题有新进展，请重新预览报告")
            return dict(path=reports.save(t, current["markdown"]))
        if action == "start":
            _only(data, set())
            result = _launch(t)
            record["after_phase"] = t.load_state()["phase"]
        else:
            allowed = {"pending_id", "state_revision", "resume"}
            if action == "revive":
                allowed.add("member_id")
            if action in ("approve", "reject", "answer"):
                allowed.add("text")
            _only(data, allowed)
            for k in data.keys() - {"resume"}:
                if not isinstance(data[k], str):
                    raise RequestError(400, "参数须为字符串")
            if not data.get("pending_id") and not (action in ("revive", "cancel") and data.get("state_revision")):
                raise RequestError(400, "请提供待办或状态版本")
            resume = data.pop("resume", False)
            try:
                result = services.decide(t, action, **data)
            except ValueError as e:
                if "过期" in str(e):
                    raise Conflict() from None
                raise
            record["after_phase"] = result["phase"]
            if resume and result["phase"] not in ("await_human", "done", "cancelled"):
                result.update(_launch_after_commit(t))
        return result

    def write(self, handler, route, data, digest):
        if (route == "settings/save" or route in _TEAM_WRITES) and self.local_path is None:
            raise RequestError(403, "隔离模式未指定本机配置文件")
        key = idempotency_key(handler.headers, data)
        with self.lock:
            cached = self.replays.get(key)
            if cached:
                if cached[:2] != (route, digest):
                    audit(self.cfg, "idempotency", key=key, result="conflict")
                    raise Conflict("幂等键已用于另一请求")
                return cached[2]
            # 同一服务生命周期内不淘汰已完成的写操作。达到上限后拒绝新写入。
            if len(self.replays) >= 16384:
                raise RequestError(503, "操作记录已满，请重启工作台")
            action = {"settings/save": "settings.save", "topics": "topics.create", "settings/teams/save": "teams.save",
                      "settings/teams/delete": "teams.delete"}.get(route, route.rsplit("/", 1)[-1])
            check_audit(self.cfg)
            record = dict(action=action, key=key)
            status, result = _response(lambda: self.mutate(route, data, record))
            if action == "start" and status == 200 and result.get("status") == "busy":
                status = 409
            if action != "settings.save" or status != 200:
                outcome = {403: "forbidden", 409: "conflict"}.get(status, "ok" if result["ok"] else "error")
                try:
                    audit(self.cfg, **record, result=outcome, pid=result.get("pid", 0))
                except OSError:
                    status, result = 500, {"ok": False, "error": "审计写入失败，操作可能已执行，请刷新确认"}
            self.replays[key] = (route, digest, (status, result))
            return status, result

    def manage_key(self, data):
        fields = {"mid", "action", "base_revision"}
        _only(data, fields, fields)
        if self.local_path is None or self.credential_exe is None:
            raise RequestError(403, "请在桌面版管理密钥")
        mid, action = data["mid"], data["action"]
        if not isinstance(mid, str) or action not in ("save", "replace", "remove"):
            raise RequestError(400, "无效的密钥操作")
        if not self.credential_lock.acquire(blocking=False):
            raise Conflict("请先完成已打开的密钥窗口")
        try:
            with self.lock:
                if data["base_revision"] != self.revision():
                    raise Conflict()
                mc = self.config_snapshot()["models"].get(mid)
                if not mc or not mc.get("desktop_key"):
                    raise RequestError(400, "请先保存使用 Windows 加密的模型")
                expected = vault.fingerprint(mc)
                if (action == "save") != (expected is None):
                    raise Conflict("密钥状态已变化，请刷新")
                check_audit(self.cfg)
            # Do not hold the workbench lock while the user is typing.
            blob = vault.prompt(self.credential_exe, mc, action)
            if blob is None:
                return dict(status="cancelled")
            with self.lock:
                if data["base_revision"] != self.revision():
                    raise Conflict()
                check_audit(self.cfg)
                vault.store(mc, expected, blob)
                audit(self.cfg, "credential." + action, source="desktop", key="", changed_fields=["credential"])
                return dict(status="removed" if action == "remove" else "stored")
        except subprocess.TimeoutExpired:
            raise RequestError(408, "密钥窗口已超时，请重新打开") from None
        except (OSError, vault.VaultError):
            raise RequestError(400, "无法管理本机密钥，请检查当前 Windows 用户和文件夹权限") from None
        finally:
            self.credential_lock.release()

    def post(self, route, data):
        if route == "credentials/manage":
            return self.manage_key(data)
        if route in ("models/validate", "settings/preview") and not self.credential_exe:
            changes = data.get("changes")
            rows = changes.get("models") if isinstance(changes, dict) else None
            models = [data.get("model")] if route == "models/validate" else (rows.values() if isinstance(rows, dict) else ())
            if any(isinstance(mc, dict) and "use_desktop_key" in mc for mc in models):
                raise RequestError(403, "请在桌面版管理密钥")
        if route == "updates":
            _only(data, {"action", "version"}, {"action"})
            action = data["action"]
            if action not in ("check", "enable", "disable", "download", "cancel", "rollback"):
                raise RequestError(400, "无效的更新操作")
            if action == "download":
                if not isinstance(data.get("version"), str) or not re.fullmatch(updates.VERSION, data["version"]):
                    raise RequestError(400, "请重新检查版本")
            elif "version" in data:
                raise RequestError(400, "无效的版本参数")
            if self.local_path is None or not self.updates.enabled:
                raise RequestError(403, "仅可在 Windows 便携版中更新")
            try:
                self.updates.request(action, data.get("version", ""))
                if action == "enable":
                    self.updates.daily()
                return self.updates.status()
            except updates.UpdateError:
                raise Conflict("更新状态已变化或另一个更新正在运行，请刷新") from None
            except OSError:
                raise RequestError(400, "无法写入更新目录，请检查权限和磁盘空间") from None
        if route == "session/exchange":
            _only(data, {"bootstrap_token"}, {"bootstrap_token"})
            return self.server.sessions.exchange(data["bootstrap_token"])
        if route == "welcome":
            _only(data, set())
            with self.lock:
                return dict(base_revision=self.revision(), **_welcome(self.config_snapshot(), self.local_path))
        if route == "demo":
            _only(data, set())
            if not self.demo_lock.acquire(blocking=False):
                raise Conflict("演示正在运行，请稍后重试")
            try:
                from .demo import run_demo
                return run_demo(with_report=True)
            finally:
                self.demo_lock.release()
        if route == "projects/validate":
            _only(data, {"project_dir", "path"})
            if len(data) != 1:
                raise RequestError(400, "需要一个项目目录")
            try:
                return validate_project_dir(next(iter(data.values())), self.projects())
            except ValueError as e:
                raise RequestError(400, str(e)) from None
        if route == "models/preview":
            return _model_preview(self.config_snapshot(), data)
        if route in ("models/magpie", "models/ollama"):
            _only(data, set())
            if self.local_path is None:
                raise RequestError(403, "隔离模式未指定本机配置文件")
            return _magpie_directory(self.config_snapshot(), ollama=route == "models/ollama")
        if route == "models/validate":
            fields = {"mid", "model", "base_revision"}
            _only(data, fields, fields)
            with self.lock:
                if self.revision() != data["base_revision"]:
                    raise Conflict()
                return settings.preview_model(self.config_snapshot(), mid=data["mid"], model=data["model"])
        match = _CONNECTION.fullmatch(route)
        if match:
            _only(data, set())
            return _connection(self.config_snapshot(), match[1], match[2])
        if route == "topics/follow-up":
            _only(data, {"name", "state_revision"}, {"name", "state_revision"})
            t = self.topic(data["name"])
            state = t.load_state()
            if services.actions(t, state=state)["state_revision"] != data["state_revision"]:
                raise Conflict()
            return reports.follow_up(state)
        if route == "topics/preview":
            return self.preview(data)
        with self.lock:
            if self.local_path is None:
                raise RequestError(403, "隔离模式未指定本机配置文件")
            if route == "settings/teams":
                _only(data, set())
                return teams.listing(self.local_path)
            if route == "settings/teams/resolve":
                fields = {"base_revision", "teams_revision", "name", "mode"}
                _only(data, fields, fields)
                return teams.resolve(self.cfg, self.local_path, **data)
            if route == "settings/backups":
                _only(data, set())
                return settings.backups(self.local_path)
            if route == "settings/restore-preview":
                _only(data, {"base_revision", "backup_id"}, {"base_revision", "backup_id"})
                return settings.preview_backup(self.cfg, self.local_path, **data)
            _only(data, {"base_revision", "changes"}, {"base_revision", "changes"})
            return services.preview_settings(self.cfg, self.local_path, **data)


def _response(call):
    try:
        return 200, {"ok": True, **settings._visible(call())}
    except RequestError as e:
        return e.status, {"ok": False, "error": str(e)}
    except TopicLocked:
        return 409, {"ok": False, "error": "议题正忙，请刷新后重试"}
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        return 400, {"ok": False, "error": "请求参数或配置无效，请检查字段、权限和额度"}
    except Exception:
        # 不回显底层异常、文件路径、代理响应或命令行。
        return 500, {"ok": False, "error": "工作台操作失败"}


def handle(handler, path):
    api = handler.server.api
    route = unquote(path[len(_PREFIX):])
    if handler.command != "POST":
        status, result = _response(lambda: api.get(route))
    elif route not in _POST and not _ACTION.fullmatch(route) and not _CONNECTION.fullmatch(route):
        return handler._refuse()
    else:
        try:
            data, digest = read_request(handler, exchange=route == "session/exchange")
            if route in _MUTATIONS or _ACTION.fullmatch(route):
                status, result = api.write(handler, route, data, digest)
            else:
                status, result = _response(lambda: api.post(route, data))
            handler.server.last_hit = time.monotonic()
        except RequestError as e:
            status, result = e.status, {"ok": False, "error": str(e)}
        except OSError:
            status, result = 500, {"ok": False, "error": "读写失败，请检查审计记录"}
    handler._json(result, status)
