## 本阶段：交叉评审（第 2 步）

本轮实际收到的方案（含你自己的，供对照）：
$proposal_files

待评审名单：$review_targets
缺席或未有效提交：$absent_members
只评审待评审名单中的方案，每人对应一条 reviews，of 填成员 id。不要猜测缺席者的观点或替其补写。
- **认同**：具体哪些点站得住，为什么。
- **反对或担心**：每条写清失败模式（照这样做，在什么情况下会出什么问题）和严重程度（high / medium / low）。能去项目里核实的，先核实再说。
- **遗漏**：对方没考虑到、但会影响成败的事。

最后写 **自我修正**：读完别人的方案后，你自己的方案要改哪些地方。

json 格式：
```json
{
  "summary": "一句话概括你的评审结论",
  "reviews": [
    {
      "of": "<待评审成员id>",
      "agree": ["认同的点"],
      "concerns": [{"point": "问题", "failure_mode": "会在什么情况下出什么问题", "severity": "high"}],
      "missing": ["遗漏的事"]
    }
  ],
  "self_revision": "你自己的方案要怎么改",
  "labor_requests": []
}
```
