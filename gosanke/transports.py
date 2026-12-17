"""OpenAI Chat Completions 与 Anthropic Messages。共用 magpie 的密钥、URL 和 HTTP 安全边界。"""
from __future__ import annotations

import math
import re

from . import magpie
from .config import PROMPTS, per_kind

ANTHROPIC = "https://api.anthropic.com"
_BUDGETS = {"low": 1024, "medium": 4096, "high": 8192, "xhigh": 12288, "max": 15360}
_CORE = {"model", "messages", "system", "tools", "tool_choice", "functions", "function_call", "stream",
         "thinking", "output_config", "reasoning_effort", "temperature", "max_tokens", "max_completion_tokens"}
_HEADERS = {"authorization", "x-api-key", "anthropic-version", "content-type", "host", "content-length",
            "proxy-authorization", "cookie", "transfer-encoding", "connection", "upgrade", "expect"}
_AUTH = re.compile(r"(?:api[-_]?key|auth(?:orization)?|token|password|secret|credential|cookie)$", re.I)


def _header_value(value):
    return isinstance(value, str) and value.isascii() and value.isprintable() and bool(value.strip())


def _check_credentials(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str) or _AUTH.search(k):
                raise ValueError("extra_body 禁止包含认证信息")
            _check_credentials(v)
    elif isinstance(obj, list):
        for item in obj:
            _check_credentials(item)
    elif isinstance(obj, str) and magpie.redact(obj) != obj:
        raise ValueError("extra_body 禁止包含带凭据地址")


def validate(mc):
    """配置入口和调用入口共用。与地址相关的默认模式留到最终合并后判定。"""
    for name in ("extra_body", "extra_headers", "effort_map", "effort_budgets"):
        if not isinstance(mc.get(name, {}), dict):
            raise ValueError(f"{name} 必须是对象")
    body = mc.get("extra_body", {})
    _check_credentials(body)
    if any(k.strip().lower() in _CORE | _HEADERS for k in body):
        raise ValueError("extra_body 不能覆盖核心字段")
    for k, v in mc.get("extra_headers", {}).items():
        if (not isinstance(k, str) or not re.fullmatch(r"[a-zA-Z0-9-]+", k)
                or k.lower() in _HEADERS or _AUTH.search(k) or not _header_value(v) or magpie.redact(v) != v):
            raise ValueError("extra_headers 包含无效、受保护或认证字段")
    for k in ("api_key_env", "api_key_dpapi"):
        if k in mc and (not isinstance(mc[k], str) or mc[k] and not mc[k].strip()):
            raise ValueError(f"{k} 必须是有效字符串")
    if type(mc.get("allow_empty_key", False)) is not bool:
        raise ValueError("allow_empty_key 必须是布尔值")
    param = mc.get("effort_param", "reasoning_effort")
    if (not isinstance(param, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", param)
            or param != "reasoning_effort" and (param.lower() in _CORE | _HEADERS or _AUTH.search(param))
            or param != "none" and param.lower() in {k.lower() for k in body}):
        raise ValueError("effort_param 无效或与已配置字段冲突")
    if any(not isinstance(v, str) or not v.strip() for v in mc.get("effort_map", {}).values()):
        raise ValueError("effort_map 的映射值必须是非空字符串")
    limit = mc.get("max_tokens", 16384)
    if type(limit) is not int or limit <= 0:
        raise ValueError("max_tokens 必须是正整数")
    temp = mc.get("temperature", 0)
    if type(temp) not in (int, float) or not 0 <= temp <= 2 or not math.isfinite(temp):
        raise ValueError("temperature 必须是 0 到 2 之间的数值")
    if mc["interface"] == "anthropic-api":
        if mc.get("driver", "http") not in ("http", "claude-code"):
            raise ValueError("Anthropic 驱动无效")
        if not _header_value(mc.get("anthropic_version", "2023-06-01")):
            raise ValueError("anthropic_version 无效")
        mode = thinking_mode(mc)
        if mode not in ("adaptive", "budget", "none"):
            raise ValueError("thinking_mode 必须是 adaptive、budget 或 none")
        if mode == "budget" and (limit <= 1 or any(type(v) is not int or not 0 < v < limit
                                                   for v in mc.get("effort_budgets", {}).values())):
            raise ValueError("effort_budgets 必须为正整数且严格小于 max_tokens")


def thinking_mode(mc):
    official = not mc.get("base_url") or magpie.base_url(mc) == ANTHROPIC
    return mc.get("thinking_mode", "adaptive" if official else "none")


def request_body(mc, model, kind, prompt):
    system = (PROMPTS / "system.md").read_text(encoding="utf-8")
    messages = [{"role": "user", "content": prompt}]
    body = dict(mc.get("extra_body", {}), model=model, messages=messages)
    for key in ("temperature", "max_tokens"):
        if key in mc:
            body[key] = mc[key]
    effort = per_kind(mc.get("effort"), kind, "")
    if mc["interface"] == "openai-api":
        messages.insert(0, {"role": "system", "content": system})
        param = mc.get("effort_param", "reasoning_effort")
        if effort and effort != "none" and param != "none":
            body[param] = mc.get("effort_map", {}).get(effort, effort)
    else:
        limit = mc.get("max_tokens", 16384)
        body.update(system=system, max_tokens=limit)
        mode = thinking_mode(mc)
        if effort and effort != "none":
            if mode == "adaptive":
                body.update(thinking={"type": "adaptive"}, output_config={"effort": effort})
            elif mode == "budget":
                budget = mc.get("effort_budgets", {}).get(effort, min(limit - 1, _BUDGETS[effort]))
                body["thinking"] = {"type": "enabled", "budget_tokens": budget}
    return body


def generate(mc, model, kind, prompt, timeout):
    openai = mc["interface"] == "openai-api"
    path = "/chat/completions" if openai else "/v1/messages"
    data, key = magpie._request(mc, path, timeout=timeout, body=request_body(mc, model, kind, prompt),
                                extra_headers=mc.get("extra_headers"), version=mc.get("anthropic_version", "2023-06-01"))
    try:
        content = data["choices"][0]["message"]["content"] if openai else data["content"]
        if isinstance(content, list):
            text = "".join(c["text"] for c in content if c.get("type") == "text")
        elif openai and isinstance(content, str):
            text = content
        else:
            raise ValueError
        if not text.strip():
            raise ValueError
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        raise magpie.GatewayError("API 回复缺少有效文本") from None
    # 忽略服务端任意附加字符串（包括错误回显），不能让 usage 改写锁定型号。
    usage = data.get("usage")
    tokens = {k: n for k, n in usage.items() if re.fullmatch(r"[a-z_]*tokens", k)
              and type(n) is int and n >= 0 and not (key and key in k)} if isinstance(usage, dict) else {}
    return magpie.redact(text, key), tokens
