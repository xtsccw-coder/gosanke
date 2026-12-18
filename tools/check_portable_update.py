"""Exercise a simulated Release using a real portable ZIP, no GitHub or model traffic."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gosanke import __version__, updates as u  # noqa: E402


def sample(archive):
    major, minor, patch_number = u._version(__version__)
    version = f"{major}.{minor}.{patch_number + 1}"
    target = io.BytesIO()
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as dest:
        for name in src.namelist():
            data = src.read(name)
            if name in ("gosanke/gosanke/__init__.py", "gosanke/portable.json", "gosanke/pyproject.toml"):
                data = data.replace(__version__.encode(), version.encode())
            dest.writestr(name, data)
    raw = target.getvalue()
    url = f"https://github.com/{u.REPO}/releases/download/v{version}/{u.ASSET}"
    asset = dict(name=u.ASSET, size=len(raw), state="uploaded", browser_download_url=url,
                 digest="sha256:" + hashlib.sha256(raw).hexdigest())
    release = dict(draft=False, prerelease=False, tag_name="v" + version, assets=[asset])
    return version, {u.API: json.dumps(release).encode(), url: raw}


def smoke(archive, temp):
    version, responses = sample(archive)
    with zipfile.ZipFile(archive) as src:
        src.extractall(temp)
    root = temp / "gosanke"
    home = temp / "home"
    home.mkdir()
    os.environ.update(USERPROFILE=str(home), HOME=str(home), APPDATA=str(home), LOCALAPPDATA=str(home))
    os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
    local = root / "config.local.json"
    teams = root / "config.local.json.teams.json"
    local.write_bytes(b'{"schema_version":2,"brains":["claude","codex"],"chair":"codex"}')
    teams.write_bytes(b'{"teams":[]}')
    before = [p.read_bytes() for p in (local, teams)]
    manager = u.Manager(root, True)
    assert manager.enabled and not manager.status()["auto"]
    with patch.object(u, "_fetch", side_effect=lambda url, limit: responses[url]):
        manager.request("enable")
        manager.daily()
        assert manager.job.acquire(timeout=30)
        manager.job.release()
    assert manager.status().get("pending") == version, manager.status()
    state = u._read(root)
    slot = state["pending"]
    with u._locked(root):
        assert u._switch(root, state) == slot, state
    target = u._path(root, slot)
    check = subprocess.check_output([os.environ["COMSPEC"], "/d", "/c", "Start.cmd", "--check"],
                                    cwd=root, timeout=30).decode("utf-8")
    assert f"gosanke {version}  /" in check and "大脑 2 位" in check and "GOSANKE_START_OK" in check, check
    assert not (target / "config.local.json").exists()
    result = subprocess.check_output([os.environ["COMSPEC"], "/d", "/c", "gosanke.cmd", "demo"],
                                     cwd=root, timeout=30).decode("utf-8")
    assert "真实模型调用 0 次" in result, result
    with patch.object(u, "__version__", version):
        upgraded = u.Manager(target, True)
        assert upgraded.status()["previous"] == __version__
        upgraded.request("rollback")
    with u._locked(root):
        assert u._switch(root, u._read(root)) == "base"
    assert not manager.status()["auto"]
    (target / "gosanke/prompts/vote.md").write_bytes(b"")
    manager.request("rollback")
    with u._locked(root):
        assert u._switch(root, u._read(root)) == "base"
    assert manager.status()["status"] == "failed_start"
    assert [p.read_bytes() for p in (local, teams)] == before
    print("PORTABLE_UPDATE_OK", __version__, "->", version, "->", __version__, "bad startup rejected")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="gosanke update 测试 ") as folder:
        smoke(Path(sys.argv[1]).resolve(), Path(folder).resolve())
