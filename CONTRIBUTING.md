# Contributing to gosanke

感谢你的建议。gosanke 是一个本地运行的 AI 讨论工作台。

## 提交问题

请先搜索已有 Issues，再使用问题模板。不要把 API 密钥、访问令牌、私有项目内容或个人配置粘贴进 Issue。请说明 Windows 版本、gosanke 版本、使用的接口类型，以及能否用离线演示复现。

## 提交代码

1. Fork 仓库并从 `main` 创建分支。
2. 保持变更范围清晰，不提交 `config.local.json`、议题记录、密钥或构建产物。
3. 在仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests`。
4. 运行 `python -B -X utf8 tools/check_release_hygiene.py` 和 `git diff --check`。
5. Pull request 中写明用户问题、测试命令和未覆盖的限制。

默认情况下，gosanke 不会调用真实模型。新增测试也应该使用临时目录和模拟成员。
