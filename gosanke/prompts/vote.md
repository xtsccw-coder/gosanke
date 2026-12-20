## 本阶段：表决（第 $plan_version 版$plan_kind）

$revision_status

主席 $chair_display 综合出了第 $plan_version 版$plan_kind：
$plan_file

可以对照的材料：
$materials

主人的输入和裁决：
$human_block

请认真审阅（涉及项目现状的，去核实），然后表决：
- **agree**：当前版本可直接执行。必须填写 checked 和 residual_risk。
- **amend**：不改也能安全执行，但修改更好。每条写清改哪里（如任务 id）、改成什么、为什么。
- **dissent**：不改会导致失败、越界或明显返工。必须写明失败模式（照这个计划做，会在什么情况下出什么问题）和你的反提案。

措辞、风格、可有可无的建议用 amend 或者不提。主人已经裁决过的点不要再反对。

若缺少必要材料或权限，无法判断草案，文末 json 只写 {"status":"blocked","summary":"原因和恢复办法"}。有实质反对意见时请投 dissent。仅凭已有材料也能判断时正常投票。

正常表决的 json 格式：
```json
{
  "summary": "一句话说明你的表决理由",
  "vote": "agree",
  "checked": ["你亲自核实过的至少 1 项关键前提、代码或验收事实"],
  "residual_risk": "执行或审查阶段最需盯防的残留风险",
  "amendments": [],
  "dissent": {}
}
```
vote 只能是 agree / amend / dissent。只有 amend 填 amendments，每项包含 target、change、why，其他票填 []。
只有 dissent 填 dissent 对象的 point、failure_mode、counter_proposal，其他票填 {}。
