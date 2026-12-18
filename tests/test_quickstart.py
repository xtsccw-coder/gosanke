"""新用户从离线体验到双 API 讨论。只用临时配置、预设回复和回环服务。"""
import io
import json
import os
import socket
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from gosanke import cli, config, quickstart, services
from gosanke.registry import ModelRegistry

PAIR = ["--api", "openai-api", "alpha", "--api", "anthropic-api", "beta"]


class QuickStart(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        base = self.project / "config.json"
        base.write_bytes((config.PKG_DIR / "config.default.json").read_bytes())
        self.local = self.project / "config.local.json"
        self.home = self.root / ".gosanke" / "config.local.json"
        self.enterContext(patch.object(config, "DEFAULT_CONFIG", base))
        self.enterContext(patch.object(config, "_REAL_DEFAULT_CONFIG", base))
        self.enterContext(patch.dict(os.environ, USERPROFILE=str(self.root), HOME=str(self.root)))
        os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
        self.enterContext(patch("gosanke.agents.run_process", side_effect=AssertionError("model CLI")))
        self.enterContext(patch("gosanke.magpie.dpapi_secret", side_effect=AssertionError("credential")))
        self.enterContext(patch("gosanke.agents.dpapi_secret", side_effect=AssertionError("credential")))
        self.lookup = socket.getaddrinfo
        self.dns = self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError("network")))

    def command(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as log:
            actual = cli.main(list(args))
        self.assertEqual(actual, code, log.getvalue())
        return log.getvalue()

    def test_demo_is_isolated_even_with_broken_local_settings(self):
        self.local.write_text("invalid", encoding="utf-8")
        with patch("gosanke.magpie.api_key", side_effect=AssertionError("API key")), \
                patch("gosanke.orchestrator.make_members", side_effect=AssertionError("live member")), \
                patch("tempfile.tempdir", str(self.root)):
            text = self.command("demo")
        phases = ["各自出方案", "交叉评审", "主席综合", "表决", "收尾总结"]
        positions = [text.index(phase) for phase in phases]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("7 次模拟调用", text)
        self.assertIn("真实模型调用 0 次", text)
        self.assertEqual(list(self.root.iterdir()), [self.project])
        self.assertEqual(self.local.read_text(encoding="utf-8"), "invalid")
        self.dns.assert_not_called()

    def test_two_api_defaults_doctor_and_no_overwrite(self):
        for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            os.environ.pop(var, None)
        out = self.command("init", *PAIR)
        self.assertIn("预计 7 次", out)
        self.assertIn("可能产生费用", out)
        self.assertIn("OPENAI_API_KEY", out)
        original = self.home.read_bytes()
        self.assertFalse(self.local.exists())
        cfg = config.load_config()
        self.assertEqual(cfg["mode"], "discuss")
        self.assertEqual(cfg["chair"], "brain1")
        self.assertEqual(cfg["chair_fallback"], ["brain2"])
        self.assertFalse(cfg["labor"]["enabled"])
        self.assertEqual(ModelRegistry.from_config(cfg).participants, ("brain1", "brain2"))
        self.assertEqual(cfg["models"]["brain1"]["base_url"], "https://api.openai.com/v1")
        self.assertEqual(cfg["models"]["brain2"]["base_url"], "https://api.anthropic.com")
        self.assertIn("未读取密钥", self.command("doctor", "--offline"))
        self.assertIn("未找到密钥", self.command("doctor", code=1))
        os.environ.update(OPENAI_API_KEY="offline-sentinel", ANTHROPIC_API_KEY="offline-sentinel")
        result = self.command("doctor")
        self.assertIn("未验证密钥有效性", result)
        self.assertNotIn("offline-sentinel", result)
        self.assertIn("--output", self.command("init", *PAIR, code=2))
        self.assertEqual(self.home.read_bytes(), original)
        self.dns.assert_not_called()

    def test_source_local_and_explicit_output(self):
        self.local.write_bytes(b"preserve")
        self.command("init", *PAIR, code=2)
        self.assertFalse(self.home.exists())
        target = self.root / "my team.json"
        self.command("init", *PAIR, "--output", str(target))
        first = target.read_bytes()
        self.command("init", *PAIR, "--worker-api", "openai-api", "other", "--output", str(target), code=2)
        self.assertEqual(target.read_bytes(), first)
        self.assertEqual(self.local.read_bytes(), b"preserve")

    def test_isolated_flag_allows_only_explicit_export(self):
        os.environ["GOSANKE_NO_LOCAL_CONFIG"] = "1"
        self.command("init", *PAIR, code=2)
        self.command("init", *PAIR, "--output", str(self.root / "export.json"))
        self.assertFalse(self.home.exists())

    def test_bad_specs_do_not_create_config_or_echo_values(self):
        for tail in ([], ["--api", "unknown", "b"], ["--api", "openai-api", "b", "missing"],
                     ["--api", "openai-api", "b", "https://example.invalid", "sk-test"],
                     ["--api", "openai-api", "b", "http://example.invalid", "MY_KEY"],
                     ["--api", "openai-api", "b", "https://user:secret@example.invalid", "MY_KEY"],
                     ["--api", "openai-api", "b", "https://example.invalid/v1?key=secret", "MY_KEY"]):
            with self.subTest(tail=tail):
                result = self.command("init", "--api", "openai-api", "a", *tail, code=2)
                self.assertNotIn("sk-test", result)
                self.assertNotIn("secret", result)
                self.assertFalse(self.home.exists())

    def test_arbitrary_rosters_and_preview_estimates(self):
        args = ["init"]
        for role, count in (("--api", 6), ("--worker-api", 5)):
            for i in range(count):
                args.extend([role, "openai-api", f"model-{i}", "https://example.invalid/v1/", "MY_KEY"])
        out = self.command(*args)
        self.assertIn("建议先用", out)
        self.assertIn("文字力工", out)
        cfg = config.load_config()
        reg = ModelRegistry.from_config(cfg)
        self.assertEqual((len(reg.brains), len(reg.workers)), (6, 5))
        self.assertTrue(cfg["labor"]["enabled"])
        for mid in reg.participants:
            self.assertEqual(reg.models[mid].capabilities, {"text"})
            self.assertEqual(cfg["models"][mid]["share_files"], [])
            self.assertEqual(cfg["models"][mid]["base_url"], "https://example.invalid/v1")
        opts = dict(title="preview", project_dir=str(self.project), brief_text="sample")
        for over, expected in (({}, 19), ({"critique": False}, 13), ({"brains": list(reg.brains[:3])}, 10),
                               ({"models": {"brain6": {"max_calls": 0}}}, 16)):
            preview = services.preview_topic(cfg, **opts, overrides=over)
            self.assertEqual(preview["discussion_calls"], expected)
        self.assertEqual(services.preview_topic(cfg, **opts, fast=True)["discussion_calls"], 5)
        self.assertIn("超过", quickstart.team_summary({**cfg, "max_calls": 18}))
        self.dns.assert_not_called()

    def test_new_to_run_over_both_http_protocols(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stage = req["messages"][-1]["content"].splitlines()[0]
                calls.append((self.path, req["model"]))
                data = dict(summary="示例")
                if "各自出方案" in stage:
                    data["approach"] = "方案"
                elif "交叉评审" in stage:
                    data["reviews"] = [{"of": "brain2" if req["model"] == "alpha" else "brain1"}]
                elif "主席综合" in stage:
                    data["conclusion"] = "结论"
                elif "表决" in stage:
                    data.update(vote="agree", checked=["输入"], residual_risk="待验证")
                elif "收尾总结" in stage:
                    data["outcome"] = "success"
                content = json.dumps(data, ensure_ascii=False)
                reply = ({"choices": [{"message": {"content": content}}]} if self.path == "/v1/chat/completions"
                         else {"content": [{"type": "text", "text": content}]})
                raw = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(srv.server_close)
        thread = threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(srv.shutdown)

        def loopback(host, port, *args, **kwargs):
            self.assertEqual((host, port), srv.server_address)
            return self.lookup(host, port, *args, **kwargs)

        self.dns.side_effect = loopback
        os.environ["EXAMPLE_KEY"] = "offline-sentinel"
        url = f"http://127.0.0.1:{srv.server_port}"
        self.command("init", "--api", "openai-api", "alpha", url + "/v1", "EXAMPLE_KEY",
                     "--api", "anthropic-api", "beta", url, "EXAMPLE_KEY")
        self.command("doctor")
        out = self.command("new", "--title", "双接口", "--dir", str(self.project), "--text", "比较两个方案")
        self.assertIn("预计 7 次", out)
        self.assertIn("可能产生费用", out)
        self.assertEqual(calls, [])
        self.command("run", "双接口")
        self.assertCountEqual(calls, [("/v1/chat/completions", "alpha")] * 4 + [("/v1/messages", "beta")] * 3)
        topic, = (self.home.parent / "topics").iterdir()
        state = config.read_json(topic / "state.json")
        self.assertEqual((state["phase"], state["outcome"], state["counters"]["total"]), ("done", "success", 7))
        self.assertEqual(state["absent"], {})
        self.assertIn("gosanke 协商组", (topic / "账本.md").read_text(encoding="utf-8"))
        self.assertTrue((topic / "结论.md").is_file())
        self.assertNotIn("offline-sentinel", self.command("status", "双接口"))
        for path in self.home.parent.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"offline-sentinel", path.read_bytes(), path.name)
