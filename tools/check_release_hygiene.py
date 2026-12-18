"""发布前静态门禁：用通用结构规则扫描拟入库文件，可选加载仓外私有词表，并校验默认配置一致性。"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 仅允许明确的通用文档占位符或系统目录测试样例（构造时不含字面盘符路径，脚本自身无需豁免）
_ALLOWED_DRIVE_PATHS = {
    "\\".join(("d:", "path", "to", "project")),
    "\\".join(("c:", "windows")),
}

_DRIVE_PATH_RX = re.compile(
    r"(?<![A-Za-z0-9_\\])[A-Za-z]:(?:\\{1,2}|/)[^\s\"'`<>|()\[\]{},;：，。；）]+"
)

GENERIC_FORBIDDEN: list[tuple[str, re.Pattern[str]]] = [
    ("本机 .claude 私有子路径", re.compile(
        r"\.claude(?:\\{1,2}|/)(?!skills(?:\\{1,2}|/|$|[\s\"'`<>|()\[\]{},;：，。；）]))[^\s\"'`<>|()\[\]{},;：，。；）]+",
        re.I)),
    ("Windows 用户目录路径", re.compile(r"(?<![A-Za-z0-9_])users(?:\\{1,2}|/)(?!<)[^\s\"'`<>|()\[\]{},;：，。；）]+", re.I)),
]

BINARY_EXTS = {".ico", ".png", ".jpg", ".jpeg", ".gif", ".exe", ".dll", ".whl", ".zip", ".pyc"}
REQUIRED_RELEASE = {"LICENSE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md"}
PRIVATE_FILES = {"config.local.json", ".env", "state.json", "run.log", "audit.jsonl", "brains-proposal.md"}


def _normalize_drive_match(raw: str) -> str:
    return raw.replace("\\\\", "\\").replace("/", "\\").rstrip(".,:;!?").lower()


def list_candidate_files(root: Path = ROOT) -> tuple[list[str], bool]:
    """返回（现存拟入库文件的 POSIX 相对路径列表, config.local.json 是否被跟踪或未忽略）。"""
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "-c", "core.quotepath=off",
             "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            stderr=subprocess.DEVNULL,
        )
        raw_paths = [chunk.decode("utf-8", errors="surrogateescape") for chunk in out.split(b"\0") if chunk]
    except (OSError, subprocess.CalledProcessError):
        raw_paths = [
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
            and p.name != "config.local.json"
        ]
    local_exposed = any(Path(rel).name.lower() == "config.local.json" for rel in raw_paths)
    existing = sorted({rel for rel in raw_paths if (root / rel).is_file()})
    return existing, local_exposed


def load_extra_patterns(path: Path | None) -> list[tuple[str, re.Pattern[str]]]:
    """从仓库外的本机规则文件加载额外正则（每行一条正则，或 `标签::正则`，# 开头为注释）。"""
    if path is None:
        return []
    rules: list[tuple[str, re.Pattern[str]]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "::" in line:
            label, pat = line.split("::", 1)
            label, pat = label.strip() or f"本机词表#{lineno}", pat.strip()
        else:
            label, pat = f"本机词表#{lineno}", line
        if pat:
            rules.append((label, re.compile(pat, re.I)))
    return rules


def check_defaults(cfg: dict) -> list[str]:
    """直接检查发布文件，避免运行时的 v1 兼容视图或自动补值掩盖错误。"""
    errors = []
    interfaces = {"claude": "claude-cli", "codex": "codex-cli", "antigravity": "agy"}
    warnings = ["gemini", "google", "antigravity", "vertex", "^auto/", "^openai/"]
    if not isinstance(cfg, dict):
        return ["默认配置必须是 JSON 对象。"]
    if type(cfg.get("schema_version")) is not int or cfg["schema_version"] != 2 or "members" in cfg:
        errors.append("默认配置必须使用 schema_version=2，不能含 members。")
    if cfg.get("brains") != list(interfaces) or cfg.get("workers") != []:
        errors.append("默认 brains 必须依次为 claude、codex、antigravity，workers 必须为空。")
    labor = cfg.get("labor")
    if (not isinstance(labor, dict) or labor.get("enabled") is not False
            or "workers" in labor or "exclude" in labor):
        errors.append("默认 labor.enabled 必须为 false，不能含旧 workers 或 exclude。")
    risk = cfg.get("risk")
    if not isinstance(risk, dict) or risk.get("block") != [] or risk.get("warn") != warnings:
        errors.append("默认 risk.block 必须为空，risk.warn 必须覆盖 Google 系、^auto/、^openai/ 六条规则。")
    if cfg.get("record_root") != "~/.gosanke/topics" or cfg.get("index_file") != "":
        errors.append("默认 record_root 必须为 ~/.gosanke/topics，index_file 必须为空。")
    models = cfg.get("models")
    if not isinstance(models, dict) or models.keys() != interfaces.keys():
        errors.append("默认 models 必须只登记三家 CLI。")
        return errors
    for mid, interface in interfaces.items():
        model = models[mid]
        if (not isinstance(model, dict) or model.get("interface") != interface
                or model.get("enabled", True) is not True or model.get("model") != ""):
            errors.append(f"默认 models.{mid} 必须启用 {interface} 并留空 model。")
            continue
        if mid == "codex" and (model.get("adapter") != "exec" or model.get("via", "direct") != "direct"):
            errors.append("默认 models.codex 必须用 adapter='exec' 直连。")
    return errors


def check_hygiene(root: Path = ROOT, extra_patterns_file: Path | None = None) -> tuple[list[str], int]:
    errors: list[str] = []
    files, local_exposed = list_candidate_files(root)
    if local_exposed:
        errors.append("config.local.json 被纳入了 Git 跟踪或未被 .gitignore 忽略。")
    for required in sorted(REQUIRED_RELEASE):
        if not (root / required).is_file():
            errors.append(f"缺少发布文件：{required}")

    rules = list(GENERIC_FORBIDDEN)
    if extra_patterns_file is not None:
        if not extra_patterns_file.is_file():
            errors.append(f"指定的仓外词表文件不存在：{extra_patterns_file}")
        else:
            rules.extend(load_extra_patterns(extra_patterns_file))

    for rel in files:
        p = root / rel
        if p.name.casefold() == "config.local.json.teams.json":
            errors.append(f"{rel}: 本机阵容模板不可发布。")
            continue
        name = p.name.casefold()
        if (name in PRIVATE_FILES or name.startswith("config.local.json.")
                or name.startswith(".env.") and name != ".env.example"
                or p.suffix.lower() in {".key", ".pem", ".p12", ".pfx"}
                or any(part.casefold() in {".runtime", ".gosanke-updates"} for part in Path(rel).parts)):
            errors.append(f"{rel}: 本机文件、记录或草稿不可发布。")
            continue
        if p.suffix.lower() in BINARY_EXTS:
            continue
        lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        for lineno, line in enumerate(lines, 1):
            for m in _DRIVE_PATH_RX.finditer(line):
                if _normalize_drive_match(m.group(0)) not in _ALLOWED_DRIVE_PATHS:
                    errors.append(f"{rel}:{lineno}: 命中禁用模式[Windows 绝对盘符路径]")
            for label, rx in rules:
                m = rx.search(line)
                if m:
                    errors.append(f"{rel}:{lineno}: 命中禁用模式[{label}]")

    root_cfg_path = root / "config.json"
    pkg_cfg_path = root / "gosanke" / "config.default.json"
    if not root_cfg_path.is_file() or not pkg_cfg_path.is_file():
        errors.append("缺少 config.json 或 gosanke/config.default.json。")
    else:
        root_cfg = json.loads(root_cfg_path.read_text(encoding="utf-8-sig"))
        pkg_cfg = json.loads(pkg_cfg_path.read_text(encoding="utf-8-sig"))
        if root_cfg != pkg_cfg:
            errors.append("config.json 与 gosanke/config.default.json 内容不一致。")
        errors.extend(check_defaults(root_cfg))

    return errors, len(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="gosanke 发布前静态隐私与配置一致性门禁")
    parser.add_argument("--extra-patterns-file", default=os.environ.get("GOSANKE_HYGIENE_PATTERNS", ""),
                        help="可选：仓库外的本机私有词表文件路径（也可通过环境变量 GOSANKE_HYGIENE_PATTERNS 指定）")
    args = parser.parse_args(argv)
    extra = Path(args.extra_patterns_file).expanduser() if args.extra_patterns_file else None
    errors, count = check_hygiene(ROOT, extra)
    if errors:
        print("发布前静态门禁失败：", file=sys.stderr)
        for err in errors:
            print("  -", err, file=sys.stderr)
        return 1
    print(f"发布前静态门禁通过（检查 {count} 个现存文件，0 违规，默认配置同步一致）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
