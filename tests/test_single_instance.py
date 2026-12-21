"""Exercise the Windows workbench gate without touching a user's live window."""
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

from gosanke import webui, winutil
from tools import start_windows


@unittest.skipUnless(os.name == "nt", "Windows named events")
class SingleInstance(unittest.TestCase):
    def setUp(self):
        self.name = "Local\\gosanke-test-" + uuid.uuid4().hex
        self.enterContext(patch.object(winutil, "WORKBENCH_EVENT", self.name))
        self.enterContext(patch.object(webui, "_say"))

    def test_second_process_signals_once_and_abrupt_exit_releases(self):
        script = """
import os, sys
from gosanke import winutil
winutil.WORKBENCH_EVENT = sys.argv[1]
with winutil.WorkbenchGate() as gate:
    os._exit(10 if gate.first else 11)
"""
        def launch():
            return subprocess.run([sys.executable, "-B", "-c", script, self.name],
                                  cwd=Path(__file__).resolve().parents[1], timeout=15).returncode

        with winutil.WorkbenchGate() as gate:
            self.assertTrue(gate.first)
            self.assertEqual(launch(), 11)
            self.assertTrue(gate.requested())
            self.assertFalse(gate.requested())
        self.assertEqual(launch(), 10)
        self.assertFalse(winutil.signal_window(self.name))
        with winutil.WorkbenchGate() as restarted:
            self.assertTrue(restarted.first)

    def test_all_modes_share_one_gate_even_with_different_ports(self):
        with winutil.WorkbenchGate() as owner, patch.object(webui, "_serve_browser") as browser, \
                patch.object(webui, "_serve_desktop") as desktop:
            for port, mode in enumerate(("none", "window", "browser"), 32101):
                self.assertEqual(webui.serve({}, port, mode), 0)
                self.assertTrue(owner.requested())
            self.assertEqual(webui.serve_desktop({}), 0)
            self.assertTrue(owner.requested())
            browser.assert_not_called()
            desktop.assert_not_called()
            desktop.return_value = 0
            self.assertEqual(webui.serve_desktop({}, isolated=True), 0)
            self.assertFalse(owner.requested())
            desktop.assert_called_once_with({}, isolated=True, gate=None)

    def test_launcher_wakes_before_reading_other_settings_or_switching_versions(self):
        with winutil.WorkbenchGate() as owner, patch.dict(os.environ, {"GOSANKE_DESKTOP_ID": "A"*64}), \
                patch.object(webui.config, "load_config") as config, \
                patch("gosanke.updates.dispatch") as dispatch, patch("builtins.print"), \
                patch.object(sys, "path", list(sys.path)):
            os.environ.pop("GOSANKE_DESKTOP_TEST", None)
            os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
            for mode in ("", "--desktop"):
                self.assertEqual(start_windows.main(mode), 0)
                self.assertTrue(owner.requested())
            dispatch.assert_not_called()
            config.assert_not_called()

    def test_failed_start_releases_gate_and_no_duplicate_legacy_window(self):
        with patch.object(webui, "_serve_desktop", side_effect=OSError):
            with self.assertRaises(OSError):
                webui.serve_desktop({})
        with patch.object(webui, "ping", return_value=True), patch.object(webui, "open_window") as window, \
                patch.object(webui.webbrowser, "open") as browser, patch.object(webui, "ObserverServer") as server:
            for mode in ("window", "browser", "none"):
                self.assertEqual(webui.serve({}, 8770, mode, include_local=False), 0)
            window.assert_not_called()
            browser.assert_not_called()
            server.assert_not_called()
        self.assertFalse(winutil.signal_window(self.name))

    def test_restore_delivered_to_desktop_or_live_app_browser_only(self):
        server = Mock(desktop_event=self.name + "-desktop", server_port=12345)
        with winutil.WorkbenchGate() as owner, patch.object(winutil, "WORKBENCH_EVENT", server.desktop_event), \
                winutil.WorkbenchGate() as desktop, patch.object(winutil, "restore_process_window") as focus:
            server.gate = owner
            self.assertTrue(winutil.signal_window(self.name))
            webui.ObserverServer.service_actions(server)
            self.assertTrue(desktop.requested())
            focus.assert_not_called()
            server.desktop_event = ""
            server.browser_process = Mock(pid=333)
            server.browser_process.poll.side_effect = [None, 0]
            for _ in range(2):
                self.assertTrue(winutil.signal_window(self.name))
                webui.ObserverServer.service_actions(server)
            focus.assert_called_once_with(333)
