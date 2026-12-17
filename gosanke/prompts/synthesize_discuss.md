## 本阶段：主席综合（你是本议题的主席）

本议题只讨论、不执行。材料：
- 各家方案和交叉评审：
$materials
- 力工资料：
$labor_block
- 上一版结论草案：$prev_plan
- 上一版表决：
$prev_votes
- 主人的输入和裁决（必须照办）：
$human_block

请综合各家观点，写出第 $plan_version 版**结论草案**。$revision_note

可用成员：$available_members
缺席成员：$absent_members
可用力工：$labor_ids
禁止向缺席者派活。

$model_roster

要求：
- 给出明确的结论和理由；对分歧做出取舍并说明，不要和稀泥。
- action_items 写可以落地的行动建议（谁、做什么、怎样算完成）。
- $policy_question_note 主人已回答的问题不要再问。

$participation_block

正文须有紧凑的「留痕摘要」小节，写清**已定事项**、**关键异议**、**待验证项**、**实际参与核对的成员（含缺席未核项）**。以调度器记录为准，不得虚报缺席者参与核对。没有相应事项时填空数组。

json 格式：
```json
{
  "decided": ["已定事项"],
  "to_verify": ["待验证项"],
  "verified_by": ["实际参与核对的成员及缺席未核项"],
  "summary": "一句话结论",
  "conclusion": "结论正文",
  "rationale": "理由和关键证据",
  "action_items": ["行动建议"],
  "open_disagreements": [{"point": "分歧点", "decision": "怎么定的", "why": "理由"}],
  "changes_from_previous": "",
  "questions_for_user": []
}
```
初版 changes_from_previous 留空，修订版逐条说明如何处理上一版的表决意见。
