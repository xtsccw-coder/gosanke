"""CLI 与工作台的唯一后台启动入口。启动锁覆盖检查、派生和接管确认。

start_topic 返回 LaunchResult。code 0 已接管/完结，3 等待人工，5 忙，1 失败或尚未确认。
未确认时保留 PID，重试先查询原进程。调用方负责请求去重，不应自行派生进程。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import ROOT
from ..orchestrator import KIND_TEXT, reply_hint
from ..topic import Topic, TopicLocked, stamp
from ..winutil import NamedMutex, pid_alive, start_detached, topic_mutex_name


@dataclass(frozen=True)
class LaunchResult:
    code: int
    status: str
    message: str
    pid: int = 0


def _exited(topic, log, offset):
    st = topic.load_state()
    if st["phase"] == "await_human":
        p = st.get("pending_human") or {}
        kind = p.get("kind", "")
        lines = [f"等待主人：{KIND_TEXT.get(kind, kind)}", p.get("text", ""),
                 *(p.get("options") or []), reply_hint(kind, topic.dir.name)]
        return LaunchResult(3, "await_human", "\n".join(lines))
    if st["phase"] == "done":
        return LaunchResult(0, "done", f"议题已完结。结论：{topic.path('结论.md')}")
    try:
        with log.open("rb") as f:
            f.seek(max(offset, log.stat().st_size - 4096))
            tail = f.read().decode("utf-8", "replace").strip().splitlines()[-8:]
    except OSError as e:
        tail = [f"日志暂时无法读取：{e}"]
    return LaunchResult(1, "failed", "后台启动失败，子进程已退出。\n" + ("\n".join(tail) or f"没有新的日志，请查看 {log}"))


def start_topic(topic: Topic, *, timeout=3, spawn=start_detached, alive=pid_alive) -> LaunchResult:
    lock = NamedMutex(topic_mutex_name(topic.dir, "launch"))
    try:
        if not lock.acquire(0):
            return LaunchResult(5, "busy", "议题正在启动，请稍后查看进度。")
        return _start_locked(topic, timeout, spawn, alive)
    except TopicLocked as e:
        return LaunchResult(5, "busy", str(e))
    except (OSError, ValueError) as e:
        return LaunchResult(1, "failed", f"后台启动失败：{e}")
    finally:
        lock.close()


def _write_marker(marker, pid):
    # 同目录临时文件关闭后再替换，确保其他进程只会读到完整 PID。
    tmp = tempfile.NamedTemporaryFile(dir=marker.parent, prefix=marker.name + ".", delete=False)
    try:
        with tmp:
            tmp.write(str(pid).encode("ascii"))
        os.replace(tmp.name, marker)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _start_locked(t, timeout, spawn, alive):
    marker = t.path(".launch.pid")
    try:
        previous = int(marker.read_text(encoding="ascii"))
    except (OSError, ValueError):
        previous = 0
    if 0 < previous <= 0xFFFFFFFF and alive(previous):
        if t.running_pid() == previous:
            marker.unlink(missing_ok=True)
            return LaunchResult(5, "busy", "议题已在运行。", previous)
        return LaunchResult(5, "unconfirmed", "启动状态尚未确认，请查询原进程。", previous)
    marker.unlink(missing_ok=True)
    t.acquire()
    try:
        st = t.load_state()
    finally:
        t.release()
    phase = st["phase"]
    if phase in ("done", "cancelled"):
        return LaunchResult(0, phase, "议题已经完结或取消，不用再跑。")
    if phase == "await_human":
        return LaunchResult(3, phase, "议题在等主人回复，先用 approve / answer / reject / skip 回复。")
    log = t.path("run.log")
    with log.open("a", encoding="utf-8") as f:
        f.write(f"\n===== {stamp()} 后台启动 =====\n")
    offset = log.stat().st_size
    cwd = str(ROOT) if (ROOT / "gosanke" / "__init__.py").is_file() else str(t.dir)
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "gosanke", "run", str(t.dir)]
    if t.include_local is False:
        cmd.append("--no-local-config")
    pid, detached = spawn(cmd, cwd=cwd, log_path=log)
    _write_marker(marker, pid)
    deadline = time.monotonic() + timeout
    while True:
        running = alive(pid)
        if running and t.running_pid() == pid:
            running = alive(pid)
            if running:
                marker.unlink(missing_ok=True)
                note = "已脱离作业对象" if detached else "⚠ 未能脱离作业对象，宿主重启可能结束它"
                return LaunchResult(0, "running", f"已在后台启动（PID {pid}），{note}\n日志：{log}\n账本：{t.ledger_file}", pid)
        if not running:
            marker.unlink(missing_ok=True)
            return _exited(t, log, offset)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return LaunchResult(1, "unconfirmed", f"启动状态尚未确认，请用 status 查看进度。日志：{log}", pid)
        time.sleep(min(0.1, remaining))
