"""Offline tests for the Windows desktop protocol and packaging."""
import os
import socket
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock, patch

from gosanke import config, magpie, updates, vault, webui
from tools import build_desktop, build_msi


class Desktop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_tray_reports_only_counts_and_new_transitions(self):
        rows = [dict(name="private", title="private title", phase="done", running=False),
                dict(name="other", phase="execute", running=True)]
        state, msg = webui._desktop_status(rows, None)
        self.assertEqual(msg, b"1 0 idle\n")
        rows[1].update(phase="await_human", running=False)
        state, msg = webui._desktop_status(rows, state)
        self.assertEqual(msg, b"0 1 waiting\n")
        self.assertEqual(webui._desktop_status(rows, state)[1], b"0 1 idle\n")
        rows[1]["phase"] = "done"
        self.assertEqual(webui._desktop_status(rows, state)[1], b"0 0 done\n")

    def test_isolated_session_owns_its_loopback_server_and_exits(self):
        home = self.tmp / "desktop"
        home.mkdir()
        exe = home / "gosanke-window.exe"
        exe.touch()
        cfg = config.load_config(include_local=False)
        cfg.update(record_root=str(self.tmp / "records"), runtime_dir=str(self.tmp / "runtime"))
        proc = MagicMock()
        proc.__enter__.return_value = proc
        proc.poll.return_value = None
        proc.wait.return_value = 0
        ports = []

        def launch(args, **kwargs):
            self.assertEqual(args[0], str(exe))
            self.assertEqual(kwargs["stdin"], subprocess.PIPE)
            ports.append(int(args[1]))
            self.assertTrue(webui.ping(ports[0]))
            return proc

        with patch.object(webui, "ROOT", self.tmp), patch.object(webui.subprocess, "Popen", side_effect=launch), \
                patch.object(updates.Manager, "daily", side_effect=AssertionError("auto update")):
            self.assertEqual(webui.serve_desktop(cfg, isolated=True), 0)
        proc.stdin.write.assert_called_once_with(b"0 0 idle\n")
        with socket.socket() as probe:
            probe.settimeout(1)
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", ports[0])), 0)
        self.assertFalse((self.tmp / "records").exists())

    def test_missing_desktop_never_opens_another_browser(self):
        with patch.object(webui, "ROOT", self.tmp), patch.object(webui, "open_window") as browser:
            self.assertEqual(webui.serve_desktop({}, isolated=True), 22)
            browser.assert_not_called()

    def test_updated_desktop_runs_without_a_console(self):
        slot = "1.0.0-123456abcdef"
        updates._write(self.tmp, dict(active="base", pending=slot))
        with patch.object(updates, "supported", return_value=True), \
                patch.object(updates, "_healthy", return_value=True), \
                patch.object(updates.subprocess, "call", return_value=0) as call:
            self.assertEqual(updates.dispatch(self.tmp, mode="--desktop"), 0)
            call.assert_called_once_with(updates._command(self.tmp / updates.STORE / slot) + ["--desktop"],
                                         creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(updates._read(self.tmp)["active"], slot)

    def test_sdk_mismatch_prevents_compilation(self):
        sdk = self.tmp / "broken.nupkg"
        sdk.write_bytes(b"invalid")
        with patch.object(subprocess, "run", side_effect=AssertionError("compiler")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                list(build_desktop.desktop(self.tmp, "0.5.0", sdk))

    def test_native_prompt_dpapi_roundtrip_and_cross_endpoint_rejection(self):
        # Test-only entry point drives the actual dialog in its own process, never the user's windows.
        source = self.tmp / "Harness.cs"
        source.write_text(r'''
using System;
using System.Windows.Forms;
internal class Harness {
  [STAThread] static int Main() {
    Application.EnableVisualStyles();
    var timer = new Timer { Interval = 100 };
    timer.Tick += (s,e) => {
      if (Application.OpenForms.Count == 0) return;
      var f = Application.OpenForms[0];
      timer.Stop();
      f.Opacity = 0;
      foreach (Control c in f.Controls) {
        var text = c as TextBox;
        if (text != null && text.UseSystemPasswordChar) text.Text = "temporary-demo-key";
      }
      ((Button)f.Controls[f.Controls.Count-1]).PerformClick();
    };
    timer.Start();
    return Credential.Run();
  }
}''', encoding="utf8")
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        exe = self.tmp / "Harness.exe"
        subprocess.run([compiler, "/nologo", "/codepage:65001", "/target:winexe", "/reference:System.Security.dll",
                        "/reference:System.Drawing.dll", "/reference:System.Windows.Forms.dll",
                        "/out:" + str(exe), source, config.ROOT / "desktop/Credential.cs"], check=True, timeout=30)
        mc = dict(interface="openai-api", base_url="https://example.invalid/v1", desktop_key="a" * 32)
        with patch.object(Path, "home", return_value=self.tmp):
            blob = vault.prompt(exe, mc, "save")
            self.assertNotIn(b"temporary-demo-key", blob)
            vault.store(mc, None, blob)
            self.assertEqual(magpie.api_key(mc), "temporary-demo-key")
            other = dict(mc, base_url="https://example.invalid/v2")
            with self.assertRaises(vault.VaultError):
                vault._unprotect(blob, vault.binding(other))
            with self.assertRaises(vault.VaultError):
                vault.store(mc, None, blob)
            vault.store(mc, vault.fingerprint(mc), vault.prompt(exe, mc, "remove"))
            self.assertFalse(vault.exists(mc))

    def test_setup_is_per_user_and_preserves_unknown_files(self):
        files = ["gosanke.exe", "desktop/gosanke-window.exe", "runtime/python.exe"]
        data = build_msi.author(files, "0.5.0")
        self.assertEqual(data, build_msi.author(list(reversed(files)), "0.5.0"))
        doc = ET.fromstring(data)
        self.assertEqual(doc.find(".//{*}Package").get("InstallScope"), "perUser")
        self.assertEqual(doc.find(".//{*}Product").get("Name"), "AI 讨论助手 (gosanke)")
        for item in doc.findall(".//{*}Shortcut"):
            self.assertEqual(item.get("Name"), "AI 讨论助手 (gosanke)")
            self.assertIn("AI", item.get("Description"))
        self.assertEqual({n.get("Directory") for n in doc.findall(".//{*}Shortcut")},
                         {"ProgramMenuFolder", "DesktopFolder"})
        self.assertEqual({n.get("Root") for n in doc.findall(".//{*}RegistryValue")}, {"HKCU"})
        self.assertEqual(doc.findall(".//{*}RemoveFile"), [])
        self.assertEqual(doc.findall(".//{*}CustomAction"), [])
