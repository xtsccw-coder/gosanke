"""Offline release fixtures. No request to GitHub, no real settings and no external model."""
import hashlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from gosanke import __version__, config, updates as u


class ReleaseTransport(unittest.TestCase):
    def test_limit_denied_service_and_missing_asset(self):
        for status, headers, code in [(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1070"}, "rate_limit"),
                                      (429, {"Retry-After": "70"}, "rate_limit"), (403, {}, "denied"),
                                      (503, {}, "service"), (404, {}, "no_package")]:
            with patch.object(urllib.request, "build_opener") as build, patch.object(u.time, "time", return_value=1000):
                build.return_value.open.side_effect = urllib.error.HTTPError(u.API, status, "private", headers, None)
                with self.assertRaises(u.UpdateError) as caught:
                    u._fetch("https://github.com/asset", 2048)
                self.assertEqual(str(caught.exception), code)
                self.assertEqual(caught.exception.retry_at, 1070 if code == "rate_limit" else 0)
        self.assertEqual(u._rate_limit({"Retry-After": "999999999999"}).retry_at, 0)

    def test_missing_public_release_is_distinct_from_network_failure(self):
        with patch.object(urllib.request, "build_opener") as build:
            opener = build.return_value
            opener.open.side_effect = urllib.error.HTTPError(u.API, 404, "missing", {}, None)
            with self.assertRaisesRegex(u.UpdateError, "unpublished"):
                u._fetch(u.API, 5000)
            req = opener.open.call_args.args[0]
            self.assertEqual(req.full_url, u.API)
            self.assertFalse(req.has_header("Authorization"))
            self.assertIsNone(req.data)
            opener.open.side_effect = TimeoutError()
            with self.assertRaisesRegex(u.UpdateError, "offline"):
                u._fetch(u.API, 5000)

    def test_response_size_limit_applies_without_content_length(self):
        with patch.object(urllib.request, "build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.side_effect = [b"ab", b"c", b""]
            with self.assertRaisesRegex(u.UpdateError, "invalid"):
                u._fetch(u.API, 2)


def release(raw=b"archive", version="1.12.0"):
    url = f"https://github.com/{u.REPO}/releases/download/v{version}/{u.ASSET}"
    asset = dict(name=u.ASSET, browser_download_url=url, size=len(raw), state="uploaded",
                 digest="sha256:" + hashlib.sha256(raw).hexdigest())
    return dict(draft=False, prerelease=False, tag_name="v" + version, assets=[asset])


def marker(version):
    return json.dumps(dict(format=1, asset=u.ASSET, version=version))


def package(version="1.12.0", extra=()):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:
        for name in ("runtime/python.exe", "runtime/LICENSE.txt", "tools/start_windows.py", "gosanke/updates.py",
                     "gosanke.py", "gosanke/__init__.py", "config.json", "Start.cmd"):
            z.writestr("gosanke/" + name, "test")
        z.writestr("gosanke/portable.json", marker(version))
        z.writestr("gosanke/pyproject.toml", f'[project]\nname="gosanke"\nversion="{version}"')
        for name in extra:
            z.writestr(name, "unwanted")
    return output.getvalue()


class Updates(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.base / "runtime").mkdir()
        (self.base / "runtime/python.exe").write_bytes(b"fixture")
        (self.base / u.MARKER).write_text(marker(__version__), encoding="utf-8")
        self.store = self.base / u.STORE
        self.manager = u.Manager(self.base, True)
        self.assertTrue(self.manager.enabled)
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("no network")))
        self.raw = package()
        self.meta = release(self.raw)
        self.fetch = self.enterContext(patch.object(u, "_fetch", side_effect=self.fetch_fixture))

    def fetch_fixture(self, url, _limit):
        if url == u.API:
            return json.dumps(self.meta).encode()
        self.assertEqual(url, self.meta["assets"][0]["browser_download_url"])
        return self.raw

    def run_job(self, action="daily", expected=""):
        self.manager.request(action, expected)
        self.assertTrue(self.manager.job.acquire(timeout=5))
        self.manager.job.release()
        return self.manager.status()

    def test_manual_check_respects_reset_and_recovers(self):
        with patch.object(u.time, "time", return_value=1000):
            self.fetch.side_effect = u.UpdateError("rate_limit", retry_at=1070)
            self.assertEqual(self.run_job("check")["retry_at"], 1070)
            self.assertEqual(self.run_job("check")["status"], "rate_limit")
            self.assertEqual(self.fetch.call_count, 1)
        with patch.object(u.time, "time", return_value=1070):
            self.fetch.side_effect = self.fetch_fixture
            self.assertEqual(self.run_job("check")["status"], "available")
            self.assertNotIn("retry_at", self.manager.status())

    def test_opt_in_frequency_and_downgrades(self):
        self.manager.daily()
        self.run_job()
        self.fetch.assert_not_called()
        self.assertFalse(self.store.exists())
        self.manager.request("enable")
        self.meta = release(version="0.0.1")
        self.assertEqual(self.run_job()["status"], "current")
        self.run_job()
        self.assertEqual(self.fetch.call_count, 1)
        with patch.object(u.time, "time", return_value=self.manager.status()["checked"] + u.DAY):
            self.run_job()
        self.assertEqual(self.fetch.call_count, 2)
        self.manager.request("disable")
        self.assertFalse(self.manager.status()["auto"])
        self.assertGreater(u._version("1.10.0"), u._version("1.9.9"))

    def test_download_switch_and_rollback_preserve_data(self):
        for name in ("config.local.json", "config.local.json.teams.json", "other.txt"):
            (self.base / name).write_bytes(b"unchanged")
        self.assertEqual(self.run_job("check")["status"], "available")
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(self.run_job("download", "1.12.0")["pending"], "1.12.0")
        state = u._read(self.base)
        self.assertEqual(state["active"], "base")
        slot = state["pending"]
        target = u._path(self.base, slot)
        self.assertEqual(u.installation(target), self.base)
        with patch.object(config, "_REAL_DEFAULT_CONFIG", target / "config.json"):
            self.assertEqual(config._local_config_paths(target / "config.json")[-1], self.base / "config.local.json")
        with patch.object(u, "_healthy", return_value=True), patch.object(u.subprocess, "call", return_value=0) as call:
            self.assertIsNone(u.dispatch(self.base, ["demo"]))
            call.assert_not_called()
            self.assertEqual(u.dispatch(self.base), 0)
            self.assertEqual(call.call_args.args[0], u._command(target))
            self.assertEqual(u.dispatch(self.base, ["demo"]), 0)
            self.assertEqual(call.call_args.args[0], u._command(target, ["demo"]))
            with patch.object(u, "__version__", "1.12.0"):
                active = u.Manager(target, True)
                self.assertEqual(active.status()["previous"], __version__)
                active.request("rollback")
            self.assertIsNone(u.dispatch(self.base))
        self.assertEqual(u._read(self.base)["active"], "base")
        self.assertTrue(target.is_dir())
        for name in ("config.local.json", "config.local.json.teams.json", "other.txt"):
            self.assertEqual((self.base / name).read_bytes(), b"unchanged")

    def test_cancel_pending_and_keep_auto_off(self):
        self.manager.request("enable")
        self.assertEqual(self.run_job()["status"], "ready")
        self.manager.request("cancel")
        self.assertNotIn("pending", self.manager.status())
        self.assertFalse(self.manager.status()["auto"])
        self.assertIsNone(u.dispatch(self.base))

    def test_invalid_release_metadata_never_downloads(self):
        for field, value in (("draft", True), ("prerelease", True), ("tag_name", "v1.2.3-rc1"),
                             ("tag_name", "v1/../2"), ("assets", [])):
            self.meta = {**release(), field: value}
            with self.assertRaises(u.UpdateError):
                u.latest()
        for field, value in (("digest", ""), ("size", 0), ("size", u.MAX_ZIP + 1),
                             ("browser_download_url", "https://example.invalid/package.zip"), ("state", "new")):
            self.meta = release()
            self.meta["assets"][0][field] = value
            with self.assertRaises(u.UpdateError):
                u.latest()
        self.assertTrue(all(c.args[0] == u.API for c in self.fetch.call_args_list))

    def test_invalid_redirects(self):
        handler = u._Redirect()
        for url in ("http://release-assets.githubusercontent.com/file", "https://example.invalid/file",
                    "https://release-assets.githubusercontent.com@example.invalid/file"):
            with self.assertRaises(u.UpdateError):
                handler.redirect_request(urllib.request.Request("https://github.com/file"), None, 302, "", {}, url)

    def test_corrupt_size_or_bytes_and_changed_release(self):
        self.manager.request("enable")
        self.raw = b"X" + self.raw[1:]
        self.assertEqual(self.run_job()["status"], "integrity")
        self.assertNotIn("pending", self.manager.status())
        self.run_job("check")
        self.meta = release(version="1.12.1")
        self.assertEqual(self.run_job("download", "1.12.0")["status"], "changed")
        self.assertEqual(u._read(self.base)["active"], "base")

    def test_unsafe_or_mismatched_archives(self):
        for path in ("gosanke/../outside", "gosanke/runtime/../other", "gosanke/x:y",
                     "gosanke/START.CMD", "gosanke/config.local.json", "gosanke/aux.txt",
                     "gosanke/.git/index", "other/data", "gosanke/a/../../outside"):
            with self.subTest(path=path), tempfile.TemporaryDirectory(dir=self.base) as d:
                with self.assertRaises(u.UpdateError):
                    u._unpack(package(extra=[path]), Path(d), "1.12.0")
        with self.assertRaises(u.UpdateError):
            u._unpack(package(), self.base / "test", "1.12.1")
        # On Windows ZipFile.writestr normalizes backslashes, so patch both filename records.
        raw = package(extra=["gosanke/a/b"]).replace(b"gosanke/a/b", b"gosanke/a\\b")
        with self.assertRaises(u.UpdateError):
            u._unpack(raw, self.base / "backslash", "1.12.0")
        self.assertFalse((self.base / "outside").exists())

    def test_busy_does_not_launch_second_job(self):
        entered, done = threading.Event(), threading.Event()
        def wait(*args):
            entered.set()
            done.wait(5)
            raise u.UpdateError("offline")
        self.fetch.side_effect = wait
        self.manager.request("check")
        try:
            self.assertTrue(entered.wait(3))
            with self.assertRaisesRegex(u.UpdateError, "busy"):
                self.manager.request("check")
        finally:
            done.set()
        self.assertTrue(self.manager.job.acquire(timeout=5))
        self.manager.job.release()
        self.assertEqual(self.manager.status()["status"], "offline")

    def test_failed_probe_or_new_process_reverts_to_original(self):
        for healthy in (False, True):
            self.manager.request("enable")
            self.run_job("check")
            self.run_job("download", "1.12.0")
            with patch.object(u, "_healthy", return_value=healthy), patch.object(u.subprocess, "call", return_value=1) as call:
                self.assertIsNone(u.dispatch(self.base))
                self.assertEqual(call.call_count, int(healthy))
            state = u._read(self.base)
            self.assertEqual((state["active"], state["auto"], state["status"]), ("base", False, "failed_start"))

    def test_source_and_isolation_and_corrupt_state(self):
        self.assertFalse(u.Manager(self.base, False).enabled)
        (self.base / ".git").mkdir()
        self.assertFalse(u.supported(self.base))
        self.store.mkdir()
        for invalid in ({"active": "../bad"}, {"auto": "yes"}, {"checked": None}, {"pending": "C:bad"}):
            u._write(self.base, invalid)
            self.assertFalse(self.manager.status()["supported"])
        self.fetch.assert_not_called()
