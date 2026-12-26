"""议题目录：state.json（机器状态，原子写）、账本.md（人读时间线，只追加）、运行锁、可选全局索引。"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

from .config import apply_overrides, load_config, snapshot_config
from .winutil import NamedMutex, expand, pid_alive, topic_mutex_name

SUBDIRS = ("发言", "计划", "执行", "审查", "力工", "派活记录")
MODE_TEXT = {"work": "协商加执行", "discuss": "只协商出结论"}
POLICY_TEXT = {"plan": "计划需主人批准", "auto": "全程自主", "strict": "计划和每个任务都要主人批准"}


def now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def stamp() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S")


def safe_name(title: str, limit: int = 30) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", title or "")
    s = re.sub(r"\s+", " ", s).strip()
    return (s[:limit].strip() or "未命名议题")


class TopicLocked(RuntimeError):
    pass


_held = threading.local()  # Windows 允许同一线程重复取得同一个互斥量，议题写操作不允许重入。


class Topic:
    def __init__(self, path: str | os.PathLike, *, include_local: bool | None = None):
        self.dir = Path(path).resolve()
        self.include_local = include_local
        self.state_file = self.dir / "state.json"
        self.ledger_file = self.dir / "账本.md"
        self.brief_file = self.dir / "议题.md"
        self.lock_file = self.dir / ".run.lock"
        self._lock = threading.RLock()
        self._mutex_name = topic_mutex_name(self.dir, "topic")
        self._runner: NamedMutex | None = None

    # ---------- 立项 ----------
    @classmethod
    def create(cls, cfg: dict, *, title: str, project_dir: str, brief_text: str, mode: str, policy: str,
               chair: str, root: str | None = None, overrides: dict | None = None,
               include_local: bool | None = None) -> "Topic":
        # 旧调用者有时把已生效的目录原样重复传入。去掉这些冗余值，不接受改绑。
        changes = {k: v for k, v in (overrides or {}).items()
                   if k not in ("record_root", "index_file") or v != cfg.get(k)}
        cfg = apply_overrides(cfg, changes)
        root_dir = Path(expand(root or cfg["record_root"]))
        root_dir.mkdir(parents=True, exist_ok=True)
        t0 = now()
        d = root_dir / f"{t0.strftime('%Y-%m-%d_%H%M%S')}_{safe_name(title)}"
        n = 1
        while True:
            try:
                d.mkdir()
                break
            except FileExistsError:
                n += 1
                d = root_dir / f"{t0.strftime('%Y-%m-%d_%H%M%S')}_{safe_name(title)}_{n}"
        for sub in SUBDIRS:
            (d / sub).mkdir()
        topic = cls(d, include_local=include_local)
        body = brief_text.strip()
        if not body.startswith("#"):
            body = f"# {title}\n\n{body}"
        topic.brief_file.write_text(body + "\n", encoding="utf-8")
        (d / "config.snapshot.json").write_text(json.dumps(snapshot_config(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
        if overrides:
            (d / "config.json").write_text(json.dumps(overrides, ensure_ascii=False, indent=2), encoding="utf-8")
        state = {
            "version": 1,
            "title": title,
            "created": t0.strftime("%Y-%m-%d %H:%M:%S"),
            "project_dir": str(Path(project_dir).resolve()),
            "mode": mode,
            "policy": policy,
            "chair": chair,
            "finalizer": cfg.get("finalizer", ""),
            "phase": "propose",
            "revision": 0,
            "vote_revisions": 0,
            "plan_version": 0,
            "plan": None,
            "sessions": {},
            "absent": {},
            "results": {},
            "counters": {"total": 0, "members": {}},
            "tasks": {},
            "task_order": [],
            "pending_human": None,
            "human_inputs": [],
            "labor": [],
            "warnings": [],
            "max_calls": int(cfg.get("max_calls", 40)),
        }
        topic.save_state(state)
        topic.ledger_file.write_text(
            f"# {cfg.get('team_name') or 'gosanke 协商组'}：{title}\n\n"
            f"- 创建：{state['created']}\n"
            f"- 模式：{MODE_TEXT.get(mode, mode)}（{mode}） | 策略：{POLICY_TEXT.get(policy, policy)}（{policy}）"
            f" | 主席：{cfg['members'].get(chair, {}).get('display', chair)}\n"
            f"- 项目目录：`{state['project_dir']}`\n"
            f"- 议题原文：[议题.md](议题.md)\n\n"
            f"## 时间线\n",
            encoding="utf-8")
        append_index(cfg, topic, "立项", mode, "进行中", state["project_dir"])
        return topic

    # ---------- 状态 ----------
    def config(self, *, include_local: bool | None = None) -> dict:
        inc = self.include_local if include_local is None else include_local
        return load_config(self.dir, include_local=inc)

    def load_state(self, *, retry: bool = True) -> dict:
        delays = (0.02, 0.05, 0.1, 0.2, 0) if retry else (0,)
        for delay in delays:
            try:
                st = json.loads(self.state_file.read_text(encoding="utf-8"))
                if not isinstance(st, dict):
                    raise ValueError(f"state.json 不是对象：{self.state_file}")
                # 旧版只给可写力工计费。只读命令在内存补算，下一次正常保存才落盘。坏掉的条目不补算。
                labor, counters = st.get("labor"), st.get("counters")
                # 总次数缺失时不补算：从 0 起算会低估已用预算，让调度器在扣次时报错停下。
                if (isinstance(labor, list) and isinstance(counters, dict) and isinstance(counters.get("members"), dict)
                        and type(counters.get("total")) is int):
                    for item in labor:
                        if isinstance(item, dict) and item.get("ran") and not item.get("counted"):
                            key = "labor:" + str(item.get("worker") or "默认")
                            counts = counters["members"]
                            counts[key] = (counts.get(key) if isinstance(counts.get(key), int) else 0) + 1
                            counters["total"] += 1
                            item["counted"] = True
                return st
            except (OSError, json.JSONDecodeError):
                if not delay:
                    raise
                time.sleep(delay)

    def save_state(self, state: dict) -> None:
        with self._lock:
            tmp = self.state_file.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                # Windows 下只读句柄也可能短暂阻止替换，累计最多等待约 2 秒。
                for delay in (0.02, 0.04, 0.08, 0.16, 0.25, 0.35, 0.5, 0.6, 0):
                    try:
                        os.replace(tmp, self.state_file)
                        return
                    except PermissionError:
                        if not delay:
                            raise
                        time.sleep(delay)
            finally:
                tmp.unlink(missing_ok=True)

    # ---------- 账本 ----------
    def note(self, text: str, heading: str | None = None) -> None:
        with self._lock:
            with open(self.ledger_file, "a", encoding="utf-8") as f:
                if heading:
                    f.write(f"\n### [{now().strftime('%m-%d %H:%M')}] {heading}\n\n")
                if text:
                    f.write(text.rstrip() + "\n")

    def rel(self, p: str | os.PathLike) -> str:
        """账本里用的相对链接（尖括号包住，路径里有空格和中文也能点开）。"""
        try:
            r = Path(p).resolve().relative_to(self.dir).as_posix()
        except ValueError:
            r = Path(p).as_posix()
        return f"<{r}>"

    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    # ---------- 运行锁 ----------
    def acquire(self) -> None:
        """运行和主人写操作共用。调用线程持有到 release，PID 文件只供展示。"""
        with self._lock:
            held = vars(_held).setdefault("names", set())
            mutex = NamedMutex(self._mutex_name)
            if self._runner or self._mutex_name in held or not mutex.acquire(0):
                mutex.close()
                raise TopicLocked("这个议题正在运行或处理其他操作，请等它停下后再试。")
            self._runner = mutex
            held.add(self._mutex_name)
            try:
                self.lock_file.write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
            except OSError:
                pass

    def release(self) -> None:
        with self._lock:
            if not self._runner:
                return
            if self._mutex_name not in getattr(_held, "names", ()):
                raise RuntimeError("议题锁必须由取得它的线程释放。")
            try:
                self.lock_file.unlink(missing_ok=True)
            except OSError:
                pass
            finally:
                self._runner.close()
                self._runner = None
                _held.names.remove(self._mutex_name)

    def running_pid(self) -> int:
        return read_running_pid(self.lock_file)


def read_running_pid(lock_file: Path) -> int:
    """只看运行锁，不必为工作台列表中的每个议题初始化互斥量。"""
    try:
        pid = int(json.loads(lock_file.read_text(encoding="utf-8")).get("pid", 0))
        return pid if pid_alive(pid) else 0
    except Exception:  # noqa: BLE001
        return 0


def append_index(cfg: dict, topic: Topic, stage: str, mode: str, status: str, project_dir: str) -> None:
    """若配置了 index_file，在其末尾追加一行议题事件记录。"""
    raw = expand(cfg.get("index_file", "")).strip()
    if not raw:
        return
    index = Path(raw)
    try:
        index.parent.mkdir(parents=True, exist_ok=True)
        if not index.exists():
            index.write_text("# gosanke 议题索引\n\n| 时间 | 任务 | 轮次 | 模式 | 状态 | 工作目录 | 记录 |\n"
                             "|---|---|---|---|---|---|---|\n", encoding="utf-8")
        try:
            link = topic.dir.relative_to(index.parent).as_posix()
        except ValueError:
            link = topic.dir.as_posix()
        title = topic.load_state().get("title", topic.dir.name).replace("|", " ")
        team = " ".join(str(cfg.get("team_name") or "gosanke 协商组").split()).replace("|", " ")
        row = (f"| {now().strftime('%Y-%m-%d %H:%M')} | {team}：{title} | {stage} | {MODE_TEXT.get(mode, mode)} | "
               f"{status} | `{project_dir}` | [打开](<{link}/账本.md>) |\n")
        with open(index, "a", encoding="utf-8") as f:
            f.write(row)
    except OSError:
        pass


def topic_candidates(cfg: dict, *, name: str | None = None) -> list[Path]:
    root = Path(expand(cfg["record_root"]))
    if not root.exists():
        return []
    # 先按实际目录名精确匹配；查单个议题时，不访问其他议题的状态文件。
    return sorted((p for p in root.iterdir() if name is None or p.name == name), key=lambda p: p.name)


def list_topics(cfg: dict, *, name: str | None = None) -> list[Path]:
    return [p for p in topic_candidates(cfg, name=name) if (p / "state.json").exists()]


def resolve_topic(arg: str | None, cfg: dict) -> Topic:
    """参数可以是议题目录路径，也可以是目录名里的一段；不给就取最新的议题。"""
    if arg and Path(arg).is_dir() and (Path(arg) / "state.json").exists():
        return Topic(arg)
    topics = list_topics(cfg)
    if not topics:
        raise SystemExit("还没有任何议题。")
    if not arg or arg in ("last", "最新"):
        return Topic(topics[-1])
    hits = [p for p in topics if arg in p.name]
    if len(hits) == 1:
        return Topic(hits[0])
    if not hits:
        raise SystemExit(f"找不到名字里含“{arg}”的议题。")
    raise SystemExit("有多个议题匹配，请写得更具体：\n" + "\n".join(f"  {p.name}" for p in hits))
