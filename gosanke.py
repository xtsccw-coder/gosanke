"""gosanke 命令行入口：python gosanke.py <命令> ...（或调用同目录的 gosanke.cmd）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    from gosanke import updates
    from gosanke.cli import main

    if not os.environ.get("GOSANKE_NO_LOCAL_CONFIG"):
        code = updates.dispatch(updates.ROOT, sys.argv[1:])
        if code is not None:
            sys.exit(code)
    sys.exit(main())
