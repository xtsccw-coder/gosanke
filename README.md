# gosanke

[English](README_EN.md) · 简体中文 · [设计](docs/design.md) · [路线图](docs/roadmap.md)

gosanke 把一个议题交给至少两个模型。它们各自写方案、互相挑错，再由主席综合，其他人投票。你可以只要一份结论，也可以让它们按计划改项目、交叉审查并返工。调度器用 Python 计票、记账和控制进度，中断后可以续跑。

**大脑**负责讨论和决策。**力工**负责临时帮忙或接手具体任务。例如，两位只会收发文字的大脑可以商量修复方案，再由能读写文件的力工改代码。角色决定谁参加，接口决定谁能动手。

## 快速开始

支持 Windows 10/11、Python 3.12+ 和 PowerShell。调度器没有第三方运行时依赖。默认使用已安装并登录的 Claude Code、Codex 和 Google Antigravity。三家的 `model` 都留空，由各自 CLI 选型号。型号由使用者自己决定；Claude 推荐用 Opus，复杂协商和审查的质量更好，返工更少，算下来更省 token。只有 API key 时，先看[纯 HTTP 示例](#只有-api-key)。

在仓库根目录用 PowerShell 运行。把 `--dir` 换成自己的项目目录，示例用当前目录。只想试界面时，执行到 `gosanke web` 即可。

```powershell
python -m pip install -e .
gosanke doctor
gosanke web
```

也可以不安装，用 `python -B -X utf8 gosanke.py` 代替 `gosanke`。`doctor` 会检查目录、登录、版本、签名和已选代理的模型列表，不发送生成请求。`doctor --offline` 只查配置和本地路径。

```powershell
gosanke new --title "缓存方案" --dir "$PWD" --mode discuss --text "比较两种缓存失效策略，列出风险和验证步骤。"
gosanke start "缓存方案"
gosanke status "缓存方案"
```

`new` 只立项。`start`、`run` 或立项时加 `--start`、`--run` 才会调用模型，可能产生费用。议题书要写清目标、背景、约束、允许改动的文件和验收方法。大段内容用 `--brief issue.md` 代替 `--text`。可选的 [Claude Code 技能](claude-skill/SKILL.md) 用于代办立项、转达决定和核验结果。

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

下面这份本机配置不需要登录三家 CLI。先在启动 gosanke 的环境中设置两个密钥，把型号换成账户可用的 ID，并启动能提供所选型号的 magpie 服务。`pick:` 按关键词顺序从当前列表挑选。只有两个 API、没有代理时，把 `workers` 改为 `[]`，关闭 `labor.enabled`。

```json
{
  "schema_version": 2,
  "brains": ["claude_api", "gpt_api"],
  "workers": ["deepseek_mp"],
  "chair": "claude_api",
  "chair_fallback": ["gpt_api"],
  "models": {
    "claude_api": {
      "interface": "anthropic-api", "driver": "http",
      "model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY",
      "thinking_mode": "adaptive", "effort": "high", "share_files": []
    },
    "gpt_api": {
      "interface": "openai-api", "base_url": "https://api.openai.com/v1",
      "model": "gpt-5.4", "api_key_env": "OPENAI_API_KEY",
      "effort": "high", "share_files": []
    },
    "deepseek_mp": {
      "interface": "magpie", "adapter": "builtin", "access": "text",
      "base_url": "http://127.0.0.1:3425", "model": "pick:deepseek,qwen-coder"
    }
  },
  "labor": {"enabled": true}
}
```

这里三者都只处理文字，可用 `--mode discuss` 或执行 `kind="text"` 任务。纯 HTTP 模型不能接 `read`、`write` 或 `requires_commands` 任务。要让力工改项目，参考 [config.local.example.json](config.local.example.json)，把它改为 `access="agent"`，安装支持 `--bare` 的 Claude Code，并确认愿意把工具上下文发给该代理。内置驱动不会回退到普通登录环境。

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

## 运行与恢复

默认 `work` 会执行通过的计划，`discuss` 只出结论。`plan` 等你批准计划，`strict` 还要求逐项批准自动任务，`auto` 自动推进但仍会因越界或需要本地核验而暂停。`--fast` 默认选两位大脑，跳过交叉评审，保留投票和独立审查。默认最多修订 3 次，仍有反对票交人工裁决。

| 命令 | 用途 |
|---|---|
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

```powershell
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 tools/check_release_hygiene.py
```
