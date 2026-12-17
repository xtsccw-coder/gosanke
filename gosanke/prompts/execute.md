## 本阶段：执行任务 $task_id（你是执行者）

完整计划：$plan_file

你的任务：
$task_block

$rework_note

主人的输入：
$human_block

要求：
- 只改“允许修改的文件”。若需要改清单外文件、删除关键文件、改变约束，或无法确认破坏性操作安全，必须立即停下，置 status="blocked"，在 needs_human 写清原因，不得按假设修改。
- text 任务把完整文字产物写在执行汇报正文中，不读写项目。read 任务只读项目。要求运行命令时运行验收标准里的命令，根据真实输出修到通过。连续多次修不好，就如实汇报卡在哪里，不要编造结果。
- 不要 git commit，不要碰别的任务的文件。
- 执行汇报（写进输出文件）依次写：做了什么；改了哪些文件；验收命令和真实输出（贴关键几行）；没做完或拿不准的地方。

json 格式：
```json
{
  "summary": "一句话说明做了什么、验收是否通过",
  "status": "done",
  "changed_files": ["src/foo.py"],
  "verification": "实际运行的命令、退出码与关键输出原文",
  "needs_human": ""
}
```
status 只能是 done（完成且验收通过）/ partial（只做了一部分或验收没全过）/ blocked（卡住，需要主人）。
