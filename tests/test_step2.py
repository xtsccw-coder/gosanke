"""第 2 步离线回归。模型只使用内存替身，议题、项目都在临时目录。"""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from gosanke import services, snapshot
from gosanke.agents import CallResult, Member
from gosanke.config import load_config
from gosanke.orchestrator import BudgetExceeded, MemberBudget, Orchestrator
from gosanke.protocol import normalize, validate_plan
from gosanke.topic import Topic


def task(owner, kind="write", **extra):
    return dict({"id": "T1", "title": "验证", "owner": owner, "kind": kind, "instructions": "按范围完成",
                 "files": ["demo.txt"] if kind == "write" else [], "depends": [], "acceptance": ["核验产物"]}, **extra)


class OfflineMember(Member):
    def __init__(self, mid, plan):
        super().__init__(mid, {"display": mid})
        self.calls = []
        self.plan = plan
        self.before = None

    def calls_for(self, phase):
        return [c for c in self.calls if c.phase == phase]

    def call(self, spec):
        self.calls.append(spec)
        if self.before:
            answer = self.before(spec)
            if answer is not None:
                return answer
        data = {"summary": self.id}
        if spec.phase == "propose":
            data["approach"] = "独立方案"
        elif spec.phase == "critique":
            targets = spec.prompt.split("待评审名单：")[1].splitlines()[0].split("、")
            data["reviews"] = [{"of": t.split("（")[0]} for t in targets]
        elif spec.phase == "synthesize":
            data.update(conclusion="通过", tasks=self.plan)
        elif spec.phase == "vote":
            data["vote"] = "agree"
        elif spec.phase == "execute":
            if "类型：write" in spec.prompt:
                (Path(spec.cwd) / "demo.txt").write_text("本地修改", encoding="utf-8")
            data.update(status="done", summary="正文产物")
        elif spec.phase == "review":
            data["verdict"] = "pass"
        elif spec.phase == "finalize":
            data["outcome"] = "success"
        else:
            assert spec.kind == "assist"
        return CallResult(True, text=json.dumps(data, ensure_ascii=False), session_id=f"{self.id}-{spec.kind}")


