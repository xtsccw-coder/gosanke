# 御三家协商（gosanke）

[English](README_EN.md) | **简体中文**

让 **Claude、Codex、反重力（Antigravity / Gemini）** 三家作为平等主体，围绕同一个工程议题独立盲写方案、交叉挑错、表决计划，然后分工执行、跨家审查；必要时可启用可选的**力工（labor）**接口做纯文本或轻量辅助工作。全程以文件留档，支持中断续跑、无人值守推进，并自带零依赖本机只读观察台（`gosanke web`）。

设计细节和取舍见 [docs/design.md](docs/design.md)。

## 为什么做 gosanke（与同类工具的差异）

- 相比只负责两方辩论、不落地执行的工具（如 `agent-discussion`），`gosanke` 覆盖**协商 → 表决 → 计划校验 → 分工执行 → 跨家代码审查 → 返工 → 独立收尾**完整闭环。
- 相比只做账本记录、不提供确定性状态机的框架（如 `Cahoots`），`gosanke` 的调度器是纯 Python 标准库确定性程序：计票、收敛判断、分阶段会话隔离、执行前快照、越界检测与熔断都不消耗模型额度，也不会“主持人偏心”。
- 相比强耦合单一厂商或云端 API 的多 Agent 编排器，`gosanke` 仅通过各家**本地官方命令行**工作，默认不抽取、不转发登录凭据（可选配置例外与只读日志诊断边界详见下方安全声明），且全部状态和发言都落盘为人类可读的 Markdown / JSON。

## 平台与环境要求

- **操作系统**：**当前仅支持 Windows（Windows 10 / 11）**。系统依赖 Windows 命名互斥量（跨进程运行锁与反重力串行锁）、作业对象脱离（`CREATE_BREAKAWAY_FROM_JOB`）、Authenticode 数字签名校验（`Get-AuthenticodeSignature`）以及 PowerShell（DPAPI 与部分进程管理）。在非 Windows 平台上运行会明确提示不支持。
- **Python**：Python 3.12+，**仅使用标准库，零第三方运行时依赖**。
- **成员命令行**（至少安装并登录其中两家即可协商）：
  - **Claude**：官方 Claude Code CLI（`claude -p`，按“显式配置的现存 `exe` → `PATH` → `~/.local/bin/claude.exe`”定位）
  - **Codex**：官方 Codex CLI（`codex exec`，按“显式配置的现存 `exe` → `PATH` → Microsoft Store 版 `OpenAI.Codex`”定位）
  - **反重力（Antigravity）**：Google 官方 `agy.exe`（`agy -p`，每次调用前校验 Authenticode 签名为 `O=Google LLC`）

## 安装与快速开始

```powershell
# 从源码目录安装命令行入口（开发模式推荐 -e，或非 editable 安装 pip install .）
pip install -e .

# 1. 检查记录目录可写性、本机官方 CLI 与可选力工状态（会创建并探测 record_root、调本地 CLI --version / auth status，不发模型请求、不花额度）
gosanke doctor

# 2. 按需创建本机覆盖配置（config.local.json 已加入 .gitignore，不会入库）
#    - 源码目录 / pip install -e .：复制到仓库根目录 config.local.json（或 ~/.gosanke/config.local.json）
#    - 非 editable wheel 安装（pip install .）：写入 ~/.gosanke/config.local.json
Copy-Item config.local.example.json config.local.json

# 3. 立项并后台启动（PowerShell 中运行可脱离父作业对象）
gosanke new --title "议题标题" --dir "D:\path\to\project" --brief "issue.md" --start

# 4. 查看进度或打开只读观察台
gosanke status
gosanke web

# 5. 计划通过表决后批准执行
gosanke approve "议题标题"
```

也可以不安装，直接运行 `python -B -X utf8 gosanke.py <命令> ...` 或同目录的 `gosanke.cmd`。

如果使用 Claude Code，可将 `claude-skill\SKILL.md` 复制到 `~/.claude/skills/gosanke/SKILL.md`，让当前会话充当“经纪人”帮你立项、转达裁决与核实收尾。

