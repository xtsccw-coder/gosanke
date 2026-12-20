"""Windows 相关的小工具：带超时的子进程（超时杀整棵进程树）、脱离作业启动、DPAPI 解密、端口探测。"""
from __future__ import annotations

import ctypes
import hashlib
import os
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
STILL_ACTIVE = 259


def expand(p: str | os.PathLike | None) -> str:
    """展开 ~ 和 %VAR%。空值原样返回。"""
    if not p:
        return ""
    return os.path.expandvars(os.path.expanduser(str(p)))


def codex_store_paths() -> list[str]:
    """Query registered packages for this user, without launching a shell or Codex."""
    if os.name != "nt":
        return []
    try:
        kernel = ctypes.WinDLL("kernel32")
        uint, text = ctypes.c_uint32, ctypes.c_wchar_p
        p_uint = ctypes.POINTER(uint)
        packages = kernel.GetPackagesByPackageFamily
        packages.argtypes = [text, p_uint, ctypes.POINTER(text), p_uint, text]
        packages.restype = ctypes.c_long
        location = kernel.GetPackagePathByFullName
        location.argtypes = [text, p_uint, text]
        location.restype = ctypes.c_long
        family = "OpenAI.Codex_2p2nqsd0c76g0"
        insufficient = 122  # ERROR_INSUFFICIENT_BUFFER, expected for the size queries
        count, size = uint(), uint()
        if packages(family, ctypes.byref(count), None, ctypes.byref(size), None) != insufficient:
            return []
        if not 0 < count.value <= 256 or not 0 < size.value <= 65536:
            return []
        names = (text * count.value)()
        buffer = ctypes.create_unicode_buffer(size.value)
        if packages(family, ctypes.byref(count), names, ctypes.byref(size), buffer):
            return []
        candidates = []
        for name in names:
            fields = (name or "").split("_")
            if len(fields) != 5 or fields[0] != "OpenAI.Codex" or fields[3] or not fields[1].replace(".", "").isdigit():
                continue
            length = uint()
            if location(name, ctypes.byref(length), None) != insufficient or not 0 < length.value <= 32768:
                continue
            folder = ctypes.create_unicode_buffer(length.value)
            if not location(name, ctypes.byref(length), folder) and os.path.isabs(folder.value):
                path = os.path.join(folder.value, "app", "resources", "codex.exe")
                candidates.append((tuple(map(int, fields[1].split("."))), path))
        return [path for _, path in sorted(candidates, reverse=True)]
    except (AttributeError, OSError, ValueError):
        return []


def usable_script(path) -> bool:
    script = expand(path).strip()
    return bool(script and os.path.isfile(script) and os.access(script, os.R_OK))


def decode(b: bytes | None) -> str:
    if not b:
        return ""
    # PowerShell 5.1 的个别错误行使用系统代码页，不能影响其余 UTF-8 行。
    lines = []
    for line in b.splitlines(keepends=True):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(line.decode("gbk", errors="replace"))
    return "".join(lines)


@dataclass
class ProcResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    elapsed: float


def kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                   creationflags=CREATE_NO_WINDOW)


