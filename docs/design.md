# 御三家协商（gosanke）设计文档

版本：v0.3（纯 Python 3.12 标准库，面向 Windows 的多模型 CLI 协商与执行调度器）

## 1. 要解决什么

让 **Claude（Claude Code CLI）**、**Codex（OpenAI Codex CLI）**、**反重力（Google Antigravity 官方 CLI `agy`）** 三家作为平等主体协作处理同一个工程议题：

1. 对同一个议题各自独立盲写方案、互相挑错、由主席综合成计划并表决通过；
2. 分歧收敛不了时交给人工裁决；
3. 计划通过后分工执行，每个任务由另一家独立交叉审查，不通过则返工；
4. 必要时可启用可选的“力工（labor）”后端（OpenAI 兼容 API 或可选本地代理）处理边界清楚的辅助工作；
5. 全程以可读文件落盘留档（默认 `~/.gosanke/topics/`，可在 `config.local.json` 自定义），支持随时中断续跑、无人值守推进，并配有本机只读观察台（`gosanke web`）。

与现有工具的取舍：只管两方辩论不落地的工具（如 `agent-discussion`）缺少执行与审查闭环；只提供账本记录的框架（如 `Cahoots`）缺少中立的状态机调度与跨进程安全控制。因此设计了确定性的标准库状态机。

## 2. 总体架构

```text
用户 / 交互式经纪会话（可选 claude-skill/SKILL.md）
        │  gosanke new / start / approve / answer / web …
        ▼
┌───────────────────── 调度器（Python 3.12 标准库，零第三方依赖）────────────────────┐
│ 状态机 orchestrator ── 议题目录（state.json + 账本.md + 各家发言/diff/快照）       │
│   │                                                                              │
│   ├─ ClaudeMember      → claude -p（清除继承变量，不带用户级 CLAUDE.md/全局钩子） │
│   ├─ CodexMember       → codex exec --json（默认官方直连；可选 script 适配器）    │
│   ├─ AntigravityMember → agy.exe -p（校验 Google LLC 签名，跨进程串行+冷却间隔） │
│   ├─ LaborPool（可选）  → OpenAI 兼容 HTTP 接口 / 可选本地代理                     │
│   └─ WebUI（只读）      → 127.0.0.1 本地观察台（Edge/Chrome 应用模式窗口）        │
└──────────────────────────────────────────────────────────────────────────────────┘
```

关键取舍：

- **调度器是中立确定性程序**：推进流程、计票、收敛判断、会话切分、越界检测与熔断都由 Python 代码完成，不消耗模型额度，也不存在主持人偏心。综合和收尾由可配置的主席（或独立 `finalizer`）承担，默认主席在 `config.json` 配置（默认 `antigravity`，按 `chair_fallback` 依次接任）。
- **全部以官方命令行子进程参与**：各成员无交互会话上下文，因此议题文件必须自包含；优势是可后台运行、配额独立统计，且默认不抽取、不转发登录凭据（仅在用户主动配置 `oauth_token_dpapi` 或 Codex 失败只读末尾有界日志诊断时按明确边界访问）。
- **文件交换 + 严格 JSON 协议**：每次调用要求把完整 Markdown 写入独立尝试文件，文末一个 `json` 块作为结构化契约。优先从后往前取带 `json`/`jsonc` 标签的完整块，再尝试无标签块与完整顶层对象；截断或坏块必须触发 `fix_json`（替换末尾原块而非追加）而不能回退采纳旧决定。
- **按调用记录幂等续跑**：每步有唯一 key（如 `vote:r1:codex`），按调用者和尝试号隔离归档文件，校验通过才发布正式文件；收尾无法取得有效结果时保留原稿并追加调度器兜底汇总与参与留痕。
- **四层配置隔离**：通用默认 `config.json`（非 editable wheel 安装固定读取包内 `gosanke/config.default.json`，不读 `site-packages` 外部文件）→ gitignored `~/.gosanke/config.local.json` 与源码目录 `config.local.json` → 议题立项快照 `config.snapshot.json` → 议题覆盖 `config.json`；安全限制（`labor.exclude`、`verify_signature`、`serial`、`min_interval_sec`）在每一层合并及无快照旧议题续跑中均强制收紧生效。

## 3. 议题目录

位置：`<record_root>/<YYYY-MM-DD_HHMMSS>_<标题>/`（默认 `~/.gosanke/topics/`）；若配置了可选的 `index_file`，立项、完结和取消时会追加一行索引记录。

```text
议题.md                自包含原始需求（目标、背景、约束、允许修改文件、验收标准）
账本.md                人读完整时间线（只追加）
state.json             机器状态（阶段、版本、分阶段会话、计划、任务、待办、安全点）
config.snapshot.json   立项时冻结的完整生效配置
config.json            （可选）本议题显式覆盖项
发言\                  协商阶段提示（*.prompt.md）、发言（*.md）、原始输出（*.raw.txt）
计划\                  计划_vN.md / plan_vN.json、分歧备忘
执行\  审查\            每次尝试的执行汇报、改动 diff、审查报告
力工\                  可选力工的请求和回复
结论.md                收尾报告
run.log                后台运行日志
```