> **后台启动与返回码**：在 Windows 上请从 PowerShell 启动 `--start` / `start` 以脱离宿主应用的作业对象。启动或回复后自动续跑会等待至多约 3 秒确认取锁：返回 `0` 表示已取得议题锁或已完结（仅当输出后台 PID 时才需等待进程）；返回 `3` 表示正常暂停等待人工回复；返回 `1` 表示启动失败或超时未确认；返回 `5` 表示锁忙。先查 `status` 和 `run.log`，不要重复启动。

## 流程

```text
各自出方案（并行盲写）→ 交叉评审（并行）→ 主席综合出计划 → 其他成员表决
   ├─ 全票同意 → 人工批准（plan 策略）→ 逐个任务：执行 → 另一家审查 → 不过就返工
   ├─ 有修改或反对 → 主席修订，每轮最多修订 3 次
   └─ 修订 3 次后仍有反对 → 人工裁决
→ 主席或指定核验人收尾：核实总体验收标准，写 结论.md
```

- `--mode discuss`：只协商出结论，不执行写任务。
- `--policy plan`（默认）计划通过表决后需人工批准。`auto` 自动推进，但遇到只读越界或执行清单外改动仍会熔断暂停。`strict` 额外要求逐个自动任务开工前批准，分给人工的任务只确认完成一次。
- `--preset standard` 为完整流程；`--fast` 等同于 `--preset fast`，默认选主席及其默认审查者两家参与（默认反重力与 Codex），跳过交叉评审，保留表决和执行后的跨家审查。可用 `--members claude,antigravity` 自选成员，**所有模式至少需要两家启用，不做单家模式**。`--preset strict` 启用严格策略，不能混用其他 `--policy`。
- **分阶段会话与盲写真隔离**：提案阶段隐藏账本与议题目录，整轮并行结束后再将缺席与告警写入账本；同一成员在协商阶段共用会话，每个执行任务独立会话并用于自身返工；每次审查和收尾均开启全新会话。每版计划和结论均附带留痕（已定事项、关键异议、待验证项、实际参与核对的成员）。
- **表决与收敛**：计划作者不投自己的票；账本逐项记录应投、实投、有效、无效和缺席人数。无效票暂停重试；人工回答问题、打回计划或裁决后版本号递增，表决修订次数归零。
- **主席与独立收尾核验人**：默认主席由 `config.json` 的 `chair` 指定（默认 `antigravity`，缺席顺延 `chair_fallback`），单议题可用 `--chair` 切换。默认由主席收尾，也可用 `--finalizer claude` 指定另一家独立完成最终核验；指定成员缺席或失败时记入账本并回退给可用主席。

## 命令一览

| 命令 | 作用 |
|---|---|
| `new --title T --dir D (--brief F \| --text S) [--mode work\|discuss] [--fast] [--preset fast\|standard\|strict] [--policy plan\|auto\|strict] [--chair claude\|codex\|antigravity] [--finalizer claude\|codex\|antigravity] [--members claude,antigravity] [--no-critique] [--no-labor] [--max-calls N] [--set 键=值] [--start\|--run]` | 立项 |
| `start [议题]` / `run [议题]` | 后台 / 前台推进，直到需要人工处理或完结 |
| `status [议题] [--tail N]` | 进度、各家调用次数、配置差异、任务状态与待办 |
| `list` | 列出记录目录下的全部议题 |
| `approve 议题 [附言]` | 批准计划、批准任务开工、确认人工任务完成，或确认越界改动 |
| `answer 议题 "内容"` | 回答问题、给卡住的任务指示、裁决分歧（`A`/`A.`/`选A` 按主席计划，其余按选项字母或直接写裁决） |
| `answer 议题 "重试"` | 成员不足或表决无效时，清除缺席标记并重试 |
| `answer 议题 "20"` | 预算用尽时追加调用次数（仅接受正整数） |
| `reject 议题 "意见"` | 打回待批准计划，须写明意见 |
| `skip 议题` | 跳过待批准、卡住、越界待确认或人工任务（不接受附言） |
| `revive 议题 [成员]` | 清除指定或全部成员缺席标记；可用成员满两家时解除成员等待 |
| `cancel 议题` | 取消议题 |
| `doctor` | 检查记录目录可写性、各成员本地 CLI 登录/版本与可选力工状态（会探测目录与本地 CLI，不调模型、不花额度） |
| `labor` | 查看已配置的力工与可用模型 |
| `web [--port 8770] [--browser\|--no-open]` | 打开本机只读观察台 |

