"""离线演示。两个预设成员只在本次临时议题中使用，不注册为真实接口。"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from . import config, reports, services
from .agents import CallResult, CallSpec, Member
from .orchestrator import Orchestrator
from .protocol import PHASE_INFO
from .quickstart import api_config

_TITLE = "书店改价后，怎样让网页在一分钟内显示新价格？"
_NAMES = {"brain1": "甲", "brain2": "乙"}


class _DemoMember(Member):
    def call(self, spec: CallSpec) -> CallResult:
        first = self.id == "brain1"
        if spec.phase == "propose":
            idea = "缓存最多保留 60 秒，到期再读取价格。" if first else "改价成功后立刻清除对应缓存。"
            data = dict(summary=idea, approach=idea)
        elif spec.phase == "critique":
            concern = "清除缓存的消息可能丢失，需要兜底。" if first else "只等缓存过期，刚改的价格可能要等近一分钟。"
            data = dict(summary=concern, reviews=[dict(of="brain2" if first else "brain1",
                                                      concerns=[dict(point=concern, severity="medium")])])
        elif spec.phase == "synthesize":
            plan = "改价后主动清缓存，同时将缓存有效期设为 60 秒。"
            data = dict(summary=plan, conclusion=plan, decided=[plan], to_verify=["模拟清除消息丢失"])
        elif spec.phase == "vote":
            data = dict(summary="同意。主动清除缩短等待，过期机制处理漏发消息。", vote="agree",
                        checked=["两种方案互补"], residual_risk="还需验证缓存刷新失败时的行为。")
        elif spec.phase == "finalize":
            data = dict(summary="采用主动清除和 60 秒过期。上线前模拟一次消息丢失，检查旧价持续多久。",
                        outcome="success", followups=["模拟清除消息丢失"], to_verify=["模拟清除消息丢失"],
                        open_disagreements=["只靠消息清除缓存可能漏发，因此保留 60 秒过期机制。"],
                        verified_by=["甲综合方案，乙核对两种策略是否互补。"])
        else:
            raise RuntimeError("离线演示出现意外阶段")
        return CallResult(True, text=json.dumps(data, ensure_ascii=False))


def run_demo(*, with_report=False) -> str | dict:
    """沿用正式立项、互评、投票、记账和收尾逻辑，结果只从落盘状态读取。"""
    with tempfile.TemporaryDirectory(prefix="gosanke-demo-") as tmp:
        root = Path(tmp).resolve()
        project = root / "project"
        project.mkdir()
        layer = api_config([["openai-api", "demo-a"], ["anthropic-api", "demo-b"]], [])
        for mid, name in _NAMES.items():
            layer["models"][mid]["display"] = name
        layer.update(record_root=str(root / "topics"), index_file="", parallel=False,
                     notify={"email": False}, team_name="gosanke 离线演示")
        cfg = config._merge_layer(config._load_global(include_local=False), layer)
        topic = services.create_topic(cfg, title=_TITLE, project_dir=str(project), brief_text=_TITLE,
                                      include_local=False)
        members = {mid: _DemoMember(mid, cfg["models"][mid]) for mid in _NAMES}
        session = Orchestrator(topic, members=members, log=lambda _: None)
        session.run()
        state = topic.load_state()
        if state["phase"] != "done" or state.get("outcome") != "success" or state["absent"]:
            raise RuntimeError(f"离线演示未完成，当前阶段为 {state['phase']}。")
        lines = ["gosanke 离线演示 · 两位模拟成员使用预设回复，不读取密钥，不调用真实模型。",
                 "甲担任主席，负责综合。乙负责给综合方案投票。", "", state["title"]]
        previous = None
        for result in state["results"].values():
            phase = result["phase"]
            if phase != previous:
                lines.append("\n" + PHASE_INFO[phase]["name"])
                previous = phase
            lines.append(f"  {_NAMES[result['member']]}  {result['summary']}")
        lines.append(f"\n演示完成，共 {state['counters']['total']} 次模拟调用。真实模型调用 0 次。")
        lines.append("使用自己的模型：gosanke init --help（API）或 gosanke web（工作台）。")
        report = "\n".join(lines)
        if with_report:
            sample = "> 离线示例 · 全部为模拟调用，没有实际费用。\n\n" + reports.markdown(state, cfg, demo=True)
            return dict(report=report, markdown=sample)
        return report
