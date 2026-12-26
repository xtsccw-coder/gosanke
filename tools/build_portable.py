"""Build standalone Windows x64 and small source ZIPs without copying checkout-specific files."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from .start_windows import REQUIRED
    from .build_desktop import desktop
else:
    from start_windows import REQUIRED
    from build_desktop import desktop

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "3.14.11"
URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
# https://www.python.org/downloads/release/python-31411/ — Windows embeddable package (64-bit)
SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"

FILES = """
Start.cmd gosanke.cmd observer.pyw config.local.example.json
README.md README_EN.md LICENSE THIRD_PARTY_NOTICES.md CHANGELOG.md docs/usage.md docs/design.md docs/roadmap.md claude-skill/SKILL.md
docs/assets/gosanke.svg docs/assets/gosanke-en.svg docs/assets/flow.svg docs/assets/flow-en.svg
docs/assets/topic.png docs/assets/topic-en.png docs/assets/catalog.png docs/assets/catalog-en.png
docs/OPTIMIZATIONS_ZH.md tools/benchmark_workbench.py tools/start_windows.py tools/save-key.ps1
""".split()


def payload(root):
    paths = FILES + REQUIRED
    for name in paths:
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
            raise ValueError(f"Unexpected link: {name}")
        data = path.read_bytes()
        if not data:
            raise ValueError(f"Empty file: {name}")
        if name.endswith((".cmd", ".ps1")):
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        yield name, data


def runtime(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("CPython SHA-256 mismatch. No executable was extracted.")
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        for name in source.namelist():
            raw = source.read(name)
            if name == "python314._pth":
                # The CLI and detached 'python -m gosanke run' both need the application root.
                raw += b"\r\n..\r\n"
            yield "runtime/" + name, raw
    yield "runtime/SOURCE.txt", (
        f"CPython {PYTHON} for Windows x64\n{URL}\nSHA256 {SHA256}\n"
        "The application root was added to python314._pth. See LICENSE.txt for Python license terms.\n"
    ).encode()


def _write(dest, name, data):
    # ZipInfo defaults to 1980-01-01, so the build time does not affect checksums.
    entry = zipfile.ZipInfo("gosanke/" + name)
    entry.create_system = 0
    dest.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)


def build(output, embedded=None, *, sdk_path=None):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8-sig"))["project"]["version"]
    code = (ROOT / "gosanke/__init__.py").read_text(encoding="utf-8-sig")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or f'__version__ = "{version}"' not in code:
        raise ValueError("Version mismatch between pyproject.toml and gosanke/__init__.py")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / output.name
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as dest:
            for name, data in payload(ROOT):
                _write(dest, name, data)
            if embedded is not None:
                marker = dict(format=1, version=version, asset="gosanke-windows-x64.zip")
                _write(dest, "portable.json", json.dumps(marker).encode())
                for name, data in runtime(embedded):
                    _write(dest, name, data)
                for name, data in desktop(ROOT, version, sdk_path):
                    _write(dest, name, data)
        with zipfile.ZipFile(archive) as check:
            if check.testzip():
                raise ValueError("ZIP integrity check failed")
        archive.replace(output)
    line = f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}"
    print(line)
    return line


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--runtime-zip", type=Path, help="Use a previously downloaded official CPython ZIP")
    parser.add_argument("--webview2-sdk", type=Path, help="Use a previously downloaded Microsoft.Web.WebView2 nupkg")
    parser.add_argument("--source-only", action="store_true", help="Build only the small package, without network access")
    args = parser.parse_args()
    checksums = []
    if not args.source_only:
        if args.runtime_zip:
            data = args.runtime_zip.read_bytes()
        else:
            with urllib.request.urlopen(URL, timeout=60) as response:
                data = response.read(32 * 1024 * 1024)
        checksums.append(build(args.output_dir / "gosanke-windows-x64.zip", data, sdk_path=args.webview2_sdk))
    checksums.append(build(args.output_dir / "gosanke-source.zip"))
    (args.output_dir / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
