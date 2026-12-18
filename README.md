![gosanke · 让模型各自提案，一起挑错，投票定案](docs/assets/gosanke.svg)

[English](README_EN.md) · [双击启动](#windows-双击启动) · [双 API 起步](#双-api-起步) · [magpie 选型号](#从-magpie-选择具体型号) · [设计](docs/design.md) · [路线图](docs/roadmap.md)

**gosanke 是在 Windows 本机运行的多模型协作工作台。** 给两位或更多模型同一个问题，看它们在哪些地方意见一致、哪里还有风险。可以只拿结论，也可以批准计划，让有权限的成员动手、交叉审查并返工。中断后能接着跑。

**大脑**负责讨论和决策，**力工**按需帮忙或接手任务。推荐先选 2～3 位大脑，力工可以为零。你可以混搭 CLI 和 API，也可以选同一服务的不同型号。“御三家”只是推荐组合。

![协商流程。各自提案、交叉评审、主席综合、投票表决、输出结论。需要修改时返回综合。](docs/assets/flow.svg)

> **想先看效果？** 在上手指南点“体验离线演示”。两位模拟成员会讨论书店改价后怎样在一分钟内更新网页。一个提议让缓存定时过期，另一个提议改价后立即清缓存。看看互评后，它们怎样处理消息丢失的风险。

![工作台中的离线示例议题，两位模拟成员分别提出方案，再互相挑错](docs/assets/topic.png)

*截图在隔离环境中用演示数据生成。日常离线演示只显示报告，不会把示例加入你的历史。*

## 许可证与来源

gosanke 采用 [MIT 许可证](LICENSE)。你可以使用、修改、商用和再分发，只要保留版权和许可证声明。便携版附带的 CPython 运行时保留自己的许可证和声明，见 [第三方声明](THIRD_PARTY_NOTICES.md)。模型服务、命令行工具和 magpie 仍受各自条款约束。

## 快速开始

### Windows 双击启动

1. 在 Windows 10/11 x64 上，把 **`gosanke-windows-x64.zip` 整个解压**到你有写入权限的新文件夹。便携包自带 Python。`gosanke-source.zip` 是精简源码运行包，需要本机有 Python 3.12+。
2. 打开解压后的 `gosanke` 文件夹，双击 **`Start.cmd`**，保留命令行窗口。浏览器没打开时，复制窗口中的 `http://127.0.0.1:端口/` 地址。用完可在命令行窗口按 Ctrl+C 关闭工作台，已启动的后台议题会继续运行。
3. 首次打开点 **体验离线演示**，无需密钥，也不占额度。有历史议题时可从侧栏打开 **上手指南**。准备好后，选 **打开接入向导** 添加 API 模型，或用 **选择成员与分工** 选自己装过的工具。建议先用两位大脑。启动真实议题可能产生费用。

遇到问题，在解压目录的 PowerShell 里运行 `.\Start.cmd --check` 检查本地文件和配置，或用 `.\Start.cmd --demo` 跳过本机设置看演示。检查不会安装软件，也不会验证登录或余额。若临时设置了密钥环境变量，请先退出旧工作台，再从设置变量的同一个窗口运行 `.\Start.cmd`。

**手动升级与分享** 请把新版解压到新目录，先备份旧目录的 `config.local.json` 和 `config.local.json.teams.json`，需要沿用时再迁移。用户目录 `~/.gosanke` 下的设置和默认议题记录可被多个副本共用。分享时请发送原始 ZIP，使用过的目录可能包含私人设置。

### 自动更新

Windows x64 便携版打开 **设置 → 软件更新**。默认关闭。想先看看有没有新版，点 **检查更新**，确认后再下载。若点 **开启自动更新**，程序会在启动工作台时每 24 小时最多检查一次，发现较新的正式版就自动下载。更新只访问本项目的 [GitHub Releases](https://github.com/xtsccw-coder/gosanke/releases)，不会发送模型密钥、配置或议题。没有公开正式版时会显示相应提示。

看到“待重启”后，保存草稿并关闭工作台，再双击**原目录**的 `Start.cmd`。程序先核对文件大小、SHA-256 和版本，再用原有配置做启动检查。新版独立存放在 `.gosanke-updates`，设置、阵容与议题留在原处。旧进程可继续完成正在运行的任务。建议等后台任务结束再切换，避免同时用两版处理同一议题。

- 下载后可点 **取消切换**。切换后可在同一页选择上一版，重启生效。这两项操作都会关闭自动更新。回退只切换程序，不撤销设置或项目文件的修改。
- 离线、校验失败或缺少可用压缩包时仍用当前版本。新版启动检查失败时会自动回退并停用自动更新。若更新目录损坏，关闭所有进程后可将该目录改名备份，再从原目录启动初始版本。保留的版本会占用磁盘空间。
- 从不带更新功能的旧版本升级，首次需手动解压新包。源码仓库、精简源码包、pip 安装和隔离模式不自动更新。`--check`、`--demo` 不触发更新，也不提前切换。

### 从完整仓库运行

使用 Windows 10/11、Python 3.12+ 和 PowerShell。调度器只用 Python 标准库。在仓库根目录运行下面这条命令，**无需安装额外依赖、登录或准备密钥**。

```powershell
python -B -X utf8 gosanke.py demo
```

两位模拟成员用预设回复讨论书店改价的问题。你会看到各自提案、互评、主席综合、另一位投票和收尾，共 7 次模拟调用。演示使用临时目录，结束后自动清理，不读取本机配置或密钥。

### 选择自己的模型

便携版在解压目录用 `.\gosanke.cmd` 代替下文的 `gosanke`。使用本机 Python 时，可运行 `python -m pip install -e .` 安装命令行工具，也可以用 `python -B -X utf8 gosanke.py`。

- **已有命令行工具**。推荐的“御三家”组合是 Claude Code、Codex 和 Google Antigravity。公开默认配置选中这三位，型号留空，由各自 CLI 选择。Claude 推荐用 Opus 处理复杂协商和审查。运行 `gosanke web`，在“设置 → 成员与分工”里只勾选你要用的成员，按需安装并登录选中的 CLI。
- **只有 API 密钥**。按下面的示例配置，两位大脑就能开始讨论，无需三家 CLI 或 magpie。可混用接口，也可用同一服务的不同型号。
- **组合使用**。在工作台“模型与强度”里添加模型，再分配角色。建议先选 **2～3 位大脑，力工按需添加**。开会至少需要两位可用大脑，力工可以为零。两份名单都没有固定人数上限，实际可用性取决于接口、额度和预算。

### 双 API 起步

将 `MODEL_A` 和 `MODEL_B` 换成账户可用的型号 ID。每位大脑写一次 `--api`，第一位默认当主席。下面的命令只创建本机配置，`doctor --offline` 只检查配置和本地路径。

```powershell
gosanke init --api openai-api MODEL_A --api anthropic-api MODEL_B
gosanke doctor --offline
```

默认使用 `OPENAI_API_KEY` 和 `ANTHROPIC_API_KEY`。在启动 gosanke 的同一个 PowerShell 窗口设置它们。以下命令隐藏输入，密钥只保留在当前进程环境和它启动的子进程中。请勿把密钥写到命令行参数、JSON 或议题书里。

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'OpenAI key' -AsSecureString)).Password
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Anthropic key' -AsSecureString)).Password
gosanke doctor
```

`doctor` 对这两个 HTTP 接口只检查配置和密钥来源是否存在，无法确认密钥有效性、可用型号或余额。选用 CLI 或 magpie 时还会按需检查登录、版本、签名或模型列表。体检不发起生成请求。

`init` 默认写入 `~/.gosanke/config.local.json`，已有本机配置时会停止。用 `--output team.example.json` 可另存到新文件，按需合并。接口自定义、同服务多型号和力工示例见[只有 API key](#只有-api-key)。

### 发起第一次讨论

选择可信项目目录，下面使用当前目录。`new` 只立项，会显示用量估算。

```powershell
gosanke new --title "缓存方案" --dir "$PWD" --mode discuss --text "比较两种缓存失效策略，列出风险和验证步骤。"
```

**启动后即使只讨论也可能产生费用。** 确认成员和预算后，再运行下面的命令。前台运行用 `run`，后台运行用 `start`，选一种就好。立项时加 `--run` 或 `--start` 也会立即启动。

```powershell
gosanke run "缓存方案"
gosanke status "缓存方案"
```

议题书建议写明目标、背景、约束、允许改动的文件和验收方法。大段内容用 `--brief issue.md` 代替 `--text`。可选的 [Claude Code 技能](claude-skill/SKILL.md) 可代办立项、转达决定和核验结果。

## 配置模型与角色

本机设置写进 `~/.gosanke/config.local.json`。源码和可编辑安装还会再读仓库根目录的 `config.local.json`，同名设置以后一层为准。普通 wheel 读取包内默认配置和用户目录配置。保留已有本机文件，按需合并示例。临时设置 `GOSANKE_NO_LOCAL_CONFIG=1` 可隔离本机配置。

- `models` 是以 ID 为键的清单。新条目填写 `interface`，API 还要填型号和密钥来源。ID 用字母或数字开头，可带 `_` 和 `-`，最长 32 个字符，忽略大小写后须唯一。`display` 只影响显示。
- `brains`、`workers` 是两份有序 ID 名单。默认大脑为 `["claude","codex","antigravity"]`，力工为 `[]`。未入选或 `enabled: false` 的模型不参与。兼任只记一份个人 `max_calls`，仍计入全局预算。
- `chair`、候补 `chair_fallback` 和收尾人 `finalizer` 从大脑里选。`reviewers` 默认是 `"brains"`，也可列出 ID，把具备写权限的力工纳入审查。执行者和此前写过同一任务的人不能自审。
- v2 的 `labor.enabled` 控制协商期临时求助，默认关闭。单阶段和累计上限为 `max_per_phase`、`max_total`。`--no-labor` 会同时清空本次力工名单并关闭求助。

例如，保留公开默认中的两位大脑，只调整 Codex 的审查强度。只写变化的字段即可。

```json
{
  "schema_version": 2,
  "brains": ["claude", "codex"], "workers": [],
  "chair": "claude", "chair_fallback": ["codex"],
  "models": {"codex": {"effort": {"review": "xhigh"}}}
}
```

### 谁能领执行任务

在“设置 → 成员与分工”勾选“可领执行任务”，或在 v2 配置中写入 `"executors": ["codex"]`。这样只有 Codex 能接模型任务，其他大脑仍可协商、当主席和审查。审查名单由 `reviewers` 决定，默认是全体大脑。

省略此设置时，默认允许所有已启用的大脑和力工。用 `null` 可以恢复默认。自选名单时，`work` 模式至少需要一位有额度且能写入的成员。计划和改派都要匹配名单与任务能力，`executor_order` 仅决定改派优先级。需要人处理的任务仍可交给 `human`。

### 六类接口和思考强度

`effort` 可填单值 `"high"`，也可按阶段填 `{"deliberate":"high","execute":"medium","review":"xhigh","assist":"low"}`，依次对应协商、执行、审查与收尾、临时求助。查找顺序是当前阶段、`default`，求助仍缺值时再用 `deliberate`。`model`、`timeout_sec`、`sandbox` 也支持分阶段。常见档位有 `low / medium / high / xhigh / max`，具体看所选型号。要沿用默认，可留空。API 报 400 时检查型号和字段，程序不会自动删参数重发。

| `interface` | 执行能力与设置 |
|---|---|
| `claude-cli` | Claude Code 可读写和执行命令。`effort` 传给 `--effort`，空值或 `none` 省略。 |
| `codex-cli` | 默认直接运行 `codex exec`，新建和续接都传 `model_reasoning_effort`，固定 `service_tier="default"`。脚本适配器传 `-Effort`。`sandbox="read-only"` 限制写入。 |
| `agy` | 只运行 Google 签名的官方程序，跨进程串行。可保留完整型号标签，或用基名加 `effort`。`model_labels` 可按档位指定标签，避免标签与档位冲突。 |
| `magpie` | `access="text"` 走 HTTP，不发思考字段。手写 v2 新条目默认 `agent`，用 `claude -p --bare --effort …` 调工具。旧脚本走 `adapter="script"`，只填脚本支持的档位。 |
| `openai-api` | 纯文本，`base_url` 通常以 `/v1` 结尾。默认发 `reasoning_effort`，可用 `effort_map` 映射档位，兼容站不支持时设 `effort_param="none"`。 |
| `anthropic-api` | 默认走 HTTP。官方地址配置强度后用 `adaptive` 和 `output_config.effort`，兼容站默认 `thinking_mode="none"`。旧型号可选 `budget`，`effort_budgets` 的各档值须小于 `max_tokens`。显式选 `driver="claude-code"` 才用 `--bare` 工具和 `--effort`。 |

## 只有 API key

`init` 生成的配置默认只讨论，成员依次命名为 `brain1`、`brain2` 等。每个 API 成员默认只处理文字，`share_files` 为空。两种简写分别使用 OpenAI Chat Completions 和 Anthropic Messages 的官方地址。只用同一个 OpenAI 兼容服务时，可按下面的格式另存示例。把示例地址、型号和 `MY_KEY` 换成你的服务地址、型号和**密钥环境变量名**。

```powershell
gosanke init --api openai-api MODEL_A https://example.invalid/v1 MY_KEY --api openai-api MODEL_B https://example.invalid/v1 MY_KEY --output team.example.json
```

- 兼容地址会自动追加 `/chat/completions` 或 `/v1/messages`，只填前面的部分。先核对服务地址，再向该服务提供密钥。
- 可继续追加 `--api` 或 `--worker-api`，例如 `--worker-api openai-api MODEL_C`。后者添加文字力工并启用临时求助，实际求助会额外计费。只想讨论时可不加力工。
- 一轮正常讨论含收尾预计调用 `3n + 1` 次，`n` 是可用大脑数，包含主席。2 位约 7 次，3 位约 10 次，5 位约 16 次。关闭互评后为 `2n + 1`。修订、重试、力工求助、执行和审查另计。默认最多 4 份方案时互评全部，5 份起每人评 2 份。`critique_peers` 可设为正整数或 `"all"`，只调整每人评几份。
- HTTP 成员能做 `kind="text"` 任务。要让力工读写文件，请参考[双 API 加 magpie 的配置](config.local.example.json)。该例的工具力工需要本地 magpie 服务、支持 `--bare` 的 Claude Code 和你对工具上下文外发的授权。

**源码分享按接收方授权。** HTTP 大脑的 `share_files` 默认为空。需要部分源码时，在相应条目写项目相对路径，例如 `["src/cache.py","tests/test_cache.py"]`。过滤也适用于差异、新文件、补交和收尾。没有独立本地审查者时，未授权、路径不明确或没有可审 Git 差异就跳过远程预审。即使有授权，远程意见也只供参考，必须本地核验并批准才会放行依赖任务，`auto` 也一样。议题书和手动粘贴的内容会作为提示发出，请自行删掉敏感信息。

## 代理风险

> **⚠ 公开默认只警告，调用会继续，可能扣费或触发账号风控。** `risk.block=[]`。`risk.warn` 按不区分大小写的正则匹配代理型号。`gemini`、`google`、`antigravity`、`vertex` 属于同一类，非官方转发可能违反服务条款，甚至导致永久封号。`^auto/` 的下游和计费不透明。`^openai/` 可能挤占订阅额度。

检查适用于 magpie 和非官方 API 中转。官方 `agy` 以及自有密钥直连 HTTPS `*.googleapis.com` 不触发这些代理规则。动态选型会在发送正文前复查。查看 `doctor`、`labor`、工作台预览、运行日志、账本和状态中的告警。要硬阻断全部三类，在本机配置中加入以下字段。阻断优先，逐层取并集，议题不能放宽。

```json
{"risk":{"block":["gemini","google","antigravity","vertex","^auto/","^openai/"]}}
```

API 密钥使用 `api_key_env` 指定变量名，或用 `tools/save-key.ps1` 保存后通过 `api_key_dpapi` 指定 DPAPI 文件，二选一。禁止把密钥写进 JSON、URL 和议题。仅回环地址可用 HTTP。Claude CLI 会清理继承的 Claude 和 Anthropic 变量，可显式指定 `oauth_token_dpapi`。Codex 失败诊断可能只读相关会话日志的末尾片段。

## 本地工作台

运行 `gosanke web`，或使用安装后的 `gosanke-observer`。`--browser` 用默认浏览器，`--no-open` 只启动服务。默认端口为 8770，被占用时会换端口。

1. **设置**里编辑清单、角色、阶段强度和预算，预览差异后保存。全局默认写入本机配置，影响后续议题。保存前核对版本，有旧文件时先备份，再原子替换。网页新建 magpie 初始为纯文本。
2. **新建议题**时选择近期项目，或输入已有目录的绝对路径并确认。根目录、系统和凭据目录会被拒绝。填入或导入议题书，在“本次覆盖”调整名单，预览预算、风险和等价命令。可“仅创建”或“创建后立即启动”。
3. **议题设置**只读展示冻结快照、当前默认与生效值。打开待办，看完计划或实际改动后选择批准、打回并写理由，或回答问题。按需选择续跑。待办已过期或启动结果不明时先刷新，避免重复提交。

工作台只绑定 `127.0.0.1`。写操作校验 Host、同源 Origin、256 位随机令牌、动作和字段白名单。待办绑定 `pending_id`，写请求去重，CLI 和网页共用启动互斥，操作独立记录到 `audit.jsonl`。网页不能注入脚本、覆盖可执行文件或把已有密钥改绑到其他地址。不要把端口转发到公网，也不要在不受信任的项目中启用工具权限。

### 在网页里接入模型

运行 `gosanke web`，打开 **设置 → 模型与强度 → 添加模型**。如果使用 API，先在启动工作台的环境中设置密钥，操作见[双 API 起步](#双-api-起步)。网页只填变量名。

1. **选接口**。选择 OpenAI API、Anthropic API、magpie 或三种本机命令行工具。网页新增的 magpie 只处理文字。复制已有模型时，选同一种接口可沿用型号、强度和额度。请重新填写地址、密钥变量和角色。
2. **配模型**。保留自动生成的成员 ID，按需填写显示名称。API 填服务商提供的型号，CLI 可留空。自定义服务只填基础地址，换地址后核对密钥变量。思考强度可统一设置，也可按阶段调整。勾选大脑、力工或两者，不勾选则仅登记。
3. **核对**。检查实际能力、四个阶段的型号和强度、风险提示及参会名单。向导只做本地检查，不能确认登录、余额或远端型号是否可用。点击 **加入草稿**，可以继续添加下一位。

只想用自己的两个 API 开会？在同一份草稿中添加两位大脑，点击 **只用新增大脑讨论** 并核对名单。这个操作会清空草稿中的力工名单，原来的模型仍然保留。也可以前往 **成员与分工** 逐个选择。最后点击 **预览并保存**，确认后才会写入本机配置。需要获取在线型号时，重新编辑已保存的模型，点击 **刷新已保存的型号**。这会请求相应服务的目录，不会请求生成。

### 从 magpie 选择具体型号

magpie 是一个模型入口。同一型号可能有多条线路，选择时要看完整 ID。

1. 在 **设置 → 模型与强度 → 添加模型**，点 **从本机 magpie 目录选择一个或多个型号**。只有点击后才读取 `http://127.0.0.1:3425/v1/models`，不发起推理。自定义地址或离线配置可点“手动填写”。
2. 搜索型号或线路，逐行勾选 **大脑**、**力工**，也可兼任。筛选后先前勾选的成员仍会保留。点“下一步 · 核对”，确认完整型号和角色，再加入草稿。
3. 在 **成员与分工** 取消不需要的默认成员。若希望讨论时也能向力工求助，勾选相应开关，求助会额外计次。最后点 **预览并保存**。网页添加的 magpie 成员只处理文字。

