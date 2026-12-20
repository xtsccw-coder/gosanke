"""代理模型目录、解析和风险策略。查询与文本生成只走 HTTP，不启动外部程序。"""
from __future__ import annotations

import ctypes
import ipaddress
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from .winutil import expand

DEFAULT_URL = "http://127.0.0.1:3425"
OLLAMA_URL = "http://127.0.0.1:11434/v1"
_GOOGLE = {"gemini", "google", "antigravity", "vertex"}
_CREDENTIAL_URL = re.compile(
    r"""https?://(?:[^/\s"']*@|[^\s"']*?[?#&](?:[\w-]*(?:key|token|secret|password|signature)|auth)=)[^\s"']*""",
    re.I)


class GatewayError(ValueError):
    """只含可公开的错误，不透传请求、响应正文或底层异常。"""

    def __init__(self, message, *, http_status=None, credential=False, connection_refused=False):
        super().__init__(message)
        self.http_status = http_status
        self.credential = credential
        self.retryable = not credential and (connection_refused or http_status in (502, 503, 504))


def base_url(mc: Mapping) -> str:
    raw = mc.get("base_url", DEFAULT_URL)
    try:
        if not isinstance(raw, str) or re.search(r"[\s\\?#\x00-\x1f\x7f]", raw):
            raise ValueError
        u = urlsplit(raw)
        host = u.hostname
        if (not host or u.username is not None or "%" in u.netloc
                or u.scheme != "https" and not (u.scheme == "http" and host in ("localhost", "127.0.0.1", "::1"))):
            raise ValueError
        authority = f"[{host}]" if ":" in host else host
        if u.port is not None:
            authority += f":{u.port}"
        # 拒绝解析器有歧义的主机写法，如 [::1]evil.example。
        if authority != u.netloc.lower() or u.port == 0:
            raise ValueError
        if ":" in host or re.fullmatch(r"[\d.]+", host):
            ipaddress.ip_address(host)
        elif len(host) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                    for label in host.split(".")):
            raise ValueError
        return f"{u.scheme}://{authority}{u.path.rstrip('/')}"
    except ValueError:
        raise GatewayError("接口地址无效，禁止内嵌凭据、查询参数或片段，非回环地址必须使用 HTTPS") from None


def route(mc: Mapping) -> str:
    u = urlsplit(base_url(mc))
    return f"{u.scheme}://{u.netloc}"


def redact(text: str, key="") -> str:
    """防止代理将请求密钥或带认证信息的 URL 回显到回复、诊断和记录中。"""
    text = _CREDENTIAL_URL.sub("[已隐藏地址]", text)
    return text.replace(key, "[已隐藏]") if key else text


def dpapi_secret(path: str) -> str:
    """直接解开 save-key.ps1 保存的 SecureString，文本接口无需启动 PowerShell。"""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    node = ET.parse(Path(expand(path))).find(".//{*}SS")
    encrypted = bytes.fromhex(node.text) if node is not None and node.text else b""
    if not encrypted:
        return ""
    buf = ctypes.create_string_buffer(encrypted)
    src, dst = Blob(len(encrypted), ctypes.addressof(buf)), Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        return ""
    try:
        return ctypes.string_at(dst.data, dst.size).decode("utf-16-le")
    finally:
        ctypes.memset(dst.data, 0, dst.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


def validate_sources(mc: Mapping) -> None:
    if any(k.lower().replace("-", "_") in ("api_key", "apikey", "x_api_key", "token", "auth_token",
                                           "oauth_token", "password", "authorization", "secret") for k in mc):
        raise GatewayError("禁止明文密钥")
    if sum(bool(mc.get(k)) for k in ("api_key_env", "api_key_dpapi", "desktop_key")) > 1:
        raise GatewayError("必须指定唯一的密钥来源")
    if "desktop_key" in mc:
        from .vault import binding
        binding(mc)


def api_key(mc: Mapping) -> str:
    validate_sources(mc)
    interface = mc.get("interface", mc.get("kind", "magpie"))
    try:
        if mc.get("desktop_key"):
            from .vault import read
            key = read(mc)
        elif mc.get("api_key_env"):
            key = os.environ.get(mc["api_key_env"], "")
        elif mc.get("api_key_dpapi"):
            key = dpapi_secret(mc["api_key_dpapi"])
        elif interface == "magpie":
            return "magpie"
        elif interface in ("openai-api", "openai") and mc.get("allow_empty_key") is True:
            return ""
        else:
            key = ""
        if key and key.isascii() and key.isprintable() and key.strip() == key:
            return key
    except (OSError, TypeError, ValueError, AttributeError, ET.ParseError):
        pass
    raise GatewayError("无法读取 API 密钥，请检查密钥来源或重新在桌面版保存", credential=True)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 目录和生成端点都不跟随跳转，避免把密钥或请求正文转给另一条线路。
        return None


def urlopen(req, *, timeout):
    # 不改全局 opener，也不把本地代理的明文请求交给系统 HTTP 代理。
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()).open(req, timeout=timeout)


