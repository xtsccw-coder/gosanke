## 本阶段：审查任务 $task_id（你是审查者，执行者是 $owner_display）

任务：
$task_block

执行者的汇报：$exec_file
调度器记录的改动清单和 diff：$diff_file
$scope_warning

纯文字交付请对照任务和验收标准核查正文。涉及项目改动或要求命令时，请自己看 diff、读改动后的文件、运行验收命令核实。verified 必须写明实际运行的命令、退出码与关键输出原文，不得只复述执行者说法。无法运行必要验收或无法确认关键改动范围时不得判 pass。
- 只报能复现的问题，给出文件、行号、怎么复现、建议怎么改。
- 不要修改任何项目文件，只写审查报告。审查时跑测试产生的临时文件请清理掉。
- 判 pass 的标准：验收标准全部达到，没有 high 或 medium 级问题。low 级问题可以记下但不影响通过。

json 格式：
```json
{
  "summary": "一句话审查结论",
  "verdict": "pass",
  "issues": [],
  "verified": "python -B -X utf8 -m unittest，退出码 0，输出：OK"
}
```
不通过的示例：
```json
{
  "summary": "空输入触发异常，验收未通过",
  "verdict": "fail",
  "issues": [{"severity": "high", "file": "src/foo.py", "line": 12, "problem": "传入空列表时访问首项，触发 IndexError", "fix": "先处理空列表"}],
  "verified": "python -B -X utf8 -m unittest tests.test_empty，退出码 1，输出：IndexError: list index out of range"
}
```
只交一个结果。verdict 只能是 pass / fail。判 fail 必须列出 issues，存在 high 或 medium 问题不得判 pass。
