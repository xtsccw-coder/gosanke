"""离线测试：用假成员跑完整状态机，不调用任何真实模型、不花额度。

运行：python -X utf8 -m unittest discover -s tests -v（在 gosanke 根目录）
"""
from __future__ import annotations

import json
import io
from contextlib import redirect_stdout
import shutil
import subprocess
import sys
import tempfile
import os
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GOSANKE_NO_LOCAL_CONFIG", "1")

from gosanke import cli, snapshot  # noqa: E402
from gosanke.orchestrator import BudgetExceeded  # noqa: E402
from gosanke.agents import CallResult, Member  # noqa: E402
from gosanke.config import load_config  # noqa: E402
from gosanke.labor import LaborAnswer, LaborPool  # noqa: E402
from gosanke.orchestrator import Orchestrator  # noqa: E402
from gosanke.protocol import extract_json, normalize, validate_plan  # noqa: E402
from gosanke.topic import Topic  # noqa: E402

QUIET = lambda s: None  # noqa: E731

# 临时仓库不继承启动器注入的 Git 配置。Windows 恢复模拟环境时可能丢失空值，
# 留下非零的 GIT_CONFIG_COUNT，导致后续 git init 在读取配置时退出。
GIT_FIXTURE_ENV = dict(GIT_CONFIG_COUNT="0", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

PLAN = {
    "summary": "两步计划", "goal": "写两个文件", "approach": "先 T1 后 T2",
    "tasks": [
        {"id": "T1", "title": "写 T1", "owner": "antigravity", "reviewer": "codex", "files": ["T1.txt"],
         "depends": [], "instructions": "写 T1.txt", "acceptance": ["T1.txt 存在"]},
        {"id": "T2", "title": "写 T2", "owner": "codex", "reviewer": "antigravity", "files": ["T2.txt"],
         "depends": ["T1"], "instructions": "写 T2.txt", "acceptance": ["T2.txt 存在"]},
    ],
    "questions_for_user": [],
}


def write_output(path: Path, data: dict, body: str = "正文") -> None:
    path.write_text(f"# 发言\n\n{body}\n\n```json\n{json.dumps(data, ensure_ascii=False, indent=1)}\n```\n",
                    encoding="utf-8")


def default_data(phase: str, mid: str, spec, mode: str) -> dict:
    if phase == "propose":
        return {"summary": f"{mid} 的方案", "approach": "这样做", "tasks": [], "labor_requests": []}
    if phase == "critique":
        targets = spec.prompt.split("待评审名单：", 1)[1].splitlines()[0]
        return {"summary": f"{mid} 的评审", "reviews": [
            {"of": item.split("（")[0], "agree": ["好"], "concerns": []} for item in targets.split("、")]}
    if phase == "synthesize":
        if mode == "work":
            return json.loads(json.dumps(PLAN))
        return {"summary": "结论草案", "conclusion": "就这么定", "action_items": ["做"]}
    if phase == "vote":
        return {"summary": "同意", "vote": "agree"}
    if phase == "execute":
        tid = spec.key.split(":")[1]
        (Path(spec.cwd) / f"{tid}.txt").write_text(f"{mid} 写的", encoding="utf-8")
        return {"summary": f"写了 {tid}", "status": "done", "changed_files": [f"{tid}.txt"]}
    if phase == "review":
        return {"summary": "没问题", "verdict": "pass", "issues": []}
    if phase == "finalize":
        return {"summary": "完成了", "outcome": "success"}
    raise AssertionError(phase)


class FakeMember(Member):
    def __init__(self, mid: str, mode: str = "work", behavior: dict | None = None, fail_all: bool = False):
        super().__init__(mid, {"display": mid})
        self.mode = mode
        self.behavior = behavior or {}
        self.fail_all = fail_all
        self.calls = []

    def call(self, spec):
        self.calls.append(spec)
        if self.fail_all:
            return CallResult(False, error="模拟失败")
        b = self.behavior.get(spec.phase)
        if b:
            r = b(self, spec)
            if r is not None:
                return r
        write_output(spec.output_file, default_data(spec.phase, self.id, spec, self.mode))
        return CallResult(True, text="完成", session_id=f"{self.id}-sess", elapsed=0.01)

    def phase_calls(self, phase):
        return [c for c in self.calls if c.phase == phase]


class FakeLabor(LaborPool):
    def __init__(self):
        super().__init__({"labor": {"enabled": True, "max_per_phase": 2, "max_total": 5,
                                    "workers": [{"id": "magpie", "kind": "magpie", "model": "fake"}]}})
        self.asked = []

    def supports_agent(self, worker: dict) -> bool:
        return worker.get("kind") == "magpie"

    def ask(self, prompt, worker_id="", model=""):
        self.asked.append(prompt)
        return LaborAnswer(True, "力工查到的资料", "fake-model")

    def run_agent(self, spec, worker_id, mode):
        tid = spec.key.split(":")[1]
        (Path(spec.cwd) / f"{tid}.txt").write_text("力工写的", encoding="utf-8")
        data = {"summary": "力工做完了", "status": "done", "changed_files": [f"{tid}.txt"]}
        return CallResult(True, text=f"```json\n{json.dumps(data, ensure_ascii=False)}\n```", usage={"model": "fake"})


class Base(unittest.TestCase):
    def setUp(self):
        # resolve：GitHub 的 Windows 机器上 TEMP 是 8.3 短路径（RUNNER~1），程序里的路径会被展开成长路径
        self.tmp = Path(tempfile.mkdtemp(prefix="gosanke_test_")).resolve()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.cfg = load_config()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_topic(self, mode="work", policy="plan", extra: dict | None = None) -> Topic:
        over = {"record_root": str(self.tmp / "records"), "index_file": str(self.tmp / "records" / "索引.md"),
                "parallel": True, "chair_fallback": ["antigravity", "codex"]}  # 测试固定接任顺序，不随首脑配置变
        over.update(extra or {})
        cfg = dict(self.cfg)
        cfg.update({k: v for k, v in over.items() if k in ("record_root", "index_file")})
        return Topic.create(cfg, title="测试议题", project_dir=str(self.project), brief_text="把事情做好",
                            mode=mode, policy=policy, chair="claude", overrides=over)

    def orch(self, t, members, labor=None):
        return Orchestrator(t, members=members, labor=labor or FakeLabor(), log=QUIET)

    def trio(self, mode="work", **behaviors):
        return {m: FakeMember(m, mode, behaviors.get(m)) for m in ("claude", "codex", "antigravity")}


class TestDiscussionStatus(Base):
    @staticmethod
    def blocked(member, spec):
        return CallResult(True, text=json.dumps({"status": "blocked", "summary": "材料缺失", "vote": "agree"}))

    def test_proposal_identifies_model_in_file_ledger_and_chair_prompt(self):
        def propose(member, spec):
            write_output(spec.output_file, {"summary":"试点", "approach":"先选两位"})
            return CallResult(True, usage={"reported_model":"claude-opus-5-5"})
        t = self.make_topic("discuss")
        members = self.trio("discuss", claude={"propose":propose})
        o = self.orch(t, members)
        self.assertEqual(o.run(), "done")
        for text in (t.path("发言", "propose_claude.md").read_text(encoding="utf8"),
                     t.ledger_file.read_text(encoding="utf8"), members["claude"].phase_calls("finalize")[0].prompt):
            self.assertIn("型号 claude-opus-5-5（工具记录）", text)
            self.assertIn("思考强度 high（配置）", text)
        self.assertEqual(o.st["results"]["propose:claude"]["identity"]["model"], "claude-opus-5-5")

    def test_two_blocked_pause_and_revive_only_missing(self):
        from gosanke import services
        t = self.make_topic("discuss")
        members = self.trio("discuss", claude={"propose": self.blocked}, codex={"propose": self.blocked})
        o = self.orch(t, members)
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o._submitted(), ["antigravity"])
        self.assertEqual(o.st["pending_human"]["kind"], "members")
        self.assertEqual(o.st["counters"]["total"], 3)
        self.assertFalse(o.st["results"]["propose:codex"]["ok"])
        self.assertTrue(t.path(o.st["results"]["propose:codex"]["file"]).is_file())
        services.decide(t, "revive", member_id="codex")
        members["codex"].behavior.clear()
        self.assertEqual(self.orch(t, members).run(), "done")
        self.assertEqual(len(members["antigravity"].phase_calls("propose")), 1)
        self.assertEqual(len(members["codex"].phase_calls("propose")), 2)

    def test_one_blocked_proposal_excluded_from_review(self):
        t = self.make_topic("discuss")
        members = self.trio("discuss", codex={"propose": self.blocked})
        o = self.orch(t, members)
        self.assertEqual(o.run(), "done")
        self.assertNotIn("codex", o._submitted())
        self.assertFalse(members["codex"].phase_calls("critique"))
        self.assertFalse(any("codex" in peers for peers in o.st["critique_assignments"].values()))

    def test_blocked_vote_never_counted_as_agreement(self):
        t = self.make_topic("discuss")
        members = self.trio("discuss", codex={"vote": self.blocked}, antigravity={"vote": self.blocked})
        o = self.orch(t, members)
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["resume"], "vote")
        self.assertEqual(o.results_of("vote:"), [])
        self.assertFalse(members["claude"].phase_calls("finalize"))

    def test_legacy_file_with_blocked_status_is_not_reused_as_valid(self):
        t = self.make_topic("discuss")
        write_output(t.path("发言", "propose_codex.md"), dict(status="blocked", summary="无法核验"))
        o = self.orch(t, self.trio("discuss"))
        self.assertEqual(o.run(), "done")
        self.assertNotIn("codex", o._submitted())
        self.assertTrue(o.st["results"]["propose:codex"]["reused"])

    def test_proposal_with_limitations_does_not_need_ready_flag(self):
        d, errors, _ = normalize("propose", dict(summary="未读本机文件", approach="根据已提供的材料提出方案"))
        self.assertFalse(errors)
        self.assertNotEqual(d.get("status"), "blocked")


class TestCli(unittest.TestCase):
    def test_default_chair_is_antigravity_and_set_list(self):
        import argparse
        import contextlib
        import io as _io
        from gosanke import cli
        tmp = Path(tempfile.mkdtemp(prefix="gosanke-cli-")).resolve()
        try:
            proj = tmp / "proj"
            proj.mkdir()
            cfg = load_config()
            cfg["record_root"] = str(tmp / "rec")
            cfg["index_file"] = str(tmp / "索引.md")
            base = dict(dir=str(proj), brief=None, text="议题", members=None, no_critique=False, no_labor=False,
                        set=[], max_calls=None, chair=None, mode=None, policy=None, start=False, run=False)
            with contextlib.redirect_stdout(_io.StringIO()):
                cli.cmd_new(argparse.Namespace(title="默认首脑", **base), cfg)
                cli.cmd_new(argparse.Namespace(title="自身设计", **{**base, "set": ["chair_fallback=[codex,claude]"]}),
                            cfg)
            states = {d.name.split("_", 2)[-1]: json.loads((d / "state.json").read_text(encoding="utf-8"))
                      for d in (tmp / "rec").iterdir()}
            self.assertEqual(states["默认首脑"]["chair"], "antigravity")
            over = json.loads(next((tmp / "rec").glob("*自身设计/config.json")).read_text(encoding="utf-8"))
            self.assertEqual(over["chair_fallback"], ["codex", "claude"])
            self.assertEqual(cli._parse_value('["codex","claude"]'), ["codex", "claude"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestFlows(Base):
    def test_discuss_all_agree(self):
        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss")
        phase = self.orch(t, ms).run()
        self.assertEqual(phase, "done")
        st = t.load_state()
        self.assertEqual(st["outcome"], "success")
        self.assertTrue((t.dir / "结论.md").exists())
        self.assertEqual(st["counters"]["total"], 3 + 3 + 1 + 2 + 1)
        self.assertEqual(len(ms["claude"].phase_calls("vote")), 0)  # 主席不投票
        self.assertIn("全票同意", t.ledger_file.read_text(encoding="utf-8"))
        self.assertIn("完结", (self.tmp / "records" / "索引.md").read_text(encoding="utf-8"))

    def test_work_plan_approve_execute(self):
        t = self.make_topic(mode="work", policy="plan")
        ms = self.trio("work")
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        st = t.load_state()
        self.assertEqual(st["pending_human"]["kind"], "approve_plan")
        o = self.orch(t, ms)
        o.resolve("approve")
        self.assertEqual(o.st["phase"], "execute")
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertEqual([st["tasks"][x]["status"] for x in ("T1", "T2")], ["done", "done"])
        self.assertTrue((self.project / "T1.txt").exists() and (self.project / "T2.txt").exists())
        self.assertEqual(len(ms["antigravity"].phase_calls("execute")), 1)
        self.assertEqual(len(ms["codex"].phase_calls("review")), 1)
        self.assertTrue((t.dir / "执行" / "T1_a1_diff.md").exists())
        self.assertIn("T1.txt", (t.dir / "执行" / "T1_a1_diff.md").read_text(encoding="utf-8"))

    def test_auto_policy_runs_through(self):
        t = self.make_topic(mode="work", policy="auto")
        self.assertEqual(self.orch(t, self.trio("work")).run(), "done")

    def test_amend_then_agree(self):
        state = {"n": 0}

        def vote(m, spec):
            state["n"] += 1
            data = {"summary": "改一下", "vote": "amend", "amendments": [{"target": "T1", "change": "加测试"}]} \
                if "vote_v1" in spec.output_file.name else {"summary": "好", "vote": "agree"}
            write_output(spec.output_file, data)
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss", codex={"vote": vote})
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertEqual(st["plan_version"], 2)
        self.assertEqual(len(ms["claude"].phase_calls("synthesize")), 2)
        prompt2 = ms["claude"].phase_calls("synthesize")[1].prompt
        self.assertIn("vote_v1_codex.md", prompt2)  # 修订版看得到上一版表决

    def test_dissent_escalates_to_human(self):
        def vote(m, spec):
            write_output(spec.output_file, {"summary": "反对", "vote": "dissent",
                                            "dissent": {"point": "不行", "failure_mode": "会崩",
                                                        "counter_proposal": "换个做法"}})
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="discuss", extra={"max_revisions": 1})
        ms = self.trio("discuss", codex={"vote": vote})
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        st = t.load_state()
        self.assertEqual(st["pending_human"]["kind"], "escalation")
        self.assertTrue((t.dir / "计划" / "分歧_v2.md").exists())
        o = self.orch(t, ms)
        o.resolve("answer", "A")
        self.assertEqual(o.st["phase"], "finalize")
        self.assertEqual(self.orch(t, ms).run(), "done")

    def test_escalation_option_letter_expands(self):
        def vote(m, spec):
            write_output(spec.output_file, {"summary": "反对", "vote": "dissent",
                                            "dissent": {"point": "不行", "failure_mode": "会崩",
                                                        "counter_proposal": "换成方案乙"}})
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="discuss", extra={"max_revisions": 0})
        ms = self.trio("discuss", codex={"vote": vote})
        self.orch(t, ms).run()
        o = self.orch(t, ms)
        o.resolve("answer", "B")
        self.assertIn("方案乙", o.st["human_inputs"][-1]["text"])
        self.assertEqual(o.st["phase"], "synthesize")

    def test_review_fail_then_rework(self):
        n = {"r": 0}

        def review(m, spec):
            n["r"] += 1
            if n["r"] == 1:
                write_output(spec.output_file, {"summary": "有 bug", "verdict": "fail",
                                                "issues": [{"severity": "high", "problem": "写错了"}]})
                return CallResult(True, session_id="s")
            return None

        t = self.make_topic(mode="work", policy="auto")
        ms = self.trio("work", codex={"review": review})
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertEqual(st["tasks"]["T1"]["attempt"], 2)
        ex = ms["antigravity"].phase_calls("execute")
        self.assertEqual(len(ex), 2)
        self.assertIn("返工", ex[1].prompt)
        self.assertEqual(ex[1].session_id, "antigravity-sess")  # 返工续接执行者会话

    def test_rework_limit_blocks(self):
        def review(m, spec):
            write_output(spec.output_file, {"summary": "不行", "verdict": "fail", "issues": [{"problem": "x"}]})
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="work", policy="auto", extra={"max_rework": 1})
        ms = self.trio("work", codex={"review": review})
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        st = t.load_state()
        self.assertEqual(st["pending_human"]["kind"], "task_blocked")
        self.assertEqual(st["tasks"]["T1"]["status"], "failed")
        o = self.orch(t, ms)
        o.resolve("skip")
        self.assertEqual(o.st["tasks"]["T1"]["status"], "skipped")

    def test_member_failure_marks_absent_and_continues(self):
        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss")
        ms["codex"].fail_all = True
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertIn("codex", st["absent"])
        self.assertEqual(len(ms["codex"].calls), 2)  # 第一次 + 重试一次
        self.assertIsNone(ms["codex"].calls[1].session_id)

    def test_chair_failure_falls_back(self):
        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss")

        def boom(m, spec):
            return CallResult(False, error="额度用完")

        ms["claude"].behavior = {"synthesize": boom}
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertIn("claude", st["absent"])
        self.assertEqual(st["results"]["synthesize:r0"]["member"], "antigravity")

    def test_invalid_json_gets_fixed(self):
        def propose(m, spec):
            if ".fix" in spec.prompt_file.name:
                with open(spec.output_file, "a", encoding="utf-8") as f:
                    f.write('\n```json\n{"summary": "补交的", "approach": "方案", "tasks": []}\n```\n')
                return CallResult(True, session_id="ag")
            spec.output_file.write_text("我忘了写 json", encoding="utf-8")
            return CallResult(True, session_id="ag", text="也没有 json")

        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss", antigravity={"propose": propose})
        self.assertEqual(self.orch(t, ms).run(), "done")
        st = t.load_state()
        self.assertEqual(st["results"]["propose:antigravity"]["summary"], "补交的")
        fix_call = [c for c in ms["antigravity"].calls if ".fix" in c.prompt_file.name][0]
        self.assertEqual(fix_call.session_id, "ag")  # 补交续接同一会话

    def test_resume_after_crash_reuses_results(self):
        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss")

        def crash(m, spec):
            raise RuntimeError("模拟进程被杀")

        ms["claude"].behavior = {"synthesize": crash}
        with self.assertRaises(RuntimeError):
            self.orch(t, ms).run()
        self.assertFalse(t.lock_file.exists())  # 出错也要释放运行锁
        ms2 = self.trio("discuss")
        self.assertEqual(self.orch(t, ms2).run(), "done")
        self.assertEqual(len(ms2["codex"].phase_calls("propose")), 0)  # 已完成的不重跑
        self.assertEqual(len(ms2["claude"].phase_calls("synthesize")), 1)

    def test_reuse_existing_output_file(self):
        t = self.make_topic(mode="discuss")
        write_output(t.dir / "发言" / "propose_codex.md", {"summary": "上次写好的", "approach": "方案", "tasks": []})
        ms = self.trio("discuss")
        self.orch(t, ms).run()
        self.assertEqual(len(ms["codex"].phase_calls("propose")), 0)
        self.assertEqual(t.load_state()["results"]["propose:codex"]["summary"], "上次写好的")

    def test_labor_requests_run_and_feed_forward(self):
        def propose(m, spec):
            write_output(spec.output_file, {"summary": "要查资料", "approach": "核对版本", "tasks": [], "labor_requests": [
                {"kind": "text", "prompt": "查一下 X 的版本", "why": "确认兼容性"},
                {"kind": "text", "prompt": "再查 Y", "why": "y"},
                {"kind": "text", "prompt": "还有 Z", "why": "z"},
            ]})
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="discuss")
        labor = FakeLabor()
        ms = self.trio("discuss", antigravity={"propose": propose})
        self.orch(t, ms, labor).run()
        st = t.load_state()
        ran = [x for x in st["labor"] if x.get("ran")]
        self.assertEqual(len(ran), 2)  # 每阶段上限 2
        self.assertTrue(Path(ran[0]["file"]).exists())
        self.assertIn("力工查到的资料", Path(ran[0]["file"]).read_text(encoding="utf-8"))
        synth = ms["claude"].phase_calls("synthesize")[0].prompt
        self.assertIn("L1", synth)

    def test_labor_as_task_owner(self):
        plan = json.loads(json.dumps(PLAN))
        plan["tasks"] = [plan["tasks"][0]]
        plan["tasks"][0]["owner"] = "labor:magpie"
        plan["tasks"][0]["reviewer"] = "codex"

        def synth(m, spec):
            write_output(spec.output_file, plan)
            return CallResult(True, session_id="s")

        t = self.make_topic(mode="work", policy="auto")
        ms = self.trio("work", claude={"synthesize": synth})
        self.assertEqual(self.orch(t, ms).run(), "done")
        self.assertEqual((self.project / "T1.txt").read_text(encoding="utf-8"), "力工写的")
        self.assertEqual(len(ms["codex"].phase_calls("review")), 1)

    def test_budget_pause_and_extend(self):
        t = self.make_topic(mode="discuss")
        st = t.load_state()
        st["max_calls"] = 4
        t.save_state(st)
        ms = self.trio("discuss")
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        self.assertEqual(t.load_state()["pending_human"]["kind"], "budget")
        o = self.orch(t, ms)
        o.resolve("answer", "20")
        self.assertEqual(o.st["max_calls"], 24)
        self.assertEqual(self.orch(t, ms).run(), "done")

    def test_strict_policy_asks_per_task(self):
        t = self.make_topic(mode="work", policy="strict")
        ms = self.trio("work")
        self.orch(t, ms).run()
        o = self.orch(t, ms)
        o.resolve("approve")  # 批准计划
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        self.assertEqual(t.load_state()["pending_human"]["kind"], "approve_task")
        self.assertEqual(t.load_state()["pending_human"]["task"], "T1")

    def test_executor_blocked_then_human_instruction(self):
        n = {"x": 0}

        def execute(m, spec):
            n["x"] += 1
            if n["x"] == 1:
                write_output(spec.output_file, {"summary": "需要改清单外的文件", "status": "blocked",
                                                "needs_human": "要改 setup.cfg"})
                return CallResult(True, session_id="s")
            return None

        t = self.make_topic(mode="work", policy="auto")
        ms = self.trio("work", antigravity={"execute": execute})
        self.assertEqual(self.orch(t, ms).run(), "await_human")
        st = t.load_state()
        self.assertEqual(st["pending_human"]["kind"], "task_blocked")
        self.assertIn("setup.cfg", st["pending_human"]["text"])
        o = self.orch(t, ms)
        o.resolve("answer", "可以改 setup.cfg")
        self.assertEqual(self.orch(t, ms).run(), "done")
        self.assertIn("可以改 setup.cfg", ms["antigravity"].phase_calls("execute")[-1].prompt)

    def test_readonly_phase_violation_is_flagged(self):
        def propose(m, spec):
            (Path(spec.cwd) / "偷改.txt").write_text("x", encoding="utf-8")
            return None

        t = self.make_topic(mode="discuss")
        ms = self.trio("discuss", codex={"propose": propose})
        self.orch(t, ms).run()
        self.assertIn("⚠越界", t.ledger_file.read_text(encoding="utf-8"))

    def test_out_of_scope_change_reported_to_reviewer(self):
        def execute(m, spec):
            (Path(spec.cwd) / "别的文件.txt").write_text("x", encoding="utf-8")
            return None

        t = self.make_topic(mode="work", policy="auto")
        ms = self.trio("work", antigravity={"execute": execute})
        self.orch(t, ms).run()
        rv = ms["codex"].phase_calls("review")[0].prompt
        self.assertIn("别的文件.txt", rv)

    def test_lock_blocks_second_runner(self):
        t = self.make_topic(mode="discuss")
        from gosanke.topic import TopicLocked
        t.acquire()
        try:
            with ThreadPoolExecutor(1) as pool, self.assertRaises(TopicLocked):
                pool.submit(self.orch(Topic(t.dir), self.trio("discuss")).run).result()
        finally:
            t.release()


