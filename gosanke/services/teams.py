"""工作台的本机阵容模板。只记录角色与接口类型，永不合并进配置或议题快照。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .. import config, materials
from ..registry import INTERFACES, ModelRegistry, validate_id
from ..web_security import Conflict, RequestError
from ..winutil import NamedMutex, topic_mutex_name
from . import settings

_ROLES = {"brains", "workers", "executors", "reviewers", "chair", "chair_fallback", "finalizer"}
_LIMIT = 2 * 1024 * 1024


def _name(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 48 or value != value.strip()
            or not value.isprintable() or materials.redact(value) != value):
        raise RequestError(400, "模板名称须为 1～48 个可见字符，不能含凭据")
    return value


def _members(roles):
    if not isinstance(roles, dict) or roles.keys() != _ROLES:
        raise ValueError("阵容字段不完整")
    for key in ("brains", "workers", "executors", "chair_fallback", "reviewers"):
        ids = roles[key]
        if (key == "executors" and ids is None) or (key == "reviewers" and ids == "brains"):
            continue
        settings._strings(ids)
        if len(ids) != len(set(ids)):
            raise ValueError("角色名单不能重复")
    brains = set(roles["brains"])
    members = brains.union(roles["workers"])
    for mid in members:
        validate_id(mid)
    if (len(brains) < 2 or roles["chair"] not in brains or roles["finalizer"] not in brains | {""}
            or set(roles["chair_fallback"]) - brains or set(roles["executors"] or []) - members
            or roles["reviewers"] != "brains" and set(roles["reviewers"]) - members):
        raise ValueError("角色名单与成员不符")
    return members


def _path(local_path):
    local = Path(local_path).absolute()
    return local.with_name(local.name + ".teams.json")


def _load(path):
    if os.path.lexists(path) and (not materials._plain(path) or path.stat().st_size > _LIMIT):
        raise RequestError(400, "模板文件不可用，请检查文件类型和大小")
    raw = settings._read(path)
    rows = []
    if raw is not None:
        data = config.parse_json(raw.decode("utf-8-sig"))
        if (not isinstance(data, dict) or data.keys() != {"version", "teams"}
                or type(data["version"]) is not int or data["version"] != 1):
            raise ValueError("模板文件格式无效")
        rows = data["teams"]
        if not isinstance(rows, list):
            raise ValueError("模板清单无效")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or row.keys() != {"name", "roles", "interfaces"}:
                raise ValueError("模板字段无效")
            name = _name(row["name"]).casefold()
            interfaces = row["interfaces"]
            if (name in seen or not isinstance(interfaces, dict) or interfaces.keys() != _members(row["roles"])
                    or any(v not in INTERFACES for v in interfaces.values())):
                raise ValueError("模板成员无效")
            seen.add(name)
    return raw, rows


def _revision(raw):
    return hashlib.sha256(raw or b"").hexdigest()


def listing(local_path):
    raw, rows = _load(_path(local_path))
    return dict(teams=rows, teams_revision=_revision(raw))


def _checked(cfg, local_path, base_revision, teams_revision):
    if settings.revision(cfg, settings._read(Path(local_path))) != base_revision:
        raise Conflict()
    raw, rows = _load(_path(local_path))
    if _revision(raw) != teams_revision:
        raise Conflict("模板已变化，请刷新模板列表后重试")
    return raw, rows


def _interfaces(cfg, roles):
    ids = _members(roles)
    reg = ModelRegistry.from_config(cfg)
    if any(mid not in reg.models or not reg.models[mid].enabled
           or reg.models[mid].settings.get("max_calls") == 0 for mid in ids):
        raise RequestError(400, "请先保存并启用模板中的模型，检查调用额度")
    return {mid: reg.models[mid].interface for mid in sorted(ids)}


def resolve(cfg, local_path, *, base_revision, teams_revision, name, mode):
    """只返回仍可使用的角色字段，不写入默认设置，也不创建议题。"""
    _, rows = _checked(cfg, local_path, base_revision, teams_revision)
    name = _name(name)
    team = next((row for row in rows if row["name"] == name), None)
    if team is None or team["interfaces"] != _interfaces(cfg, team["roles"]):
        raise Conflict("模板或成员接口已变化，请刷新后重试")
    roles = team["roles"]
    try:
        settings.topic_overrides(cfg, {**roles, "mode": mode})
    except ValueError:
        raise RequestError(400, "模板与当前模式或权限不符，请检查执行者和审查人") from None
    return dict(roles=roles)


def change(cfg, local_path, *, base_revision, teams_revision, name, roles=None, previous=None, delete=False):
    """跨进程与设置保存共用互斥量，两个文件各自校验版本，避免覆盖另一窗口的修改。"""
    name = _name(name)
    path = _path(local_path)
    mutex = NamedMutex(topic_mutex_name(Path(local_path), "settings")) if os.name == "nt" else None
    try:
        if mutex and not mutex.acquire(3):
            raise Conflict("另一个进程正在保存设置或模板")
        raw, rows = _checked(cfg, local_path, base_revision, teams_revision)
        target = name if delete else previous
        index = None
        if target is not None:
            _name(target)
            index = next((i for i, row in enumerate(rows) if row["name"] == target), None)
            if index is None:
                raise Conflict("该模板已不存在，请刷新模板列表")
        if delete:
            rows.pop(index)
        else:
            if any(i != index and row["name"].casefold() == name.casefold() for i, row in enumerate(rows)):
                raise Conflict("已有同名模板，请更换名称或选择更新")
            interfaces = _interfaces(cfg, roles)
            # 模板不决定运行模式。套用后按本次议题或设置的实际模式再次验证。
            settings.topic_overrides(cfg, {**roles, "mode": "discuss"})
            entry = dict(name=name, roles=roles, interfaces=interfaces)
            if index is None:
                rows.append(entry)
            else:
                rows[index] = entry
        content = (json.dumps(dict(version=1, teams=rows), ensure_ascii=False, indent=2) + "\n").encode()
        if len(content) > _LIMIT:
            raise RequestError(413, "模板文件过大，请先删除不用的模板")
        settings._replace(path, raw, content, backup=False)
        return dict(teams=rows, teams_revision=_revision(content))
    finally:
        if mutex:
            mutex.close()