“议题”可写目录全路径或目录名片段；`status` 可省略议题默认看最新一项，写操作命令（`approve`/`answer`/`reject`/`skip`/`revive`/`cancel`）必须指明议题。回复后默认自动后台续跑（加 `--no-start` 仅记录回复）。议题运行期间拒绝并发写操作。

## 只读观察台（`gosanke web`）

`gosanke web`（或已安装后的 `gosanke-observer` / `pythonw observer.pyw`）会在本机 `127.0.0.1` 启动纯标准库只读观察台，用 Edge/Chrome 应用模式窗口实时展示：

- 按阶段排列的各家发言、互评、表决、执行、审查与人工回复时间线；
- 正在进行中的调用计时、多版本计划切换、右栏预算/任务/告警/力工面板；
- 每条记录的结构化 JSON、原文、提示词、原始输出与改动 diff，以及待办一键复制命令。

安全约束：仅监听 `127.0.0.1`、严格校验 `Host` 头防 DNS 重绑定、只允许 `GET`/`HEAD`、只读议题目录内白名单后缀且限制单文件大小；关闭独立窗口后服务自动退出。

## 分层配置（`config.json` + `config.local.json`）

配置按以下优先级深度合并：

1. **仓库通用默认**：`config.json`（wheel 安装后固定读取包内 `gosanke/config.default.json`，不受 `site-packages` 外部文件影响）
2. **本机覆盖（不入库）**：`~/.gosanke/config.local.json` → 源码目录 `config.local.json`（非 editable 安装只读 `~/.gosanke/config.local.json`；设置环境变量 `GOSANKE_NO_LOCAL_CONFIG=1` 可在进程级禁用本机覆盖）
3. **议题立项快照**：`<议题目录>/config.snapshot.json`（立项时冻结，续跑沿用当时的模型/超时/重试/预算）
4. **议题显式覆盖**：`<议题目录>/config.json`（由 `--set` / CLI 参数写入）

安全限制（`labor.exclude` 并集、`antigravity.verify_signature` 与 `serial` 只收紧、`min_interval_sec` 取较大值）在每一层本机合并与无快照旧议题续跑中均强制生效，不可降级；续跑日志和 `status` 会展示立项快照与当前全局生效配置的差异。

- **成员模型由使用者自选**：`config.json` 中模型默认留空（走各 CLI 默认值），可在 `config.local.json` 或 `--set` 中指定。对于 Claude，**推荐使用 Opus**：在复杂方案取舍与审查中质量更高、返工更少，整体 token 效率往往优于小模型。
- **Codex 适配器**：默认 `"adapter": "exec"`，直接调用官方 `codex exec --json`（自动发现 `PATH` 或 Microsoft Store 版 `OpenAI.Codex`，支持按阶段配置 `sandbox`、`model`、`effort` 和 `disable_fast_mode`）。如需接自定义派活脚本或可选本地网关，可在 `config.local.json` 显式设为 `"adapter": "script"` 并配置 `task_script` 及可选的 `via` / `gateway_*` 字段。
- **力工（可选组件）**：默认 `"labor.enabled": false`，不依赖任何外部代理服务。需要时可在 `config.local.json` 中启用 OpenAI 兼容接口（密钥支持环境变量 `api_key_env` 或经 `tools\save-key.ps1` 保存的 Windows DPAPI 文件 `~/.gosanke/keys/<名称>.xml`）或可选的本地代理（`magpie`）。
- **顶层 `runtime_dir`**：默认 `~/.gosanke`，保存反重力调用间隔记录与观察台浏览器配置，避免 MSIX 重定向造成多份状态。

