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

from gosanke import config, magpie, reports, services, vault, web_security, webui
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

    def test_discussion_preview_plans_each_brain_and_independent_wrap_up(self):
        for critique, peers, expected in [(False, None, 5), (True, None, 7), (True, "all", 7)]:
            over = dict(mode="discuss", brains=["claude", "codex"], chair="claude", finalizer="codex",
                        critique=critique, critique_peers=peers, models={"codex": {"max_calls": 2}})
            p = self.post("topics/preview", self.draft(overrides=over))
            self.assertEqual(p["critique_peers"], peers)
            self.assertEqual(sum(x["expected"] for x in p["call_plan"]), p["discussion_calls"])
            self.assertEqual(p["discussion_calls"], expected)
            self.assertEqual(p["call_plan"][1], dict(member="codex", limit=2, expected=3+int(critique)))
            self.assertFalse(p["start"])
        self.assertFalse(self.local.exists())

    def test_proposal_preview_uses_deliberation_and_estimates_routes(self):
        self.configure_proxy()
        self.cfg["models"]["magpie"]["enabled"] = True
        self.cfg["models"]["codex"].update(model=dict(deliberate="proposal-v2", review="review-v1"),
                                           effort=dict(deliberate="high", review="low"))
        over = dict(mode="discuss", brains=["codex", "magpie"], chair="codex", workers=[])
        with patch.object(magpie, "list_models", return_value=["deepseek-v2"]):
            preview = self.post("topics/preview", self.draft(overrides=over))
        codex, gateway = preview["proposals"]
        self.assertEqual(codex, dict(member="codex", model="proposal-v2", model_source="configured",
                                     effort="high", effort_source="configured"))
        self.assertEqual((gateway["model"], gateway["model_source"]), ("deepseek-v2", "estimated"))
        self.assertNotIn("base_url", str(preview["proposals"]))
        self.assertNotIn(SECRET, str(preview))

    def test_retry_controls_preview_freeze_and_validate(self):
        info = self.get("settings")
        over = dict(call_retries=0, invalid_json_retries=2, max_calls=7)
        p = self.post("topics/preview", self.draft(overrides=over))
        for field, value in over.items():
            self.assertEqual(p[field], value)
        created = self.post("topics", dict(preview_id=p["preview_id"], confirm_new_dir=True), "new-limits")
        t = self.server.api.topic(created["name"])
        for field, value in over.items():
            self.assertEqual(t.config()[field], value)
        self.assertFalse(self.local.exists())
        for key in ("call_retries", "invalid_json_retries"):
            for value in (-1, 4, True, 1.5, "2"):
                self.post("topics/preview", self.draft(overrides={key: value}), status=400)
                self.post("settings/preview", dict(base_revision=info["base_revision"],
                                                    changes={key: value}), status=400)
        self.post("settings/preview", dict(base_revision=info["base_revision"], changes=over))

    def test_follow_up_only_returns_completed_summary_without_session_or_files(self):
        t = self.topic()
        state = t.load_state()
        def request():
            return dict(name=t.dir.name, state_revision=services.actions(t)["state_revision"])
        route = "topics/follow-up"
        old = request()
        self.post(route, old, status=400)
        state.update(phase="done", outcome="partial", sessions=dict(codex=SECRET),
                     results=dict(finalize=dict(ok=True, summary="请复核价格 api_key="+SECRET, raw=SECRET,
                                                data=dict(followups=["验证缓存"]*8)), other=dict(summary=BRIEF)))
        t.save_state(state)
        self.post(route, old, status=409)
        self.post(route, request(), status=403, **{"X-Gosanke-Token": None})
        self.post(route, {**request(), "path": SECRET}, status=400)
        data = self.post(route, request())
        self.assertEqual(set(data), {"ok", "title", "excerpt"})
        self.assertIn("未完全成功", data["excerpt"])
        self.assertEqual(data["excerpt"].count("验证缓存"), 1)
        for sentinel in (SECRET, BRIEF, str(self.project)):
            self.assertNotIn(sentinel, str(data))
        self.assertEqual(state, t.load_state())
        self.assertEqual(len(self.server.topics()), 1)

    def test_report_preview_privacy_and_idempotent_save(self):
        t = self.topic()
        path = "topics/" + urllib.parse.quote(t.dir.name) + "/report"
        before = self.get(path)
        self.assertIn("阶段记录", before["markdown"])
        self.assertFalse(list(t.dir.glob("讨论报告-*.md")))
        state = t.load_state()
        state.update(phase="done", outcome="partial", counters=dict(total=3, members={"claude": 3}),
                     plan=dict(conclusion="综合方案", to_verify=["核对库存"]),
                     call_attempts=[dict(meter=dict(usd=0.12, tokens=24)), dict(retry=1, meter={}),
                                    dict(fix=1, meter=dict(tokens=10))],
                     results=dict(first=dict(member="codex", phase="vote", ok=True, summary="保留意见",
                                             data=dict(vote="amend"), raw=SECRET, usage=dict(total_cost_usd=99)),
                                  finalize=dict(ok=True, phase="finalize", summary="先测试 ![图](https://example.invalid) "
                                                "api_key=private-credential-canary <img>", data=dict(followups=["回访"]))))
        t.save_state(state)
        result = self.get(path)
        body = result["markdown"]
        for item in ("部分完成", "保留意见", "建议修改", "核对库存", "回访", "34 tokens", "0.120000", "2 次没有费用数据",
                     "重试 1 次", "补交 1 次"):
            self.assertIn(item, body)
        for item in (BRIEF, SECRET, str(self.project), "<img>", "![图](", "99.00"):
            self.assertNotIn(item, body)
        self.post(path, {"digest": before["digest"]}, "report-old", status=409)
        request = {"digest": result["digest"]}
        self.post(path, {**request, "path": str(self.project)}, "report-bad", status=400)
        self.post(path, request, "report-unauth", status=403, **{"X-Gosanke-Token": None})
        saved = self.post(path, request, "report-good")
        self.assertEqual(saved, self.post(path, request, "report-good"))
        self.assertEqual(list(t.dir.glob("讨论报告-*.md")), [Path(saved["path"])])
        self.assertEqual(Path(saved["path"]).read_text(encoding="utf8"), body)
        self.assertEqual(state, t.load_state())
        self.assertNotIn("保留意见", self.audit.read_text(encoding="utf8"))

    def test_conclusion_and_report_use_final_evidence_and_keep_duplicate_followup(self):
        t = self.topic()
        state = t.load_state()
        data = dict(to_verify=["检查库存", "检查库存"], followups=["检查库存"],
                    verified_by="评审乙", open_disagreements=[dict(point="先试点", decision="保留", why="成本低",
                                                                  raw=SECRET), "异议 <img> api_key=private-credential-canary"])
        state.update(phase="done", outcome="success", absent={"codex": SECRET},
                     plan=dict(to_verify=["草案旧项"]), results=dict(
                         a=dict(phase="propose", member="claude", ok=True),
                         b=dict(phase="propose", member="codex", ok=False, data=dict(status="blocked")),
                         c=dict(phase="vote", member="claude", ok=True, data=dict(vote="agree", checked=[])),
                         finalize=dict(phase="finalize", ok=True, summary="先试点", data=data)))
        t.save_state(state)
        info = webui.topic_view(t)["conclusion"]
        self.assertEqual(info["proposals"], 1)
        self.assertEqual(info["unchecked"], ["claude"])
        self.assertEqual(info["blocked"], ["codex"])
        self.assertEqual(info["to_verify"], ["检查库存"])
        body = reports.markdown(state, self.cfg)
        self.assertEqual(body.count("检查库存"), 2)
        for phrase in ("待验证", "后续建议", "核对与参与", "评审乙", "保留", "成本低", "同意（未说明核对内容）"):
            self.assertIn(phrase, body)
        for private in ("草案旧项", SECRET, "<img>", "private-credential-canary"):
            self.assertNotIn(private, body)

    def test_proposal_model_and_effort_per_phase_and_source(self):
        mc = dict(interface="codex-cli", model={"deliberate": "proposal-a", "execute": "worker-b"},
                  effort={"deliberate": "high", "execute": "low"})
        self.assertEqual(reports.identity(mc, "execute")["effort"], "low")
        self.assertEqual(reports.identity(mc, "propose")["model"], "proposal-a")
        info = reports.identity(mc, "propose", dict(reported_model="model-c", reported_effort="xhigh"))
        self.assertEqual(info, dict(model="model-c", effort="xhigh", model_source="reported", effort_source="reported"))
        self.assertEqual(reports.identity(dict(interface="agy", model="gemini-4-neon-high"), "propose")["effort"], "high")
        self.assertEqual(reports.identity(dict(interface="agy", model_labels={"low":"Gemini Neon (Low)"},
                                               effort="low"), "propose")["model"], "Gemini Neon (Low)")
        info = reports.identity(dict(interface="magpie", model="pick:abc", access="text", effort="high"),
                                "propose", dict(resolved_model="route/provider-a"))
        self.assertEqual((info["model"], info["effort"], info["model_source"]), ("route/provider-a", "", "selected"))
        self.assertFalse(reports.identity(dict(model="codex"), "propose")["model"])
        self.assertFalse(reports.identity(dict(model="pick:abc"), "propose")["model"])
        self.assertFalse(reports.identity(dict(model="https://invalid?token=abc"), "propose")["model"])

    def test_saved_identity_wins_over_later_edits_and_no_fake_model_on_reuse(self):
        t = self.topic()
        state = t.load_state()
        row = dict(phase="propose", member="claude", ok=True, summary="试点",
                   identity=dict(model="claude-opus-5-5", effort="high", model_source="reported", effort_source="configured"))
        state.update(phase="done", results={"propose:claude":row,
                     "finalize":dict(phase="finalize", ok=True, summary="通过", data=dict(verified_by=["提案：claude（Claude）"]))})
        t.save_state(state)
        self.assertEqual(webui.topic_view(t)["results"][0]["identity"], row["identity"])
        report = reports.markdown(state, dict(models={"claude":dict(model="changed-later")}))
        for word in ("claude-opus-5-5", "思考强度 high", "工具记录"):
            self.assertIn(word, report)
        for word in ("changed-later", "claude（Claude）"):
            self.assertNotIn(word, report)
        self.assertEqual(reports.result_identity(self.cfg, {"member":"claude", "phase":"propose", "reused":True})["effort"], "")

    def test_signature_unavailable_never_sends_raw_diagnostics(self):
        from gosanke import web_api
        with patch("gosanke.cli._doctor_check", return_value=(False, "无法完成签名检查 " + SECRET)):
            response = web_api._connection(self.cfg, "antigravity", "check")
        self.assertEqual(response["evidence"], "signature_unavailable")
        self.assertNotIn(SECRET, str(response))
        self.assertFalse(response["ok"])

    def test_conclusion_fallback_and_old_records(self):
        state = dict(phase="done", outcome="success", plan=dict(to_verify="检查库存",
                     open_disagreements=[None, {"point":"分歧", "raw":SECRET}]),
                     results=dict(finalize=dict(ok=False, summary="无效收尾", data=dict(to_verify=["错误项"]))))
        report = reports.markdown(state, self.cfg)
        self.assertIn("收尾未确认", report)
        self.assertIn("待验证（草案）", report)
        self.assertIn("分歧", report)
        for value in ("错误项", "无效收尾", SECRET):
            self.assertNotIn(value, report)
        state["results"]["finalize"] = dict(ok=True, summary="最终版", data=dict(to_verify=[]))
        self.assertEqual(reports.conclusion(state)["to_verify"], [])

    def test_member_performance_has_known_denominators_and_no_raw_fields(self):
        t = self.topic()
        state = t.load_state()
        state["call_attempts"] = [
            dict(member="claude", returned=False, elapsed_ms=3000, file=SECRET, meter=dict(usd=0, tokens=7)),
            dict(member="claude", returned=True, elapsed_ms=1000, retry=1, meter=dict(usd=0.1)),
            dict(member="claude", fix=1), dict(member="codex", meter=dict(tokens=6)), None]
        t.save_state(state)
        a, b = webui.topic_view(t)["performance"]
        self.assertEqual((a["returned"], a["completed"], a["attempts"], a["average_ms"]), (1, 2, 3, 2000))
        self.assertEqual((a["tokens"], a["priced"], a["usd"], a["retries"], a["fixes"]), (7, 2, 0.1, 1, 1))
        self.assertEqual((b["completed"], b["average_ms"], b["priced"]), (0, None, 0))
        report = reports.markdown(state, self.cfg)
        self.assertIn("返回成功 1/2", report)
        self.assertNotIn(SECRET, str(a) + report)
        self.assertEqual(reports.performance({}), [])

    def test_usage_counts_only_numbers_and_keeps_missing_cost_unknown(self):
        self.assertEqual(reports.meter(dict(total_cost_usd=0, usage=dict(input_tokens=5, output_tokens=4))),
                         dict(usd=0, tokens=9))
        self.assertEqual(reports.meter(dict(total_cost_usd=float("nan"), total_tokens=True, extra=SECRET)), {})
        legacy = reports.usage(dict(results={"a": dict(usage=dict(prompt_tokens=3, completion_tokens=4))}))
        self.assertTrue(legacy["legacy"])
        self.assertEqual((legacy["tokens"], legacy["priced"]), (7, 0))

    def test_welcome_and_demo_require_token_and_empty_body(self):
        for route in ("welcome", "demo"):
            self.post(route, {}, status=403, **{"X-Gosanke-Token": None})
            self.post(route, {}, status=403, Origin="https://example.invalid")
            self.post(route, {"title": BRIEF}, status=400)
        with self.server.api.demo_lock:
            self.post("demo", {}, status=409)

    def test_updates_require_session_and_forbid_source_edits_or_custom_urls(self):
        self.assertFalse(self.get("updates")["supported"])
        with patch("gosanke.updates._fetch", side_effect=AssertionError("network")):
            self.post("updates", {"action": "enable"}, status=403, **{"X-Gosanke-Token": None})
            self.post("updates", {"action": "check"}, status=403, Origin="https://example.invalid")
            self.post("updates", {"action": "check", "url": "https://example.invalid"}, status=400)
            self.post("updates", {"action": "download", "version": "../bad"}, status=400)
            self.post("updates", {"action": "daily"}, status=400)
            self.post("updates", {"action": "enable"}, status=403)
            self.serve(include_local=False)
            self.post("updates", {"action": "check"}, status=403)
        self.assertFalse(self.local.exists())

    def test_welcome_and_demo_are_local_and_do_not_write_settings_or_history(self):
        before = set(self.tmp.rglob("*"))
        for target in ("gosanke.agents.run_process", "gosanke.magpie.api_key", "gosanke.agents.dpapi_secret",
                       "gosanke.magpie.dpapi_secret", "gosanke.orchestrator.make_members", "urllib.request.urlopen"):
            self.enterContext(patch(target, side_effect=AssertionError(target)))
        with patch("tempfile.tempdir", str(self.tmp)):
            info = self.post("welcome", {})
            self.assertEqual(info["brains"], self.cfg["brains"])
            self.assertFalse(info["configured"])
            self.assertFalse(info["read_only"])
            self.assertNotIn(SECRET, str(info))
            self.assertNotIn(str(self.tmp), str(info))
            response = self.post("demo", {})
            report = response["report"]
            self.assertIn("真实模型调用 0 次", response["markdown"])
            self.assertIn("甲 · 4 次", response["markdown"])
            self.assertNotIn("账单", response["markdown"])
        self.assertIn("7 次模拟调用", report)
        self.assertIn("真实模型调用 0 次", report)
        self.assertNotIn(SECRET, report)
        self.assertEqual(set(self.tmp.rglob("*")), before)
        self.local.write_bytes(b"{}")
        self.assertTrue(self.post("welcome", {})["configured"])
        self.serve(include_local=False)
        self.assertTrue(self.post("welcome", {})["read_only"])
        self.assertEqual(self.local.read_bytes(), b"{}")

    def test_first_use_detects_installed_tools_without_loading_catalog_or_credentials(self):
        self.cfg["brains"] = ["claude", "codex"]
        self.cfg["chair"] = "codex"
        self.cfg["chair_fallback"] = ["claude"]
        with patch("gosanke.web_api._magpie_listener", return_value=True), \
                patch("gosanke.web_api.shutil.which", return_value="private-location"), \
                patch.object(magpie, "list_models", side_effect=AssertionError("catalog")), \
                patch("gosanke.agents.run_process", side_effect=AssertionError("CLI")):
            info = self.post("welcome", {})
        self.assertTrue(info["magpie_listener"])
        self.assertTrue(info["tools"]["codex"])
        self.assertEqual(info["tool_types"]["antigravity"], "agy")
        self.assertEqual(info["base_revision"], self.get("settings")["base_revision"])
        self.assertNotIn("private-location", str(info))
        self.assertNotIn(SECRET, str(info))
        self.assertFalse(self.local.exists())

    def test_welcome_and_runner_find_store_codex_with_no_path_or_shell(self):
        from gosanke.agents import CodexMember
        store = self.tmp / "Microsoft Store" / "app" / "resources" / "codex.exe"
        store.parent.mkdir(parents=True)
        store.touch()
        for mid in ("claude", "antigravity"):
            tool = self.tmp / (mid + ".exe")
            tool.touch()
            self.cfg["models"][mid]["exe"] = str(tool)
        with patch("gosanke.agents.shutil.which", return_value=None), \
                patch("gosanke.agents.codex_store_paths", return_value=[str(self.tmp/"missing"), str(store)]), \
                patch("gosanke.agents.run_process", side_effect=AssertionError("no command")):
            info = self.post("welcome", {})
            self.assertEqual(info["tools"], dict(claude=True, codex=True, antigravity=True))
            self.assertNotIn(str(self.tmp), str(info))
            self.assertEqual(CodexMember("codex", {}).find_exe(), str(store))
            self.cfg["models"]["codex"].update(adapter="script", task_script=str(self.tmp/"missing.ps1"))
            self.assertFalse(self.post("welcome", {})["tools"]["codex"])
            (self.tmp/"missing.ps1").touch()
            self.assertTrue(self.post("welcome", {})["tools"]["codex"])
            store.unlink()
            self.assertFalse(self.post("welcome", {})["tools"]["codex"])
        self.assertFalse(self.local.exists())

    def test_restore_third_brain_preserves_chair_workers_and_existing_topics(self):
        self.cfg.update(brains=["claude", "antigravity"], chair="antigravity", chair_fallback=["claude"],
                        workers=["codex"], mode="discuss")
        self.cfg["labor"]["enabled"] = True
        existing = self.topic()
        before = existing.path("config.snapshot.json").read_bytes()
        revision = self.get("settings")["base_revision"]
        ids = ["claude", "antigravity", "codex"]
        p = self.post("settings/preview", dict(base_revision=revision, changes=dict(brains=ids)))
        self.post("settings/save", dict(base_revision=revision, preview_id=p["preview_id"]), "restore-codex")
        settings = self.get("settings")["settings"]
        self.assertEqual(settings["brains"], ids)
        self.assertEqual(settings["workers"], ["codex"])
        self.assertEqual(settings["chair"], "antigravity")
        self.assertEqual(settings["mode"], "discuss")
        self.assertEqual(existing.path("config.snapshot.json").read_bytes(), before)
        self.assertEqual(self.post("topics/preview", self.draft())["discussion_calls"], 10)

    def test_every_supported_interface_can_be_brain_worker_or_both(self):
        from gosanke.agents import make_members
        from gosanke.registry import INTERFACES, ModelRegistry

        models = {
            "chat": dict(interface="openai-api", model="openai-test", base_url="https://api.openai.com/v1",
                         api_key_env="OPENAI_API_KEY", enabled=True),
            "messages": dict(interface="anthropic-api", model="anthropic-test", base_url="https://api.anthropic.com",
                             api_key_env="ANTHROPIC_API_KEY", enabled=True),
            "local": dict(interface="openai-api", model="local:8b", base_url=magpie.OLLAMA_URL,
                          allow_empty_key=True, enabled=True),
            "route": dict(interface="magpie", model="line-a/alpha", base_url=magpie.DEFAULT_URL, enabled=True),
        }
        ids = [*models, "claude", "codex", "antigravity"]
        roles = dict(brains=ids, workers=ids, chair="local", chair_fallback=["route"], mode="discuss",
                     labor={"enabled": True})
        revision = self.get("settings")["base_revision"]
        preview = self.post("settings/preview", dict(base_revision=revision, changes=dict(models=models, **roles)))
        self.post("settings/save", dict(base_revision=revision, preview_id=preview["preview_id"]), "mixed-roles")
        saved = self.get("settings")["settings"]
        self.assertEqual(saved["brains"], ids)
        self.assertEqual(saved["workers"], ids)
        self.assertTrue(saved["labor"]["enabled"])
        self.assertEqual({saved["models"][mid]["interface"] for mid in ids}, set(INTERFACES))
        config_after = self.server.cfg
        for i in range(len(ids)):
            ordered = ids[i:] + ids[:i]
            changes = dict(brains=ordered[:2], workers=ordered[1:], chair=ordered[0], chair_fallback=[ordered[1]])
            result = self.post("topics/preview", self.draft(overrides=changes))
            self.assertEqual(result["brains"], ordered[:2])
            self.assertEqual(result["workers"], ordered[1:])
            self.assertEqual(result["chair"], ordered[0])
            self.assertEqual(result["discussion_calls"], 7)
            effective = config.apply_overrides(config_after, changes)
            reg = ModelRegistry.from_config(effective)
            self.assertEqual(set(reg.participants), set(ids))
            self.assertEqual(set(make_members(effective)), set(ids))
            for mid in models:
                self.assertEqual(reg.models[mid].capabilities, {"text"})
        self.assertFalse(self.server.topics())

    def test_first_use_pair_cannot_overwrite_a_changed_file(self):
        info = self.post("welcome", {})
        changes = dict(mode="discuss", brains=["claude", "codex"], chair="claude",
                       chair_fallback=["codex"], workers=[], finalizer="", labor={"enabled": False})
        p = self.post("settings/preview", dict(base_revision=info["base_revision"], changes=changes))
        self.assertFalse(self.local.exists())
        self.local.write_bytes(b'{"max_calls":45}')
        self.post("settings/save", dict(base_revision=info["base_revision"], preview_id=p["preview_id"]),
                  "first-use-stale", status=409)
        self.assertEqual(self.local.read_bytes(), b'{"max_calls":45}')

    def team_data(self, name="双人核查", **roles):
        members = dict(brains=["claude", "codex"], workers=["codex"], chair="codex",
                       chair_fallback=["claude"], finalizer="claude", reviewers="brains", executors=["codex"])
        return dict(name=name, roles={**members, **roles}, base_revision=self.get("settings")["base_revision"],
                    teams_revision=self.post("settings/teams", {})["teams_revision"])

    def test_team_templates_independent_defaults_and_frozen_topics(self):
        self.cfg["risk"]["block"].append("gemini")
        self.local.write_bytes(b'{"schema_version":2}')
        original = self.get("settings")
        existing = self.topic()
        before = existing.path("config.snapshot.json").read_bytes()
        data = self.team_data()
        result = self.post("settings/teams/save", data, "team-create")
        self.assertEqual(result, self.post("settings/teams/save", data, "team-create"))
        self.assertEqual(self.get("settings"), original)
        self.assertEqual(self.local.read_bytes(), b'{"schema_version":2}')
        saved = self.tmp / "config.local.json.teams.json"
        content = saved.read_bytes()
        self.assertNotIn(SECRET.encode(), content)
        self.assertNotIn(BRIEF.encode(), content)
        self.assertNotIn(b"effort", content)
        self.assertNotIn(b"api_key", content)
        self.assertEqual(self.post("settings/backups", {})["backups"], [])
        self.serve(include_local=False, local_path=self.local)
        self.assertEqual(result, self.post("settings/teams", {}))
        resolved = self.post("settings/teams/resolve", dict(name=data["name"], mode="work",
                             base_revision=data["base_revision"], teams_revision=result["teams_revision"]))
        self.assertEqual(resolved["roles"], data["roles"])
        preview = self.post("topics/preview", self.draft(overrides=resolved["roles"]))
        self.assertEqual(preview["discussion_calls"], 7)
        self.assertEqual(preview["executors"], ["codex"])
        self.assertEqual(preview["reviewers"], ["claude", "codex"])
        created = self.post("topics", dict(preview_id=preview["preview_id"], confirm_new_dir=True), "team-topic")
        t = Topic(self.server.topics()[created["name"]], include_local=False)
        self.assertEqual(t.config()["brains"], ["claude", "codex"])
        self.assertEqual(t.config()["risk"]["block"], ["gemini"])
        self.assertNotIn(data["name"], t.path("config.snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(self.get("settings"), original)
        p = self.post("settings/preview", dict(base_revision=original["base_revision"], changes=resolved["roles"]))
        self.post("settings/save", dict(base_revision=original["base_revision"], preview_id=p["preview_id"]), "team-default")
        self.assertEqual(self.cfg["chair"], "codex")
        self.assertEqual(self.cfg["models"]["claude"]["oauth_token_dpapi"], SECRET)
        self.assertEqual(self.cfg["risk"]["block"], ["gemini"])
        self.assertEqual(saved.read_bytes(), content)
        self.assertEqual(existing.path("config.snapshot.json").read_bytes(), before)
        self.assertEqual(existing.config()["brains"], ["claude", "codex", "antigravity"])

    def test_team_multiple_update_delete_and_conflicts(self):
        first = self.team_data("Pair")
        one = self.post("settings/teams/save", first, "save-pair")
        second = self.team_data("三人", brains=self.cfg["brains"], workers=[], executors=None, reviewers=["claude"])
        two = self.post("settings/teams/save", second, "save-three")
        self.assertEqual([t["name"] for t in two["teams"]], ["Pair", "三人"])
        self.post("settings/teams/save", self.team_data("PAIR"), "duplicate-name", 409)
        self.post("settings/teams/save", dict(second, previous="Pair"), "stale-settings", 409)
        self.post("settings/teams/resolve", dict(name="Pair", mode="work", base_revision=first["base_revision"],
                  teams_revision=one["teams_revision"]), status=409)
        updated = self.post("settings/teams/save", dict(self.team_data("新组合", workers=[]), previous="Pair"), "edit-pair")
        self.assertEqual(updated["teams"][0]["roles"]["workers"], [])
        self.assertEqual(updated["teams"][1], two["teams"][1])
        delete = dict(name="新组合", teams_revision=updated["teams_revision"], base_revision=first["base_revision"])
        last = self.post("settings/teams/delete", delete, "remove-pair")
        self.assertEqual(last["teams"], two["teams"][1:])
        self.assertEqual(self.post("settings/teams/delete", delete, "remove-pair"), last)
        self.post("settings/teams/delete", delete, "again-remove", 409)
        self.assertFalse(self.local.exists())
        audit = self.audit.read_text(encoding="utf-8")
        self.assertIn("teams.save", audit)
        self.assertIn("teams.delete", audit)
        self.assertNotIn("新组合", audit)
        self.assertNotIn(SECRET, audit)

    def test_team_invalid_member_or_changed_interface(self):
        data = self.team_data()
        one = self.post("settings/teams/save", data, "save-team")
        for change, status in (({"enabled": False}, 400), ({"max_calls": 0}, 400), ({"interface": "codex-cli"}, 409)):
            with self.subTest(change=change), patch.dict(self.cfg["models"]["claude"], change):
                rev = self.get("settings")["base_revision"]
                self.post("settings/teams/resolve", dict(name=data["name"], mode="work", base_revision=rev,
                          teams_revision=one["teams_revision"]), status=status)
                self.assertEqual(self.post("settings/teams", {}), one)
        self.local.write_bytes(b"{}")
        self.post("settings/teams/save", dict(data, previous=data["name"], teams_revision=one["teams_revision"]),
                  "stale-base", 409)

    def test_team_mode_specific_and_no_silent_fallback(self):
        data = self.team_data(executors=[])
        one = self.post("settings/teams/save", data, "only-discuss")
        args = dict(name=data["name"], base_revision=data["base_revision"], teams_revision=one["teams_revision"])
        self.assertEqual(self.post("settings/teams/resolve", dict(args, mode="discuss"))["roles"]["executors"], [])
        self.post("settings/teams/resolve", dict(args, mode="work"), status=400)
        self.assertIsNone(self.cfg["executors"])

    def test_team_custom_reviewers_and_model_maintenance(self):
        data = self.team_data(workers=["antigravity"], reviewers=["antigravity"])
        result = self.post("settings/teams/save", data, "custom-review")
        self.cfg["models"]["codex"]["model"] = "updated-model"
        self.cfg["models"]["codex"]["effort"] = "medium"
        request = dict(name=data["name"], base_revision=self.get("settings")["base_revision"],
                       teams_revision=result["teams_revision"], mode="work")
        roles = self.post("settings/teams/resolve", request)["roles"]
        preview = self.post("topics/preview", self.draft(overrides=roles))
        self.assertEqual(preview["reviewers"], ["antigravity"])
        self.assertEqual(preview["executors"], ["codex"])
        self.assertNotIn("models", roles)
        effective = config.apply_overrides(self.cfg, roles)
        self.assertEqual(effective["models"]["codex"]["model"], "updated-model")
        self.assertEqual(effective["models"]["codex"]["effort"], "medium")
        self.assertEqual(effective["policy"], self.cfg["policy"])
        self.assertEqual(effective["max_calls"], self.cfg["max_calls"])

    def test_team_validation_and_read_only(self):
        data = self.team_data()
        for i, change in enumerate(({"risk": {}}, {"models": {}}, {"mode": "work"}, {"policy": "auto"},
                                    {"workers": ["missing"]}, {"workers": ["codex", "codex"]},
                                    {"executors": ["antigravity"]}, {"chair": "missing"}, {"finalizer": "unknown"},
                                    {"brains": ["claude"]}, {"reviewers": ["missing"]})):
            self.post("settings/teams/save", dict(data, roles={**data["roles"], **change}), f"invalid-team-{i}", 400)
        for i, name in enumerate(("", "   ", "x\ny", "x" * 49, "token=private", 4)):
            self.post("settings/teams/save", dict(data, name=name), f"invalid-name-{i}", 400)
        self.post("settings/teams/save", dict(data, path="other"), "team-path", 400)
        self.post("settings/teams/save", data, status=400)
        self.post("settings/teams", {}, status=403, **{"X-Gosanke-Token": "wrong"})
        self.assertEqual(self.post("settings/teams", {})["teams"], [])
        self.serve(include_local=False)
        self.post("settings/teams", {}, status=403)
        self.post("settings/teams/save", data, "forbidden-team", 403)
        self.assertFalse(self.local.exists())
        self.assertFalse((self.tmp / "config.local.json.teams.json").exists())

    def test_team_failed_replace_or_corrupt_store_keeps_existing_file(self):
        self.post("settings/teams/save", self.team_data(), "save-first")
        path = self.tmp / "config.local.json.teams.json"
        before = path.read_bytes()
        with patch("gosanke.services.settings.os.replace", side_effect=OSError):
            self.post("settings/teams/save", self.team_data("另一阵容"), "fail-write", 500)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list(self.tmp.glob("*.tmp")))
        data = self.team_data("另一阵容")
        bad = json.loads(before)
        bad["teams"][0]["roles"]["secret"] = SECRET
        path.write_text(json.dumps(bad), encoding="utf-8")
        content = path.read_bytes()
        self.assertNotIn(SECRET, str(self.post("settings/teams", {}, status=400)))
        self.post("settings/teams/save", data, "bad-store", 400)
        self.assertEqual(path.read_bytes(), content)
        self.assertTrue(self.get("settings")["ok"])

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

    def test_recent_projects_check_each_directory_once_and_revalidate_next_time(self):
        other = self.tmp / "other-project"
        other.mkdir()
        root = Path(self.cfg["record_root"])
        for n, project in enumerate((self.project, other, self.project, other, self.project)):
            path = root / f"history-{n}" / "state.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"project_dir": str(project)}), encoding="utf-8")
            os.utime(path, (1_700_000_000 + n, 1_700_000_000 + n))
        with patch("gosanke.web_api.validate_project_dir", wraps=web_security.validate_project_dir) as check:
            self.assertEqual(self.get("projects")["projects"], [str(self.project), str(other)])
            self.assertEqual(check.call_count, 2)
            other.rmdir()
            self.assertEqual(self.get("projects")["projects"], [str(self.project)])
            self.assertEqual(check.call_count, 4)
        # 同一目录删除后又恢复，不把上次的检查结果当作长期许可。
        other.mkdir()
        self.assertEqual(self.get("projects")["projects"], [str(self.project), str(other)])

    def test_recent_projects_limit_counts_valid_unique_paths(self):
        root = Path(self.cfg["record_root"])
        for n in range(55):
            project = self.tmp / f"project-{n:02d}"
            if n < 53:
                project.mkdir()
            file = root / f"history-{n:02d}" / "state.json"
            file.parent.mkdir(parents=True)
            file.write_text(json.dumps({"project_dir": str(project)}), encoding="utf-8")
            os.utime(file, (1_700_000_000 + n, 1_700_000_000 + n))
        with patch("gosanke.web_api.validate_project_dir", wraps=web_security.validate_project_dir) as check:
            found = self.get("projects")["projects"]
            self.assertEqual(found, [str(self.tmp / f"project-{i:02d}") for i in range(52, 2, -1)])
            self.assertEqual(check.call_count, 52)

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

    def test_model_setup_wizard_validates_without_network_or_secrets(self):
        rev = self.get("settings")["base_revision"]
        examples = [
            ("openai-api", dict(interface="openai-api", model="gpt-demo", base_url="https://api.openai.com/v1",
                                api_key_env="OPENAI_API_KEY", effort="high", enabled=True)),
            ("anthropic-api", dict(interface="anthropic-api", model="claude-demo", base_url="https://api.anthropic.com",
                                   api_key_env="ANTHROPIC_API_KEY", effort="high", enabled=True)),
            ("magpie", dict(interface="magpie", model="pick:deepseek,kimi",
                            base_url="http://127.0.0.1:3425", effort="none", enabled=True)),
            ("codex-cli", dict(interface="codex-cli", model="", effort="high", enabled=True)),
            ("claude-cli", dict(interface="claude-cli", model="", effort="high", enabled=True)),
            ("agy", dict(interface="agy", model="Neon", effort="xhigh", enabled=True)),
        ]
        with (
            patch("gosanke.magpie.list_models", side_effect=AssertionError("wizard must stay offline")),
            patch("gosanke.magpie.api_key", side_effect=AssertionError("wizard must not read keys")),
            patch("gosanke.transports.generate", side_effect=AssertionError("wizard must not generate")),
            patch("gosanke.agents.run_process", side_effect=AssertionError("wizard must not start CLI")),
        ):
            for index, (kind, model) in enumerate(examples):
                with self.subTest(interface=kind):
                    result = self.post("models/validate", dict(base_revision=rev, mid="wizard" + str(index), model=model))
                    self.assertEqual(result["risk_blocks"], [])
                    if kind in ("magpie", "openai-api", "anthropic-api"):
                        self.assertEqual(result["capabilities"], ["text"])
                    else:
                        self.assertEqual(set(result["capabilities"]), {"read", "write", "text", "commands"})
                    self.assertNotIn("preview_id", result)
                    self.assertEqual([row["stage"] for row in result["stages"]],
                                     ["deliberate", "execute", "review", "assist"])
        for index, bad in enumerate((
                dict(interface="openai-api", model="x", base_url="https://api.openai.com/v1/chat/completions",
                     api_key_env="KEY"),
                dict(interface="openai-api", model="x", base_url="https://api.openai.com/v1", api_key_env="sk-live"),
                dict(interface="openai-api", model="x", base_url="http://external.invalid", api_key_env="KEY"),
                dict(interface="openai-api", model="x", base_url="https://api.openai.com/v1", api_key_env="KEY",
                     effort={"default": "unknown"}),
                dict(interface="magpie", model="pick:", base_url="http://127.0.0.1:3425"),
                dict(interface="claude-cli", model="pick:x", effort="high"),
        )):
            self.post("models/validate", dict(base_revision=rev, mid="badwizard" + str(index), model=bad), status=400)
        self.assertFalse(self.local.exists())

    def test_wizard_staged_settings_round_trip(self):
        rev = self.get("settings")["base_revision"]
        model = dict(interface="openai-api", model={"default": "small", "review": "large"},
                     effort={"default": "high", "execute": "medium"}, base_url="https://example.invalid/v1",
                     api_key_env="EXAMPLE_KEY", max_calls=12)
        data = dict(base_revision=rev, mid="newbrain", model=model)
        p = self.post("models/validate", data)
        self.assertEqual([(r["model"], r["effort"]) for r in p["stages"]],
                         [("small", "high"), ("small", "medium"), ("large", "high"), ("small", "high")])
        self.assertNotIn("EXAMPLE_KEY", str(p))
        self.assertFalse(self.local.exists())
        changes = dict(models={"newbrain": model}, brains=["claude", "newbrain"], workers=["newbrain"],
                       chair="newbrain", chair_fallback=["claude"])
        preview = self.post("settings/preview", dict(base_revision=rev, changes=changes))
        self.assertFalse(self.local.exists())
        self.post("settings/save", dict(base_revision=rev, preview_id=preview["preview_id"]), "wizard-save")
        self.assertEqual(self.cfg["models"]["newbrain"]["model"], model["model"])
        self.assertEqual(self.cfg["models"]["newbrain"]["effort"], model["effort"])
        self.assertEqual(self.cfg["workers"], ["newbrain"])
        self.assertEqual(self.cfg["brains"], ["claude", "newbrain"])
        self.post("models/validate", dict(data, mid="another"), status=409)
        self.assertEqual(self.post("topics/preview", self.draft())["discussion_calls"], 7)

    def test_wizard_risk_and_effective_effort(self):
        self.cfg["risk"]["block"].append("gemini")
        rev = self.get("settings")["base_revision"]
        def check(model, status=200):
            return self.post("models/validate", dict(mid="demo", base_revision=rev, model=model), status=status)
        mp = dict(interface="magpie", base_url="http://127.0.0.1:3425", model="gemini-demo", effort="high")
        result = check(mp)
        self.assertTrue(result["risk_blocks"])
        self.assertTrue(all(not x["effort"] for x in result["stages"]))
        self.assertTrue(check(dict(mp, model="auto/demo"))["risk_warnings"])
        self.assertEqual(check(dict(mp, model="pick:deepseek"))["risk_blocks"], [])
        agy = dict(interface="agy", model="Example (High)", effort="high")
        self.assertTrue(all(not x["effort"] for x in check(agy)["stages"]))
        self.assertIn("冲突", check(dict(agy, effort="medium"), 400)["error"])
        other = dict(interface="anthropic-api", model="alpha", base_url="https://example.invalid",
                     effort="high", api_key_env="DEMO_KEY")
        self.assertTrue(all(not x["effort"] for x in check(other)["stages"]))
        self.assertFalse(self.local.exists())

    def test_wizard_rejects_unknown_fields_credentials_and_conflicts(self):
        rev = self.get("settings")["base_revision"]
        model = dict(interface="openai-api", model="alpha", base_url="https://one.invalid/v1", api_key_env="MY_KEY")
        data = dict(base_revision=rev, mid="alpha", model=model)
        for field in ("task_script", "exe", "api_key", "api_key_dpapi", "driver", "access", "share_files", "adapter"):
            error = self.post("models/validate", dict(data, model={**model, field: SECRET}), status=400)
            self.assertNotIn(SECRET, str(error))
        for mid in ("human", "CLAUDE", "bad id", "x" * 33):
            self.post("models/validate", dict(data, mid=mid), status=400)
        self.post("models/validate", data, status=403, **{"X-Gosanke-Token": "wrong"})
        other = dict(model, base_url="https://two.invalid/v1", api_key_env="my_key")
        changes = dict(models={"alpha": model, "beta": other})
        self.post("settings/preview", dict(base_revision=rev, changes=changes), status=400)
        self.cfg["models"]["bound"] = model
        rev = self.get("settings")["base_revision"]
        self.post("models/validate", dict(data, base_revision=rev, model=other), status=400)
        self.assertFalse(self.local.exists())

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

    def test_ollama_catalog_is_opt_in_bounded_and_local(self):
        import io
        self.cfg["risk"]["block"].append("gemini")
        rows = [{"name": "a:7b"}, {"name": "a:7b"}, {"model": "b:1b"}, {"name": "a:cloud"},
                {"name": "other", "remote_host": "remote"}, {"name": "a:8b-cloud"}, None,
                {"name": "vendor/gemini"}, {"name": "sk-private0123456789"}]
        with patch.object(magpie, "urlopen", return_value=io.BytesIO(json.dumps(dict(models=rows)).encode())) as op:
            self.post("models/ollama", {}, status=403, **{"X-Gosanke-Token": None})
            self.post("models/ollama", {"url": "https://example.invalid"}, status=400)
            op.assert_not_called()
            result = self.post("models/ollama", {})
            req = op.call_args.args[0]
            self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/tags")
            self.assertIsNone(req.data)
            self.assertFalse(req.has_header("Authorization"))
            self.assertEqual([x["model"] for x in result["entries"]], ["a:7b", "b:1b", "vendor/gemini"])
            self.assertTrue(result["entries"][-1]["blocked"])
            for body in [b"x" * (2*1024*1024+1), b"{}", b"not json"]:
                op.return_value = io.BytesIO(body)
                self.post("models/ollama", {}, status=502)
        self.assertFalse(self.local.exists())

    def test_ollama_pair_preserves_no_key_and_exact_address(self):
        revision = self.get("settings")["base_revision"]
        model = dict(interface="openai-api", model="demo:8b", base_url=magpie.OLLAMA_URL, allow_empty_key=True)
        def check(mc, status=200):
            return self.post("models/validate", dict(base_revision=revision, mid="ollama1", model=mc), status=status)
        self.assertEqual(check(model)["capabilities"], ["text"])
        check(dict(model, base_url="https://example.invalid"), 400)
        check(dict(model, api_key_env="TEST_KEY"), 400)
        check(dict(model, interface="anthropic-api"), 400)
        models = {"ollama1": model, "ollama2": dict(model, model="demo:3b")}
        changes = dict(brains=list(models), chair="ollama1", chair_fallback=["ollama2"], models=models,
                       mode="discuss", workers=[], labor={"enabled": False})
        p = self.post("settings/preview", dict(base_revision=revision, changes=changes))
        self.post("settings/save", dict(base_revision=revision, preview_id=p["preview_id"]), "local-ollama")
        for mid in models:
            mc = config.read_json(self.local)["models"][mid]
            self.assertEqual(magpie.api_key(mc), "")
            self.assertEqual(self.get("settings")["settings"]["models"][mid]["base_url"], magpie.OLLAMA_URL)
            self.assertEqual(mc["model"], models[mid]["model"])
        self.assertFalse(self.server.topics())

    def test_magpie_first_catalog_uses_only_default_local_gateway(self):
        self.cfg["risk"]["block"].append("gemini")
        names = ["route-a/alpha", "route-b/alpha", "route-a/alpha", "auto/beta", "vendor/gemini",
                 "pick:unused", "https://example.invalid", "sk-private0123456789"]
        with patch.object(magpie, "list_models", return_value=names) as listing, \
                patch.object(magpie, "generate", side_effect=AssertionError("generation")):
            self.post("models/magpie", {}, status=403, **{"X-Gosanke-Token": None})
            for key in ("base_url", "api_key_env", "id", "model"):
                self.post("models/magpie", {key: SECRET}, status=400)
            listing.assert_not_called()
            result = self.post("models/magpie", {})
            listing.assert_called_once_with(dict(interface="magpie", base_url=magpie.DEFAULT_URL, access="text"))
            self.assertNotIn(SECRET, str(result))
            rows = result["entries"]
            self.assertEqual([r["model"] for r in rows], ["route-a/alpha", "route-b/alpha", "auto/beta", "vendor/gemini"])
            self.assertEqual([r["blocked"] for r in rows], [False, False, False, True])
            self.assertEqual(rows[2]["risks"][0]["category"], "auto")
            self.assertFalse(self.local.exists())
            self.serve(include_local=False)
            self.post("models/magpie", {}, status=403)
            self.assertEqual(listing.call_count, 1)

    def test_magpie_catalog_error_and_empty_directory(self):
        with patch.object(magpie, "list_models", side_effect=magpie.GatewayError(SECRET)):
            self.assertNotIn(SECRET, str(self.post("models/magpie", {}, status=502)))
        with patch.object(magpie, "list_models", return_value=[]):
            self.assertEqual(self.post("models/magpie", {})["entries"], [])

    def test_separate_magpie_routes_keep_independent_roles_and_no_fallback(self):
        revision = self.get("settings")["base_revision"]
        routes = ["line-a/same", "line-b/same", "line-b/other"]
        models = {f"magpie{i}": dict(interface="magpie", enabled=True, model=name, display=name,
                                     base_url=magpie.DEFAULT_URL) for i, name in enumerate(routes, 1)}
        with patch.object(magpie, "list_models", side_effect=AssertionError("unexpected lookup")):
            for mid, model in models.items():
                row = self.post("models/validate", dict(base_revision=revision, mid=mid, model=model))
                self.assertEqual(row["capabilities"], ["text"])
                self.assertEqual({s["model"] for s in row["stages"]}, {model["model"]})
            changes = dict(models=models, brains=["magpie1", "magpie2"], workers=["magpie2", "magpie3"],
                           chair="magpie1", chair_fallback=["magpie2"], mode="discuss")
            p = self.post("settings/preview", dict(base_revision=revision, changes=changes))
            self.post("settings/save", dict(base_revision=revision, preview_id=p["preview_id"]), "exact-magpie")
        layer = config.read_json(self.local)
        self.assertEqual(layer["workers"], changes["workers"])
        self.assertEqual(layer["brains"], changes["brains"])
        for mid, model in models.items():
            actual = layer["models"][mid]
            self.assertEqual(actual["access"], "text")
            self.assertEqual(actual["model"], model["model"])
            self.assertEqual(magpie.resolve_model(actual, models=routes).model, actual["model"])
            others = [name for name in routes if name != actual["model"]]
            self.assertFalse(magpie.resolve_model(actual, models=others).model)

    def enroll_desktop(self, mid="sample"):
        self.server.api.credential_exe = self.tmp / "test.exe"
        rev = self.get("settings")["base_revision"]
        mc = dict(interface="openai-api", model="test", base_url="https://example.invalid/v1",
                  use_desktop_key=True, enabled=True)
        self.post("models/validate", dict(mid=mid, model=mc, base_revision=rev))
        preview = self.post("settings/preview", dict(changes={"models": {mid: mc}}, base_revision=rev))
        self.assertNotIn("desktop_key\"", str(preview))
        self.post("settings/save", dict(preview_id=preview["preview_id"], base_revision=rev), "desktop-" + mid)
        return self.cfg["models"][mid]

    def test_desktop_key_auth_and_isolation(self):
        req = dict(mid="sample", action="save", base_revision=self.get("settings")["base_revision"])
        self.post("credentials/manage", req, status=403)
        self.server.api.credential_exe = self.tmp / "test.exe"
        with patch.object(vault, "prompt", side_effect=AssertionError("must not open")):
            self.post("credentials/manage", req, status=403, **{"X-Gosanke-Token": None})
            self.post("credentials/manage", req, status=403, Origin="https://example.invalid")
            for k in ("key", "api_key", "url", "exe", "path", "desktop_key"):
                self.post("credentials/manage", dict(req, **{k: SECRET}), status=400)
            self.post("credentials/manage", dict(req, action="read"), status=400)
            self.post("credentials/manage", dict(req, base_revision="old"), status=409)
            self.post("credentials/manage", req, status=400)
        self.assertFalse(self.local.exists())

    def test_desktop_key_storage_projection_and_stale_dialog(self):
        with patch.object(Path, "home", return_value=self.tmp):
            mc = self.enroll_desktop()
            info = self.get("settings")
            self.assertTrue(info["settings"]["models"]["sample"]["use_desktop_key"])
            self.assertEqual(info["key_states"]["sample"], "missing")
            self.assertNotIn(mc["desktop_key"], str(info))
            self.assertNotIn(mc["desktop_key"], self.audit.read_text(encoding="utf8"))
            req = dict(mid="sample", action="save", base_revision=info["base_revision"])
            with patch.object(vault, "prompt", return_value=None):
                self.assertEqual(self.post("credentials/manage", req)["status"], "cancelled")
            self.assertFalse(vault.exists(mc))
            with patch.object(vault, "prompt", side_effect=[b"encrypted1", b"encrypted2", b""]):
                self.assertEqual(self.post("credentials/manage", req)["status"], "stored")
                self.assertEqual(self.get("settings")["key_states"]["sample"], "stored")
                self.post("credentials/manage", req, status=409)
                self.post("credentials/manage", dict(req, action="replace"))
                self.assertEqual(vault._path(mc).read_bytes(), b"encrypted2")
                self.post("credentials/manage", dict(req, action="remove"))
            self.assertFalse(vault.exists(mc))
            for p in (self.audit, self.local):
                self.assertNotIn(b"encrypted1", p.read_bytes())
            def change(*args):
                self.local.write_bytes(b'{}')
                return b"encrypted3"
            with patch.object(vault, "prompt", side_effect=change):
                self.post("credentials/manage", req, status=409)
            self.assertFalse(vault.exists(mc))

    def test_desktop_key_binding_and_no_ambient_fallback(self):
        with patch.object(Path, "home", return_value=self.tmp):
            mc = self.enroll_desktop()
            ref = self.get("settings")["base_revision"]
            for change in ({"base_url": "https://other.invalid"}, {"desktop_key": mc["desktop_key"]},
                           {"api_key_env": "OTHER_KEY"}, {"use_desktop_key": True}):
                self.post("settings/preview", dict(changes={"models": {"sample": change}}, base_revision=ref), status=400)
            for change in ({"base_url": "https://example.invalid/other"}, {"interface": "anthropic-api"}):
                self.assertNotEqual(vault.binding(mc), vault.binding({**mc, **change}))
            with patch.dict(os.environ, OPENAI_API_KEY=SECRET), self.assertRaises(magpie.GatewayError):
                magpie.api_key(mc)
            with patch.object(vault, "read", return_value=SECRET):
                self.assertEqual(magpie.api_key(mc), SECRET)
            with self.assertRaises(ValueError):
                vault.binding(dict(mc, driver="claude-code"))

    def test_desktop_switch_from_environment_does_not_copy_value(self):
        self.server.api.credential_exe = self.tmp / "test.exe"
        self.cfg["models"]["sample"] = dict(interface="openai-api", model="demo", api_key_env="API_TEST",
                                            base_url="https://example.invalid/v1")
        with patch.dict(os.environ, API_TEST=SECRET):
            rev = self.get("settings")["base_revision"]
            p = self.post("settings/preview", dict(base_revision=rev, changes=dict(models=dict(sample={"use_desktop_key":True}))))
            self.post("settings/save", dict(base_revision=rev, preview_id=p["preview_id"]), "switch-native")
            self.assertEqual(os.environ["API_TEST"], SECRET)
            self.assertFalse(self.cfg["models"]["sample"]["api_key_env"])
            self.assertNotIn(SECRET.encode(), self.local.read_bytes())
            self.assertEqual(self.get("settings")["key_states"]["sample"], "missing")

    def test_verify_directory_denies_unsafe_args_and_omits_details(self):
        self.cfg["models"]["remote"] = dict(interface="openai-api", model="demo", api_key_env="API_TEST",
                                            base_url="https://example.invalid/v1")
        route = "connections/remote/verify"
        with patch.object(magpie, "list_models", return_value=["demo", SECRET]) as lookup:
            self.post(route, {"url": "https://attacker.invalid"}, status=400)
            self.post(route, {}, status=403, **{"X-Gosanke-Token": None})
            lookup.assert_not_called()
            r = self.post(route, {})
            self.assertEqual(r["status"], "listed")
            self.assertNotIn(SECRET, str(r))
        for code, expected in [(401, "unauthorized"), (403, "forbidden"), (404, "no_directory"), (429, "rate_limit"), (500, "unreachable")]:
            with patch.object(magpie, "list_models", side_effect=magpie.GatewayError(SECRET, http_status=code)):
                r = self.post(route, {})
                self.assertEqual(r["status"], expected)
                self.assertNotIn(SECRET, str(r))

    def test_codex_login_status_does_not_expose_cli_output(self):
        with patch("gosanke.web_api.cli._doctor_check", return_value=(True, SECRET)), \
                patch("gosanke.web_api.CodexMember.find_exe", return_value="codex"), \
                patch("gosanke.web_api.run_process") as run:
            for code in (0, 1):
                run.return_value = subprocess.CompletedProcess([], code, SECRET, SECRET)
                run.return_value.timed_out = False
                result = self.post("connections/codex/check", {})
                self.assertEqual(result["ok"], code == 0)
                self.assertEqual(result["evidence"], "codex_auth")
                self.assertNotIn(SECRET, str(result))
                run.assert_called_with(["codex", "login", "status"], timeout=15)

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