class TestFirstBatch(Base):
    def ready(self, phase="execute", **extra):
        t = self.make_topic(policy="auto", extra={"parallel": False, **extra})
        o = self.orch(t, self.trio())
        o.st.update(phase=phase, plan=deepcopy(PLAN), plan_version=1)
        o.init_tasks()
        o.save()
        return o

    def assert_refused(self, o, kind, action, text):
        o.st.update(phase="await_human", pending_human={"kind": kind, "task": "T1", "resume": "execute",
                                                      "options": ["A. 主席计划", "B. 其他方案"]})
        o.save()
        before = o.t.load_state()
        with self.assertRaises(SystemExit):
            o.resolve(action, text)
        self.assertEqual(o.st, before)
        self.assertEqual(o.t.load_state(), before)

    def test_reply_whitelist(self):
        o = self.ready()
        for args in [("approve_task", "reject", "不做"), ("approve_task", "answer", "等等"),
                     ("human_task", "answer", "没做完"), ("human_task", "reject", "不做"),
                     ("approve_plan", "answer", ""), ("approve_plan", "reject", " "),
                     ("questions", "approve", ""), ("questions", "answer", " "),
                     ("members", "answer", "等等"), ("task_blocked", "approve", ""),
                     ("escalation", "answer", "Z"), ("escalation", "answer", " ")]:
            with self.subTest(args=args):
                self.assert_refused(o, *args)
        o.st["pending_human"] = {"kind": "approve_task", "task": "T1"}
        o.resolve("approve", "保留注释")
        self.assertEqual(o.st["tasks"]["T1"]["human_notes"], ["保留注释"])
        for text in ("A.", "选A", "a"):
            o.st["pending_human"] = {"kind": "escalation", "options": ["A. 主席计划"]}
            o.resolve("answer", text)
            self.assertEqual(o.st["phase"], "execute")

    def test_budget_positive_only(self):
        o = self.ready()
        for action, text in [("reject", "不追加"), ("approve", ""), ("skip", ""), ("answer", "-3"),
                             ("answer", "0"), ("answer", "1.5"), ("answer", "没有"), ("answer", "")]:
            with self.subTest(action=action, text=text):
                self.assert_refused(o, "budget", action, text)

    def test_quorum_before_work(self):
        for phase in ("synthesize", "vote", "execute"):
            with self.subTest(phase=phase):
                o = self.ready(phase)
                o.st["absent"] = {"claude": "缺席", "codex": "缺席"}
                getattr(o, "phase_" + phase)()
                self.assertEqual((o.st["pending_human"] or {}).get("kind"), "members")
                self.assertFalse(o.members["antigravity"].calls)
        o = self.ready()
        o.st["tasks"]["T1"]["review_skip"] = ["claude", "codex"]
        o.phase_execute()
        self.assertFalse(o.members["antigravity"].calls)
        self.assertEqual(o.st["pending_human"]["kind"], "members")

    def test_invalid_vote_not_unanimous(self):
        o = self.ready("vote", invalid_json_retries=0)
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(True, text='{"vote":"错"}')
        o.phase_vote()
        self.assertEqual(o.st["phase"], "await_human")
        ledger = o.t.ledger_file.read_text(encoding="utf-8")
        for token in ("应投", "实投", "无效", "缺席"):
            self.assertIn(token, ledger)
        self.assertNotIn("全票同意", ledger)
        o.resolve("answer", "重试")
        o.members["codex"].behavior.clear()
        o.phase_vote()
        self.assertEqual(o.st["phase"], "execute")
        self.assertEqual(len(o.members["antigravity"].calls), 1)

    def test_absent_vote_is_disclosed(self):
        o = self.ready("vote", call_retries=0)
        o.members["codex"].fail_all = True
        o.phase_vote()
        self.assertEqual(o.st["phase"], "execute")
        ledger = o.t.ledger_file.read_text(encoding="utf-8")
        self.assertNotIn("全票同意", ledger)
        self.assertIn("缺席 1", ledger)

    def test_resume_counts_saved_dissent(self):
        o = self.ready("vote", members={"codex": {"max_calls": 1}}, max_revisions=0)
        o.st["max_calls"] = 1
        o.save()
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(
            True, text='{"vote":"dissent","dissent":{"failure_mode":"漏测","counter_proposal":"补测试"}}')
        self.assertEqual(o.run(), "await_human")
        o.resolve("answer", "5")
        o = self.orch(o.t, o.members)
        o.phase_vote()
        self.assertEqual((o.st["pending_human"] or {}).get("kind"), "escalation")
        self.assertEqual(len(o.members["codex"].calls), 1)

    def test_review_conflict_needs_fix(self):
        for severity in ("high", "medium"):
            _, errors, _ = normalize("review", {"verdict": "pass", "issues": [{"severity": severity}]})
            self.assertTrue(errors)
        o = self.ready()
        o.phase_execute()
        def review(m, s):
            if ".fix" not in s.prompt_file.name:
                write_output(s.output_file, {"verdict": "pass", "issues": [{"severity": "high"}]})
                return CallResult(True, text='{"verdict":"pass","issues":[]}')
        o.members["codex"].behavior["review"] = review
        o.phase_execute()
        self.assertEqual(len(o.members["codex"].calls), 2)
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")

    def test_mutex_and_reload(self):
        from gosanke.topic import TopicLocked
        o = self.ready()
        t = o.t
        t.acquire()
        try:
            t.lock_file.unlink()  # PID 文件丢失不应影响互斥
            def compete():
                other = Topic(t.dir)
                other.acquire()
                other.release()
            with ThreadPoolExecutor(1) as pool, self.assertRaises(TopicLocked):
                pool.submit(compete).result()
        finally:
            t.release()
        t.save_state({**t.load_state(), "phase": "cancelled"})
        self.assertEqual(o.run(), "cancelled")
        self.assertFalse(o.members["antigravity"].calls)

    def test_cli_writers_share_lock(self):
        from gosanke import cli
        o = self.ready()
        t = o.t
        o.st["absent"] = {"codex": "缺席"}
        o.pend("approve_plan", "批准吗")
        initial = t.load_state()
        t.acquire()
        try:
            with ThreadPoolExecutor(1) as pool, patch("builtins.print"):
                for op in ("revive", "cancel", "approve", "answer", "reject", "skip"):
                    args = [op, str(t.dir)]
                    if op in ("answer", "reject"):
                        args.append("意见")
                    if op not in ("revive", "cancel"):
                        args.append("--no-start")
                    with self.subTest(op=op):
                        self.assertEqual(pool.submit(cli.main, args).result(), 5)
                        self.assertEqual(t.load_state(), initial)
        finally:
            t.release()

    def test_same_thread_cannot_reenter_topic(self):
        from gosanke.topic import TopicLocked
        t = self.make_topic()
        t.acquire()
        try:
            other = Topic(t.dir)
            try:
                with self.assertRaises(TopicLocked):
                    other.acquire()
            finally:
                other.release()
        finally:
            t.release()

    def test_topic_lock_across_processes(self):
        t = self.make_topic()
        code = ("import sys\nfrom gosanke.topic import Topic, TopicLocked\n"
                "t = Topic(sys.argv[1])\ntry: t.acquire()\n"
                "except TopicLocked: sys.exit(5)\nelse: t.release()")
        cmd = [sys.executable, "-B", "-X", "utf8", "-c", code, str(t.dir)]
        t.acquire()
        try:
            self.assertEqual(subprocess.run(cmd, cwd=ROOT, timeout=10).returncode, 5)
        finally:
            t.release()
        self.assertEqual(subprocess.run(cmd, cwd=ROOT, timeout=10).returncode, 0)

    def test_state_io_retry(self):
        t = self.make_topic()
        st = t.load_state()
        replace = os.replace
        seen = []
        def busy(src, dst):
            seen.append(Path(src).name)
            if len(seen) <= 2:
                raise PermissionError("占用")
            replace(src, dst)
        with patch("gosanke.topic.os.replace", busy):
            t.save_state(st)
        for n in (os.getpid(), threading.get_ident()):
            self.assertIn(str(n), seen[0])
        with patch.object(Path, "read_text", side_effect=[PermissionError("占用"), json.dumps(st)]):
            self.assertEqual(t.load_state(), st)
        self.assertFalse(list(t.dir.glob("*.tmp")))

    def test_state_replace_while_reading(self):
        t = self.make_topic()
        st = t.load_state()
        with t.state_file.open("r", encoding="utf-8") as reader:
            # 用真正的 Windows 只读句柄占用文件，在第一次退避时释放。
            with patch("gosanke.topic.time.sleep", side_effect=lambda _: reader.close()) as wait:
                t.save_state({**st, "phase": "vote"})
                self.assertTrue(wait.called)
        self.assertEqual(t.load_state()["phase"], "vote")
        with patch("gosanke.topic.os.replace", side_effect=PermissionError("持续占用")), \
                patch("gosanke.topic.time.sleep") as wait:
            with self.assertRaises(PermissionError):
                t.save_state(st)
            self.assertAlmostEqual(sum(c.args[0] for c in wait.call_args_list), 2)
        self.assertEqual(t.load_state()["phase"], "vote")
        self.assertFalse(list(t.dir.glob("*.tmp")))

    def test_resume_keeps_before_snapshot(self):
        o = self.ready()
        def change(m, s):
            (self.project / "清单外.txt").write_text("x", encoding="utf-8")
        o.members["antigravity"].behavior["execute"] = change
        before = snapshot.take(self.project)
        with patch.object(snapshot, "take", side_effect=[before, RuntimeError("模拟中断")]):
            with self.assertRaises(RuntimeError):
                o.phase_execute()
        resumed = self.orch(o.t, o.members)
        resumed.phase_execute()
        task = resumed.st["tasks"]["T1"]
        self.assertEqual(task["last_outside"], ["清单外.txt"])
        self.assertIn("T1.txt", task["history"][0]["touched"])
        self.assertEqual(len(o.members["antigravity"].calls), 1)

    def test_interrupted_writer_never_relaunched(self):
        o = self.ready()
        def crash(m, s):
            (self.project / "T1.txt").write_text("已执行", encoding="utf-8")
            raise RuntimeError("回执前中断")
        o.members["antigravity"].behavior["execute"] = crash
        with self.assertRaises(RuntimeError):
            o.phase_execute()
        o = self.orch(o.t, o.members)
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")
        self.assertEqual(o.st["tasks"]["T1"]["history"][0]["touched"], ["T1.txt"])
        self.assertEqual(len(o.members["antigravity"].calls), 1)

    def test_legacy_state_defaults(self):
        o = self.ready("vote")
        o.st.pop("vote_revisions", None)
        o.st["results"]["synthesize:r0"] = {"member": "antigravity", "ok": True}
        o.save()
        o = self.orch(o.t, o.members)
        o.phase_vote()
        self.assertFalse(o.members["antigravity"].calls)
        self.assertEqual(o.st["phase"], "execute")
        write_output(o.t.path("执行", "T1_a1_antigravity.md"), {"status": "done"})
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")
        self.assertFalse(o.members["antigravity"].calls)

    def test_no_write_retry_after_timeout(self):
        o = self.ready()
        def timeout(m, s):
            with (self.project / "T1.txt").open("a", encoding="utf-8") as f:
                f.write("A")
            return CallResult(False, error="超时")
        o.members["antigravity"].behavior["execute"] = timeout
        o.phase_execute()
        self.assertEqual((self.project / "T1.txt").read_text(encoding="utf-8"), "A")
        self.assertIn("T1.txt", o.st["tasks"]["T1"]["history"][0]["touched"])

    def test_budget_resumes_fix_only(self):
        o = self.ready()
        o.st["max_calls"] = 1
        o.save()
        def bad(m, s):
            if ".fix" not in s.prompt_file.name:
                return CallResult(True, text="没有 JSON", session_id="original")
            write_output(s.output_file, {"status": "done"})
            return CallResult(True)
        m = o.members["antigravity"]
        m.behavior["execute"] = bad
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        o.resolve("answer", "5")
        resumed = self.orch(o.t, o.members)
        resumed.phase_execute()
        self.assertEqual(len(m.calls), 2)
        self.assertIn(".fix", m.calls[-1].prompt_file.name)
        self.assertEqual(m.calls[-1].session_id, "original")
        self.assertEqual(resumed.st["tasks"]["T1"]["status"], "reviewing")

    def test_attempt_files_are_isolated(self):
        o = self.ready("vote")
        def vote(m, s):
            if len(m.calls) == 1:
                write_output(s.output_file, {"vote": "agree"})
                return CallResult(False, error="超时")
            return CallResult(True, text='{"vote":"amend","amendments":["补测试"]}')
        m = o.members["codex"]
        m.behavior["vote"] = vote
        o.phase_vote()
        self.assertNotEqual(m.calls[0].output_file, m.calls[1].output_file)
        self.assertEqual(o.st["phase"], "synthesize")
        self.assertIn("agree", m.calls[0].output_file.read_text(encoding="utf-8"))

    def test_failed_chair_output_not_reused(self):
        o = self.ready("synthesize", call_retries=0)
        def failed(m, s):
            write_output(s.output_file, {**PLAN, "summary": "失败者草稿"})
            return CallResult(False, error="失败")
        o.members["claude"].behavior["synthesize"] = failed
        o.phase_synthesize()
        o.phase_synthesize()
        self.assertEqual(len(o.members["antigravity"].calls), 1)
        self.assertNotEqual(o.st["plan"]["summary"], "失败者草稿")
        self.assertNotEqual(o.members["claude"].calls[0].output_file, o.members["antigravity"].calls[0].output_file)

    def test_plan_author_cannot_vote(self):
        o = self.ready("synthesize")
        o.st["absent"] = {"claude": "缺席"}
        o.phase_synthesize()
        o.st["absent"].clear()
        o.save()
        o = self.orch(o.t, o.members)
        o.phase_vote()
        self.assertFalse(o.members["antigravity"].phase_calls("vote"))
        self.assertIn("主席 antigravity", o.members["claude"].phase_calls("vote")[0].prompt)
        self.assertEqual(o.st["plan_author"], "antigravity")

    def test_finalize_log_in_topic(self):
        from gosanke.agents import CodexMember
        from gosanke.winutil import ProcResult
        o = self.ready("finalize")
        m = CodexMember("codex", {"adapter": "script", "task_script": "mock-codex.ps1"})
        out = o.t.path("结论.md")
        spec = o._spec("codex", "finalize", "finalize", "收尾", o.t.path("提示.md"), out, None, "结论")
        with patch.object(m, "ensure_gateway", return_value="模拟"), patch("gosanke.agents.run_process",
                return_value=ProcResult(0, "----- Codex 汇报 -----成功", "", False, 0)) as run:
            m.call(spec)
        cmd = run.call_args.args[0]
        self.assertEqual(Path(cmd[cmd.index("-LogRoot") + 1]), o.t.path("派活记录", "codex"))

    def test_human_revision_not_vote_revision(self):
        o = self.ready("synthesize", max_revisions=1)
        for kind, action in [("questions", "answer"), ("approve_plan", "reject"), ("escalation", "answer")]:
            o.pend(kind, "请决定")
            o.resolve(action, "请补测试")
            o.phase_synthesize()
            o.members["codex"].behavior["vote"] = lambda m, s: CallResult(
                True, text='{"vote":"amend","amendments":["补测试"]}')
            o.phase_vote()
            self.assertEqual(o.st["phase"], "synthesize")
            self.assertEqual(o.st["vote_revisions"], 1)
        self.assertEqual(o.st["plan_version"], 6)

    def test_finalize_keeps_draft(self):
        o = self.ready("finalize", invalid_json_retries=0)
        def draft(m, s):
            s.output_file.write_text("主席原文不可丢", encoding="utf-8")
            return CallResult(True)
        o.members["claude"].behavior["finalize"] = draft
        o.phase_finalize()
        text = o.t.path("结论.md").read_text(encoding="utf-8")
        self.assertIn("主席原文不可丢", text)
        self.assertIn("兜底", text)
        self.assertEqual(o.st["outcome"], "partial")

    def test_runtime_outside_project(self):
        from gosanke.agents import AntigravityMember
        with patch.object(Path, "home", return_value=self.tmp), patch.object(Path, "mkdir"):
            path = AntigravityMember("antigravity", {})._last_file()
        self.assertEqual(path.parent, self.tmp / ".gosanke")
        (self.project / ".runtime").mkdir()
        (self.project / ".runtime" / "time.txt").write_text("1", encoding="utf-8")
        self.assertEqual(snapshot.take(self.project)["files"], {})
        with patch.object(snapshot, "is_git", return_value=True), \
                patch.object(snapshot, "_git_dirty", return_value=[".runtime/time.txt"]):
            self.assertEqual(snapshot.take(self.project)["files"], {})

    def test_retry_clears_only_blocked_reviewers(self):
        o = self.ready()
        tasks = o.st["tasks"]
        tasks["T1"]["review_skip"] = ["claude", "codex"]
        tasks["T2"]["review_skip"] = ["claude"]
        o.save()
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "members")
        o = self.orch(o.t, o.members)
        o.resolve("answer", "重试")
        self.assertEqual(o.st["tasks"]["T2"]["review_skip"], ["claude"])
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")

    def test_redo_resets_review_skip(self):
        o = self.ready(invalid_json_retries=0)
        for m in ("codex", "claude"):
            o.members[m].behavior["review"] = lambda m, s: CallResult(True, text="格式错误")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "task_blocked")
        self.assertEqual(set(o.st["tasks"]["T1"]["review_skip"]), {"codex", "claude"})
        o.members["codex"].behavior.clear()
        o.resolve("answer", "重新审查")
        self.assertEqual(o.st["tasks"]["T1"]["review_skip"], [])
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["attempt"], 1)  # 审查卡住，不能重跑执行

    def test_retry_exhausted_invalid_voter(self):
        o = self.ready("vote", members={"codex": {"max_calls": 1}}, invalid_json_retries=1)
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(True, text='{"vote":"错"}')
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "members")
        self.assertIn("无效 1，缺席 0", o.t.ledger_file.read_text(encoding="utf-8"))
        o.resolve("answer", "重试")
        o = self.orch(o.t, o.members)
        self.assertEqual(o.run(), "done")
        ledger = o.t.ledger_file.read_text(encoding="utf-8")
        self.assertIn("此前投过无效票，已达个人调用上限，本轮按缺席处理", ledger)
        self.assertIn("应投 2，实投 1，有效 1，无效 0，缺席 1", ledger)
        self.assertEqual(len(o.members["codex"].calls), 1)
        self.assertNotIn("全票同意", ledger)

    def test_review_fix_accepts_reply_only(self):
        o = self.ready()
        def review(m, s):
            if ".fix" in s.prompt_file.name:
                return CallResult(True, text='{"verdict":"fail","issues":[{"severity":"high"}]}')
            write_output(s.output_file, {"verdict": "pass", "issues": [{"severity": "high"}]}, "原始证据")
            return CallResult(True)
        m = o.members["codex"]
        m.behavior["review"] = review
        o.phase_execute()
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "rework")
        self.assertEqual(o.st["tasks"]["T1"]["review_skip"], [])
        for file in (m.calls[-1].output_file, Path(o.st["tasks"]["T1"]["last_review_file"])):
            text = file.read_text(encoding="utf-8")
            self.assertIn("原始证据", text)
            self.assertEqual(extract_json(text)["verdict"], "fail")

    def test_initial_reply_cannot_hide_review(self):
        o = self.ready()
        f = o.t.path("审查", "首次.md")
        for original in ({"verdict": "fail", "issues": []}, {"issues": [{"severity": "medium"}]},
                         {"verdict": "pass", "issues": [{"severity": "high"}]}):
            with self.subTest(original=original):
                write_output(f, original)
                before = f.read_bytes()
                _, errors, _ = o._read_output("review", f, '{"verdict":"pass","issues":[]}')
                self.assertTrue(errors)
                self.assertEqual(f.read_bytes(), before)
                fixed, errors, _ = o._read_output("review", f, '{"verdict":"fail","issues":["缺陷"]}')
                self.assertFalse(errors)
                self.assertEqual(fixed["verdict"], "fail")

    def test_review_fix_can_correct_severity(self):
        o = self.ready()
        f = o.t.path("审查", "修正.md")
        write_output(f, {"verdict": "pass", "issues": [{"severity": "严重"}]})
        reply = '已复核，示例见下。\n```text\n低风险\n```\n{"verdict":"pass","issues":[{"severity":"low"}]}'
        data, errors, _ = o._read_output("review", f, reply, from_fix=True)
        self.assertFalse(errors)
        self.assertEqual(data["verdict"], "pass")
        self.assertEqual(o._read_output("review", f, "")[0], data)
        write_output(f, {"verdict": "fail", "issues": [{"severity": "高"}]})
        self.assertEqual(o._read_output("review", f, reply, from_fix=True)[0]["verdict"], "fail")

    def test_blocking_severity_aliases(self):
        for level in ("HIGH", " medium ", "critical", "Blocker", "severe", "高", "中", "严重", "致命", "一般",
                      "low", "轻微"):
            with self.subTest(level=level):
                _, errors, _ = normalize("review", {"verdict": "pass", "issues": [{"severity": level}]})
                self.assertEqual(bool(errors), level not in ("low", "轻微"))

    def test_runtime_home_and_override(self):
        from gosanke.agents import make_members
        cfg = load_config()
        with patch.object(Path, "home", return_value=self.tmp), patch.dict(os.environ, {"LOCALAPPDATA": str(self.tmp / "app")}):
            with patch.object(Path, "mkdir"):
                default = make_members(cfg)["antigravity"]._last_file()
            self.assertEqual(default, self.tmp / ".gosanke" / "antigravity-last-call.txt")
            cfg["runtime_dir"] = str(self.tmp / "共用 记录")
            custom = make_members(cfg)["antigravity"]._last_file()
            self.assertEqual(custom, Path(cfg["runtime_dir"]) / default.name)
            self.assertTrue(custom.parent.is_dir())

    def test_execution_mismatch_answer_or_skip(self):
        for action in ("answer", "skip"):
            with self.subTest(action=action):
                o = self.ready()
                active = {"key": "execute:T2:a3", "member": "codex", "stage": "started",
                          "before": snapshot.take(self.project), "file": str(o.t.path("执行", "现场.md"))}
                o.st["active_execution"] = deepcopy(active)
                o.save()
                self.assertEqual(o.run(), "await_human")
                p = o.st["pending_human"]
                self.assertEqual((p["kind"], p["task"]), ("task_blocked", "T2"))
                self.assertIn("T2", p["text"])
                self.assertIn("第 3 次", p["text"])
                self.assertEqual(o.st["active_execution"], active)
                self.assertFalse(any(m.calls for m in o.members.values()))
                o = self.orch(o.t, o.members)
                o.resolve(action, "已核实，请重做" if action == "answer" else "")
                self.assertEqual(o.run(), "done")
                self.assertNotIn("active_execution", o.st)
                self.assertEqual(o.st["tasks"]["T1"]["status"], "done")
                task = o.st["tasks"]["T2"]
                self.assertEqual(task["status"], "done" if action == "answer" else "skipped")
                self.assertEqual(task["attempt"], 4 if action == "answer" else 3)
                self.assertEqual(o.st["archived_executions"][-1], active)

    def test_mismatch_does_not_reopen_completed_task(self):
        o = self.ready()
        o.st["tasks"]["T1"].update(status="done", attempt=1)
        o.st["active_execution"] = {"key": "execute:T1:a1", "stage": "started", "member": "antigravity"}
        o.save()
        self.assertEqual(o.run(), "await_human")
        pending = o.st["pending_human"]
        self.assertEqual(pending["task"], "T2")
        self.assertIn("任务 T1 第 1 次尝试", pending["text"])
        self.assertIn("重做 T2", pending["text"])
        o.resolve("answer", "已核实，继续 T2")
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["attempt"], 1)
        self.assertFalse(o.members["antigravity"].phase_calls("execute"))

    def test_escalation_exact_agreement(self):
        o = self.ready()
        for text in ("按主席计划", "按主席的来", "就这样", "同意", "可以", "同意 B 的方案", "可以，先改测试"):
            with self.subTest(text=text):
                o.pend("escalation", "请裁决", ["A. 主席计划", "B. 别的方案"])
                o.resolve("answer", text)
                self.assertEqual(o.st["phase"], "synthesize" if text in ("同意 B 的方案", "可以，先改测试") else "execute")
                self.assertEqual(o.st["human_inputs"][-1]["text"], text)

    def test_fix_error_survives_budget_pause(self):
        o = self.ready()
        o.st["max_calls"] = 1
        o.save()
        def execute(m, s):
            if ".fix" in s.prompt_file.name:
                return CallResult(True, text='{"status":"done"}')
            return CallResult(True, text='{"status":"bogus"}')
        m = o.members["antigravity"]
        m.behavior["execute"] = execute
        self.assertEqual(o.run(), "await_human")
        self.assertIn("bogus", str(o.t.load_state()["active_execution"].get("errors")))
        o.resolve("answer", "5")
        self.orch(o.t, o.members).phase_execute()
        self.assertIn("bogus", m.calls[-1].prompt)
        self.assertEqual(len(m.calls), 2)

    def test_budget_before_dispatch_has_no_active(self):
        for owner in ("antigravity", "labor:magpie"):
            with self.subTest(owner=owner):
                o = self.ready()
                o.st["max_calls"] = 0
                o.st["tasks"]["T1"]["owner"] = owner
                o.save()
                self.assertEqual(o.run(), "await_human")
                self.assertEqual(o.st["pending_human"]["kind"], "budget")
                self.assertNotIn("active_execution", o.t.load_state())

    def test_finalize_preserves_fix_only_draft(self):
        o = self.ready("finalize")
        def draft(m, s):
            if ".fix" in s.prompt_file.name:
                s.output_file.write_text("补交才有正文", encoding="utf-8")
            return CallResult(True, text="没有 JSON")
        o.members["claude"].behavior["finalize"] = draft
        o.phase_finalize()
        self.assertTrue(o.st["results"]["finalize"]["file"].endswith(".fix1.md"))
        self.assertIn("补交才有正文", o.t.path("结论.md").read_text(encoding="utf-8"))

    def test_propose_checks_limits_first(self):
        o = self.ready("propose", members={"codex": {"max_calls": 0}, "claude": {"max_calls": 0}})
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "members")
        self.assertEqual(o.st["counters"]["total"], 0)

    def test_quorum_missing_member_settings(self):
        o = self.ready()
        o.cfg["members"].pop("codex")
        self.assertTrue(o.has_quorum("propose"))
        o.cfg.pop("members")
        self.assertTrue(o.has_quorum("vote"))

    def test_labor_recreates_execution_dir(self):
        o = self.ready()
        o.st["tasks"]["T1"]["owner"] = "labor:magpie"
        o.t.path("执行").rmdir()
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "reviewing")
        self.assertTrue(Path(o.st["tasks"]["T1"]["last_exec_file"]).is_file())

    def test_skip_help_rejects_note(self):
        from gosanke import cli
        import io
        from contextlib import redirect_stdout, redirect_stderr
        with redirect_stdout(io.StringIO()) as help_text, self.assertRaises(SystemExit) as exit_help:
            cli.main(["skip", "--help"])
        self.assertEqual(exit_help.exception.code, 0)
        self.assertNotIn("[text]", help_text.getvalue())
        with patch.object(cli, "resolve_topic") as lookup, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            cli.main(["skip", "测试", "多余附言"])
        self.assertEqual(err.exception.code, 2)
        lookup.assert_not_called()
        o = self.ready()
        o._pend_task("approve_task", o.st["tasks"]["T1"], "开工吗")
        with patch("builtins.print"), patch("gosanke.orchestrator.make_members", return_value=o.members), \
                patch("gosanke.orchestrator.LaborPool", return_value=o.labor):
            self.assertEqual(cli.main(["skip", str(o.t.dir), "--no-start"]), 0)
        self.assertEqual(o.t.load_state()["tasks"]["T1"]["status"], "skipped")


