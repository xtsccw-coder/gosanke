"""只读模型名册。角色顺序来自配置，能力来自接口与当前权限，个人预算按规范 ID 计。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

EFFORTS = ("", "none", "low", "medium", "high", "xhigh", "max")
KINDS = ("deliberate", "execute", "review", "assist")
_RESERVED = {"human", "labor", "all", "default", "none", "con", "prn", "aux", "nul"}
_FULL = frozenset(("text", "read", "write", "commands"))
_TEXT = frozenset(("text",))
# 各接口的默认驱动。显式选择的驱动与当前脚本状态再决定有效能力。
INTERFACES = MappingProxyType({
    "claude-cli": _FULL, "codex-cli": _FULL, "agy": _FULL,
    "magpie": _FULL, "openai-api": _TEXT, "anthropic-api": _TEXT,
})


def validate_id(mid: str) -> None:
    if (not isinstance(mid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", mid)
            or mid.lower() in _RESERVED or re.fullmatch(r"(com|lpt)[1-9]", mid, re.I)):
        raise ValueError(f"模型 ID 非法或为保留名：{mid}")


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(map(_freeze, value))
    return value


def _ordered(items):
    return tuple(dict.fromkeys(items))


@dataclass(frozen=True)
class ModelEntry:
    id: str
    interface: str
    enabled: bool
    settings: Mapping
    capabilities: frozenset[str]

    @classmethod
    def from_config(cls, mid, model):
        interface = model.get("interface")
        if not isinstance(interface, str) or interface not in INTERFACES:
            raise ValueError(f"模型 {mid} 的接口无效：{interface}")
        enabled = model.get("enabled", True)
        if type(enabled) is not bool:
            raise ValueError(f"{mid}.enabled 必须为布尔值")
        effort = model.get("effort", "")
        values = effort.values() if isinstance(effort, dict) else [effort]
        if any(level not in EFFORTS for level in values):
            raise ValueError(f"{mid}.effort 思考强度无效")
        for key in ("model", "effort", "timeout_sec", "sandbox"):
            v = model.get(key)
            if isinstance(v, dict) and set(v) - {*KINDS, "default"}:
                raise ValueError(f"{mid}.{key} 含未知阶段")
        name = model.get("model", "")
        if not all(isinstance(n, str) for n in (name.values() if isinstance(name, dict) else [name])):
            raise ValueError(f"{mid}.model 需要字符串或分阶段型号")
        limit = model.get("max_calls")
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError(f"{mid}.max_calls 必须为非负整数")
        caps = INTERFACES[interface]
        if interface == "magpie" and model["access"] == "text":
            caps = _TEXT
        if interface == "anthropic-api" and model.get("driver") == "claude-code":
            caps = _FULL
        if interface == "codex-cli" and model.get("adapter") == "exec":
            sb = model.get("sandbox")
            if isinstance(sb, dict):
                sb = sb.get("execute", sb.get("default"))
            if sb == "read-only":
                caps = caps - {"write"}
        return cls(mid, interface, enabled, _freeze(model), caps if enabled else frozenset())


@dataclass(frozen=True)
class ModelRegistry:
    models: Mapping[str, ModelEntry]
    brains: tuple[str, ...]
    workers: tuple[str, ...]
    chair_order: tuple[str, ...]
    finalizer_order: tuple[str, ...]
    reviewers: tuple[str, ...]
    executors: tuple[str, ...]
    legacy_limits: frozenset[str]

    @classmethod
    def from_config(cls, cfg: dict) -> ModelRegistry:
        models = {}
        seen = set()
        for mid, model in cfg["models"].items():
            # 冒号只供 v1 同名力工的内部投影，外部 ID 由配置入口严格校验。
            validate_id(mid.removeprefix("labor:") if mid in cfg.get("_legacy_workers", ()) else mid)
            if mid.lower() in seen:
                raise ValueError(f"模型 ID 忽略大小写后重复：{mid}")
            seen.add(mid.lower())
            models[mid] = ModelEntry.from_config(mid, model)

        def selected(key, ids):
            if not isinstance(ids, list) or not all(isinstance(i, str) and i in models for i in ids):
                raise ValueError(f"{key} 必须是已登记的模型 ID 列表")
            return _ordered(i for i in ids if models[i].enabled)

        brains = selected("brains", cfg["brains"])
        workers = selected("workers", cfg["workers"])
        if not isinstance(cfg.get("chair_fallback", []), list) or not isinstance(cfg.get("reviewer_of", {}), dict):
            raise ValueError("chair_fallback 必须是数组，reviewer_of 必须是对象")
        order = [cfg.get("chair"), *cfg.get("chair_fallback", []), *brains]
        chairs = _ordered(i for i in order if i in brains)
        final = cfg.get("finalizer")
        finals = _ordered(i for i in (final, *chairs) if i in brains)
        review = cfg.get("reviewers", "brains")
        reviewers = brains if review == "brains" else selected("reviewers", review)
        reviewers = tuple(i for i in reviewers if i in brains or i in workers and "write" in models[i].capabilities)
        participants = _ordered((*brains, *workers))
        executors = participants
        if cfg.get("executors") is not None:
            executors = tuple(i for i in selected("executors", cfg["executors"]) if i in participants)
            if cfg.get("mode", "work") == "work" and not any(
                    "write" in models[i].capabilities and models[i].settings.get("max_calls") != 0
                    for i in executors):
                raise ValueError("work 模式的 executors 至少需要一个已启用、有额度且具备 write 能力的大脑或力工")
        # 迁移后的模型按 v2 校验，只有原力工的超时和计费仍沿用旧规则。
        legacy = frozenset((*cfg.get("_legacy_workers", ()), *cfg.get("_migrated_workers", ())))
        return cls(MappingProxyType(models), brains, workers, chairs, finals, reviewers, executors,
                   legacy.intersection(workers))

    @property
    def participants(self) -> tuple[str, ...]:
        """协商、协助和审查仍可使用执行名单以外的成员。"""
        return _ordered((*self.brains, *self.workers))

    @property
    def candidates(self) -> tuple[str, ...]:
        return (*self.executors, "human")

    def available_brains(self, state: dict | None = None) -> tuple[str, ...]:
        state = state or {}
        counts = state.get("counters", {}).get("members", {})
        return tuple(i for i in self.brains if i not in state.get("absent", {})
                     and ((limit := self.models[i].settings.get("max_calls")) is None
                          or counts.get(i, 0) < int(limit)))

    @property
    def brain_count(self) -> int:
        return len(self.available_brains())

    def discussion_calls(self, critique: bool) -> int:
        """全员正常参与一轮：各自提案、可选互评、主席综合、其余人投票、收尾。"""
        return (3 if critique else 2) * self.brain_count + 1

    def fast_brains(self, reviewer_of: Mapping) -> tuple[str, ...]:
        available = self.available_brains()
        chair = next((i for i in self.chair_order if i in available), None)
        order = (chair, reviewer_of.get(chair), *self.chair_order)
        return _ordered(i for i in order if i in available)[:2]
