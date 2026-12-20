"""Portable Windows releases. Keep the original launcher and user data in place."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .winutil import NamedMutex, topic_mutex_name

REPO = "xtsccw-coder/gosanke"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "gosanke-windows-x64.zip"
STORE = ".gosanke-updates"
MARKER = "portable.json"
ROOT = Path(__file__).resolve().parents[1]
VERSION = r"(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}"
SLOT = re.compile(rf"({VERSION})-[0-9a-f]{{12}}")
MAX_ZIP = 64 * 1024 * 1024
DAY = 86400


class UpdateError(Exception):
    """Only short, predefined codes may be shown to clients."""

    def __init__(self, code, *, retry_at=0):
        super().__init__(code)
        self.retry_at = retry_at


def _rate_limit(headers):
    now = int(time.time())
    def number(key):
        raw = headers.get(key, "")
        return int(raw) if isinstance(raw, str) and re.fullmatch(r"[0-9]{1,12}", raw) else 0
    wait = max(number("Retry-After"), number("X-RateLimit-Reset") - now)
    return UpdateError("rate_limit", retry_at=now + wait if 0 < wait <= DAY else 0)


def _plain(path):
    return not path.is_symlink() and not path.is_junction()


def installation(root):
    """A side-by-side version always uses the original folder's settings and templates."""
    if root.parent.name == STORE and SLOT.fullmatch(root.name) and (root.parent.parent / MARKER).is_file():
        return root.parent.parent
    return root


def _manifest(root):
    if not (root / MARKER).is_file() or not _plain(root / MARKER):
        raise UpdateError("invalid")
    data = json.loads((root / MARKER).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("format") != 1 or data.get("asset") != ASSET
            or not re.fullmatch(VERSION, str(data.get("version", "")))):
        raise UpdateError("invalid")
    return data["version"]


def supported(root):
    base = installation(root)
    try:
        return (not (base / ".git").exists() and (base / "runtime/python.exe").is_file()
                and _manifest(root) == __version__ and bool(_manifest(base))
                and _plain(base / STORE) and _plain(root))
    except (OSError, ValueError, UpdateError):
        return False


def _version(text):
    if not isinstance(text, str) or not re.fullmatch(VERSION, text):
        raise UpdateError("invalid")
    return tuple(map(int, text.split(".")))


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if (req.full_url == API or u.scheme != "https" or u.netloc not in {
                "release-assets.githubusercontent.com", "objects.githubusercontent.com"}):
            raise UpdateError("invalid")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url, limit):
    accept = "application/vnd.github+json" if url == API else "application/octet-stream"
    req = urllib.request.Request(url, headers={"User-Agent": "gosanke-portable-updater", "Accept": accept})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirect())
    deadline = time.monotonic() + 120
    try:
        with opener.open(req, timeout=15) as response:
            if response.status != 200:
                raise UpdateError("offline")
            buf = bytearray()
            while chunk := response.read(128 * 1024):
                if len(buf) + len(chunk) > limit or time.monotonic() > deadline:
                    raise UpdateError("invalid")
                buf.extend(chunk)
            return bytes(buf)
    except urllib.error.HTTPError as e:
        e.close()
        headers = e.headers or {}
        if e.code == 429 or (e.code == 403 and (headers.get("X-RateLimit-Remaining") == "0"
                                               or headers.get("Retry-After") is not None)):
            raise _rate_limit(headers) from None
        if e.code in (401, 403):
            raise UpdateError("denied") from None
        if 500 <= e.code < 600:
            raise UpdateError("service") from None
        if e.code == 404 and url != API:
            raise UpdateError("no_package") from None
        raise UpdateError("unpublished" if e.code == 404 and url == API else "offline") from None
    except (OSError, HTTPException):
        raise UpdateError("offline") from None


def latest():
    data = json.loads(_fetch(API, 2 * 1024 * 1024))
    if not isinstance(data, dict) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise UpdateError("invalid")
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        raise UpdateError("invalid")
    version = tag.removeprefix("v")
    _version(version)
    matches = [a for a in data.get("assets", []) if isinstance(a, dict) and a.get("name") == ASSET]
    if len(matches) != 1:
        raise UpdateError("no_package")
    asset = matches[0]
    digest = asset.get("digest")
    url = f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}"
    if (asset.get("state") != "uploaded" or asset.get("browser_download_url") != url
            or not isinstance(digest, str) or not re.fullmatch("sha256:[0-9a-f]{64}", digest)
            or type(asset.get("size")) is not int or not 0 < asset["size"] <= MAX_ZIP):
        raise UpdateError("invalid")
    return dict(version=version, digest=digest[7:], size=asset["size"], url=url)


