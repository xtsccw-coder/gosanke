"""配置：通用默认 config.json → 本机 config.local.json → 议题快照/覆盖，安全限制始终逐层收紧且以最新全局为准。

进程级隔离本机配置统一使用环境变量 GOSANKE_NO_LOCAL_CONFIG=1；
单次或对象级隔离也可传 include_local=False（通过 Topic.include_local 向下传递）。
"""
from __future__ import annotations

import copy
import json
import math
import os
import tomllib
from pathlib import Path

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
KINDS = ("deliberate", "execute", "review")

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


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=_reject_nonfinite)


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
        local_next = base_path.parent / "config.local.json"
        if all(not _same_path(p, local_next) for p in paths):
            paths.append(local_next)
    return paths


def _normalize_legacy_overlay(over: dict | None) -> dict:
    """兼容旧配置：仅配置了 members.codex.task_script 且未显式声明 adapter 时，迁移为 adapter='script'。"""
    out = copy.deepcopy(over) if isinstance(over, dict) else {}
    members = out.get("members")
    codex = members.get("codex") if isinstance(members, dict) else None
    if isinstance(codex, dict) and str(codex.get("task_script") or "").strip() and "adapter" not in codex:
        codex["adapter"] = "script"
    return out


def _tighten(cfg: dict, latest: dict) -> None:
    labor = cfg.setdefault("labor", {})
    if not isinstance(labor, dict):
        labor = cfg["labor"] = {}
    cur_rules = labor.get("exclude") if isinstance(labor.get("exclude"), list) else []
    latest_labor = latest.get("labor") if isinstance(latest.get("labor"), dict) else {}
    rules = latest_labor.get("exclude") if isinstance(latest_labor.get("exclude"), list) else []
    labor["exclude"] = list(dict.fromkeys([*cur_rules, *rules]))

    members = cfg.setdefault("members", {})
    if not isinstance(members, dict):
        members = cfg["members"] = {}
    agy = members.setdefault("antigravity", {})
    if not isinstance(agy, dict):
        agy = members["antigravity"] = {}
    latest_members = latest.get("members") if isinstance(latest.get("members"), dict) else {}
    safety = latest_members.get("antigravity") if isinstance(latest_members.get("antigravity"), dict) else {}
    for key in ("verify_signature", "serial"):
        if safety.get(key) is True:
            agy[key] = True
    cur_gap = _finite_nonneg(agy.get("min_interval_sec"))
    safe_gap = _finite_nonneg(safety.get("min_interval_sec"))
    if safe_gap is not None:
        agy["min_interval_sec"] = max(cur_gap if cur_gap is not None else 0, safe_gap)
    elif cur_gap is None and "min_interval_sec" in agy:
        agy["min_interval_sec"] = 10


def _load_global(base_file: Path | None = None, *, include_local: bool | None = None) -> dict:
    base_path = Path(base_file or DEFAULT_CONFIG)
    cfg = read_json(base_path)
    if include_local is None:
        include_local = base_file is None and not os.environ.get("GOSANKE_NO_LOCAL_CONFIG")
    if include_local:
        for local in _local_config_paths(base_path):
            if local.is_file():
                prev = cfg
                cfg = deep_merge(prev, _normalize_legacy_overlay(read_json(local)))
                _tighten(cfg, prev)
    return cfg


def _topic_files(topic_dir: Path) -> tuple[dict | None, dict]:
    base, over = Path(topic_dir) / "config.snapshot.json", Path(topic_dir) / "config.json"
    return (read_json(base) if base.exists() else None, read_json(over) if over.exists() else {})


def load_config(topic_dir: Path | None = None, base_file: Path | None = None, *,
                include_local: bool | None = None) -> dict:
    latest = _load_global(base_file, include_local=include_local)
    if not topic_dir:
        return latest
    frozen, over = _topic_files(topic_dir)
    over_norm = _normalize_legacy_overlay(over)
    if frozen is None:
        cfg = deep_merge(latest, over_norm)
        _tighten(cfg, latest)
        return cfg
    cfg = deep_merge(frozen, over_norm)
    _tighten(cfg, frozen)
    _tighten(cfg, latest)
    return cfg


def config_changes(topic_dir: Path, base_file: Path | None = None, *,
                   include_local: bool | None = None) -> list[dict]:
    frozen, over = _topic_files(topic_dir)
    latest = _load_global(base_file, include_local=include_local)
    over_norm = _normalize_legacy_overlay(over)
    effective = load_config(topic_dir, base_file, include_local=include_local)
    missing = object()
    changes: list[dict] = []

    if frozen is None:
        raw = deep_merge(latest, over_norm)

        def compare_legacy(path, before, after):
            if before == after:
                return
            if isinstance(before, dict) and isinstance(after, dict):
                for key in sorted(before.keys() | after.keys()):
                    if key.startswith("_"):
                        continue
                    compare_legacy(f"{path}.{key}" if path else key,
                                   before.get(key, missing), after.get(key, missing))
                return
            changes.append({"path": path, "snapshot": None if before is missing else before,
                            "latest": None if after is missing else after,
                            "effective": None if after is missing else after,
                            "effect": "已按最新安全限制生效"})

        compare_legacy("", raw, effective)
        return changes

    topic_base = deep_merge(frozen, over_norm)
    _tighten(topic_base, frozen)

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
        changes.append({"path": path, "snapshot": snap_val, "latest": new_val,
                        "effective": eff_val, "effect": effect})

    compare("", frozen, latest, over_norm, topic_base, effective)
    return changes


def config_summary(changes: list[dict]) -> str:
    lines = ["配置变化（对比当前全局生效配置）："]
    for change in changes:
        old = json.dumps(change["snapshot"], ensure_ascii=False)[:180]
        new = json.dumps(change["latest"], ensure_ascii=False)[:180]
        eff_val = change.get("effective", change["latest"])
        if eff_val != change["latest"] and change["effect"] != "仍沿用立项快照":
            eff = json.dumps(eff_val, ensure_ascii=False)[:180]
            lines.append(f"- {change['path']}：{old} → 全局 {new}，实际生效 {eff}（{change['effect']}）")
        else:
            lines.append(f"- {change['path']}：{old} → {new}（{change['effect']}）")
    return "\n".join(lines)


def per_kind(value, kind: str, default=None):
    """model/effort/timeout/sandbox 可以是单值，也可以按 deliberate/execute/review 分别写。"""
    if isinstance(value, dict):
        if kind in value:
            return value[kind]
        return value.get("default", default)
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