class TestSecondBatch(Base):
    ready = TestFirstBatch.ready

    def test_first_batch_guards(self):
        o = self.ready()
        o.cfg.pop("members")
        self.assertTrue(o.has_quorum("execute"))
        o.st["absent"] = {"claude": "不可用", "codex": "不可用"}
        with patch.object(o.t, "save_state", wraps=o.t.save_state) as save:
            o.phase_execute()
            self.assertEqual(save.call_count, 1)
            self.assertEqual(o.t.load_state()["pending_human"]["task"], "T1")
        self.assertFalse(o.members["antigravity"].calls)
        o.resolve("answer", "重试")
        o.st["tasks"]["T1"]["owner"] = "labor:magpie"
        o.t.path("执行").rmdir()
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "reviewing")

    def test_scope_segments(self):
        outside = snapshot.outside_scope
        self.assertEqual(outside([".env", "env", ".github/a"], ["./.env", ".github/"]), ["env"])
        for pattern in (".", "./"):
            self.assertEqual(outside(["a", "b/c"], [pattern]), [])
        paths = ["Src/a.py", "src/b/c.py", "src/a/b/d.py"]
        self.assertEqual(outside(paths, ["SRC/"]), [])
        self.assertEqual(outside(paths, ["src/*.py"]), paths[1:])
        self.assertEqual(outside(paths, [r".\src\**\*.py"]), [])
        self.assertEqual(outside(paths, ["src/**"]), [])

    def test_watch_beyond_limit(self):
        for name in ("first", "last"):
            (self.project / name).write_text("a", encoding="utf-8")
        with patch.object(snapshot, "MAX_FILES", 1):
            s = snapshot.take(self.project, watch=["./first", "./last"])
        self.assertTrue(s["truncated"])
        self.assertEqual(set(s["files"]), {"first", "last"})

    @patch.dict(os.environ, GIT_FIXTURE_ENV)
    def test_git_subdir_watch_diff(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.project), *args], check=True, capture_output=True)
        git("init", "-q")
        sub = self.project / "包 名"
        sub.mkdir()
        a, b = sub / "a.py", sub / "b.py"
        for f in (a, b):
            f.write_text("original\n", encoding="utf-8")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false",
            "commit", "-qm", "临时基线")
        b.write_text("dirty", encoding="utf-8")
        before = snapshot.take(sub, watch=["./a.py"])
        a.write_text("staged", encoding="utf-8")
        git("add", "包 名/a.py")
        b.write_text("changed", encoding="utf-8")
        (self.project / "其他.txt").write_text("无关", encoding="utf-8")
        after = snapshot.take(sub, watch=[r".\a.py"])
        with self.subTest("子目录"):
            self.assertEqual(snapshot.all_touched(snapshot.diff(before, after)), ["a.py", "b.py"])
            self.assertNotIn("missing", after["files"].values())
        with self.subTest("暂存"):
            text = snapshot.git_diff_text(sub, ["a.py", "b.py"])
            self.assertIn("+staged", text)
            self.assertIn("+changed", text)
        with self.subTest("空列表"):
            self.assertEqual(snapshot.git_diff_text(sub, []), "")
        with self.subTest("归一化"):
            s = snapshot.take(self.project, watch=[r".\包 名\a.py", "./包 名/a.py"])
            self.assertEqual(sum(k.endswith("a.py") for k in s["files"]), 1)
        with self.subTest("大小写"):
            (sub / "new.py").write_text("initial", encoding="utf-8")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false",
                "commit", "-qm", "第二个临时基线")
            before = snapshot.take(sub, watch=["./NEW.PY"])
            (sub / "new.py").write_text("update", encoding="utf-8")
            after = snapshot.take(sub, watch=["./NEW.PY"])
            self.assertEqual(snapshot.all_touched(snapshot.diff(before, after)), ["new.py"])

    def test_json_priority_and_truncation(self):
        good = '```JSON\n{"vote":"agree"}\n```\n'
        self.assertEqual(extract_json(good + '```\n{"vote":"dissent"}\n```')["vote"], "agree")
        self.assertEqual(extract_json(good + '```jsonc\n{"vote":"amend"}\n```')["vote"], "amend")
        for broken in ('```json\n{"vote":"dissent"', '```json\n{"x":{"vote":"agree"}\n```',
                       '```json\n{"vote":"agree"}', '{"x":{"vote":"agree"}'):
            with self.subTest(broken=broken):
                self.assertIsNone(extract_json(broken))
                self.assertIsNone(extract_json(good + broken) if broken.startswith("```") else extract_json(broken))
        self.assertEqual(extract_json('```\n{"x":1}\n```\n{"x":2}'), {"x": 1})

    def test_json_strings_and_types(self):
        literal = '示例 "a,]b" \\ c,}'
        text = '```json\n{"s":' + json.dumps(literal) + ',"arr":[1,],}\n```'
        self.assertEqual(extract_json(text), {"s": literal, "arr": [1]})
        for phase, obj in [("propose", {"tasks": True}), ("critique", {"reviews": 1}),
                           ("vote", {"vote": "agree", "labor_requests": {"prompt": "x"}}),
                           ("vote", {"vote": "amend", "amendments": 1}), ("review", {"issues": 1, "verdict": "pass"}),
                           ("execute", {"status": "done", "labor_requests": 42})]:
            with self.subTest(obj=obj):
                self.assertTrue(normalize(phase, obj)[1])

    def test_json_reverse_complete_blocks(self):
        first = '```json\n{"x":1}\n```\n'
        self.assertEqual(extract_json(first + '```json\n[1,2]\n```'), {"x": 1})
        self.assertIsNone(extract_json(first + '```json\n{"x": { "x":2}\n```'))
        self.assertIsNone(extract_json('```python\n{"vote":"agree"}\n```'))
        self.assertEqual(extract_json('前言 {"x":1} 末尾 {"x":2}'), {"x": 2})

    def test_unfinished_file_needs_fix(self):
        o = self.ready()
        f = o.t.path("发言", "投票.md")
        f.write_text('```json\n{"vote":"dissent","dissent":{"point":"错"}', encoding="utf-8")
        reply = '{"vote":"agree"}'
        self.assertTrue(o._read_output("vote", f, reply)[1])
        self.assertFalse(o._read_output("vote", f, reply, from_fix=True)[1])
        self.assertEqual(extract_json(f.read_text(encoding="utf-8"))["vote"], "agree")

    def test_quota_and_resume_messages(self):
        from gosanke.agents import ClaudeMember, AntigravityMember
        from gosanke.winutil import ProcResult
        spec = self.spec(self.ready())
        spec.session_id = "旧会话"
        with patch("gosanke.agents.run_process") as run:
            for adapter in (ClaudeMember("claude", {"exe": "mock"}).call,
                            AntigravityMember("antigravity", {"exe": "mock"})._call):
                run.return_value = ProcResult(1, "", "No conversation found with session ID", False, 0)
                self.assertTrue(adapter(spec).resume_failed)
                run.return_value = ProcResult(1, "", "model provider does not match the thread", False, 0)
                self.assertTrue(adapter(spec).resume_failed)
                run.return_value = ProcResult(1, "quota exceeded", "warning", False, 0)
                self.assertFalse(adapter(spec).retryable)

    def test_old_task_id_guard(self):
        o = self.ready()
        task = o.st["tasks"]["T1"]
        task["id"] = "bad/id"
        o.phase_execute()
        self.assertEqual(o.st["phase"], "await_human")
        self.assertFalse(any(m.calls for m in o.members.values()))

    def test_json_invalid_fields_are_errors(self):
        for phase, obj in [("vote", {"vote": "agree", "dissent": 123}),
                           ("propose", {"summary": "x", "approach": "y", "tasks": [False]}),
                           ("critique", {"reviews": [{"of": "codex", "agree": "同意"}, 1]}),
                           ("review", {"verdict": "fail", "issues": [None]}),
                           ("synthesize", {"tasks": [{"id": "T", "owner": "codex", "instructions": "x", "files": 3}]})]:
            with self.subTest(phase=phase):
                self.assertTrue(normalize(phase, obj)[1])

    def test_minimum_content(self):
        for phase, obj in [("propose", {"summary": "x"}), ("propose", {"approach": "x"}),
                           ("critique", {"reviews": []}), ("vote", {"vote": "amend", "amendments": [{}]}),
                           ("vote", {"vote": "amend", "amendments": [" "]}),
                           ("vote", {"vote": "dissent", "dissent": {"failure_mode": "崩溃"}})]:
            with self.subTest(obj=obj):
                self.assertTrue(normalize(phase, obj)[1])
        self.assertFalse(normalize("vote", {"vote": "agree"})[1])

    def test_invalid_json_exhausted_logs_failure(self):
        # 观察台靠这行“失败”日志结束“正在补交”（Astra 复审观察台 N5）
        o = self.ready("vote", invalid_json_retries=1)
        logs = []
        o.log = logs.append
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(True, text='{"vote":"错"}')
        o.phase_vote()
        mine = [x for x in logs if x.startswith(f"{o.disp('codex')} · 表决：")]
        self.assertIn("JSON 不合格", mine[-2])
        self.assertTrue(mine[-1].startswith(f"{o.disp('codex')} · 表决：失败"), mine)

    def test_critique_must_review_real_peer(self):
        o = self.ready("propose", invalid_json_retries=0)
        o.st["absent"]["codex"] = "缺席"
        o.phase_propose()
        for mid, target in [("claude", "claude"), ("antigravity", "codex")]:
            o.members[mid].behavior["critique"] = lambda m, s, who=target: CallResult(
                True, text=json.dumps({"reviews": [{"of": who, "agree": ["可行"]}]}))
        o.phase_critique()
        for mid in ("claude", "antigravity"):
            self.assertFalse(o.st["results"]["critique:" + mid]["ok"])

    def test_task_ids_and_reviewer(self):
        for ids in (["a/b"], ["A:b"], ["."], ["a" * 33], ["T1", "t1"], [""], [2]):
            tasks = [{"id": x, "owner": "claude", "instructions": "x"} for x in ids]
            with self.subTest(ids=ids):
                self.assertTrue(normalize("synthesize", {"tasks": tasks})[1])
        plan = {"tasks": [{"id": "A-1_ok", "owner": "claude", "instructions": "x"}]}
        self.assertFalse(normalize("synthesize", deepcopy(plan))[1])
        self.assertTrue(normalize("synthesize", plan, enabled=["claude"])[1])

    def test_skipped_dependency_pauses(self):
        o = self.ready()
        o.st["tasks"]["T1"]["status"] = "skipped"
        o.save()
        self.assertEqual(o.run(), "await_human")
        self.assertFalse(o.members["codex"].calls)
        self.assertIn("T1", o.st["pending_human"]["text"])
        o.resolve("skip")
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["outcome"], "partial")

    def test_restore_skipped_prerequisite(self):
        o = self.ready()
        o.st["tasks"]["T1"]["status"] = "skipped"
        o.save()
        self.assertEqual(o.run(), "await_human")
        o.resolve("answer", "请恢复 T1")
        self.assertEqual(o.run(), "done")
        self.assertTrue(all(t["status"] == "done" for t in o.st["tasks"].values()))

    def test_retry_review_only(self):
        o = self.ready(invalid_json_retries=0)
        for mid in ("codex", "claude"):
            o.members[mid].behavior["review"] = lambda m, s: CallResult(True, text="不合格")
        self.assertEqual(o.run(), "await_human")
        o.members["codex"].behavior.clear()
        o.resolve("answer", "重新审查")
        self.assertEqual(o.run(), "done")
        self.assertEqual(len(o.members["antigravity"].phase_calls("execute")), 1)
        self.assertEqual(o.st["tasks"]["T1"]["attempt"], 1)

    def test_auto_rework_resets_reviewers(self):
        o = self.ready()
        o.phase_execute()
        t = o.st["tasks"]["T1"]
        t["review_skip"] = ["claude"]
        o.members["codex"].behavior["review"] = lambda m, s: CallResult(True, text='{"verdict":"fail","issues":["错"]}')
        o.phase_execute()
        self.assertEqual(t["status"], "rework")
        self.assertEqual(t["review_skip"], [])

    def test_strict_human_once(self):
        o = self.ready()
        o.st["policy"] = "strict"
        o.st["tasks"]["T1"].update(owner="human", reviewer=None)
        o.phase_execute()
        self.assertEqual(o.st["pending_human"]["kind"], "human_task")
        o.resolve("approve", "做完了")
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")

    def test_empty_index_no_io(self):
        from gosanke.topic import append_index
        t = self.make_topic()
        with patch.object(Path, "mkdir") as mkdir, patch("builtins.open") as opened:
            append_index({"index_file": ""}, t, "完成", "work", "完成", str(self.project))
        mkdir.assert_not_called()
        opened.assert_not_called()

    def test_readonly_failures_snapshot(self):
        for kind in ("error", "invalid", "exception", "budget"):
            with self.subTest(kind=kind):
                o = self.ready(invalid_json_retries=0, call_retries=0)
                def fail(m, s):
                    (self.project / (kind + ".txt")).write_text("改动", encoding="utf-8")
                    if kind == "exception":
                        raise RuntimeError("中断")
                    return CallResult(kind in ("invalid", "budget"), text="错误", error="失败")
                if kind == "budget":
                    o.cfg["invalid_json_retries"] = 1
                    o.st["max_calls"] = 1
                o.members["codex"].behavior["vote"] = fail
                try:
                    o.invoke("codex", "vote", "vote:r0:codex", {}, "发言/v.md")
                except (BudgetExceeded, RuntimeError):
                    pass
                self.assertIn(kind + ".txt", o.t.ledger_file.read_text(encoding="utf-8"))

    def test_fix_quota_stops(self):
        o = self.ready(invalid_json_retries=3)
        m = o.members["codex"]
        def vote(m, s):
            if ".fix" in s.prompt_file.name:
                return CallResult(False, retryable=False, error="额度用完", session_id="坏")
            return CallResult(True, text="坏票", session_id="好")
        m.behavior["vote"] = vote
        o.invoke("codex", "vote", "vote:r0:codex", {}, "发言/v.md")
        self.assertEqual(len(m.calls), 2)
        self.assertIn("额度用完", o.st["absent"]["codex"])
        self.assertNotEqual(o.st["sessions"].get("deliberate:codex"), "坏")

    def test_resume_free_retry_and_sessions(self):
        for retries in (0, 1):
            o = self.ready(call_retries=retries)
            o.st["sessions"]["deliberate:codex"] = "过期"
            def vote(m, s):
                if s.session_id:
                    return CallResult(False, resume_failed=True, error="丢失", session_id="坏")
                if len(m.calls) <= retries + 1:
                    return CallResult(False, session_id="坏", error="临时错误")
            m = o.members["codex"]
            m.behavior["vote"] = vote
            self.assertIsNotNone(o.invoke("codex", "vote", "v", {}, "发言/v.md"))
            self.assertEqual([s.session_id for s in m.calls], ["过期"] + [None] * (retries + 1))
            self.assertEqual(o.st["counters"]["total"], retries + 2)
            self.assertEqual(o.st["sessions"]["deliberate:codex"], "codex-sess")
        o = self.ready(call_retries=0)
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(False, session_id="坏")
        o.invoke("codex", "vote", "v", {}, "发言/v.md")
        self.assertNotIn("deliberate:codex", o.st["sessions"])

    def test_resume_write_and_fix(self):
        for stage in ("execute", "fix"):
            with self.subTest(stage=stage):
                o = self.ready(call_retries=0)
                o.st["sessions"]["execute:T1:antigravity"] = "旧"
                def call(m, s):
                    fix = ".fix" in s.prompt_file.name
                    if stage == "fix" and not fix:
                        return CallResult(True, text="坏 JSON", session_id="旧")
                    if s.session_id:
                        return CallResult(False, resume_failed=True, error="会话失效")
                    return CallResult(True, text='{"status":"done"}', session_id="新")
                m = o.members["antigravity"]
                m.behavior["execute"] = call
                o.phase_execute()
                self.assertEqual(o.st["tasks"]["T1"]["status"], "reviewing")
                self.assertEqual(o.st["sessions"]["execute:T1:antigravity"], "新")
                self.assertEqual(len(m.calls), 2 if stage == "execute" else 3)
                self.assertEqual(len(set(x.output_file for x in m.calls)), len(m.calls))

    def test_resume_error_after_writing_stops(self):
        o = self.ready()
        o.st["sessions"]["execute:T1:antigravity"] = "旧"
        def call(m, s):
            (self.project / "改动").write_text("一次", encoding="utf-8")
            return CallResult(False, resume_failed=True, session_id="坏")
        m = o.members["antigravity"]
        m.behavior["execute"] = call
        o.phase_execute()
        self.assertEqual(len(m.calls), 1)
        self.assertNotIn("execute:T1:antigravity", o.st["sessions"])
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")

    def test_resume_budget_rechecks_project(self):
        o = self.ready()
        o.st["sessions"]["execute:T1:antigravity"] = "旧"
        o.st["max_calls"] = 1
        o.save()
        m = o.members["antigravity"]
        m.behavior["execute"] = lambda m, s: CallResult(False, resume_failed=True) if s.session_id else None
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        self.assertNotIn("execute:T1:antigravity", o.st["sessions"])
        (self.project / "后续改动").write_text("x", encoding="utf-8")
        o.resolve("answer", "10")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "task_blocked")
        self.assertEqual(len(m.calls), 1)

    def test_missing_program_and_quota_stderr(self):
        from gosanke.agents import ClaudeMember, AntigravityMember
        from gosanke.winutil import ProcResult
        o = self.ready("vote", call_retries=0)
        spec = self.spec(o)
        with patch("gosanke.agents.run_process", return_value=ProcResult(1, "", "quota exceeded", False, 0)):
            for m in (ClaudeMember("claude", {"exe": "mock"}), AntigravityMember("antigravity", {"exe": "mock"})):
                call = m.call if m.id == "claude" else m._call
                self.assertFalse(call(spec).retryable)
        with patch.object(o.members["codex"], "call", side_effect=FileNotFoundError("找不到程序")):
            o.phase_vote()
        self.assertIn("codex", o.st["absent"])

    def spec(self, o):
        return o._spec("claude", "v", "vote", "测试", o.t.path("提示.md"), o.t.path("发言.md"), None, "测试")

    def test_adapter_empty_and_limits(self):
        from gosanke.agents import ClaudeMember, AntigravityMember
        from gosanke.winutil import ProcResult
        o = self.ready()
        spec = self.spec(o)
        claude = ClaudeMember("claude", {"exe": "mock"})
        agy = AntigravityMember("antigravity", {"exe": "mock"})
        with patch("gosanke.agents.run_process") as run:
            run.return_value = ProcResult(0, '{"result":"  "}', "", False, 0)
            self.assertFalse(claude.call(spec).ok)
            for call, payload in [(claude.call, '{"is_error":true,"result":"usage limit reached"}'),
                                  (agy._call, '{"status":"failed","error":"RESOURCE_EXHAUSTED"}'),
                                  (claude.call, "rate_limit_exceeded"), (agy._call, "HTTP 429")]:
                with self.subTest(payload=payload):
                    run.return_value = ProcResult(1, payload, "", False, 0)
                    self.assertFalse(call(spec).retryable)
            run.return_value = ProcResult(1, "临时故障", "", False, 0)
            self.assertTrue(agy._call(spec).retryable)

    def test_decode_mixed_lines(self):
        from gosanke.winutil import decode
        raw = "----- Codex 汇报 -----\r\n".encode() + "测试错误".encode("gbk") + b"\n"
        self.assertEqual(decode(raw), "----- Codex 汇报 -----\r\n测试错误\n")

    def req(self, *texts, kind="text", worker=""):
        return {"claude": {"labor_requests": [{"prompt": x, "kind": kind, "worker": worker, "why": "测试"}
                                                for x in texts]}}

    def test_labor_budget_resume_and_status(self):
        o = self.ready()
        o.st["max_calls"] = 1
        with self.assertRaises(BudgetExceeded):
            o.run_labor_requests("propose", self.req("一", "二", "三"))
        o = self.orch(o.t, o.members, o.labor)
        self.assertEqual(o.st["counters"]["total"], 1)
        o.st["max_calls"] = 10
        o.run_labor_requests("propose", self.req("一", "二", "三"))
        self.assertEqual(len(o.labor.asked), 2)
        o.count_call("claude")
        o.save()
        with redirect_stdout(io.StringIO()) as out:
            cli._status(o.t, o.cfg, 0)
        for item in ("共 3", "成员 1 次", "力工 2 次"):
            self.assertIn(item, out.getvalue())

    def test_labor_limits_persist(self):
        o = self.ready()
        o.run_labor_requests("propose", self.req("一", "二"))
        o = self.orch(o.t, o.members, o.labor)
        o.run_labor_requests("propose", self.req("一", "二", "三"))
        self.assertEqual(len(o.labor.asked), 2)
        o.labor.cfg["max_total"] = 2
        o.run_labor_requests("critique", self.req("四"))
        o.st["tasks"]["T1"]["owner"] = "labor:magpie"
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")
        self.assertEqual(o.st["counters"]["total"], 2)

    def test_old_labor_count_once(self):
        o = self.ready()
        o.st["counters"] = {"total": 2, "members": {"claude": 1, "labor:magpie": 1}}
        o.st["labor"] = [{"ran": True, "phase": "propose", "worker": "magpie"}, {"ran": False}]
        o.save()
        before = o.t.state_file.read_bytes()
        with redirect_stdout(io.StringIO()) as out:
            cli._status(o.t, o.cfg, 0)
        self.assertEqual(o.t.state_file.read_bytes(), before)
        self.assertIn("共 3", out.getvalue())
        o = self.orch(o.t, o.members)
        o.save()
        self.assertEqual(o.t.load_state()["counters"]["total"], 3)

    def test_labor_crash_reservation(self):
        o = self.ready()
        with patch.object(o.labor, "ask", side_effect=RuntimeError("模拟中断")), self.assertRaises(RuntimeError):
            o.run_labor_requests("propose", self.req("一"))
        o = self.orch(o.t, o.members, o.labor)
        o.run_labor_requests("propose", self.req("一", "二", "三"))
        self.assertEqual(len(o.labor.asked), 1)
        self.assertEqual(o.st["counters"]["total"], 2)

    def test_labor_write_phase_cap(self):
        o = self.ready()
        o.labor.cfg["max_per_phase"] = 1
        for t in o.st["tasks"].values():
            t["owner"] = "labor:magpie"
        o.save()
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["tasks"]["T2"]["status"], "blocked")
        self.assertEqual(o.st["counters"]["members"]["labor:magpie"], 1)

    def test_labor_api_null(self):
        pool = LaborPool({"labor": {"workers": [{"id": "api", "kind": "openai", "model": "test",
                                              "api_key_env": "GOSANKE_TEST_KEY", "base_url": "https://example.invalid"}]}})
        with patch.dict(os.environ, {"GOSANKE_TEST_KEY": "fake"}), patch("gosanke.labor.urllib.request.urlopen") as url:
            url.return_value.__enter__.return_value.read.return_value = b'{"choices":[{"message":null}]}'
            self.assertFalse(pool.ask("测试").ok)

    def test_labor_read_guard_and_failure(self):
        o = self.ready()
        def read(spec, worker, mode):
            (self.project / "越界.txt").write_text("x", encoding="utf-8")
            return CallResult(False, error="失败", usage={"out_of_bounds": True})
        with patch.object(o.labor, "run_agent", side_effect=read):
            o.run_labor_requests("propose", self.req("测试", kind="read"))
            o.st["tasks"]["T1"]["owner"] = "labor:magpie"
            o.phase_execute()
        self.assertFalse(o.st["results"]["execute:T1:a1"]["ok"])
        self.assertEqual(o.st["counters"]["total"], 2)
        log = o.t.ledger_file.read_text(encoding="utf-8")
        self.assertIn("越界.txt", log)
        self.assertIn("工作目录以外", log)

    def test_labor_lookup_and_bad_payload(self):
        p = LaborPool({"labor": {"enabled": True, "workers": [
            {"id": "magpie", "kind": "magpie", "model": "pick:deepseek"}]}})
        w = p.workers["magpie"]
        with self.subTest("未知"):
            self.assertIsNone(p.pick("typo"))
        with patch("gosanke.labor.urllib.request.urlopen") as url, patch("gosanke.labor.run_process") as script:
            read = url.return_value.__enter__.return_value.read
            read.side_effect = [b'{"data":[]}', b'{"data":[{"id":"deepseek-1"}]}', b'{"data":[{"id":"deepseek-2"}]}']
            with self.subTest("现查"):
                self.assertEqual([p.magpie_models(w) for _ in range(3)], [[], ["deepseek-1"], ["deepseek-2"]])
            read.side_effect = None
            read.return_value = b'{"content":[{"type":"text","text":null}]}'
            with patch.object(p, "resolve_model", return_value=("mock", "")):
                self.assertFalse(p.ask("x").ok)
            script.assert_not_called()

    def test_labor_request_phases(self):
        o = self.ready("vote")
        for phase, name in (("propose", "propose"), ("critique", "critique"), ("vote", "vote"),
                            ("synthesize", "synthesize_work"), ("execute", "execute"),
                            ("review", "review"), ("finalize", "finalize_work")):
            prompt = o.build_prompt("claude", name, phase, {}, o.t.path("输出.md"))
            with self.subTest(phase=phase):
                self.assertEqual("labor_requests" in prompt, phase in ("propose", "critique"))
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(
            True, text='{"vote":"agree","labor_requests":[{"prompt":"测试"}]}')
        o.phase_vote()
        self.assertFalse(o.labor.asked)
        self.assertIn("本阶段不处理力工请求", o.t.ledger_file.read_text(encoding="utf-8"))

    def test_removed_worker_never_redirects(self):
        o = self.ready()
        o.st["tasks"]["T1"]["owner"] = "labor:removed"
        o.phase_execute()
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")
        self.assertFalse(any(m.calls for m in o.members.values()))

    def test_agy_unreadable_time_and_timeout(self):
        from gosanke.agents import AntigravityMember
        m = AntigravityMember("antigravity", {"runtime_dir": str(self.tmp), "queue_timeout_sec": 0})
        with patch.object(m, "signature_ok", return_value=(True, "ok")), patch("gosanke.agents.NamedMutex") as mx, \
                patch.object(m, "_call", return_value=CallResult(True)) as call, \
                patch("gosanke.agents.time.sleep") as wait, redirect_stdout(io.StringIO()) as out:
            mx.return_value.acquire.return_value = False
            self.assertFalse(m.call(None).ok)
            mx.return_value.close.assert_called_once()
            call.assert_not_called()
            mx.return_value.acquire.return_value = True
            m._last_file().write_text("NaN", encoding="utf-8")
            self.assertTrue(m.call(None).ok)
            wait.assert_called_once_with(10)
            self.assertIn("⚠", out.getvalue())

    def test_doctor_worker_verdict(self):
        cfg = {"record_root": str(self.tmp), "members": {}, "labor": {"workers": [
            {"id": "magpie", "kind": "magpie", "model": "pick:deepseek"},
            {"id": "api", "kind": "openai", "model": "fake"}]}}
        with patch.object(LaborPool, "magpie_models", return_value=["kimi"]), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(cfg), 1)
        self.assertIn("✗ 力工 magpie", out.getvalue())
        self.assertIn("✗ 力工 api", out.getvalue())
        self.assertNotIn("全部正常", out.getvalue())

    def test_revive_only_releases_members(self):
        from types import SimpleNamespace
        o = self.ready()
        o.st["absent"] = {"codex": "失效", "claude": "失效"}
        with patch("builtins.print"), patch("gosanke.orchestrator.make_members", return_value=o.members):
            for kind in ("budget", "members"):
                o.pend(kind, "暂停", resume="vote")
                cli.cmd_write(o.t, SimpleNamespace(cmd="revive", member="codex"))
                saved = o.t.load_state()
                self.assertEqual(saved["phase"], "vote" if kind == "members" else "await_human")
                self.assertIn("claude", saved["absent"])

    def test_set_conflict(self):
        from types import SimpleNamespace
        for keys in (["members.claude.effort=low", "members.claude.effort.execute=high"],
                     ["members.claude.effort.execute=high", "members.claude.effort=low"],
                     ["members=0"], ["members.antigravity=false"], ["labor=false"]):
            args = SimpleNamespace(dir=str(self.project), brief=None, text="测试", members=None,
                                   no_critique=False, no_labor=False, set=keys, max_calls=None, chair=None,
                                   title="测试", mode=None, policy=None, start=False, run=False)
            with self.subTest(keys=keys), patch.object(Topic, "create") as create, redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.cmd_new(args, self.cfg), 2)
                self.assertIn("--set", out.getvalue())
                create.assert_not_called()

    def test_doctor_keeps_existing_probe(self):
        probe = self.tmp / ".probe"
        probe.write_text("已有文件", encoding="utf-8")
        cfg = {"record_root": str(self.tmp), "members": {}, "labor": {"enabled": False}}
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(cfg), 0)
        self.assertEqual(probe.read_text(encoding="utf-8"), "已有文件")

    def test_legacy_review_restart(self):
        o = self.ready()
        o.phase_execute()
        t = o.st["tasks"]["T1"]
        t.update(status="blocked", block_reason="没有可用的审查者（必须和执行者不是同一家）")
        o.phase_execute()
        o.resolve("answer", "继续")
        self.assertEqual(o.run(), "done")
        self.assertEqual(len(o.members["antigravity"].phase_calls("execute")), 1)

    def test_resume_quota_common_wording(self):
        from gosanke.agents import ClaudeMember
        from gosanke.winutil import ProcResult
        spec = self.spec(self.ready())
        with patch("gosanke.agents.run_process", return_value=ProcResult(
                1, json.dumps({"is_error": True, "result": "You've hit your limit · resets 8pm"}), "", False, 0)):
            self.assertFalse(ClaudeMember("claude", {"exe": "mock"}).call(spec).retryable)

    def test_topic_required_for_writes(self):
        from contextlib import redirect_stderr
        for cmd in ("approve", "answer", "reject", "skip", "revive", "cancel"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                cli.main([cmd])
            self.assertEqual(exc.exception.code, 2)
        t = self.make_topic()
        with patch.object(cli, "resolve_topic", return_value=t) as lookup, redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["status"]), 0)
            self.assertIsNone(lookup.call_args.args[0])

    def test_start_checks_child(self):
        t = self.make_topic()
        def launch(*args, **kwargs):
            with t.path("run.log").open("a", encoding="utf-8") as f:
                f.write("另一个进程已拿锁\n")
            return 12345, True
        with patch.object(cli, "start_detached", side_effect=launch), \
                patch.object(cli, "pid_alive", return_value=False, create=True), redirect_stdout(io.StringIO()) as out:
            self.assertNotEqual(cli._start(t), 0)
        self.assertIn("另一个进程已拿锁", out.getvalue())
        self.assertNotIn("已在后台启动", out.getvalue())
        with patch.object(cli, "start_detached", return_value=(12345, True)), \
                patch.object(cli, "pid_alive", return_value=True, create=True), \
                patch.object(t, "running_pid", side_effect=[0, 12345]) as pid, patch("builtins.print"):
            self.assertEqual(cli._start(t), 0)
            self.assertEqual(pid.call_count, 2)

    def test_start_unconfirmed(self):
        t = self.make_topic()
        with patch.object(cli, "start_detached", return_value=(12345, True)), \
                patch.object(cli, "pid_alive", return_value=True, create=True), \
                patch.object(t, "running_pid", return_value=9876), \
                patch("time.monotonic", side_effect=[0, 1, 2, 3, 4]), patch("time.sleep"), \
                redirect_stdout(io.StringIO()) as out:
            self.assertNotEqual(cli._start(t), 0)
        self.assertNotIn("已在后台启动", out.getvalue())

    def test_agy_exact_signer_before_version(self):
        from gosanke.agents import AntigravityMember
        m = AntigravityMember("antigravity", {"exe": __file__})
        with patch("gosanke.agents.run_process") as run, patch("gosanke.agents.authenticode") as sig:
            run.return_value.returncode = 0
            for subject in ("CN=Google LLC", "CN=测试, O=Google LLC Other", 'CN="示例, O=Google LLC, X", O=其他'):
                m._sig = None
                sig.return_value = ("Valid", subject)
                with self.subTest(subject=subject):
                    self.assertFalse(m.check()[0])
            run.assert_not_called()
            sig.return_value = ("Valid", "CN=测试, O=Google LLC, C=US")
            m._sig = None
            self.assertTrue(m.check()[0])
            run.assert_called_once()

    def test_agy_queue_and_cancellation(self):
        from gosanke.agents import AntigravityMember
        m = AntigravityMember("antigravity", {"runtime_dir": str(self.tmp)})
        with patch.object(m, "signature_ok", return_value=(True, "ok")), patch("gosanke.agents.NamedMutex") as mutex, \
                patch.object(m, "_call", return_value=CallResult(True)), patch("gosanke.agents.time.sleep"), \
                redirect_stdout(io.StringIO()) as out:
            lock = mutex.return_value
            lock.acquire.side_effect = [False, False, True]
            self.assertTrue(m.call(None).ok)
            self.assertTrue(all(c.args[0] <= 0.5 for c in lock.acquire.call_args_list))
            self.assertEqual(out.getvalue().count("正在排队等别的议题的反重力调用"), 1)
            lock.reset_mock()
            lock.acquire.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                m.call(None)
            lock.close.assert_called_once()

    def test_parallel_interrupt_cancels_queue(self):
        from gosanke.agents import AntigravityMember
        o = self.ready("vote", parallel=True)
        m = AntigravityMember("antigravity", {"runtime_dir": str(self.tmp), "queue_timeout_sec": 1})
        o.members["antigravity"] = m
        waiting = threading.Event()
        def acquire(seconds):
            waiting.set()
            o.cancel_queue.wait(1)
            return True
        def interrupt(_, **kwargs):
            self.assertTrue(waiting.wait(2))
            raise KeyboardInterrupt
        with patch.object(m, "signature_ok", return_value=(True, "ok")), patch("gosanke.agents.NamedMutex") as mx, \
                patch.object(m, "_call", return_value=CallResult(True, text='{"vote":"agree"}')) as call, \
                patch("gosanke.orchestrator.wait", side_effect=interrupt), patch("gosanke.agents.time.sleep"):
            mx.return_value.acquire.side_effect = acquire
            with self.assertRaises(KeyboardInterrupt):
                o.phase_vote()
            call.assert_not_called()
            mx.return_value.close.assert_called_once()

    def test_bad_instructions_and_labor(self):
        plan = {"tasks": [{"id": "A", "owner": "codex", "instructions": True}]}
        self.assertTrue(normalize("synthesize", plan)[1])
        self.assertTrue(normalize("propose", {"summary": "x", "approach": "y",
                        "labor_requests": [{"prompt": ["错"]}]})[1])

    def test_resume_normal_error_clears_old_on_fresh_success(self):
        o = self.ready(call_retries=1)
        o.st["sessions"]["deliberate:codex"] = "已失效"
        def call(m, s):
            return CallResult(False, error="会话续接失败", resume_failed=True) if s.session_id else CallResult(
                True, text='{"vote":"agree"}')
        o.members["codex"].behavior["vote"] = call
        o.phase_vote()
        self.assertNotIn("deliberate:codex", o.st["sessions"])

    def test_request_ignored_on_invalid_stage_result(self):
        o = self.ready("vote", invalid_json_retries=0)
        o.members["codex"].behavior["vote"] = lambda m, s: CallResult(
            True, text='{"vote":"错","labor_requests":[{"prompt":"查资料"}]}')
        o.phase_vote()
        self.assertIn("本阶段不处理力工请求", o.t.ledger_file.read_text(encoding="utf-8"))

    def test_agy_interval_io_failure(self):
        from gosanke.agents import AntigravityMember
        m = AntigravityMember("antigravity", {"runtime_dir": str(self.tmp), "min_interval_sec": 10})
        for method in ("read_text", "write_text"):
            m._last_file().write_text("1", encoding="utf-8")
            with self.subTest(method=method), patch.object(m, "signature_ok", return_value=(True, "ok")), \
                    patch("gosanke.agents.NamedMutex"), patch.object(m, "_call", return_value=CallResult(True)), \
                    patch.object(Path, method, side_effect=PermissionError("占用")), \
                    patch("gosanke.agents.time.sleep") as wait, redirect_stdout(io.StringIO()) as out:
                self.assertTrue(m.call(None).ok)
                wait.assert_called_with(10)
                self.assertIn("⚠", out.getvalue())