def _unpack(raw, output, version):
    """Extract only regular files under gosanke/, to a brand-new private staging folder."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(e.file_size for e in entries) > 256 * 1024 * 1024:
            raise UpdateError("invalid")
        seen = set()
        for entry in entries:
            prefix, *parts = entry.orig_filename.split("/")
            key = "/".join(parts).casefold()
            if (prefix != "gosanke" or not parts or key in seen or entry.is_dir()
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                    or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", p) or p.endswith(".")
                           or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", p) for p in parts)
                    or key.startswith("config.local.json")):
                raise UpdateError("invalid")
            seen.add(key)
            path = output.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(archive.read(entry))
    required = ["runtime/python.exe", "runtime/LICENSE.txt", "tools/start_windows.py", "gosanke/updates.py",
                "gosanke.py", "gosanke/__init__.py", "config.json", "pyproject.toml", "Start.cmd"]
    if any(not (output / name).is_file() for name in required) or _manifest(output) != version:
        raise UpdateError("invalid")
    meta = tomllib.loads((output / "pyproject.toml").read_text(encoding="utf-8-sig")).get("project", {})
    if meta.get("name") != "gosanke" or meta.get("version") != version:
        raise UpdateError("invalid")


def stage(store, release):
    raw = _fetch(release["url"], release["size"])
    if len(raw) != release["size"] or hashlib.sha256(raw).hexdigest() != release["digest"]:
        raise UpdateError("integrity")
    slot = release["version"] + "-" + secrets.token_hex(6)
    with tempfile.TemporaryDirectory(dir=store) as temp:
        output = Path(temp) / "package"
        _unpack(raw, output, release["version"])
        output.rename(store / slot)
    return slot


def _path(base, slot):
    if slot == "base":
        return base
    if not isinstance(slot, str) or not SLOT.fullmatch(slot):
        raise UpdateError("invalid")
    target = base / STORE / slot
    if not _plain(target.parent) or not _plain(target):
        raise UpdateError("invalid")
    return target


def _read(base):
    file = base / STORE / "state.json"
    if not _plain(file.parent) or not _plain(file):
        raise UpdateError("invalid")
    state = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    if (not isinstance(state, dict) or type(state.get("auto", False)) is not bool
            or type(state.get("checked", 0)) is not int
            or not isinstance(state.get("status", ""), str)
            or not re.fullmatch("[a-z_]{0,24}", state.get("status", ""))):
        raise UpdateError("invalid")
    if state.get("latest", "") != "":
        _version(state["latest"])
    state.setdefault("active", "base")
    for key in ("active", "previous", "pending"):
        if key in state:
            _path(base, state[key])
    return state


def _write(base, state):
    store = base / STORE
    store.mkdir(exist_ok=True)
    if not _plain(store):
        raise UpdateError("invalid")
    with tempfile.NamedTemporaryFile(dir=store, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        path.replace(store / "state.json")
    finally:
        path.unlink(missing_ok=True)


@contextmanager
def _locked(base):
    lock = NamedMutex(topic_mutex_name(base, "portable-update"))
    try:
        if not lock.acquire(0):
            raise UpdateError("busy")
        yield
    finally:
        lock.close()


def _slot_version(base, slot):
    return _manifest(base) if slot == "base" else SLOT.fullmatch(slot)[1]


def _command(target, cli=None):
    args = [str(target / "runtime/python.exe"), "-I", "-B", "-X", "utf8"]
    if cli is not None:
        return args + [str(target / "gosanke.py"), *cli]
    return args + [str(target / "tools/start_windows.py")]


def _healthy(base, slot):
    try:
        target = _path(base, slot)
        version = _slot_version(base, slot)
        if _manifest(target) != version:
            return False
        if (base / "gosanke.exe").is_file():
            desktop_files = ("gosanke.exe", "desktop/gosanke-window.exe", "desktop/WebView2Loader.dll",
                             "desktop/Microsoft.Web.WebView2.Core.dll", "desktop/Microsoft.Web.WebView2.WinForms.dll")
            if any(not (target / name).is_file() or not (target / name).stat().st_size for name in desktop_files):
                return False
        probe = subprocess.run(_command(target) + ["--probe"], timeout=30, capture_output=True,
                               stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        return (probe.returncode == 0 and b"GOSANKE_START_OK" in probe.stdout
                and f"gosanke {version}  /".encode() in probe.stdout)
    except (OSError, ValueError, UpdateError, subprocess.TimeoutExpired):
        return False


def _switch(base, state):
    pending = state.pop("pending", None)
    if pending:
        if _healthy(base, pending):
            state.update(previous=state["active"], active=pending, status="installed")
        else:
            state.update(status="failed_start", auto=False)
        _write(base, state)
    return state["active"]


def dispatch(base, cli=None, mode=""):
    """Only the original portable launcher selects versions. Never rerun a user's CLI command."""
    if installation(base) != base or not supported(base) or not (base / STORE / "state.json").is_file():
        return None
    try:
        if cli is None and mode in ("", "--desktop"):
            try:
                with _locked(base):
                    slot = _switch(base, _read(base))
            except UpdateError as exc:
                if str(exc) != "busy":
                    raise
                slot = _read(base)["active"]
        else:
            slot = _read(base)["active"]
        if slot == "base":
            return None
        target = _path(base, slot)
        if cli is not None:
            return subprocess.call(_command(target, cli))
        if mode and mode != "--desktop":
            return subprocess.call(_command(target) + [mode])
        args = [mode] if mode else []
        flags = subprocess.CREATE_NO_WINDOW if mode == "--desktop" else 0
        try:
            code = subprocess.call(_command(target) + args, creationflags=flags)
        except OSError:
            code = 1
        if code == 21 and mode == "--desktop":
            return code
        if code == 0 or code in (130, -1073741510, 3221225786):
            return 0
        with _locked(base):
            state = _read(base)
            if state["active"] != slot:
                return code
            fallback = state.pop("previous", "base")
            if fallback != "base" and not _healthy(base, fallback):
                fallback = "base"
            state.pop("pending", None)
            state.update(active=fallback, auto=False, status="failed_start")
            _write(base, state)
        print("新版启动失败，已回退。Previous version restored.", flush=True)
        if fallback != "base":
            return subprocess.call(_command(_path(base, fallback)) + args, creationflags=flags)
    except (OSError, ValueError, UpdateError):
        print("更新目录不可用。Update folder unavailable.", flush=True)
        if cli is not None or mode not in ("", "--desktop"):
            return 1
    return None