def run_process(cmd: list[str], *, cwd: str | None = None, env: dict | None = None,
                input_text: str | None = None, timeout: float | None = None) -> ProcResult:
    """运行子进程，stdin 以 UTF-8 字节写入，stdout/stderr 按 UTF-8 解码；超时就杀整棵进程树。"""
    start = time.monotonic()
    p = subprocess.Popen(cmd, cwd=cwd, env=env,
                         stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=CREATE_NO_WINDOW)
    data = input_text.encode("utf-8") if input_text is not None else None
    timed_out = False
    try:
        out, err = p.communicate(input=data, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(p.pid)
        try:
            out, err = p.communicate(timeout=30)
        except Exception:  # noqa: BLE001 孙进程还占着管道时宁可丢掉输出
            out, err = b"", b""
    return ProcResult(-1 if timed_out else p.returncode, decode(out), decode(err), timed_out,
                      time.monotonic() - start)


def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def topic_mutex_name(path: Path, purpose: str) -> str:
    canonical = os.path.normcase(str(path.resolve()))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"Local\\gosanke-{purpose}-{digest}"


class NamedMutex:
    """跨进程命名互斥量。持有它的进程崩溃时系统会自动释放（WAIT_ABANDONED 也算拿到）。只能在同一个线程里 acquire/release。"""

    def __init__(self, name: str):
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.WaitForSingleObject.restype = ctypes.c_ulong
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.k32 = k32
        self.h = k32.CreateMutexW(None, False, name)
        if not self.h:
            raise OSError(f"创建互斥量失败：{name}")
        self.held = False

    def acquire(self, timeout_sec: float) -> bool:
        r = self.k32.WaitForSingleObject(self.h, int(max(0, timeout_sec) * 1000))
        self.held = r in (0, 0x80)  # WAIT_OBJECT_0 / WAIT_ABANDONED
        return self.held

    def release(self) -> None:
        if self.held:
            self.k32.ReleaseMutex(self.h)
            self.held = False

    def close(self) -> None:
        self.release()
        if self.h:
            self.k32.CloseHandle(self.h)
            self.h = None


def authenticode(path: str) -> tuple[str, str]:
    """返回（签名状态, 签名者）。Valid 才算有效签名。"""
    ps = ("$ErrorActionPreference = 'Stop'; "
          "$s = Microsoft.PowerShell.Security\\Get-AuthenticodeSignature -LiteralPath $env:GOSANKE_FILE; "
          "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
          "Write-Output (\"{0}|{1}\" -f $s.Status, $s.SignerCertificate.Subject)")
    try:
        # Do not load incompatible PowerShell 7 modules into Windows PowerShell 5.1.
        home = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0"
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        env.update(PSModulePath=str(home / "Modules"), GOSANKE_FILE=path)
        r = subprocess.run([str(home / "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, timeout=60, creationflags=CREATE_NO_WINDOW, env=env)
        status, sep, subject = decode(r.stdout).strip().partition("|")
        if r.returncode or not sep or not status.strip() or (status.strip() == "Valid" and not subject.strip()):
            return "Error", "Windows PowerShell 未返回可用的验签结果"
        return status.strip(), subject.strip()
    except (OSError, subprocess.SubprocessError):
        return "Error", "Windows PowerShell 无法运行或验签超时"


def start_detached(cmd: list[str], cwd: str, log_path: Path) -> tuple[int, bool]:
    """后台启动，尽量脱离当前作业对象（Claude 应用重启时作业里的进程会被整树清掉）。

    返回（PID, 是否脱离成功）。作业不允许脱离时退回普通后台启动。
    """
    log = open(log_path, "ab")
    base = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=base | CREATE_BREAKAWAY_FROM_JOB, close_fds=True)
        return p.pid, True
    except OSError:
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=base, close_fds=True)
        return p.pid, False
    finally:
        log.close()


def dpapi_secret(path: str | os.PathLike) -> str:
    """解开 PowerShell Export-Clixml 存的 SecureString（DPAPI，只有本机本用户能解）。只返回给调用方，不打印。"""
    path = expand(path)
    if not path or not os.path.exists(path):
        return ""
    ps = ("$s = Import-Clixml -LiteralPath $env:GOSANKE_SECRET_FILE; "
          "[System.Net.NetworkCredential]::new('', $s).Password")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, timeout=30, creationflags=CREATE_NO_WINDOW,
                           env=dict(os.environ, GOSANKE_SECRET_FILE=path))
        return decode(r.stdout).strip()
    except Exception:  # noqa: BLE001
        return ""


def port_open(url: str, timeout: float = 1.5) -> bool:
    try:
        u = urlparse(url)
        host = u.hostname or "127.0.0.1"
        port = u.port or (443 if u.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def open_shortcut(path: str) -> bool:
    """用 explorer 打开快捷方式（拉起的程序不在当前作业里）。"""
    path = expand(path)
    if not path or not os.path.exists(path):
        return False
    subprocess.Popen(["explorer.exe", path], creationflags=CREATE_NO_WINDOW)
    return True
