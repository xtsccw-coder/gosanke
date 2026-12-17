"""御三家观察台：本地只读网页服务，配 Edge/Chrome 的应用模式窗口，实时观察议题讨论。

只绑 127.0.0.1、只读、校验 Host 头（防 DNS 重绑定）；文件只能读议题目录里的文本。
不提供任何写操作：批准、回答等仍通过命令行或经纪人 Claude 转达。
"""
from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import MEMBER_IDS, ROOT, load_config, per_kind
from .orchestrator import KIND_TEXT, reply_hint
from .protocol import PHASE_INFO
from .topic import Topic, list_topics
from .winutil import expand

APP_ID = "gosanke-observer"
STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css",
                "icon.svg": "image/svg+xml"}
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


def members_of(cfg: dict) -> list[dict]:
    out = []
    for m in MEMBER_IDS:
        c = _obj(_obj(cfg.get("members")).get(m))
        out.append({"id": m, "display": c.get("display", m), "enabled": bool(c.get("enabled", True)),
                    "model": str(per_kind(c.get("model"), "deliberate") or ""),
                    "effort": str(per_kind(c.get("effort"), "deliberate") or ""), "max_calls": c.get("max_calls")})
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
    live: dict[tuple[str, str], dict] = {}

    def item(who: str, phase_name: str, when: str) -> dict:
        member = by_name.get(who) or ("labor:" + who[3:] if who.startswith("力工 ") else who)
        return {"member": member, "who": who, "phase": PHASE_BY_NAME.get(phase_name, ""),
                "phase_name": phase_name, "since": when, "fixing": False}

    for line in text.splitlines():
        m = LOG_RE.match(line)
        if not m:
            gone = ABSENT_RE.match(line)  # 缺席的成员不再有进行中的调用
            if gone:
                for key in [k for k in live if k[0] == gone[1]]:
                    live.pop(key)
            continue
        when, who, phase_name, act = m.groups()
        key = (who, phase_name)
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


def topic_stamp(t: Topic, pid: int | None = None) -> str:
    """页面据此判断要不要重新拉数据：展示用到的文件和调度器是否还活着，变了都要算。"""
    parts = []
    for name in STAMP_FILES:
        try:
            st = (t.dir / name).stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("-")
    parts.append(str(t.running_pid() if pid is None else pid))
    return "|".join(parts)


def topic_summary(t: Topic, st: dict, pid: int | None = None) -> dict:
    p = _obj(st.get("pending_human"))
    return {"name": t.dir.name, "title": str(st.get("title") or t.dir.name), "created": str(st.get("created") or ""),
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
            "ok": bool(r.get("ok")), "time": str(r.get("time") or ""), "elapsed": _num(r.get("elapsed")),
            "summary": str(r.get("summary") or ""), "error": str(r.get("error") or ""),
            "warnings": [str(w) for w in r.get("warnings")] if isinstance(r.get("warnings"), list) else [],
            "usage": _obj(r.get("usage")), "data": r.get("data") if isinstance(r.get("data"), dict) else None,
            "file": file_rel, "raw": raw_rel, "prompt": prompt, "reused": bool(r.get("reused")),
            # 每次执行各自的 diff：返工后，第 1 次的卡片不能打开第 2 次的改动。
            "diff": _exists(t, f"执行/{m[1]}_a{m[2]}_diff.md") if m else None,
        })
    results.sort(key=lambda r: (r["time"], r["key"]))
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
    if shutil.which("gosanke"):
        cli_cmd = "gosanke"
    elif (ROOT / "gosanke.cmd").is_file():
        cmd_path = str(ROOT / "gosanke.cmd")
        cli_cmd = f'& "{cmd_path}"' if any(ch.isspace() for ch in cmd_path) else cmd_path
    else:
        cli_cmd = "python -m gosanke"
    return {
        "app": APP_ID, "stamp": stamp, **topic_summary(t, st, pid),
        "cli": cli_cmd,
        "policy": str(st.get("policy") or ""), "chair": str(st.get("chair") or ""),
        "project_dir": str(st.get("project_dir") or ""),
        "revision": _num(st.get("revision")), "plan_version": _num(st.get("plan_version")),
        "critique": bool(cfg.get("critique", True)), "labor_enabled": bool(_obj(cfg.get("labor")).get("enabled")),
        "counters": {"total": _num(counters.get("total")), "members": _obj(counters.get("members"))},
        "absent": _obj(st.get("absent")), "members": members, "pending_human": pending,
        "tasks": tasks, "plan": st.get("plan") if isinstance(st.get("plan"), dict) else None, "plans": plans,
        "results": results, "labor": _dicts(st.get("labor")), "warnings": _dicts(st.get("warnings")),
        "human_inputs": _dicts(st.get("human_inputs")), "pid": pid, "bad_records": bad,
        "in_flight": _still_running(in_flight(t, members) if pid else [], results),
        "files": {"brief": _exists(t, "议题.md"), "ledger": _exists(t, "账本.md"), "log": _exists(t, "run.log"),
                  "conclusion": _exists(t, "结论.md")},
    }