## 4. 状态机与协商规则

```text
propose（并行盲写）──► critique（并行，--fast/--no-critique 可跳过）──► synthesize ──► vote
                                                                           ▲             │
                                            ┌── 修订未达上限（有 amend/dissent）◄────────┤
                                            ├── 人工回答/打回/裁决 ◄── 到上限仍有 dissent┤
                                            │                                            │
                                            └─────────────────── 通过 ───────────────────┤
                                                                                         ▼
                                 (discuss) finalize ──► done
                                 (work)    [人工批准] ──► execute ⇄ review ──► finalize ──► done
```

- **盲写真隔离**：`propose` 阶段提示不给出 `账本.md` 与议题目录路径；并行期间的缺席与告警记入缓冲区，待整轮结束后统一落盘到 `账本.md`。
- **按阶段切分会话**：
  - 协商阶段（`propose` → `critique` → `synthesize` → `vote`）同一成员共享 `deliberate:<member>` 会话；
  - 执行阶段每个任务独立使用 `execute:<task_id>:<member>` 会话（仅用于该任务自身的返工与 `fix_json`）；
  - 每次 `review` 与 `finalize` 均开全新会话（仅同次调用的 `fix_json` 可临时续接）。
- **表决与收敛**：
  - 计划实际作者不投自己的票；账本列出应投、实投、有效、无效、缺席人数；无效票暂停重试。
  - `agree` 建议填写核实项 `checked` 与残留风险 `residual_risk`；`amend` 须给出具体改动；`dissent` 须给出失败模式与反提案。
  - `revision` 管版本号，`vote_revisions` 仅计表决修订次数（人工介入后归零）。达到 `max_revisions`（默认 3）后仅剩 `amend` 视为通过，仍有 `dissent` 则生成分歧备忘交人工裁决。
- **主席留痕与独立收尾**：调度器向 `synthesize` 与 `finalize` 注入真实的参与/缺席核对清单（`participation_block`），要求计划与结论固定记录已定事项、关键异议、待验证项及实际核对成员。可选 `--finalizer` 指定另一家独立收尾，不可用时记账回退给主席。
- **快速模式预设**：`--fast` / `--preset fast` 默认挑选两家成员、跳过交叉评审、保留表决和执行后跨家审查；严格禁止单家模式（`< 2` 家拒绝立项）。

## 5. 任务执行、快照与越界熔断

- 每个任务声明 `id`（`[A-Za-z0-9_-]{1,32}`，忽略大小写唯一）、`owner`、`reviewer`（`!= owner`）、`files`（支持 `*`、`**`、目录 `/`）、`depends`（无环）、`instructions`、`acceptance`。
- **开工前 Git 安全点**：Git 仓库执行前记录 `HEAD` 与 `git stash create` 悬空备份 SHA（绝不修改工作区、暂存区或 `git stash list`），供人工核查或恢复。
- **前后快照与越界分级熔断（不自动回滚）**：
  - 调用前后对目标项目拍快照（Git 仓库基于 `git status --porcelain=v1 -z` 与 SHA-1 哈希；非 Git 基于文件遍历大小与 `mtime_ns`），排除噪音目录与 `.pyc`/`.runtime`。
  - `plan` / `strict` 策略下：只读越界记录告警，执行清单外改动随 diff 送交审查者评估。
  - `auto` 策略下：只读阶段修改项目立刻触发 `scope_violation` 暂停；执行阶段修改清单外文件先完成只读审查，随后在启动任何后续任务或自动返工前触发 `scope_violation` 暂停，由人工决定放行（`approve`）、重做（`answer`）或跳过（`skip`）。始终**不自动回滚**。
- **中断与返工**：可写任务派发前将尝试信息与执行前快照写入 `active_execution`，异常中断后不盲目重派，先核对真实改动再暂停交人工处理；审查 `fail` 进入返工（上限 `max_rework`，默认 2）。

## 6. 可选力工（LaborPool）

- 默认关闭（`labor.enabled: false`），不依赖任何外部代理。
- 启用后支持两种类型：OpenAI 兼容 HTTP 接口（`text` 模式，密钥通过环境变量 `api_key_env` 或 Windows DPAPI 文件 `~/.gosanke/keys/<名称>.xml`）以及可选本地代理（`kind: "magpie"`，默认仅 `text`，显式配置 `task_script` 后支持 `read`/`agent`）。
- 仅在 `propose` 和 `critique` 阶段受理 `labor_requests`；所有力工调用统一计入 `max_calls`、`labor.max_total` 与 `labor.max_per_phase`。
- 安全规则 `labor.exclude` 默认拦截 `gemini|google|antigravity|vertex|^auto/|^openai/`，防止误用第三方反代或挤占订阅额度。

## 7. 额度容错与 Windows 运行机制