class Step2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        for target in (patch.object(snapshot, "is_git", return_value=False),
                       patch.object(snapshot, "git_safe_point", return_value=None),
                       patch("gosanke.labor.urllib.request.urlopen", side_effect=AssertionError("禁止联网")),
                       patch("gosanke.agents.run_process", side_effect=AssertionError("禁止真实模型"))):
            target.start()
            self.addCleanup(target.stop)

    def make(self, n=3, *, workers=(), text=(), limits=None, plan=None, **opts):
        cfg = load_config(include_local=False)
        self.ids = [f"b{i}" for i in range(n)]
        cfg.update(brains=self.ids, workers=list(workers), chair="b0", chair_fallback=["b1"],
                   record_root=str(self.root / "topics"), index_file="", reviewer_of={}, executor_order=[],
                   call_retries=0, invalid_json_retries=0, max_calls=80)
        cfg["labor"]["enabled"] = True
        cfg.update(opts)
        self.members = {}
        for mid in dict.fromkeys([*self.ids, *workers]):
            mc = {"interface": "claude-cli", "model": "model-" + mid, "display": "显示-" + mid,
                  "effort": {"execute": "high"}}
            if mid in text:
                mc.update(interface="openai-api", base_url="https://example.invalid", allow_empty_key=True)
            if mid in (limits or {}):
                mc["max_calls"] = limits[mid]
            cfg["models"][mid] = mc
            self.members[mid] = OfflineMember(mid, plan)
        self.topic = Topic.create(cfg, title="离线协商", project_dir=str(self.project), brief_text="验证",
                                  mode="work" if plan else "discuss", policy="auto", chair=cfg["chair"],
                                  include_local=False)
        return self.restart()

    def restart(self):
        return Orchestrator(self.topic, members=self.members, log=lambda _: None)

    def test_ring_end_to_end(self):
        for n, k in ((2, 1), (4, 3), (5, 2)):
            with self.subTest(n=n):
                o = self.make(n)
                self.assertEqual(o.run(), "done")
                st = self.topic.load_state()
                expected = {m: (self.ids * 2)[i + 1:i + 1 + k] for i, m in enumerate(self.ids)}
                self.assertEqual(st["critique_assignments"], expected)
                self.assertEqual(st["counters"]["total"], 3 * n + 1)
                self.assertFalse(st["critique_uncovered"])
                for m, targets in expected.items():
                    self.assertEqual(len(self.members[m].calls_for("critique")), 1)
                    self.assertEqual([r["of"] for r in st["results"]["critique:" + m]["data"]["reviews"]], targets)
                    self.assertEqual(len(self.members[m].calls_for("vote")), int(m != "b0"))

    def test_explicit_peer_count(self):
        for k, count in ((1, 1), ("all", 4), (20, 4)):
            o = self.make(5, critique_peers=k)
            table = o._critique_assignments(self.ids, self.ids)
            self.assertTrue(all(len(v) == count and m not in v for m, v in table.items()))

    def test_bad_settings(self):
        for opts in ({"critique_peers": 0}, {"critique_peers": True}, {"max_parallel": False}, {"max_parallel": -1}):
            with self.assertRaises(ValueError):
                self.make(**opts)

    def test_resume_frozen_after_partial_batch(self):
        o = self.make(5, max_calls=7, parallel=False)
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        table = self.topic.load_state()["critique_assignments"]
        o = self.restart()
        o.cfg["critique_peers"] = "all"
        o.resolve("answer", "30")
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["critique_assignments"], table)
        self.assertTrue(all(len(m.calls_for("critique")) == 1 for m in self.members.values()))

    def test_known_absence_balanced_before_call(self):
        o = self.make(5, critique_peers=1)
        o.phase_propose()
        o.st["absent"].update(b0="离线", b1="离线")
        o.phase_critique()
        table = o.st["critique_assignments"]
        self.assertEqual(table["b2"], ["b3", "b1"])
        self.assertEqual(table["b3"], ["b4", "b2"])
        self.assertFalse(o.st["critique_uncovered"])
        self.assertFalse(o.st["critique_supplements"])

    def test_failure_mid_batch_and_supplement_resume(self):
        o = self.make(5, critique_peers=1, parallel=False, max_calls=10)
        self.members["b1"].before = lambda s: CallResult(False, retryable=False) if s.phase == "critique" else None
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["critique_supplements"], [{"b0": ["b2"]}])
        o = self.restart()
        o.resolve("answer", "25")
        self.assertEqual(o.run(), "done")
        self.assertFalse(o.st["critique_uncovered"])
        self.assertEqual(len(self.members["b0"].calls_for("critique")), 2)

    def test_last_supplement_clears_gap(self):
        o = self.make(5, critique_peers=1, parallel=False)
        # 只有两份有效方案。b1 评审失败，三位未提交者依次补评 b0，最后一位成功。
        for mid in ("b2", "b3", "b4"):
            self.members[mid].before = lambda s: CallResult(True, text="{}")
        o.phase_propose()
        self.members["b1"].before = lambda s: CallResult(False, retryable=False)
        self.members["b4"].before = None
        o.phase_critique()
        self.assertEqual(o.st["critique_supplements"], [{"b2": ["b0"]}, {"b3": ["b0"]}, {"b4": ["b0"]}])
        self.assertTrue(o.st["results"]["critique:b4:.extra3"]["ok"])
        self.assertEqual(o.st["critique_uncovered"], [])
        self.assertFalse(any("无人完成独立交评" in w["text"] for w in o.st["warnings"]))

    def test_main_retry_makes_frozen_supplement_unnecessary(self):
        o = self.make(3, critique_peers=1, parallel=False, max_calls=6)
        self.members["b1"].before = lambda s: CallResult(True, text="{}") if s.phase == "critique" else None
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        self.assertEqual(o.st["critique_supplements"], [{"b0": ["b2"]}])
        self.members["b1"].before = None
        o = self.restart()
        o.resolve("answer", "1")
        o.phase_critique()
        self.assertEqual(o.st["phase"], "synthesize")
        self.assertEqual(o.st["critique_uncovered"], [])
        self.assertEqual(o.st["counters"]["total"], 7)
        self.assertEqual(len(self.members["b0"].calls_for("critique")), 1)

    def test_completed_supplement_requests_survive_budget_resume(self):
        o = self.make(3, workers=["w"], critique_peers=1, parallel=False, max_calls=8)
        self.members["b1"].before = lambda s: CallResult(False, retryable=False) if s.phase == "critique" else None
        extra = {"reviews": [{"of": "b2"}], **self.request(worker="w")["b0"]}
        extra["labor_requests"].extend(self.request("继续核实", "w")["b0"]["labor_requests"])
        self.members["b0"].before = lambda s: CallResult(True, text=json.dumps(extra)) if ".extra" in s.key else None
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        self.assertTrue(o.st["results"]["critique:b0:.extra1"]["ok"])
        self.assertEqual(len(self.members["w"].calls_for("assist")), 1)
        o = self.restart()
        o.resolve("answer", "10")
        self.assertEqual(o.run(), "done")
        calls = self.members["w"].calls_for("assist")
        self.assertEqual(len(calls), 2)
        self.assertIn("继续核实", calls[1].prompt)
        self.assertEqual([entry["requester"] for entry in o.st["labor"]], ["b0", "b0"])

    def test_uncovered_visible_to_chair(self):
        o = self.make(2)
        for m in self.members.values():
            m.before = lambda s: CallResult(True, text="{}") if s.phase == "critique" else None
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["critique_uncovered"], self.ids)
        self.assertIn("未被独立交评覆盖的方案", self.members["b0"].calls_for("synthesize")[0].prompt)

    def test_coverage_validation(self):
        def parse(*ids):
            return normalize("critique", {"summary": "好", "reviews": [{"of": m} for m in ids]},
                             peers=["b1", "b2"], member="b0", submitted=["b0", "b1", "b2", "b3"])
        for ids in (["b1"], ["b1", "b2", "b0"], ["b1", "b2", "b2"], ["b1", "b2", "bad"]):
            self.assertTrue(parse(*ids)[1])
        data, errors, warnings = parse("b3", "b2", "b1")
        self.assertFalse(errors)
        self.assertIn("b3", warnings[0])
        self.assertEqual(data["reviews"], [{"of": "b2"}, {"of": "b1"}])

    def test_path_and_task_shape(self):
        o = self.make()
        for path in ("../x", "src/../x", r"src\..\x", "C:" + "\\x", "C:x", r"\\server\share",
                     "/root", "//host", "a\x00b", "./x", "a//b", ".. /x", "", "dir/./x", "dir/file:stream"):
            with self.subTest(path=path):
                self.assertTrue(validate_plan({"tasks": [task("b1", files=[path])]}, registry=o.registry)[0])
        for kind, files in (("write", [r"src\**\*.py", "tests/"]), ("read", [])):
            row = task("b0", files=files)
            del row["kind"]
            self.assertFalse(validate_plan({"tasks": [row]}, registry=o.registry)[0])
            self.assertEqual(row["kind"], kind)
            self.assertFalse(row["requires_commands"])
        for row in (task("b1", "text", files=["x"]), task("b1", requires_commands=1), task("b1", "other")):
            self.assertTrue(validate_plan({"tasks": [row]}, registry=o.registry)[0])

    def test_capability_and_history(self):
        o = self.make(4, text=["b0"], reviewers=["b0", "b1", "b2"])
        for row in (task("b0"), task("b0", "read"), task("b0", "text", requires_commands=True)):
            self.assertTrue(validate_plan({"tasks": [row]}, registry=o.registry)[0])
        row = task("b1", reviewer="b0")
        self.assertFalse(validate_plan({"tasks": [row]}, registry=o.registry)[0])
        self.assertEqual(row["reviewer"], "b2")
        row.update(history=[{"executor": "b2"}], reviewer="b3")
        self.assertIsNone(o.resolve_reviewer(row, "b1"))
        self.assertFalse(validate_plan({"tasks": [row]}, registry=o.registry)[0])
        self.assertIsNone(row["reviewer"])

    def test_text_delivery_only_in_topic(self):
        o = self.make(2, text=["b0", "b1"], plan=[task("b1", "text")])
        self.assertEqual(o.run(), "done")
        row = o.st["tasks"]["T1"]
        self.assertIn("正文产物", Path(row["last_exec_file"]).read_text(encoding="utf-8"))
        self.assertFalse(list(self.project.iterdir()))
        self.assertEqual(row["reviews"][0]["reviewer"], "b0")

    @staticmethod
    def request(prompt="整理", worker="b1", kind="text"):
        return {"b0": {"labor_requests": [{"kind": kind, "worker": worker, "prompt": prompt, "why": "核实"}]}}

    def test_default_worker_matches_request_kind(self):
        o = self.make(workers=["w_text", "w_local"], text=["w_text"])
        o.run_labor_requests("propose", self.request(worker="", kind="read"))
        self.assertEqual(o.st["labor"][-1]["worker"], "w_local")
        self.assertEqual(len(self.members["w_local"].calls_for("assist_read")), 1)
        o.st["absent"]["w_local"] = "离线"
        o.run_labor_requests("propose", self.request("再读", "", "read"))
        self.assertEqual(o.st["labor"][-1]["skipped"], "找不到支持 read 模式的可用力工")
        self.assertEqual(o.st["counters"]["members"], {"w_local": 1})
        self.assertFalse(self.members["w_text"].calls)

    def test_shared_quota_and_isolated_sessions(self):
        o = self.make(3, workers=["b1"], limits={"b1": 3})
        o.phase_propose()
        o.run_labor_requests("propose", self.request(worker="labor:b1"))
        self.assertTrue(o.st["labor"][-1]["ran"])
        self.assertEqual(o.st["labor"][-1]["worker"], "b1")
        self.assertEqual(len(self.members["b1"].calls_for("assist")), 1)
        self.assertEqual(o.st["counters"]["members"]["b1"], 2)
        o.st.update(plan={"tasks": [task("labor:b1")]}, plan_version=1, phase="execute")
        o.init_tasks()
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["executor"], "b1")
        o.run_labor_requests("critique", self.request("再试", "labor:b1"))
        self.assertFalse(o.st["labor"][-1]["ran"])
        self.assertIn("b1 已到本议题个人调用上限 3", o.st["labor"][-1]["skipped"])
        self.assertEqual([s.session_id for s in self.members["b1"].calls], [None, None, None])
        self.assertEqual(o.st["sessions"]["deliberate:b1"], "b1-deliberate")
        self.assertEqual(o.st["sessions"]["execute:T1:b1"], "b1-execute")
        self.assertEqual(o.st["counters"]["members"], {"b0": 1, "b1": 3, "b2": 1})
        self.assertEqual(o.st["counters"]["total"], 5)
        self.assertNotIn("提案和议题目录中的其他文件", self.members["b1"].calls[1].prompt)
        self.assertFalse(self.members["b1"].calls[1].add_dirs)
        with self.assertRaises(MemberBudget):
            self.restart().count_call("labor:b1")
        o.st["max_calls"] = 5
        with self.assertRaises(BudgetExceeded):
            o.count_call("b0")

    def test_old_alias_counts_merged_once(self):
        o = self.make(workers=["b1"], limits={"b1": 2})
        o.st["counters"] = {"total": 2, "members": {"b1": 1, "labor:b1": 1}}
        o.save()
        o = self.restart()
        o.save()
        self.assertEqual(self.restart().st["counters"], {"total": 2, "members": {"b1": 2}})
        self.assertNotIn("b1", o.available())

    def test_executors_filter_owners_but_keep_chair_and_reviewers(self):
        o = self.make(workers=["b1", "w"], executors=["w", "b1"], plan=[task("b1", reviewer="b0")])
        self.assertEqual(o.registry.candidates, ("w", "b1", "human"))
        self.assertEqual(o.registry.reviewers, ("b0", "b1", "b2"))
        for owner in ("b0", "b2"):
            errors, _ = validate_plan({"tasks": [task(owner)]}, registry=o.registry)
            self.assertIn("executors", errors[0])
            self.assertIsNone(o.resolve_owner(task(owner)))
            self.assertIsNone(o.invoke(owner, "execute", "execute:T1:a1", {}, "unused"))
        for owner in ("human", "w", "labor:b1"):
            self.assertFalse(validate_plan({"tasks": [task(owner)]}, registry=o.registry)[0])
        self.assertEqual(o.run(), "done")
        prompt = self.members["b0"].calls_for("synthesize")[0].prompt
        self.assertIn("取 w / b1 / human 之一", prompt)
        self.assertIn("可领执行任务", prompt)
        self.assertRegex(prompt, r"\|b0\|[^\n]*\|否\|可用\|")
        self.assertRegex(prompt, r"\|b1\|[^\n]*\|是\|可用\|")
        self.assertTrue(self.members["b0"].calls_for("review"))
        self.assertFalse(self.members["b0"].calls_for("execute"))

    def test_reassignment_only_uses_eligible_executors(self):
        o = self.make(workers=["w"], executors=["b1", "w", "b2"], executor_order=["b0", "b2"])
        o.st["absent"]["b1"] = "离线"
        self.assertEqual(o.resolve_owner(task("b1")), "b2")
        o.st["absent"]["b2"] = "离线"
        self.assertEqual(o.resolve_owner(task("b1")), "w")
        o.st["absent"]["w"] = "离线"
        self.assertIsNone(o.resolve_owner(task("b1")))
        self.assertEqual(o.resolve_owner(task("human")), "human")

    def test_reassignment_never_reviews_own_previous_work(self):
        o = self.make(workers=["b1"])
        row = task("b1", reviewer="b2", history=[{"executor": "labor:b1", "attempt": 1}])
        o.st["absent"]["b1"] = "离线"
        self.assertEqual(o.resolve_owner(row), "b0")
        o.st["absent"].clear()
        row["reviewer"] = "b1"
        self.assertEqual(o.resolve_reviewer(row, "b0"), "b2")

    def test_auto_gate_approval_dependency_and_reject(self):
        plan = [task("w"), task("b0", "text", id="T2", depends=["T1"])]
        o = self.make(2, text=["b0", "b1"], workers=["w"], plan=plan)
        for attempt in (1, 2):
            self.assertEqual(o.run(), "await_human")
            p = o.st["pending_human"]
            self.assertEqual((p["kind"], p["task"]), ("local_review", "T1"))
            self.assertIn("独立本地审查者", p["text"])
            self.assertNotEqual(o.st["tasks"]["T1"]["status"], "done")
            self.assertEqual(o.st["tasks"]["T2"]["attempt"], 0)
            self.assertEqual(len(self.members["w"].calls), attempt)
            self.assertTrue(all(not self.members[m].calls_for("review") for m in self.ids))
            self.assertEqual(self.restart().run(), "await_human")
            self.assertFalse(self.members["b0"].calls_for("execute"))
            if attempt == 1:
                services.decide(self.topic, "reject", text="补充证据")
                o = self.restart()
        services.decide(self.topic, "approve", text="本地已验收")
        o = self.restart()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T2"]["attempt"], 1)
        self.assertEqual(o.st["tasks"]["T1"]["reviews"][-1]["reviewer"], "human")

    def test_commands_and_reviewer_lost(self):
        for kind in ("write", "read"):
            o = self.make(3, text=["b0", "b1"], workers=["w"],
                          plan=[task("w", kind, requires_commands=True, reviewer="b2")])
            self.members["b2"].before = lambda s: CallResult(False, retryable=False) if s.phase == "review" else None
            self.assertEqual(o.run(), "await_human")
            self.assertEqual(o.st["pending_human"]["kind"], "local_review")
            self.assertEqual(len(self.members["w"].calls), 1)
            self.assertEqual(len(self.members["b2"].calls_for("review")), 1)

    def test_worker_not_quorum_and_reviewer_pool(self):
        o = self.make(2, workers=["w"], reviewers=["w"], plan=[task("b0")])
        o.st["absent"]["b1"] = "离线"
        o.phase_propose()
        self.assertEqual(o.st["pending_human"]["kind"], "members")
        o.resolve("answer", "重试")
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["reviews"][0]["reviewer"], "w")
        self.assertEqual([s.phase for s in self.members["w"].calls], ["review"])

    def test_revive_worker_preserves_brain_quorum(self):
        for wid in ("w", "labor:w"):
            with self.subTest(wid=wid):
                o = self.make(2, workers=["w"])
                o.st["absent"].update(w="执行失败", b1="离线")
                o.phase_propose()
                result = services.decide(self.topic, "revive", member_id=wid)
                self.assertEqual(result["phase"], "await_human")
                st = self.topic.load_state()
                self.assertEqual(st["absent"], {"b1": "离线"})
                self.assertEqual(st["pending_human"]["kind"], "members")
                for invalid in ("human", "unknown", "labor:b0"):
                    with self.assertRaises(ValueError):
                        services.decide(self.topic, "revive", member_id=invalid)
                self.assertEqual(services.decide(self.topic, "revive", member_id="b1")["phase"], "propose")

    def test_migration_preserves_worker_limits_without_charging_new_workers(self):
        o = self.make(workers=["w", "b1"], executors=["b1", "w"], _migrated_workers=["w"],
                      plan=[task("w"), task("b1", id="T2", depends=["T1"])])
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["labor_usage"]["execute"], 1)
        self.assertEqual([a["member"] for a in o.st["call_attempts"] if a["labor_phase"] == "execute"], ["w"])

    def test_legacy_worker_is_separate_from_same_named_brain(self):
        self.make()
        frozen = self.topic.path("config.snapshot.json")
        cfg = json.loads(frozen.read_text(encoding="utf-8"))
        cfg["workers"] = cfg["_legacy_workers"] = ["labor:b1"]
        cfg["models"]["labor:b1"] = {"interface": "magpie", "model": "local", "access": "text"}
        frozen.write_text(json.dumps(cfg), encoding="utf-8")
        self.members["labor:b1"] = OfflineMember("labor:b1", None)
        o = self.restart()
        for wid in ("b1", "labor:b1"):
            o.run_labor_requests("propose", self.request(wid, wid))
        self.assertEqual(o.st["counters"]["members"], {"labor:b1": 2})
        o.st["absent"].update({"b1": "离线", "labor:b1": "失败"})
        o.save()
        services.decide(self.topic, "revive", member_id="labor:b1")
        self.assertEqual(self.topic.load_state()["absent"], {"b1": "离线"})

    def test_local_rejection_replaces_previous_ai_review(self):
        o = self.make(3, workers=["w"], reviewers=["b2"], plan=[task("w")])

        def review(spec):
            if spec.phase == "review":
                if len(self.members["b2"].calls_for("review")) == 1:
                    return CallResult(True, text='{"verdict":"fail","issues":["需返工"]}')
                return CallResult(False, retryable=False)

        self.members["b2"].before = review
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "local_review")
        stale = o.st["tasks"]["T1"]["last_review_file"]
        services.decide(self.topic, "reject", text="请重新核对验收数据")
        o = self.restart()
        self.assertNotIn("last_review_file", o.st["tasks"]["T1"])
        o.phase_execute()
        prompt = self.members["w"].calls_for("execute")[-1].prompt
        self.assertIn("请重新核对验收数据", prompt)
        self.assertNotIn(stale, prompt)

    def test_parallel_and_precharge_on_disk(self):
        for limit in (2, 4):
            o = self.make(5, **({"max_parallel": limit} if limit != 4 else {}))
            barrier = threading.Barrier(limit)
            lock = threading.Lock()
            active = peak = entered = 0
            checks = []

            def before(spec):
                nonlocal active, peak, entered
                with lock:
                    active += 1
                    peak = max(peak, active)
                    entered += 1
                    first = entered <= limit
                    st = self.topic.load_state()
                    checks.append(any(a["key"] == spec.key and a["file"] == str(spec.output_file)
                                      for a in st["call_attempts"]))
                if first:
                    barrier.wait(timeout=5)
                with lock:
                    active -= 1

            for m in self.members.values():
                m.before = before
            o.phase_propose()
            self.assertEqual(peak, limit)
            self.assertEqual(checks, [True] * 5)
            self.assertEqual([a["n"] for a in o.st["call_attempts"]], [1, 2, 3, 4, 5])

    def test_precharge_retries_and_json_fix(self):
        o = self.make(2, call_retries=1, invalid_json_retries=1, parallel=False)
        seen = []

        def before(spec):
            seen.append(self.topic.load_state()["call_attempts"][-1])
            if len(seen) == 1:
                return CallResult(False)
            if len(seen) == 2:
                return CallResult(True, text="{}")

        self.members["b0"].before = before
        o.phase_propose()
        self.assertEqual([x["n"] for x in seen], [1, 2, 3])
        self.assertEqual([x["fix"] for x in seen], [0, 0, 1])
        self.assertEqual(len({x["file"] for x in seen}), 3)

    def test_roster_and_chair_finalizer(self):
        o = self.make(4, workers=["b1", "w"], limits={"b1": 10}, chair="b3", chair_fallback=["b2"],
                      finalizer="b1", team_name="自选小组")
        o.st["absent"]["b3"] = "离线"
        o.save()
        self.assertEqual(o.run(), "done")
        prompt = self.members["b2"].calls_for("synthesize")[0].prompt
        for token in ("自选小组", "厂商账户订阅余额：未知", "力工池剩余", "总预算", "缺席",
                      "|b1|显示-b1|兼任（大脑/力工）|claude-cli|model-b1 / 未知|是|是|是|是|high|2|10|8|",
                      "|w|显示-w|力工|"):
            self.assertIn(token, prompt)
        self.assertNotIn("$model_roster", prompt)
        self.assertEqual(o.st["results"]["finalize"]["member"], "b1")
        self.assertEqual(len(self.members["b1"].calls_for("vote")), 1)
        self.assertFalse(self.members["b1"].calls_for("finalize")[0].session_id)

    def test_warnings_and_neutral_team(self):
        for critique, expected in ((True, 13), (False, 10)):
            o = self.make(3, max_calls=expected - 1, critique=critique)
            frozen = self.topic.path("config.snapshot.json")
            cfg = json.loads(frozen.read_text(encoding="utf-8"))
            cfg["models"]["b1"]["model"] = "model-b0"
            frozen.write_text(json.dumps(cfg), encoding="utf-8")
            o = self.restart()
            self.assertEqual(o.run(), "done")
            warnings = [w["text"] for w in o.st["warnings"]]
            self.assertTrue(any(f"合计 {expected} 次" in w for w in warnings))
            self.assertTrue(any("独立性" in w for w in warnings))
            self.assertIn("gosanke 协商组", self.members["b0"].calls[0].prompt)

    def test_independence_uses_role_and_fallback_models(self):
        self.make(workers=["w1", "w2", "w3", "w4", "w5"])
        frozen = self.topic.path("config.snapshot.json")
        cfg = json.loads(frozen.read_text(encoding="utf-8"))
        models = {"w1": {"execute": "deepseek"}, "w2": {"execute": "qwen"},
                  "w3": {"assist": "a"}, "w4": {"assist": "b"},
                  "w5": {"deliberate": "unrelated", "execute": "deepseek"}}
        for mid, model in models.items():
            cfg["models"][mid]["model"] = model
        frozen.write_text(json.dumps(cfg), encoding="utf-8")
        o = self.restart()
        o.startup_warnings()
        warnings = [w["text"] for w in o.st["warnings"] if "独立性" in w["text"]]
        self.assertEqual(len(warnings), 1)
        self.assertIn("w1 和 w5", warnings[0])

    def test_interrupted_write_never_replayed(self):
        o = self.make(2, workers=["w"], plan=[task("w")])

        def crash(spec):
            (self.project / "demo.txt").write_text("未完成", encoding="utf-8")
            raise KeyboardInterrupt

        self.members["w"].before = crash
        with self.assertRaises(KeyboardInterrupt):
            o.run()
        o = self.restart()
        self.assertEqual(o.st["active_execution"]["call_attempt"], o.st["counters"]["total"])
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "task_blocked")
        self.assertEqual(len(self.members["w"].calls), 1)
        self.assertEqual(o.st["tasks"]["T1"]["history"][0]["touched"], ["demo.txt"])

    def test_scope_fuse_with_worker(self):
        o = self.make(2, workers=["w"], plan=[task("w")])
        def dirty(spec):
            (self.project / "outside.txt").write_text("越界", encoding="utf-8")
        self.members["w"].before = dirty
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "scope_violation")
        self.assertIn("outside.txt", o.st["pending_human"]["text"])
        self.assertNotEqual(o.st["tasks"]["T1"]["status"], "done")

    def test_assist_switch_does_not_disable_v2_work(self):
        o = self.make(2, workers=["w"], labor={"enabled": False, "max_total": 0}, plan=[task("w")])
        o.run_labor_requests("propose", self.request(worker="w"))
        self.assertFalse(o.st["labor"])
        self.assertEqual(o.run(), "done")
        self.assertEqual([s.phase for s in self.members["w"].calls], ["execute"])
        self.assertNotIn("labor_requests 请求力工", self.members["b0"].calls[0].prompt)

    def test_old_incomplete_critique_rechecked(self):
        o = self.make(4)
        o.phase_propose()
        o.st["results"]["critique:b0"] = {"member": "b0", "phase": "critique", "ok": True,
                                          "data": {"reviews": [{"of": "b1"}]}}
        o.phase_critique()
        self.assertEqual(len(self.members["b0"].calls_for("critique")), 1)
        self.assertEqual(len(o.st["results"]["critique:b0"]["data"]["reviews"]), 3)

    def test_bound_human_gate_survives_revival(self):
        o = self.make(3, text=["b0", "b1"], workers=["w"])
        o.st.update(phase="execute", plan={"tasks": [task("w")]}, plan_version=1, absent={"b2": "缺席"})
        o.init_tasks()
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "reviewing")
        o.st["absent"].clear()
        o.save()
        o = self.restart()
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "local_review")
        self.assertFalse(self.members["b2"].calls)
        self.assertFalse(o.st["tasks"]["T1"].get("reviews"))

    def test_alias_cannot_vote_or_self_review(self):
        o = self.make(3, workers=["b0", "w"])
        o.st.update(plan={"tasks": [task("b0")]}, plan_version=1, plan_author="b0")
        o.init_tasks()
        for mid, phase, key in (("labor:b0", "vote", "vote:r0:b0"), ("w", "vote", "vote:r0:w"),
                                ("labor:b0", "review", "review:T1:a1")):
            self.assertIsNone(o.invoke(mid, phase, key, {}, "发言/无效.md"))
        self.assertEqual(o.st["counters"]["total"], 0)

    def test_online_non_submitter_can_fill_a_gap(self):
        o = self.make(4, critique_peers=1)
        self.members["b3"].before = lambda s: CallResult(True, text="{}") if s.phase == "propose" else None
        o.phase_propose()
        o.st["absent"]["b0"] = "离线"
        o.phase_critique()
        self.assertEqual(o.st["critique_assignments"]["b3"], ["b1"])
        self.assertFalse(o.st["critique_uncovered"])
