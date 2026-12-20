"""第 1 步离线回归。真实子进程只运行 Python 互斥量探针，不调用任何模型。"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from gosanke import cli, config, services
from gosanke.agents import AntigravityMember, CallSpec, CodexMember, make_members
from gosanke.labor import LaborPool
from gosanke.orchestrator import Orchestrator
from gosanke.registry import EFFORTS, ModelRegistry
from gosanke.topic import Topic
from gosanke.winutil import ProcResult


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="gosanke_step1_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / "config.json"
        self.local = self.root / "config.local.json"
        self.project = self.root / "project"
        self.project.mkdir()
        self.raw = config.read_json(config.ROOT / "config.json")
        # 迁移回归需要 v1 输入，不能将旧角色字段直接写进公开 v2 配置。
        self.raw["members"] = self.raw.pop("models")
        for member in self.raw["members"].values():
            member.pop("interface")
        for key in ("schema_version", "brains", "workers", "executors", "risk"):
            self.raw.pop(key)
        self.raw["labor"]["exclude"] = ["gemini", "google", "antigravity", "vertex", "^auto/", "^openai/"]
        self.raw.update(record_root=str(self.root / "topics"), index_file="")
        save(self.base, self.raw)
        self.patch = patch.object(config, "DEFAULT_CONFIG", self.base)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.cfg = config.load_config(include_local=False)
        self.args = dict(title="离线议题", project_dir=str(self.project), brief_text="离线验证")

    def layer(self, layer):
        save(self.local, layer)
        return config.load_config(base_file=self.base, include_local=True)

    def topic(self):
        return services.create_topic(self.cfg, **self.args, include_local=False)


class Migration(Offline):
    def check_legacy(self, frozen, scenario):
        script = self.root / "tool.ps1"
        if scenario == "valid":
            script.write_text("# offline", encoding="utf-8")
        w = {"id": "mp", "kind": "magpie", "model": "local", "task_script": "" if scenario == "empty" else str(script)}
        self.raw["labor"].update(enabled=True, workers=[w], max_total=7, max_per_phase=2)
        t = self.topic()
        if frozen:
            save(t.path("config.snapshot.json"), self.raw)
        else:
            t.path("config.snapshot.json").unlink()
            save(self.base, self.raw)
        initial = t.state_file.read_bytes()
        cfg = t.config()
        model = cfg["models"]["mp"]
        self.assertEqual(model["adapter"], "builtin" if scenario == "empty" else "script")
        self.assertEqual(model["access"], "agent" if scenario == "valid" else "text")
        self.assertEqual(cfg["labor"]["max_total"], 7)
        self.assertEqual(cfg["labor"]["max_per_phase"], 2)
        pool = LaborPool(cfg)
        self.assertEqual(pool.ids(), ["mp"])
        self.assertEqual(pool.agent_ids(), ["mp"] if scenario == "valid" else [])
        reg = ModelRegistry.from_config(cfg)
        self.assertEqual("write" in reg.models["mp"].capabilities, scenario == "valid")
        if not frozen:
            self.assertEqual(config.config_changes(t.dir, include_local=False), [])
        self.assertEqual(t.state_file.read_bytes(), initial)
        if scenario == "valid":
            script.unlink()
            self.assertEqual(t.config()["models"]["mp"]["access"], "text")
        with patch("gosanke.labor.run_process") as run, patch("gosanke.labor.urllib.request.urlopen") as http:
            self.assertFalse(pool.run_agent(None, "mp", "read").ok)
            o = Orchestrator(t, members={}, log=lambda _: None)
            o.run_labor_requests("propose", {"claude": {"labor_requests": [
                {"worker": "mp", "kind": "read", "prompt": "读项目", "why": "核验"}]}})
            self.assertFalse(o.st["labor"][-1]["ran"])
            answer = o.invoke_labor_agent("mp", "execute:T1:a1", {}, "执行/test.md", {})
            self.assertEqual(answer["status"], "blocked")
            self.assertEqual(o.st["counters"], {"total": 0, "members": {}})
            run.assert_not_called()
            http.assert_not_called()

    def test_frozen_empty(self):
        self.check_legacy(True, "empty")

    def test_frozen_script(self):
        self.check_legacy(True, "valid")

    def test_frozen_missing(self):
        self.check_legacy(True, "missing")

    def test_legacy_empty(self):
        self.check_legacy(False, "empty")

    def test_legacy_script(self):
        self.check_legacy(False, "valid")

    def test_legacy_missing(self):
        self.check_legacy(False, "missing")

    def test_omitted_script_and_unusable_directory(self):
        row = {"id": "mp", "kind": "magpie", "model": "local"}
        for extra in ({}, {"task_script": str(self.project)}):
            cfg = self.layer({"labor": {"enabled": True, "workers": [{**row, **extra}]}})
            self.assertEqual(cfg["models"]["mp"]["access"], "text")
            self.assertEqual(LaborPool(cfg).agent_ids(), [])

    def test_v1_worker_array_replaces_and_namespaces(self):
        row = {"id": "codex", "kind": "magpie", "model": "local"}
        cfg = self.layer({"labor": {"enabled": True, "workers": [row]}})
        self.assertEqual(cfg["workers"], ["labor:codex"])
        self.assertEqual(cfg["models"]["codex"]["interface"], "codex-cli")
        self.assertEqual(cfg["models"]["labor:codex"]["access"], "text")
        self.assertEqual(LaborPool(cfg).ids(), ["codex"])
        t = services.create_topic(cfg, **self.args, include_local=False)
        self.assertEqual(t.config()["workers"], ["labor:codex"])
        save(self.base, {**self.raw, "labor": {"enabled": True, "workers": [row]}})
        for change in ({"enabled": False}, {"workers": []}):
            cfg = self.layer({"labor": change})
            self.assertEqual(cfg["workers"], [])
            self.assertEqual(LaborPool(cfg).ids(), [])

    def test_topic_cannot_inject_unregistered_worker(self):
        for frozen in (True, False):
            with self.subTest(frozen=frozen):
                t = self.topic()
                if not frozen:
                    t.path("config.snapshot.json").unlink()
                row = {"id": "injected_new", "kind": "magpie", "model": "x"}
                save(t.path("config.json"), {"labor": {"enabled": True, "workers": [row]}})
                before = t.state_file.read_bytes()
                with self.assertRaisesRegex(ValueError, "不能在议题中增加力工：injected_new"):
                    t.config()
                self.assertEqual(t.state_file.read_bytes(), before)

    def test_topic_worker_must_be_registered_in_its_own_namespace(self):
        row = {"id": "mp", "kind": "magpie", "model": "x"}
        cfg = self.layer({"models": {"mp": {"interface": "magpie", "model": "x"}},
                          "brains": ["claude", "codex", "mp"]})
        t = services.create_topic(cfg, **self.args, include_local=False)
        save(t.path("config.json"), {"labor": {"enabled": True, "workers": [row]}})
        with self.assertRaisesRegex(ValueError, "不能在议题中增加力工"):
            t.config()
        row["id"] = "codex"
        cfg = self.layer({"labor": {"enabled": True, "workers": [row]}})
        t = services.create_topic(cfg, **self.args, include_local=False)
        save(t.path("config.json"), {"labor": {"enabled": True, "workers": [row]}})
        self.assertEqual(t.config()["workers"], ["labor:codex"])

    def test_legacy_text_not_promoted_by_v2_patch(self):
        self.raw["labor"].update(enabled=True, workers=[{"id": "mp", "kind": "magpie", "model": "old"}])
        save(self.base, self.raw)
        cfg = self.layer({"models": {"mp": {"model": "changed"}, "fresh": {"interface": "magpie", "model": "new"}}})
        self.assertEqual(cfg["models"]["mp"]["access"], "text")
        self.assertEqual(cfg["models"]["fresh"]["access"], "agent")
        self.assertEqual(cfg["models"]["fresh"]["adapter"], "builtin")


    def test_no_snapshot_v1_cannot_inherit_new_builtin_agent(self):
        t = self.topic()
        t.path("config.snapshot.json").unlink()
        save(self.base, {"schema_version": 2, "brains": ["a", "b"], "workers": ["mp"],
                         "models": {"a": {"interface": "claude-cli"}, "b": {"interface": "agy"},
                                    "mp": {"interface": "magpie", "model": "local"}}})
        self.assertEqual(config.load_config(include_local=False)["models"]["mp"]["access"], "agent")
        self.assertEqual(t.config()["models"]["mp"]["access"], "text")
        self.assertEqual(config.config_changes(t.dir, include_local=False), [])

    def test_v1_array_does_not_merge_v2_script_or_key(self):
        save(self.base, {"schema_version": 2, "models": {
            "mp": {"interface": "magpie", "adapter": "script", "task_script": "unused.ps1",
                   "api_key_env": "KEY", "model": "previous"}}, "workers": ["mp"]})
        cfg = self.layer({"labor": {"enabled": True, "workers": [{"kind": "magpie", "id": "mp", "model": "new"}]}})
        self.assertNotIn("api_key_env", cfg["models"]["mp"])
        self.assertNotIn("task_script", cfg["models"]["mp"])
        self.assertEqual(cfg["models"]["mp"]["access"], "text")

    def test_lower_worker_and_upper_member_collision(self):
        self.raw["members"].pop("codex")
        self.raw["labor"].update(enabled=True, workers=[{"id": "codex", "kind": "magpie", "model": "local"}])
        save(self.base, self.raw)
        cfg = self.layer({"members": {"codex": {"model": "brain"}}})
        self.assertEqual(cfg["workers"], ["labor:codex"])
        self.assertIn("codex", cfg["brains"])
        self.assertEqual(cfg["models"]["codex"]["model"], "brain")
        self.assertEqual(cfg["models"]["labor:codex"]["model"], "local")


class Configuration(Offline):
    def test_duplicate_keys_and_nonfinite(self):
        for raw in ('{"models":{"a":{"x":1,"x":2}}}', '{"a":1,"a":2}', '{"a":1e999}', '{"a":NaN}', '{"a":Infinity}'):
            self.base.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError):
                config.load_config(base_file=self.base)

    def test_ids_and_mixed_roles(self):
        for mid in ("CODEx", "CON", "pRn", "Aux", "NUL", "COM1", "lpt9", "Human", "all", "none", "default",
                    "LABOR", "a/b", "a:", "a.b", "a" * 33, "_bad", "空", "labor:codex"):
            with self.subTest(mid=mid), self.assertRaisesRegex(ValueError, "ID"):
                self.layer({"models": {mid: {"interface": "agy"}}})
        for layer in ({"brains": [], "members": {}}, {"models": {}, "labor": {"workers": []}},
                      {"schema_version": 1, "workers": []}, {"schema_version": 2, "members": {}}):
            with self.assertRaisesRegex(ValueError, "混写"):
                self.layer(layer)

    def test_executor_layer_and_write_requirement(self):
        for old in ({"schema_version": 1}, {"members": {}}, {"labor": {"workers": []}}):
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, "v2.*executors"):
                self.layer({**old, "executors": ["claude"]})
        for ids in ([], ["missing"], ["human"], "codex", [1]):
            with self.subTest(ids=ids), self.assertRaisesRegex(ValueError, "executors"):
                self.layer({"executors": ids})
        for attrs in ({"enabled": False}, {"sandbox": "read-only"}, {"max_calls": 0}):
            layer = {"executors": ["codex"], "models": {"codex": attrs}}
            with self.subTest(attrs=attrs), self.assertRaisesRegex(ValueError, "write"):
                self.layer(layer)
            self.assertEqual(self.layer({**layer, "mode": "discuss"})["mode"], "discuss")

    def test_migrated_script_worker_keeps_labor_timeout(self):
        script = self.root / "worker.ps1"
        script.write_text("# offline", encoding="utf-8")
        worker = dict(interface="magpie", adapter="script", task_script=str(script), model="example")
        layer = dict(models={"w": worker}, workers=["w"], executors=["w"], labor={"timeout_sec": 321})
        self.assertEqual(make_members(self.layer(layer))["w"].timeout("assist"), 1800)
        layer["_migrated_workers"] = ["w"]
        self.assertEqual(make_members(self.layer(layer))["w"].timeout("assist"), 321)
        worker["timeout_sec"] = 123
        self.assertEqual(make_members(self.layer(layer))["w"].timeout("assist"), 123)
        with self.assertRaisesRegex(ValueError, "迁移"):
            config.apply_overrides(self.layer(layer), {"_migrated_workers": []})

    def test_snapshot_without_executors_keeps_all_roles(self):
        t = self.topic()
        path = t.path("config.snapshot.json")
        old = config.read_json(path)
        old.pop("executors", None)
        save(path, old)
        latest = self.layer({"executors": ["codex"]})
        self.assertEqual(ModelRegistry.from_config(latest).candidates, ("codex", "human"))
        reg = ModelRegistry.from_config(t.config(include_local=True))
        self.assertEqual(reg.executors, reg.brains)
        self.assertEqual(reg.candidates, (*reg.brains, "human"))
        self.assertEqual(config.read_json(path), old)

    def test_interface_switch_and_safety_union(self):
        cfg = self.layer({"models": {"codex": {"interface": "agy", "min_interval_sec": 1}},
                          "risk": {"block": ["new"]}})
        self.assertNotIn("adapter", cfg["models"]["codex"])
        self.assertNotIn("sandbox", cfg["models"]["codex"])
        self.assertEqual(cfg["models"]["codex"]["min_interval_sec"], 10)
        self.assertEqual(set(cfg["risk"]["block"]), {"new", *self.raw["labor"]["exclude"]})
        self.assertEqual(cfg["risk"]["block"], cfg["labor"]["exclude"])
        self.assertIsInstance(make_members(cfg)["codex"], AntigravityMember)

    def test_api_sources_and_transport(self):
        for bad in ({"api_key": "inline"}, {"base_url": "http://example.org", "api_key_env": "KEY"},
                    {"base_url": "https://name:secret@example.org", "api_key_env": "KEY"},
                    {"base_url": "https://example.org", "api_key_env": "KEY", "api_key_dpapi": "file"},
                    {"base_url": "https://example.org"}):
            with self.assertRaises(ValueError):
                self.layer({"models": {"api": {"interface": "openai-api", "model": "m", **bad}}})

    def test_v2_partial_same_interface_and_swap(self):
        save(self.base, {"schema_version": 2, "models": {
            "alpha": {"interface": "agy", "min_interval_sec": 32, "model_labels": {"high": "alias"}},
            "beta": {"interface": "claude-cli"}}, "brains": ["alpha", "beta"], "risk": {"block": ["a"]}})
        cfg = self.layer({"models": {"alpha": {"min_interval_sec": 2}}, "risk": {"block": ["b"]}})
        self.assertEqual(cfg["models"]["alpha"]["min_interval_sec"], 32)
        self.assertEqual(set(cfg["risk"]["block"]), {"a", "b"})
        cfg = self.layer({"models": {"alpha": {"interface": "codex-cli"}}})
        self.assertNotIn("model_labels", cfg["models"]["alpha"])
        self.assertNotIn("min_interval_sec", cfg["models"]["alpha"])
        self.assertEqual(cfg["models"]["alpha"]["adapter"], "exec")

    def test_per_kind(self):
        for e in EFFORTS:
            self.assertEqual(config.per_kind({"assist": e, "deliberate": "high"}, "assist"), e)
        self.assertEqual(config.per_kind({"default": "low", "deliberate": "high"}, "assist"), "low")
        self.assertEqual(config.per_kind({"deliberate": "high"}, "assist"), "high")
        for value in ("extreme", {"assist": "extreme"}, {"other": "low"}):
            with self.assertRaises(ValueError):
                self.layer({"models": {"codex": {"effort": value}}})

    def test_immutable_registry_role_order_and_capabilities(self):
        cfg = self.layer({"schema_version": 2, "brains": ["api", "claude", "codex", "off"],
                          "chair": "api", "chair_fallback": ["off", "claude"], "finalizer": "codex",
                          "models": {"api": {"interface": "openai-api", "model": "m", "base_url": "https://example.org",
                                             "api_key_env": "TEST_KEY", "max_calls": 2},
                                     "http": {"interface": "anthropic-api", "model": "m", "api_key_env": "TEST_KEY"},
                                     "driver": {"interface": "anthropic-api", "driver": "claude-code",
                                                "model": "m", "api_key_env": "TEST_KEY"},
                                     "off": {"interface": "agy", "enabled": False}},
                          "workers": ["claude", "http", "driver", "api"], "reviewers": ["api", "http", "driver"]})
        reg = ModelRegistry.from_config(cfg)
        self.assertEqual(reg.candidates, ("api", "claude", "codex", "http", "driver", "human"))
        self.assertEqual(reg.brain_count, 3)
        self.assertEqual(reg.available_brains({"absent": {"claude": "x"}, "counters": {"members": {"api": 2}}}),
                         ("codex",))
        self.assertEqual(reg.chair_order, ("api", "claude", "codex"))
        self.assertEqual(reg.finalizer_order, ("codex", "api", "claude"))
        self.assertEqual(reg.reviewers, ("api", "driver"))
        for mid in ("http", "api"):
            self.assertEqual(reg.models[mid].capabilities, {"text"})
        self.assertEqual(reg.models["driver"].capabilities, {"text", "read", "write", "commands"})
        with self.assertRaises(TypeError):
            reg.models["new"] = None
        with self.assertRaises(TypeError):
            reg.models["claude"].settings["effort"]["execute"] = "low"
        cfg["models"]["claude"]["effort"]["execute"] = "max"
        self.assertEqual(reg.models["claude"].settings["effort"]["execute"], "high")
        view = json.dumps(services.capabilities(cfg))
        self.assertNotIn("TEST_KEY", view)
        self.assertNotIn("api_key_env", view)

    def test_topic_and_settings_forbid_rebinding(self):
        t = self.topic()
        for key in ("exe", "task_script", "gateway_conf", "via", "base_url", "api_key_env", "api_key_dpapi",
                    "oauth_token_dpapi", "sandbox", "adapter", "access", "verify_signature", "serial", "interface"):
            over = {"models": {"codex": {key: "bad"}}}
            with self.subTest(key=key), self.assertRaises(ValueError):
                services.apply_overrides(self.cfg, over)
            save(t.path("config.json"), over)
            with self.assertRaises(ValueError):
                t.config()
        for over in ({"notify": {"mail_script": "bad"}}, {"runtime_dir": "bad"}, {"index_file": "bad"},
                     {"record_root": "bad"}, {"risk": {"block": []}}):
            with self.assertRaises(ValueError):
                services.apply_overrides(self.cfg, over)

    def test_stale_v1_record_paths_cannot_redirect_writes(self):
        t = self.topic()
        t.path("config.snapshot.json").unlink()
        save(t.path("config.json"), {"record_root": "other", "index_file": "other.md"})
        cfg = t.config()
        self.assertEqual(cfg["record_root"], self.cfg["record_root"])
        self.assertEqual(cfg["index_file"], "")

    def test_unselected_legacy_brain_is_disabled_in_old_view(self):
        cfg = services.apply_overrides(self.cfg, {"brains": ["codex", "claude"]})
        self.assertFalse(cfg["members"]["antigravity"]["enabled"])
        self.assertTrue(cfg["models"]["antigravity"]["enabled"])
        self.assertNotIn("antigravity", make_members(cfg))

    def test_v1_member_patch_cannot_promote_existing_v2_model(self):
        base = config.snapshot_config(self.cfg)
        base.pop("_legacy_workers", None)
        base["brains"] = ["claude", "codex"]
        base["workers"] = ["antigravity"]
        save(self.base, base)
        over = {"members": {"antigravity": {"effort": "low"}}}
        cfg = self.layer(over)
        self.assertEqual(cfg["brains"], ["claude", "codex"])
        self.assertEqual(cfg["workers"], ["antigravity"])
        self.assertTrue(cfg["models"]["antigravity"]["enabled"])
        self.assertEqual(cfg["models"]["antigravity"]["effort"], "low")
        self.assertFalse(cfg["members"]["antigravity"]["enabled"])
        self.assertEqual(config.apply_overrides(cfg, over)["brains"], ["claude", "codex"])
        t = services.create_topic(cfg, **self.args, overrides=over, include_local=False)
        self.assertEqual(t.config()["brains"], ["claude", "codex"])
        self.assertNotIn("antigravity", ModelRegistry.from_config(cfg).chair_order)

    def test_v1_members_can_still_add_a_new_brain(self):
        self.raw["members"].pop("antigravity")
        save(self.base, self.raw)
        cfg = self.layer({"members": {"antigravity": {"effort": "low"}}})
        self.assertEqual(cfg["brains"], ["claude", "codex", "antigravity"])

    def test_normalized_snapshot_diff(self):
        t = self.topic()
        save(t.path("config.snapshot.json"), self.raw)
        self.assertEqual(config.config_changes(t.dir, include_local=False), [])
        save(t.path("config.json"), {"members": {"codex": {"effort": {"review": "low"}}}})
        t.path("config.snapshot.json").unlink()
        before = t.state_file.read_bytes()
        self.assertEqual(config.config_changes(t.dir, include_local=False), [])
        self.assertEqual(t.config()["models"]["codex"]["effort"]["review"], "low")
        self.assertEqual(before, t.state_file.read_bytes())


class Adapters(Offline):
    def setUp(self):
        super().setUp()
        self.exe = self.root / "stub.exe"
        self.exe.write_bytes(b"stub")
        self.spec = CallSpec("k", "propose", "deliberate", "提示", self.root / "prompt.md", self.root / "out.md",
                             str(self.project), [str(self.root)], "测试", "sid", self.root, "try1", self.root)

    def test_v1_exact_argv_env(self):
        script = self.root / "task.ps1"
        script.write_text("# stub", encoding="utf-8")
        exe = str(self.exe)
        cfg = self.layer({"members": {
            "claude": {"exe": exe, "model": "claude-opus-5-5"},
            "codex": {"task_script": str(script), "via": "cockpit", "model": "gpt-6.3-astra"},
            "antigravity": {"exe": exe, "model": "Gemini 4 Neon (XHigh)"}},
            "labor": {"enabled": True, "workers": [{"id": "mp", "kind": "magpie", "model": "pick:deepseek",
                                                     "task_script": str(script)}]}})
        members = make_members(cfg)
        sp = self.spec
        prompt = str(sp.prompt_file)
        topic = str(self.root)
        add = ["--add-dir", topic]
        short = (f"请完整阅读并严格执行这个任务文件：{prompt} 。文件里的规矩必须遵守。"
                 "按文件里“交付”一节把结果写进指定的输出文件。最后的回复用简体中文，并贴上同一个 json 代码块。")
        expected = {
            "claude": ([exe, "-p", "--output-format", "json", "--dangerously-skip-permissions", "--setting-sources",
                        "project,local", "--append-system-prompt-file", str(config.PROMPTS / "system.md"),
                        "--disallowedTools", "Write,Edit,MultiEdit,NotebookEdit",
                        "--model", "claude-opus-5-5", "--effort", "high", *add, "--resume", "sid"],
                       dict(cwd=sp.cwd, env={"KEEP": "1"}, input_text="提示", timeout=1500)),
            "codex": (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                       "-Dir", sp.cwd, "-PromptFile", prompt, "-Title", "测试", "-Mode", "full", "-Effort", "high",
                       "-TimeoutSec", "1800", "-LogRoot", str(self.root / "派活记录" / "codex"), "-Via", "cockpit",
                       "-Model", "gpt-6.3-astra", "-Resume", "sid"], dict(cwd=sp.cwd, timeout=2100)),
            "antigravity": ([exe, "-p", short, "--dangerously-skip-permissions", "--output-format", "json",
                             "--print-timeout", "0s", "--model", "Gemini 4 Neon (XHigh)", *add, "--conversation", "sid"],
                            dict(cwd=sp.cwd, timeout=1800)),
        }
        agy = members["antigravity"]
        with patch.dict(os.environ, {"CLAUDE_X": "x", "ANTHROPIC_X": "x", "KEEP": "1"}, clear=True), \
                patch.object(members["codex"], "ensure_gateway", return_value="模拟网关"), \
                patch.object(agy, "_last_file", return_value=self.root / "clock"), \
                patch.object(agy, "signature_ok", return_value=(True, "")), patch("gosanke.agents.NamedMutex"), \
                patch("gosanke.agents.run_process") as run:
            for mid, output in (("claude", '{"result":"ok"}'), ("codex", "----- Codex 汇报 -----\nok"),
                                ("antigravity", '{"response":"ok"}')):
                run.reset_mock()
                run.return_value = ProcResult(0, output, "", False, 0)
                self.assertTrue(members[mid].call(sp).ok)
                argv, kwargs = expected[mid]
                run.assert_called_once_with(argv, **kwargs)
        pool = LaborPool(cfg)
        with patch.object(pool, "magpie_models", return_value=["deepseek"]), \
                patch("gosanke.labor.run_process", return_value=ProcResult(0, "----- 模型汇报 -----\nok", "", False, 0)) as run:
            self.assertTrue(pool.run_agent(sp, "mp", "write").ok)
            run.assert_called_once_with(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                                         "-Dir", sp.cwd, "-PromptFile", prompt, "-Model", "deepseek", "-Title", "测试",
                                         "-Mode", "write", "-TimeoutSec", "3600", "-LogRoot",
                                         str(self.root / "派活记录" / "magpie"), "-Resume", "sid"],
                                        cwd=sp.cwd, timeout=3900)

    def test_codex_default_tier_new_resume(self):
        with self.assertLogs("gosanke.agents", "WARNING") as logs:
            member = CodexMember("custom", {"exe": str(self.exe), "disable_fast_mode": False})
        self.assertIn("disable_fast_mode", logs.output[0])
        output = '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}'
        for sid in (None, "old"):
            self.spec.session_id = sid
            with patch("gosanke.agents.run_process", return_value=ProcResult(0, output, "", False, 0)) as run:
                self.assertTrue(member.call(self.spec).ok)
                args = run.call_args.args[0]
                self.assertEqual("resume" in args, bool(sid))
                self.assertEqual(args.count('service_tier="default"'), 1)
                self.assertEqual(args[args.index('service_tier="default"') - 1], "-c")

    def test_agy_check_isolated_from_parent_modules_and_fails_closed(self):
        from gosanke.winutil import authenticode
        with patch.dict(os.environ, {"PSModulePath": "incompatible"}), patch("gosanke.winutil.subprocess.run") as run:
            for code, output in [(1, b"Valid|O=Google LLC"), (0, b"|"), (0, b"Valid|"), (0, b"missing")]:
                run.return_value = subprocess.CompletedProcess([], code, stdout=output)
                self.assertEqual(authenticode(str(self.exe))[0], "Error")
            self.assertNotIn("incompatible", run.call_args.kwargs["env"]["PSModulePath"])
            self.assertEqual(os.environ["PSModulePath"], "incompatible")
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"NotSigned|")
            self.assertEqual(authenticode(str(self.exe)), ("NotSigned", ""))

    def test_agy_temporary_error_is_not_cached(self):
        m = AntigravityMember("a", {"exe": str(self.exe)})
        with patch("gosanke.agents.authenticode", side_effect=[("Error", "internal"),
                                                              ("Valid", "O=Google LLC")]):
            ok, reason = m.signature_ok()
            self.assertFalse(ok)
            self.assertIn("无法完成签名检查", reason)
            self.assertTrue(m.signature_ok()[0])

    def test_claude_stdout_for_discussion_and_tools_for_write(self):
        t = self.topic()
        o = Orchestrator(t)
        m = o.runners["claude"]
        m.cfg["readonly_no_shell"] = True
        self.assertTrue(o._stdout_delivery("claude", "propose"))
        o.st["tasks"]["T"] = dict(kind="write")
        self.assertFalse(o._stdout_delivery("claude", "execute", "T"))
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, '{"result":"ok"}', "", False, 0)) as run:
            m.call(self.spec)
            self.assertIn("Write,Edit,MultiEdit,NotebookEdit,Bash", run.call_args.args[0])
            self.spec.phase, self.spec.task_kind = "execute", "write"
            m.call(self.spec)
            self.assertNotIn("--disallowedTools", run.call_args.args[0])

    def test_readonly_codex_receives_brief_inline_and_answers_via_stdout(self):
        t = self.topic()
        o = Orchestrator(t)
        m = o.runners["codex"]
        m.cfg.update(adapter="exec", sandbox="read-only")
        self.assertTrue(o._stdout_delivery("codex", "propose"))
        prompt = o.build_prompt("codex", "propose", "propose", dict(member_ids="codex", mode_note=""), self.spec.output_file)
        self.assertIn("离线验证", prompt)
        self.assertIn("由宿主调度器保存回复", prompt)
        self.assertNotIn(str(self.spec.output_file), prompt)
        self.assertNotIn("你只能阅读内联材料", prompt)
        self.assertEqual(m.cfg["sandbox"], "read-only")

    def test_claude_uses_only_unambiguous_model_metadata(self):
        member = make_members(self.cfg)["claude"]
        for keys, expected in [(["claude-opus-5-5"], "claude-opus-5-5"),
                               (["claude-sonnet-5-5", "claude-opus-5-5"], None), (["bad\\nlabel"], None)]:
            raw = json.dumps({"result": "model: ignore-this", "modelUsage": {key: {} for key in keys}})
            with patch("gosanke.agents.run_process", return_value=ProcResult(0, raw, "", False, 0)):
                usage = member.call(self.spec).usage
                self.assertEqual(usage.get("reported_model"), expected)

    def test_codex_reports_only_current_turn_in_matching_workspace(self):
        sid = "00000000-1111-2222-3333-444444444444"
        folder = self.root / "sessions/2026/12/20"
        folder.mkdir(parents=True)
        log = folder / f"rollout-test-{sid}.jsonl"
        def row(sec, project, model):
            return json.dumps(dict(type="turn_context", timestamp=f"2026-12-20T14:00:{sec:02}Z",
                                   payload=dict(cwd=str(project), model=model, effort="xhigh", secret="private")))
        from datetime import datetime
        start = datetime.fromisoformat("2026-12-20T14:00:01Z").timestamp()
        lines = [row(0, self.project, "old"), row(2, self.root, "different"), row(3, self.project, "current")]
        with patch.dict(os.environ, {"CODEX_HOME": str(self.root)}):
            log.write_text("\n".join(lines), encoding="utf8")
            self.assertEqual(CodexMember._turn_settings(sid, self.project, start, start+4),
                             dict(reported_model="current", reported_effort="xhigh"))
            log.write_text("\n".join(lines + [row(4, self.project, "ambiguous")]), encoding="utf8")
            self.assertEqual(CodexMember._turn_settings(sid, self.project, start, start+4), {})
            self.assertEqual(CodexMember._turn_settings("../bad", self.project, start, start+4), {})

    def test_codex_accepts_structured_metadata_not_free_text(self):
        lines = [dict(type="turn.started", model="gpt-example", reasoning_effort="high"),
                 dict(type="item.completed", item=dict(type="agent_message", text="model: made-up")),
                 dict(type="turn.completed", usage=dict(reported_model="spoof", input_tokens=3))]
        *_, usage, failed = CodexMember._parse_exec_jsonl("\n".join(map(json.dumps, lines)))
        self.assertFalse(failed)
        self.assertEqual(usage, dict(reported_model="gpt-example", reported_effort="high", input_tokens=3))

    def test_agy_replacement_and_signer(self):
        member = AntigravityMember("a", {"exe": str(self.exe)})
        initial = self.exe.stat()
        with patch("gosanke.agents.authenticode") as sig:
            sig.return_value = "Valid", "CN=X, O=Google LLC, C=US"
            self.assertTrue(member.signature_ok()[0])
            self.assertTrue(member.signature_ok()[0])
            sig.assert_called_once()
            for replacement in (b"xxxx", b"longer"):
                self.exe.write_bytes(replacement)
                os.utime(self.exe, ns=(initial.st_atime_ns, initial.st_mtime_ns))
                sig.return_value = "Valid", "O=Other"
                self.assertFalse(member.signature_ok()[0])
            self.assertEqual(sig.call_count, 3)

    def test_agy_changed_during_verification(self):
        member = AntigravityMember("a", {"exe": str(self.exe)})
        def replace(exe):
            Path(exe).write_bytes(b"changed")
            return "Valid", "O=Google LLC"
        with patch("gosanke.agents.authenticode", side_effect=replace):
            self.assertFalse(member.signature_ok()[0])

    def test_agy_cannot_disable_signature_lock_or_interval(self):
        member = AntigravityMember("a", {"runtime_dir": str(self.root), "verify_signature": False,
                                         "serial": False, "min_interval_sec": 0})
        member._last_file().write_text("100", encoding="ascii")
        with patch("gosanke.agents.NamedMutex") as mx, patch("gosanke.agents.time.time", return_value=100), \
                patch("gosanke.agents.time.sleep") as sleep, patch.object(member, "_call") as call, \
                patch.object(member, "signature_ok", return_value=(False, "invalid")) as verify:
            self.assertFalse(member.call(self.spec).ok)
            mx.assert_called_once_with(r"Local\gosanke-antigravity")
            mx.return_value.acquire.assert_called_once()
            mx.return_value.close.assert_called_once()
            sleep.assert_called_once_with(10)
            verify.assert_called_once()
            call.assert_not_called()

    def test_agy_none_skips_flag_but_honors_explicit_label(self):
        member = AntigravityMember("a", {"model": "Gemini 4 Neon", "effort": "none"})
        self.assertEqual(member._model_args("execute"), ["--model", "Gemini 4 Neon"])
        member.cfg["model"] = "Gemini 4 Neon (XHigh)"
        self.assertEqual(member._model_args("execute"), ["--model", "Gemini 4 Neon (XHigh)"])
        member.cfg["model_labels"] = {"none": "Custom"}
        self.assertEqual(member._model_args("execute"), ["--model", "Custom"])

    def test_agy_native_effort_labels_and_conflict(self):
        label = "Gemini 4 Neon (XHigh)"
        member = AntigravityMember("a", {"model": label, "effort": {"execute": "xhigh"}})
        self.assertEqual(member._model_args("execute"), ["--model", label])
        member.cfg["model"] = "Gemini 4 Neon"
        self.assertEqual(member._model_args("execute"), ["--model", "Gemini 4 Neon", "--effort", "xhigh"])
        member.cfg.update(model=label, effort="low", model_labels={"low": "Alias"})
        self.assertEqual(member._model_args("execute"), ["--model", "Alias"])
        member.cfg["model_labels"] = {}
        with patch("gosanke.agents.run_process") as run:
            self.assertFalse(member._call(self.spec).ok)
            run.assert_not_called()


class Services(Offline):
    def test_fast_v1_preview_create_and_reload(self):
        for extra in ({}, {"schema_version": 1, "labor": {"enabled": False, "workers": []}}):
            with self.subTest(extra=extra):
                over = {"members": {"claude": {"effort": "low"}}, **extra}
                original = json.dumps(over)
                preview = services.preview_topic(self.cfg, **self.args, overrides=over, fast=True)
                self.assertEqual(preview["brains"], ["antigravity", "codex"])
                self.assertFalse(preview["critique"])
                t = services.create_topic(self.cfg, **self.args, overrides=over, fast=True, include_local=False)
                saved = config.read_json(t.path("config.json"))
                self.assertNotIn("members", saved)
                self.assertNotIn("workers", saved.get("labor", {}))
                self.assertEqual(saved["models"]["claude"]["effort"], "low")
                self.assertEqual(t.config()["models"]["claude"]["effort"], "low")
                self.assertEqual(t.config()["brains"], preview["brains"])
                self.assertEqual(json.dumps(over), original)
        with self.assertRaisesRegex(ValueError, "混写"):
            services.preview_topic(self.cfg, **self.args, fast=True, overrides={"members": {}, "brains": []})

    def test_preview_and_directory_safety(self):
        preview = services.preview_topic(self.cfg, **self.args)
        self.assertFalse(Path(self.cfg["record_root"]).exists())
        self.assertEqual(preview["project_dir"], str(self.project))
        t = self.topic()
        self.assertEqual(t.load_state()["chair"], preview["chair"])
        for name in (".ssh", ".codex", ".claude", ".gemini", ".aws", ".gosanke"):
            hidden = self.root / name / "child"
            hidden.mkdir(parents=True)
            with self.assertRaises(ValueError):
                services.project_path(str(hidden))
        for path in (self.root.anchor, os.environ["SystemRoot"], self.base, self.root / "missing"):
            with self.assertRaises(ValueError):
                services.project_path(str(path))

    def test_project_junction_cannot_hide_credential_directory(self):
        hidden = self.root / ".ssh"
        hidden.mkdir()
        link = self.root / "link"
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        "New-Item -ItemType Junction -Path $env:GOSANKE_LINK -Target $env:GOSANKE_TARGET -ErrorAction Stop"],
                       env=dict(os.environ, GOSANKE_LINK=str(link), GOSANKE_TARGET=str(hidden)),
                       creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, check=True, timeout=10)
        with self.assertRaises(ValueError):
            services.project_path(str(link))

    def test_pending_version_changes_with_plan_and_duplicate_rejected(self):
        t = self.topic()
        st = t.load_state()
        st.update(phase="await_human", pending_human={"kind": "approve_plan", "text": "批准？"}, plan_version=1)
        t.save_state(st)
        old = services.actions(t)["pending_id"]
        st.update(plan_version=2)
        t.save_state(st)
        current = services.actions(t)["pending_id"]
        self.assertNotEqual(current, old)
        with self.assertRaisesRegex(ValueError, "过期"):
            services.decide(t, "approve", pending_id=old)
        self.assertEqual(t.load_state(), st)
        result = services.decide(t, "reject", text="修改", pending_id=current)
        self.assertEqual(result["phase"], "synthesize")
        with self.assertRaisesRegex(ValueError, "过期"):
            services.decide(t, "reject", text="修改", pending_id=current)
        self.assertEqual(len(t.load_state()["human_inputs"]), 1)

    def test_revision_for_cancel_and_revive(self):
        t = self.topic()
        t.save_state({**t.load_state(), "absent": {"claude": "x"}})
        rev = services.actions(t)["state_revision"]
        result = services.decide(t, "revive", member_id="claude", state_revision=rev)
        with self.assertRaisesRegex(ValueError, "过期"):
            services.decide(t, "cancel", state_revision=rev)
        self.assertEqual(services.decide(t, "cancel", state_revision=result["state_revision"])["phase"], "cancelled")

    def test_launch_across_processes(self):
        # 一个真实 Python 父进程在释放运行锁后阻塞于派生函数，另一进程不得越过启动锁。
        t = self.topic()
        probe = """