- **配额与续接容错**：每家有个人调用上限（`max_calls`），总预算到上限暂停等待追加正整数次数；识别额度用尽/限流错误为 `retryable=False` 避免盲目重试；识别会话失效（`resume_failed`）自动清除失效会话并免费新开重跑一次（可写任务若已产生改动则停止交人工核实）。
- **Windows 平台机制**（`gosanke/winutil.py`）：
  - 命名互斥量（`CreateMutexW`）：按议题路径哈希实现跨进程写锁，以及 `Local\gosanke-antigravity` 实现全机反重力串行排队（0.5s 分片轮询支持 `Ctrl+C` 取消）；
  - 作业对象脱离（`CREATE_BREAKAWAY_FROM_JOB`）：后台启动进程脱离宿主窗口作业；
  - 原子状态替换：临时文件带 PID/TID，`os.replace` 遇 Windows 短暂占用时退避重试约 2 秒；
  - Authenticode 签名校验与 DPAPI 解密（PowerShell）。

## 8. 各成员官方命令行调用细节

| 成员 | 官方命令 | 会话续接 | 安全与隔离要点 |
|---|---|---|---|
| Claude | `claude -p --output-format json --dangerously-skip-permissions --setting-sources project,local --append-system-prompt-file <system.md> --add-dir <topic_dir>` | `--resume <session_id>` | 按“显式配置现存 `exe` → `PATH` → `~/.local/bin/claude.exe`”定位；清除继承的 `CLAUDE*`/`ANTHROPIC*` 环境变量（仅用户显式配置 `oauth_token_dpapi` 时解密注入）；跳过用户级 `CLAUDE.md` 与全局钩子 |
| Codex（默认 `exec`） | `codex exec --json --skip-git-repo-check -s <sandbox> -C <project> -o <last_msg> --add-dir <topic_dir> -` | `codex exec resume --json --skip-git-repo-check -o <last_msg> <thread_id> -` | 通过 UTF-8 stdin 传递提示并及时关闭管道；阶段沙箱权限变化时新开会话而非静默沿用；绝不修改 `~/.codex`（仅失败时只读末尾有界窗口至多 256 KiB / 60 行 rollout 日志提取原因）；可选切 `adapter: "script"` 兼容自定义包装脚本 |
| 反重力（`agy`） | `agy.exe -p "<读任务文件>" --dangerously-skip-permissions --output-format json --print-timeout 0s --add-dir <topic_dir>` | `--conversation <id>` | 每次调用前强制校验 `O=Google LLC` Authenticode 签名；绝不读取 `~/.gemini`；跨进程串行 + `min_interval_sec` 间隔（记录在 `~/.gosanke/antigravity-last-call.txt`） |

## 9. 典型工作流示例（泛化冒烟场景）

以一个最小功能任务为例（为工具库新增边界裁剪函数 `clamp` 及对应单测，`work` 模式）：

1. **盲写提案**：在线成员并发阅读议题与项目代码，各自输出实现思路与测试拆分；若某成员此时触发额度上限，调度器在整轮结束后记为缺席，其余两家继续协商。
2. **交叉评审与综合**：成员互相核对边界用例（如 `lo > hi`、`lo == hi`）与任务分工，主席综合出可执行计划并自动排除缺席成员。
3. **表决、执行与审查**：其余成员表决通过后，由执行者修改白名单内的实现与测试文件并前台跑绿单测；另一家以全新会话独立查看 diff、重跑测试并判 `pass`。
4. **收尾**：主席（或独立 `finalizer`）在只读状态下复验总体验收标准并写入 `结论.md`，整个过程仅需数分钟且所有中间材料均留档可查。

## 10. 当前限制

1. **Windows-only**：强依赖命名互斥量、作业对象、Authenticode 与 PowerShell；跨平台支持留待后续抽离平台适配层。
2. **任务串行执行**：执行阶段按依赖串行，暂缓引入 `git worktree` 并行（避免 Windows 路径/环境隔离与多分支合并复杂度）。
3. **越界不自动回滚**：仅记录告警、留存 Git 安全点并在 `auto` 下熔断暂停，由人工决定如何处理。
4. **费用折算**：仅 Claude Code CLI 返回美元估算，Codex 与 Antigravity 仅统计调用次数与耗时。
5. **观察台只读**：`gosanke web` 仅负责观测与复制回复命令，所有写状态操作统一走 CLI 并受议题锁保护。

## 11. 已落地的核心设计决策摘要

- **快速模式而非“单家模式”**：提供 `--fast`（两家 + 跳交叉评审 + 保留表决和跨家审查），拒绝降级成单模型派活。
- **不强制“魔鬼代言人”**：通过要求 `agree` 票填写 `checked` 与 `residual_risk` 防止敷衍附和，而非强迫编造反对意见。
- **按阶段切分会话 + 盲写真隔离**：避免长会话上下文膨胀与确认偏误，确保审查者视角真正独立。
- **立项快照 + 安全限制只收紧**：兼顾跨天续跑一致性与安全底线实时生效。
