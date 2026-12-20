"""配置：通用默认 config.json → 本机 config.local.json → 议题快照/覆盖，安全限制始终逐层收紧且以最新全局为准。

进程级隔离本机配置统一使用环境变量 GOSANKE_NO_LOCAL_CONFIG=1；
单次或对象级隔离也可传 include_local=False（通过 Topic.include_local 向下传递）。
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path

from . import magpie
from .registry import KINDS, ModelRegistry, validate_id
from .winutil import usable_script

PKG_DIR = Path(__file__).resolve().parent
ROOT = PKG_DIR.parent
PROMPTS = PKG_DIR / "prompts"
_PKG_DEFAULT_CONFIG = PKG_DIR / "config.default.json"


def _is_source_checkout(root: Path = ROOT) -> bool:
    """严格区分源码仓运行与 wheel 安装，避免 site-packages 中的无关 config.json/pyproject.toml 劫持安装版。"""
    if not (root / "config.json").is_file() or not (root / "gosanke.py").is_file():
        return False
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return False
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    project = data.get("project")
    return isinstance(project, dict) and project.get("name") == "gosanke"


DEFAULT_CONFIG = ROOT / "config.json" if _is_source_checkout() else _PKG_DEFAULT_CONFIG
_REAL_DEFAULT_CONFIG = DEFAULT_CONFIG

MEMBER_IDS = ("claude", "codex", "antigravity")

# 模型在 JSON 里可能用各种叫法指代三家，统一成内部 id
ALIASES = {
    "claude": "claude", "anthropic": "claude", "opus": "claude", "sonnet": "claude",
    "codex": "codex", "gpt": "codex", "openai": "codex", "chatgpt": "codex",
    "antigravity": "antigravity", "反重力": "antigravity", "gemini": "antigravity", "agy": "antigravity",
    "google": "antigravity",
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _reject_nonfinite(token: str):
    raise ValueError(f"配置 JSON 不允许非有限数值：{token}")


def _unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"配置 JSON 含重复键：{key}")
        out[key] = value
    return out


def _parse_float(token):
    value = float(token)
    return value if math.isfinite(value) else _reject_nonfinite(token)


def parse_json(text: str):
    return json.loads(text, parse_constant=_reject_nonfinite, parse_float=_parse_float,
                      object_pairs_hook=_unique_object)


def read_json(path: Path) -> dict:
    return parse_json(Path(path).read_text(encoding="utf-8-sig"))


def _finite_nonneg(val) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    if not math.isfinite(val) or val < 0:
        return None
    return val


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False


def _home_local_config() -> Path:
    return Path.home() / ".gosanke" / "config.local.json"


def _local_config_paths(base_path: Path) -> list[Path]:
    """收集本机覆盖文件：wheel 安装模式只读 ~/.gosanke/config.local.json；源码模式额外读同目录 config.local.json。"""
    paths: list[Path] = []
    is_real_default = _same_path(base_path, _REAL_DEFAULT_CONFIG)
    is_pkg_default = _same_path(base_path, _PKG_DEFAULT_CONFIG)
    if is_real_default:
        paths.append(_home_local_config())
    if not is_pkg_default:
        from .updates import installation
        folder = installation(base_path.parent) if is_real_default else base_path.parent
        local_next = folder / "config.local.json"
        if all(not _same_path(p, local_next) for p in paths):
            paths.append(local_next)
    return paths


_V1_INTERFACES = dict(zip(MEMBER_IDS, ("claude-cli", "codex-cli", "agy")))
_WORKER_KINDS = {"magpie": "magpie", "openai": "openai-api"}
_V2_ROLES = {"models", "brains", "workers", "executors"}


def _object(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} 必须是对象")
    return value


def _rules(value):
    if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
        raise ValueError("代理风险规则必须是字符串数组")
    for pattern in value:
        try:
            re.compile(pattern, re.I)
        except (re.error, OverflowError):
            raise ValueError("代理风险规则不是有效的正则表达式") from None
    return value


def _legacy_worker_id(name: str, base: dict, members: dict) -> str:
    if name in members or name in base.get("brains", ()) or "labor:" + name in base.get("models", {}):
        return "labor:" + name
    return name


def _normalize_layer(layer: dict, base: dict | None = None, *, snapshot=False) -> dict:
    """先解释本层来源，再合并。v1 力工数组整批替换，权限只由本条旧脚本决定。"""
    base = base or {}
    out = copy.deepcopy(_object(layer, "配置"))
    labor = _object(out.setdefault("labor", {}), "labor")
    risk = _object(out.setdefault("risk", {}), "risk")
    old = "members" in out or "workers" in labor
    new = bool(_V2_ROLES & out.keys())
    version = out.get("schema_version", 2 if new else 1)
    if type(version) is not int or version not in (1, 2):
        raise ValueError("schema_version 只能是 1 或 2")
    if (old and version == 2) or (new and version == 1):
        raise ValueError("同一层不能混写 v1 角色字段 members/labor.workers 与 v2 models/brains/workers/executors")
    if "enabled" in labor and type(labor["enabled"]) is not bool:
        raise ValueError("labor.enabled 必须为布尔值")
    if "_legacy_workers" in out and not snapshot:
        raise ValueError("_legacy_workers 是快照内部字段")
    if "_migrated_workers" in out:
        migrated = out["_migrated_workers"]
        if version != 2 or not isinstance(migrated, list):
            raise ValueError("_migrated_workers 必须是 v2 迁移的力工 ID 列表")
        for mid in migrated:
            validate_id(mid)
    models = _object(out.setdefault("models", {}), "models")
    for mid, mc in models.items():
        internal = snapshot and mid in out.get("_legacy_workers", ())
        validate_id(mid.removeprefix("labor:") if internal else mid)
        _object(mc, mid)
    members = _object(out.pop("members", {}), "members")
    for mid, mc in members.items():
        validate_id(mid)
        _object(mc, mid)
        if mid in _V1_INTERFACES:
            mc["interface"] = _V1_INTERFACES[mid]
        if mid == "codex" and str(mc.get("task_script") or "").strip():
            mc.setdefault("adapter", "script")
        models[mid] = mc
    if members:
        # v1 允许新增成员，但修改已有模型参数不能改变上层已指定的角色。
        additions = [mid for mid in members if "brains" not in base or mid not in base.get("models", {})]
        if additions:
            out["brains"] = list(dict.fromkeys([*base.get("brains", []), *additions]))
    if "workers" in labor:
        rows = labor.pop("workers")
        if not isinstance(rows, list):
            raise ValueError("labor.workers 必须是数组")
        ids = []
        for w in rows:
            _object(w, "力工")
            name = w.pop("id", None)
            validate_id(name)
            mid = _legacy_worker_id(name, base, members)
            if mid in ids:
                raise ValueError(f"力工 ID 重复：{name}")
            ids.append(mid)
            kind = w.pop("kind", "openai")
            if kind not in _WORKER_KINDS:
                raise ValueError(f"不支持的旧力工接口：{kind}")
            w["interface"] = _WORKER_KINDS[kind]
            if kind == "magpie":
                script = str(w.get("task_script") or "").strip()
                w.update(adapter="script" if script else "builtin", access="agent" if usable_script(script) else "text")
            models[mid] = w
        out["_legacy_workers"] = ids
    if version == 1 and ("workers" in layer.get("labor", {}) or "enabled" in labor):
        enabled = labor.get("enabled", base.get("labor", {}).get("enabled", True))
        out["workers"] = list(out.get("_legacy_workers", base.get("_legacy_workers", []))) if enabled else []
    if "exclude" in labor or "block" in risk:
        risk["block"] = list(dict.fromkeys(_rules(risk.get("block", [])) + _rules(labor.pop("exclude", []))))
    out["schema_version"] = 2
    return out


def _tighten(cfg: dict, latest: dict) -> None:
    """每次合并后收紧。仍支持旧调用方直接传入 v1 字典。"""
    def blocks(d):
        return _rules(d.get("risk", {}).get("block", [])) + _rules(d.get("labor", {}).get("exclude", []))

    rules = list(dict.fromkeys(blocks(cfg) + blocks(latest)))
    cfg.setdefault("risk", {})["block"] = rules
    if "models" not in cfg or "members" in cfg:
        cfg.setdefault("labor", {})["exclude"] = rules
    models = cfg.get("models", cfg.get("members", {}))
    previous = latest.get("models", latest.get("members", {}))
    for mid, mc in models.items():
        if mc.get("interface", _V1_INTERFACES.get(mid)) != "agy":
            continue
        before = previous.get(mid, {})
        gap = _finite_nonneg(mc.get("min_interval_sec"))
        floor = _finite_nonneg(before.get("min_interval_sec"))
        mc.update(verify_signature=True, serial=True, min_interval_sec=max(10, gap or 0, floor or 0))


def _validate_api(mid, mc, legacy):
    from . import transports

    interface = mc["interface"]
    if interface == "anthropic-api":
        if mc.get("base_url") in (None, ""):
            mc["base_url"] = transports.ANTHROPIC
        mc.setdefault("driver", "http")
        mc.setdefault("max_tokens", 16384)
        mc.setdefault("anthropic_version", "2023-06-01")
    if interface != "magpie":
        transports.validate(mc)
        names = mc.get("model")
        if names and not all(magpie._valid_id(v) for v in (names.values() if isinstance(names, dict) else [names])):
            raise ValueError(f"{mid} 的模型 ID 无效")
    if not legacy and not mc.get("model"):
        raise ValueError(f"{mid} 缺少 model")
    endpoint = mc.get("base_url")
    if endpoint or interface == "magpie":
        magpie.base_url(mc)
    magpie.validate_sources(mc)
    if legacy:
        return  # 旧力工允许未完成的配置留待 doctor 诊断
    if interface == "openai-api" and not endpoint:
        raise ValueError(f"{mid} 缺少 base_url")
    sources = sum(bool(mc.get(k)) for k in ("api_key_env", "api_key_dpapi", "desktop_key"))
    if sources > 1 or (not sources and interface != "magpie"
                       and not (interface == "openai-api" and mc.get("allow_empty_key") is True)):
        raise ValueError(f"{mid} 必须指定唯一的密钥来源")


def _defaults(cfg):
    from .protocol import valid_project_path

    cfg.setdefault("brains", [i for i in MEMBER_IDS if i in cfg["models"]])
    cfg.setdefault("workers", [])
    cfg.setdefault("reviewers", "brains")
    cfg.setdefault("max_parallel", 4)
    cfg.setdefault("critique_peers", None)
    cfg.setdefault("team_name", "gosanke 协商组")
    _rules(cfg["risk"].setdefault("warn", []))
    for mid, mc in cfg["models"].items():
        interface = mc.get("interface")
        mc.setdefault("enabled", True)
        share = mc.get("share_files", [])
        if not isinstance(share, list) or not all(valid_project_path(p) for p in share):
            raise ValueError(f"{mid}.share_files 必须是项目相对路径或 glob 数组")
        limit = mc.get("inline_max_chars", 120000)
        if type(limit) is not int or limit <= 0:
            raise ValueError(f"{mid}.inline_max_chars 必须是正整数")
        if any(k in mc for k in ("api_key", "token", "oauth_token", "password")):
            raise ValueError(f"{mid} 禁止明文密钥")
        if interface == "claude-cli" and type(mc.get("readonly_no_shell", False)) is not bool:
            raise ValueError(f"{mid}.readonly_no_shell 必须为布尔值")
        if interface == "magpie":
            mc.setdefault("adapter", "builtin")
            mc.setdefault("access", "agent")
            mc.setdefault("base_url", "http://127.0.0.1:3425")
            if mc["adapter"] not in ("builtin", "script") or mc["access"] not in ("text", "agent"):
                raise ValueError(f"{mid} 的 magpie 适配器或权限无效")
            if type(mc.get("readonly_no_shell", False)) is not bool:
                raise ValueError(f"{mid}.readonly_no_shell 必须为布尔值")
            if mc["adapter"] == "script" and not usable_script(mc.get("task_script")):
                mc["access"] = "text"
        elif interface == "codex-cli":
            mc.setdefault("adapter", "exec")
            if mc["adapter"] not in ("script", "exec") or (mc["adapter"] == "script" and not mc.get("task_script")):
                raise ValueError(f"{mid} 的 Codex 适配器无效或缺少 task_script")
        if interface in ("openai-api", "anthropic-api", "magpie"):
            _validate_api(mid, mc, mid in cfg.get("_legacy_workers", []))
    ModelRegistry.from_config(cfg)


def _merge_layer(base: dict, layer: dict, *, snapshot=False) -> dict:
    patch = _normalize_layer(layer, base, snapshot=snapshot)
    prior = dict(base.get("models", {}))
    legacy = base.get("_legacy_workers", [])
    if "_legacy_workers" not in patch and legacy:
        # 上层新加入的成员与下层旧力工同名时，先给已有力工迁名，不能让成员继承脚本。
        collisions = set(layer.get("members", {})).intersection(legacy)
        if collisions:
            for mid in collisions:
                prior["labor:" + mid] = prior.pop(mid)
            # 迁名后，原 ID 现在对应一个新成员，旧力工仍在独立的命名空间。
            added = [mid for mid in layer["members"] if mid not in prior]
            patch["brains"] = list(dict.fromkeys([*base["brains"], *added]))
            for key in ("workers", "_legacy_workers"):
                patch[key] = ["labor:" + i if i in collisions else i for i in patch.get(key, base[key])]
        elif "models" in layer:
            # 被 v2 完整接管的条目不再属于旧力工数组。
            retained = [i for i in legacy if "interface" not in patch["models"].get(i, {})]
            base = {**base, "_legacy_workers": retained}
    elif "_legacy_workers" in patch:
        # v1 数组替换不会继承同名旧行的脚本、地址或认证字段，包括下层 v2 条目。
        for mid in set(legacy) | set(patch["_legacy_workers"]):
            if mid not in base.get("brains", []):
                prior.pop(mid, None)
    for mid, mc in patch["models"].items():
        old = prior.get(mid, {})
        if ("interface" in mc and mc["interface"] != old.get("interface")
                or mid in legacy and not old.get("enabled", True) and "interface" in mc):
            prior.pop(mid, None)
    cfg = deep_merge({**base, "models": prior}, patch)
    _tighten(cfg, base)
    _defaults(cfg)
    return cfg


def snapshot_config(cfg: dict) -> dict:
    """只持久化 v2 主数据。兼容视图不能作为同一层 v1 字段再读入。"""
    if "models" not in cfg:
        return _merge_layer({}, cfg)
    data = copy.deepcopy(cfg)
    data.setdefault("risk", {})["block"] = magpie.policy(cfg)["block"]
    data.pop("members", None)
    data.get("labor", {}).pop("workers", None)
    data.get("labor", {}).pop("exclude", None)
    return data


def _project(cfg: dict) -> dict:
    """最后一步才生成旧调度器视图，未入选大脑不进入旧成员池。"""
    members = cfg["members"] = {i: cfg["models"][i] for i in cfg["brains"]}
    # 旧观察台将缺项解释为默认启用。未入选的旧 ID 必须明确标为禁用。
    for mid in MEMBER_IDS:
        if mid not in members and mid in cfg["models"]:
            members[mid] = {**cfg["models"][mid], "enabled": False}
    labor = cfg["labor"]
    labor["exclude"] = cfg["risk"]["block"]
    rows = []
    # 只在旧版兼容视图保留迁移时已停用的示例行。重新启用仍需显式加入 workers。
    disabled = [i for i in cfg.get("_migrated_workers", ()) if i in cfg["models"] and not cfg["models"][i]["enabled"]]
    for mid in dict.fromkeys([*cfg["workers"], *disabled]):
        mc = cfg["models"][mid]
        kind = mc["interface"]
        if kind in _WORKER_KINDS.values():
            rows.append({**mc, "kind": "openai" if kind == "openai-api" else kind,
                         "id": mid.removeprefix("labor:")})
    labor["workers"] = rows
    return cfg


def _load_global(base_file: Path | None = None, *, include_local: bool | None = None) -> dict:
    base_path = Path(base_file or DEFAULT_CONFIG)
    cfg = _merge_layer({}, read_json(base_path))
    if include_local is None:
        include_local = base_file is None and not os.environ.get("GOSANKE_NO_LOCAL_CONFIG")
    if include_local:
        for local in _local_config_paths(base_path):
            if local.is_file():
                cfg = _merge_layer(cfg, read_json(local))
    return cfg


_TOPIC_FIELDS = {
    "schema_version", "mode", "policy", "chair", "chair_fallback", "finalizer", "critique", "parallel",
    "max_revisions", "max_rework", "max_calls", "call_retries", "invalid_json_retries", "executor_order",
    "reviewer_of", "reviewers", "critique_peers", "max_parallel", "team_name", "brains", "workers",
    "members", "models", "labor", "executors",
}
_MODEL_FIELDS = {"model", "effort", "timeout_sec", "max_calls", "enabled", "display", "note", "min_interval_sec"}
_LABOR_FIELDS = {"enabled", "max_total", "max_per_phase", "timeout_sec"}


def validate_overrides(cfg: dict, overrides: dict, *, historical=False) -> dict:
    """CLI 与网页写入走同一白名单。旧议题中已废弃的安全布尔量只读入供收紧和差异提示。"""
    over = copy.deepcopy(_object(overrides, "议题覆盖"))
    if "_migrated_workers" in over:
        raise ValueError("议题不能改写力工迁移记录")

    def allowed(d, keys, prefix):
        for k in _object(d, prefix):
            if k not in keys and not k.startswith("_"):
                raise ValueError(f"禁止覆盖配置项 {prefix}{k}")

    # 旧立项流程会在覆盖文件中重复记录目录。无快照或全局迁移后仍只认可信来源。
    repeated = set()
    if historical and not (_V2_ROLES & over.keys()) and over.get("schema_version", 1) == 1:
        for key in ("record_root", "index_file"):
            if key in cfg and over.get(key) == cfg[key]:
                repeated.add(key)
            else:
                over.pop(key, None)
    allowed(over, _TOPIC_FIELDS | repeated, "")
    for key in ("models", "members"):
        for mid, mc in _object(over.get(key, {}), key).items():
            if mid not in cfg["models"]:
                raise ValueError(f"不能在议题中增加模型：{mid}")
            keys = _MODEL_FIELDS
            if historical and key == "members":
                keys = keys | {"verify_signature", "serial", "disable_fast_mode"}
            allowed(mc, keys, f"{key}.{mid}.")
            if key == "members" and _V1_INTERFACES.get(mid) != cfg["models"][mid]["interface"]:
                raise ValueError(f"议题不能替换 {mid} 的接口")
    labor = over.get("labor", {})
    allowed(labor, _LABOR_FIELDS | ({"workers", "exclude"} if historical else {"workers"}), "labor.")
    if "workers" in labor and not isinstance(labor["workers"], list):
        raise ValueError("labor.workers 必须是数组")
    if labor.get("workers") and not historical:
        raise ValueError("议题只能以 workers 选择已登记的力工")
    for row in labor.get("workers", []):
        _object(row, "力工")
        mid = row.get("id")
        validate_id(mid)
        # 与 _normalize_layer 使用相同的命名空间，不能借同名大脑登记新力工。
        worker_id = _legacy_worker_id(mid, cfg, over.get("members", {}))
        old = cfg["models"].get(worker_id)
        if not old:
            raise ValueError(f"不能在议题中增加力工：{mid}")
        allowed(row, _MODEL_FIELDS | {"id", "kind", "task_script", "base_url", "api_key_env", "api_key_dpapi"},
                "labor.workers.")
        for k in ("task_script", "base_url", "api_key_env", "api_key_dpapi"):
            if row.get(k) and row[k] != old.get(k):
                raise ValueError(f"禁止覆盖力工 {k}")
        if row.get("task_script") and (old.get("adapter") != "script" or old.get("access") != "agent"):
            if usable_script(row["task_script"]):
                raise ValueError("禁止通过旧力工启用脚本工具权限")
        if old["interface"] != _WORKER_KINDS.get(row.get("kind", "openai")):
            raise ValueError("禁止通过旧力工覆盖其他接口")
    return over


def apply_overrides(cfg: dict, overrides: dict | None = None) -> dict:
    base = snapshot_config(cfg)
    over = validate_overrides(base, overrides if overrides is not None else {})
    return _project(_merge_layer(base, over))


def _topic_config(topic_dir: Path, latest: dict):
    base, over = Path(topic_dir) / "config.snapshot.json", Path(topic_dir) / "config.json"
    frozen = _merge_layer({}, read_json(base), snapshot=True) if base.exists() else None
    origin = frozen if frozen is not None else latest
    patch = validate_overrides(origin, read_json(over) if over.exists() else {}, historical=True)
    before = _merge_layer(origin, patch)
    # 无快照的旧议题没有授权过内置工具，即使全局已经迁到 v2，也不能凭新默认提权。
    if (frozen is None and not (_V2_ROLES & patch.keys())
            and patch.get("schema_version", 1) == 1):
        for model in before["models"].values():
            if model["interface"] == "magpie" and model["adapter"] == "builtin":
                model["access"] = "text"
    effective = copy.deepcopy(before)
    _tighten(effective, latest)
    return frozen, patch, before, effective


def load_config(topic_dir: Path | None = None, base_file: Path | None = None, *,
                include_local: bool | None = None) -> dict:
    latest = _load_global(base_file, include_local=include_local)
    if topic_dir:
        return _project(_topic_config(topic_dir, latest)[-1])
    return _project(latest)


def config_changes(topic_dir: Path, base_file: Path | None = None, *,
                   include_local: bool | None = None, latest: dict | None = None) -> list[dict]:
    latest = _load_global(base_file, include_local=include_local) if latest is None else snapshot_config(latest)
    frozen, over, topic_base, effective = _topic_config(topic_dir, latest)
    over_norm = _normalize_layer(over, frozen or latest)
    missing = object()
    changes: list[dict] = []

    # 保留旧日志字段名，忽略仅供过渡期使用的重复视图。
    def display_path(path):
        if path == "risk.block":
            return "labor.exclude"
        if path.startswith("models.") and path.split(".")[1] in MEMBER_IDS:
            return path.replace("models.", "members.", 1)
        return path

    if frozen is None:
        # 没有快照就没有可比的全局历史，只报告议题显式设置被安全底线收紧的字段。
        for mid, mc in over_norm["models"].items():
            for key in ("verify_signature", "serial", "min_interval_sec"):
                actual = effective["models"][mid].get(key)
                if key in mc and mc[key] != actual:
                    changes.append({"path": display_path(f"models.{mid}.{key}"), "snapshot": mc[key],
                                    "latest": actual, "effective": actual, "effect": "已按最新安全限制生效"})
        if "block" in over_norm["risk"] and over_norm["risk"]["block"] != effective["risk"]["block"]:
            changes.append({"path": "labor.exclude", "snapshot": over_norm["risk"]["block"],
                            "latest": effective["risk"]["block"], "effective": effective["risk"]["block"],
                            "effect": "已按最新安全限制生效"})
        return changes

    def compare(path, old_snap, new_global, explicit, pre_latest, actual_eff):
        if old_snap == new_global and pre_latest == actual_eff:
            return
        if isinstance(old_snap, dict) and isinstance(new_global, dict):
            keys = set(old_snap.keys()) | set(new_global.keys())
            if isinstance(pre_latest, dict):
                keys |= set(pre_latest.keys())
            if isinstance(actual_eff, dict):
                keys |= set(actual_eff.keys())
            for key in sorted(keys):
                if key.startswith("_"):
                    continue
                compare(f"{path}.{key}" if path else key,
                        old_snap.get(key, missing),
                        new_global.get(key, missing),
                        explicit.get(key, missing) if isinstance(explicit, dict) else missing,
                        pre_latest.get(key, missing) if isinstance(pre_latest, dict) else missing,
                        actual_eff.get(key, missing) if isinstance(actual_eff, dict) else missing)
            return
        tightened = pre_latest != actual_eff
        if explicit is not missing and explicit == old_snap and not tightened:
            return  # 立项时指定的覆盖值本来就可能不同于全局值
        eff_val = None if actual_eff is missing else actual_eff
        new_val = None if new_global is missing else new_global
        snap_val = None if old_snap is missing else old_snap
        if tightened:
            effect = "已按最新安全限制生效"
        elif explicit is not missing and explicit == actual_eff:
            effect = "仍沿用议题覆盖"
        else:
            effect = "仍沿用立项快照"
        changes.append({"path": display_path(path), "snapshot": snap_val, "latest": new_val,
                        "effective": eff_val, "effect": effect})

    compare("", frozen, latest, over_norm, topic_base, effective)
    return changes


def config_summary(changes: list[dict]) -> str:
    def visible(key, value):
        if isinstance(value, dict):
            return {k: visible(k, v) for k, v in value.items()}
        if key == "base_url" and value:
            try:
                return magpie.route({"base_url": value})
            except magpie.GatewayError:
                return "[已隐藏地址]"
        if key in ("api_key_env", "api_key_dpapi", "oauth_token_dpapi", "desktop_key"):
            return "[已配置]" if value else None
        return value

    lines = ["配置变化（对比当前全局生效配置）："]
    for change in changes:
        key = change["path"].split(".")[-1]
        old = json.dumps(visible(key, change["snapshot"]), ensure_ascii=False)[:180]
        new = json.dumps(visible(key, change["latest"]), ensure_ascii=False)[:180]
        eff_val = change.get("effective", change["latest"])
        if eff_val != change["latest"] and change["effect"] != "仍沿用立项快照":
            eff = json.dumps(visible(key, eff_val), ensure_ascii=False)[:180]
            lines.append(f"- {change['path']}：{old} → 全局 {new}，实际生效 {eff}（{change['effect']}）")
        else:
            lines.append(f"- {change['path']}：{old} → {new}（{change['effect']}）")
    return "\n".join(lines)


def per_kind(value, kind: str, default=None):
    """model/effort/timeout/sandbox 可以是单值，也可以按 deliberate/execute/review/assist 分别写。"""
    if isinstance(value, Mapping):
        if kind in value:
            return value[kind]
        return value.get("default", value.get("deliberate", default) if kind == "assist" else default)
    return default if value in (None, "") else value


def normalize_member_id(name) -> str | None:
    if not isinstance(name, str):
        return None
    s = name.strip()
    if s.lower().startswith("labor:"):
        return "labor:" + s.split(":", 1)[1].strip()
    if s.lower() == "human" or s in ("主人", "人类"):
        return "human"
    return ALIASES.get(s.lower(), ALIASES.get(s))
