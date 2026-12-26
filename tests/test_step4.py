"""第 4 步。仅回环 HTTP、临时项目和工具替身，逐份检查线上实际会发送的请求。"""
import json
import os
import socket
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from gosanke import config, magpie, materials, reports, services, transports
from gosanke.agents import CallResult, CallSpec, Member, make_members
from gosanke.orchestrator import Orchestrator
from gosanke.registry import ModelRegistry
from gosanke.winutil import ProcResult

KEY = "offline-api-key-sentinel"
DENIED = ("SECRET_SOURCE_SENTINEL", "PRIVATE_SENTINEL", "UNTRACKED_PRIVATE_SENTINEL", "ENV_SECRET_SENTINEL")
FENCE = "\x60" * 3


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.posts.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        text = self.server.reply(body)
        blocks = [{"type": "thinking", "thinking": KEY}, {"type": "text", "text": text},
                  {"type": "text", "text": " "}]
        if self.path == "/chat/completions":
            result = {"choices": [{"message": {"content": blocks if self.server.blocks else text}}]}
        else:
            result = {"content": blocks}
        result.update(usage={"input_tokens": 12, "completion_tokens": 8, "model": KEY, "debug": KEY})
        raw = json.dumps(result).encode()
        self.send_response(self.server.status)
        if self.server.status == 302:
            self.send_header("Location", "https://external.invalid/" + KEY)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.base = self.root / "config.json"
        self.enterContext(patch.dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root), STEP4_KEY=KEY,
                                     GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_COUNT="0",
                                     GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@example.invalid",
                                     GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.invalid"))
        self.enterContext(patch.object(config, "DEFAULT_CONFIG", self.base))
        self.enterContext(patch("gosanke.agents.ClaudeMember.env", side_effect=AssertionError("宿主环境")))
        self.enterContext(patch("gosanke.agents.dpapi_secret", side_effect=AssertionError("宿主凭据")))
        self.dpapi = self.enterContext(patch("gosanke.magpie.dpapi_secret", side_effect=AssertionError("本机密钥")))
        self.proc = self.enterContext(patch("gosanke.agents.run_process", side_effect=AssertionError("真实 CLI")))
        srv = self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.posts, srv.blocks, srv.status = [], False, 200
        srv.reply = lambda body: "回答 " + KEY + " https://u:pwd@bad.invalid/path"
        thread = threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        lookup = socket.getaddrinfo

        def sandbox(host, port, *args, **kwargs):
            self.assertEqual((host, port), srv.server_address)
            return lookup(host, port, *args, **kwargs)

        self.enterContext(patch("socket.getaddrinfo", side_effect=sandbox))
        address = f"http://127.0.0.1:{srv.server_port}"
        self.common = dict(base_url=address, api_key_env="STEP4_KEY", effort={"deliberate": "high", "review": "low"})
        self.openai = dict(self.common, interface="openai-api", model="gpt")
        self.anthropic = dict(self.common, interface="anthropic-api", model="claude")
        self.spec = CallSpec("propose:a", "propose", "deliberate", "请求", self.root / "p", self.root / "out",
                             str(self.project), [str(self.root)], "测试", None, self.root, "raw", self.root)

    def cfg(self, first, second=None, **options):
        data = dict(schema_version=2, record_root=str(self.root / "topics"), index_file="", chair="a",
                    models={"a": first, "b": second or self.openai, "w": {"interface": "codex-cli"}},
                    brains=["a", "b"], workers=["w"], max_calls=40, parallel=False, call_retries=2,
                    invalid_json_retries=1, risk={"block": [], "warn": []})
        data.update(options)
        self.base.write_text(json.dumps(data), encoding="utf-8")
        return config.load_config(include_local=False)

    def send(self, mc, **options):
        return make_members(self.cfg(mc, **options))["a"].call(self.spec)

    def test_transient_http_retry_charged_and_bounded(self):
        def reply(body):
            self.srv.status = 503 if len(self.srv.posts) == 1 else 200
            return json.dumps(dict(summary="提案", approach="方案"))

        self.srv.reply = reply
        for budget, expected in ((1, 1), (3, 3)):
            self.srv.posts.clear()
            cfg = self.cfg(self.openai, mode="discuss", max_calls=budget, call_retries=1)
            topic = services.create_topic(cfg, title="临时错误", project_dir=str(self.project),
                                          brief_text="测试", include_local=False)
            o = Orchestrator(topic, log=lambda _: None)
            with patch("gosanke.orchestrator.time.sleep"):
                self.assertEqual(o.run(), "await_human")
            st = topic.load_state()
            self.assertEqual(st["pending_human"]["kind"], "budget")
            self.assertEqual(len(self.srv.posts), expected)
            self.assertEqual(st["counters"]["total"], expected)
            usage = reports.usage(st)
            stats = reports.performance(st)[0]
            self.assertEqual(stats["completed"], min(budget, 2))
            self.assertEqual(stats["returned"], int(budget > 1))
            self.assertGreaterEqual(stats["average_ms"], 0)
            self.assertEqual(usage["retries"], int(budget > 1))
            self.assertEqual(usage["tokens"], (expected - 1) * 20)
            self.assertEqual(usage["priced"], 0)
            if budget > 1:
                self.assertTrue(st["results"]["propose:a"]["ok"])
                self.assertEqual(self.srv.posts[0][2]["model"], self.srv.posts[1][2]["model"])

    def test_retry_only_transient_http_and_refused_connections(self):
        for code in (401, 403, 404, 408, 429, 500, 502, 503, 504):
            self.srv.status = code
            res = self.send(self.anthropic)
            self.assertFalse(res.ok)
            self.assertEqual(res.retryable, code in (502, 503, 504))
        with patch("gosanke.magpie.urlopen", side_effect=ConnectionRefusedError()):
            self.assertTrue(self.send(self.openai).retryable)
        with patch("gosanke.magpie.urlopen", side_effect=TimeoutError()):
            self.assertFalse(self.send(self.openai).retryable)

    def test_reported_cost_http_and_magpie_text(self):
        response = dict(choices=[dict(message=dict(content="ok"))], content=[dict(type="text", text="ok")],
                        usage=dict(total_cost_usd=0.003, total_tokens=8, debug=KEY, model=KEY))
        with patch("gosanke.magpie._request", return_value=(response, KEY)):
            result = self.send(self.openai)
            self.assertEqual(reports.meter(result.usage), dict(usd=0.003, tokens=8))
            usage = {}
            self.assertEqual(magpie.generate(self.anthropic, "test", "test", 1, usage=usage), "ok")
            self.assertEqual(usage, dict(total_cost_usd=0.003, total_tokens=8))
        for bad in (-1, True, "0.1", float("inf")):
            self.assertEqual(magpie.reported_usage(dict(total_cost_usd=bad), KEY), {})

    def test_openai(self):
        self.srv.blocks = True
        result = self.send(dict(self.openai, effort_map={"high": "medium"}, max_tokens=100, temperature=0.2,
                                extra_body={"seed": 4}, extra_headers={"X-Test": "ok"}))
        self.assertTrue(result.ok, result.error)
        self.assertNotIn(KEY, str(result))
        self.assertNotIn("pwd", result.text)
        self.assertEqual(result.usage, dict(model="gpt", resolved_model="gpt", input_tokens=12, completion_tokens=8))
        path, headers, body = self.srv.posts[-1]
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(headers["authorization"], "Bearer " + KEY)
        self.assertEqual(headers["x-test"], "ok")
        self.assertEqual(body, dict(model="gpt", max_tokens=100, temperature=0.2, reasoning_effort="medium", seed=4,
                                    messages=[dict(role="system", content=(config.PROMPTS / "system.md").read_text(
                                        encoding="utf-8")), dict(role="user", content="请求")]))
        empty = dict(self.openai, effort_param="none", allow_empty_key=True)
        del empty["api_key_env"]
        self.assertTrue(self.send(empty).ok)
        self.assertNotIn("authorization", self.srv.posts[-1][1])
        self.assertNotIn("reasoning_effort", self.srv.posts[-1][2])
        self.spec.kind = "review"
        self.spec.resolved_model = "locked"
        self.assertTrue(self.send(self.openai).ok)
        self.assertEqual(self.srv.posts[-1][2]["reasoning_effort"], "low")
        self.assertEqual(self.srv.posts[-1][2]["model"], "locked")

    def test_anthropic(self):
        mc = self.cfg(dict(self.anthropic, base_url=""))["models"]["a"]
        self.assertEqual(mc["base_url"], "https://api.anthropic.com")
        self.assertEqual(mc["driver"], "http")
        body = transports.request_body(mc, "claude", "deliberate", "请求")
        self.assertEqual(body["thinking"], {"type": "adaptive"})
        self.assertEqual(body["output_config"], {"effort": "high"})
        self.assertEqual(body["max_tokens"], 16384)
        for opts in ({}, {"thinking_mode": "adaptive", "effort": "none"}, {"thinking_mode": "none"},
                     {"thinking_mode": "budget", "effort": ""}):
            result = self.send({**self.anthropic, **opts})
            self.assertTrue(result.ok, result.error)
            self.assertNotIn(KEY, str(result))
            path, headers, body = self.srv.posts[-1]
            self.assertEqual(path, "/v1/messages")
            self.assertEqual(headers["x-api-key"], KEY)
            self.assertEqual(headers["content-type"], "application/json")
            self.assertEqual(headers["anthropic-version"], "2023-06-01")
            self.assertNotIn("thinking", body)
            self.assertNotIn("output_config", body)
            self.assertEqual(body["messages"], [{"role": "user", "content": "请求"}])
            self.assertTrue(body["system"])
            self.assertEqual(result.usage["resolved_model"], "claude")
        for mode in ("adaptive", "budget"):
            self.assertTrue(self.send(dict(self.anthropic, thinking_mode=mode, effort_budgets={"high": 1234})).ok)
            body = self.srv.posts[-1][2]
            if mode == "budget":
                self.assertEqual(body["thinking"], dict(type="enabled", budget_tokens=1234))
                self.assertNotIn("output_config", body)
            else:
                self.assertEqual(body["output_config"]["effort"], "high")
        self.proc.assert_not_called()

    def test_anthropic_redacts_system_and_messages(self):
        body = transports.request_body(self.anthropic, "claude", "deliberate", "用户消息 " + KEY)
        body["system"] = f"系统指令 {KEY} https://u:pwd@bad.invalid/path"
        magpie._request(self.anthropic, "/v1/messages", timeout=5, body=body)
        _, headers, sent = self.srv.posts[0]
        self.assertEqual(headers["x-api-key"], KEY)
        self.assertIn("系统指令", sent["system"])
        self.assertIn("用户消息", sent["messages"][0]["content"])
        self.assertNotIn(KEY, str(sent))
        self.assertNotIn("pwd@bad.invalid", sent["system"])

    def test_configuration(self):
        for name in ("extra_headers", "extra_body"):
            with self.assertRaises(ValueError):
                self.cfg(dict(self.openai, **{name: []}))
        for field in ("model", "Messages", "system", "tools", "thinking", "output_config", "reasoning_effort",
                      "temperature", "max_tokens", "api_key"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.cfg(dict(self.openai, extra_body={field: "value"}))
        for field in ("AuThOrIzAtIoN", "X-Api-Key", "Anthropic-Version", "Content-Type", "Host", "content-length",
                      "Transfer-Encoding", "proxy-authorization", "Cookie", "bad\nheader"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.cfg(dict(self.anthropic, extra_headers={field: "value"}))
        for bad in (0, -1, 2.2, True, 2000, 2001):
            with self.assertRaises(ValueError):
                self.cfg(dict(self.anthropic, thinking_mode="budget", max_tokens=2000, effort_budgets={"low": bad}))
        for bad in (["../x"], ["C:x"], ["/a"], [r"\\server\x"], ["a/../b"], "x", [1], None):
            with self.assertRaises(ValueError):
                self.cfg(dict(self.openai, share_files=bad))
        for bad in (dict(inline_max_chars=False), dict(thinking_mode="auto"), dict(extra_headers={"X-Foo": "a\nb"}),
                    dict(api_key=KEY), dict(effort_param="messages")):
            with self.assertRaises(ValueError):
                self.cfg(dict(self.anthropic, **bad))
        for url in ("http://external.invalid", "http://[::1]host", "https://bad..invalid", "https://.invalid",
                    "https://a@b.invalid", "https://a.invalid?key=x", "https://a.invalid/#f", "https://-a.invalid"):
            with self.assertRaises(ValueError):
                self.cfg(dict(self.openai, base_url=url))
        self.assertFalse(self.srv.posts)

    def test_400_redirect_and_risk(self):
        for mc in (self.openai, dict(self.anthropic, thinking_mode="adaptive")):
            for code in (400, 302):
                self.srv.status = code
                self.srv.posts.clear()
                res = self.send(mc)
                self.assertFalse(res.ok or res.retryable)
                self.assertIn(str(code), res.error)
                self.assertNotIn(KEY, str(res))
                self.assertEqual(len(self.srv.posts), 1)
                if code == 400:
                    self.assertIn("调整", res.error)
            self.srv.posts.clear()
            self.srv.status = 200
            risky = dict(mc, model="openai/gemini")
            res = self.send(risky, risk={"block": ["gemini"]})
            self.assertFalse(res.ok or res.retryable or self.srv.posts)
            self.assertTrue(self.send(risky, risk={"warn": ["gemini"]}).usage["proxy_risks"])
            for host in ("api.openai.com", "api.anthropic.com", "a.googleapis.com"):
                self.assertFalse(magpie.is_proxy(dict(mc, base_url="https://" + host)))

    def test_claude_code(self):
        cfg = self.cfg(dict(self.anthropic, driver="claude-code", base_url="", oauth_token_dpapi="must-not-open"))
        self.assertEqual(ModelRegistry.from_config(cfg).models["a"].capabilities, {"text", "read", "write", "commands"})
        self.proc.side_effect = [ProcResult(0, "--bare", "", False, 0),
                                 ProcResult(0, json.dumps({"result": "ok"}), "", False, 0)]
        with patch("gosanke.agents.shutil.which", return_value="stub.exe"), patch.dict(
                os.environ, ANTHROPIC_AUTH_TOKEN="host", CLAUDE_CODE_OAUTH_TOKEN="host"):
            self.assertTrue(make_members(cfg)["a"].call(self.spec).ok)
        call = self.proc.call_args
        self.assertIn("--bare", call.args[0])
        self.assertIn("--disallowedTools", call.args[0])
        self.assertNotIn("--add-dir", call.args[0])
        env = call.kwargs["env"]
        self.assertEqual(env["ANTHROPIC_BASE_URL"], transports.ANTHROPIC)
        self.assertEqual(env["ANTHROPIC_API_KEY"], KEY)
        for name in ("STEP4_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
            self.assertNotIn(name, env)
        self.assertFalse(self.srv.posts)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.project), *args], stderr=subprocess.PIPE).decode().strip()

    def files(self, git=True):
        for name in ("allowed/ok.py", "private/secret.py", "private/other.py", ".env"):
            path = self.project / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("initial-" + name + "\n", encoding="utf-8")
        if git:
            # 同 test_gosanke 的临时基线，只在本用例的隔离仓库构造 HEAD。
            self.git("init", "-q")
            self.git("add", ".")
            self.git("update-ref", "HEAD", self.git("commit-tree", self.git("write-tree"), "-m", "fixture"))

    def worker(self, spec):
        self.assertTrue(spec.writable)
        self.assertEqual(spec.key, "execute:T1:a1")
        for path, text in (("allowed/ok.py", "ALLOWED_SENTINEL"), ("private/secret.py", DENIED[1]),
                           ("private/new.py", DENIED[2]), (".env", DENIED[3]), ("private/other.py", DENIED[0])):
            (self.project / path).write_text(text + "\n", encoding="utf-8")
        return CallResult(True, text=f"{FENCE}diff\n+{DENIED[0]}\n{FENCE}\n" + json.dumps(
            dict(summary=" ".join(DENIED), status="done", verification=DENIED[2])))

    def answer(self, body):
        prompt = body["messages"][-1]["content"]
        stage = prompt.splitlines()[0]
        data = dict(summary="完成")
        if "各自出方案" in stage:
            data.update(approach="先实现再验收")
        elif "交叉评审" in stage:
            data["reviews"] = [{"of": "b" if body["model"] == "claude" else "a", "agree": ["可行"]}]
        elif "主席综合" in stage:
            data.update(goal="目标甲", tasks=[
                dict(id="T1", title="实现", kind="write", owner="w", files=["allowed/", "private/", ".env"],
                     depends=[], instructions="修改项目", acceptance=["本地检查"]),
                dict(id="T2", title="说明", kind="text", owner="b", files=[], depends=["T1"],
                     instructions="撰写说明", acceptance=["文字完整"])])
        elif "表决" in stage:
            data.update(vote="agree", checked=["范围"], residual_risk="需实测")
        elif "执行任务" in stage:
            data.update(status="done")
        elif "审查任务" in stage:
            if self.invalid_preview and "补交" not in stage and "T1" in prompt:
                return "需修正\n" + FENCE + "python\n" + DENIED[0] + "\n" + FENCE
            data.update(verdict="pass", issues=[])
        elif "收尾总结" in stage:
            if self.invalid_final and "补交" not in stage:
                return "收尾原稿\n" + FENCE + "diff\n+" + DENIED[1] + "\n" + FENCE
            data.update(outcome="success")
        else:
            return "未知阶段"
        return "文字交付内容\n" + FENCE + "json\n" + json.dumps(data, ensure_ascii=False) + "\n" + FENCE

    def start(self, patterns=(), git=True, max_calls=40, repair=False, limit=6000):
        self.files(git)
        self.invalid_preview = self.invalid_final = repair
        self.srv.reply = self.answer
        self.limit = limit
        a = dict(self.anthropic, inline_max_chars=self.limit)
        b = dict(self.openai, share_files=list(patterns), inline_max_chars=self.limit)
        cfg = self.cfg(a, b, policy="auto", max_calls=max_calls)
        self.topic = services.create_topic(cfg, title="检验", project_dir=str(self.project),
                                           brief_text="议题目标甲\nhttps://u:pwd@bad.invalid/path", include_local=False)
        self.local = Member("w", {})
        self.local.call = self.worker
        return self.restart()

    def restart(self):
        o = Orchestrator(self.topic, log=lambda _: None)
        o.members["w"] = self.local
        return o

    def prompts(self):
        return [body["messages"][-1]["content"] for _, _, body in self.srv.posts]

    def check_requests(self):
        for path, headers, body in self.srv.posts:
            raw = json.dumps(body, ensure_ascii=False)
            for sentinel in (*DENIED, "pwd@bad.invalid", KEY):
                self.assertNotIn(sentinel, raw, (path, sentinel))
            self.assertLessEqual(len(body["messages"][-1]["content"]), self.limit)

    def gate(self, o, count):
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "local_review", o.st["pending_human"])
        self.assertEqual(o.st["tasks"]["T1"]["status"], "reviewing")
        self.assertEqual(o.st["tasks"]["T2"]["attempt"], 0)
        self.assertEqual(self.restart().run(), "await_human")
        reviews = [p for p in self.prompts() if "审查任务" in p.splitlines()[0]]
        self.assertEqual(len(reviews), count)
        self.assertFalse(any("执行任务" in p.splitlines()[0] for p in self.prompts()))
        self.check_requests()
        return reviews

    def finish(self):
        services.decide(self.topic, "approve", text="本地验收通过")
        o = self.restart()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")
        self.assertEqual(o.run(), "done", o.st.get("pending_human"))
        self.assertEqual(o.st["tasks"]["T2"]["attempt"], 1)
        self.assertEqual(o.st["outcome"], "success")
        heads = [p.splitlines()[0] for p in self.prompts()]
        for phase in ("各自出方案", "交叉评审", "主席综合", "表决", "执行任务", "审查任务", "收尾总结"):
            self.assertTrue(any(phase in h for h in heads), phase)
        self.assertTrue(any("文字交付内容" in p and "审查任务 T2" in p for p in self.prompts()))
        self.assertTrue(any("目标甲" in p and "表决" in p.splitlines()[0] for p in self.prompts()))
        self.assertNotIn("ALLOWED_SENTINEL", self.prompts()[-1])
        self.check_requests()

    def test_a_no_share(self):
        self.gate(self.start(), 0)
        self.finish()
        self.assertNotIn("ALLOWED_SENTINEL", str(self.srv.posts))

    def test_b_partial_share(self):
        reviews = self.gate(self.start(["allowed/*.py", ".env"]), 1)
        self.assertIn("ALLOWED_SENTINEL", reviews[0])
        self.assertIn("未授权文件已省略", reviews[0])
        self.assertIn("不能替代本地实测验收", reviews[0])
        self.assertIn("initial-allowed/ok.py", self.prompts()[1])
        self.assertNotIn("initial-allowed/ok.py", self.prompts()[0])
        self.finish()

    def test_c_non_git(self):
        self.gate(self.start(["allowed/*.py"], git=False), 0)
        self.finish()
        self.assertNotIn("ALLOWED_SENTINEL", str(self.srv.posts))

    def test_d_budget_restart_repair_and_finalize(self):
        o = self.start(["allowed/*.py"], max_calls=8, repair=True)
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        pending = o.st["pending_read_fix"]
        self.assertEqual(pending["key"], "preview:T1:a1")
        Path(pending["file"]).write_text(DENIED[0], encoding="utf-8")
        Path(o.st["tasks"]["T1"]["last_diff_file"]).write_text("伪造归档 " + DENIED[1], encoding="utf-8")
        services.decide(self.topic, "answer", text="20")
        reviews = self.gate(self.restart(), 2)
        self.assertIn("补交", reviews[1])
        self.assertIn("ALLOWED_SENTINEL", reviews[1])
        self.finish()
        self.assertIn("补交", self.prompts()[-1])
        self.assertIn("收尾原稿", self.prompts()[-1])

    def test_empty_intersection(self):
        self.gate(self.start(["missing/**", ".env", "private/secret.py"]), 0)

    def test_non_utf8_patch_skips_only_that_file(self):
        self.files()
        gbk, utf8 = "allowed/gbk.py", "allowed/ok.py"
        (self.project / gbk).write_bytes("GBK_ONLY = '中文'\n".encode("gbk"))
        self.git("add", gbk)
        (self.project / utf8).write_text("UTF8_OK = '中文'\n", encoding="utf-8")
        for files in ([gbk, utf8], [utf8, gbk]):
            with self.subTest(files=files):
                diff = materials.authorized_diff(self.project, self.root / "topic", files,
                                                 {"share_files": ["allowed/*.py"]})
                self.assertIn("+UTF8_OK = '中文'", diff)
                self.assertNotIn(gbk, diff)
                self.assertNotIn("GBK_ONLY", diff)

    def test_preview_repair_reserves_room_for_diff_and_delivery(self):
        o = self.start(["allowed/*.py"], limit=3000)

        def reply(body):
            prompt = body["messages"][-1]["content"]
            if "## 已授权差异" in prompt and not prompt.startswith("# 补交"):
                return "长原稿" + "甲" * (self.limit - 20)
            return self.answer(body)

        self.srv.reply = reply
        _, repair = self.gate(o, 2)
        self.assertTrue(repair.startswith("# 补交"))
        self.assertIn("长原稿", repair)
        self.assertLessEqual(repair.count("甲"), self.limit // 3)
        self.assertIn("已截断", repair)
        self.assertIn("## 交付", repair)
        self.assertIn("## 已授权差异", repair)
        self.assertIn("ALLOWED_SENTINEL", repair)

    def test_sensitive_rename_untracked_and_hardlink(self):
        self.files()
        denied = [".env", ".env.test", "a.pem", "a.KEY", "a.p12", "a.pfx", "a.jks", "a.kdbx", "Secret.py",
                  "db.CREDENTIAL", "token.py", "passWord", "config.local.json", "id_rsa.pub", "id_ed25519",
                  "a.xml", ".git/a", ".ssh/x", ".aws/x", ".gnupg/x"]
        for path in denied:
            self.assertFalse(materials.allowed(path, ["**"]), path)
        (self.project / ".env").write_text(DENIED[3], encoding="utf-8")
        (self.project / "allowed/new.py").write_text("new-visible\napi_key=OFFLINE_CREDENTIAL", encoding="utf-8")
        (self.project / "allowed/link.py").hardlink_to(self.project / ".env")
        self.git("mv", "private/other.py", "allowed/moved.py")
        files = ["private/other.py", "allowed/moved.py", "allowed/new.py", "allowed/link.py", ".env", "../escape"]
        diff = materials.authorized_diff(self.project, self.root / "topic", files, {"share_files": ["allowed/**"]})
        self.assertIn("new-visible", diff)
        self.assertNotIn("initial-private", diff)
        self.assertNotIn("OFFLINE_CREDENTIAL", diff)
        self.assertNotIn(DENIED[3], diff)
        self.assertFalse(materials.authorized_diff(self.project, self.root / "topic", [".env"], {"share_files": ["**"]}))

    def test_bounded_prompt(self):
        cfg = self.cfg(dict(self.openai, inline_max_chars=3100), self.anthropic)
        topic = services.create_topic(cfg, title="大材料", project_dir=str(self.project),
                                      brief_text="正文" * 100000, include_local=False)
        self.srv.reply = lambda _: '{"summary":"完成","approach":"方案"}'
        o = Orchestrator(topic, log=lambda _: None)
        self.assertTrue(o.invoke("a", "propose", "propose:a", {}, "发言/propose_a.md"))
        prompt = self.prompts()[0]
        self.assertEqual(len(prompt), 3100)
        self.assertIn("正文正文", prompt)
        self.assertIn("已截断", prompt)


    def test_http_400_is_terminal_even_with_orchestrator_retries(self):
        self.srv.status = 400
        cfg = self.cfg(dict(self.anthropic, thinking_mode="adaptive"), call_retries=3)
        topic = services.create_topic(cfg, title="400", project_dir=str(self.project),
                                      brief_text="核查", include_local=False)
        o = Orchestrator(topic, log=lambda _: None)
        for mid in ("a", "b"):
            key = f"propose:{mid}"
            self.assertIsNone(o.invoke(mid, "propose", key, {}, f"发言/{mid}.md"))
            self.assertIn("400", o.st["results"][key]["error"])
        self.assertEqual(len(self.srv.posts), 2)
        self.assertIn("thinking", self.srv.posts[0][2])
        self.assertIn("reasoning_effort", self.srv.posts[1][2])
        self.assertNotIn(KEY, str(o.st))

    def test_dpapi_and_official_default_via_loopback(self):
        # 仅替换已经构造完成的 URL，连同真实请求头和正文发给回环桩。
        mc = dict(self.anthropic, base_url="", api_key_dpapi="fake.xml")
        del mc["api_key_env"]
        self.dpapi.side_effect = None
        self.dpapi.return_value = KEY
        local = magpie.urlopen

        def loopback(req, *, timeout):
            self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
            req.full_url = self.common["base_url"] + "/v1/messages"
            return local(req, timeout=timeout)

        with patch.object(magpie, "urlopen", side_effect=loopback):
            res = self.send(mc)
        self.assertTrue(res.ok, res.error)
        self.assertNotIn(KEY, str(res))
        self.dpapi.assert_called_once_with("fake.xml")
        path, headers, body = self.srv.posts[0]
        self.assertEqual(headers["x-api-key"], KEY)
        self.assertEqual(body["thinking"]["type"], "adaptive")
        self.assertEqual(body["output_config"]["effort"], "high")

    def test_unstaged_move_in_both_directions(self):
        self.files()
        files = ["private/other.py", "allowed/new.py", "allowed/ok.py", "private/new.py"]
        for src, dst in (files[:2], files[2:]):
            (self.project / src).rename(self.project / dst)
        self.assertFalse(materials.authorized_diff(self.project, self.root / "topic", files,
                                                    {"share_files": ["allowed/*.py"]}))

    def test_no_preview_for_non_independent_member_or_unmapped_path(self):
        o = self.start(["allowed/*.py"])
        (self.project / "allowed/ok.py").write_text("changed", encoding="utf-8")
        t = dict(id="T1", owner="w", attempt=2, history=[dict(executor="b", attempt=1),
                 dict(executor="w", attempt=2, touched=["allowed/ok.py"])])
        self.assertFalse(o._preview(t))
        t["history"] = [dict(executor="w", attempt=2, touched=["../allowed/ok.py", "missing/path"])]
        self.assertFalse(o._preview(t))
        self.assertFalse(self.srv.posts)
