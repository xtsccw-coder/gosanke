"""双击打开御三家观察台（pythonw 运行，没有控制台窗口）。出错时写 ~/.gosanke/observer-error.log。"""
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    try:
        from gosanke.cli import main
        sys.exit(main(["web"]))
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - 没有控制台，只能写日志
        log = Path.home() / ".gosanke" / "observer-error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(1)
