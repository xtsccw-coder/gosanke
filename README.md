![gosanke · 让模型各自提案，一起挑错，投票定案](docs/assets/gosanke.svg)

<div align="center">

[![最新版本](https://img.shields.io/github/v/release/xtsccw-coder/gosanke?label=%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC&color=43E3BB)](https://github.com/xtsccw-coder/gosanke/releases/latest)
![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-8FAFFF)
[![MIT 许可证](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-MIT-FFCE85)](LICENSE)

**[下载安装版](https://github.com/xtsccw-coder/gosanke/releases/latest/download/gosanke-setup-x64.msi)** · [免安装版](https://github.com/xtsccw-coder/gosanke/releases/latest/download/gosanke-windows-x64.zip) · [官网](https://xtsccw-coder.github.io/gosanke/) · [使用手册](docs/usage.md) · [English](README_EN.md)

</div>

# AI 讨论助手 gosanke

**只问一个 AI，它说错了你未必看得出来。gosanke 让几个 AI 先各答各的，再互相挑错，最后投票给你一份结论。**

谁提了什么、谁反对、哪些地方还没核实，都会写在结论旁边。

![一场已完成的讨论。两位成员的光轨从提案、互评一路汇到结论，下方列出异议和待核验的事](docs/assets/topic.png)

<div align="center"><sub>截图用的是自带的离线演示：书店改了价，怎样让网页在一分钟内显示新价格？</sub></div>

## 三步上手

1. 下载[安装版](https://github.com/xtsccw-coder/gosanke/releases/latest/download/gosanke-setup-x64.msi)，装好后打开。不用另装 Python。
2. 在「上手」页点 **看一次离线演示**。不用账号，不花钱，先看看它是怎么讨论的。
3. 想问自己的问题，点 **选择大脑和力工**，选至少两个 AI，写下问题就能开始。

> 程序还没有数字签名，Windows 可能提示“未知发布者”。可以用[发布页](https://github.com/xtsccw-coder/gosanke/releases/latest)的校验值核对文件。如果窗口打不开，先装 [WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。

## 一场讨论是怎么走的

![各自提案、交叉评审、主席综合、投票表决、输出结论。需要修改时返回综合](docs/assets/flow.svg)

软件里会见到两个词：

- **大脑**：参加讨论、提方案、投票的 AI，至少两位，建议先用 2～3 位。
- **力工**：帮忙查资料或干具体活的 AI，可以不选。

只想要建议，就选「仅讨论」。选「讨论并执行」，AI 会接着动手改文件，所以开始前先看一眼选的是哪个，并确认审批方式和文件权限。

## 能用哪些 AI

| 你手上有什么 | 怎么接入 |
| --- | --- |
| 装好并登录了 Claude Code、Codex 或 Antigravity | 软件会自动检测，勾选就行 |
| OpenAI、Anthropic 或兼容服务的 API 密钥 | [添加 API 模型](docs/usage.md#在桌面版保存密钥和检查连接) |
| 本机的 Ollama 模型 | [从 Ollama 里选](docs/usage.md#从本机-ollama-选模型) |
| magpie（把多家模型接到一处的中转站） | [挑具体型号](docs/usage.md#从-magpie-选择具体型号) |

可以混着用，也可以选同一家的两个型号。

## 开始之前，请留意

- **真实讨论可能收费。** 两位大脑讨论一轮通常要调用 7 次。开始前可以设次数上限，到了会停下来问你。
- **问题会发给你选的 AI 服务。** 别把密码、密钥和隐私写进去。
- **订阅账号请走官方客户端。** 用反向代理转发订阅，可能导致封号。详见[代理风险](docs/usage.md#代理风险)。
- **票数一致也可能是错的。** 重要结论请看“待核验”那一栏，自己再确认一遍。

## 想了解更多

[v0.5.11 更新说明](https://github.com/xtsccw-coder/gosanke/releases/tag/v0.5.11) · [工作台优化说明与实测数据](docs/OPTIMIZATIONS_ZH.md)

[使用手册](docs/usage.md)：命令行、配置、自动更新和故障恢复 · [更新记录](CHANGELOG.md) · [设计说明](docs/design.md) · [路线图](docs/roadmap.md) · [参与贡献](CONTRIBUTING.md) · [报告安全问题](SECURITY.md)

代码按 [MIT 许可证](LICENSE)开源，可以自由使用、修改和商用，保留版权声明即可。附带组件见[第三方声明](THIRD_PARTY_NOTICES.md)。