| 示例成员 | 完整型号 ID | 用途 |
|---|---|---|
| 大脑一 | `workbuddy/deepseek-v4.1-flash` | 单独提案、互评 |
| 大脑二 | `workbuddy/kimi-k3.1-pro` | 单独提案、互评 |
| 可选力工 | `raccoon/sn-qwen4-max` | 处理指定的文字任务 |

![在 magpie 示例目录中选择两个大脑和一个力工](docs/assets/catalog.png)

图中只列出部分示例，具体以本机目录为准。**每勾选一行就新增一名独立成员**，可以分别改名、设额度。不同线路分开记账，一个成员兼任两种角色时共用额度。固定型号下线会报不可用，不会偷偷换线路。旧的 `pick:deepseek,kimi` 会按关键词顺序动态匹配**一个**型号。想让两位同时参加，请选两行。

### 保存和切换阵容

在 **设置 → 成员与分工** 选好大脑、力工、执行者、审查人、主席、候补和收尾人，点 **保存为模板**。例如，保存一套“两人讨论”，再给另一套加上能改代码的力工，命名为“开发联审”。新加的模型需要先保存到清单。

- **只用一次**。在 **新建议题 → 本次覆盖** 点击模板，检查人选和预计调用次数。标题、正文、预算、运行模式和审批策略保持原样。可以撤销上一次切换。
- **更改默认分工**。在设置里点击模板会先改草稿，点 **预览并保存** 并确认后，才会影响后续议题。已有议题继续使用原快照。
- **管理模板**。点卡片上的铅笔图标，可以改名、用当前阵容更新或删除。模板按 ID 引用成员，型号与思考强度沿用当前清单。成员缺失、停用、额度设为零或接口类型变化时，请先修正清单或更新模板。

