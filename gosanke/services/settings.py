"""本机设置的白名单投影、差异预览和原子保存。只接收调用方指定的目标路径。"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import tempfile
import threading
from pathlib import Path

from .. import config, magpie, materials, transports
from ..agents import AntigravityMember
from ..registry import EFFORTS, INTERFACES, KINDS, ModelRegistry, validate_id
from ..topic import MODE_TEXT, POLICY_TEXT
from ..web_security import Conflict, PREVIEW_TTL, Previews, RequestError, audit, check_audit
from ..winutil import NamedMutex, topic_mutex_name

COMMON = {"brains", "workers", "executors", "chair", "chair_fallback", "finalizer", "reviewers", "critique_peers",
          "max_parallel", "max_calls", "critique", "team_name", "policy", "mode", "labor", "models",
          "call_retries", "invalid_json_retries"}
_LABOR = {"enabled", "max_per_phase", "max_total"}
_TOPIC_MODEL = {"display", "enabled", "model", "effort", "max_calls", "note", "min_interval_sec"}
_MODEL = _TOPIC_MODEL | {"interface", "share_files", "inline_max_chars", "api_key_env", "base_url",
                         "thinking_mode", "effort_budgets", "effort_param", "effort_map",
                         "allow_empty_key", "readonly_no_shell"}
_ENV = re.compile("[A-Za-z_][A-Za-z0-9_]*")
_CREDENTIALS = {"api_key_dpapi", "oauth_token_dpapi", "api_key", "oauth_token", "desktop_key"}
_PROTECTED_MODEL = _CREDENTIALS | {"task_script", "exe", "claude_exe", "gateway_conf", "gateway_launcher"}
_previews = Previews()
_lock = threading.RLock()


def _fields(obj, allowed):
    if not isinstance(obj, dict) or obj.keys() - allowed:
        raise ValueError("包含不允许修改的字段，或字段格式不正确")


def _strings(value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("需要字符串列表")


def _validate_model(old, mc, topic):
    _fields(mc, _TOPIC_MODEL if topic else _MODEL | {"use_desktop_key"})
    if mc.get("allow_empty_key") or old.get("allow_empty_key") and old.get("base_url") == magpie.OLLAMA_URL:
        merged = {**old, **mc}
        if (merged.get("interface") != "openai-api" or merged.get("base_url") != magpie.OLLAMA_URL
                or any(merged.get(k) for k in _CREDENTIALS | {"api_key_env", "use_desktop_key"})):
            raise ValueError("免密向导只允许本机 Ollama 默认地址")
    if "use_desktop_key" in mc:
        if (mc["use_desktop_key"] is not True or old.get("interface", mc.get("interface")) not in
                ("openai-api", "anthropic-api") or "api_key_env" in mc or old.get("api_key_dpapi")
                or old.get("desktop_key") or old.get("driver", "http") != "http" or old.get("allow_empty_key")):
            raise ValueError("不支持此密钥来源")
    if old.get("desktop_key") and "api_key_env" in mc:
        raise ValueError("不允许改绑本机密钥")
    for key, value in mc.items():
        if key in ("enabled", "allow_empty_key", "readonly_no_shell", "use_desktop_key"):
            if type(value) is not bool:
                raise ValueError("开关必须是布尔值")
        elif key in ("model", "effort"):
            if isinstance(value, dict):
                _fields(value, {*KINDS, "default"})
            for v in value.values() if isinstance(value, dict) else [value]:
                if not isinstance(v, str) or not v.isprintable() or v.startswith("-") or materials.redact(v) != v:
                    raise ValueError("型号或思考强度无效")
        elif key in ("effort_map", "effort_budgets"):
            _fields(value, set(EFFORTS))
            for v in value.values():
                if not (isinstance(v, str) and v.strip() if key == "effort_map" else type(v) is int and v > 0):
                    raise ValueError("思考映射或额度无效")
        elif key == "share_files":
            _strings(value)
        elif key == "min_interval_sec":
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or value < max(10, old.get(key, 10))):
                raise ValueError("不得降低调用间隔")
        elif key in ("max_calls", "inline_max_chars"):
            if not (key == "max_calls" and value is None) and (type(value) is not int or value < 0):
                raise ValueError("额度无效")
        elif not isinstance(value, str) or materials.redact(value) != value:
            raise ValueError("字段值无效或含有凭据")
    if "api_key_env" in mc and not _ENV.fullmatch(mc["api_key_env"]):
        raise ValueError("只能填写环境变量名")
    if old and mc.get("interface", old["interface"]) != old["interface"]:
        raise ValueError("不能给已登记的模型更换接口")
    interface = old.get("interface", mc.get("interface"))
    if interface not in ("openai-api", "anthropic-api", "magpie") and mc.keys() & {"base_url", "api_key_env"}:
        raise ValueError("该接口不能指定密钥或地址")
    if "base_url" in mc:
        url = magpie.base_url(mc)
        if any(old.get(k) for k in _CREDENTIALS | {"api_key_env"}) and url != magpie.base_url(old):
            raise ValueError("禁止改绑已有密钥的地址")


def validate_changes(cfg, changes, *, topic=False):
    _fields(changes, COMMON if topic else COMMON | {"risk"})
    for key, value in changes.items():
        if key == "executors" and value is None:
            continue
        if key in ("brains", "workers", "executors", "chair_fallback", "reviewers"):
            if key != "reviewers" or value != "brains":
                _strings(value)
        elif key in ("chair", "finalizer", "team_name", "mode", "policy"):
            if not isinstance(value, str) or (key != "finalizer" and not value.strip()):
                raise ValueError("需要有效的名称或模式")
        elif key == "critique" and type(value) is not bool:
            raise ValueError("critique 必须是布尔值")
        elif key in ("call_retries", "invalid_json_retries"):
            if type(value) is not int or not 0 <= value <= 3:
                raise ValueError("重试和补交次数须为 0 至 3 的整数")
        elif key in ("max_parallel", "max_calls", "critique_peers"):
            if key == "critique_peers" and value in (None, "all"):
                continue
            if type(value) is not int or value <= 0:
                raise ValueError("预算、并发数和交叉评审数须为正整数")
    labor = changes.get("labor", {})
    _fields(labor, _LABOR)
    for key, v in labor.items():
        if not (type(v) is bool if key == "enabled" else type(v) is int and v >= 0):
            raise ValueError("力工开关或额度无效")
    risk = changes.get("risk", {})
    _fields(risk, {"warn", "block"})
    for rules in risk.values():
        _strings(rules)
    if "block" in risk and set(magpie.policy(cfg)["block"]) - set(risk["block"]):
        raise ValueError("不能删除现有阻断规则")
    models = changes.get("models", {})
    if not isinstance(models, dict):
        raise ValueError("models 必须是以模型 ID 为键的对象")
    for mid, mc in models.items():
        validate_id(mid)
        old = cfg["models"].get(mid)
        if mc is None and old and not topic:
            continue
        if topic and not old:
            raise ValueError("不能在本次议题中新增模型")
        _validate_model(old or {}, mc, topic)


def _review(cfg, changes):
    reg = ModelRegistry.from_config(cfg)
    if cfg.get("mode", "work") not in MODE_TEXT or cfg.get("policy", "plan") not in POLICY_TEXT:
        raise ValueError("无效的模式或策略")
    if reg.brain_count < 2:
        raise ValueError("至少需要两家可用大脑")
    for key in ("chair", "finalizer"):
        selected = changes.get(key) if key == "chair" else cfg.get(key)
        if selected and selected not in reg.available_brains():
            raise ValueError("主席和收尾核验人须为可用大脑")
    if set(changes.get("chair_fallback", [])) - set(reg.brains):
        raise ValueError("候补主席须为已启用大脑")
    if isinstance(changes.get("reviewers"), list) and set(changes["reviewers"]) - set(reg.reviewers):
        raise ValueError("审查人没有对应权限")
    if set(changes.get("executors") or []) - set(reg.executors):
        raise ValueError("执行者须为已启用的大脑或力工")
    for mc in cfg["models"].values():
        if mc["interface"] == "agy":
            for kind in KINDS:
                AntigravityMember.model_args(mc, kind)
        if mc["interface"] in ("openai-api", "anthropic-api", "magpie"):
            transports.validate(mc)
    return magpie.static_risks(cfg, reg)


def topic_overrides(cfg, changes):
    validate_changes(cfg, changes, topic=True)
    patch = {"schema_version": 2, **changes}
    _review(config.apply_overrides(cfg, patch), changes)
    return patch


def _visible(value):
    if isinstance(value, dict):
        return {k: _visible(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_visible(v) for v in value]
    return materials.redact(value) if isinstance(value, str) else value


def public_config(cfg):
    out = {k: cfg[k] for k in COMMON - {"models", "labor"} if k in cfg}
    out["labor"] = {k: v for k, v in cfg.get("labor", {}).items() if k in _LABOR}
    out["risk"] = magpie.policy(cfg)
    out["models"] = {}
    for mid, mc in cfg["models"].items():
        row = {k: v for k, v in mc.items() if k in _MODEL}
        if mc.get("desktop_key"):
            row["use_desktop_key"] = True
        if not isinstance(row.get("api_key_env"), str) or not _ENV.fullmatch(row["api_key_env"]):
            row.pop("api_key_env", None)
        for field, value in list(row.items()):
            if isinstance(value, dict):
                allowed = set(EFFORTS) if field in ("effort_map", "effort_budgets") else {*KINDS, "default"}
                row[field] = {k: v for k, v in value.items() if k in allowed and isinstance(v, (int, str))}
            elif isinstance(value, list):
                row[field] = [v for v in value if isinstance(v, str)]
        if "base_url" in row:
            try:
                row["base_url"] = (magpie.OLLAMA_URL if mc.get("allow_empty_key") and
                                   mc["base_url"] == magpie.OLLAMA_URL else magpie.route(mc))
            except ValueError:
                row.pop("base_url")
        out["models"][mid] = row
    return _visible(out)


def _read(path):
    if not os.path.lexists(path):
        return None
    if not materials._plain(path):
        raise ValueError("配置文件不可为链接")
    return path.read_bytes()


def revision(cfg, raw):
    effective = json.dumps(config.snapshot_config(cfg), sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(effective + (b"\0" + raw if raw is not None else b"\1")).hexdigest()


def sanitized_settings(cfg, local_path):
    raw = _read(Path(local_path)) if local_path is not None else None
    return dict(settings=public_config(cfg), base_revision=revision(cfg, raw), local_config_exists=raw is not None,
                **_visible(magpie.static_risks(cfg, ModelRegistry.from_config(cfg))))


def _diff(before, after, prefix=""):
    for key in sorted(before.keys() | after.keys()):
        path = prefix + key
        left, right = before.get(key), after.get(key)
        if isinstance(left, dict) and isinstance(right, dict):
            yield from _diff(left, right, path + ".")
        elif left != right or (key in before) != (key in after):
            yield dict(path=path, before=left, after=right)


def _check_binding(cfg, mc):
    if not mc.get("api_key_env"):
        return
    bound = {magpie.base_url(old) for old in cfg["models"].values()
             if (old.get("api_key_env") or "").casefold() == mc["api_key_env"].casefold()}
    if bound and magpie.base_url(mc) not in bound:
        raise RequestError(400, "不能将已绑定的密钥转至另一地址")


def preview_model(cfg, *, mid, model):
    """向导仅做离线校验，不读取密钥、不访问用户给出的 URL，也不产生可提交的保存凭据。"""
    try:
        validate_id(mid)
    except ValueError:
        raise RequestError(400, "模型 ID 格式不正确或使用了保留名") from None
    if any(key.casefold() == mid.casefold() for key in cfg["models"]):
        raise RequestError(400, "模型 ID 已存在")
    _fields(model, {"interface", "display", "model", "effort", "base_url", "api_key_env", "use_desktop_key",
                    "max_calls", "note", "enabled", "allow_empty_key"})
    interface = model.get("interface")
    if interface not in INTERFACES or materials.redact(mid) != mid:
        raise ValueError("无效的接口或名称")
    try:
        _validate_model({}, model, False)
    except magpie.GatewayError:
        raise RequestError(400, "请检查接口地址，只有本机回环地址可用 HTTP") from None
    mc = dict(model)
    if mc.pop("use_desktop_key", False):
        mc["desktop_key"] = secrets.token_hex(16)
    if interface != "magpie":
        raw_model = mc.get("model", "")
        names = list(raw_model.values()) if isinstance(raw_model, dict) else [raw_model]
        if any(name.startswith("pick:") for name in names):
            raise RequestError(400, "请检查型号，只有 magpie 支持 pick: 规则")
    if interface in ("openai-api", "anthropic-api", "magpie"):
        if not mc.get("base_url"):
            raise RequestError(400, "请填写接口的基础地址")
        url = magpie.base_url(mc)
        if url.lower().endswith(("/chat/completions", "/v1/messages", "/models")):
            raise RequestError(400, "只填基础地址，请去掉请求路径")
        if interface == "magpie":
            mc["access"] = "text"
        elif not mc.get("api_key_env") and not mc.get("desktop_key") and not mc.get("allow_empty_key"):
            raise RequestError(400, "请填写密钥环境变量名")
        _check_binding(cfg, mc)
        for kind in KINDS:
            name = config.per_kind(mc.get("model"), kind, "")
            if not name:
                raise RequestError(400, "请填写默认型号或补齐各阶段的型号")
            if interface == "magpie" and name.startswith("pick:"):
                if not any(part.strip() for part in name[5:].split(",")):
                    raise RequestError(400, "请在 pick: 后填写选模关键词")
            elif not magpie._valid_id(name):
                raise RequestError(400, "请检查型号，只有 magpie 支持 pick: 规则")
    # 使用和保存设置相同的接口默认值和能力判断。只预览新成员，不携带整个草稿。
    one = config._merge_layer({}, dict(schema_version=2, models={mid: mc}, brains=[mid], workers=[],
                                       risk=magpie.policy(cfg)))
    reg = ModelRegistry.from_config(one)
    effective = one["models"][mid]
    stages = []
    for kind in KINDS:
        name = config.per_kind(effective.get("model"), kind, "")
        effort = config.per_kind(effective.get("effort"), kind, "")
        if interface == "agy":
            try:
                args = AntigravityMember.model_args(effective, kind)
            except ValueError:
                raise RequestError(400, "agy 强度无效或与标签冲突。请使用基名或匹配的强度。") from None
            name = args[1] if "--model" in args else ""
            effort = args[-1] if "--effort" in args else ""
        if interface == "magpie" or (interface == "anthropic-api" and transports.thinking_mode(effective) == "none"):
            effort = ""
        stages.append(dict(stage=kind, model=name, effort=effort))
    return dict(capabilities=sorted(reg.models[mid].capabilities), stages=stages,
                **magpie.static_risks(one, reg))


def _candidate(cfg, raw, changes):
    validate_changes(cfg, changes)
    local = config.parse_json(raw.decode("utf-8-sig")) if raw is not None else {}
    if not isinstance(local, dict):
        raise ValueError("本机设置格式无效")
    base = config.snapshot_config(cfg)
    patch = copy.deepcopy(changes)
    # 仅在需要新角色字段时把旧层转换为 v2；不把全局默认值或兼容视图整份写回。
    if config._V2_ROLES & patch.keys() or "enabled" in patch.get("labor", {}):
        if "members" in local or "workers" in local.get("labor", {}) or local.get("schema_version") == 1:
            local = config._normalize_layer(local, base)
            if migrated := local.pop("_legacy_workers", None):
                base["_legacy_workers"] = []
                base["_migrated_workers"] = local["_migrated_workers"] = migrated
            local.update(brains=cfg["brains"], workers=cfg["workers"])
        local["schema_version"] = 2
    for mid, mc in list(patch.get("models", {}).items()):
        old = base["models"].get(mid)
        if mc is not None and mc.pop("use_desktop_key", False):
            mc["desktop_key"] = secrets.token_hex(16)
            if old and old.get("api_key_env"):
                mc["api_key_env"] = ""
        if mc is None:
            if changes.get("chair", base.get("chair")) == mid:
                raise ValueError("删除当前主席前须指定另一位可用大脑")
            # null 删除本层新增的条目。上层继承项只能停用，避免删除后恢复旧脚本或密钥。
            if (mid not in local.get("models", {}) or mid in config._load_global(include_local=False)["models"]
                    or any(old.get(k) or local["models"][mid].get(k) for k in _PROTECTED_MODEL)):
                raise ValueError("继承或受保护的模型只能停用")
            del local["models"][mid], base["models"][mid], patch["models"][mid]
            for role in ("brains", "workers", "executors", "chair_fallback", "reviewers", "_migrated_workers"):
                if isinstance(base.get(role), list) and mid in base[role] and role not in changes:
                    patch[role] = [i for i in patch.get(role, base[role]) if i != mid]
        elif old:
            # 重复提供 interface 会令合并器把旧力工当成全新条目。
            mc.pop("interface", None)
        elif mc.get("interface") == "magpie":
            mc["access"] = "text"
    candidate = config.apply_overrides(config._merge_layer(base, {"schema_version": 2, **patch}))
    new_bindings = {}
    for mid, mc in candidate["models"].items():
        if mid in changes.get("models", {}):
            _check_binding(cfg, mc)
            if mc.get("api_key_env") and mid not in cfg["models"]:
                key = mc["api_key_env"].casefold()
                url = magpie.base_url(mc)
                if new_bindings.setdefault(key, url) != url:
                    raise RequestError(400, "不同接口地址请分别使用独立的密钥变量")
    risks = _review(candidate, changes)
    output = config.deep_merge(local, patch)
    # 实际要写回的整层也必须能加载。防止旧层格式转换重新引入脚本、密钥或错误的接口。
    reloaded = config._merge_layer(base, output)
    if reloaded["models"] != candidate["models"] or set(reloaded["risk"]["block"]) != set(candidate["risk"]["block"]):
        raise Conflict("本机模型或风险策略与生效配置不一致，请重新加载")
    return candidate, output, risks


def preview_settings(cfg, local_path, *, base_revision, changes):
    path = Path(local_path).absolute()
    raw = _read(path)
    if revision(cfg, raw) != base_revision:
        raise Conflict()
    candidate, output, risks = _candidate(cfg, raw, changes)
    diff = list(_diff(public_config(cfg), public_config(candidate)))
    with _lock:
        key = _previews.put((path, base_revision, output, candidate, [d["path"] for d in diff]))
    return dict(ok=True, preview_id=key, base_revision=base_revision, changes=diff, scope="future_topics",
                expires_in=PREVIEW_TTL, warnings=_visible(risks["risk_warnings"]), **_visible(risks))


# 只枚举本服务创建的同目录备份。ID 绑定文件及版本，不接受来自浏览器的路径。
def _backup_files(local_path):
    path = Path(local_path).absolute()
    prefix = path.name + ".bak."
    if not path.parent.is_dir():
        return
    for entry in path.parent.iterdir():
        if not entry.name.startswith(prefix) or not re.fullmatch("[a-z0-9_]{8}", entry.name[len(prefix):]):
            continue
        if not materials._plain(entry) or not entry.is_file():
            continue
        stat = entry.stat()
        if not 0 < stat.st_size <= 2 * 1024 * 1024:
            continue
        identity = (str(entry), stat.st_ino, stat.st_mtime_ns, stat.st_size)
        yield entry, dict(backup_id=hashlib.sha256(repr(identity).encode()).hexdigest(),
                          modified=stat.st_mtime, size=stat.st_size)


def backups(local_path):
    rows = [row for _, row in _backup_files(local_path)]
    return {"backups": sorted(rows, key=lambda x: x["modified"], reverse=True)}


def preview_backup(cfg, local_path, *, base_revision, backup_id):
    """只恢复备份明确指定的普通设置。旧凭据、地址、脚本、权限和安全策略永不参与合并。"""
    if not isinstance(backup_id, str) or not re.fullmatch("[0-9a-f]{64}", backup_id):
        raise ValueError("备份编号无效")
    path = next((p for p, row in _backup_files(local_path) if row["backup_id"] == backup_id), None)
    if path is None:
        raise Conflict("备份列表已变化，请刷新")
    raw = _read(path)
    if raw is None:
        raise Conflict("备份已移除，请刷新")
    data = config.parse_json(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("备份格式不正确")
    changes = {k: data[k] for k in COMMON - {"labor", "models"} if k in data}
    if isinstance(data.get("labor"), dict):
        changes["labor"] = {k: data["labor"][k] for k in _LABOR if k in data["labor"]}
    models = data.get("models", data.get("members", {}))
    if not isinstance(models, dict):
        raise ValueError("备份模型无效")
    for mid, row in models.items():
        old = cfg["models"].get(mid)
        if not old or not isinstance(row, dict) or row.get("interface", old["interface"]) != old["interface"]:
            continue
        values = {k: row[k] for k in ("display", "model", "effort", "max_calls") if k in row}
        if values:
            changes.setdefault("models", {})[mid] = values
    # 正常保存流程重新检查版本、白名单、模型能力及风险，确认前不会写配置。
    return preview_settings(cfg, local_path, base_revision=base_revision, changes=changes)


def _replace(path, raw, content, *, backup=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and raw is not None:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".bak.", delete=False) as previous:
            previous.write(raw)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False)
    try:
        with tmp:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        if _read(path) != raw:
            raise Conflict()
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def save_settings(cfg, local_path, *, preview_id, base_revision, idempotency_key="", source="web"):
    path = Path(local_path).absolute()
    with _lock:
        target, expected, output, candidate, fields = _previews.get(preview_id)
        if path != target or expected != base_revision:
            raise Conflict()
        mutex = NamedMutex(topic_mutex_name(path, "settings")) if os.name == "nt" else None
        try:
            if mutex and not mutex.acquire(3):
                raise Conflict("另一个进程正在保存配置")
            raw = _read(path)
            if revision(cfg, raw) != expected:
                raise Conflict()
            content = (json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
            check_audit(cfg)
            _replace(path, raw, content)
            del _previews.items[preview_id]
            cfg.update(candidate)
            current = revision(cfg, content)
            audit(cfg, "settings.save", source=source, key=idempotency_key, config_revision=current,
                  changed_fields=fields)
            return dict(ok=True, base_revision=current, scope="future_topics")
        finally:
            if mutex:
                mutex.close()
