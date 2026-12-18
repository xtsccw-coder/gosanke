"""本地工作台离线契约。真实环回 HTTP，所有可写路径在临时目录。"""
from __future__ import annotations

import concurrent.futures
import http.client
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import zlib
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("GOSANKE_NO_LOCAL_CONFIG", "1")

from gosanke import config, magpie, services, web_security, webui
from gosanke.topic import Topic

SECRET = "private-credential-canary"
BRIEF = "本段议题书与提示词绝不能进入审计日志"


class Workbench(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        # resolve：GitHub 的 Windows 机器上 TEMP 是 8.3 短路径（RUNNER~1），服务端会展开成长路径
        self.tmp = Path(td.name).resolve()
        self.local = self.tmp / "config.local.json"
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.cfg = config.load_config(include_local=False)
        self.cfg.update(record_root=str(self.tmp / "records"), runtime_dir=str(self.tmp / "runtime"),
                        index_file=str(self.tmp / "index.md"))
        self.cfg["models"]["claude"]["oauth_token_dpapi"] = SECRET
        self.serve(include_local=False, local_path=self.local)
        self.audit = self.tmp / "runtime" / "audit.jsonl"

    def configure_proxy(self, *, block=True):
        # 代理和硬阻断是可选的本机配置，不能依赖公开默认附带。
        self.cfg["models"]["magpie"] = dict(interface="magpie", model="pick:deepseek", enabled=False,
                                             adapter="builtin", access="text", base_url=magpie.DEFAULT_URL)
        if block:
            self.cfg["risk"]["block"].append("gemini")

    def serve(self, **kwargs):
        self.server = webui.ObserverServer(("127.0.0.1", 0), self.cfg, **kwargs)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.token = ""
        _, page = self.request("/", raw=True)
        self.bootstrap = re.search(rb'gosanke-bootstrap" content="([a-f0-9]{64})"', page)[1].decode()
        self.token = self.post("session/exchange", {"bootstrap_token": self.bootstrap})["token"]
        self.assertRegex(self.token, "^[a-f0-9]{64}$")

    def request(self, path, data=None, *, headers=None, raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        h = {"Origin": self.origin, "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json; charset=utf-8",
             "X-Gosanke-Token": self.token, **(headers or {})}
        body = data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
        try:
            conn.request("GET" if data is None else "POST", path, body, {k: v for k, v in h.items() if v is not None})
            resp = conn.getresponse()
            payload = resp.read()
            return resp.status, payload if raw else json.loads(payload)
        finally:
            conn.close()

    def post(self, route, data, key=None, status=200, **headers):
        if key:
            headers["Idempotency-Key"] = key
        code, result = self.request("/api/v1/" + route, data, headers=headers)
        self.assertEqual(code, status, (route, result))
        return result

    def get(self, route):
        code, result = self.request("/api/v1/" + route)
        self.assertEqual(code, 200, result)
        self.assertNotIn(SECRET, str(result))
        return result

    def topic(self):
        return services.create_topic(self.cfg, title="离线测试", project_dir=str(self.project),
                                     brief_text=BRIEF, include_local=False)

    def draft(self, **updates):
        return dict(title="本地议题", project_dir=str(self.project), brief_text=BRIEF, **updates)

    def test_isolated_server_never_infers_local_path_from_runtime(self):
        home = self.tmp / "fake-home"
        home.mkdir()
        self.cfg["runtime_dir"] = "~/.gosanke"
        for include, env in ((False, ""), (None, "1")):
            with self.subTest(include_local=include), patch.dict(
                    os.environ, USERPROFILE=str(home), HOME=str(home), GOSANKE_NO_LOCAL_CONFIG=env):
                self.serve(include_local=include)
                self.assertIsNone(self.server.api.local_path)
                with patch("gosanke.services.settings._read", side_effect=AssertionError):
                    state = self.get("settings")
                    self.assertTrue(state["read_only"])
                    self.assertFalse(state["local_config_exists"])
                    rev = state["base_revision"]
                    self.post("settings/preview", dict(base_revision=rev, changes={"max_calls": 50}), status=403)
                    self.post("settings/save", dict(base_revision=rev, preview_id="unused"), "isolated-save", 403)
                self.assertFalse((home / ".gosanke").exists())

    def test_offline_proxy_check_keeps_static_risks_and_refresh_returns_502(self):
        self.configure_proxy()
        self.cfg["models"]["magpie"]["model"] = {
            "default": "pick:other", "review": "gemini-demo", "execute": "warn-me"}
        self.cfg["risk"]["warn"] = ["warn-me"]
        with patch.object(magpie, "list_models", side_effect=magpie.GatewayError(SECRET)) as lookup:
            check = self.post("connections/magpie/check", {})
            self.assertFalse(check["ok"])
            self.assertEqual(check["status"], "unavailable")
            self.assertEqual([r["model"] for r in check["risk_blocks"]], ["gemini-demo"])
            self.assertEqual([r["model"] for r in check["risk_warnings"]], ["warn-me"])
            self.assertNotIn(SECRET, str(check))
            refresh = self.post("connections/magpie/refresh", {}, status=502)
            self.assertEqual(refresh, {"ok": False, "error": "无法连接本地代理，未能刷新模型目录"})
            self.assertEqual(lookup.call_count, 2)

    def test_committed_create_and_approval_keep_success_when_launch_fails(self):
        for code, status in ((5, "busy"), (1, "failed")):
            with self.subTest(status=status), patch.object(
                    services, "start_topic", return_value=services.LaunchResult(code, status, SECRET, 1234)) as start:
                preview = self.post("topics/preview", self.draft())
                create = dict(preview_id=preview["preview_id"], confirm_new_dir=True, start=True)
                created = self.post("topics", create, "create-" + status)
                self.assertEqual(created, self.post("topics", create, "create-" + status))
                t = Topic(self.server.topics()[created["name"]], include_local=False)
                st = t.load_state()
                st.update(phase="await_human", pending_human={"kind": "approve_plan"}, git_safe_point=None)
                t.save_state(st)
                route = "topics/" + urllib.parse.quote(t.dir.name) + "/approve"
                reply = dict(pending_id=services.actions(t)["pending_id"], resume=True)
                approved = self.post(route, reply, "approve-" + status)
                self.assertEqual(approved, self.post(route, reply, "approve-" + status))
                self.assertEqual(t.load_state()["phase"], "execute")
                self.assertEqual(start.call_count, 2)
                for result in (created, approved):
                    self.assertIs(result["ok"], True)
                    self.assertIs(result["launch_ok"], False)
                    self.assertFalse(result["started"])
                    self.assertEqual((result["status"], result["pid"]), (status, 1234))
                    self.assertNotIn(SECRET, str(result))
        rows = [json.loads(line) for line in self.audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["action"], r["result"]) for r in rows], [("topics.create", "ok"), ("approve", "ok")] * 2)

    def test_delete_chair_requires_valid_replacement(self):
        local = {"models": {"leader": {"interface": "claude-cli"}},
                 "brains": [*self.cfg["brains"], "leader"], "chair": "leader"}
        self.local.write_text(json.dumps(local), encoding="utf-8")
        self.cfg.update(config._project(config._merge_layer(config.snapshot_config(self.cfg), local)))
        rev = self.get("settings")["base_revision"]
        delete = {"models": {"leader": None}}
        for chair in ({}, {"chair": "leader"}, {"chair": "unknown"}):
            self.post("settings/preview", dict(base_revision=rev, changes={**delete, **chair}), status=400)
        p = self.post("settings/preview", dict(base_revision=rev, changes={**delete, "chair": "codex"}))
        self.post("settings/save", dict(base_revision=rev, preview_id=p["preview_id"]), "change-chair")
        saved = config.read_json(self.local)
        self.assertEqual(saved["chair"], "codex")
        self.assertNotIn("leader", saved["models"])
        self.assertNotIn("leader", saved["brains"])

    def test_protected_model_cannot_be_rebound_or_deleted(self):
        for field in ("oauth_token_dpapi", "api_key", "oauth_token"):
            # 旧数据可能已含不再允许录入的明文字段，直接验证地址检查，避免被其他校验掩盖。
            with self.subTest(rebind=field):
                model = dict(interface="magpie", base_url="https://original.invalid", **{field: SECRET})
                with self.assertRaisesRegex(ValueError, "改绑"):
                    services.settings.validate_changes({"models": {"old": model}},
                                                       {"models": {"old": {"base_url": "https://other.invalid"}}})
        for field in ("claude_exe", "gateway_conf", "gateway_launcher", "api_key", "oauth_token"):
            with self.subTest(delete=field):
                self.cfg["models"]["old"] = {"interface": "claude-cli", field: SECRET}
                self.local.write_text(json.dumps({"models": {"old": self.cfg["models"]["old"]}}), encoding="utf-8")
                rev = self.get("settings")["base_revision"]
                self.post("settings/preview", dict(base_revision=rev, changes={"models": {"old": None}}), status=400)

    def test_capabilities_and_connections_snapshot_under_lock_then_release(self):
        self.configure_proxy()
        api = self.server.api
        lock = threading.Lock()
        snapshot = config.snapshot_config
        observed = []

        def copy_cfg(cfg):
            observed.append(("snapshot", lock.locked()))
            return snapshot(cfg)

        def probe(cfg):
            observed.append(("query", lock.locked()))
            self.assertIsNot(cfg["models"], self.cfg["models"])
            return {}

        def lookup(mc):
            observed.append(("query", lock.locked()))
            self.assertIsNot(mc, self.cfg["models"]["magpie"])
            return []

        with patch.object(api, "lock", lock), patch.object(config, "snapshot_config", side_effect=copy_cfg), \
                patch.object(services, "capabilities", side_effect=probe), \
                patch.object(magpie, "list_models", side_effect=lookup), \
                patch("gosanke.cli._doctor_check", return_value=(False, "")):
            self.get("capabilities")
            for action in ("check", "refresh"):
                self.post("connections/magpie/" + action, {})
        self.assertEqual(observed, [("snapshot", True), ("query", False)] * 3)

    def test_gates_and_strict_body(self):
        with self.assertRaises(ValueError):
            webui.ObserverServer(("0.0.0.0", 0), self.cfg)
        self.post("session/exchange", {"bootstrap_token": self.bootstrap}, status=403)
        for name, values in {"Host": [f"localhost:{self.port}", "127.0.0.1", "evil.invalid"],
                             "Origin": [None, "null", "http://other.invalid", self.origin + "/"],
                             "Sec-Fetch-Site": ["none", "cross-site", "same-site"],
                             "X-Gosanke-Token": [None, "0" * 64, self.bootstrap],
                             "Content-Type": [None, "text/plain", "application/json; charset=gbk"]}.items():
            for value in values:
                with self.subTest(header=name, value=value):
                    self.post("projects/validate", {}, status=415 if name == "Content-Type" else 403, **{name: value})
        self.post("projects/validate", {"path": str(self.project)}, **{"Sec-Fetch-Site": None})
        self.post("projects/validate", b"x" * (web_security.MAX_BODY + 1), status=413)
        for data in (b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'{"x":1,"x":1}', b'[]', b'{"x":"\xff"}'):
            self.post("projects/validate", data, status=400)
        for route in ("/api/topic", "/api/file", "/api/v1/execute", "/api/v1/topics/anything/run"):
            self.assertEqual(self.request(route, {}, raw=True), (405, b"read-only"))
        self.assertNotIn(b"gosanke-bootstrap", (webui.STATIC / "index.html").read_bytes())

    def test_expiry_and_preview_binding(self):
        sessions = web_security.Sessions()
        with patch("gosanke.web_security.time.monotonic", return_value=0) as now:
            boot = sessions.issue()
            token = sessions.exchange(sessions.issue())["token"]
            now.return_value = 121
            with self.assertRaises(web_security.RequestError):
                sessions.exchange(boot)
            for seconds in range(1200, web_security.ABSOLUTE_TTL, 1200):
                now.return_value = seconds
                sessions.check(token)
            now.return_value = web_security.ABSOLUTE_TTL
            with self.assertRaises(web_security.RequestError):
                sessions.check(token)
            token = sessions.exchange(sessions.issue())["token"]
            now.return_value += web_security.IDLE_TTL + 1
            with self.assertRaises(web_security.RequestError):
                sessions.check(token)
            rev = services.sanitized_settings(self.cfg, self.local)["base_revision"]
            key = services.preview_settings(self.cfg, self.local, base_revision=rev, changes={"max_calls": 32})["preview_id"]
            for path in (self.tmp / "wrong.json", self.local):
                if path == self.local:
                    now.return_value += web_security.PREVIEW_TTL + 1
                with self.assertRaises(web_security.Conflict):
                    services.save_settings(self.cfg, path, base_revision=rev, preview_id=key)
                self.assertFalse(path.exists())

    def test_whitelist_applies_to_global_and_topic(self):
        self.cfg["risk"]["block"].append("gemini")
        self.cfg["models"]["api-example"] = dict(interface="openai-api", model="demo", enabled=False,
                                                  base_url="https://example.invalid/v1", api_key_env="TEST_KEY")
        rev = self.get("settings")["base_revision"]
        forbidden = ("exe claude_exe task_script mail_script record_root runtime_dir index_file gateway_launcher "
                     "gateway_conf oauth_token_dpapi api_key_dpapi api_key token password secret auth_token "
                     "oauth_token authorization verify_signature serial disable_fast_mode _hidden").split()
        bad = [{"notify": {"mail_script": SECRET}}, {"risk": {"block": []}},
               {"models": {"antigravity": {"min_interval_sec": 9}}},
               {"models": {"claude": {"effort": {"exe": "high"}}}},
               {"models": {"claude": {"note": {"api_key": SECRET}}}},
               {"models": {"claude": {"api_key_env": "bad-name=secret"}}},
               {"models": {"api-example": {"base_url": "https://other.invalid"}}},
               {"models": {"new": {"interface": "magpie", "base_url": "https://user:pwd@host.invalid"}}}]
        for name in forbidden:
            bad.extend([{name: SECRET}, {"models": {"codex": {name: SECRET}}}])
        for changes in bad:
            with self.subTest(changes=changes):
                self.post("settings/preview", {"base_revision": rev, "changes": changes}, status=400)
                self.post("topics/preview", self.draft(overrides=changes), status=400)
        self.assertFalse(self.local.exists())

    def test_atomic_save_conflict_and_replay(self):
        before = json.dumps({"members": {"claude": {"oauth_token_dpapi": SECRET}}}).encode()
        self.local.write_bytes(before)
        rev = self.get("settings")["base_revision"]
        changes = {"team_name": "四方", "models": {"claude": {"effort": {"assist": "low"}},
                   "four": {"interface": "openai-api", "model": "four", "api_key_env": "TEST_KEY",
                            "base_url": "https://example.invalid/v1", "share_files": ["src/*.py"]}},
                   "brains": [*self.cfg["brains"], "four"], "workers": ["four"], "max_calls": 50,
                   "risk": {"warn": ["test"], "block": [*self.cfg["risk"]["block"], "more"]}}
        with patch.dict(os.environ, TEST_KEY=SECRET):
            preview = self.post("settings/preview", {"base_revision": rev, "changes": changes})
            self.assertEqual(preview["scope"], "future_topics")
            self.assertNotIn(SECRET, str(preview))
            self.assertEqual(self.local.read_bytes(), before)
            save = dict(preview_id=preview["preview_id"], base_revision=rev)
            self.post("settings/save", save, status=400)
            self.post("settings/save", save, "bad", 400)
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: self.post("settings/save", save, "settings-001"), range(4)))
            self.assertTrue(all(r == results[0] for r in results))
            state = self.get("settings")
        self.assertEqual(state["base_revision"], results[0]["base_revision"])
        self.assertNotEqual(state["base_revision"], rev)
        self.assertEqual(state["settings"]["team_name"], "四方")
        self.assertEqual(state["settings"]["models"]["four"]["api_key_env"], "TEST_KEY")
        self.assertEqual([p.read_bytes() for p in self.tmp.glob("*.bak.*")], [before])
        self.assertIn(SECRET, self.local.read_text(encoding="utf-8"))
        self.assertFalse(list(self.tmp.glob("*.tmp")))
        reloaded = config._merge_layer(config._load_global(include_local=False), config.read_json(self.local))
        self.assertEqual(reloaded["brains"], self.cfg["brains"])
        self.post("settings/save", {}, "settings-001", 409)
        self.post("topics", save, "settings-001", 409)
        self.post("settings/preview", {"base_revision": rev, "changes": changes}, status=409)
        rev = state["base_revision"]
        p = self.post("settings/preview", {"base_revision": rev, "changes": {"models": {"four": None}}})
        self.local.write_bytes(b"{}")
        self.post("settings/save", dict(preview_id=p["preview_id"], base_revision=rev), "settings-002", 409)
        self.assertEqual(self.local.read_bytes(), b"{}")
        self.assertNotIn(SECRET, self.audit.read_text(encoding="utf-8"))

    def test_add_disable_delete_and_failed_replace(self):
        def preview(changes):
            rev = self.get("settings")["base_revision"]
            p = self.post("settings/preview", dict(base_revision=rev, changes=changes))
            return dict(preview_id=p["preview_id"], base_revision=rev)

        model = dict(interface="anthropic-api", model="example-model", api_key_env="EXAMPLE_KEY",
                     thinking_mode="budget", effort_budgets={"high": 2048}, effort="high", note="备选")
        self.post("settings/save", preview({"models": {"extra": model}, "workers": ["extra"]}), "add-model")
        self.assertTrue(self.cfg["models"]["extra"]["enabled"])
        change = preview({"models": {"extra": {"enabled": False}}})
        old = self.local.read_bytes()
        with patch("gosanke.services.settings.os.replace", side_effect=OSError):
            self.post("settings/save", change, "failed-replace", 500)
        self.assertEqual(old, self.local.read_bytes())
        self.assertFalse(list(self.tmp.glob("*.tmp")))
        self.post("settings/save", change, "turn-off")
        self.assertFalse(self.cfg["models"]["extra"]["enabled"])
        self.post("settings/save", preview({"models": {"extra": None}}), "delete-model")
        self.assertNotIn("extra", self.cfg["models"])
        self.assertNotIn("extra", config.read_json(self.local)["models"])
        self.assertEqual(self.cfg["workers"], [])

    def test_executor_settings_and_topic_preview(self):
        self.local.write_text('{"members": {"codex": {}}}', encoding="utf-8")
        rev = self.get("settings")["base_revision"]
        for ids in ([], "codex", ["missing"], ["human"]):
            self.post("settings/preview", dict(base_revision=rev, changes={"executors": ids}), status=400)
        p = self.post("settings/preview", dict(base_revision=rev, changes={"executors": ["codex"]}))
        self.assertIn("executors", [change["path"] for change in p["changes"]])
        self.post("settings/save", dict(preview_id=p["preview_id"], base_revision=rev), "save-executors")
        local = config.read_json(self.local)
        self.assertEqual(local["schema_version"], 2)
        self.assertNotIn("members", local)
        self.assertEqual(self.get("settings")["settings"]["executors"], ["codex"])
        self.assertEqual(self.post("topics/preview", self.draft())["executors"], ["codex"])
        for ids, expected in ((["claude"], ["claude"]), (None, self.cfg["brains"])):
            preview = self.post("topics/preview", self.draft(overrides={"executors": ids}))
            self.assertEqual(preview["executors"], expected)
        self.post("topics/preview", self.draft(overrides={"executors": []}), status=400)
        self.assertEqual(self.cfg["executors"], ["codex"])

    def test_legacy_worker_remains_text_after_reload(self):
        local = {"labor": {"enabled": True, "workers": [{"id": "mp", "kind": "magpie", "model": "demo"}]}}
        self.local.write_text(json.dumps(local), encoding="utf-8")
        base = config.snapshot_config(self.cfg)
        self.cfg.update(config._project(config._merge_layer(base, local)))
        rev = self.get("settings")["base_revision"]
        p = self.post("settings/preview", dict(base_revision=rev, changes={"models": {"mp": {"model": "other"}}}))
        self.post("settings/save", dict(base_revision=rev, preview_id=p["preview_id"]), "legacy-save")
        reloaded = config._merge_layer(base, config.read_json(self.local))
        self.assertEqual(reloaded["models"]["mp"]["access"], "text")
        self.assertEqual(reloaded["workers"], ["mp"])
        self.assertEqual(reloaded["_migrated_workers"], ["mp"])
        self.assertEqual(self.cfg["_migrated_workers"], ["mp"])

    def test_directory_and_recent(self):
        for target in (Path(self.tmp.anchor), Path.home(), Path(os.environ["WINDIR"])):
            self.post("projects/validate", {"project_dir": str(target)}, status=400)
        for name in (".ssh", ".aws", ".gnupg", ".claude", ".codex", ".gemini", ".gosanke",
                     "AppData/Local/Google", "AppData/Roaming/Microsoft/Credentials"):
            target = self.tmp / name / "nested"
            target.mkdir(parents=True)
            with self.assertRaises(ValueError):
                web_security.validate_project_dir(str(target), [target])
        self.assertTrue(self.post("projects/validate", {"path": str(self.project)})["requires_confirmation"])
        self.topic()
        self.topic()
        self.assertEqual(self.get("projects")["projects"], [str(self.project)])
        self.assertTrue(self.post("projects/validate", {"project_dir": str(self.project)})["known_recent"])
        p = self.post("topics/preview", self.draft())
        self.assertFalse(p["requires_new_dir_confirmation"])
        self.post("topics", {"preview_id": p["preview_id"]}, "create-001")

    def test_create_start_audit_and_snapshot(self):
        preview = self.post("topics/preview", self.draft(mode="discuss", max_calls=18))
        self.assertIn("gosanke new", preview["cli_command"])
        self.assertNotIn(BRIEF, str(preview))
        self.assertTrue(preview["requires_new_dir_confirmation"])
        data = {"preview_id": preview["preview_id"]}
        self.post("topics", data, "no-confirm", 400)
        self.post("topics", dict(data, confirm_new_dir=1), "bad-confirm", 400)
        data.update(confirm_new_dir=True, start=True, idempotency_key="create-once")
        with patch.object(services, "start_topic", return_value=services.LaunchResult(0, "running", SECRET, 4321)) as run:
            result = self.post("topics", data)
            self.assertEqual(result, self.post("topics", data))
            run.assert_called_once()
        self.assertTrue(result["started"])
        self.assertEqual(result["pid"], 4321)
        self.assertEqual(len(self.server.topics()), 1)
        self.cfg["team_name"] = "后来改名"
        self.cfg["models"]["claude"]["oauth_token_dpapi"] = "second-canary"
        frozen = self.get("topics/" + urllib.parse.quote(result["name"]) + "/settings")
        self.assertIn("team_name", frozen["config_summary"])
        self.assertNotIn("second-canary", str(frozen))
        self.assertEqual(frozen["snapshot"]["max_calls"], 18)
        log = self.audit.read_text(encoding="utf-8")
        for value in (self.token, self.bootstrap, SECRET, BRIEF, "X-Gosanke-Token", "bootstrap_token"):
            self.assertNotIn(value, log)
        rows = [json.loads(line) for line in log.splitlines()]
        self.assertEqual(sum(r["result"] == "ok" for r in rows), 1)
        self.assertEqual(rows[-1]["pid"], 4321)
        self.assertEqual(set(rows[-1]), set("time operation_id idempotency_key source action topic before_phase "
                                            "after_phase config_revision changed_fields result pid".split()))

    def test_public_proxy_preview_warns_without_blocking(self):
        self.configure_proxy(block=False)
        for name in ("gemini-test", "auto/demo", "openai/demo"):
            with self.subTest(model=name):
                draft = self.draft(workers=["magpie"], models={"magpie": {"enabled": True, "model": name}})
                preview = self.post("topics/preview", draft)
                self.assertFalse(preview["risk_blocks"])
                self.assertEqual([hit["model"] for hit in preview["risk_warnings"]], [name])

    def test_block_and_stale_preview(self):
        self.configure_proxy()
        draft = self.draft(workers=["magpie"], models={"magpie": {"enabled": True, "model": "gemini-test"}})
        p = self.post("topics/preview", draft)
        self.assertTrue(p["risk_blocks"])
        self.post("topics", {"preview_id": p["preview_id"], "confirm_new_dir": True}, "blocked-1", 422)
        self.assertFalse(self.server.topics())
        p = self.post("topics/preview", self.draft())
        self.cfg["max_calls"] += 1
        self.post("topics", {"preview_id": p["preview_id"], "confirm_new_dir": True}, "expired-1", 409)
        self.assertFalse(self.server.topics())

    def test_decisions_and_resume(self):
        for action, kind in (("approve", "approve_plan"), ("reject", "approve_plan"), ("answer", "questions"),
                             ("skip", "approve_task"), ("revive", None), ("cancel", None)):
            with self.subTest(action=action):
                t = self.topic()
                st = t.load_state()
                if kind:
                    st.update(phase="await_human", pending_human={"kind": kind, "task": "T1", "text": "确认"},
                              git_safe_point=None, tasks={"T1": {"id": "T1", "status": "pending"}})
                else:
                    st.update(absent={"codex": "缺席"})
                t.save_state(st)
                route = "topics/" + urllib.parse.quote(t.dir.name) + "/"
                version = "pending_id" if kind else "state_revision"
                actions = self.get(route + "actions")
                self.assertIn(action, actions["actions"])
                data = {version: actions[version]}
                if action in ("reject", "answer"):
                    data["text"] = BRIEF
                self.post(route + action, {}, "missing-" + action, 400)
                st["revision"] += 1
                t.save_state(st)
                self.post(route + action, data, "expired-" + action, 409)
                self.assertEqual(t.load_state(), st)
                data[version] = self.get(route + "actions")[version]
                data["resume"] = True
                with patch.object(services, "start_topic", return_value=services.LaunchResult(0, "running", "", 123)) as run:
                    result = self.post(route + action, data, "current-" + action)
                    self.assertEqual(self.post(route + action, data, "current-" + action), result)
                    self.assertEqual(run.call_count, int(action != "cancel"))
                self.assertNotEqual(result["state_revision"], data[version])
        self.assertNotIn(BRIEF, self.audit.read_text(encoding="utf-8"))

    def test_start_respects_other_process(self):
        t = self.topic()
        probe = """
import sys
from pathlib import Path
from gosanke.winutil import NamedMutex, topic_mutex_name
lock = NamedMutex(topic_mutex_name(Path(sys.argv[1]), 'launch'))
print(lock.acquire(0), flush=True)
sys.stdin.readline()
lock.close()
"""
        with subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-c", probe, str(t.dir)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as p:
            try:
                self.assertEqual(p.stdout.readline().strip(), b"True")
                route = "topics/" + urllib.parse.quote(t.dir.name) + "/start"
                with patch("gosanke.services.launch._start_locked", side_effect=AssertionError) as spawn:
                    result = self.post(route, {}, "start-busy", 409)
                    self.assertEqual(result["status"], "busy")
                    self.assertFalse(result["ok"])
                    spawn.assert_not_called()
            finally:
                p.communicate(b"release\n", timeout=10)

    def test_connections_have_no_arbitrary_target_or_inference(self):
        self.configure_proxy()
        self.assertIn("features", self.get("capabilities"))
        with patch("gosanke.magpie.list_models", return_value=["safe", "gemini"]) as lookup, \
                patch("gosanke.cli._doctor_check", return_value=(True, SECRET)) as check, \
                patch("gosanke.transports.generate") as generate:
            self.assertEqual(self.post("connections/magpie/refresh", {})["models"], ["safe", "gemini"])
            self.post("connections/claude/refresh", {})
            lookup.assert_called_once_with(self.cfg["models"]["magpie"])
            self.assertNotIn(SECRET, str(self.post("connections/claude/check", {})))
            check.assert_called_once()
            for action in ("refresh", "check"):
                self.post("connections/unknown/" + action, {}, status=404)
                self.post("connections/claude/" + action, {"url": "https://invalid.invalid"}, status=400)
            generate.assert_not_called()

    def test_roster_and_history(self):
        self.cfg = config._project(config._merge_layer(config.snapshot_config(self.cfg), {
            "models": {"four": {"interface": "claude-cli", "display": "四号", "max_calls": 9}},
            "brains": [*self.cfg["brains"], "four"], "workers": ["four"]}))
        t = self.topic()
        st = t.load_state()
        st.update(counters={"total": 5, "members": {"four": 3, "labor:four": 2}},
                  roster=[{"id": "four", "display": "历史四号", "exe": SECRET}])
        t.save_state(st)
        view = webui.topic_view(t)
        self.assertEqual(len(view["brains"]), 4)
        self.assertEqual(view["workers"], ["four"])
        self.assertEqual(view["counters"], {"total": 5, "members": {"four": 5}})
        four, = [row for row in view["roster"] if row["id"] == "four"]
        self.assertEqual(four["roles"], ["brain", "worker"])
        self.assertEqual(four["display"], "历史四号")
        self.assertNotIn(SECRET, str(view))
        t.path("run.log").write_text("[2026-01-01 01:00:00] 旧名 [four] · 执行：开始\n", encoding="utf-8")
        self.assertEqual(webui.in_flight(t, view["members"])[0]["member"], "four")
        t.path("config.snapshot.json").unlink()
        st.pop("roster")
        t.save_state(st)
        self.assertEqual(len(webui.topic_view(t)["brains"]), 3)

    def test_file_boundary(self):
        t = self.topic()

        def read(name):
            return self.request("/api/file?" + urllib.parse.urlencode({"name": t.dir.name, "path": name}))

        for name in ("config.local.json", ".env.test.txt", "credentials.json", "api_key.txt", "发言/secret.md",
                     "执行/id_rsa.txt", "计划/passwords.md", "审查/token.log"):
            t.path(name).write_text(SECRET, encoding="utf-8")
            self.assertEqual(read(name)[0], 404)
        for name in ("议题.md", "账本.md", "state.json", "config.snapshot.json"):
            code, doc = read(name)
            self.assertEqual(code, 200)
            self.assertNotIn(SECRET, str(doc))
        outside = self.tmp / "outside.md"
        outside.write_text(SECRET, encoding="utf-8")
        t.path("link.md").hardlink_to(outside)
        self.assertEqual(read("link.md")[0], 404)
        target = self.tmp / ".ssh"
        target.mkdir()
        (target / "demo.md").write_text(SECRET, encoding="utf-8")
        junction = t.path("outside")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        "New-Item -ItemType Junction -Path $env:LINK_PATH -Target $env:TARGET_PATH -ErrorAction Stop"],
                       env=dict(os.environ, LINK_PATH=str(junction), TARGET_PATH=str(target)),
                       creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, check=True, timeout=10)
        self.assertEqual(read("outside/demo.md")[0], 404)
        with self.assertRaises(ValueError):
            web_security.validate_project_dir(str(junction), [])
        for name in ("结论.md", "计划/plan_v1.json", "发言/一.md", "力工/a.txt", "执行/b.md", "审查/c.md"):
            t.path(name).write_text("ok", encoding="utf-8")
            self.assertEqual(read(name)[1]["text"], "ok")


    def test_p1_read_only_posts_require_session_origin_and_whitelist(self):
        for route, body in (("settings/backups", {}),
                            ("settings/restore-preview", {"base_revision": "x", "backup_id": "x"}),
                            ("models/preview", {"id": "antigravity", "model": "Neon"})):
            with self.subTest(route=route):
                self.post(route, body, status=403, **{"X-Gosanke-Token": None})
                self.post(route, body, status=403, Origin="https://example.invalid")
                self.post(route, {**body, "path": "../config.json"}, status=400)
                self.assertEqual(self.request("/api/v1/" + route)[0], 404)
        self.assertFalse(self.local.exists())

    def test_backup_preview_filters_links_secrets_and_protected_fields(self):
        old = {"max_calls": 57, "models": {"claude": {"effort": "low", "exe": SECRET,
                "oauth_token_dpapi": SECRET}}, "runtime_dir": SECRET, "risk": {"block": []}}
        backup = self.tmp / "config.local.json.bak.abcdefgh"
        backup.write_text(json.dumps(old), encoding="utf-8")
        self.local.write_text("{}", encoding="utf-8")
        self.cfg["risk"]["block"] = ["blocked"]
        (self.tmp / "config.local.json.bak.12345678").hardlink_to(self.local)
        (self.tmp / "other.bak.abcdefgh").write_text(SECRET, encoding="utf-8")
        (self.tmp / "config.local.json.bak.abcdefgh.txt").write_text(SECRET, encoding="utf-8")
        # 去掉测试硬链接，确保正常配置可以读取。备份列表也不能读出链接目标。
        listing = self.post("settings/backups", {})
        self.assertNotIn(SECRET, str(listing))
        row, = listing["backups"]
        self.assertEqual(set(row), {"backup_id", "modified", "size"})
        (self.tmp / "config.local.json.bak.12345678").unlink()
        rev = self.get("settings")["base_revision"]
        body = dict(backup_id=row["backup_id"], base_revision=rev)
        for bad, status in (("../other", 400), (str(backup), 400), ("f" * 64, 409)):
            self.post("settings/restore-preview", dict(body, backup_id=bad), status=status)
        self.post("settings/restore-preview", dict(body, base_revision="stale"), status=409)
        p = self.post("settings/restore-preview", body)
        self.assertNotIn(SECRET, str(p))
        self.assertEqual({x["path"] for x in p["changes"]}, {"max_calls", "models.claude.effort"})
        self.assertEqual(self.local.read_bytes(), b"{}")
        self.post("settings/save", {"base_revision": rev, "preview_id": p["preview_id"]}, "backup-restore")
        self.assertEqual(self.cfg["max_calls"], 57)
        self.assertEqual(self.cfg["models"]["claude"]["oauth_token_dpapi"], SECRET)
        self.assertEqual(self.cfg["risk"]["block"], ["blocked"])
        self.assertNotIn(SECRET, self.local.read_text(encoding="utf-8"))
        self.assertIn("settings.save", self.audit.read_text(encoding="utf-8"))
        backup.write_text("{}", encoding="utf-8")
        self.post("settings/restore-preview", body, status=409)

    def test_backup_isolation_and_invalid_content(self):
        self.serve(include_local=False)
        self.post("settings/backups", {}, status=403)
        self.post("settings/restore-preview", {}, status=403)
        self.serve(include_local=False, local_path=self.local)
        path = self.tmp / "config.local.json.bak.abc_1234"
        for raw in (b"[]", b"{", b'{"max_calls":-1}'):
            path.write_bytes(raw)
            row, = self.post("settings/backups", {})["backups"]
            self.post("settings/restore-preview", dict(backup_id=row["backup_id"],
                      base_revision=self.get("settings")["base_revision"]), status=400)
        self.assertFalse(self.local.exists())

    def test_agy_preview_uses_actual_args_and_rejects_conflicts(self):
        self.cfg["models"]["antigravity"]["model_labels"] = {"medium": "Verified alias"}
        data = dict(id="antigravity", model="Neon", effort={"execute": "medium", "review": "high"})
        with patch("gosanke.agents.run_process") as run:
            stages = self.post("models/preview", data)["stages"]
            self.assertEqual(next(x for x in stages if x["stage"] == "execute")["model"], "Verified alias")
            self.assertEqual(next(x for x in stages if x["stage"] == "review")["effort"], "high")
            obj = dict(model="Neon (XHigh)", effort="low")
            self.post("models/preview", dict(id="antigravity", **obj), status=400)
            self.post("topics/preview", self.draft(models={"antigravity": obj}), status=400)
            self.post("models/preview", dict(data, model_labels={}), status=400)
            self.post("models/preview", dict(data, id="claude"), status=404)
            self.post("models/preview", dict(data, id="unknown"), status=404)
            self.assertEqual(self.post("models/preview", dict(id="", model="Neon (XHigh)",
                             effort="xhigh"))["stages"][0]["effort"], "")
            run.assert_not_called()

    def test_pick_preview_risks_and_launch_recheck(self):
        self.configure_proxy()
        self.cfg["models"]["magpie"]["enabled"] = True
        self.cfg["workers"] = ["magpie"]
        data = {"id": "magpie", "model": "pick:gemini,deepseek"}
        with patch.object(magpie, "list_models", return_value=["gemini-a", "deepseek-v1"]) as lookup:
            self.post("models/preview", dict(data, base_url="https://other.invalid"), status=400)
            lookup.assert_not_called()
            p = self.post("models/preview", data)
            self.assertEqual(p["matches"][0]["model"], "deepseek-v1")
            lookup.return_value = ["gemini-a"]
            self.assertTrue(self.post("models/preview", data)["risk_blocks"])
            lookup.return_value = ["openai/deepseek"]
            p = self.post("topics/preview", self.draft(start=True))
            self.assertTrue(p["risk_warnings"])
            self.assertEqual(p["matches"][0]["model"], "openai/deepseek")
            lookup.return_value = ["deepseek-v2"]
            self.post("topics", dict(preview_id=p["preview_id"], confirm_new_dir=True), "pick-change", 409)
            lookup.side_effect = magpie.GatewayError(SECRET)
            self.assertNotIn(SECRET, str(self.post("models/preview", data, status=502)))
            p = self.post("topics/preview", self.draft(start=True))
            self.post("topics", dict(preview_id=p["preview_id"], confirm_new_dir=True), "pick-offline", 422)
            self.assertFalse(self.server.topics())

    def test_pick_lookup_does_not_hold_preview_lock_or_sign_stale_settings(self):
        self.configure_proxy()
        self.cfg["models"]["magpie"]["enabled"] = True
        self.cfg["workers"] = ["magpie"]
        api = self.server.api

        def change_during_lookup(mc):
            if not api.lock.acquire(timeout=1):
                raise AssertionError("目录查询不应持有写锁")
            try:
                self.cfg["max_calls"] += 1
            finally:
                api.lock.release()
            return ["deepseek-v1"]

        with patch.object(api, "lock", threading.Lock()), patch.object(magpie, "list_models",
                                                                         side_effect=change_during_lookup):
            self.post("topics/preview", self.draft(), status=409)
        self.assertFalse(api.previews.items)

    def test_provider_catalogue_read_only_and_no_key_echo(self):
        for interface, path in (("openai-api", "/models"), ("anthropic-api", "/v1/models")):
            self.cfg["models"]["remote"] = dict(interface=interface, model="old", base_url="https://example.invalid",
                                                  api_key_env="TEST_KEY")
            with patch.object(magpie, "_request", return_value=({"data": [{"id": "test"}, {"id": SECRET}]},
                              SECRET)) as req:
                result = self.post("connections/remote/refresh", {})
                self.assertEqual(result["models"], ["test"])
                self.assertEqual(req.call_args.args[1], path)
                self.assertNotIn("body", req.call_args.kwargs)
                self.post("connections/remote/refresh", {"model": "target"}, status=400)

    def test_command_omits_schema_without_mutating_preview(self):
        p = self.post("topics/preview", dict(self.draft(max_calls=19), title="O'Brien"))
        self.assertNotIn("schema_version", p["cli_command"])
        self.assertIn("'O''Brien'", p["cli_command"])
        self.assertIn("--set 'max_calls=19'", p["cli_command"])
        self.post("topics", dict(preview_id=p["preview_id"], confirm_new_dir=True), "without-schema")
        topic, = self.server.topics().values()
        self.assertEqual(config.read_json(topic / "config.json")["schema_version"], 2)

    def test_budget_and_arbitration_use_versioned_decision_service(self):
        for kind, reply, phase in (("budget", "7", "propose"), ("escalation", "A", "execute"),
                                   ("escalation", "B", "synthesize")):
            t = self.topic()
            st = t.load_state()
            st.update(phase="await_human", pending_human={"kind": kind, "options": ["A. chair", "B. alternative"]},
                      git_safe_point=None)
            t.save_state(st)
            route = "topics/" + urllib.parse.quote(t.dir.name) + "/answer"
            body = {"pending_id": services.actions(t)["pending_id"]}
            key = kind + "-reply-" + reply
            self.post(route, dict(body, text="0" if kind == "budget" else "Z"), key + "-bad", 400)
            result = self.post(route, dict(body, text=reply), key)
            self.assertEqual(result["phase"], phase)
            self.post(route, dict(body, text=reply), key + "-stale", 409)
            if kind == "budget":
                self.assertEqual(t.load_state()["max_calls"], st["max_calls"] + 7)


class Icon(unittest.TestCase):
    def test_png_in_ico(self):
        raw = (webui.STATIC / "icon.ico").read_bytes()
        self.assertEqual(struct.unpack_from("<HHH", raw), (0, 1, 7))
        end = 6 + 7 * 16
        for i, n in enumerate((16, 24, 32, 48, 64, 128, 256)):
            w, h, _, _, planes, bits, length, offset = struct.unpack_from("<BBBBHHII", raw, 6 + 16 * i)
            self.assertEqual((w or 256, h or 256, planes, bits, offset), (n, n, 1, 32, end))
            end = offset + length
            png = raw[offset:end]
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(struct.unpack_from(">II", png, 16), (n, n))
            size = struct.unpack_from(">I", png, 33)[0]
            self.assertEqual(len(zlib.decompress(png[41:41 + size])), n * (4 * n + 1))
        self.assertEqual(end, len(raw))