class Manager:
    """One update job at a time. The web client never supplies a URL or a filesystem path."""

    def __init__(self, root, enabled):
        self.root = root
        self.base = installation(root)
        self.enabled = bool(enabled and supported(root))
        self.job = threading.Lock()
        self.progress = ""
        self.error = ""

    def status(self):
        info = dict(current=__version__, supported=self.enabled, auto=False)
        if not self.enabled:
            return info
        try:
            state = _read(self.base)
            info.update(auto=state.get("auto") is True, checked=state.get("checked", 0),
                        latest=state.get("latest", ""), status=self.error or self.progress or state.get("status", "idle"),
                        busy=self.job.locked(), stale=_path(self.base, state["active"]) != self.root)
            retry_at = state.get("retry_at")
            if info["status"] == "rate_limit" and type(retry_at) is int and time.time() < retry_at <= time.time() + DAY:
                info["retry_at"] = retry_at
            for attr in ("pending", "previous"):
                if attr in state:
                    info[attr] = _slot_version(self.base, state[attr])
        except (ValueError, OSError, UpdateError):
            info.update(status="storage", supported=False)
        return info

    def request(self, action, expected=""):
        if not self.enabled:
            raise UpdateError("unsupported")
        if not self.job.acquire(blocking=False):
            raise UpdateError("busy")
        self.error = ""
        if action in ("check", "download", "daily"):
            self.progress = "checking"
            try:
                threading.Thread(target=self._run, args=(action, expected), daemon=True).start()
            except RuntimeError:
                self.progress = ""
                self.job.release()
                raise UpdateError("busy") from None
            return
        try:
            with _locked(self.base):
                state = self._current()
                if action in ("enable", "disable"):
                    if action == "enable" and not state.get("auto") and state.get("status") == "available":
                        state["checked"] = 0
                    state["auto"] = action == "enable"
                elif action == "cancel" and "pending" in state:
                    state.pop("pending")
                    state.update(status="cancelled", auto=False)
                elif action == "rollback" and "previous" in state and "pending" not in state:
                    state.update(pending=state["previous"], status="rollback", auto=False)
                else:
                    raise UpdateError("changed")
                _write(self.base, state)
        finally:
            self.job.release()

    def _current(self):
        state = _read(self.base)
        if _path(self.base, state["active"]) != self.root:
            raise UpdateError("changed")
        return state

    def _run(self, action, expected):
        try:
            with _locked(self.base):
                state = self._current()
                if "pending" in state:
                    return
                if action == "download" and (state.get("status") != "available" or state.get("latest") != expected):
                    raise UpdateError("changed")
                now = int(time.time())
                retry_at = state.get("retry_at")
                if (state.get("status") == "rate_limit" and type(retry_at) is int
                        and now < retry_at <= now + DAY):
                    return
                if action == "daily" and (not state.get("auto") or 0 <= now - state.get("checked", 0) < DAY):
                    return
                state.update(checked=now, latest="")
                state.pop("retry_at", None)
                try:
                    release = latest()
                    version = release["version"]
                    state.update(latest=version, status="current")
                    if _version(version) > _version(__version__):
                        state["status"] = "available"
                        if action == "download" and expected != version:
                            raise UpdateError("changed")
                        if action in ("download", "daily"):
                            self.progress = "downloading"
                            (self.base / STORE).mkdir(exist_ok=True)
                            slot = stage(self.base / STORE, release)
                            state.update(pending=slot, status="ready")
                except UpdateError as e:
                    state["status"] = str(e)
                    if e.retry_at:
                        state["retry_at"] = e.retry_at
                except (ValueError, TypeError, KeyError, AttributeError, zipfile.BadZipFile, RuntimeError):
                    state["status"] = "invalid"
                _write(self.base, state)
        except UpdateError as e:
            self.error = str(e)
        except Exception:
            self.error = "storage"
        finally:
            self.progress = ""
            self.job.release()

    def daily(self):
        if self.enabled and self.status()["auto"]:
            try:
                self.request("daily")
            except UpdateError:
                pass