class TestBatchTwoReview(Base):
    ready = TestFirstBatch.ready
    req = TestSecondBatch.req

    def assert_clean_task(self, task):
        for key in ("retry_review", "skipped_dependency", "block_reason"):
            self.assertNotIn(key, task)

    def test_skip_review_then_redo_execution(self):
        # 分支 A：跳过审查卡住的 T1，恢复后卡在执行，第三次应重新执行。
        o = self.ready(invalid_json_retries=0)
        for mid in ("codex", "claude"):
            o.members[mid].behavior["review"] = lambda m, s: CallResult(True, text="无效")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["task"], "T1")
        o.resolve("skip")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["task"], "T2")
        o.resolve("answer", "恢复 T1")
        o.members["codex"].behavior.clear()
        o.members["antigravity"].behavior["execute"] = lambda m, s: CallResult(True, text='{"status":"blocked"}')
        self.assertEqual(o.run(), "await_human")
        o.resolve("answer", "按新方案重做 T1")
        first = o.st["tasks"]["T1"]
        self.assertEqual(first["status"], "pending")
        self.assert_clean_task(first)
        o.members["antigravity"].behavior.clear()
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["attempt"], 3)

    def test_skip_dependency_branch_preserves_done(self):
        # 分支 B：T2 与 T2b 都依赖 T1，T3 依赖 T2。
        o = self.ready()
        tasks = o.st["tasks"]
        for name, dep in (("T2b", "T1"), ("T3", "T2")):
            tasks[name] = dict(deepcopy(tasks["T2"]), id=name, depends=[dep], files=[name + ".txt"])
            o.st["task_order"].append(name)
        tasks["T1"]["status"] = "skipped"
        o.save()
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["task"], "T2")
        o.resolve("skip")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["task"], "T2b")
        o.resolve("answer", "恢复 T1")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["task"], "T3")
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")
        o.resolve("answer", "恢复 T2")
        o.members["codex"].behavior["execute"] = lambda m, s: CallResult(True, text='{"status":"blocked"}')
        self.assertEqual(o.run(), "await_human")
        o.resolve("answer", "重做 T2")
        self.assertEqual(o.st["tasks"]["T1"]["status"], "done")
        self.assertEqual(o.st["tasks"]["T2"]["status"], "pending")
        o.members["codex"].behavior.clear()
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T1"]["attempt"], 1)

    def test_pending_action_beats_stale_flags(self):
        o = self.ready()
        first, second = o.st["tasks"].values()
        first.update(status="skipped", retry_review=True, block_reason="旧原因", skipped_dependency="T2")
        second.update(retry_review=True, block_reason="旧原因")
        o.phase_execute()
        self.assertEqual(o.st["pending_human"].get("skipped_dependency"), "T1")
        o.resolve("answer", "恢复")
        self.assertEqual(first["status"], "pending")
        self.assert_clean_task(first)
        self.assert_clean_task(second)
        first.update(status="blocked", block_reason="执行失败", retry_review=True, skipped_dependency="T2")
        o.phase_execute()
        o.resolve("skip")
        self.assert_clean_task(first)

    def test_mismatch_forces_redo(self):
        o = self.ready()
        target = o.st["tasks"]["T2"]
        target.update(retry_review=True, skipped_dependency="T1", block_reason="没有可用的审查者")
        o.st["active_execution"] = {"key": "execute:T2:a4", "stage": "started", "member": "codex"}
        o.phase_execute()
        o.resolve("answer", "已核实，重做")
        self.assertEqual(target["status"], "pending")
        self.assertEqual(target["attempt_base"], 4)
        self.assert_clean_task(target)
        self.assertEqual(o.run(), "done")
        self.assertEqual(o.st["tasks"]["T2"]["attempt"], 5)

    def test_legacy_pending_matches_current_block(self):
        o = self.ready()
        first, second = o.st["tasks"].values()
        first.update(status="blocked", block_reason="没有可用的审查者（旧版）")
        o.st["pending_human"] = {"kind": "task_blocked", "task": "T1"}
        o.resolve("answer", "重审")
        self.assertEqual(first["status"], "reviewing")
        self.assert_clean_task(first)
        first.update(status="done")
        second.update(status="blocked", skipped_dependency="T1", retry_review=True,
                      history=[{"status": "blocked"}], block_reason="执行阶段卡住")
        o.st["pending_human"] = {"kind": "task_blocked", "task": "T2"}
        o.resolve("answer", "重做")
        self.assertEqual((first["status"], second["status"]), ("done", "pending"))
        self.assert_clean_task(second)

    def test_fast_child_exit_codes(self):
        from types import SimpleNamespace
        for phase, expected in (("await_human", 3), ("done", 0), ("execute", 1)):
            with self.subTest(phase=phase):
                o = self.ready()
                o.pend("approve_plan", "请批准")
                def launch(*args, **kwargs):
                    st = o.t.load_state()
                    self.assertEqual(st["phase"], "execute")
                    st["phase"] = phase
                    if phase == "await_human":
                        st["pending_human"] = {"kind": "human_task", "text": "请核实 T1", "resume": "execute"}
                    o.t.save_state(st)
                    return 23456, True
                with patch.object(cli, "start_detached", side_effect=launch), patch.object(cli, "pid_alive", return_value=False), \
                        patch("gosanke.orchestrator.make_members", return_value=o.members), \
                        redirect_stdout(io.StringIO()) as out:
                    rc = cli.cmd_write(o.t, SimpleNamespace(cmd="approve", text="", no_start=False))
                self.assertEqual(rc, expected)
                self.assertNotIn("PID 23456", out.getvalue())
                self.assertEqual("后台启动失败" in out.getvalue(), expected == 1)
                if expected == 3:
                    self.assertIn("请核实 T1", out.getvalue())
                    self.assertIn("gosanke approve", out.getvalue())
                if expected == 0:
                    self.assertIn("完结", out.getvalue())

    def test_exit_during_last_pid_check(self):
        t = self.make_topic()
        def launch(*args, **kwargs):
            t.save_state({**t.load_state(), "phase": "done"})
            return 23456, True
        with patch.object(cli, "start_detached", side_effect=launch), patch.object(t, "running_pid", return_value=23456), \
                patch.object(cli, "pid_alive", side_effect=[True, False]), patch("time.monotonic", side_effect=[1, 4]), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli._start(t), 0)
        self.assertIn("完结", out.getvalue())
        self.assertNotIn("PID 23456", out.getvalue())

    @patch.dict(os.environ, GIT_FIXTURE_ENV)
    def test_git_index_prefix_case_rename(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.project), *args], capture_output=True, check=True).stdout
        git("init", "-q")
        old = self.project / "Sub"
        (old / "App").mkdir(parents=True)
        for name in ("a.py", "out.py", "removed.py"):
            (old / "App" / name).write_text("original\n", encoding="utf-8")
        (old / "sibling.py").write_text("other\n", encoding="utf-8")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false",
            "commit", "-qm", "大小写基线")
        # 经中间名两步重命名，确保 Windows 真的改变了磁盘大小写，索引保持不动。
        renamed = self.project / "sub"
        old.rename(self.project / "rename_tmp").rename(renamed)
        self.assertIn("sub", [p.name for p in self.project.iterdir()])
        self.assertIn(b"Sub/App/out.py", git("ls-files", "-z"))
        sub = renamed / "App"
        before = snapshot.take(sub)
        (sub / "out.py").write_text("first change\n", encoding="utf-8")
        (sub / "removed.py").unlink()
        (sub / "new.py").write_text("new file\n", encoding="utf-8")
        (renamed / "sibling.py").write_text("unrelated\n", encoding="utf-8")
        after = snapshot.take(sub)
        with self.subTest("未指定 watch 的已跟踪改动"):
            self.assertEqual(snapshot.all_touched(snapshot.diff(before, after)), ["new.py", "out.py", "removed.py"])
        with self.subTest("索引大小写不同时的 diff"):
            text = snapshot.git_diff_text(sub, ["out.py", "removed.py", "new.py"])
            self.assertIn("+first change", text)
            self.assertIn("deleted file", text)
            self.assertIn("new file", text)
            self.assertNotIn("unrelated", text)
            self.assertNotIn("未跟踪）：out.py", text)
            self.assertNotIn("未跟踪）：removed.py", text)
        (sub / "out.py").write_text("second change\n", encoding="utf-8")
        self.assertEqual(snapshot.all_touched(snapshot.diff(after, snapshot.take(sub))), ["out.py"])

    def test_walk_watch_case_dedup(self):
        sub = self.project / "sub"
        sub.mkdir()
        f = sub / "a.py"
        f.write_text("1", encoding="utf-8")
        with patch.object(snapshot, "MAX_FILES", 1):
            before = snapshot.take(self.project, watch=["Sub/A.py"])
            f.write_text("222", encoding="utf-8")
            after = snapshot.take(self.project, watch=["Sub/A.py"])
        self.assertEqual(list(before["files"]), ["sub/a.py"])
        self.assertEqual(snapshot.all_touched(snapshot.diff(before, after)), ["sub/a.py"])

    def test_walk_case_across_cutoffs(self):
        before = {"kind": "walk", "truncated": True, "files": {"Sub/A.py": "1", "B": "old"}}
        after = {"kind": "walk", "truncated": True, "files": {"sub/a.py": "1", "b": "new"}}
        d = snapshot.diff(before, after)
        self.assertEqual((d["added"], d["removed"], d["changed"]), ([], [], ["b"]))

    def test_resume_word_boundaries(self):
        from gosanke.agents import _RESUME
        for msg in ("cannot connect to server session", "cannot write temp file in thread",
                    "no permission to read session", "notebook conversation", "sessionless resource not found"):
            with self.subTest(msg=msg):
                self.assertIsNone(_RESUME.search(msg))
        for msg in ("No conversation found", "no such thread", "unknown session", "conversation not found",
                    "invalid session ID", "thread expired", "找不到会话"):
            self.assertIsNotNone(_RESUME.search(msg))

    def test_labor_ledger_on_early_exit(self):
        for failure in ("budget", "exception"):
            with self.subTest(failure=failure):
                o = self.ready()
                o.st["max_calls"] = 1 if failure == "budget" else 4
                req = self.req("第一条", "第二条")
                with patch.object(o.labor, "ask", side_effect=[LaborAnswer(True, "已完成", "fake"), RuntimeError("模拟中断")]):
                    with self.assertRaises(BudgetExceeded if failure == "budget" else RuntimeError):
                        o.run_labor_requests("propose", req)
                self.assertIn("- L1：", o.t.ledger_file.read_text(encoding="utf-8"))
                if failure == "budget":
                    o = self.orch(o.t, o.members, o.labor)
                    o.st["max_calls"] = 4
                    o.run_labor_requests("propose", req)
                    log = o.t.ledger_file.read_text(encoding="utf-8")
                    self.assertEqual((log.count("- L1："), log.count("- L2：")), (1, 1))

    def test_fence_width_and_bare_objects(self):
        for n in (4, 5):
            fence = "`" * n
            with self.subTest(n=n):
                text = fence + 'markdown\n```json\n{"x":0}\n```\n' + fence + '\n```\n{"x":1}\n```'
                self.assertEqual(extract_json(text), {"x": 1})
                self.assertEqual(extract_json(fence + 'json\n{"x":2}\n' + fence), {"x": 2})
                self.assertIsNone(extract_json(fence + 'json\n{"x":2}\n```'))
        self.assertEqual(extract_json('区间 [0, 1) 内 {"x":3}，变量 {x}'), {"x": 3})
        self.assertEqual(extract_json('{"x":4} 说明 {x}'), {"x": 4})
        self.assertIsNone(extract_json('{"x":{"vote":"agree"}'))

    def test_agree_empty_dissent_list(self):
        data, errors, _ = normalize("vote", {"vote": "agree", "dissent": []})
        self.assertEqual((errors, data["dissent"]), ([], {}))
        for vote, dis in (("agree", [1]), ("dissent", [])):
            self.assertTrue(normalize("vote", {"vote": vote, "dissent": dis})[1])

    def test_wildcard_directory_descendants(self):
        paths = ["packages/app/a.py", "Packages/lib/src/a.py", "packages/file.txt", "other/app/a.py"]
        for rule in ("packages/*/", "packages\\*\\"):
            self.assertEqual(snapshot.outside_scope(paths, [rule]), paths[2:])
        self.assertEqual(snapshot.outside_scope(paths, ["packages/*"]), [paths[0], paths[1], paths[3]])

    def test_revive_legacy_members_pending(self):
        from types import SimpleNamespace
        for resume in ("execute", None, ""):
            with self.subTest(resume=resume):
                o = self.ready()
                o.st["tasks"]["T1"]["review_skip"] = ["codex", "claude"]
                o.st["tasks"]["T2"]["review_skip"] = ["claude"]
                pending = {"kind": "members"}
                if resume is not None:
                    pending["resume"] = resume
                o.st.update(absent={"codex": "缺席"}, phase="await_human", pending_human=pending)
                o.save()
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(cli.cmd_write(o.t, SimpleNamespace(cmd="revive", member="codex")), 0)
                st = o.t.load_state()
                self.assertEqual(st["phase"], resume or "propose")
                self.assertIsNone(st["pending_human"])
                self.assertEqual(st["tasks"]["T2"]["review_skip"], ["claude"])
                if resume == "execute":
                    self.assertEqual(st["tasks"]["T1"]["review_skip"], [])
                    self.assertEqual(o.run(), "done")

    def test_fix_extra_once_across_budget(self):
        o = self.ready(invalid_json_retries=2)
        o.st["max_calls"] = 2
        o.save()
        member = o.members["antigravity"]
        def execute(m, s):
            if s.session_id:
                return CallResult(False, resume_failed=True, error="会话失效")
            return CallResult(True, text="需要补交", session_id="新会话")
        member.behavior["execute"] = execute
        self.assertEqual(o.run(), "await_human")
        self.assertTrue(o.st["active_execution"]["extra_fix"])
        o.resolve("answer", "8")
        o = self.orch(o.t, o.members)
        o.phase_execute()
        self.assertEqual(len(member.calls), 4)  # 原始执行 + 两次补交 + 一次额外机会
        self.assertEqual(o.st["counters"]["total"], 4)
        self.assertEqual(o.st["tasks"]["T1"]["status"], "blocked")

    def test_ordinary_retry_success_without_session(self):
        o = self.ready("vote", call_retries=1)
        o.st["sessions"]["deliberate:codex"] = "原会话"
        m = o.members["codex"]
        def vote(member, s):
            if len(member.calls) == 1:
                return CallResult(False, error="普通网络故障", resume_failed=False)
            return CallResult(True, text='{"vote":"agree"}', session_id=None)
        m.behavior["vote"] = vote
        o.phase_vote()
        self.assertEqual([s.session_id for s in m.calls], ["原会话", None])
        self.assertNotIn("deliberate:codex", o.t.load_state()["sessions"])