def _request(mc, path, *, timeout, body=None, extra_headers=None, version="2023-06-01"):
    if path == "/chat/completions" and not mc.get("base_url"):
        raise GatewayError("缺少 OpenAI 兼容接口地址")
    url = base_url(mc) + path
    key = api_key(mc)
    explicit = mc.get("api_key_env") or mc.get("api_key_dpapi") or mc.get("desktop_key")
    if explicit and body:
        if isinstance(body.get("system"), str):
            body["system"] = redact(body["system"], key)
        for message in body["messages"]:
            message["content"] = redact(message["content"], key)
    headers = {**(extra_headers or {}), "Content-Type": "application/json"}
    if path in ("/chat/completions", "/models"):
        if key:
            headers["Authorization"] = f"Bearer {key}"
    else:
        headers.update({"anthropic-version": version, "x-api-key": key})
    try:
        req = urllib.request.Request(url, headers=headers, data=json.dumps(body).encode() if body else None)
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError
        return payload, key if explicit else ""
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 400 and body:
            params = "reasoning_effort / effort_param / temperature" if path == "/chat/completions" else (
                "thinking / output_config / thinking_mode")
            raise GatewayError(f"HTTP 400：请检查模型支持的参数并调整 {params}、max_tokens 等配置，未删参重试") from None
        reason = "，拒绝重定向" if 300 <= exc.code < 400 else ""
        raise GatewayError(f"代理请求失败（HTTP {exc.code}{reason}）", http_status=exc.code) from None
    except (urllib.error.URLError, ConnectionRefusedError) as exc:
        # 超时或回复中断时可能已经计费，只有明确拒接才自动重发。
        refused = isinstance(getattr(exc, "reason", exc), ConnectionRefusedError)
        raise GatewayError("代理连接失败或响应格式错误", connection_refused=refused) from None
    except (OSError, HTTPException, ValueError, TypeError, RecursionError):
        raise GatewayError("代理连接失败或响应格式错误") from None


def _valid_id(model):
    return (isinstance(model, str) and 0 < len(model) <= 512 and model.isprintable()
            and not model.startswith(("-", "pick:")) and model == model.strip()
            and not any(x in model for x in ("://", "@", "?", "#", "\\")))


def ollama_models() -> list[str]:
    """Only GET the default local catalog. Do not inherit credentials or a system proxy."""
    req = urllib.request.Request(OLLAMA_URL.removesuffix("/v1") + "/api/tags", headers={"Accept": "application/json"})
    limit = 2 * 1024 * 1024
    try:
        with urlopen(req, timeout=5) as resp:
            raw = resp.read(limit + 1)
        if len(raw) > limit:
            raise ValueError
        rows = json.loads(raw)["models"]
        if not isinstance(rows, list):
            raise ValueError
    except (OSError, HTTPException, ValueError, TypeError, KeyError, RecursionError):
        raise GatewayError("未能读取本机 Ollama 型号，请先启动 Ollama") from None
    names = []
    for row in rows:
        if not isinstance(row, dict) or row.get("remote_host") or row.get("remote_model"):
            continue
        name = row.get("name") or row.get("model")
        if _valid_id(name) and not re.search(r"(?i)(?:^|[-:/])cloud(?:$|[-:/])", name):
            names.append(name)
    return list(dict.fromkeys(names))


def list_models(mc) -> list[str]:
    # OpenAI 兼容地址已经包含版本前缀。只读目录沿用生成请求的认证和重定向限制。
    path = "/models" if mc.get("interface") == "openai-api" else "/v1/models"
    data, key = _request(mc, path, timeout=8, version=mc.get("anthropic_version", "2023-06-01"))
    rows = data.get("data")
    if not isinstance(rows, list):
        raise GatewayError("代理模型列表格式错误")
    return [m for row in rows if isinstance(row, dict) and _valid_id(m := row.get("id"))
            and not (key and key in m)]


def reported_usage(data, key):
    """Only explicitly reported USD amounts and numeric token counters. No provider strings."""
    raw = data.get("usage")
    raw = raw if isinstance(raw, dict) else {}
    values = {k: n for k, n in raw.items() if re.fullmatch(r"[a-z_]*tokens", k)
              and type(n) is int and 0 <= n < 2**53 and not (key and key in k)}
    cost = raw.get("total_cost_usd", data.get("total_cost_usd"))
    if type(cost) in (int, float) and 0 <= cost < 10**12:
        values["total_cost_usd"] = cost
    return values


