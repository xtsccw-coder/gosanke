"""工作台 HTTP 边界。凭据、预览和重放记录均不写入配置或 URL。"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, materials
from .winutil import expand

MAX_BODY = 256 * 1024
PREVIEW_TTL = 300
IDLE_TTL = 1800
ABSOLUTE_TTL = 8 * 3600
_KEY = re.compile(r"[a-zA-Z0-9._~-]{8,128}")
_TOKEN = re.compile(r"[0-9a-f]{64}")


class RequestError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Conflict(RequestError):
    def __init__(self, message="版本已过期，请刷新后重试"):
        super().__init__(409, message)


def header(headers, name):
    values = headers.get_all(name, [])
    if len(values) > 1:
        raise RequestError(400, "请求头重复")
    return values[0] if values else None


def host_ok(headers, port):
    return headers.get_all("Host", []) == [f"127.0.0.1:{port}"]


class Sessions:
    def __init__(self):
        self.lock = threading.Lock()
        self.bootstrap = {}
        self.active = {}

    def issue(self):
        with self.lock:
            token = secrets.token_hex(32)
            if len(self.bootstrap) >= 64:
                self.bootstrap.pop(next(iter(self.bootstrap)))
            self.bootstrap[token] = time.monotonic() + 120
            return token

    @staticmethod
    def _match(tokens, value):
        if isinstance(value, str) and _TOKEN.fullmatch(value):
            for key in tokens:
                if hmac.compare_digest(key, value):
                    return key
        raise RequestError(403, "凭据无效或已过期")

    def exchange(self, value):
        with self.lock:
            now = time.monotonic()
            if self.bootstrap.pop(self._match(self.bootstrap, value)) <= now:
                raise RequestError(403, "引导凭据已过期")
            token = secrets.token_hex(32)
            if len(self.active) >= 32:
                self.active.pop(next(iter(self.active)))
            self.active[token] = (now + IDLE_TTL, now + ABSOLUTE_TTL)
            return {"ok": True, "token": token, "expires_in": IDLE_TTL}

    def check(self, value):
        with self.lock:
            key = self._match(self.active, value)
            idle, end = self.active.pop(key)
            now = time.monotonic()
            if now >= min(idle, end):
                raise RequestError(403, "会话已过期")
            self.active[key] = (now + IDLE_TTL, end)


def read_request(handler, *, exchange=False):
    headers = handler.headers
    port = handler.server.server_address[1]
    if (not host_ok(headers, port) or header(headers, "Origin") != f"http://127.0.0.1:{port}"
            or header(headers, "Sec-Fetch-Site") not in (None, "same-origin")):
        raise RequestError(403, "拒绝非同源请求")
    if not re.fullmatch(r"application/json(?:\s*;\s*charset=utf-8)?",
                        header(headers, "Content-Type") or "", re.I):
        raise RequestError(415, "仅接受 UTF-8 JSON")
    length = header(headers, "Content-Length") or ""
    if "Transfer-Encoding" in headers or "Content-Encoding" in headers or not re.fullmatch("[0-9]+", length):
        raise RequestError(400, "需要明确的请求体长度")
    if len(length) > 10 or int(length) > MAX_BODY:
        raise RequestError(413, "请求体超过 256 KiB")
    if not exchange:
        handler.server.sessions.check(header(headers, "X-Gosanke-Token"))
    handler.connection.settimeout(10)
    try:
        raw = handler.rfile.read(int(length))
        handler.body_read = len(raw) == int(length)
        data = config.parse_json(raw.decode("utf-8"))
        if len(raw) != int(length) or not isinstance(data, dict):
            raise ValueError
        # 排除 JSON 转义产生的孤立代理码位，避免写盘后才发现不能编码。
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError, OSError):
        raise RequestError(400, "需要完整且无重复键的 JSON 对象") from None
    return data, hashlib.sha256(raw).digest()


def idempotency_key(headers, data):
    key = header(headers, "Idempotency-Key")
    if "idempotency_key" in data:
        other = data.pop("idempotency_key")
        if key is not None and key != other:
            raise RequestError(400, "幂等键不一致")
        key = other
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise RequestError(400, "需要 8–128 位有效 Idempotency-Key")
    return key


class Previews:
    """调用方持锁完成取出、校验与消费，避免相同预览换键重复提交。"""
    def __init__(self):
        self.items = {}

    def put(self, value):
        now = time.monotonic()
        self.items = {k: v for k, v in self.items.items() if v[0] > now}
        if len(self.items) >= 64:
            self.items.pop(next(iter(self.items)))
        key = secrets.token_hex(32)
        self.items[key] = (now + PREVIEW_TTL, value)
        return key

    def get(self, key):
        item = self.items.get(key) if isinstance(key, str) else None
        if not item or item[0] <= time.monotonic():
            raise Conflict("预览无效或已过期，请重新预览")
        return item[1]


def validate_project_dir(raw_path, recent_dirs):
    from .services import project_path

    if (not isinstance(raw_path, str) or "\0" in raw_path
            or raw_path.replace("\\", "/").startswith("//")):
        raise ValueError("需要本地项目目录")
    try:
        path = Path(raw_path).expanduser()
        if not path.is_absolute() or (os.name == "nt" and not re.fullmatch("[A-Za-z]:", path.drive)):
            raise ValueError("需要绝对路径")
        real = project_path(str(path))
    except (ValueError, RuntimeError, OSError):
        raise ValueError("目录不存在、不是绝对路径，或位于根目录、系统目录、主目录或凭据目录") from None
    system = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin",
              "system volume information", "etc", "usr", "bin", "system", "sbin", "boot", "proc", "dev", "sys"}
    for candidate in (path, real):
        parts = [s.casefold() for s in candidate.parts[1:]]
        if parts and parts[0] in system:
            raise ValueError("项目不能位于系统目录")
        if any(s in {".ssh", ".aws", ".gnupg", ".claude", ".codex", ".gemini", ".gosanke",
                     ".azure", ".kube", ".docker", ".config"} for s in parts):
            raise ValueError("项目不能位于凭据目录")
        joined = "/" + "/".join(parts) + "/"
        if re.search(r"/appdata/(?:local|roaming)/(?:google|mozilla|microsoft/(?:credentials|vault|protect|crypto|edge))/", joined):
            raise ValueError("项目不能位于浏览器或凭据目录")
    known = False
    for recent in recent_dirs:
        try:
            if real == Path(recent).expanduser().resolve(strict=True):
                known = True
                break
        except (OSError, RuntimeError, ValueError):
            continue
    return {"path": str(real), "known_recent": known, "requires_confirmation": not known}


_audit_lock = threading.Lock()


def audit_path(cfg):
    path = Path(expand(cfg.get("runtime_dir") or "~/.gosanke")) / "audit.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(path) and not materials._plain(path):
        raise OSError("审计文件无效")
    return path


def check_audit(cfg):
    """在任何业务副作用之前发现只读目录、无权限和链接重定向。"""
    with _audit_lock, audit_path(cfg).open("a", encoding="utf-8"):
        pass


def audit(cfg, action, *, source="web", key="", topic="", before_phase="", after_phase="",
          config_revision="", changed_fields=(), result="ok", pid=0):
    # 不接受请求体、异常、模型输出或任意元数据。客户端键也只存摘要，防止误填凭据。
    row = dict(time=datetime.now(timezone.utc).isoformat(), operation_id=secrets.token_hex(16),
               idempotency_key=hashlib.sha256(key.encode()).hexdigest() if key else "",
               source=source, action=action, topic=materials.redact(topic), before_phase=before_phase,
               after_phase=after_phase, config_revision=config_revision, changed_fields=list(changed_fields),
               result=result, pid=pid or os.getpid())
    with _audit_lock:
        with audit_path(cfg).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