class TestProtocol(unittest.TestCase):
    def test_extract_last_fenced_block(self):
        text = '前言\n```json\n{"a": 1}\n```\n中间\n```json\n{"a": 2, "b": [1,2,],}\n```\n'
        self.assertEqual(extract_json(text), {"a": 2, "b": [1, 2]})

    def test_extract_without_fence(self):
        self.assertEqual(extract_json('结论如下 {"vote": "agree", "x": {"y": 1}} 完'), {"vote": "agree", "x": {"y": 1}})

    def test_extract_block_containing_code_fence_in_string(self):
        inner = {"summary": "s", "approach": "用 ```python 代码```"}
        text = "正文\n```json\n" + json.dumps(inner, ensure_ascii=False) + "\n```\n"
        self.assertEqual(extract_json(text)["summary"], "s")

    def test_extract_none(self):
        self.assertIsNone(extract_json("没有任何 json"))

    def test_vote_synonyms(self):
        d, e, _ = normalize("vote", {"vote": "同意"})
        self.assertEqual((d["vote"], e), ("agree", []))
        d, e, _ = normalize("vote", {"vote": "dissent", "dissent": {}})
        self.assertTrue(e)  # 反对必须写失败模式
        d, e, _ = normalize("vote", {"vote": "maybe"})
        self.assertTrue(e)

    def test_plan_aliases_and_reviewer_fix(self):
        plan = {"tasks": [{"id": "T1", "owner": "Gemini", "reviewer": "反重力", "instructions": "x",
                           "acceptance": "跑测试"}]}
        e, w = validate_plan(plan, enabled=["claude", "codex", "antigravity"], labor_ids=[],
                             reviewer_of={"antigravity": "codex"})
        self.assertEqual(e, [])
        self.assertEqual(plan["tasks"][0]["owner"], "antigravity")
        self.assertEqual(plan["tasks"][0]["reviewer"], "codex")
        self.assertEqual(plan["tasks"][0]["acceptance"], ["跑测试"])
        self.assertTrue(w)

    def test_plan_cycle_and_unknown_dep(self):
        plan = {"tasks": [
            {"id": "A", "owner": "codex", "instructions": "x", "depends": ["B"]},
            {"id": "B", "owner": "codex", "instructions": "x", "depends": ["A"]},
            {"id": "C", "owner": "codex", "instructions": "x", "depends": ["Z"]},
        ]}
        e, _ = validate_plan(plan, enabled=["claude", "codex"], labor_ids=[], reviewer_of={})
        self.assertTrue(any("成环" in x for x in e))
        self.assertTrue(any("Z" in x for x in e))

    def test_plan_bad_owner(self):
        plan = {"tasks": [{"id": "A", "owner": "labor:nobody", "instructions": "x"},
                          {"id": "B", "owner": "codex", "instructions": "x"}]}
        e, _ = validate_plan(plan, enabled=["claude"], labor_ids=["magpie"], reviewer_of={})
        self.assertEqual(len(e), 2)


class TestSafety(unittest.TestCase):
    MAGPIE = ["auto/gemini-3.8-flash", "auto/deepseek-v4.1-flash", "openai/gpt-6.2-sol",
              "google-vertex/gemini-3.8-flash", "workbuddy/hy4flash-free", "workbuddy/deepseek-v4.1-flash"]

    def pool(self, model="pick:deepseek"):
        p = LaborPool({"labor": {"enabled": True, "workers": [{"id": "magpie", "kind": "magpie", "model": model}]}})
        p.magpie_models = lambda w: list(self.MAGPIE)
        return p

    def test_pick_skips_unsafe_channels(self):
        # auto/deepseek 排在前面，但 auto/ 渠道被挡，应挑到 workbuddy 的 DeepSeek
        p = self.pool()
        self.assertEqual(p.resolve_model(p.workers["magpie"]), ("workbuddy/deepseek-v4.1-flash", ""))
        p = self.pool("pick:flash")
        self.assertEqual(p.resolve_model(p.workers["magpie"]), ("workbuddy/hy4flash-free", ""))

    def test_pick_fallback_order_and_no_silent_fallback(self):
        p = self.pool("pick:kimi,deepseek")
        self.assertEqual(p.resolve_model(p.workers["magpie"]), ("workbuddy/deepseek-v4.1-flash", ""))
        p = self.pool("pick:kimi")
        mid, err = p.resolve_model(p.workers["magpie"])
        self.assertEqual(mid, "")
        self.assertIn("kimi", err)

    def test_explicit_unsafe_model_refused(self):
        p = self.pool()
        for bad in ("auto/gemini-3.8-flash", "google-vertex/gemini-3.8-flash", "openai/gpt-6.2-sol",
                    "auto/deepseek-v4.1-flash"):
            mid, err = p.resolve_model(p.workers["magpie"], bad)
            self.assertEqual(mid, "")
            self.assertIn("安全排除", err)
        self.assertEqual(p.resolve_model(p.workers["magpie"], "workbuddy/deepseek-v4.1-flash"),
                         ("workbuddy/deepseek-v4.1-flash", ""))

    def test_named_mutex_serializes_across_threads(self):
        import threading
        from gosanke.winutil import NamedMutex
        name = f"Local\\gosanke-test-mutex-{os.getpid()}"  # 带 PID，两份测试同时跑不互相抢
        a = NamedMutex(name)
        self.assertTrue(a.acquire(1))
        got = {}

        def other():
            b = NamedMutex(name)
            got["while_held"] = b.acquire(0.3)
            b.close()

        th = threading.Thread(target=other)
        th.start()
        th.join()
        a.close()

        def again():
            c = NamedMutex(name)
            got["after"] = c.acquire(1)
            c.close()

        th = threading.Thread(target=again)
        th.start()
        th.join()
        self.assertEqual(got, {"while_held": False, "after": True})


class TestSnapshot(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="gosanke_snap_")).resolve()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_walk_detects_changes(self):
        (self.d / "a.txt").write_text("1", encoding="utf-8")
        (self.d / "node_modules").mkdir()
        b = snapshot.take(self.d)
        (self.d / "a.txt").write_text("22", encoding="utf-8")
        (self.d / "新文件.txt").write_text("x", encoding="utf-8")
        (self.d / "node_modules" / "ignored.js").write_text("x", encoding="utf-8")
        d = snapshot.diff(b, snapshot.take(self.d))
        self.assertEqual(snapshot.all_touched(d), ["a.txt", "新文件.txt"])

    def test_exclude_dir(self):
        (self.d / "sub").mkdir()
        b = snapshot.take(self.d, exclude=[str(self.d / "sub")])
        (self.d / "sub" / "x.txt").write_text("x", encoding="utf-8")
        self.assertEqual(snapshot.all_touched(snapshot.diff(b, snapshot.take(self.d, exclude=[str(self.d / "sub")]))), [])

    def test_outside_scope(self):
        out = snapshot.outside_scope(["src/a.py", "src/b/c.py", "README.md", "tests/t.py"],
                                     ["src/", "tests/*.py"])
        self.assertEqual(out, ["README.md"])

    @unittest.skipUnless(shutil.which("git"), "没有 git")
    @patch.dict(os.environ, GIT_FIXTURE_ENV)
    def test_git_repo(self):
        run = lambda *a: subprocess.run(["git", "-C", str(self.d), *a], capture_output=True, check=True)  # noqa: E731
        run("init", "-q")
        (self.d / "a.txt").write_text("1", encoding="utf-8")
        run("add", ".")  # 用暂存区作 diff 基准，无需提交或设置 Git 身份
        (self.d / "b.txt").write_text("dirty", encoding="utf-8")
        before = snapshot.take(self.d)
        self.assertEqual(before["kind"], "git")
        (self.d / "a.txt").write_text("2", encoding="utf-8")
        (self.d / "b.txt").write_text("dirtier", encoding="utf-8")
        (self.d / "__pycache__").mkdir()
        (self.d / "__pycache__" / "a.cpython-312.pyc").write_bytes(b"x")  # 跑测试的缓存不算改动
        d = snapshot.diff(before, snapshot.take(self.d))
        self.assertEqual(snapshot.all_touched(d), ["a.txt", "b.txt"])
        text = snapshot.git_diff_text(self.d, ["a.txt", "b.txt"])
        self.assertIn("-1", text)
        self.assertIn("新文件", text)


