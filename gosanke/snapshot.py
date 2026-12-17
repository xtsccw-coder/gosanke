"""越界检测：调用前后给项目目录拍快照，比出改了哪些文件。只记录、不回滚。

git 仓库：看 `git status` 涉及的文件（含未跟踪），按内容哈希比较；能看出“改了又改”。
非 git 目录：遍历文件的大小和修改时间，文件太多时只看清单里的文件。
"""
from __future__ import annotations

import fnmatch
from functools import lru_cache
import hashlib
import os
import subprocess
from pathlib import Path

from .winutil import CREATE_NO_WINDOW

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache",
             ".next", ".idea", ".vs", ".gradle", "target", "dist", "build", ".tox", ".cache", ".runtime"}
MAX_FILES = 40000
NOISE_SUFFIXES = (".pyc", ".pyo")


def _noise(rel: str) -> bool:
    parts = rel.replace("\\", "/").split("/")
    return any(x in SKIP_DIRS for x in parts[:-1]) or rel.endswith(NOISE_SUFFIXES)


def _hash(p: Path) -> str:
    try:
        h = hashlib.sha1()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return "missing"


def is_git(project: Path) -> bool:
    try:
        r = subprocess.run(["git", "-C", str(project), "rev-parse", "--is-inside-work-tree"], capture_output=True,
                           timeout=30, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0 and r.stdout.strip() == b"true"
    except (OSError, subprocess.TimeoutExpired):
        return False


def _repo_paths(project: Path) -> tuple[Path, Path]:
    root = subprocess.run(["git", "-C", str(project), "rev-parse", "--show-toplevel"], capture_output=True,
                          timeout=30, check=True, creationflags=CREATE_NO_WINDOW)
    repo = Path(root.stdout.decode("utf-8").rstrip("\r\n")).resolve()
    return repo, project.resolve().relative_to(repo)


def _git_dirty(project: Path) -> list[str]:
    repo, prefix = _repo_paths(project)
    # Windows 磁盘与索引的目录大小写可能不同，不能让 Git 用当前子目录提前过滤。
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", "status", "--porcelain=v1", "-z",
                        "--untracked-files=all"], capture_output=True, timeout=120, check=True,
                       creationflags=CREATE_NO_WINDOW)
    parts = r.stdout.decode("utf-8", "replace").split("\0")
    files, i = [], 0
    while i < len(parts):
        e = parts[i]
        if len(e) < 4:
            i += 1
            continue
        status, path = e[:2], e[3:]
        files.append(path)
        if "R" in status or "C" in status:  # 重命名后面跟着原路径
            i += 1
            if i < len(parts) and parts[i]:
                files.append(parts[i])
        i += 1
    # porcelain 路径相对仓库根，-C 子目录不会改变这一点。
    return [p.relative_to(prefix).as_posix() for p in map(Path, files) if p.is_relative_to(prefix)]


def git_safe_point(project: str | os.PathLike) -> dict | None:
    """只记录 HEAD 和悬空备份。stash create 不入栈，也不包含未跟踪文件。"""
    project = Path(project)
    if not is_git(project):
        return None

    def git(*args: str) -> str:
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True, timeout=120,
                                creationflags=CREATE_NO_WINDOW)
        return result.stdout.decode("ascii").strip() if result.returncode == 0 else ""

    try:
        head = git("rev-parse", "--verify", "HEAD")
        stash = git("stash", "create") if head else ""
        return {"head": head, "stash": stash, "dirty": bool(_git_dirty(project))}
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def take(project: str | os.PathLike, watch: list[str] | None = None, exclude: list[str] | None = None) -> dict:
    project = Path(project)
    excl = [Path(e).resolve() for e in (exclude or [])]

    def excluded(p: Path) -> bool:
        rp = p.resolve()
        return any(rp == e or e in rp.parents for e in excl)

    if not project.exists():
        return {"kind": "none", "files": {}, "truncated": False}
    watched = {}
    for rel in watch or []:
        p = Path(rel)
        if (p.anchor or ".." in p.parts or any(ch in rel for ch in "*?[") or _noise(p.as_posix())
                or excluded(project / p)):
            continue
        if (project / p).is_file():
            watched[p] = p.as_posix()
    if is_git(project):
        files = {}
        paths = dict(watched)
        paths.update({Path(rel): rel for rel in _git_dirty(project)})
        for rel in paths.values():
            p = project / rel
            if not _noise(rel) and not excluded(p):
                files[rel] = _hash(p) if p.is_file() else ("dir" if p.exists() else "missing")
        return {"kind": "git", "files": files, "truncated": False}
    files, truncated = {}, False
    for root, dirs, names in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not excluded(Path(root) / d)]
        for n in names:
            p = Path(root) / n
            if n.endswith(NOISE_SUFFIXES):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            files[p.relative_to(project).as_posix()] = f"{st.st_size}:{st.st_mtime_ns}"
            if len(files) >= MAX_FILES:
                truncated = True
                break
        if truncated:
            break
    if truncated:
        seen = {Path(k) for k in files}
        for path, rel in watched.items():
            if path in seen:
                continue
            try:
                st = (project / rel).stat()
                files[rel] = f"{st.st_size}:{st.st_mtime_ns}"
            except OSError:
                continue
    return {"kind": "walk", "files": files, "truncated": truncated}


