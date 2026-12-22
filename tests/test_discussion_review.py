"""Offline checks for summaries, ballots and final report attribution."""
import unittest

from gosanke import reports


class DiscussionReview(unittest.TestCase):
    def test_follow_up_recovers_legacy_summary_and_respects_final_clear(self):
        data = dict(summary="旧记录", to_verify=[], followups=["检查交付"] * 7 + ["补测"],
                    open_disagreements=[dict(point="成本", decision="延期", why="缺人", private="hidden")])
        state = dict(phase="done", outcome="partial", results=dict(finalize=dict(ok=True, summary=" ", data=data)),
                     plan=dict(to_verify=["已解决"], open_disagreements=["旧异议"]))
        self.assertEqual(reports.conclusion(state)["summary"], "旧记录")
        excerpt = reports.follow_up(state)["excerpt"]
        self.assertIn("成本 · 延期 · 缺人", excerpt)
        self.assertIn("补测", excerpt)
        self.assertEqual(excerpt.count("检查交付"), 1)
        for omitted in ("已解决", "旧异议", "hidden"):
            self.assertNotIn(omitted, excerpt)
        state["results"]["finalize"]["ok"] = False
        with self.assertRaises(ValueError):
            reports.follow_up(state)

    def test_follow_up_filters_code_before_flattening_and_bounds_context(self):
        data = dict(summary="结论" * 2000, followups=["核对\n```\nprivate\n```", "复测"] + [str(i)*800 for i in range(8)])
        state = dict(phase="done", outcome="success", results=dict(finalize=dict(ok=True, data=data)),
                     plan=dict(to_verify=["复测", "    private", "核对报价"], verified_by=["private"]))
        excerpt = reports.follow_up(state)["excerpt"]
        self.assertIn("待核验（草案）", excerpt)
        self.assertNotIn("private", excerpt)
        self.assertEqual(excerpt.count("复测"), 1)
        data["summary"] = "    private\n有效结论"
        self.assertNotIn("private", reports.follow_up(state)["excerpt"])
        self.assertLessEqual(len(excerpt), 5000)

    def test_ballots_remain_separate_and_exclude_blockers_and_bad_replies(self):
        def vote(choice, ok=True, status="ok"):
            return dict(phase="vote", member="a", ok=ok, data=dict(vote=choice, status=status))
        results = {"vote:r1:a": vote("amend"), "vote:r0:a": vote("agree"), "vote:r1:b": vote("dissent"),
                   "vote:r1:c": vote("agree", status="blocked"), "vote:r1:d": vote("agree", False),
                   "vote:r1:e": vote("invalid"), "unversioned": vote("agree")}
        state = dict(phase="done", results=results, plan_version=3)
        self.assertEqual(reports.conclusion(state)["ballots"], [
            dict(version=1, agree=1, amend=0, dissent=0, excluded=0),
            dict(version=2, agree=0, amend=1, dissent=1, excluded=3)])
        report = reports.markdown(state, {})
        self.assertIn("第 2 版表决 · 同意 0", report)
        self.assertNotIn("第 3 版表决", report)
        self.assertNotIn("同意**", next(line for line in report.splitlines() if "受阻，未计入" in line))

    def test_gateway_and_resolved_routes_stay_distinct_in_report(self):
        models = {mid: dict(interface="magpie", model="pick:chat", display=mid) for mid in ("a", "b")}
        results = {mid: dict(member=mid, phase="propose", ok=True, summary="ok",
                             usage=dict(resolved_model=f"line-{mid}/chat")) for mid in models}
        results["finalize"] = dict(member="a", phase="finalize", summary="ok", ok=True,
                                   usage=dict(resolved_model="magpie"))
        body = reports.markdown(dict(phase="done", results=results), dict(models=models))
        for mid in models:
            self.assertIn(f"型号 line-{mid}/chat（实际选型）", body)
        self.assertIn("经 magpie 中转", body)
        self.assertNotIn("型号 magpie", body)
        self.assertNotIn("型号 pick:", body)

    def test_wrap_up_reports_review_settings_and_prefers_saved_identity(self):
        cfg = dict(models=dict(a=dict(model=dict(deliberate="writer", review="editor"),
                                      effort=dict(deliberate="low", review="high"))))
        final = dict(member="a", ok=True, summary="完成", phase="finalize")
        state = dict(phase="done", results=dict(finalize=final))
        self.assertIn("收尾 · a · 型号 editor（配置） · 思考强度 high（配置）", reports.markdown(state, cfg))
        final["identity"] = dict(model="observed", effort="medium", model_source="reported")
        self.assertIn("observed（工具记录）", reports.markdown(state, cfg))
        final["ok"] = False
        self.assertNotIn("收尾 · a", reports.markdown(state, cfg))