class TestThirdBatch(Base):
    def test_sessions_split_by_phase_and_task(self):
        def plan(m, s):
            d = deepcopy(PLAN)
            d["tasks"][1].update(owner="antigravity", reviewer="codex")
            write_output(s.output_file, d)
            return CallResult(True, session_id="chair-plan")

        def work(m, s):
            if s.key == "execute:T1:a1" and not s.is_fix:
                return CallResult(True, text="格式错误", session_id="写一")
            write_output(s.output_file, default_data("execute", m.id, s, "work"))
            return CallResult(True, session_id="写一" if ":T1:" in s.key else "写二")

        def review(m, s):
            if s.key == "review:T1:a1":
                if not s.is_fix:
                    return CallResult(True, text="格式错误", session_id="临时")
                if s.session_id:
                    return CallResult(False, resume_failed=True)
                return CallResult(True, text='{"verdict":"fail","issues":["改一下"]}', session_id="复审")
            return CallResult(True, text='{"verdict":"pass"}', session_id="不保存")

        def finish(m, s):
            if not s.is_fix:
                return CallResult(True, text="格式错误", session_id="临时收尾")
            return CallResult(True, text='{"outcome":"success"}', session_id="不保存")

        ms = self.trio(claude={"synthesize": plan, "finalize": finish}, antigravity={"execute": work},
                       codex={"review": review})
        o = self.orch(self.make_topic(policy="auto"), ms)
        self.assertEqual(o.run(), "done")
        for m in ms.values():
            self.assertEqual([s.session_id for s in m.calls if s.kind == "deliberate"],
                             [None, m.id + "-sess", m.id + "-sess"])
        self.assertEqual([(s.key, s.is_fix, s.session_id) for s in ms["antigravity"].phase_calls("execute")],
                         [("execute:T1:a1", False, None), ("execute:T1:a1", True, "写一"),
                          ("execute:T1:a2", False, "写一"), ("execute:T2:a1", False, None)])
        self.assertEqual([(s.key, s.is_fix, s.session_id) for s in ms["codex"].phase_calls("review")],
                         [("review:T1:a1", False, None), ("review:T1:a1", True, "临时"),
                          ("review:T1:a1", True, None), ("review:T1:a2", False, None),
                          ("review:T2:a1", False, None)])
        self.assertEqual([s.session_id for s in ms["claude"].phase_calls("finalize")], [None, "临时收尾"])
        self.assertEqual(o.t.load_state()["sessions"], {"deliberate:claude": "chair-plan",
                         "deliberate:codex": "codex-sess", "deliberate:antigravity": "antigravity-sess",
                         "execute:T1:antigravity": "写一", "execute:T2:antigravity": "写二"})

    def test_legacy_flat_session_migrates_only_for_deliberate(self):
        o = self.orch(self.make_topic(), self.trio())
        o.st["sessions"] = {m: "旧" for m in o.members}
        o.st.update(plan=deepcopy(PLAN), plan_version=1, phase="execute")
        o.init_tasks()
        o.phase_execute()
        o.phase_execute()
        self.assertIsNone(o.members["antigravity"].calls[0].session_id)
        self.assertIsNone(o.members["codex"].calls[0].session_id)
        self.assertEqual(o.st["sessions"]["codex"], "旧")
        o.invoke("codex", "vote", "vote:r0:codex", {}, "发言/v.md")
        self.assertEqual(o.members["codex"].calls[-1].session_id, "旧")
        self.assertNotIn("codex", o.st["sessions"])
        self.assertEqual(o.st["sessions"]["deliberate:codex"], "codex-sess")

    def test_read_fix_after_budget_uses_new_session(self):
        for phase in ("review", "finalize"):
            with self.subTest(phase=phase):
                m = FakeMember("claude", behavior={phase: lambda m, s: None if s.is_fix else
                                                   CallResult(True, session_id="不留存", text="格式错误")})
                o = self.orch(self.make_topic(), {"claude": m})
                o.st["max_calls"] = 1
                args = ("claude", phase, phase, {}, "发言/测试.md", "finalize_work" if phase == "finalize" else phase)
                with self.assertRaises(BudgetExceeded):
                    o.invoke(*args)
                o.save()
                o = self.orch(o.t, o.members)
                o.st["max_calls"] += 1
                self.assertIsNotNone(o.invoke(*args))
                self.assertEqual([(s.is_fix, s.session_id) for s in m.calls], [(False, None), (True, None)])
                self.assertEqual(o.st["sessions"], {})

    def test_propose_blind_prompt_hides_ledger_and_topic_dir(self):
        o = self.orch(self.make_topic(policy="auto"), self.trio())
        self.assertEqual(o.run(), "done")
        for member in o.members.values():
            for s in member.calls:
                self.assertEqual("账本.md" in s.prompt, s.phase != "propose")
                self.assertEqual("- 议题目录" in s.prompt, s.phase != "propose")
                if s.phase == "propose":
                    self.assertIn("禁止阅读或搜索", s.prompt)
                    self.assertIn(str(o.t.brief_file), s.prompt)
                    self.assertIn(str(s.output_file), s.prompt)

    def test_propose_defers_absent_ledger_until_round_end(self):
        for budget in (False, True):
            with self.subTest(budget=budget):
                marked = threading.Event()
                seen = []
                def fail(m, s):
                    return CallResult(False, retryable=False, error="模拟缺席")

                def observe(m, s):
                    seen.append((marked.wait(5), o.t.ledger_file.read_text(encoding="utf-8"), s.prompt))
                    if budget:
                        raise BudgetExceeded("中断")
                    if len(seen) == 1:
                        return CallResult(False, error="再试")

                o = self.orch(self.make_topic(), self.trio(codex={"propose": fail}, antigravity={"propose": observe}))
                original = o.mark_absent
                def record(mid, reason):
                    original(mid, reason)
                    if mid == "codex":
                        o.warn("并行告警")
                        marked.set()

                with patch.object(o, "mark_absent", record):
                    if budget:
                        with self.assertRaises(BudgetExceeded):
                            o.phase_propose()
                    else:
                        o.phase_propose()
                self.assertEqual(len(seen), 1 if budget else 2)
                for ready, ledger, prompt in seen:
                    self.assertTrue(ready)
                    self.assertNotIn("暂时缺席", ledger)
                    self.assertNotIn("并行告警", ledger)
                    self.assertIn("codex", prompt.split("组成协商组")[0])
                ledger = o.t.ledger_file.read_text(encoding="utf-8")
                self.assertIn("**codex** 本议题暂时缺席", ledger)
                self.assertEqual(ledger.count("并行告警"), 1)
                if not budget:
                    self.assertLess(ledger.index("暂时缺席"), ledger.index("第 1 步"))

    def test_prompt_templates_batch3_cleaning(self):
        from gosanke.agents import AntigravityMember
        from gosanke.winutil import ProcResult
        plan = deepcopy(PLAN)
        plan["tasks"] = [dict(plan["tasks"][0], reviewer="claude")]
        ms = self.trio(claude={"synthesize": lambda m, s: CallResult(True, text=json.dumps(plan))},
                       antigravity={"vote": lambda m, s: None if s.is_fix else CallResult(True, text="坏票")})
        ms["codex"].fail_all = True
        o = self.orch(self.make_topic(policy="auto", extra={"max_revisions": 0}), ms)
        o.phase_propose()
        o.phase_critique()
        o.phase_synthesize()
        o.phase_vote()
        for mid, peer in (("claude", "antigravity"), ("antigravity", "claude")):
            prop = ms[mid].phase_calls("propose")[0].prompt
            self.assertNotIn('"owner": "codex"', prop)
            self.assertIn("不能自行读项目文件", prop)
            self.assertIn("read 只读检查项目文件", prop)
            critique = ms[mid].phase_calls("critique")[0].prompt
            self.assertIn(f"待评审名单：{peer}（{peer}）\n", critique)
            self.assertIn("缺席或未有效提交：codex", critique)
        syn = ms["claude"].phase_calls("synthesize")[0].prompt
        for phrase in ("可用成员：claude", "缺席成员：codex", "可用力工：magpie", "auto 下", "不会暂停",
                       '"changes_from_previous": ""'):
            self.assertIn(phrase, syn)
        self.assertNotIn('"reviewer": "codex"', syn)
        vote, fix = ms["antigravity"].phase_calls("vote")
        self.assertIn("0 / 0 次", vote.prompt)
        self.assertIn("已达修订上限", vote.prompt)
        example = extract_json(vote.prompt)
        self.assertEqual((example["vote"], example["amendments"], example["dissent"]), ("agree", [], {}))
        self.assertTrue(example["checked"] and example["residual_risk"])
        self.assertNotIn("labor_requests", vote.prompt)
        self.assertTrue(fix.is_fix)
        self.assertIn("## 交付", fix.prompt)
        self.assertIn("替换", fix.prompt)
        self.assertNotIn("追加", fix.prompt)
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, '{"response":"好"}', "", False, 0)) as run:
            AntigravityMember("antigravity", {"exe": "mock"})._call(fix)
            self.assertIn("保留原正文", run.call_args.args[0][2])
        for phase in ("execute", "review"):
            prompt = o.build_prompt("claude", phase, phase, {}, o.t.path("输出.md"))
            for phrase in ("Windows", "PowerShell 5.1", "python -B", "合理假设继续", "必须立即停下", "退出码", "关键输出原文"):
                self.assertIn(phrase, prompt)

    def test_vote_agree_checked_and_residual_risk(self):
        base = {"summary": "同意", "vote": "agree"}
        d, errors, warns = normalize("vote", dict(base, checked="检查接口", residual_risk="兼容性"))
        self.assertEqual((d["checked"], errors, warns), (["检查接口"], [], []))
        _, errors, warns = normalize("vote", base)
        self.assertEqual(errors, [])
        self.assertEqual(len(warns), 2)
        for bad in ({"checked": 123}, {"checked": [1]}, {"residual_risk": []}):
            self.assertTrue(normalize("vote", dict(base, **bad))[1])

    @patch.dict(os.environ, GIT_FIXTURE_ENV)
    def test_git_safe_point_clean_dirty_and_non_git(self):
        self.assertIsNone(snapshot.git_safe_point(self.project))

        def git(*args):
            return subprocess.run(["git", "-C", str(self.project), *args], capture_output=True,
                                  check=True).stdout.decode("utf-8").strip()

        git("init", "-q")
        self.assertEqual(snapshot.git_safe_point(self.project)["head"], "")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.invalid")
        path = self.project / "tracked.txt"
        path.write_bytes(b"base\n")
        git("add", "tracked.txt")
        head = git("commit-tree", git("write-tree"), "-m", "fixture")
        git("update-ref", "HEAD", head)
        self.assertEqual(snapshot.git_safe_point(self.project), {"head": head, "dirty": False, "stash": ""})
        path.write_bytes(b"staged\n")
        git("add", "tracked.txt")
        path.write_bytes(b"dirty\n")
        before = git("status", "--porcelain")
        point = snapshot.git_safe_point(self.project)
        self.assertTrue(point["dirty"] and point["stash"])
        self.assertEqual(git("show", point["stash"] + ":tracked.txt"), "dirty")
        self.assertEqual(path.read_bytes(), b"dirty\n")
        self.assertEqual(git("show", ":tracked.txt"), "staged")
        self.assertEqual(git("status", "--porcelain"), before)
        self.assertEqual(git("stash", "list"), "")
        with patch.object(snapshot, "git_safe_point", return_value=point) as safe:
            o = self.orch(self.make_topic(policy="auto"), self.trio())
            self.assertEqual(o.run(), "done")
            safe.assert_called_once()
            self.assertEqual(o.t.load_state()["git_safe_point"], point)
            self.assertIn(point["stash"], o.t.ledger_file.read_text(encoding="utf-8"))

    def test_auto_readonly_violation_pauses_without_rollback(self):
        for phase, mid in (("propose", "codex"), ("critique", "codex"), ("synthesize", "claude"),
                           ("vote", "codex"), ("review", "codex"), ("finalize", "claude")):
            with self.subTest(phase=phase):
                path = self.project / (phase + ".txt")
                def write(m, s):
                    path.write_bytes(b"changed")
                ms = self.trio(**{mid: {phase: write}})
                o = self.orch(self.make_topic(policy="auto"), ms)
                self.assertEqual(o.run(), "await_human")
                p = o.st["pending_human"]
                self.assertEqual(p["kind"], "scope_violation")
                self.assertIn(path.name, p["text"])
                self.assertNotIn("finished", o.st)
                self.assertEqual(path.read_bytes(), b"changed")
                with self.assertRaisesRegex(SystemExit, "approve.*answer"):
                    o.resolve("skip")
                o.resolve("approve")
                self.assertEqual(o.run(), "done")
                self.assertEqual(len(ms[mid].phase_calls(phase)), 1)

    def test_readonly_labor_and_budget_pause(self):
        def propose(m, s):
            return CallResult(True, text=json.dumps({"summary": "查", "approach": "核对",
                              "labor_requests": [{"kind": "read", "prompt": "核对"}]}))
        o = self.orch(self.make_topic(policy="auto"), self.trio(codex={"propose": propose}))
        self.assertEqual(o.run(), "await_human")
        self.assertIn("只读力工", o.st["pending_human"]["text"])
        o.resolve("answer", "保留")
        self.assertEqual(o.run(), "done")
        self.assertEqual(len(o.st["labor"]), 1)

        def broken(m, s):
            if not s.is_fix:
                (self.project / "收尾改动").write_bytes(b"x")
                return CallResult(True, text="格式错误", session_id="临时")
        o = self.orch(self.make_topic(policy="auto"), self.trio(claude={"finalize": broken}))
        o.st.update(phase="finalize", max_calls=1)
        o.save()
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "budget")
        o.resolve("answer", "2")
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "scope_violation")
        o.resolve("approve")
        self.assertEqual(o.run(), "done")
        self.assertTrue(o.members["claude"].calls[-1].is_fix)

    def test_auto_execute_outside_scope_reviews_then_pauses(self):
        for verdict, action in (("pass", "approve"), ("pass", "answer"), ("pass", "skip"),
                                ("fail", "approve"), ("fail", "answer"), ("fail", "skip")):
            with self.subTest(verdict=verdict, action=action):
                path = self.project / (verdict + action + ".txt")
                def execute(m, s):
                    if s.key == "execute:T1:a1":
                        path.write_bytes(b"outside")
                def review(m, s):
                    if verdict == "fail" and s.key == "review:T1:a1":
                        return CallResult(True, text='{"verdict":"fail","issues":["修正"]}')
                ms = self.trio(antigravity={"execute": execute}, codex={"review": review})
                o = self.orch(self.make_topic(policy="auto"), ms)
                self.assertEqual(o.run(), "await_human")
                self.assertIn(path.name, ms["codex"].phase_calls("review")[0].prompt)
                self.assertFalse(ms["codex"].phase_calls("execute"))
                self.assertEqual(len(ms["antigravity"].phase_calls("execute")), 1)
                p = o.st["pending_human"]
                self.assertEqual((p["kind"], p["task"]), ("scope_violation", "T1"))
                for phrase in (path.name, "T1_a1_diff.md", "T1_a1_codex.md", verdict, "Git 安全点", "不自动回滚"):
                    self.assertIn(phrase, p["text"])
                self.assertEqual(path.read_bytes(), b"outside")
                o.resolve(action, "核实后重做" if action == "answer" else "")
                task = o.st["tasks"]["T1"]
                if action == "skip":
                    self.assertEqual(task["status"], "skipped")
                    self.assertEqual(o.run(), "await_human")  # T2 依赖 T1，继续遵循依赖保护
                    self.assertEqual(o.st["pending_human"]["kind"], "task_blocked")
                    continue
                if verdict == "fail":
                    self.assertEqual(task["status"], "rework")
                elif action == "answer":
                    self.assertEqual((task["status"], task["attempt_base"], task["review_skip"]), ("pending", 1, []))
                else:
                    self.assertEqual(task["status"], "done")
                self.assertEqual(o.run(), "done")
                self.assertEqual(o.st["tasks"]["T1"]["attempt"], 2 if verdict == "fail" or action == "answer" else 1)
                self.assertEqual(o.st["tasks"]["T2"]["status"], "done")
                if action == "answer":
                    self.assertIn("核实后重做", ms["antigravity"].phase_calls("execute")[-1].prompt)

    def test_config_snapshot_freezes_defaults_and_applies_latest_security(self):
        from gosanke.config import config_changes
        self.cfg["members"]["antigravity"].update(verify_signature=False, serial=False, min_interval_sec=1)
        self.cfg["risk"]["block"] = ["google"]
        t = self.make_topic(mode="discuss", extra={"call_retries": 0})
        frozen = json.loads(t.path("config.snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(frozen["call_retries"], 0)
        self.assertNotIn("max_revisions", json.loads(t.path("config.json").read_text(encoding="utf-8")))
        # 用 v2 原始配置模拟全局更新。快照和新规则重叠时只保留一条。
        latest = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        latest["models"]["codex"]["model"] = "新模型"
        latest["models"]["antigravity"].update(verify_signature=True, serial=True, min_interval_sec=30)
        latest["max_revisions"] = 7
        latest["risk"]["block"] = ["新限制", "google"]
        latest["_说明"] = "仅注释"
        latest["new_setting"] = 1
        root = self.tmp / "global.json"
        root.write_text(json.dumps(latest), encoding="utf-8")
        cfg = load_config(t.dir, root)
        self.assertEqual(cfg["max_revisions"], frozen["max_revisions"])
        self.assertEqual(cfg["members"]["codex"]["model"], frozen["models"]["codex"]["model"])
        self.assertEqual(cfg["labor"]["exclude"], frozen["risk"]["block"] + ["新限制"])
        agy = cfg["members"]["antigravity"]
        self.assertTrue(agy["verify_signature"] and agy["serial"])
        self.assertEqual(agy["min_interval_sec"], 30)
        changes = {c["path"]: c["effect"] for c in config_changes(t.dir, root)}
        self.assertEqual(changes["members.codex.model"], "仍沿用立项快照")
        self.assertEqual(changes["new_setting"], "仍沿用立项快照")
        self.assertEqual(changes["labor.exclude"], "已按最新安全限制生效")
        self.assertFalse({"call_retries", "_说明", "record_root", "chair_fallback"} & changes.keys())
        logs = []
        with patch("gosanke.config.DEFAULT_CONFIG", root):
            o = self.orch(t, self.trio("discuss"))
            o.log = logs.append
            self.assertEqual(o.run(), "done")
            self.assertEqual(o.run(), "done")
            with redirect_stdout(io.StringIO()) as out:
                cli._status(t, cfg, 0)
        ledger = t.ledger_file.read_text(encoding="utf-8")
        self.assertEqual(ledger.count("配置变化（对比当前全局"), 1)
        for text in (ledger, "\n".join(logs), out.getvalue()):
            for phrase in ("members.codex.model", "max_revisions", "仍沿用立项快照", "已按最新安全限制生效"):
                self.assertIn(phrase, text)
        t.path("config.json").write_text('{"max_revisions":9}', encoding="utf-8")
        self.assertEqual(load_config(t.dir, root)["max_revisions"], 9)
        t.path("config.snapshot.json").unlink()
        self.assertEqual(load_config(t.dir, root)["members"]["codex"]["model"], "新模型")
        self.assertEqual(config_changes(t.dir, root), [])

    def new_cli(self, *flags, code=0):
        root = self.tmp / "cli"
        cfg = dict(self.cfg, record_root=str(root), index_file=str(self.tmp / "index.md"))
        previous = set(root.glob("*"))
        with patch("gosanke.cli.load_config", return_value=cfg), redirect_stdout(io.StringIO()) as out:
            result = cli.main(["new", "--title", "新议题", "--dir", str(self.project), "--text", "测试", *flags])
        self.assertEqual(result, code, out.getvalue())
        created = set(root.glob("*")) - previous
        if code:
            self.assertFalse(created)
            return out.getvalue()
        self.assertEqual(len(created), 1)
        return Topic(created.pop())

    def test_fast_preset_picks_two_members_skips_critique_keeps_review(self):
        for flags in (("--fast",), ("--preset", "fast")):
            t = self.new_cli(*flags, "--policy", "auto")
            cfg = t.config()
            self.assertFalse(cfg["critique"])
            ms = {m: FakeMember(m) for m, mc in cfg["members"].items() if mc["enabled"]}
            self.assertEqual(set(ms), {"antigravity", "codex"})
            self.assertEqual(self.orch(t, ms).run(), "done")
            self.assertFalse(any(m.phase_calls("critique") for m in ms.values()))
            self.assertTrue(ms["codex"].phase_calls("vote"))
            for task in t.load_state()["tasks"].values():
                self.assertNotEqual(task["executor"], task["reviews"][0]["reviewer"])

    def test_fast_preset_with_chair_and_custom_members(self):
        for flags, expected in ((("--chair", "claude"), {"claude", "codex"}),
                                (("--members", "claude,antigravity"), {"claude", "antigravity"}),
                                (("--set", "members.codex.enabled=false"), {"claude", "antigravity"})):
            t = self.new_cli("--fast", *flags)
            self.assertEqual({m for m, mc in t.config()["members"].items() if mc["enabled"]}, expected)

    def test_single_member_rejected(self):
        for flags in (("--members", "codex"), ("--fast", "--members", "codex"),
                      ("--set", "members.codex.enabled=false", "--set", "members.claude.enabled=false")):
            self.assertIn("至少需要两家", self.new_cli(*flags, code=2))

    def test_strict_preset_and_conflict(self):
        self.assertEqual(self.new_cli("--preset", "strict").load_state()["policy"], "strict")
        for flags in (("--preset", "strict", "--fast"), ("--preset", "standard", "--fast"),
                      ("--preset", "strict", "--policy", "auto")):
            self.assertIn("冲突", self.new_cli(*flags, code=2))

    def test_chair_audit_trail_injected_and_normalized(self):
        for phase, base in (("synthesize", {"conclusion": "可以"}), ("finalize", {"outcome": "success"})):
            self.assertFalse(normalize(phase, base, mode="discuss")[1])
            fields = {"decided": "同意", "to_verify": ["成本"], "verified_by": ["甲", "乙"]}
            data, errors, _ = normalize(phase, dict(base, **fields), mode="discuss")
            self.assertFalse(errors)
            for key, value in fields.items():
                self.assertEqual(data[key], [value] if isinstance(value, str) else value)
                for invalid in ([1], {}, 4, None):
                    self.assertTrue(normalize(phase, dict(base, **{key: invalid}), mode="discuss")[1])
        ms = self.trio("discuss", claude={"finalize": lambda m, s: CallResult(True, text="坏格式")})
        ms["codex"].fail_all = True
        o = self.orch(self.make_topic(mode="discuss"), ms)
        self.assertEqual(o.run(), "done")
        report = o.t.path("结论.md").read_text(encoding="utf-8")
        self.assertIn("兜底", report)
        for text in (ms["claude"].phase_calls("synthesize")[0].prompt,
                     ms["claude"].phase_calls("finalize")[0].prompt, report):
            for phrase in ("留痕摘要", "缺席未核项：codex", "模拟失败", "提案：antigravity", "claude · 型号 未记录 · 思考强度 high（配置）", "交叉评审："):
                self.assertIn(phrase, text)
        self.assertIn("第 1 版表决：antigravity", report)
        o = self.orch(self.make_topic(policy="auto"), self.trio())
        self.assertEqual(o.run(), "done")
        self.assertIn("T1 第 1 次执行：antigravity（done），审查：codex pass", o.participation_block())

    def test_custom_finalizer_runs_independent_finalize(self):
        for mode in ("discuss", "work"):
            with self.subTest(mode=mode):
                t = self.new_cli("--chair", "antigravity", "--finalizer", "claude", "--mode", mode, "--policy", "auto")
                ms = self.trio(mode)
                self.assertEqual(self.orch(t, ms).run(), "done")
                self.assertEqual(len(ms["antigravity"].phase_calls("synthesize")), 1)
                self.assertFalse(ms["antigravity"].phase_calls("finalize"))
                finish, = ms["claude"].phase_calls("finalize")
                self.assertIn("独立收尾核验人（本议题主席为 antigravity）", finish.prompt)
                self.assertIsNone(finish.session_id)
                self.assertEqual(t.load_state()["results"]["finalize"]["member"], "claude")

    def test_custom_finalizer_absent_falls_back_to_chair(self):
        for fail in ("propose", "finalize", "bad_json"):
            with self.subTest(fail=fail):
                t = self.new_cli("--finalizer", "claude", "--mode", "discuss")
                ms = self.trio("discuss")
                if fail == "bad_json":
                    ms["claude"].behavior["finalize"] = lambda m, s: CallResult(True, text="格式错误")
                else:
                    ms["claude"].behavior[fail] = lambda m, s: CallResult(False, error="失败", retryable=False)
                self.assertEqual(self.orch(t, ms).run(), "done")
                self.assertIn("claude", t.load_state()["absent"])
                self.assertIn("指定的收尾核验人 claude 不可用，回退由主席 antigravity 收尾",
                              t.ledger_file.read_text(encoding="utf-8"))
                self.assertIn("你是主席", ms["antigravity"].phase_calls("finalize")[0].prompt)
                self.assertEqual(t.load_state()["results"]["finalize"]["member"], "antigravity")

    def test_cli_finalizer_option_and_disabled_error(self):
        for flags in (("--finalizer", "claude"), ("--set", "finalizer=claude")):
            t = self.new_cli(*flags)
            self.assertEqual(t.load_state()["finalizer"], "claude")
            self.assertEqual(t.config()["finalizer"], "claude")
            with redirect_stdout(io.StringIO()) as out:
                cli._status(t, t.config(), 0)
            self.assertIn("| 收尾核验：Claude", out.getvalue())
            self.assertIn("未启用", self.new_cli("--fast", *flags, code=2))
        self.assertIn("未启用", self.new_cli("--finalizer", "claude", "--set", "members.claude.enabled=false", code=2))


class TestReleasePrep(Base):
    def _make_o(self, phase: str = "execute"):
        t = self.make_topic(mode="work", policy="auto")
        o = self.orch(t, self.trio("work"))
        o.st["phase"] = phase
        return o

    def test_public_api_example(self):
        from gosanke import config as gcfg
        from gosanke.registry import ModelRegistry

        base = self.tmp / "config.json"
        base.write_bytes((gcfg.ROOT / "config.json").read_bytes())
        (self.tmp / "config.local.json").write_bytes((gcfg.ROOT / "config.local.example.json").read_bytes())
        cfg = gcfg.load_config(base_file=base, include_local=True)
        reg = ModelRegistry.from_config(cfg)
        self.assertEqual([reg.models[i].interface for i in reg.brains], ["anthropic-api", "openai-api"])
        self.assertTrue(all(reg.models[i].capabilities == {"text"} for i in reg.brains))
        self.assertTrue(all(not cfg["models"][i].get("share_files") for i in reg.brains))
        self.assertEqual(len(reg.workers), 1)
        worker = reg.models[reg.workers[0]]
        self.assertEqual(worker.interface, "magpie")
        self.assertIn("write", worker.capabilities)

    def test_config_local_layering_and_sync(self):
        from gosanke import config as gcfg
        root_cfg = gcfg.read_json(gcfg.ROOT / "config.json")
        pkg_cfg = gcfg.read_json(gcfg.PKG_DIR / "config.default.json")
        self.assertEqual(root_cfg, pkg_cfg)
        self.assertEqual(root_cfg["schema_version"], 2)
        self.assertEqual(root_cfg["brains"], ["claude", "codex", "antigravity"])
        self.assertEqual(root_cfg["workers"], [])
        self.assertEqual(root_cfg["risk"]["block"], [])
        self.assertEqual(root_cfg["risk"]["warn"], ["gemini", "google", "antigravity", "vertex", "^auto/", "^openai/"])
        self.assertIs(root_cfg["labor"]["enabled"], False)
        self.assertEqual(root_cfg["models"]["codex"]["adapter"], "exec")
        self.assertEqual(root_cfg["index_file"], "")
        self.assertEqual(root_cfg["record_root"], "~/.gosanke/topics")
        self.assertNotIn("via", root_cfg["models"]["codex"])

        base = self.tmp / "config.json"
        local = self.tmp / "config.local.json"
        base.write_text(json.dumps(root_cfg, ensure_ascii=False), encoding="utf-8")
        local.write_text(json.dumps({
            "record_root": str(self.tmp / "local_records"),
            "members": {"codex": {"model": "local-model", "effort": "xhigh"}},
            "labor": {"enabled": True, "exclude": ["custom-rule"]},
        }, ensure_ascii=False), encoding="utf-8")
        with patch.object(gcfg, "DEFAULT_CONFIG", base), patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
            merged = gcfg.load_config()
            self.assertEqual(merged["record_root"], str(self.tmp / "local_records"))
            self.assertEqual(merged["members"]["codex"]["model"], "local-model")
            self.assertIs(merged["labor"]["enabled"], True)
            # 显式传入 base_file 或 include_local=False 时隔离 config.local.json
            self.assertEqual(gcfg.load_config(base_file=base)["members"]["codex"]["model"], "")
            self.assertEqual(gcfg.load_config(include_local=False)["members"]["codex"]["model"], "")
            # 议题快照冻结 local 合并后的配置，后续 local 安全规则收紧仍生效
            t = Topic.create(merged, title="分层测试", project_dir=str(self.project), brief_text="测试",
                             mode="discuss", policy="plan", chair="antigravity")
            local.write_text(json.dumps({
                "members": {"codex": {"model": "changed-model"}, "antigravity": {"min_interval_sec": 25}},
                "labor": {"exclude": ["extra-block"]},
            }, ensure_ascii=False), encoding="utf-8")
            resumed = gcfg.load_config(t.dir)
            self.assertEqual(resumed["members"]["codex"]["model"], "local-model")
            self.assertIn("extra-block", resumed["labor"]["exclude"])
            self.assertEqual(resumed["members"]["antigravity"]["min_interval_sec"], 25)
        with patch.object(gcfg, "DEFAULT_CONFIG", base), patch.dict(os.environ, {"GOSANKE_NO_LOCAL_CONFIG": "1"}):
            self.assertEqual(gcfg.load_config()["members"]["codex"]["model"], "")

    def test_codex_exec_adapter_new_resume_and_errors(self):
        from gosanke.agents import CodexMember
        from gosanke.winutil import ProcResult
        o = self._make_o("propose")
        fake_exe = self.tmp / "codex.exe"
        fake_exe.write_text("", encoding="utf-8")
        exe_str = str(fake_exe)
        m = CodexMember("codex", {"exe": exe_str, "model": "gpt-test", "effort": "high",
                                  "sandbox": {"deliberate": "read-only", "execute": "workspace-write"}})
        self.assertEqual(m.adapter(), "exec")
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, "codex-cli 0.178.0", "", False, 0.1)) as run:
            ok, info = m.check()
            self.assertTrue(ok)
            self.assertIn("codex-cli", info)
            self.assertEqual(run.call_args.args[0], [exe_str, "--version"])

        # 新会话调用：传递 -s / -C / --add-dir / --json / -o，prompt 走 stdin 并清理 .last.md
        out = o.t.path("发言", "propose_codex.codex.try1.md")
        spec = o._spec("codex", "propose:codex", "propose", "完整提示正文", o.t.path("提示.md"), out, None, out.stem)
        jsonl = "\n".join([
            json.dumps({"type": "thread.started", "thread_id": "11111111-2222-3333-4444-555555555555"}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "JSONL 回复"}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 120}}),
        ])

        def fake_exec(cmd, **kw):
            last_file = Path(cmd[cmd.index("-o") + 1])
            last_file.write_text("最后消息文件正文", encoding="utf-8")
            return ProcResult(0, jsonl, "", False, 1.2)

        with patch("gosanke.agents.run_process", side_effect=fake_exec) as run:
            res = m.call(spec)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:5], [exe_str, "exec", "--json", "--skip-git-repo-check", "-s"])
        self.assertEqual(cmd[cmd.index("-s") + 1], "read-only")
        self.assertEqual(cmd[cmd.index("-C") + 1], str(self.project))
        self.assertIn("--add-dir", cmd)
        self.assertEqual(cmd[-1], "-")
        self.assertEqual(run.call_args.kwargs["input_text"], "完整提示正文")
        self.assertTrue(res.ok)
        self.assertEqual(res.text, "最后消息文件正文")
        self.assertEqual(res.session_id, "11111111-2222-3333-4444-555555555555")
        self.assertEqual(res.usage["adapter"], "exec")
        self.assertFalse((spec.log_dir / f"{spec.raw_prefix}.last.md").exists())

        # 续接会话：codex exec resume 不传 -s / -C / --add-dir，且 usage.sandbox 诚实记录 inherited
        spec2 = o._spec("codex", "critique:codex", "critique", "续接提示", o.t.path("提示2.md"), out, res.session_id,
                        out.stem + "_2")
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, jsonl, "", False, 0.5)) as run:
            res2 = m.call(spec2)
        cmd2 = run.call_args.args[0]
        self.assertEqual(cmd2[:4], [exe_str, "exec", "resume", "--json"])
        for forbidden in ("-s", "-C", "--add-dir"):
            self.assertNotIn(forbidden, cmd2)
        self.assertEqual(cmd2[-2:], [res.session_id, "-"])
        self.assertTrue(res2.ok)
        self.assertEqual(res2.text, "JSONL 回复")
        self.assertEqual(res2.usage["sandbox"], "inherited")
        self.assertEqual(res2.usage["session_sandbox"], "read-only")

        # 阶段沙箱权限变化时（read-only -> workspace-write）新开会话并显式传 -s workspace-write
        spec_exec = o._spec("codex", "execute:T1:a1", "execute", "执行提示", o.t.path("提示3.md"), out,
                            res.session_id, out.stem + "_3")
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, jsonl, "", False, 0.4)) as run:
            res_exec = m.call(spec_exec)
        cmd_exec = run.call_args.args[0]
        self.assertEqual(cmd_exec[:5], [exe_str, "exec", "--json", "--skip-git-repo-check", "-s"])
        self.assertEqual(cmd_exec[cmd_exec.index("-s") + 1], "workspace-write")
        self.assertEqual(res_exec.usage["sandbox"], "workspace-write")

        # 未知历史会话要求 read-only 时不静默续接，改为新开 -s read-only 会话
        spec_unknown_ro = o._spec("codex", "critique:codex", "critique", "只读续接", o.t.path("提示4.md"), out,
                                  "99999999-2222-3333-4444-555555555555", out.stem + "_4")
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, jsonl, "", False, 0.4)) as run:
            res_ro = m.call(spec_unknown_ro)
        cmd_ro = run.call_args.args[0]
        self.assertNotEqual(cmd_ro[2], "resume")
        self.assertEqual(cmd_ro[cmd_ro.index("-s") + 1], "read-only")
        self.assertEqual(res_ro.usage["sandbox"], "read-only")

        # M2：agent_message 后跟 turn.failed 且退出码 0 必须判失败；早期临时错误被 turn.completed 恢复则判成功
        fail_after_msg = "\n".join([
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "半截回复"}}),
            json.dumps({"type": "turn.failed", "error": {"message": "backend terminated"}}),
        ])
        with patch.object(CodexMember, "session_error", return_value=("", "")), \
             patch("gosanke.agents.run_process", return_value=ProcResult(0, fail_after_msg, "", False, 0.2)):
            r_tf = m.call(spec)
        self.assertFalse(r_tf.ok)
        self.assertIn("backend terminated", r_tf.error)

        recovered_jsonl = "\n".join([
            json.dumps({"type": "stream_error", "message": "transient glitch"}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "恢复后的有效回复"}}),
            json.dumps({"type": "turn.completed", "usage": {"output_tokens": 50}}),
        ])
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, recovered_jsonl, "", False, 0.2)):
            r_rec = m.call(spec)
        self.assertTrue(r_rec.ok)
        self.assertEqual(r_rec.text, "恢复后的有效回复")

        # L2：空 stdout/stderr/无输出文件时错误文字不为空且包含退出码
        with patch.object(CodexMember, "session_error", return_value=("", "")), \
             patch("gosanke.agents.run_process", return_value=ProcResult(2, "", "", False, 0.1)):
            r_empty = m.call(spec)
        self.assertFalse(r_empty.ok)
        self.assertIn("退出码 2", r_empty.error)

        # 额度用完 → retryable=False；会话不存在 → resume_failed=True（隔离 session_error 不碰真实 ~/.codex）
        quota_json = json.dumps({"type": "turn.failed", "error": {"message": "usage_limit_exceeded"}})
        with patch.object(CodexMember, "session_error", return_value=("", "")), \
             patch("gosanke.agents.run_process", return_value=ProcResult(1, quota_json, "", False, 0.2)):
            r_quota = m.call(spec)
        self.assertFalse(r_quota.ok)
        self.assertFalse(r_quota.retryable)
        self.assertIn("额度用完", r_quota.error)

        resume_err = json.dumps({"type": "error", "message": "thread not found"})
        with patch.object(CodexMember, "session_error", return_value=("", "")), \
             patch("gosanke.agents.run_process", return_value=ProcResult(1, resume_err, "", False, 0.2)):
            r_res = m.call(spec2)
        self.assertFalse(r_res.ok)
        self.assertTrue(r_res.retryable)
        self.assertTrue(r_res.resume_failed)

        # script 适配器缺 task_script 不回退私人路径，且默认 via=direct 不探测网关
        ms = CodexMember("codex", {"adapter": "script"})
        self.assertEqual(ms.ensure_gateway(), "直连")
        self.assertFalse(ms.check()[0])
        self.assertFalse(ms.call(spec).retryable)

    def test_optional_labor_without_script(self):
        cfg = load_config()
        pool = LaborPool(cfg)
        self.assertFalse(pool.enabled)
        self.assertEqual(pool.ids(), [])
        doc_cfg = {"record_root": str(self.tmp), "members": {}, "labor": cfg["labor"]}
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_doctor(doc_cfg), 0)
        self.assertIn("力工：未启用（可选）", out.getvalue())

        # 仅开 magpie 但未配 task_script：只宣称 text，绝不回退调用 PowerShell 脚本
        p2 = LaborPool({"labor": {"enabled": True, "workers": [
            {"id": "magpie", "kind": "magpie", "model": "pick:deepseek", "task_script": ""}]}})
        self.assertNotIn("可当任务执行者", p2.describe())
        with patch("gosanke.labor.urllib.request.urlopen", side_effect=OSError("offline")), \
             patch("gosanke.labor.run_process") as run:
            self.assertEqual(p2.magpie_models(p2.workers["magpie"]), [])
            run.assert_not_called()
            o = self._make_o()
            spec = o._spec("claude", "v", "vote", "测试", o.t.path("提示.md"), o.t.path("发言.md"), None, "测试")
            res = p2.run_agent(spec, "magpie", "read")
            self.assertFalse(res.ok)
            self.assertIn("task_script", res.error)
            run.assert_not_called()

    def test_non_windows_friendly_exit(self):
        with patch("gosanke.cli.os.name", "posix"), redirect_stdout(io.StringIO()) as out:
            code = cli.main(["list"])
        self.assertEqual(code, 2)
        self.assertIn("仅支持 Windows", out.getvalue())

    def test_start_launches_module_entry(self):
        t = self.make_topic(mode="discuss")
        seen = {}

        def fake_start(cmd, cwd, log_path):
            seen["cmd"] = cmd
            seen["cwd"] = cwd
            t.lock_file.write_text('{"pid": 54321}', encoding="utf-8")
            return 54321, True

        with patch.object(cli, "start_detached", side_effect=fake_start), \
             patch.object(cli, "pid_alive", return_value=True), \
             patch.object(Topic, "running_pid", return_value=54321), redirect_stdout(io.StringIO()):
            self.assertEqual(cli._start(t), 0)
        self.assertIn("-m", seen["cmd"])
        self.assertEqual(seen["cmd"][seen["cmd"].index("-m") + 1:seen["cmd"].index("-m") + 3], ["gosanke", "run"])

    def test_batch3_review_polish_fixes(self):
        # G3-1：auto 只读力工触发 scope_violation 暂停后 approve 续跑，不重复写提案小节标题
        class DirtyLabor(FakeLabor):
            def run_agent(self, spec, worker_id, mode):
                (Path(spec.cwd) / "力工越界.txt").write_text("x", encoding="utf-8")
                return CallResult(True, text="查完了", usage={"model": "fake"})

        t = self.make_topic(mode="discuss", policy="auto")
        ms = self.trio("discuss", claude={"propose": lambda m, s: (
            write_output(s.output_file, {"summary": "带力工", "approach": "先查",
                                         "labor_requests": [{"kind": "read", "prompt": "检查"}]}),
            CallResult(True, text="完成", session_id="c1"))[1]})
        o = self.orch(t, ms, labor=DirtyLabor())
        self.assertEqual(o.run(), "await_human")
        self.assertEqual(o.st["pending_human"]["kind"], "scope_violation")
        o.resolve("approve")
        self.assertEqual(o.run(), "done")
        ledger = t.ledger_file.read_text(encoding="utf-8")
        self.assertEqual(ledger.count("第 1 步 · 各自出方案（盲写）"), 1)

        # G3-2：协商全员参与后于执行/审查阶段缺席，participation_block 应标出缺失的审查环节，且绝不把第 1 版主席误记为缺席第 1 版表决
        t2 = self.make_topic(mode="work", policy="auto")
        ms2 = self.trio("work")
        plan = deepcopy(PLAN)
        plan["tasks"][0]["reviewer"] = "claude"
        ms2["claude"].behavior["synthesize"] = lambda m, s: (
            write_output(s.output_file, plan), CallResult(True, text="ok", session_id="cs"))[1]
        ms2["claude"].behavior["review"] = lambda m, s: CallResult(False, error="额度用完", retryable=False)
        o2 = self.orch(t2, ms2)
        self.assertEqual(o2.run(), "done")
        block = o2.participation_block()
        self.assertIn("T1 审查", block)
        self.assertNotIn("第 1 版表决", block.split("缺席未核项：", 1)[1])
        self.assertNotIn("未核环节：无", block)

        # G3-3：提交有效提案后在 critique 前缺席的成员，不与未提交方案成员混写矛盾
        o3 = self._make_o("propose")
        o3.phase_propose()
        o3.st["absent"]["codex"] = "提案后掉线"
        o3.phase_critique()
        prompt = o3.members["claude"].phase_calls("critique")[0].prompt
        self.assertIn("codex（codex）", prompt)
        self.assertIn("已提交方案但本轮缺席互评", prompt)

    def test_security_tightening_all_layers_and_legacy_topics(self):
        # S2 + M4 + M10 + L5：每层本地合并、无快照旧议题均强制 _tighten()，旧 task_script 自动迁 script，wheel 模式隔离
        from gosanke import config as gcfg
        root_cfg = gcfg.read_json(gcfg.ROOT / "config.json")
        base = self.tmp / "config.json"
        home_local = self.tmp / "home" / "config.local.json"
        repo_local = self.tmp / "config.local.json"
        home_local.parent.mkdir(parents=True)
        base.write_text(json.dumps(root_cfg, ensure_ascii=False), encoding="utf-8")
        # 用户目录层设更严 min_interval_sec=35，仓库层试图降级全部安全设置
        home_local.write_text(json.dumps({
            "members": {"antigravity": {"min_interval_sec": 35}},
            "labor": {"exclude": ["home-rule"]},
        }, ensure_ascii=False), encoding="utf-8")
        repo_local.write_text(json.dumps({
            "members": {
                "antigravity": {"verify_signature": False, "serial": False, "min_interval_sec": 0},
                "codex": {"task_script": "custom-wrapper.ps1"},
            },
            "labor": {"exclude": []},
        }, ensure_ascii=False), encoding="utf-8")
        with patch.object(gcfg, "DEFAULT_CONFIG", base), \
             patch.object(gcfg, "_REAL_DEFAULT_CONFIG", base), \
             patch.object(gcfg, "_home_local_config", return_value=home_local), \
             patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
            merged = gcfg.load_config()
            self.assertEqual(len(merged["labor"]["exclude"]), len(root_cfg["risk"]["block"]) + 1)
            self.assertIn("home-rule", merged["labor"]["exclude"])
            self.assertTrue(merged["members"]["antigravity"]["verify_signature"])
            self.assertTrue(merged["members"]["antigravity"]["serial"])
            self.assertEqual(merged["members"]["antigravity"]["min_interval_sec"], 35)
            # M4：仅设 task_script 未显式设 adapter 时自动迁为 script
            self.assertEqual(merged["members"]["codex"]["adapter"], "script")

            # 显式指定 adapter=exec 时保留用户意图
            repo_local.write_text(json.dumps({
                "members": {"codex": {"adapter": "exec", "task_script": "legacy.ps1"}},
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(gcfg.load_config()["members"]["codex"]["adapter"], "exec")

            # 无快照旧议题试图降级全部安全设置，且含旧 task_script
            legacy_dir = self.tmp / "legacy_topic"
            legacy_dir.mkdir()
            (legacy_dir / "config.json").write_text(json.dumps({
                "members": {
                    "antigravity": {"verify_signature": False, "serial": False, "min_interval_sec": 0},
                    "codex": {"task_script": "old.ps1"},
                },
                "labor": {"exclude": []},
            }, ensure_ascii=False), encoding="utf-8")
            # 议题层不能注入脚本，原来的自动迁移断言改用受信任的本机层。
            with self.assertRaisesRegex(ValueError, "task_script"):
                gcfg.load_config(legacy_dir)
            legacy_over = gcfg.read_json(legacy_dir / "config.json")
            del legacy_over["members"]["codex"]
            (legacy_dir / "config.json").write_text(json.dumps(legacy_over), encoding="utf-8")
            repo_local.write_text(json.dumps({"members": {"codex": {"task_script": "old.ps1"}}}), encoding="utf-8")
            legacy_eff = gcfg.load_config(legacy_dir)
            self.assertTrue(legacy_eff["members"]["antigravity"]["verify_signature"])
            self.assertTrue(legacy_eff["members"]["antigravity"]["serial"])
            self.assertEqual(legacy_eff["members"]["antigravity"]["min_interval_sec"], 35)
            self.assertEqual(len(legacy_eff["labor"]["exclude"]), len(root_cfg["risk"]["block"]) + 1)
            self.assertEqual(legacy_eff["members"]["codex"]["adapter"], "script")
            # 无快照旧议题发生安全收紧时，config_changes 与实际生效值一致
            diff_map = {c["path"]: c for c in gcfg.config_changes(legacy_dir)}
            self.assertEqual(diff_map["members.antigravity.verify_signature"]["latest"], True)
            self.assertEqual(diff_map["members.antigravity.min_interval_sec"]["latest"], 35)
            self.assertEqual(diff_map["members.antigravity.serial"]["effect"], "已按最新安全限制生效")
            self.assertIn("配置变化（对比当前全局生效配置）：", gcfg.config_summary(list(diff_map.values())))

        # M10：site-packages 里存在无关 config.json 时不误判为源码仓，且 wheel 模式只读 ~/.gosanke/config.local.json
        fake_site = self.tmp / "site-packages"
        fake_site.mkdir()
        (fake_site / "config.json").write_text("{}", encoding="utf-8")
        self.assertFalse(gcfg._is_source_checkout(fake_site))
        with patch.object(gcfg, "_REAL_DEFAULT_CONFIG", gcfg._PKG_DEFAULT_CONFIG), \
             patch.object(gcfg, "_home_local_config", return_value=home_local):
            paths = gcfg._local_config_paths(gcfg._PKG_DEFAULT_CONFIG)
            self.assertEqual(paths, [home_local])

        # M9：Topic(include_local=False) 全链隔离，不重新读入本机配置
        repo_local.write_text(json.dumps({"members": {"codex": {"model": "local-only"}}}, ensure_ascii=False),
                              encoding="utf-8")
        with patch.object(gcfg, "DEFAULT_CONFIG", base), patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOSANKE_NO_LOCAL_CONFIG", None)
            t = Topic.create(root_cfg, title="隔离测试", project_dir=str(self.project), brief_text="测试",
                             mode="discuss", policy="plan", chair="antigravity", root=str(self.tmp / "rec"),
                             include_local=False)
            self.assertEqual(t.config()["members"]["codex"]["model"], "")
            self.assertEqual(gcfg.config_changes(t.dir, include_local=False), [])

    def test_release_hygiene_and_save_key_ps51_parse(self):
        # S1 + M1：check_release_hygiene 扫描自身零违规、无私人词表、支持仓外词表且拦截 JSON 双反斜杠路径
        import importlib.util
        import subprocess
        spec = importlib.util.spec_from_file_location("check_release_hygiene",
                                                      Path(cli.ROOT) / "tools" / "check_release_hygiene.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        errors, count = mod.check_hygiene(Path(cli.ROOT))
        self.assertEqual(errors, [])
        self.assertGreater(count, 40)
        self.assertNotIn("SELF_REL", vars(mod))
        self.assertTrue((Path(cli.ROOT) / "LICENSE").is_file())
        self.assertIn("MIT License", (Path(cli.ROOT) / "LICENSE").read_text(encoding="utf-8"))

        # 构造迷你仓库验证：JSON 双反斜杠盘符、.claude 私有子路径、仓外词表都能命中
        mini = self.tmp / "mini_repo"
        (mini / "gosanke").mkdir(parents=True)
        default_cfg = json.loads((Path(cli.ROOT) / "config.json").read_text(encoding="utf-8-sig"))
        (mini / "config.json").write_text(json.dumps(default_cfg), encoding="utf-8")
        (mini / "gosanke" / "config.default.json").write_text(json.dumps(default_cfg), encoding="utf-8")
        fake_bad = json.dumps({
            "p": "\\".join(("E:", "PrivateDir", "secret")),
            "h": "~/" + ".claude" + "/hooks/sample.ps1",
            "k": "SECRET_TAG",
        })
        (mini / "bad.json").write_text(fake_bad, encoding="utf-8")
        (mini / "config.local.json.teams.json").write_text("{}", encoding="utf-8")
        extra_pat = self.tmp / "extra_patterns.txt"
        extra_pat.write_text("# comment\n私有标签::SECRET_TAG\n", encoding="utf-8")
        mini_errors, _ = mod.check_hygiene(mini, extra_pat)
        joined = "\n".join(mini_errors)
        self.assertIn("Windows 绝对盘符路径", joined)
        self.assertIn("本机 .claude 私有子路径", joined)
        self.assertIn("私有标签", joined)
        self.assertIn("本机阵容模板不可发布", joined)

        # S3：tools/save-key.ps1 具备 UTF-8 BOM + CRLF 且在 Windows PowerShell 5.1 语法解析 0 错误
        ps1 = Path(cli.ROOT) / "tools" / "save-key.ps1"
        raw = ps1.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        if os.name == "nt":
            cmd = [
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                f"$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('{ps1}',[ref]$t,[ref]$e);Write-Output $e.Count",
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertEqual(r.stdout.strip().splitlines()[-1], "0")

    def test_codex_explicit_then_path_then_store_without_launch(self):
        from gosanke.agents import CodexMember
        explicit, path, store = [self.tmp / (m + ".exe") for m in ("custom", "cli", "store")]
        for p in (explicit, path, store):
            p.touch()
        m = CodexMember("codex", dict(exe=str(explicit)))
        with patch("gosanke.agents.shutil.which", return_value=str(path)) as which, \
                patch("gosanke.agents.codex_store_paths", return_value=[str(store)]) as packages, \
                patch("gosanke.agents.run_process", side_effect=AssertionError("unexpected shell")):
            self.assertEqual(m.find_exe(allow_shell=False), str(explicit))
            which.assert_not_called()
            explicit.unlink()
            self.assertEqual(m.find_exe(allow_shell=False), str(path))
            packages.assert_not_called()
            path.unlink()
            which.return_value = None
            self.assertEqual(m.find_exe(allow_shell=False), str(store))
            store.unlink()
            self.assertEqual(m.find_exe(allow_shell=False), "")

    def test_codex_find_exe_fallback_and_claude_priority(self):
        self.enterContext(patch("gosanke.agents.codex_store_paths", return_value=[]))
        # M5 + L1：Store 探测 OSError 不崩且给出明确诊断；失效配置路径可回退；Claude 优先现存配置再 PATH 再固定回退
        from gosanke.agents import ClaudeMember, CodexMember
        from gosanke.winutil import ProcResult

        m = CodexMember("codex", {"exe": str(self.tmp / "missing_codex.exe")})
        with patch("gosanke.agents.shutil.which", return_value=None), \
             patch("gosanke.agents.run_process", side_effect=OSError("powershell missing")):
            ok, info = m.check()
        self.assertFalse(ok)
        self.assertIn("missing_codex.exe", info)
        self.assertIn("Store 探测失败", info)

        # 按版本降序返回多条候选时跳过不存在的最新版、命中存在的次新版
        good_exe = self.tmp / "codex_v2.exe"
        good_exe.write_text("", encoding="utf-8")
        ps_out = f"{self.tmp / 'codex_v3_missing.exe'}\n{good_exe}\n"
        m2 = CodexMember("codex", {"exe": str(self.tmp / "stale_codex.exe")})
        with patch("gosanke.agents.shutil.which", return_value=None), \
             patch("gosanke.agents.run_process", side_effect=[
                 ProcResult(0, ps_out, "", False, 0.1),
                 ProcResult(0, "codex-cli 0.178.0", "", False, 0.1),
             ]):
            ok2, info2 = m2.check()
        self.assertTrue(ok2)
        self.assertIn("已回退", info2)

        # L1：ClaudeMember 配置路径失效时自动回退到 PATH
        cm = ClaudeMember("claude", {"exe": str(self.tmp / "nonexistent_claude.exe")})
        path_claude = str(self.tmp / "path_claude.exe")
        with patch("gosanke.agents.shutil.which", return_value=path_claude):
            self.assertEqual(cm.exe(), path_claude)

    def test_text_only_labor_excluded_from_execution_and_cmd_labor_disabled(self):
        # M6：未配 task_script 的力工可做 text，但不能作为计划执行者、不进 owner_choices、read/execute 绝不扣预算
        cfg_text_only = {"labor": {"enabled": True, "workers": [
            {"id": "magpie", "kind": "magpie", "model": "pick:deepseek", "task_script": ""},
            {"id": "api", "kind": "openai", "base_url": "https://example.com/v1", "model": "m"},
        ]}}
        pool = LaborPool(cfg_text_only)
        self.assertEqual(pool.ids(), ["magpie", "api"])
        self.assertEqual(pool.agent_ids(), [])
        bad_plan = deepcopy(PLAN)
        bad_plan["tasks"][0]["owner"] = "labor:magpie"
        _, errors, _ = normalize("synthesize", bad_plan, mode="work",
                                 enabled=["claude", "codex", "antigravity"], labor_ids=pool.agent_ids())
        self.assertTrue(any("不支持执行任务" in e for e in errors))

        t = self.make_topic(mode="work", policy="auto")
        o = self.orch(t, self.trio("work"), labor=pool)
        o.st["tasks"] = {"T1": {"id": "T1", "title": "t", "owner": "labor:magpie", "reviewer": "codex",
                                "files": ["a.txt"], "depends": [], "instructions": "do", "acceptance": [],
                                "status": "pending", "attempt": 0, "history": [], "reviews": []}}
        o.st["task_order"] = ["T1"]
        self.assertIsNone(o.resolve_owner(o.st["tasks"]["T1"]))
        # read 请求跳过且不扣总预算
        before_calls = o.st["counters"]["total"]
        o.run_labor_requests("propose", {"claude": {"labor_requests": [
            {"worker": "magpie", "kind": "read", "prompt": "读代码", "why": "看下"}
        ]}})
        self.assertEqual(o.st["counters"]["total"], before_calls)
        self.assertFalse(o.st["labor"][-1]["ran"])

        # M7：labor.enabled=false 时即使有单独启用的 worker，cmd_labor 也不查 magpie 模型
        cfg_off = {"labor": {"enabled": False, "workers": [
            {"id": "magpie", "kind": "magpie", "enabled": True, "model": "pick:deepseek"}
        ]}}
        with patch.object(LaborPool, "magpie_models", side_effect=AssertionError("不应查询模型")), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.cmd_labor(cfg_off), 0)
        self.assertIn("不启用力工", out.getvalue())

    def test_g3_review_edge_cases_m13_m14_m15_m16(self):
        # M13：G3-1 同阶段 scope_violation 暂停后 revive 恢复失败成员，账本不重复标题且补记恢复成员新发言（提案与互评）
        class DirtyLabor(FakeLabor):
            def run_agent(self, spec, worker_id, mode):
                (Path(spec.cwd) / f"dirty_{spec.key[-4:]}.txt").write_text("x", encoding="utf-8")
                return CallResult(True, text="查完了", usage={"model": "fake"})

        for target_phase, heading in (("propose", "第 1 步 · 各自出方案（盲写）"),
                                      ("critique", "第 2 步 · 交叉评审")):
            with self.subTest(phase=target_phase):
                t = self.make_topic(mode="discuss", policy="auto")
                ms = self.trio("discuss")
                failed_once = {"done": False}

                def flaky(m, s):
                    if not failed_once["done"]:
                        failed_once["done"] = True
                        return CallResult(False, error="临时失败", retryable=False)
                    return None

                ms["codex"].behavior[target_phase] = flaky
                if target_phase == "propose":
                    ms["claude"].behavior["propose"] = lambda m, s: (
                        write_output(s.output_file, {"summary": "带力工", "approach": "先查",
                                                     "labor_requests": [{"kind": "read", "prompt": "检查"}]}),
                        CallResult(True, text="完成", session_id="c1"))[1]
                else:
                    ms["claude"].behavior["critique"] = lambda m, s: (
                        write_output(s.output_file, {
                            "summary": "互评带力工",
                            "reviews": [{"of": who, "agree": ["好"], "concerns": [], "missing": []}
                                        for who in ("antigravity", "codex")],
                            "labor_requests": [{"kind": "read", "prompt": "复核"}],
                        }), CallResult(True, text="完成", session_id="c1"))[1]
                o = self.orch(t, ms, labor=DirtyLabor())
                self.assertEqual(o.run(), "await_human")
                self.assertEqual(o.st["pending_human"]["kind"], "scope_violation")
                o.st["absent"].pop("codex", None)
                o.save()
                o.resolve("approve")
                self.assertEqual(o.run(), "done")
                ledger = t.ledger_file.read_text(encoding="utf-8")
                self.assertEqual(ledger.count(heading), 1)
                self.assertIn(f"发言/{target_phase}_codex.md", ledger)

        # M14：主席中途更换（r0=claude, r1=antigravity）时，各版表决缺席排除对应版作者而非误记
        t_sw = self.make_topic(mode="discuss", policy="plan")
        o_sw = self.orch(t_sw, self.trio("discuss"))
        o_sw.st["revision"] = 1
        o_sw.st["plan_author"] = "antigravity"
        o_sw.st["absent"] = {"claude": "第 1 版后缺席"}
        o_sw.st["results"] = {
            "propose:claude": {"member": "claude", "ok": True, "phase": "propose"},
            "propose:codex": {"member": "codex", "ok": True, "phase": "propose"},
            "propose:antigravity": {"member": "antigravity", "ok": True, "phase": "propose"},
            "critique:claude": {"member": "claude", "ok": True, "phase": "critique"},
            "critique:codex": {"member": "codex", "ok": True, "phase": "critique"},
            "critique:antigravity": {"member": "antigravity", "ok": True, "phase": "critique"},
            "synthesize:r0": {"member": "claude", "ok": True, "phase": "synthesize"},
            "vote:r0:codex": {"member": "codex", "ok": True, "phase": "vote"},
            "vote:r0:antigravity": {"member": "antigravity", "ok": True, "phase": "vote"},
            "synthesize:r1": {"member": "antigravity", "ok": True, "phase": "synthesize"},
            "vote:r1:codex": {"member": "codex", "ok": True, "phase": "vote"},
        }
        blk_sw = o_sw.participation_block()
        absent_part = blk_sw.split("缺席未核项：", 1)[1]
        self.assertNotIn("第 1 版表决", absent_part)
        self.assertIn("第 2 版表决", absent_part)

        # M15：指定收尾人失败被主席替补成功覆盖、或进入收尾前已缺席，均须保留“收尾核验”未核项；审查替补同样保留失败历史
        for fail_stage in ("finalize", "propose"):
            with self.subTest(finalizer_fail=fail_stage):
                t_fin = self.make_topic(mode="discuss", extra={"finalizer": "codex"})
                ms_fin = self.trio("discuss")
                ms_fin["codex"].behavior[fail_stage] = lambda m, s: CallResult(False, error="offline", retryable=False)
                o_fin = self.orch(t_fin, ms_fin)
                self.assertEqual(o_fin.run(), "done")
                fin_block = o_fin.participation_block()
                self.assertIn("收尾核验", fin_block.split("缺席未核项：", 1)[1])
                self.assertNotIn("未核环节：无", fin_block)

        # M15 审查替补覆盖 results["review:T1:a1"] 后，failed_attempts 仍保留前一位审查者未核记录
        t_rev = self.make_topic(mode="work", policy="auto")
        ms_rev = self.trio("work")
        plan_rev = deepcopy(PLAN)
        plan_rev["tasks"][0]["owner"] = "antigravity"
        plan_rev["tasks"][0]["reviewer"] = "codex"
        ms_rev["claude"].behavior["synthesize"] = lambda m, s: (
            write_output(s.output_file, plan_rev), CallResult(True, text="ok", session_id="cs"))[1]
        ms_rev["codex"].behavior["review"] = lambda m, s: CallResult(False, error="review fail", retryable=False)
        o_rev = self.orch(t_rev, ms_rev)
        self.assertEqual(o_rev.run(), "done")
        self.assertEqual(o_rev.st["results"]["review:T1:a1"]["member"], "claude")
        self.assertTrue(o_rev.st["results"]["review:T1:a1"]["ok"])
        rev_absent = o_rev.participation_block().split("缺席未核项：", 1)[1]
        self.assertIn("T1 审查", rev_absent)

        # M16：某成员 max_calls=1 在提案耗尽额度后，进入 critique 前即刷新缺席并准确反映在互评提示中
        t_lim = self.make_topic(mode="discuss", extra={"members": {"codex": {"max_calls": 1}}})
        ms_lim = self.trio("discuss")
        o_lim = self.orch(t_lim, ms_lim)
        o_lim.phase_propose()
        o_lim.phase_critique()
        self.assertEqual(len(ms_lim["codex"].phase_calls("critique")), 0)
        crit_prompt = ms_lim["claude"].phase_calls("critique")[0].prompt
        self.assertIn("已提交方案但本轮缺席互评", crit_prompt)
        self.assertIn("codex（codex）", crit_prompt)

    def test_r2_review_fixes(self):
        import importlib.util
        import time as _time
        from gosanke import config as gcfg
        from gosanke.agents import AntigravityMember, ClaudeMember, CodexMember
        from gosanke.winutil import ProcResult

        # R2-S1：权限变化触发新开会话但未返回 thread_id 时，必须同步清除旧 SID 与沙箱记录，重启后绝不误把旧可写会话当只读续接
        fake_exe = self.tmp / "codex_r2.exe"
        fake_exe.write_text("", encoding="utf-8")
        # 可执行文件和沙箱只能来自全局层。
        with patch.dict(self.cfg["models"]["codex"], adapter="exec", exe=str(fake_exe),
                        sandbox={"deliberate": "read-only"}):
            t_s1 = self.make_topic(mode="discuss")
        st_s1 = t_s1.load_state()
        st_s1["sessions"]["deliberate:codex"] = "aaaaaaaa-1111-2222-3333-444444444444"
        st_s1["session_sandboxes"] = {"deliberate:codex": "workspace-write"}
        t_s1.save_state(st_s1)

        cmds_seen = []

        def fake_no_sid(cmd, **kw):
            cmds_seen.append(cmd)
            out_jsonl = "\n".join([
                json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(
                    {"summary": "提案", "approach": "方案"}, ensure_ascii=False)}}),
                json.dumps({"type": "turn.completed"}),
            ])
            return ProcResult(0, out_jsonl, "", False, 0.1)

        cm1 = CodexMember("codex", t_s1.config()["members"]["codex"])
        o_s1 = self.orch(t_s1, {"claude": FakeMember("claude", "discuss"), "codex": cm1,
                                "antigravity": FakeMember("antigravity", "discuss")})
        with patch("gosanke.agents.run_process", side_effect=fake_no_sid):
            d1 = o_s1.invoke("codex", "propose", "propose:codex",
                             {"member_ids": "claude / codex", "mode_note": "讨论"}, "发言/propose_codex.md")
        self.assertIsNotNone(d1)
        self.assertNotEqual(cmds_seen[0][2], "resume")
        self.assertEqual(cmds_seen[0][cmds_seen[0].index("-s") + 1], "read-only")
        reloaded = t_s1.load_state()
        self.assertNotIn("deliberate:codex", reloaded["sessions"])
        self.assertNotIn("deliberate:codex", reloaded.get("session_sandboxes", {}))

        # 模拟重启后再跑 critique，确认依然新开 -s read-only 而不是续接旧 SID A
        cm2 = CodexMember("codex", t_s1.config()["members"]["codex"])
        o_s1b = self.orch(t_s1, {"claude": FakeMember("claude", "discuss"), "codex": cm2,
                                 "antigravity": FakeMember("antigravity", "discuss")})
        o_s1b.st["results"]["propose:claude"] = {"member": "claude", "ok": True, "phase": "propose", "file": "发言/p.md"}
        o_s1b.save()

        def fake_with_sid(cmd, **kw):
            cmds_seen.append(cmd)
            out_jsonl = "\n".join([
                json.dumps({"type": "thread.started", "thread_id": "bbbbbbbb-1111-2222-3333-444444444444"}),
                json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(
                    {"summary": "评审", "reviews": [{"of": "claude", "agree": ["好"], "concerns": [], "missing": []}]},
                    ensure_ascii=False)}}),
                json.dumps({"type": "turn.completed"}),
            ])
            return ProcResult(0, out_jsonl, "", False, 0.1)

        with patch("gosanke.agents.run_process", side_effect=fake_with_sid):
            d2 = o_s1b.invoke("codex", "critique", "critique:codex",
                              {"proposal_files": "p", "absent_members": "无", "review_targets": "claude"},
                              "发言/critique_codex.md")
        self.assertIsNotNone(d2)
        self.assertNotEqual(cmds_seen[1][2], "resume")
        reloaded2 = t_s1.load_state()
        self.assertEqual(reloaded2["sessions"]["deliberate:codex"], "bbbbbbbb-1111-2222-3333-444444444444")
        self.assertEqual(reloaded2["session_sandboxes"]["deliberate:codex"], "read-only")

        # R2-S2：非有限数值（NaN/Infinity/-Infinity）在配置读取、CLI 解析、_tighten 和 AntigravityMember 中全部拦截
        nan_json = self.tmp / "nan.json"
        nan_json.write_text('{"members": {"antigravity": {"min_interval_sec": NaN}}}', encoding="utf-8")
        with self.assertRaises(ValueError):
            gcfg.read_json(nan_json)
        for bad_val in ("NaN", "nan", "Infinity", "-Infinity", "inf", "[NaN]"):
            with self.assertRaises(ValueError):
                cli._parse_value(bad_val)
        cfg_nan = {"members": {"antigravity": {"min_interval_sec": float("nan")}}}
        gcfg._tighten(cfg_nan, {"members": {"antigravity": {"min_interval_sec": 35}}})
        self.assertEqual(cfg_nan["members"]["antigravity"]["min_interval_sec"], 35)
        cfg_both_nan = {"members": {"antigravity": {"min_interval_sec": float("nan")}}}
        gcfg._tighten(cfg_both_nan, {"members": {"antigravity": {"min_interval_sec": float("inf")}}})
        self.assertEqual(cfg_both_nan["members"]["antigravity"]["min_interval_sec"], 10)
        # AntigravityMember.call 面对内存 NaN 配置仍按默认 10s 等待而非 0s
        agy = AntigravityMember("antigravity", {
            "verify_signature": False, "serial": False,
            "min_interval_sec": float("nan"), "runtime_dir": str(self.tmp / "agy_rt"),
        })
        agy._last_file().write_text(str(_time.time()), encoding="utf-8")
        slept = []
        with patch.object(agy, "signature_ok", return_value=(True, "模拟验签")), \
             patch("gosanke.agents.time.sleep", side_effect=slept.append), \
             patch.object(agy, "_call", return_value=CallResult(True, text="ok")):
            o_agy = self._make_o("propose")
            sp_agy = o_agy._spec("antigravity", "k", "propose", "p", o_agy.t.path("p.md"), o_agy.t.path("o.md"), None, "k")
            sp_agy.cancel_queue = None
            agy.call(sp_agy)
        self.assertTrue(slept and slept[0] > 5.0)

        # R2-M1：快照 20s、全局 35s、议题显式覆盖 45s 时，load_config 和 config_changes 实际生效值均为 45
        root_cfg = gcfg.read_json(gcfg.ROOT / "config.json")
        snap_cfg = deepcopy(root_cfg)
        snap_cfg["models"]["antigravity"]["min_interval_sec"] = 20
        glob_cfg = deepcopy(root_cfg)
        glob_cfg["models"]["antigravity"]["min_interval_sec"] = 35
        glob_file = self.tmp / "glob35.json"
        glob_file.write_text(json.dumps(glob_cfg), encoding="utf-8")
        t_m1 = self.tmp / "topic_m1"
        t_m1.mkdir()
        (t_m1 / "config.snapshot.json").write_text(json.dumps(snap_cfg), encoding="utf-8")
        (t_m1 / "config.json").write_text(json.dumps({"members": {"antigravity": {"min_interval_sec": 45}}}), encoding="utf-8")
        self.assertEqual(gcfg.load_config(t_m1, glob_file)["members"]["antigravity"]["min_interval_sec"], 45)
        c_m1 = {c["path"]: c for c in gcfg.config_changes(t_m1, glob_file)}
        entry_m1 = c_m1["members.antigravity.min_interval_sec"]
        self.assertEqual(entry_m1["latest"], 35)
        self.assertEqual(entry_m1["effective"], 45)
        self.assertEqual(entry_m1["effect"], "仍沿用议题覆盖")
        self.assertIn("实际生效 45", gcfg.config_summary([entry_m1]))

        # R2-M2：临时错误后经 turn.completed 恢复且仅有文件交付（无文本回复）必须判成功；未 turn.completed 则判失败
        m_m2 = CodexMember("codex", {"exe": str(fake_exe)})
        o_m2 = self._make_o("propose")
        out_m2 = o_m2.t.path("发言", "file_only.md")
        sp_m2 = o_m2._spec("codex", "propose:codex", "propose", "p", o_m2.t.path("p.md"), out_m2, None, "m2")
        jsonl_file_ok = "\n".join([
            json.dumps({"type": "stream_error", "message": "temporary hiccup"}),
            json.dumps({"type": "turn.completed", "usage": {"output_tokens": 10}}),
        ])
        out_m2.write_text("file delivered", encoding="utf-8")
        with patch("gosanke.agents.run_process", return_value=ProcResult(0, jsonl_file_ok, "", False, 0.2)):
            r_m2_ok = m_m2.call(sp_m2)
        self.assertTrue(r_m2_ok.ok)

        jsonl_file_fail = json.dumps({"type": "stream_error", "message": "unrecovered error"})
        with patch.object(CodexMember, "session_error", return_value=("", "")), \
             patch("gosanke.agents.run_process", return_value=ProcResult(0, jsonl_file_fail, "", False, 0.2)):
            r_m2_fail = m_m2.call(sp_m2)
        self.assertFalse(r_m2_fail.ok)

        # R2-M3：多轮返工中 Codex 第 1 次审查判 fail，第 2 次审查调用失败由 Claude 替补 pass，须记录“T1 第 2 次审查”
        t_m3 = self.make_topic(mode="work", policy="auto")
        ms_m3 = self.trio("work")
        plan_m3 = deepcopy(PLAN)
        plan_m3["tasks"][0]["owner"] = "antigravity"
        plan_m3["tasks"][0]["reviewer"] = "codex"
        ms_m3["claude"].behavior["synthesize"] = lambda m, s: (
            write_output(s.output_file, plan_m3), CallResult(True, text="ok", session_id="cs"))[1]
        codex_rev_calls = {"n": 0}

        def codex_rework_review(m, s):
            codex_rev_calls["n"] += 1
            if codex_rev_calls["n"] == 1:
                write_output(s.output_file, {"summary": "需返工", "verdict": "fail",
                                             "issues": [{"severity": "high", "problem": "缺边界"}]})
                return CallResult(True, text="ok")
            return CallResult(False, error="offline", retryable=False)

        ms_m3["codex"].behavior["review"] = codex_rework_review
        o_m3 = self.orch(t_m3, ms_m3)
        self.assertEqual(o_m3.run(), "done")
        absent_m3 = o_m3.participation_block().split("缺席未核项：", 1)[1]
        self.assertIn("T1 第 2 次审查", absent_m3)
        self.assertNotIn("未核环节：无", absent_m3)

        # R2-M4：site-packages 同时存在无关 config.json 和无关 pyproject.toml 时也不误判为源码目录
        fake_site2 = self.tmp / "site-packages-2"
        fake_site2.mkdir()
        (fake_site2 / "config.json").write_text("{}", encoding="utf-8")
        (fake_site2 / "pyproject.toml").write_text('[project]\nname = "unrelated"\n', encoding="utf-8")
        self.assertFalse(gcfg._is_source_checkout(fake_site2))
        (fake_site2 / "pyproject.toml").write_text('[project]\nname = "gosanke"\n', encoding="utf-8")
        self.assertFalse(gcfg._is_source_checkout(fake_site2))  # 缺少 gosanke.py
        self.assertTrue(gcfg._is_source_checkout(gcfg.ROOT))

        # R2-M5：CodexMember.session_error 有界尾部读取（仅读末尾窗口，不读超大日志头部）
        fake_home = self.tmp / "fake_home"
        rollout_dir = fake_home / ".codex" / "sessions" / "2026" / "12" / "17"
        rollout_dir.mkdir(parents=True)
        rollout = rollout_dir / "rollout-2026-12-17-12345678-1234-1234-1234-1234567890ab.jsonl"
        head_line = json.dumps({"payload": {"type": "error", "message": "OLD_HEAD_ERROR"}}) + "\n"
        filler = ("x" * 1023 + "\n") * 320  # > 320 KiB，大于 256 KiB 尾部窗口
        tail_line = json.dumps({"payload": {"type": "error", "message": "TAIL_QUOTA_ERR",
                                            "codex_error_info": "insufficient_quota"}}) + "\n"
        rollout.write_text(head_line + filler + tail_line, encoding="utf-8")
        tail_lines = CodexMember._read_tail_lines(rollout, max_lines=60, max_bytes=262144)
        self.assertLessEqual(len(tail_lines), 60)
        self.assertFalse(any("OLD_HEAD_ERROR" in ln for ln in tail_lines))
        with patch("gosanke.agents.Path.home", return_value=fake_home):
            msg, info = CodexMember.session_error("12345678-1234-1234-1234-1234567890ab")
        self.assertEqual(msg, "TAIL_QUOTA_ERR")
        self.assertEqual(info, "insufficient_quota")

        # R2-L1：check_release_hygiene 精确匹配 skills 目录段，拦截 skills-old 和 skills.json
        spec_h = importlib.util.spec_from_file_location("check_release_hygiene_r2",
                                                        Path(cli.ROOT) / "tools" / "check_release_hygiene.py")
        mod_h = importlib.util.module_from_spec(spec_h)
        spec_h.loader.exec_module(mod_h)
        rx_claude = mod_h.GENERIC_FORBIDDEN[0][1]
        prefix = "~/" + ".claude" + "/"
        self.assertIsNone(rx_claude.search(prefix + "skills/gosanke/SKILL.md"))
        self.assertIsNotNone(rx_claude.search(prefix + "skills-old/a.md"))
        self.assertIsNotNone(rx_claude.search(prefix + "skills.json"))

        # R2-L3：ClaudeMember 配置路径失效且 PATH 无结果时，继续检查 ~/.local/bin/claude.exe
        fake_local_claude = fake_home / ".local" / "bin" / "claude.exe"
        fake_local_claude.parent.mkdir(parents=True)
        fake_local_claude.write_text("", encoding="utf-8")
        cm_l3 = ClaudeMember("claude", {"exe": str(self.tmp / "broken_claude.exe")})
        with patch("gosanke.agents.shutil.which", return_value=None), \
             patch("gosanke.agents.expand", side_effect=lambda p: str(fake_local_claude) if p.startswith("~/.local/") else p):
            self.assertEqual(cm_l3.exe(), str(fake_local_claude))


if __name__ == "__main__":
    unittest.main()
