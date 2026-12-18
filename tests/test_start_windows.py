"""Exercise the extracted Windows launcher without using real user settings."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import build_portable, start_windows


class WindowsPackage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.profile = self.tmp / "home"
        self.profile.mkdir()
        self.archive = self.tmp / "source.zip"
        build_portable.build(self.archive)
        target = self.tmp / "试用 包 & 1!"
        with zipfile.ZipFile(self.archive) as archive:
            archive.extractall(target)
        self.root = target / "gosanke"
        self.system = Path(os.environ["SystemRoot"]) / "System32"

    def launch(self, mode="--check", *, python=None, success=True):
        env = os.environ.copy()
        env.pop("GOSANKE_NO_LOCAL_CONFIG", None)
        env.update(USERPROFILE=str(self.profile), HOME=str(self.profile),
                   PATH=os.pathsep.join([str(Path(sys.executable).parent if python is None else python),
                                         str(self.system)]))
        result = subprocess.run([str(self.system / "cmd.exe"), "/d", "/c", "Start.cmd", mode],
                                cwd=self.root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(result.returncode == 0, success, result.stdout)
        return result.stdout

    def test_source_launch_without_install_or_settings(self):
        self.assertIn("GOSANKE_START_OK", self.launch())
        self.assertIn("真实模型调用 0 次", self.launch("--demo"))
        self.assertFalse((self.root / "config.local.json").exists())
        self.assertFalse((self.profile / ".gosanke").exists())

    def test_missing_or_unusable_python(self):
        self.assertIn("Python 3.12 or later", self.launch(python=self.tmp, success=False))
        # A stand-in for an interpreter that rejects the version check.
        shutil.copyfile(self.system / "where.exe", self.tmp / "python.exe")
        self.assertIn("Python 3.12 or later", self.launch(python=self.tmp, success=False))

    def test_partial_extraction(self):
        (self.root / "gosanke/prompts/vote.md").write_bytes(b"")
        self.assertIn("Extract the entire ZIP", self.launch(success=False))
        (self.root / "runtime").mkdir()
        self.assertIn("Extract the entire ZIP", self.launch(success=False))

    def test_invalid_settings_stay_private_and_demo_still_works(self):
        local = self.root / "config.local.json"
        broken = b'{"secret-canary":1,"secret-canary":2}'
        local.write_bytes(broken)
        message = self.launch(success=False)
        self.assertNotIn("secret-canary", message)
        self.assertIn("No files were overwritten", message)
        self.assertIn("真实模型调用 0 次", self.launch("--demo"))
        self.assertEqual(local.read_bytes(), broken)

    def test_package_allowlist_and_reproducibility(self):
        self.assertTrue(start_windows.check_files(self.root))
        for name in ("config.local.json", "config.local.json.teams.json", "docs/brains-proposal.md",
                     "run.log", ".env", "gosanke/private.py", "gosanke/prompts/private.md"):
            (self.root / name).write_bytes(b"private-canary")
        other = self.tmp / "other.zip"
        with patch.object(build_portable, "ROOT", self.root):
            build_portable.build(other)
        self.assertEqual(self.archive.read_bytes(), other.read_bytes())
        with zipfile.ZipFile(other) as archive:
            for name in archive.namelist():
                self.assertTrue(name.startswith("gosanke/"))
                self.assertNotIn("runtime/", name)
                self.assertNotIn(b"private-canary", archive.read(name))
                if name.endswith(".cmd"):
                    self.assertNotIn(b"\n", archive.read(name).replace(b"\r\n", b""))

    def test_bad_runtime_does_not_replace_existing_zip(self):
        original = self.archive.read_bytes()
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            build_portable.build(self.archive, b"not the official interpreter")
        self.assertEqual(self.archive.read_bytes(), original)
