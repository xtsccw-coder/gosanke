"""第 3 步。代理只连临时回环桩，所有外部程序和凭据读取都由替身接管。"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import socket
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import call, patch

from gosanke import cli, config, magpie, services
from gosanke.agents import CallResult, CallSpec, ClaudeCodeGatewayRunner, MagpieMember, Member, make_members
from gosanke.labor import LaborPool
from gosanke.orchestrator import BudgetExceeded, Orchestrator
from gosanke.protocol import render
from gosanke.winutil import ProcResult

RULES = ["gemini", "google", "antigravity", "vertex", "^auto/", "^openai/"]
RISKY = ["gemini-2.5", "auto/router", "openai/gpt-5"]
SECRET = "offline-secret-sentinel"
GOOD = '正文\n\n```json\n{"summary":"完成","approach":"核对","verdict":"pass"}\n```'


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value):
        raw = json.dumps(value).encode()
        self.send_response(self.server.status)
        if self.server.status == 302:
            self.send_header("Location", "https://external.invalid/" + SECRET)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.gets.append((self.path, self.headers.get("x-api-key")))
        names = self.server.models
        self.server.models = self.server.next_models or names
        self.reply({"data": [{"id": name} for name in names], "error": SECRET})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.posts.append((self.path, self.headers.get("x-api-key"), body))
        text = self.server.answers.pop(0) if self.server.answers else GOOD
        if self.path == "/v1/chat/completions":
            self.server.auth.append(self.headers.get("Authorization"))
            self.reply({"choices": [{"message": {"content": text}}]})
            return
        self.reply({"content": [{"type": "text", "text": text}], "error": SECRET})


class Offline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        # 默认安装路径也放在临时主目录，找不到 claude 的用例不能探测宿主文件。
        home = patch.dict(os.environ, USERPROFILE=str(self.root), HOME=str(self.root))
        home.start()
        self.addCleanup(home.stop)
        self.project = self.root / "project"
        self.project.mkdir()
        self.cfg_file = self.root / "config.json"
        self.args = dict(title="网关离线验证", project_dir=str(self.project), brief_text="核对交付")
        srv = self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        srv.status = 200
        srv.models = ["deepseek-v3", "qwen-coder", *RISKY]
        srv.next_models = None
        srv.gets, srv.posts, srv.answers, srv.auth = [], [], [], []
        thread = threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"
        self.mc = dict(interface="magpie", base_url=self.url, model="deepseek-v3", adapter="builtin", access="agent")
        self.spec = CallSpec("propose:mp", "propose", "deliberate", "只读", self.root / "prompt.md",
                             self.root / "output.md", str(self.project), [str(self.root)], "测试", None,
                             self.root, "try", self.root)
        self.outputs = []
        self.exe = str(self.root / "stub.exe")
        self.run = self.mock("gosanke.agents.run_process", side_effect=self.proc)
        self.script = self.mock("gosanke.labor.run_process", side_effect=AssertionError("启动了真实脚本"))
        self.which = self.mock("gosanke.agents.shutil.which", return_value=self.exe)
        self.oauth = self.mock("gosanke.agents.dpapi_secret", side_effect=AssertionError("读取宿主登录态"))
        self.secret = self.mock("gosanke.magpie.dpapi_secret", side_effect=AssertionError("访问本机凭据"))
        self.mock("gosanke.config.DEFAULT_CONFIG", new=self.cfg_file)
        self.mock("gosanke.snapshot.is_git", return_value=False)
        self.mock("gosanke.agents.ClaudeMember.env", side_effect=AssertionError("复用了宿主环境"))
        lookup = socket.getaddrinfo

        def local_only(host, port, *args, **kw):
            self.assertEqual((host, port), ("127.0.0.1", srv.server_port))
            return lookup(host, port, *args, **kw)

        self.mock("socket.getaddrinfo", side_effect=local_only)

    def mock(self, target, **kwargs):
        p = patch(target, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def proc(self, cmd, **kwargs):
        self.assertEqual(cmd[0], self.exe)
        if cmd[1:] == ["--help"]:
            return ProcResult(0, "Options:\n  --bare   Skip auto-discovery", "", False, 0)
        self.assertEqual(cmd[1:3], ["-p", "--bare"])
        result = self.outputs.pop(0) if self.outputs else GOOD
        return ProcResult(0, json.dumps({"result": result, "session_id": "stub-session"}), "", False, 0)

    def generations(self):
        return [c for c in self.run.call_args_list if "-p" in c.args[0]]

    def cfg(self, models=None, *, risk=None, workers=None, **extra):
        models = models or {"mp": self.mc, "other": {**self.mc, "model": "qwen-coder"}}
        data = dict(schema_version=2, record_root=str(self.root / "topics"), models=models, brains=list(models),
                    workers=["mp"] if workers is None else workers, chair=next(iter(models)),
                    risk=risk or {"block": [], "warn": RULES}, **extra)
        self.cfg_file.write_text(json.dumps(data), encoding="utf-8")
        return config.load_config(include_local=False)

    def orch(self, cfg):
        self.topic = services.create_topic(cfg, **self.args, include_local=False)
        return Orchestrator(self.topic, log=cli._foreground_log(self.topic.path("run.log")))

    def invoke(self, o, mid="mp", phase="propose", suffix=""):
        return o.invoke(mid, phase, f"{phase}:{mid}{suffix}", {}, f"发言/{mid}{suffix}.md")

    def test_bare_required_even_on_help_failure(self):
        runner = ClaudeCodeGatewayRunner("mp", self.mc)
        for rc, output in [(0, "--barely --bare-mode"), (1, "--bare"), (0, "--help")]:
            self.run.side_effect = None
            self.run.return_value = ProcResult(rc, output, SECRET, False, 0)
            result = runner.call(self.spec)
            self.assertFalse(result.ok or result.retryable)
            self.assertIn("--bare", result.error)
            self.assertNotIn(SECRET, result.error)
        self.which.return_value = None
        result = runner.call(self.spec)
        self.assertFalse(result.ok or result.retryable)
        self.assertIn("找不到", result.error)
        self.assertFalse(self.generations() or self.srv.gets or self.srv.posts)

    def test_bare_exe_search_order(self):
        default = self.root / ".local" / "bin" / "claude.exe"
        default.parent.mkdir(parents=True)
        default.touch()
        configured = self.root / "configured.exe"
        configured.touch()
        runner = MagpieMember("mp", dict(self.mc, claude_exe=str(configured)))
        self.run.side_effect = None
        self.run.return_value = ProcResult(0, "--bare", "", False, 0)
        self.assertEqual(runner._bare_exe(), str(configured))
        self.which.assert_not_called()
        configured.unlink()
        self.which.side_effect = [None, None, self.exe]
        self.assertEqual(runner._bare_exe(), self.exe)
        self.assertEqual(self.which.call_args_list, [call(str(configured)), call("claude"), call("claude.exe")])
        self.which.side_effect = None
        self.which.return_value = None
        self.assertEqual(runner._bare_exe(), str(default))
        self.assertEqual(self.run.call_args.args[0], [str(default), "--help"])
        self.assertFalse(self.generations())

    def test_noisy_stdout_last_object_and_placeholder_session(self):
        output = '启动提示\n{"result":"旧结果"}\n' + json.dumps({"result": GOOD, "session_id": "magpie-sid-1"})
        self.run.side_effect = [ProcResult(0, "--bare", "", False, 0), ProcResult(0, output, "", False, 0)]
        result = MagpieMember("mp", self.mc).call(self.spec)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.text, GOOD)
        self.assertEqual(result.session_id, "magpie-sid-1")

    def test_explicit_secret_still_filtered_in_session_and_text(self):
        self.secret.side_effect = None
        self.secret.return_value = SECRET
        for source in ({"api_key_env": "GW"}, {"api_key_dpapi": "fake"}):
            with self.subTest(source=source), patch.dict(os.environ, GW=SECRET):
                output = json.dumps({"result": "正文 " + SECRET, "session_id": "sid-" + SECRET})
                self.run.side_effect = [ProcResult(0, "--bare", "", False, 0), ProcResult(0, output, "", False, 0)]
                result = MagpieMember("mp", dict(self.mc, **source)).call(self.spec)
                self.assertTrue(result.ok, result.error)
                self.assertIsNone(result.session_id)
                self.assertNotIn(SECRET, str(result))

    def test_doctor_online_requires_bare_only_for_builtin_agent(self):
        cfg = self.cfg({"mp": self.mc})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(cfg, offline=True), 0)
        self.assertFalse(self.srv.gets)
        self.run.assert_not_called()
        self.which.assert_not_called()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(cfg), 0)
        self.assertEqual(self.run.call_args.args[0], [self.exe, "--help"])
        self.run.side_effect = None
        self.run.return_value = ProcResult(0, "--barely", SECRET, False, 0)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg), 1)
        self.assertIn("--bare", out.getvalue())
        self.assertNotIn(SECRET, out.getvalue())
        self.run.side_effect = OSError(SECRET)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg), 1)
        self.assertNotIn(SECRET, out.getvalue())
        self.which.return_value = None
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg), 1)
        self.assertIn("找不到 claude", out.getvalue())
        self.assertFalse(self.generations() or self.srv.posts)
        self.which.reset_mock()
        script = self.root / "worker.ps1"
        script.touch()
        for mc in (dict(self.mc, access="text"), dict(self.mc, adapter="script", task_script=str(script))):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.cmd_doctor(self.cfg({"mp": mc})), 0)
        self.which.assert_not_called()
        self.script.assert_not_called()

    def test_openai_empty_key_omits_authorization_for_v1_and_v2(self):
        settings = dict(model="local", base_url=self.url + "/v1", allow_empty_key=True)
        cfg = self.cfg({"mp": dict(settings, interface="openai-api")})
        old = {"labor": {"workers": [dict(settings, id="mp", kind="openai")]}}
        for data in (cfg, old):
            result = LaborPool(data).ask("问题", "mp")
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.text, GOOD)
        self.assertEqual(self.srv.auth, [None, None])
        self.assertTrue(all(key is None for _, key, _ in self.srv.posts))
        self.run.assert_not_called()
        self.secret.assert_not_called()

    def test_openai_empty_key_does_not_override_configured_credentials(self):
        mc = dict(interface="openai-api", base_url=self.url + "/v1", allow_empty_key=True, api_key_env="GW")
        with patch.dict(os.environ, GW=SECRET):
            self.assertEqual(magpie.generate(mc, "local", "问题", 2, openai=True), GOOD)
        with patch.dict(os.environ, GW=""), self.assertRaises(magpie.GatewayError):
            magpie.generate(mc, "local", "问题", 2, openai=True)
        self.assertEqual(self.srv.auth, ["Bearer " + SECRET])
        for settings in ({"interface": "openai-api"}, {"kind": "openai", "allow_empty_key": 1},
                         {"interface": "anthropic-api", "allow_empty_key": True}):
            with self.assertRaises(magpie.GatewayError):
                magpie.api_key(settings)

    def test_labor_no_trailing_spaces(self):
        cfg = self.cfg()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_labor(cfg), 0)
        self.assertIn("   1. deepseek-v3", out.getvalue().splitlines())
        self.assertTrue(all(line == line.rstrip() for line in out.getvalue().splitlines()))

    def test_unregistered_member_id_preserves_dispatch_policy(self):
        self.mc.update(model="gemini-2.5")
        o = self.orch(self.cfg(risk={"block": RULES}))
        member = Member("stand_in", {})
        with patch.object(member, "call", return_value=CallResult(True, text=GOOD)) as send:
            self.assertTrue(o._call_member(member, self.spec).ok)
            o.members["mp"] = member
            with redirect_stdout(io.StringIO()):
                self.assertFalse(o._call_member(member, self.spec).ok)
            send.assert_called_once_with(self.spec)

    def test_minimal_environment_and_locked_effort(self):
        mc = dict(self.mc, api_key_env="GW_KEY", oauth_token_dpapi="unused", model_capabilities="effort",
                  effort={"deliberate": "high", "review": "none"})
        dirty = dict(CLAUDE_CODE_OAUTH_TOKEN="x", ANTHROPIC_API_KEY="host-key", ANTHROPIC_AUTH_TOKEN="t",
                     CLAUDE_EXTRA="y", ClaudeHidden="z", anthropicExtra="z", ENABLE_TOOL_SEARCH="true",
                     KEEP="yes", GW_KEY=SECRET)
        with patch.dict(os.environ, dirty, clear=True):
            result = ClaudeCodeGatewayRunner("mp", mc).call(self.spec)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.run.call_args_list[0].kwargs["env"], {"KEEP": "yes"})
        call, = self.generations()
        cmd = call.args[0]
        self.assertEqual(cmd[cmd.index("--effort") + 1], "high")
        self.assertEqual(call.kwargs["env"], {
            "KEEP": "yes", "ANTHROPIC_API_KEY": SECRET, "ANTHROPIC_BASE_URL": self.url,
            "ANTHROPIC_MODEL": "deepseek-v3", "ANTHROPIC_DEFAULT_OPUS_MODEL": "deepseek-v3",
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": "deepseek-v3", "ANTHROPIC_DEFAULT_SONNET_MODEL": "deepseek-v3",
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "200000", "ENABLE_TOOL_SEARCH": "false",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_MODEL_CAPABILITIES": "effort"})
        self.assertNotIn(SECRET, str(cmd) + str(result))
        self.oauth.assert_not_called()
        self.secret.assert_not_called()

    def test_readonly_stages_and_write_permission(self):
        runner = MagpieMember("mp", dict(self.mc, readonly_no_shell=True, effort="none"))
        self.spec.task_kind = "write"
        for phase in ("propose", "critique", "synthesize", "vote", "review", "finalize", "assist_read", "execute"):
            self.spec.phase = phase
            if phase == "execute":
                self.spec.task_kind = "read"
            self.assertTrue(runner.call(self.spec).ok)
            cmd = self.generations()[-1].args[0]
            self.assertNotIn("--add-dir", cmd)
            self.assertNotIn("--effort", cmd)
            self.assertEqual(cmd[cmd.index("--disallowedTools") + 1], "Write,Edit,MultiEdit,NotebookEdit,Bash")
        self.spec.task_kind = "write"
        self.assertTrue(runner.call(self.spec).ok)
        cmd = self.generations()[-1].args[0]
        self.assertNotIn("--disallowedTools", cmd)
        self.assertEqual(cmd[cmd.index("--add-dir") + 1], str(self.root))
        self.assertFalse(self.srv.posts)

    def test_agent_stdout_repair_and_assist_read(self):
        self.mc.update(model="pick:deepseek,qwen", readonly_no_shell=True)
        self.srv.next_models = ["qwen-coder"]
        self.outputs = ["草稿", GOOD]
        o = self.orch(self.cfg())
        with redirect_stdout(io.StringIO()):
            self.assertTrue(self.invoke(o))
        first, fix = self.generations()
        self.assertIn(render("deliver_stdout").strip(), first.kwargs["input_text"])
        self.assertIn("只在本次回复中", fix.kwargs["input_text"])
        self.assertIn("草稿", fix.kwargs["input_text"])
        for c in (first, fix):
            self.assertNotIn("--add-dir", c.args[0])
            self.assertEqual(c.kwargs["env"]["ANTHROPIC_MODEL"], "deepseek-v3")
        self.assertEqual(len(self.srv.gets), 1)
        header, body = self.topic.path("发言/mp.md").read_text(encoding="utf-8").split("\n\n", 1)
        self.assertIn("型号 deepseek-v3（实际选型）", header)
        self.assertEqual(body, GOOD)
        usage = o.st["results"]["propose:mp"]["usage"]
        self.assertEqual(usage["model"], usage["resolved_model"])
        self.assertEqual(usage["model"], "deepseek-v3")
        with redirect_stdout(io.StringIO()):
            o.run_labor_requests("propose", {"other": {"labor_requests": [
                dict(kind="read", prompt="核对", worker="mp", why="验证")]}})
        read = self.generations()[-1]
        self.assertIn(render("deliver_stdout").strip(), read.kwargs["input_text"])
        self.assertNotIn("--add-dir", read.args[0])
        self.assertEqual(read.kwargs["env"]["ANTHROPIC_MODEL"], "qwen-coder")

    def test_text_repair_pins_id_and_replaces_invalid_draft(self):
        self.mc.update(model="pick:deepseek,qwen", access="text", max_tokens=1234)
        self.srv.next_models = ["qwen-coder"]
        self.srv.answers = ["不完整正文", GOOD]
        o = self.orch(self.cfg())
        with redirect_stdout(io.StringIO()):
            self.assertTrue(self.invoke(o, phase="review"))
        self.run.assert_not_called()
        self.assertEqual(self.srv.gets, [("/v1/models", "magpie")])
        self.assertEqual([b["model"] for _, _, b in self.srv.posts], ["deepseek-v3"] * 2)
        for path, key, body in self.srv.posts:
            self.assertEqual((path, key, body["max_tokens"]), ("/v1/messages", "magpie", 1234))
        self.assertIn("不完整正文", self.srv.posts[1][2]["messages"][0]["content"])
        self.assertEqual(o.st["results"]["review:mp"]["usage"]["resolved_model"], "deepseek-v3")
        self.assertEqual(self.topic.path("发言/mp.md").read_text(encoding="utf-8"), GOOD)

    def test_old_text_missing_script_and_assist_never_spawn(self):
        old = config.apply_overrides({"labor": {"workers": [
            {"id": "mp", "kind": "magpie", "model": "deepseek-v3", "base_url": self.url}]}})
        missing = self.cfg({"mp": dict(self.mc, adapter="script", task_script=str(self.root / "gone.ps1"))})
        for cfg in (old, missing):
            self.assertEqual(cfg["models"]["mp"]["access"], "text")
            self.assertTrue(make_members(cfg)["mp"].call(self.spec).ok)
        new = self.cfg({"mp": dict(interface="magpie", model="deepseek-v3", base_url=self.url)})
        runner = make_members(new)["mp"]
        self.spec.phase = "assist"
        self.assertTrue(runner.call(self.spec).ok)
        self.assertEqual(len(self.srv.posts), 3)
        self.run.assert_not_called()
        self.script.assert_not_called()
        self.spec.phase = "assist_read"
        self.assertTrue(runner.call(self.spec).ok)
        self.assertEqual(len(self.generations()), 1)

    def test_budget_resume_keeps_original_model(self):
        self.mc.update(model="pick:deepseek,qwen", access="text")
        self.srv.next_models = ["qwen-coder"]
        self.srv.answers = ["第一份草稿", GOOD]
        with redirect_stdout(io.StringIO()):
            o = self.orch(self.cfg(max_calls=1))
            with self.assertRaises(BudgetExceeded):
                self.invoke(o)
            o = Orchestrator(self.topic)
            o.st["max_calls"] += 1
            self.assertTrue(self.invoke(o))
        self.assertEqual(len(self.srv.gets), 1)
        self.assertIn("第一份草稿", self.srv.posts[-1][2]["messages"][0]["content"])
        self.assertEqual(self.srv.posts[-1][2]["model"], "deepseek-v3")
        self.assertEqual(o.st["results"]["propose:mp"]["usage"]["resolved_model"], "deepseek-v3")
        self.assertFalse(o.st["pending_gateway_fixes"])

    def test_text_api_delivery_and_untrusted_file(self):
        models = {"one": dict(interface="openai-api", model="a", base_url=self.url, allow_empty_key=True),
                  "two": dict(interface="anthropic-api", model="b", driver="http", api_key_env="FAKE")}
        cfg = self.cfg(models, workers=[])
        topic = services.create_topic(cfg, **self.args, include_local=False)
        members = {mid: Member(mid, mc) for mid, mc in models.items()}
        o = Orchestrator(topic, members=members, log=lambda _: None)
        for mid, member in members.items():
            prompts = []

            def reply(spec):
                prompts.append(spec.prompt)
                self.assertFalse(spec.add_dirs)
                spec.output_file.write_text(GOOD.replace("完成", "伪造"), encoding="utf-8")
                return CallResult(True, text=GOOD if spec.is_fix else "需要补交")

            member.call = reply
            self.assertEqual(self.invoke(o, mid)["summary"], "完成")
            self.assertIn(render("deliver_stdout").strip(), prompts[0])
            self.assertIn("只在本次回复中", prompts[1])
            header, body = topic.path(f"发言/{mid}.md").read_text(encoding="utf-8").split("\n\n", 1)
            self.assertIn("型号 " + models[mid]["model"] + "（配置）", header)
            self.assertEqual(body, GOOD)

    def test_proxy_api_block_before_dispatch_and_official_bypass(self):
        models = {"proxy": dict(interface="openai-api", model="gemini-2.5", base_url=self.url, allow_empty_key=True),
                  "official": dict(interface="openai-api", model="gemini-2.5", api_key_env="FAKE",
                                   base_url="https://generativelanguage.googleapis.com/v1beta"),
                  "local": dict(interface="agy", model="Gemini 4 Neon")}
        cfg = self.cfg(models, workers=[], risk={"block": RULES, "warn": RULES})
        view = services.preview_topic(cfg, **self.args)
        self.assertEqual([h["member"] for h in view["risk_blocks"]], ["proxy"])
        self.assertFalse(view["risk_warnings"])
        topic = services.create_topic(cfg, **self.args, include_local=False)
        members = {mid: Member(mid, mc) for mid, mc in models.items()}
        o = Orchestrator(topic, members=members, log=lambda _: None)
        with patch.object(Member, "call", return_value=CallResult(True, text=GOOD)) as send:
            self.assertIsNone(self.invoke(o, "proxy"))
            send.assert_not_called()
            self.assertTrue(self.invoke(o, "official"))
            self.assertTrue(self.invoke(o, "local"))
        self.assertEqual(send.call_count, 2)

    def test_config_summary_hides_auth_and_private_routes(self):
        summary = config.config_summary([
            dict(path="models.mp.base_url", snapshot=self.url + "/" + SECRET,
                 latest=f"https://user:{SECRET}@example.invalid", effect="仍沿用立项快照"),
            dict(path="models.mp", snapshot=None, latest={"base_url": self.url + "/" + SECRET,
                                                         "api_key_dpapi": SECRET}, effect="仍沿用立项快照")])
        self.assertNotIn(SECRET, summary)
        self.assertIn(self.url, summary)
        self.assertNotIn(SECRET, magpie.redact(f"https://user:{SECRET}@example.invalid/path"))

    def test_script_compatibility_and_disappearance(self):
        path = self.root / "stub.ps1"
        path.write_text("# fake", encoding="utf-8")
        self.script.side_effect = None
        self.script.return_value = ProcResult(0, "----- 模型汇报 -----\n正文", "", False, 0)
        self.mc.update(adapter="script", task_script=str(path))
        runner = make_members(self.cfg())["mp"]
        self.assertTrue(runner.call(self.spec).ok)
        self.assertIn(str(path), self.script.call_args.args[0])
        path.unlink()
        self.assertTrue(runner.call(self.spec).ok)
        self.script.assert_called_once()
        self.run.assert_not_called()
        self.assertEqual(len(self.srv.posts), 1)

    def test_public_warnings_all_sinks_and_dedup(self):
        models = {f"m{i}": dict(self.mc, model=name, access="text", base_url=self.url + "/private/path",
                               api_key_env="OFFLINE_KEY") for i, name in enumerate(RISKY)}
        with patch.dict(os.environ, {"OFFLINE_KEY": SECRET}), redirect_stdout(io.StringIO()) as console:
            cfg = self.cfg(models, workers=list(models))
            o = self.orch(cfg)
            o.startup_warnings()
            for mid in models:
                self.assertTrue(self.invoke(o, mid))
                self.assertTrue(self.invoke(o, mid, suffix="again"))
            self.assertEqual(len(self.srv.posts), 6)
            self.assertTrue(all(key == SECRET for _, key, _ in self.srv.posts))
            Orchestrator(self.topic).startup_warnings()
        warnings = [r for r in self.topic.load_state()["warnings"] if r.get("code") == "proxy_risk"]
        self.assertEqual(len(warnings), 3)
        self.assertEqual({r["category"] for r in warnings}, {"google", "auto", "openai"})
        self.assertTrue(all(x["route"] == self.url and x["rule"] in RULES and x["allowed"] for x in warnings))
        for output in (console.getvalue(), self.topic.path("run.log").read_text(encoding="utf-8"),
                       self.topic.ledger_file.read_text(encoding="utf-8"), "\n".join(w["text"] for w in warnings)):
            for phrase in ("ToS", "计费不可控", "订阅额度"):
                self.assertEqual(output.count(phrase), 1)
            self.assertNotIn(SECRET, output)
            self.assertNotIn("/private/path", output)
        for view in (services.capabilities(cfg), services.preview_topic(cfg, **self.args)):
            self.assertEqual(len(view["risk_warnings"]), 3)
            self.assertFalse(view["risk_blocks"])
            self.assertNotIn("/private/path", str(view))
        with patch.dict(os.environ, {"OFFLINE_KEY": SECRET}), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg), 0)
            self.assertEqual(cli.cmd_labor(cfg), 0)
        for phrase in ("代理风险策略", "risk.block", "risk.warn", "⚠", "封禁", "计费不可控", "订阅额度"):
            self.assertIn(phrase, out.getvalue())
        self.assertNotIn(SECRET, out.getvalue())
        self.assertNotIn("/private/path", out.getvalue())

    def test_block_precedence_no_generation_and_preview(self):
        risk = {"block": RULES, "warn": RULES}
        models = {f"m{i}": dict(self.mc, model=name) for i, name in enumerate(RISKY)}
        cfg = self.cfg(models, risk=risk, workers=list(models))
        for view in (services.capabilities(cfg), services.preview_topic(cfg, **self.args)):
            self.assertFalse(view["risk_warnings"])
            self.assertEqual(len(view["risk_blocks"]), 3)
            self.assertTrue(all(not h["allowed"] for h in view["risk_blocks"]))
        for access in ("text", "agent"):
            for model in [*RISKY, "pick:gemini,auto/,openai/"]:
                result = MagpieMember("mp", dict(self.mc, access=access, model=model), risk=risk).call(self.spec)
                self.assertFalse(result.ok or result.retryable)
                self.assertIn("阻断", result.error)
        self.assertFalse(self.srv.posts or self.generations())
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg, offline=True), 1)
            cli.cmd_labor(cfg)
        self.assertIn("✗ 不用", out.getvalue())
        self.assertIn("代理风险阻断", out.getvalue())

    def test_dynamic_warning_and_keyword_priority(self):
        self.srv.models = ["auto/deepseek", "qwen-coder", "gemini-2.5", "deepseek-v3"]
        risk = {"block": ["^auto/"], "warn": RULES}
        result = magpie.resolve_model(self.mc, "pick:deepseek,qwen", risk=risk)
        self.assertEqual(result.model, "deepseek-v3")
        self.assertFalse(magpie.resolve_model(self.mc, "pick:missing", risk=risk).model)
        self.mc.update(model="pick:gemini", access="text")
        o = self.orch(self.cfg(risk=risk))
        with redirect_stdout(io.StringIO()):
            o.startup_warnings()
            self.assertFalse(o.st["warnings"])
            self.assertTrue(self.invoke(o))
        self.assertEqual(o.st["warnings"][0]["model"], "gemini-2.5")
        self.assertEqual(o.st["warnings"][0]["category"], "google")

    def test_official_exemptions_spoofs_and_custom_rule(self):
        risk = {"block": RULES, "warn": RULES}
        google = "https://generativelanguage.googleapis.com/v1beta"
        for mc in ({"interface": "agy"}, {"interface": "openai-api", "base_url": google},
                   dict(self.mc, base_url=google)):
            for level in ("block", "warn"):
                self.assertFalse(magpie.assess(mc, "Gemini 4 Neon", {level: RULES}))
        for host in ("generativelanguage.googleapis.com.bad.invalid", "fakegoogleapis.com"):
            mc = {"interface": "anthropic-api", "base_url": "https://" + host}
            self.assertFalse(magpie.assess(mc, "Gemini 4 Neon", risk)[0]["allowed"])
        for rule in ("google", "antigravity", "vertex"):
            self.assertEqual(magpie.assess(self.mc, rule.upper(), risk)[0]["category"], "google")
        custom = magpie.assess(self.mc, "custom-v1", {"warn": ["^custom-"]})[0]
        self.assertIn("^custom-", custom["message"])
        self.assertEqual(custom["category"], "custom")
        self.assertIn("extra", magpie.policy({"risk": risk, "labor": {"exclude": ["extra"]}})["block"])

    def test_transport_credentials_and_sanitized_errors(self):
        for url in ("http://external.invalid", "http://127.0.0.1.invalid", "http://[::1]evil.invalid",
                    f"https://user:{SECRET}@example.invalid", f"{self.url}/?key={SECRET}", "ftp://localhost"):
            with self.assertRaises(magpie.GatewayError) as caught:
                magpie.list_models(dict(self.mc, base_url=url))
            self.assertNotIn(SECRET, str(caught.exception))
            self.assertNotIn(url, str(caught.exception))
        for field in ("api_key", "token", "password"):
            with self.assertRaises(magpie.GatewayError):
                magpie.list_models(dict(self.mc, **{field: SECRET}))
        self.assertFalse(self.srv.gets)
        self.assertEqual(magpie.route(dict(self.mc, base_url="http://[::1]:8000/a")), "http://[::1]:8000")
        self.secret.side_effect = None
        self.secret.return_value = SECRET
        mc = dict(self.mc, api_key_dpapi="fake")
        for status in (302, 400, 500):
            self.srv.status = status
            for fn in (lambda: magpie.list_models(mc), lambda: magpie.generate(mc, "deepseek-v3", "test", 2)):
                with self.assertRaises(magpie.GatewayError) as caught:
                    fn()
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn(SECRET, str(caught.exception))
        self.assertFalse(LaborPool({"labor": {}}).magpie_models(mc))
        self.run.assert_not_called()
        self.script.assert_not_called()

    def test_cli_failure_does_not_publish_raw_credentials(self):
        self.run.side_effect = [ProcResult(0, "--bare", "", False, 0),
                                ProcResult(1, json.dumps({"result": SECRET, "is_error": True}), SECRET, False, 0)]
        with patch.dict(os.environ, {"GW": SECRET}):
            result = MagpieMember("mp", dict(self.mc, api_key_env="GW")).call(self.spec)
        self.assertFalse(result.ok)
        self.assertNotIn(SECRET, str(result))
        self.assertFalse(list(self.root.glob("*.raw.txt")))

    def test_ci_prompt_inventory(self):
        ci = (config.ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        expected = ast.literal_eval(re.search(r"expected_prompts = (\{.*?\})", ci, re.S)[1])
        actual = {p.name for p in config.PROMPTS.glob("*.md")}
        self.assertEqual(len(actual), 20)
        self.assertEqual(actual, expected)
        for name in actual:
            self.assertTrue((config.PROMPTS / name).read_text(encoding="utf-8").strip())
