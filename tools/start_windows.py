"""Double-click bootstrap. All checks are local and require only the standard library."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MODULES = """
__init__ __main__ agents cli config demo labor magpie materials orchestrator protocol quickstart registry
reports snapshot topic transports updates vault web_api web_security webui winutil
services/__init__ services/launch services/settings services/teams
""".split()
PROMPTS = """
common critique deliver deliver_stdout execute finalize_discuss finalize_work fix_json fix_json_stdout
header labor_agent_extra labor_read labor_requests labor_text propose review synthesize_discuss synthesize_work system vote
""".split()
REQUIRED = (["gosanke.py", "config.json", "pyproject.toml", "gosanke/config.default.json"]
            + [f"gosanke/{m}.py" for m in MODULES]
            + [f"gosanke/prompts/{p}.md" for p in PROMPTS]
            + [f"gosanke/static/{f}" for f in ("index.html", "app.js", "stage.js", "style.css", "icon.svg", "icon.ico")])


def check_files(root):
    return all((root / name).is_file() and (root / name).stat().st_size for name in REQUIRED)


def check_folder(path):
    """检查最近的现存父目录，不创建或重写用户文件。"""
    parent = next((p for p in (path, *path.parents) if p.exists()), None)
    return parent is not None and parent.is_dir() and os.access(parent, os.W_OK)


def main(mode=""):
    if sys.platform != "win32" or sys.version_info < (3, 12):
        print("需要 Windows 与 Python 3.12+。Windows and Python 3.12+ required.")
        return 2
    if not check_files(ROOT):
        print("缺少必要文件，请完整解压到新目录。Extract the entire ZIP to a new folder.")
        return 2
    sys.path.insert(0, str(ROOT))
    from gosanke import __version__, config, updates, webui, winutil
    desktop = mode == "--desktop"
    if desktop and not os.environ.get("GOSANKE_DESKTOP_ID"):
        return 22
    # Do not switch update slots or load a different copy's settings on a repeat click.
    # The atomic check in webui still covers concurrent cold starts and older launchers.
    if mode in ("", "--desktop") and not (desktop and os.environ.get("GOSANKE_DESKTOP_TEST") == "1"):
        if winutil.signal_window(winutil.WORKBENCH_EVENT):
            print("工作台已在运行，请使用原窗口。Workbench already running. Use the existing window.")
            return 0
    if not os.environ.get("GOSANKE_NO_LOCAL_CONFIG") and mode != "--probe":
        dispatched = updates.dispatch(ROOT, mode=mode)
        if dispatched is not None:
            return dispatched
    from gosanke.winutil import expand
    from gosanke.registry import ModelRegistry

    print(f"gosanke {__version__}  /  Python {sys.version.split()[0]}  /  Windows", flush=True)
    if mode == "--demo":
        from gosanke.demo import run_demo
        print(run_demo())
        return 0
    if desktop and os.environ.get("GOSANKE_DESKTOP_TEST") == "1":
        import tempfile
        with tempfile.TemporaryDirectory(prefix="gosanke-desktop-", ignore_cleanup_errors=True) as folder:
            os.environ["GOSANKE_DESKTOP_TEST_PROFILE"] = str(Path(folder) / "profile")
            cfg = config.load_config(include_local=False)
            cfg.update(record_root=str(Path(folder) / "topics"), runtime_dir=folder, index_file="")
            return webui.serve_desktop(cfg, isolated=True)
    try:
        cfg = config.load_config()
        reg = ModelRegistry.from_config(cfg)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError):
        print("配置无法读取。请检查 config.json、用户目录 .gosanke 和程序目录的 config.local.json。")
        print("Check config.json and both local settings files. No files were overwritten.")
        print("配置未被覆盖。仍可使用 Start.cmd --demo 体验离线演示。")
        return 2
    records = Path(expand(cfg["record_root"])).resolve()
    runtime = Path(expand(cfg.get("runtime_dir") or "~/.gosanke")).resolve()
    if not check_folder(records) or not check_folder(runtime):
        print("记录或运行目录不可用，请检查目录和写入权限。Check access to the records and runtime folders.")
        return 2
    if not os.environ.get("GOSANKE_NO_LOCAL_CONFIG"):
        target = config._local_config_paths(config.DEFAULT_CONFIG)[-1]
        if not check_folder(target.parent) or target.exists() and not os.access(target, os.W_OK):
            print("设置目录可能只读。请把程序解压到个人可写目录。Use a writable folder to save settings.")
    print(f"本地配置已加载。已选大脑 {reg.brain_count} 位，力工 {len(reg.workers)} 位。")
    print("仅检查本地环境，未检查登录或调用模型。Offline checks only. No model calls.")
    if mode in ("--check", "--probe"):
        print("GOSANKE_START_OK", flush=True)
        return 0
    if desktop:
        return webui.serve_desktop(cfg)
    print("正在打开工作台。请保留此窗口。若网页没有自动打开，请复制下方地址到浏览器。")
    print("Keep this window open. If the workbench does not open, copy its local URL into a browser.", flush=True)
    return webui.serve(cfg, launcher=True)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as exc:
        # Avoid dumping credentials, raw config, login details or arbitrary error messages.
        print(f"启动失败 / Startup failed ({type(exc).__name__}).")
        print("请重新完整解压，检查文件夹权限及本机端口。Check extraction, folder permissions and local ports.")
        sys.exit(1)
