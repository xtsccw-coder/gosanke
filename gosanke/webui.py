"""本地工作台。旧接口只读，受控写操作统一经 web_api。"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, materials, reports, services, web_api, web_security, winutil
from .config import ROOT, per_kind
from .orchestrator import KIND_TEXT, reply_hint
from .protocol import PHASE_INFO, canonical_id
from .registry import ModelRegistry
from .services.settings import public_config
from .topic import Topic, read_running_pid, topic_candidates
from .winutil import expand

APP_ID = "gosanke-observer"
STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"index.html": "text/html", "app.js": "text/javascript",
                "stage.js": "text/javascript", "style.css": "text/css",
                "icon.svg": "image/svg+xml", "icon.ico": "image/x-icon"}
TEXT_SUFFIXES = {".md", ".txt", ".json", ".log"}
MAX_FILE = 1_000_000
DEFAULT_PORT = 8770
LOG_RE = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] (.+?) · (.+?)：(开始|完成|失败|复用已有发言|JSON 不合格)")
START_RE = re.compile(r"(?m)^(?:===== .+ 后台启动 =====|\[[^\]]+\] 开始推进议题：)")
ABSENT_RE = re.compile(r"^\[[^\]]+\] (.+?) 缺席：")
PHASE_BY_NAME = {v["name"]: k for k, v in PHASE_INFO.items()}
PHASE_BY_NAME["执行"] = "execute"
PHASE_BY_NAME["资料"] = "labor"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


def _say(text: str) -> None:
    """pythonw 下没有控制台，print 会失败。"""
    try:
        print(text, flush=True)
    except (AttributeError, OSError, ValueError):
        pass


# ---------- 数据 ----------

def _rel(t: Topic, p) -> str | None:
    if not p or not isinstance(p, str):
        return None
    path = Path(p)
    if not path.is_absolute():
        path = t.dir / path
    try:
        return path.resolve().relative_to(t.dir).as_posix()
    except ValueError:
        return None


def _exists(t: Topic, rel: str | None) -> str | None:
    return rel if rel and (t.dir / rel).is_file() else None


def _raw_and_prompt(t: Topic, r: dict, file_rel: str | None) -> tuple[str | None, str | None]:
    """原始输出和提示词：优先用记录里的路径，其次按本次尝试文件（可写力工）和正式文件推出来。"""
    raw_rel = _exists(t, _rel(t, r.get("raw")))
    cands = []
    if raw_rel and raw_rel.endswith(".raw.txt"):
        cands.append(raw_rel[: -len(".raw.txt")] + ".prompt.md")
    att = _rel(t, r.get("attempt_file"))
    if att and att.endswith(".md"):
        raw_rel = raw_rel or _exists(t, att[:-3] + ".raw.txt")
        cands.append(att[:-3] + ".prompt.md")
    if file_rel and file_rel.endswith(".md"):
        cands.append(file_rel[:-3] + ".prompt.md")
    return raw_rel, next((c for c in cands if _exists(t, c)), None)


def _dicts(seq) -> list[dict]:
    return [x for x in seq if isinstance(x, dict)] if isinstance(seq, list) else []


def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _member_text(value):
    return materials.redact(value) if isinstance(value, str) else ""


def members_of(cfg: dict) -> list[dict]:
    if "models" not in cfg:
        cfg = config.apply_overrides(cfg)
    reg = ModelRegistry.from_config(cfg)
    out = []
    for mid in dict.fromkeys([*cfg["brains"], *cfg["workers"], *reg.models]):
        entry = reg.models[mid]
        c = entry.settings
        roles = [role for role, ids in (("brain", cfg["brains"]), ("worker", cfg["workers"])) if mid in ids]
        name = per_kind(c.get("model"), "deliberate", "")
        out.append(dict(id=mid, display=_member_text(c.get("display")) or mid, enabled=entry.enabled, roles=roles,
                        interface=entry.interface, capabilities=sorted(entry.capabilities), model=name,
                        resolved_model=c.get("resolved_model", "" if name.startswith("pick:") else name),
                        effort=per_kind(c.get("effort"), "deliberate", ""), max_calls=c.get("max_calls"),
                        note=_member_text(c.get("note"))))
    return out


def in_flight(t: Topic, members: list[dict]) -> list[dict]:
    """从 run.log 最近一次推进开始，找出“开始”了还没有“完成/失败”的调用。"""
    try:
        size = (t.dir / "run.log").stat().st_size
        with (t.dir / "run.log").open("rb") as f:
            f.seek(max(0, size - 262_144))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    starts = list(START_RE.finditer(text))  # 只认完整的分隔行，摘要里的同样字样不算
    if starts:
        text = text[starts[-1].start():]
    by_name = {m["display"]: m["id"] for m in members}
    by_name.update({m["id"]: m["id"] for m in members})

    def identify(who):
        stable = re.search(r"\[(?:id=)?([a-zA-Z0-9_:-]+)\]", who)
        if stable and stable[1] in by_name:
            return by_name[stable[1]]
        if who.startswith("力工 "):
            label = who[3:]
            return by_name.get("labor:" + label) or by_name.get(label, "labor:" + label)
        return by_name.get(who, who)

    live: dict[tuple[str, str], dict] = {}

    def item(who: str, phase_name: str, when: str) -> dict:
        member = identify(who)
        return {"member": member, "who": who, "phase": PHASE_BY_NAME.get(phase_name, ""),
                "phase_name": phase_name, "since": when, "fixing": False}

    for line in text.splitlines():
        m = LOG_RE.match(line)
        if not m:
            gone = ABSENT_RE.match(line)  # 缺席的成员不再有进行中的调用
            if gone:
                for key in [k for k in live if k[0] == identify(gone[1])]:
                    live.pop(key)
            continue
        when, who, phase_name, act = m.groups()
        key = (identify(who), phase_name)
        if act == "开始":
            live[key] = item(who, phase_name, when)
        elif act == "JSON 不合格":
            # 从补交现场续跑时没有“开始”行。
            live.setdefault(key, item(who, phase_name, when))["fixing"] = True
        else:
            live.pop(key, None)
    return list(live.values())


def _still_running(flight: list[dict], results: list[dict]) -> list[dict]:
    """补交用尽等情况不写“完成”行；开始之后才记下结果的调用不算进行中（同一秒开始的下一次调用不受影响）。"""
    return [x for x in flight if not any(r["member"] == x["member"] and r["phase"] == x["phase"]
                                         and r["time"] > x["since"] for r in results)]


STAMP_FILES = ("state.json", "run.log", "账本.md", "结论.md", ".run.lock", "议题.md", "config.json", "config.snapshot.json", "计划")


def _file_stamp(st: os.stat_result) -> tuple[int, int, int, int]:
    # 原子替换可能保留原文件的大小和时间；列表、详情都要核对文件身份。
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def topic_stamp(t: Topic, pid: int | None = None) -> str:
    """页面据此判断要不要重新拉数据：展示用到的文件和调度器是否还活着，变了都要算。"""
    parts = []
    for name in STAMP_FILES:
        try:
            parts.append(_file_stamp((t.dir / name).stat()))
        except OSError:
            parts.append(None)
    parts.append(t.running_pid() if pid is None else pid)
    return hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()


def topic_summary(t: Topic, st: dict, pid: int | None = None) -> dict:
    p = _obj(st.get("pending_human"))
    unconfirmed = st.get("phase") == "done" and not reports.final_summary(st)
    return {"unconfirmed": unconfirmed, "name": t.dir.name, "title": str(st.get("title") or t.dir.name), "created": str(st.get("created") or ""),
            "finished": str(st.get("finished") or ""), "phase": str(st.get("phase") or ""),
            "outcome": str(st.get("outcome") or ""), "mode": str(st.get("mode") or ""),
            "running": bool(t.running_pid() if pid is None else pid), "pending": str(p.get("kind") or ""),
            "calls": _obj(st.get("counters")).get("total", 0), "max_calls": st.get("max_calls", 0)}


def _num(v) -> float:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def topic_view(t: Topic) -> dict:
    # 先取 stamp 再读数据：读的途中文件变了，下一次轮询的 stamp 一定对不上，页面会重新拉。
    pid = t.running_pid()  # 一次详情只采样一次，stamp、running、in_flight 用同一个值
    stamp = topic_stamp(t, pid)
    st = t.load_state()
    if not isinstance(st, dict):
        raise ValueError("state.json 不是对象")
    cfg = t.config()
    members = members_of(cfg)
    reg = ModelRegistry.from_config(cfg)
    roster = {row["id"]: row for row in members}
    saved = st.get("roster")
    if isinstance(saved, dict):
        saved = [{"id": k, **v} for k, v in saved.items() if isinstance(v, dict)]
    for row in _dicts(saved):
        mid = row.get("id")
        if isinstance(mid, str) and mid:
            base = roster.setdefault(mid, dict(id=mid, display=mid, roles=[], interface="", capabilities=[],
                                              model="", resolved_model="", effort="", max_calls=None,
                                              enabled=True, note=""))
            for k in base.keys() & row.keys():
                value = row[k]
                if k in ("roles", "capabilities"):
                    if isinstance(value, list) and all(isinstance(v, str) for v in value):
                        base[k] = value
                elif k == "max_calls":
                    if value is None or type(value) is int:
                        base[k] = value
                elif type(value) is type(base[k]):
                    base[k] = _member_text(value) if isinstance(value, str) else value
    members = list(roster.values())
    bad = 0
    results = []
    raw_results = st.get("results")
    for key, r in (raw_results.items() if isinstance(raw_results, dict) else []):
        if not isinstance(r, dict):
            bad += 1
            continue
        file_rel = _exists(t, _rel(t, r.get("file")))
        raw_rel, prompt = _raw_and_prompt(t, r, file_rel)
        m = re.fullmatch(r"execute:(.+):a([0-9]+)", str(key))
        results.append({
            "key": str(key), "member": str(r.get("member") or ""), "phase": str(r.get("phase") or ""),
            "identity": reports.result_identity(cfg, r),
            "ok": bool(r.get("ok")), "time": str(r.get("time") or ""), "elapsed": _num(r.get("elapsed")),
            "summary": str(r.get("summary") or ""), "error": str(r.get("error") or ""),
            "warnings": [str(w) for w in r.get("warnings")] if isinstance(r.get("warnings"), list) else [],
            "usage": _obj(r.get("usage")), "data": r.get("data") if isinstance(r.get("data"), dict) else None,
            "file": file_rel, "raw": raw_rel, "prompt": prompt, "reused": bool(r.get("reused")),
            # 每次执行各自的 diff：返工后，第 1 次的卡片不能打开第 2 次的改动。
            "diff": _exists(t, f"执行/{m[1]}_a{m[2]}_diff.md") if m else None,
        })
    # 时间戳精确到秒。同秒完成时保留调度器写入顺序，避免按字母把收尾排到投票之前。
    results.sort(key=lambda r: r["time"])
    for result in results:
        resolved = result["usage"].get("resolved_model")
        if result["member"] in roster and isinstance(resolved, str) and resolved:
            roster[result["member"]]["resolved_model"] = resolved
    tasks, task_map = [], _obj(st.get("tasks"))
    for tid in st.get("task_order") if isinstance(st.get("task_order"), list) else []:
        task = task_map.get(tid) if isinstance(tid, str) else None
        if not isinstance(task, dict):
            bad += 1
            continue
        task = dict(task)
        for k in ("last_exec_file", "last_diff_file"):
            task[k] = _exists(t, _rel(t, task.get(k)))
        task["reviews"] = [{**rv, "file": _exists(t, _rel(t, rv.get("file")))} for rv in _dicts(task.get("reviews"))]
        tasks.append(task)
    pending = st.get("pending_human")
    if isinstance(pending, dict):
        kind = pending.get("kind") if isinstance(pending.get("kind"), str) else ""
        pending = {**pending, "kind": kind, "kind_text": KIND_TEXT.get(kind, kind), "hint": reply_hint(kind, t.dir.name)}
    else:
        pending = None
    plans = sorted((p.relative_to(t.dir).as_posix() for p in (t.dir / "计划").glob("plan_v*.json")),
                   key=lambda s: int(re.sub(r"\D", "", Path(s).stem) or 0)) if (t.dir / "计划").is_dir() else []
    counters = _obj(st.get("counters"))
    counts = {}
    for mid, value in _obj(counters.get("members")).items():
        key = canonical_id(mid, reg.models, reg.workers) or mid
        counts[key] = counts.get(key, 0) + _num(value)
    try:
        actions = services.actions(t, state=st)
    except (KeyError, TypeError, ValueError):
        actions = {"actions": [], "pending_id": None, "state_revision": None}
    if shutil.which("gosanke"):
        cli_cmd = "gosanke"
    elif (ROOT / "gosanke.cmd").is_file():
        cmd_path = str(ROOT / "gosanke.cmd")
        cli_cmd = f'& "{cmd_path}"' if any(ch.isspace() for ch in cmd_path) else cmd_path
    else:
        cli_cmd = "python -m gosanke"
    return {
        "app": APP_ID, "stamp": stamp, **topic_summary(t, st, pid),
        **actions, "team_name": st.get("team_name") or cfg.get("team_name", ""),
        "brains": st.get("brains", list(reg.brains)), "workers": st.get("workers", list(reg.workers)),
        "roster": members,
        "cli": cli_cmd,
        "policy": str(st.get("policy") or ""), "chair": str(st.get("chair") or ""),
        "project_dir": str(st.get("project_dir") or ""),
        "revision": _num(st.get("revision")), "plan_version": _num(st.get("plan_version")),
        "critique": bool(cfg.get("critique", True)), "labor_enabled": bool(_obj(cfg.get("labor")).get("enabled")),
        "counters": {"total": _num(counters.get("total")), "members": counts},
        "usage": reports.usage(st),
        "conclusion": reports.conclusion(st) if st.get("phase") == "done" else None,
        "performance": reports.performance(st),
        "absent": _obj(st.get("absent")), "members": members, "pending_human": pending,
        "tasks": tasks, "plan": st.get("plan") if isinstance(st.get("plan"), dict) else None, "plans": plans,
        "results": results, "labor": _dicts(st.get("labor")), "warnings": _dicts(st.get("warnings")),
        "human_inputs": _dicts(st.get("human_inputs")), "pid": pid, "bad_records": bad,
        "in_flight": _still_running(in_flight(t, members) if pid else [], results),
        "files": {"brief": _exists(t, "议题.md"), "ledger": _exists(t, "账本.md"), "log": _exists(t, "run.log"),
                  "conclusion": _exists(t, "结论.md")},
    }


def _sensitive_part(part):
    return (part.startswith(".") or materials._SENSITIVE.search(part)
            or re.search(r"(?i)(?:^|[._-])(?:api[_-]?)?keys?(?:[._-]|$)|auth(?:orization)?[._-]|config\.local", part))


def read_text(t: Topic, rel: str, tail: int = 0) -> dict | None:
    if not rel or "\0" in rel or ":" in rel or Path(rel).anchor:
        return None
    p = t.dir
    for part in Path(rel).parts:
        p /= part
        if _sensitive_part(part) or not materials._plain(p):
            return None
    try:
        p = p.resolve(strict=True)
        if any(_sensitive_part(part) for part in p.relative_to(t.dir).parts):
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    if p.suffix.lower() not in TEXT_SUFFIXES or not p.is_file():
        return None
    if p.name.lower() in ("config.snapshot.json", "config.json"):
        if p.name.lower() == "config.json" or p.parent != t.dir:
            return None
        # 快照必须先脱敏再截断，否则 tail 可以绕过 JSON 字段过滤。
        try:
            data = config.read_json(p)
            public = public_config(config._merge_layer({}, data, snapshot=True))
            raw = json.dumps(public, ensure_ascii=False, indent=2).encode()
        except (ValueError, TypeError, KeyError, OSError):
            return None
        limit = min(tail, MAX_FILE) if tail > 0 else MAX_FILE
        data = raw[-limit:] if tail > 0 else raw[:limit]
        return dict(path=p.name, size=len(raw), truncated=len(raw) > limit, from_end=tail > 0,
                    text=data.decode("utf-8", "replace"))
    size = p.stat().st_size
    limit = min(tail, MAX_FILE) if tail > 0 else MAX_FILE
    with p.open("rb") as f:
        if size > limit:
            f.seek(size - limit if tail > 0 else 0)
        data = f.read(limit)
    text = data.decode("utf-8", "replace")
    return {"path": p.relative_to(t.dir).as_posix(), "size": size, "truncated": size > limit,
            "from_end": tail > 0, "text": text}


# ---------- 服务 ----------

class ObserverServer(ThreadingHTTPServer):
    daemon_threads = True
    gate = None
    desktop_event = ""
    browser_process = None

    def service_actions(self):
        # serve_forever polls this even while the main thread waits on the UI.
        if self.gate is None or not self.gate.requested():
            return
        if self.desktop_event:
            winutil.signal_window(self.desktop_event)
        elif self.browser_process is not None and self.browser_process.poll() is None:
            winutil.restore_process_window(self.browser_process.pid)
        else:
            _say(f"工作台已在运行 / Already running: http://127.0.0.1:{self.server_port}/")

    def __init__(self, addr, cfg: dict, *, include_local: bool | None = None, local_path=None):
        if addr[0] != "127.0.0.1":
            raise ValueError("工作台仅允许绑定 127.0.0.1")
        super().__init__(addr, Handler)
        self.cfg = cfg
        self.include_local = include_local
        self.sessions = web_security.Sessions()
        isolated = include_local is False or (include_local is None and os.environ.get("GOSANKE_NO_LOCAL_CONFIG"))
        if local_path is None and not isolated:
            local_path = config._local_config_paths(config.DEFAULT_CONFIG)[-1]
        self.api = web_api.Workbench(self, local_path)
        self.last_hit = time.monotonic()
        self._summaries: dict[str, tuple] = {}

    def topic_list(self) -> list[dict]:
        """缓存未变的议题摘要，运行状态每次单独核对。"""
        summaries = {}
        for p, state in self._topic_entries(newest_first=True):
            name = p.name
            try:
                key = (p, _file_stamp(state))
                hit = self._summaries.get(name)
                if hit and hit[0] == key:
                    summary = dict(hit[1], running=bool(read_running_pid(p / ".run.lock")))
                else:
                    t = Topic(p, include_local=self.include_local)
                    # 列表定期轮询，临时读失败留到下一次，不逐个等待坏记录重试。
                    summary = topic_summary(t, t.load_state(retry=False))
            except Exception:  # noqa: BLE001 - 一个坏议题不能拖垮整个列表
                continue
            summaries[name] = (key, summary)
        self._summaries = summaries
        return [summary for _, summary in summaries.values()]

    def _topic_entries(self, *, name: str | None = None, newest_first: bool = False):
        paths = topic_candidates(self.cfg, name=name)
        for path in reversed(paths) if newest_first else paths:
            if not materials._plain(path):
                continue
            state = materials.plain_stat(path / "state.json")
            if state and stat.S_ISREG(state.st_mode):
                yield path, state

    def topics(self, *, name: str | None = None) -> dict[str, Path]:
        return {p.name: p for p, _ in self._topic_entries(name=name)}

    def find_topic(self, name: str) -> Topic | None:
        p = self.topics(name=name).get(name)
        return Topic(p, include_local=self.include_local) if p else None


class Handler(BaseHTTPRequestHandler):
    server: ObserverServer
    server_version = "gosanke-observer"
    sys_version = ""

    def log_message(self, *args) -> None:  # noqa: D401 - 静默
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/json")) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        if code >= 400 and self.command == "POST" and not getattr(self, "body_read", False):
            # Windows 若带着未收完的请求体直接关闭套接字，可能用 RST 吞掉 403/413。
            # 先结束发送，再有限地排空输入。绝不按不可信的 Content-Length 分配内存。
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(0.1)
                for _ in range(5):
                    if not self.connection.recv(65536):
                        break
            except OSError:
                pass

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json")

    def _host_ok(self) -> bool:
        return web_security.host_ok(self.headers, self.server.server_address[1])

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        self.server.last_hit = time.monotonic()
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
        path = url.path
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if path == "/favicon.ico":
                return self._static("icon.ico")
            if path.startswith("/api/v1/"):
                return web_api.handle(self, path)
            if path == "/api/ping":
                return self._json({"app": APP_ID, "instance": _instance(self.server.cfg, self.server.api.local_path)})
            if path == "/api/topics":
                topics = self.server.topic_list()
                # 摘要已包含实时运行状态；详情中的日志变化不必重传整个侧栏。
                stamp = hashlib.sha256(json.dumps(topics, ensure_ascii=False).encode("utf-8")).hexdigest()
                if q.get("stamp") == stamp:
                    return self._json({"unchanged": True})
                return self._json({"app": APP_ID, "topics": topics, "stamp": stamp})
            t = self.server.find_topic(q.get("name", ""))
            if t is None:
                return self._json({"error": "找不到这个议题"}, 404)
            if path == "/api/topic":
                if q.get("stamp") and q["stamp"] == topic_stamp(t):
                    return self._json({"unchanged": True})
                return self._json(topic_view(t))
            if path == "/api/file":
                try:
                    tail = int(q.get("tail", "0") or 0)
                except ValueError:
                    tail = 0
                doc = read_text(t, q.get("path", ""), tail)
                return self._json(doc) if doc else self._json({"error": "不能读这个文件"}, 404)
            return self._json({"error": "没有这个接口"}, 404)
        except Exception as e:  # 一个坏议题不能拖垮服务，也不回显配置错误。
            message = "state.json 不是对象" if str(e).startswith("state.json 不是对象") else "读取议题失败"
            return self._json({"error": message}, 500)

    do_HEAD = do_GET

    def _refuse(self) -> None:
        self._send(405, b"read-only", "text/plain")

    do_PUT = do_DELETE = do_PATCH = _refuse

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._json({"error": "forbidden"}, 403)
        if not self.path.startswith("/api/v1/") or "?" in self.path or "#" in self.path:
            return self._refuse()
        return web_api.handle(self, self.path)

    def _static(self, name: str) -> None:
        if name not in STATIC_FILES:
            return self._send(404, b"not found", "text/plain")
        data = (STATIC / name).read_bytes()
        if name == "index.html":
            token = self.server.sessions.issue()
            meta = f'<meta name="gosanke-bootstrap" content="{token}">'
            data = data.replace(b"<head>", b"<head>\n" + meta.encode(), 1)
        self._send(200, data, STATIC_FILES[name])


# ---------- 窗口 ----------

def find_browser() -> Path | None:
    """找能开应用模式窗口的浏览器：Windows 自带 Edge 优先。"""
    cands: list[Path] = []
    if os.name == "nt":
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                          Path(base) / "Google/Chrome/Application/chrome.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                  Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    else:
        for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(name)
            if found:
                cands.append(Path(found))
    return next((c for c in cands if c.is_file()), None)


def open_window(url: str, profile: Path) -> subprocess.Popen | None:
    exe = find_browser()
    if not exe:
        webbrowser.open(url)
        return None
    profile.mkdir(parents=True, exist_ok=True)
    args = [str(exe), f"--app={url}", f"--user-data-dir={profile}", "--window-size=1480,940",
            "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
            "--disable-features=Translate,msEdgeSidebarV2,msUndersideButton"]
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _desktop_status(topics, previous):
    """向托盘只发数量和事件类别，不传标题、内容、路径或身份信息。"""
    states = {t["name"]: t["phase"] for t in topics}
    running = sum(bool(t["running"]) for t in topics)
    waiting = sum(phase == "await_human" for phase in states.values())
    changed = {phase for name, phase in states.items()
               if previous is not None and previous.get(name) != phase}
    event = "waiting" if "await_human" in changed else "done" if "done" in changed else "idle"
    return states, f"{running} {waiting} {event}\n".encode("ascii")


def serve_desktop(cfg, *, isolated=False):
    """Hold the same gate as Start.cmd, including while the window is in the tray."""
    if isolated:  # The hidden --self-test must never disturb a real workbench.
        return _serve_desktop(cfg, isolated=True, gate=None)
    with winutil.WorkbenchGate() as gate:
        if not gate.first:
            return 0
        return _serve_desktop(cfg, isolated=False, gate=gate)


def _serve_desktop(cfg, *, isolated, gate):
    exe = ROOT / "desktop/gosanke-window.exe"
    if not exe.is_file():
        return 22
    # A stable origin keeps this copy's language and theme. Never reuse another process's port.
    key = os.environ.get("GOSANKE_DESKTOP_ID", "")
    port = 0 if isolated or not re.fullmatch("[A-F0-9]{64}", key) else 20000 + int(key[:8], 16) % 24000
    try:
        server = ObserverServer(("127.0.0.1", port), cfg, include_local=False if isolated else None)
    except OSError:
        server = ObserverServer(("127.0.0.1", 0), cfg, include_local=False if isolated else None)
    with server as srv:
        srv.gate = gate
        srv.desktop_event = "Local\\gosanke-show-" + key
        if not isolated and srv.api.local_path is not None:
            srv.api.credential_exe = exe
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            if not isolated:
                srv.api.updates.daily()
            with subprocess.Popen([str(exe), str(srv.server_port)], cwd=exe.parent, stdin=subprocess.PIPE,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as window:
                previous = None
                while window.poll() is None:
                    try:
                        previous, message = _desktop_status(srv.topic_list(), previous)
                        window.stdin.write(message)
                        window.stdin.flush()
                    except BrokenPipeError:
                        break
                    except OSError:
                        # A temporarily unavailable records folder must not close the workbench.
                        pass
                    try:
                        return window.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        pass
                return window.wait()
        finally:
            srv.shutdown()


def _instance(cfg, local_path):
    # 兼容旧版工作台的端口探测。不同目录的设置不可混用。
    identity = [ROOT, local_path or "", expand(cfg.get("record_root", ""))]
    return hashlib.sha256(json.dumps([os.path.normcase(str(x)) for x in identity]).encode()).hexdigest()


def ping(port: int, instance: str | None = None) -> bool:
    # 不走系统代理（本机可能开启系统 HTTP 代理），只认本服务的应答；端口上是别的程序一律算否。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/ping", timeout=0.8) as r:
            data = json.loads(r.read(4096).decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    return (isinstance(data, dict) and data.get("app") == APP_ID
            and (instance is None or data.get("instance") == instance))


def serve(cfg: dict, port: int = DEFAULT_PORT, open_mode: str = "window", *,
          include_local: bool | None = None, launcher: bool = False) -> int:
    """open_mode：window=独立窗口（关窗即退出）、browser=默认浏览器、none=只开服务。"""
    with winutil.WorkbenchGate() as gate:
        if not gate.first:
            _say("工作台已在运行，请使用原窗口。Workbench already running. Use the existing window.")
            return 0
        return _serve_browser(cfg, port, open_mode, include_local, launcher, gate)


def _serve_browser(cfg, port, open_mode, include_local, launcher, gate):
    profile = Path(expand(cfg.get("runtime_dir") or "~/.gosanke")) / "observer-window"
    isolated = include_local is False or (include_local is None and os.environ.get("GOSANKE_NO_LOCAL_CONFIG"))
    local_path = None if isolated else config._local_config_paths(config.DEFAULT_CONFIG)[-1]
    if ping(port, _instance(cfg, local_path)):
        _say(f"工作台已在运行：http://127.0.0.1:{port}/")
        return 0
    try:
        srv = ObserverServer(("127.0.0.1", port), cfg, include_local=include_local)
    except OSError:
        srv = ObserverServer(("127.0.0.1", 0), cfg, include_local=include_local)
    srv.gate = gate
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if launcher:
        srv.api.updates.daily()
    _say(f"gosanke 工作台：{url}（Ctrl+C 结束）")
    try:
        if open_mode == "window":
            try:
                proc = srv.browser_process = open_window(url, profile)
            except OSError:
                _say(f"独立窗口无法启动，请在浏览器打开 / Open in a browser: {url}")
                proc = None
                try:
                    webbrowser.open(url)
                except (OSError, webbrowser.Error):
                    pass
            if proc is not None:
                result = proc.wait()
                if result and launcher:
                    _say(f"请在浏览器打开 / Open in a browser: {url}")
                    _idle_exit(srv, IDLE_EXIT)
                    return 0
                if not _after_window(srv, time.monotonic()):
                    return 0
                # 还有页面在访问：浏览器把窗口交给了已在运行的同一配置进程，改为没人访问一段时间再退出。
            _idle_exit(srv, IDLE_EXIT)
        else:
            if open_mode == "browser":
                webbrowser.open(url)
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


HANDOFF_GRACE = 20  # 启动器进程退出后，等交接出去的窗口发来请求的时间（页面每 2 秒轮询一次）
IDLE_EXIT = 180  # 交接后多久没人访问就退出：后台页面会被浏览器降频
WAKE_GRACE = 30  # 发现系统休眠或进程被挂起后，留给页面恢复轮询的时间


def _after_window(srv: ObserverServer, closed: float, clock=time.monotonic, sleep=time.sleep) -> bool:
    """自己启动的浏览器进程退出了：宽限期内有页面来访，说明窗口交给了已在运行的浏览器，返回 True 继续服务。"""
    while clock() - closed < HANDOFF_GRACE:
        if srv.last_hit > closed:
            return True
        sleep(1)
    return srv.last_hit > closed


def _idle_exit(srv: ObserverServer, seconds: int, clock=time.monotonic, wall=time.time, sleep=time.sleep) -> None:
    last_m, last_w = clock(), wall()
    while True:
        sleep(2)
        m, w = clock(), wall()
        if m - last_m > 20 or w - last_w > 20:  # 时钟跳了一大截：刚从休眠或挂起恢复，先给页面一点时间
            srv.last_hit = max(srv.last_hit, m - seconds + WAKE_GRACE)
        last_m, last_w = m, w
        if m - srv.last_hit >= seconds:
            return
