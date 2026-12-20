"""Windows current-user DPAPI storage for explicitly enrolled HTTP members.

The web API never handles a plaintext key. The native dialog writes only a DPAPI
blob to an anonymous pipe. Stored references are random and bound to an endpoint.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

from . import magpie, materials
from .winutil import NamedMutex, topic_mutex_name


class VaultError(ValueError):
    pass


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def binding(mc):
    token = mc.get("desktop_key")
    kind = mc.get("interface")
    if (kind not in ("openai-api", "anthropic-api") or mc.get("driver", "http") != "http"
            or not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token)
            or not mc.get("base_url") or mc.get("api_key_env") or mc.get("api_key_dpapi")
            or mc.get("allow_empty_key")):
        raise VaultError("无效的 Windows 密钥配置")
    url = magpie.base_url(mc)
    if not url.isascii() or not url.isprintable() or len(url) > 1024:
        raise VaultError("请使用可核对的接口地址")
    return hashlib.sha256(f"gosanke-v1\n{kind}\n{url}\n{token}".encode()).digest()


def _path(mc):
    return Path.home() / ".gosanke" / "keys" / "desktop" / (binding(mc).hex() + ".bin")


def _check(path):
    for folder in (path.parents[2], path.parents[1], path.parent):
        if os.path.lexists(folder) and (not folder.is_dir() or not materials._plain(folder)):
            raise VaultError("密钥目录不可用")
    if os.path.lexists(path) and (not materials._plain(path) or not path.is_file() or path.stat().st_size > 32768):
        raise VaultError("密钥文件不可用")


def exists(mc):
    path = _path(mc)
    _check(path)
    return path.is_file()


def _unprotect(data, entropy):
    if not 0 < len(data) <= 32768:
        raise VaultError("密钥数据无效")
    src_buf, salt_buf = ctypes.create_string_buffer(data), ctypes.create_string_buffer(entropy)
    src = _Blob(len(data), ctypes.addressof(src_buf))
    salt = _Blob(len(entropy), ctypes.addressof(salt_buf))
    dst = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, ctypes.byref(salt),
                                                    None, None, 1, ctypes.byref(dst)):
        raise VaultError("无法解密本机密钥")
    try:
        return ctypes.string_at(dst.data, dst.size).decode("ascii")
    finally:
        ctypes.memset(dst.data, 0, dst.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


def read(mc):
    path = _path(mc)
    _check(path)
    return _unprotect(path.read_bytes(), binding(mc))


def prompt(exe, mc, action):
    """Only allow the built-in dialog. No secret passed by URL, command line or environment."""
    if action not in ("save", "replace", "remove"):
        raise VaultError("无效的密钥操作")
    entropy = binding(mc)
    request = "\n".join([action, mc["interface"], magpie.base_url(mc),
                         base64.b64encode(entropy).decode("ascii"), ""])
    result = subprocess.run([str(exe), "--credential"], input=request.encode("ascii"),
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=180,
                            creationflags=subprocess.CREATE_NO_WINDOW, cwd=exe.parent)
    if result.returncode == 2:
        return None
    if result.returncode != 0:
        raise VaultError("无法使用 Windows 加密窗口")
    if action == "remove":
        if result.stdout.strip() != b"REMOVE":
            raise VaultError("删除未确认")
        return b""
    blob = base64.b64decode(result.stdout.strip(), validate=True)
    # Refuse plaintext or a blob produced for another endpoint.
    key = _unprotect(blob, entropy)
    if not 1 <= len(key) <= 8192 or not key.isprintable() or any(c.isspace() for c in key):
        raise VaultError("密钥格式无效")
    return blob


def fingerprint(mc):
    path = _path(mc)
    _check(path)
    return hashlib.sha256(path.read_bytes()).digest() if path.is_file() else None


def store(mc, expected, blob):
    path = _path(mc)
    lock = NamedMutex(topic_mutex_name(path, "desktop-key"))
    try:
        if not lock.acquire(3) or fingerprint(mc) != expected:
            raise VaultError("密钥已变化，请重新检查")
        if not blob:
            if expected is None:
                raise VaultError("没有已保存的密钥")
            path.unlink()
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        _check(path)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            tmp = Path(temp.name)
            try:
                temp.write(blob)
                temp.flush()
                os.fsync(temp.fileno())
            except OSError:
                temp.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    finally:
        lock.close()
