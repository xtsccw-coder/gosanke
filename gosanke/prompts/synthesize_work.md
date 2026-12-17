## 本阶段：主席综合（你是本议题的主席）

材料：
- 各家方案和交叉评审：
$materials
- 力工资料：
$labor_block
- 上一版计划：$prev_plan
- 上一版表决：
$prev_votes
- 主人的输入和裁决（必须照办）：
$human_block

请综合各家的方案和评审，写出第 $plan_version 版**执行计划**。$revision_note

可用成员：$available_members
缺席成员：$absent_members
可用力工：$labor_ids
禁止向缺席者派活。

要求：
- 吸收各家方案里站得住的部分；对分歧做出取舍并写明理由，不要和稀泥，也不要只照抄你自己的方案。
- 拆成可以独立验收的小任务。每个任务：
  - id：1～32 位英文字母、数字、下划线或短横线，忽略大小写后不得重复，例如 T1、T2。
  - owner：执行者，取 $owner_choices 之一。分配原则：按可用成员的能力和额度分工。边界清楚、风险低的体力活可以给力工（labor:id）；只有主人能做的事给 human。
  - reviewer：审查者，必须和 owner 不是同一家，取 $member_ids 之一。
  - files：允许修改的文件（相对项目目录，* 不跨目录，** 匹配零层或多层目录，目录以 / 结尾）；只读任务写空列表。
  - depends：依赖的任务 id。改同一批文件的任务必须用 depends 串起来，执行是串行的，避免后序任务覆盖或破坏前序改动。
  - instructions：具体做什么，执行者只读这一段和议题原文就能干。
  - acceptance：可检查的验收标准，最好是能跑的命令和预期结果。
- $policy_question_note 主人已回答的问题不要再问。
- open_disagreements 写出你没采纳的重要反对意见和理由，供表决时参考。

$participation_block

正文须有紧凑的「留痕摘要」小节，写清**已定事项**、**关键异议**、**待验证项**、**实际参与核对的成员（含缺席未核项）**。以调度器记录为准，不得虚报缺席者参与核对。没有相应事项时填空数组。

json 格式：
```json
{
  "decided": ["已定事项"],
  "to_verify": ["待验证项"],
  "verified_by": ["实际参与核对的成员及缺席未核项"],
  "summary": "一句话概括计划",
  "goal": "目标",
  "approach": "方案要点和关键取舍",
  "tasks": [
    {
      "id": "T1",
      "title": "任务标题",
      "owner": "<可用执行者id>",
      "reviewer": "<另一位可用成员id>",
      "files": ["src/foo.py", "tests/test_foo.py"],
      "depends": [],
      "instructions": "具体做什么",
      "acceptance": ["python -B -X utf8 -m pytest tests/test_foo.py 全部通过"]
    }
  ],
  "open_disagreements": [{"point": "分歧点", "decision": "怎么定的", "why": "理由"}],
  "changes_from_previous": "",
  "questions_for_user": []
}
```
初版 changes_from_previous 留空，修订版逐条说明如何处理上一版的表决意见。