def generate(mc, model, prompt, timeout, *, openai=False, usage=None) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if not openai:
        body["max_tokens"] = mc.get("max_tokens", 16000)
    data, key = _request(mc, "/chat/completions" if openai else "/v1/messages", timeout=timeout, body=body)
    if usage is not None:
        usage.update(reported_usage(data, key))
    try:
        if openai:
            text = data["choices"][0]["message"]["content"]
        else:
            text = "".join(c["text"] for c in data["content"] if c.get("type") == "text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError
        return redact(text, key)
    except (AttributeError, TypeError, KeyError, IndexError, ValueError):
        raise GatewayError("代理回复为空或格式错误") from None


def policy(cfg) -> dict:
    risk = cfg.get("risk", {})
    blocks = [*risk.get("block", []), *cfg.get("labor", {}).get("exclude", [])]
    return {"block": list(dict.fromkeys(blocks)), "warn": risk.get("warn", [])}


def is_proxy(mc) -> bool:
    interface = mc.get("interface", mc.get("kind", "magpie"))
    if interface not in ("magpie", "openai", "openai-api", "anthropic-api"):
        return False
    if not mc.get("base_url") and interface == "anthropic-api":
        return False
    u = urlsplit(base_url(mc))
    if u.scheme == "https" and u.hostname.endswith(".googleapis.com"):
        return False
    return not (interface != "magpie" and u.scheme == "https"
                and u.hostname in ("api.openai.com", "api.anthropic.com"))


def assess(mc, model, risk) -> list[dict]:
    """只评估实际型号。一次可命中多类风险，任一阻断都优先于所有警告。"""
    if not risk or not model or model.startswith("pick:") or not is_proxy(mc):
        return []
    if not _valid_id(model):
        raise GatewayError("模型 ID 无效")
    for level in ("block", "warn"):
        hits = {}
        for rule in risk.get(level, []):
            if not re.search(rule, model, re.I):
                continue
            name = rule.lower()
            rule = redact(rule)
            if name in _GOOGLE:
                category = "google"
                message = "可能违反服务条款（ToS）并导致账号封禁，建议使用官方 agy 或自有密钥直连 *.googleapis.com"
            elif name == "^auto/":
                category = "auto"
                message = "来源不明的聚合自动路由，实际下游渠道与计费不可控"
            elif name == "^openai/":
                category = "openai"
                message = "可能经过反代或挤占 OpenAI/GPT 订阅额度"
            else:
                category = "custom"
                message = f"命中自定义代理风险规则「{rule}」"
            hits.setdefault(category, dict(code="proxy_risk", level=level, category=category, model=model,
                                           route=route(mc), rule=rule, message=message, allowed=level != "block"))
        if hits:
            return list(hits.values())
    return []


def describe(hit) -> str:
    label = "阻断（安全排除）" if not hit["allowed"] else "警告"
    return f"代理风险{label} · {hit['route']} · {hit['model']}：{hit['message']}"


def static_risks(cfg, registry) -> dict:
    """静态预览不联网，pick: 在现查到真实型号后再作判定。"""
    risk = policy(cfg)
    result = {"risk_warnings": [], "risk_blocks": []}
    for mid in registry.participants:
        mc = registry.models[mid].settings
        names = mc.get("model", "")
        for name in dict.fromkeys(names.values() if isinstance(names, Mapping) else [names]):
            for hit in assess(mc, name, risk):
                result["risk_warnings" if hit["allowed"] else "risk_blocks"].append(dict(hit, member=mid))
    return result


@dataclass(frozen=True)
class Resolution:
    model: str = ""
    error: str = ""
    risks: tuple[dict, ...] = ()


def resolve_model(mc, wanted="", *, risk=None, models=None) -> Resolution:
    """返回锁定型号、可公开错误和风险判定。失败时 model 为空，禁止生成。"""
    from .config import per_kind

    spec = wanted or per_kind(mc.get("model"), "assist", "")
    if not spec:
        return Resolution(error="没配置模型")
    base_url(mc)
    validate_sources(mc)
    pick = spec.startswith("pick:")
    if not pick:
        if not _valid_id(spec):
            return Resolution(error="模型 ID 无效")
        hits = tuple(assess(mc, spec, risk))
        if hits and not hits[0]["allowed"]:
            return Resolution(error=describe(hits[0]), risks=hits)
    if models is None:
        models = list_models(mc)
    if not models:
        return Resolution(error="连不上 magpie，或它现在没有模型")
    if not pick:
        return Resolution(spec, risks=hits) if spec in models else Resolution(error=f"magpie 现在没有模型 {spec}")
    blocked = None
    for keyword in (k.strip().lower() for k in spec[5:].split(",")):
        if not keyword:
            continue
        for model in models:
            if not _valid_id(model) or keyword not in model.lower():
                continue
            hits = tuple(assess(mc, model, risk))
            if not hits or hits[0]["allowed"]:
                return Resolution(model, risks=hits)
            blocked = blocked or hits
    if blocked:
        return Resolution(error=describe(blocked[0]), risks=blocked)
    return Resolution(error=f"magpie 没有匹配 {redact(spec)} 的可用模型")