## 官方命令行与合规安全声明

- **仅调用官方本地命令行**：本工具通过各自官方命令行子进程调用成员——Claude Code（`claude -p`）、OpenAI Codex CLI（`codex exec`）、Google Antigravity CLI（`agy -p`，每次调用前强制校验 Windows Authenticode 签名为 `O=Google LLC`）。
- **凭据隔离与文件读取边界**：默认**不读取、不抽取、不复制、不转发**任何登录 Cookie、OAuth 凭据或账号密钥（绝不触碰 `~/.gemini`，绝不修改 `~/.codex` / `~/.claude`）；调用 `claude` 时清除继承的 `CLAUDE*`/`ANTHROPIC*` 环境变量以免误走按量计费；`antigravity` 经跨进程命名互斥量强制串行并保持最小调用间隔；`labor.exclude` 默认拦截 `gemini`/`google`/`antigravity`/`vertex`/`^auto/`/`^openai/` 渠道。仅存在两项窄范围行为：
  1. **用户主动配置的可选 DPAPI 令牌**：仅当使用者在 `config.local.json` 显式配置了 `members.claude.oauth_token_dpapi` 时，才会用 Windows DPAPI 解密该指定文件并仅向 `claude` 子进程传入 `CLAUDE_CODE_OAUTH_TOKEN`；
  2. **Codex 失败时的只读日志诊断**：仅当 Codex 调用失败时，会以只读方式读取 `~/.codex/sessions/**/rollout-*<sid>.jsonl` 末尾有界字节窗口（至多 256 KiB / 60 行），仅用于识别额度用尽或具体失败原因，绝不修改 `~/.codex`。
- **风险与服务条款声明**：各模型厂商的服务条款（ToS）、使用政策及自动化调用规则可能随时调整。使用本工具进行多模型编排与无人值守调用所产生的额度消耗、合规评估及账号风险，**完全由使用者自行承担**。

## 越界防护与 Git 安全点

- 协商、审查、收尾阶段只读，执行阶段只允许修改任务 `files` 清单内的文件；调度器在调用前后拍快照并记录越界告警，**绝不自动回滚**（避免误伤用户未提交修改）。
- `auto` 策略下：只读阶段修改项目会触发 `scope_violation` 暂停；执行阶段修改清单外文件会先交给另一家只读审查，随后暂停等待人工决定（`approve` 放行 / `answer` 重做 / `skip` 跳过）。
- 进入执行前会在 Git 仓库记录 `HEAD` 与 `git stash create` 悬空安全点（不改动工作区、暂存区与 `git stash list`；不含未跟踪文件，长期保留需手动处理）。

## 议题文件与目录结构

议题 Markdown 文件需自包含（子进程不共享交互会话上下文），建议包含：`目标`、`背景`、`约束`、`允许修改的文件`、`验收标准`、`力工（可选）`。

每个议题保存在 `<record_root>/<YYYY-MM-DD_HHMMSS>_<标题>/`（默认 `~/.gosanke/topics/`）：包含 `账本.md`、`议题.md`、`发言\`、`计划\`、`执行\`、`审查\`、`力工\`、`结论.md`、`config.snapshot.json`、`config.json`、`state.json`、`run.log`。如在 `config.local.json` 中配置了 `index_file`，立项和完结时会自动追加汇总行。

## 离线测试

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/check_release_hygiene.py
```

全部单元测试均使用本地假成员/假力工离线运行，不调用真实模型、不联网、不消耗额度，并默认隔离本机 `config.local.json`。

## 已知限制与路线图

- 当前仅支持 Windows；执行阶段为串行（暂不引入 `git worktree` 并行）；观察台严格只读；越界仅暂停不自动回滚；用量费用折算仅 Claude CLI 提供。
- 详细演进记录与发布前清单见 [docs/roadmap.md](docs/roadmap.md)。