from pathlib import Path
import sys, time
from gosanke.services import start_topic
from gosanke.topic import Topic
t = Topic(sys.argv[1])
def spawn(*args, **kwargs):
    t.path('spawned').touch()
    deadline = time.monotonic() + 10
    while not t.path('release').exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    return 12345, True
t.running_pid = lambda: 12345
result = start_topic(t, spawn=spawn, alive=lambda pid: True)
sys.exit(result.code)
"""
        p = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-c", probe, str(t.dir)], cwd=config.ROOT,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline = time.monotonic() + 8
            while not t.path("spawned").exists() and p.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(t.path("spawned").exists())
            other = Topic(t.dir.parent / "." / t.dir.name.upper())
            result = services.start_topic(other, spawn=lambda *a, **kw: self.fail("发生并发双启"))
            self.assertEqual(result.code, 5)
            self.assertEqual(result.status, "busy")
        finally:
            t.path("release").touch()
            self.assertEqual(p.wait(timeout=12), 0)

    def test_real_child_handoff(self):
        t = self.topic()
        probe = """
import sys, time
from gosanke.topic import Topic
t = Topic(sys.argv[1])
t.acquire()
try:
    deadline = time.monotonic() + 10
    while not t.path('release').exists() and time.monotonic() < deadline:
        time.sleep(0.02)