模板单独保存在工作台本机配置旁的 `config.local.json.teams.json`。只记录名称、角色、成员 ID 和接口类型，不保存密钥、地址、脚本、项目内容或模型参数。切换模板不会自动开启力工求助或启动模型。

## 运行与恢复

公开默认配置使用 `work`，会执行通过的计划。`init` 生成的 API 配置使用 `discuss`，只出结论。`plan` 等你批准计划，`strict` 还要求逐项批准自动任务，`auto` 自动推进但仍会因越界或需要本地核验而暂停。`--fast` 默认选两位大脑，跳过交叉评审，保留投票和独立审查。默认最多修订 3 次，仍有反对票交人工裁决。

| 命令 | 用途 |
|---|---|
| `demo` | 在临时目录演示双人讨论，无需模型、密钥或已有配置。 |
| `init --help` | 查看如何生成 API 团队配置。每位大脑用一个 `--api`，可选力工用 `--worker-api`。 |
| `new --brains claude,codex --workers helper --set models.codex.effort.review=high` | 配合标题、目录、议题书参数使用。只选已登记 ID，`--members` 是 `--brains` 的旧别名。 |
| `list`、`status [议题] --tail 15` | 查看阶段、调用次数、缺席、配置变化和待办。省略议题时查看最新一项。 |
| `start [议题]`、`run [议题]` | 后台或前台续跑。用 PowerShell 启动后台进程。 |
| `approve 议题 [附言]`、`reject 议题 "意见"` | 批准当前待办，或打回计划、本地核验中的任务。 |
| `answer 议题 "内容"`、`skip 议题` | 回答、裁决、追加正整数次数，或跳过允许跳过的任务。回复默认续跑，`--no-start` 只记录。 |
| `revive 议题 [ID]`、`cancel 议题` | 清除缺席标记，或取消议题。 |

默认目录 `~/.gosanke/topics/` 下，每个议题有 `议题.md`、`账本.md`、`state.json`、`run.log`、计划、执行、审查材料与 `结论.md`。异常时先查状态和日志。开工前记录 Git HEAD 与 `git stash create` 安全点，不含未跟踪文件。快照可发现越界，不能代替系统沙盒，不会自动回滚。

### v1 兼容

原有 `members`、`labor.workers` 和 `labor.exclude` 可继续使用。每层先转换再合并，旧排除项进入 `risk.block`。同一文件不要混写两代角色字段。旧力工数组整批替换，禁用和空名单仍有效。同 ID 换接口会整条替换。旧 magpie 没有脚本时保持纯文本，脚本失效也不会切到内置工具。旧议题可原样打开，无需改写 `state.json`。新议题冻结立项配置，安全限制仍按最新全局规则收紧。

## 离线验证

以下开发检查在完整仓库运行。两个 ZIP 略去了测试和构建工具。

```powershell
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 tools/check_release_hygiene.py
```
