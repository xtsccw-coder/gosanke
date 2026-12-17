"""御三家协商命令行入口：python gosanke.py <命令> ...（或双击/调用同目录的 gosanke.cmd）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gosanke.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