finally:
    t.release()
"""
        children = []
        def spawn(cmd, cwd, log_path):
            self.assertIn("--no-local-config", cmd)
            child = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-c", probe, str(t.dir)], cwd=cwd,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
            children.append(child)
            return child.pid, True
        try:
            result = services.start_topic(t, spawn=spawn, timeout=8)
            self.assertEqual(result.status, "running", result)
            self.assertEqual(result.pid, t.running_pid())
            self.assertEqual(services.start_topic(t, spawn=spawn).code, 5)
            self.assertEqual(len(children), 1)
        finally:
            t.path("release").touch()
            for child in children:
                self.assertEqual(child.wait(timeout=12), 0)

    def test_bad_launch_marker_recovers_and_replaces_atomically(self):
        t = self.topic()
        marker = t.path(".launch.pid")
        for raw in (b"not-a-pid", b"", b"\xff", b"-1", b"0", b"4294967296"):
            with self.subTest(raw=raw):
                marker.write_bytes(raw)
                def spawn(*args, **kwargs):
                    self.assertFalse(marker.exists())
                    return 777, True
                with patch.object(t, "running_pid", return_value=0), \
                        patch("gosanke.services.launch.os.replace", wraps=os.replace) as replace:
                    result = services.start_topic(t, timeout=0, spawn=spawn, alive=lambda pid: True)
                self.assertEqual(result.status, "unconfirmed")
                self.assertEqual(marker.read_text(encoding="ascii"), "777")
                replace.assert_called_once()
                source, destination = replace.call_args.args
                self.assertEqual(destination, marker)
                self.assertEqual(Path(source).parent, marker.parent)
                self.assertFalse(Path(source).exists())

    def test_unreadable_launch_marker_recovers(self):
        t = self.topic()
        marker = t.path(".launch.pid")
        marker.write_text("stale", encoding="ascii")
        read_text = Path.read_text
        def read(path, *args, **kwargs):
            if path == marker:
                raise OSError("读取失败")
            return read_text(path, *args, **kwargs)
        with patch.object(Path, "read_text", read), patch.object(t, "running_pid", return_value=777):
            result = services.start_topic(t, spawn=lambda *a, **kw: (777, True), alive=lambda pid: True)
        self.assertEqual(result.status, "running")
        self.assertFalse(marker.exists())

    def test_unconfirmed_cannot_restart(self):
        t = self.topic()
        with patch.object(t, "running_pid", return_value=0), patch("gosanke.services.launch.stamp"), \
                patch("gosanke.cli.start_detached", return_value=(777, True)) as spawn:
            for _ in range(2):
                result = services.start_topic(t, timeout=0, spawn=spawn, alive=lambda pid: True)
                self.assertEqual(result.status, "unconfirmed")
                self.assertEqual(result.pid, 777)
            spawn.assert_called_once()

    def test_cli_aliases_and_overrides(self):
        cfg = self.layer({"models": {"extra": {"interface": "claude-cli"}}, "brains": ["claude", "codex", "extra"]})
        for flag in ("--brains", "--members"):
            args = ["new", "--title", "测试", "--dir", str(self.project), "--text", "测试",
                    flag, "extra,codex", "--workers", "codex,claude", "--set", "members.codex.effort.assist=max"]
            before = set(Path(cfg["record_root"]).glob("*"))
            with patch.object(cli, "load_config", return_value=cfg), redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(args), 0)
            directory, = set(Path(cfg["record_root"]).glob("*")) - before
            over = config.read_json(directory / "config.json")
            self.assertNotIn("members", over)
            self.assertEqual(over["models"]["codex"]["effort"]["assist"], "max")
            self.assertEqual(over["brains"], ["extra", "codex"])
            self.assertEqual(over["workers"], ["codex", "claude"])
            self.assertEqual(Topic(directory).load_state()["chair"], "codex")
        before = set(Path(cfg["record_root"]).glob("*"))
        with patch.object(cli, "load_config", return_value=cfg), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([*args, "--no-labor"]), 0)
        latest, = set(Path(cfg["record_root"]).glob("*")) - before
        self.assertEqual(Topic(latest).config()["workers"], [])

    def test_doctor_default_and_offline_cli(self):
        cfg = self.layer({"models": {"mp": {"interface": "magpie", "model": "pick:test"}}, "workers": ["mp"]})
        with patch.object(cli, "load_config", return_value=cfg), \
                patch("gosanke.agents.ClaudeMember.check", return_value=(True, "login")) as claude, \
                patch("gosanke.agents.CodexMember.check", return_value=(True, "version")) as codex, \
                patch("gosanke.agents.AntigravityMember.check", return_value=(True, "signature")) as agy, \
                patch("gosanke.agents.MagpieMember._bare_exe", return_value="stub.exe") as bare, \
                patch.object(LaborPool, "magpie_models", return_value=["test-model"]) as models, \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["doctor"]), 0)
            self.assertIn("test-model", out.getvalue())
            with patch.object(cli, "_doctor_check", return_value=(True, "ok")) as check:
                self.assertEqual(cli.main(["doctor", "--offline"]), 0)
                self.assertEqual(check.call_count, 4)
                self.assertTrue(all(c.args[-1] is True for c in check.call_args_list))
            for call in (claude, codex, agy, bare, models):
                call.assert_called_once()

    def test_offline_doctor_no_model_network_or_secret_access(self):
        cfg = self.layer({"brains": ["claude", "antigravity"], "models": {
            "claude": {"exe": str(self.base)}, "antigravity": {"exe": str(self.base)},
            "mp": {"interface": "magpie", "model": "pick:x"}}, "workers": ["mp"]})
        with patch("gosanke.agents.run_process") as run, patch("gosanke.agents.dpapi_secret") as secret, \
                patch("gosanke.labor.urllib.request.urlopen") as http, redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(cfg, offline=True), 0)
            run.assert_not_called()
            secret.assert_not_called()
            http.assert_not_called()

    def test_doctor_only_selected_once(self):
        cfg = self.layer({"brains": ["codex", "claude"], "workers": ["codex"],
                          "executors": ["codex"],
                          "models": {"ignored": {"interface": "agy"}}})
        with patch.object(cli, "_doctor_check", return_value=(True, "ok")) as check, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg, offline=True), 0)
        self.assertIn("可领执行任务：codex\n", out.getvalue())
        self.assertEqual([c.args[0] for c in check.call_args_list], ["codex", "claude"])