def read_text(t: Topic, rel: str, tail: int = 0) -> dict | None:
    if not rel or "\0" in rel or Path(rel).anchor:  # 只收议题目录里的相对路径
        return None
    p = (t.dir / rel).resolve()
    try:
        p.relative_to(t.dir)
    except ValueError:
        return None
    if p.suffix.lower() not in TEXT_SUFFIXES or not p.is_file():
        return None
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

    def __init__(self, addr, cfg: dict, *, include_local: bool | None = None):
        super().__init__(addr, Handler)
        self.cfg = cfg
        self.include_local = include_local
        self.last_hit = time.monotonic()
        self._summaries: dict[str, tuple] = {}

    def topic_list(self) -> list[dict]:
        """议题列表按 state.json 的修改时间和运行状态缓存，没变的议题不重读。坏议题跳过。"""
        out = []
        for name, p in sorted(self.topics().items(), reverse=True):
            t = Topic(p, include_local=self.include_local)
            try:
                s = (p / "state.json").stat()
                pid = t.running_pid()
                key = (s.st_mtime_ns, s.st_size, pid)
            except OSError:
                continue
            hit = self._summaries.get(name)
            if not hit or hit[0] != key:
                try:
                    summary = topic_summary(t, t.load_state(), pid)
                except Exception:  # noqa: BLE001 - 一个坏议题不能拖垮整个列表
                    summary = None
                if summary is None:  # 读失败可能只是暂时的（被占用、正在写），不缓存，下一轮重读
                    self._summaries.pop(name, None)
                    continue
                hit = self._summaries[name] = (key, summary)
            out.append(hit[1])
        return out

    def topics(self) -> dict[str, Path]:
        return {p.name: p for p in list_topics(self.cfg)}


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

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json")

    def _host_ok(self) -> bool:
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").strip().lower()
        return host in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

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
                return self._static("icon.svg")
            if path == "/api/ping":
                return self._json({"app": APP_ID})
            if path == "/api/topics":
                return self._json({"app": APP_ID, "topics": self.server.topic_list()})
            t = self._topic(q.get("name", ""))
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
        except Exception as e:  # noqa: BLE001 - 观察台不能因为一个坏议题崩掉
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    do_HEAD = do_GET

    def _refuse(self) -> None:
        self._send(405, b"read-only", "text/plain")

    do_POST = do_PUT = do_DELETE = do_PATCH = _refuse

    def _topic(self, name: str) -> Topic | None:
        p = self.server.topics().get(name)
        return Topic(p, include_local=self.server.include_local) if p else None

    def _static(self, name: str) -> None:
        if name not in STATIC_FILES:
            return self._send(404, b"not found", "text/plain")
        self._send(200, (STATIC / name).read_bytes(), STATIC_FILES[name])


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


def ping(port: int) -> bool:
    # 不走系统代理（本机可能开启系统 HTTP 代理），只认本服务的应答；端口上是别的程序一律算否。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/ping", timeout=0.8) as r:
            data = json.loads(r.read(4096).decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    return isinstance(data, dict) and data.get("app") == APP_ID


def serve(cfg: dict, port: int = DEFAULT_PORT, open_mode: str = "window", *,
          include_local: bool | None = None) -> int:
    """open_mode：window=独立窗口（关窗即退出）、browser=默认浏览器、none=只开服务。"""
    profile = Path(expand(cfg.get("runtime_dir") or "~/.gosanke")) / "observer-window"
    if open_mode != "none" and ping(port):
        url = f"http://127.0.0.1:{port}/"
        if open_mode == "window":
            open_window(url, profile)
        else:
            webbrowser.open(url)
        _say(f"观察台已在运行：{url}")
        return 0
    try:
        srv = ObserverServer(("127.0.0.1", port), cfg, include_local=include_local)
    except OSError:
        srv = ObserverServer(("127.0.0.1", 0), cfg, include_local=include_local)
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _say(f"御三家观察台：{url}（只读；Ctrl+C 结束）")
    try:
        if open_mode == "window":
            proc = open_window(url, profile)
            if proc is not None:
                proc.wait()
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