def diff(before: dict, after: dict) -> dict:
    b, a = before.get("files", {}), after.get("files", {})
    # 两种快照均按系统路径规则比较，保留报告中的原始拼写。
    old = {Path(k): k for k in b}
    new = {Path(k): k for k in a}
    if before.get("kind") == "git":
        # git 快照只含“脏”文件：从脏变干净、从干净变脏、内容变了，都算改动
        changed = sorted(new.get(k) or old[k] for k in old.keys() | new.keys()
                         if a.get(new.get(k)) != b.get(old.get(k)))
        return {"changed": changed, "added": [], "removed": [], "truncated": False}
    added = sorted(new[k] for k in new.keys() - old.keys())
    removed = sorted(old[k] for k in old.keys() - new.keys())
    changed = sorted(new[k] for k in old.keys() & new.keys() if a[new[k]] != b[old[k]])
    return {"changed": changed, "added": added, "removed": removed,
            "truncated": bool(before.get("truncated") or after.get("truncated"))}


def all_touched(d: dict) -> list[str]:
    return sorted(set(d.get("changed", [])) | set(d.get("added", [])) | set(d.get("removed", [])))


def _matches(path: str, pattern: str) -> bool:
    path = path.replace("\\", "/").casefold()
    pattern = pattern.replace("\\", "/").casefold()
    while pattern.startswith("./"):
        if pattern == "./":
            return True
        pattern = pattern[2:]
    if pattern == ".":
        return True
    directory = pattern.endswith("/")
    pattern = pattern.rstrip("/")
    if not pattern:
        return False
    if not any(c in pattern for c in "*?["):
        return path == pattern or path.startswith(pattern + "/")
    parts, pats = path.split("/"), pattern.split("/")
    if directory:
        # 目录后至少还有一段文件名，不能把 packages/file.txt 当成 packages/*/ 的子文件。
        pats.extend(("**", "*"))

    @lru_cache(None)
    def match(i: int, j: int) -> bool:
        if j == len(pats):
            return i == len(parts)
        if pats[j] == "**":
            return match(i, j + 1) or (i < len(parts) and match(i + 1, j))
        return i < len(parts) and fnmatch.fnmatchcase(parts[i], pats[j]) and match(i + 1, j + 1)

    return match(0, 0)


def outside_scope(touched: list[str], allowed: list[str]) -> list[str]:
    """普通目录包含子目录，* 只匹配一段，** 匹配零段或多段。"""
    return [f for f in touched if not any(_matches(f, p) for p in allowed)]


def git_diff_text(project: str | os.PathLike, files: list[str], limit: int = 200_000) -> str:
    """给审查者看的 diff。只对 git 仓库有效；未跟踪的新文件附上全文（截断）。"""
    project = Path(project)
    if not files or not is_git(project):
        return ""
    repo, prefix = _repo_paths(project)
    base = ["git", "-C", str(repo), "-c", "core.quotepath=off"]
    specs = [":(icase,literal)" + (prefix / rel).as_posix() for rel in files]

    def changes(*args):
        return subprocess.run([*base, "diff", "--no-color", *args, "--", *specs],
                              capture_output=True, timeout=120, creationflags=CREATE_NO_WINDOW)

    r = changes("HEAD")
    # 尚无首次提交时，分别显示暂存区和工作区。
    raw = r.stdout if not r.returncode else changes("--cached").stdout + changes().stdout
    text = raw.decode("utf-8", "replace")
    u = subprocess.run([*base, "ls-files", "--others",
                        "--exclude-standard", "-z", "--", *specs], capture_output=True, timeout=60,
                       creationflags=CREATE_NO_WINDOW)
    for rel in [x for x in u.stdout.decode("utf-8", "replace").split("\0") if x]:
        if not Path(rel).is_relative_to(prefix):
            continue
        p = repo / rel
        rel = Path(rel).relative_to(prefix).as_posix()
        try:
            body = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text += f"\n=== 新文件（未跟踪）：{rel} ===\n{body[:20000]}\n"
    if len(text) > limit:
        text = text[:limit] + f"\n…（diff 太长，已截断到 {limit} 字符，请自己在项目里看）\n"
    return text
