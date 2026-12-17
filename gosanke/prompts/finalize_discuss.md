## 本阶段：收尾总结（你是$finalize_role）

通过表决的结论草案（第 $plan_version 版）：$plan_file

各家的方案、评审和表决：
$materials

力工资料：
$labor_block

主人的输入：
$human_block

请写正式的结论报告，给主人看：
1. **结论**：一句话。
2. **理由和关键证据**。
3. **各家观点和分歧**：每家的主要主张，最终怎么取舍的。
4. **行动建议**：谁、做什么、怎样算完成。
5. **还没解决的问题**。

$participation_block

正文须有紧凑的「留痕摘要」小节，写清**已定事项**、**关键异议**、**待验证项**、**实际参与核对的成员（含缺席未核项）**。以调度器记录为准，不得虚报缺席者参与核对。没有相应事项时填空数组。

json 格式：
```json
{
  "decided": ["已定事项"],
  "to_verify": ["待验证项"],
  "verified_by": ["实际参与核对的成员及缺席未核项"],
  "open_disagreements": ["关键异议与取舍"],
  "summary": "一句话结论",
  "outcome": "success",
  "verified": "结论依据的关键证据",
  "followups": ["行动建议"]
}
```
outcome：讨论出了明确结论写 success；只有部分共识写 partial；没能得出结论写 failed。
