# gosanke 设计文档

配置版本为 v2。运行环境为 Windows 和 Python 3.12+。安装、双语使用说明与可直接复制的示例见 [README](../README.md) 和 [English](../README_EN.md)。

## 1. 一张清单，两份名单

`models` 按稳定 ID 登记接口、型号、分阶段参数、个人预算与权限。`registry.ModelRegistry` 构建只读名册，CLI、工作台、计划校验和调度器共用同一套判断。只在清单中登记不会触发调用。

- `brains` 有序选出大脑。至少两位可用大脑才能立项。大脑提案、互评、综合和表决，主席及收尾人也从中选择。公开版默认选 `claude`、`codex`、`antigravity`，均使用 CLI 的默认型号。
- `workers` 有序选出力工，默认空。`labor.enabled` 默认关闭，控制提案和互评期间的临时求助。`max_per_phase` 与 `max_total` 限制求助次数。兼任者按同一 ID 在锁内扣次。
- `reviewers` 默认为 `"brains"`。显式数组可加入可写力工。`reviewer_of` 和 `executor_order` 只表示偏好，仍须核对当前权限、额度、缺席和任务历史。

### 执行者名单

`executors` 只可写在 v2 层。缺省或为 `null` 时，按大脑、力工的顺序合并去重，保留原有改派规则。旧快照不继承新全局名单。显式列表按 ID 取与已启用大脑、力工的交集，`work` 模式要求其中至少一人具备 `write` 能力且额度不为零。`discuss` 可用空列表。

主席名册列出全体成员并标明谁能接任务。计划校验先解析别名，再核对执行名单、可用性和任务能力，`human` 始终可选。自选名单中的执行者缺席时，先按 `executor_order`、再按名单顺序找合格替补。实际派发和中断恢复也核对名单。协商、主席顺延和 `reviewers` 独立于执行名单。

## 2. 从配置到一次调用

```text
CLI / 本地工作台
  → services（预览、立项、决策、启动互斥）
  → Topic（状态、配置、运行锁）和 Orchestrator（阶段、预算、重试）
  → ModelRegistry + protocol（身份、任务、能力和独立性）
  → invoke（统一调度大脑与力工）
  → agents / labor / magpie / transports（CLI、工具或 HTTP）
  → 独立尝试文件、结构化结果、账本和状态
```

**分层加载。** 源码读 `config.json`，wheel 读 `gosanke/config.default.json`。随后读用户目录设置，源码模式再读仓库本机设置。立项后用冻结快照加本议题覆盖。无快照的旧议题从当前全局配置开始。当前全局阻断和 agy 最小间隔仍可收紧已冻结配置。`GOSANKE_NO_LOCAL_CONFIG=1` 隔离本机层。

**兼容 v1。** `config.py` 在合并前逐层识别版本。同一层不能混写 `members`、`labor.workers` 和 v2 角色字段。旧力工数组整批替换，空数组或禁用仍生效。同名旧力工用内部 `labor:` 前缀隔开。旧 `labor.exclude` 并入 `risk.block`。无脚本的旧 magpie 显式转为 `builtin/text`，脚本缺失只保留文本能力。相同 ID 更换接口时整条替换，避免继承旧地址和认证。加载后生成兼容视图，写新快照时去掉重复字段。查看历史议题不会迁写 `state.json`。

设置页将旧力工转为 v2 时，用内部字段 `_migrated_workers` 记录原 ID。旧力工保留原有的超时和计费规则，停用的旧条目只保留在兼容视图中。模型仍须通过 v2 校验，议题不能改写迁移记录。

**交付与恢复。** 每次调用有独立键和尝试号。可写驱动可交付文件，纯 HTTP 和受限只读代理用 `deliver_stdout.md` 与 `fix_json_stdout.md`，由调度器落盘。只读代理不附加议题目录写权限。取完整的末尾 JSON，截断或协议错误需补交。校验后才发布正式结果。收尾失败时保留原稿和兜底汇总。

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

- **并发与覆盖**：`max_parallel` 默认 4。`critique_peers=null` 时至多 4 份有效提案就全评，更多时每人按名单顺序评后两份。可设正整数或 `"all"`。分配随状态保存，缺席时补覆盖。
- **盲写真隔离**：`propose` 阶段提示不给出 `账本.md` 与议题目录路径；并行期间的缺席与告警记入缓冲区，待整轮结束后统一落盘到 `账本.md`。
- **按阶段切分会话**：
  - 协商阶段（`propose` → `critique` → `synthesize` → `vote`）支持续接的同一成员共享 `deliberate:<member>` 会话；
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
- `kind` 为 `text`、`read` 或 `write`。旧任务缺省时有文件清单推断为写，否则为读。`requires_commands` 另查命令能力。拒绝绝对路径、`..` 和设备名。纯文本模型只能接无需命令的文本任务。
- 审查排除当前执行者和 `history` 中的历史执行者。写任务、需命令的任务和清单外改动都需要能读项目并运行命令的独立审查者。缺人时进入 `local_review`，由用户核验并批准，或打回重做。
- **开工前 Git 安全点**：Git 仓库执行前记录 `HEAD` 与 `git stash create` 悬空备份 SHA（绝不修改工作区、暂存区或 `git stash list`），供人工核查或恢复。
- **前后快照与越界分级熔断（不自动回滚）**：
  - 调用前后对目标项目拍快照（Git 仓库基于 `git status --porcelain=v1 -z` 与 SHA-1 哈希；非 Git 基于文件遍历大小与 `mtime_ns`），排除噪音目录与 `.pyc`/`.runtime`。
  - `plan` / `strict` 策略下：只读越界记录告警，执行清单外改动随 diff 送交审查者评估。
  - `auto` 策略下：只读阶段修改项目立刻触发 `scope_violation` 暂停；执行阶段修改清单外文件先完成只读审查，随后在启动任何后续任务或自动返工前触发 `scope_violation` 暂停，由人工决定放行（`approve`）、重做（`answer`）或跳过（`skip`）。始终**不自动回滚**。
- **中断与返工**：可写任务派发前将尝试信息与执行前快照写入 `active_execution`，异常中断后不盲目重派，先核对真实改动再暂停交人工处理；审查 `fail` 进入返工（上限 `max_rework`，默认 2）。

## 6. 接口、授权与代理风险

`model`、`effort`、`timeout_sec` 和 `sandbox` 可写单值或阶段映射。`per_kind` 先查 `deliberate`（协商）、`execute`（执行）、`review`（审查与收尾）或 `assist`（临时求助），再取 `default`。求助缺省还可用 `deliberate`。例如 `{"effort":{"default":"medium","review":"high"}}`。

| 接口 | 驱动和强度传递 |
|---|---|
| `claude-cli` | `claude -p` 传 `--effort`，空或 `none` 省略。清除继承的 Claude、Anthropic 变量。 |
| `codex-cli` | 默认 `exec` 直连，新建和续接都传 `model_reasoning_effort`，固定 `service_tier="default"`。旧脚本使用 `-Effort`。 |
| `agy` | 先查 `model_labels`，完整标签可直接传，基名可加 `--effort`。拒绝冲突档位。验签前后核对文件，要求 `O=Google LLC`，跨进程串行。 |
| `magpie` | HTTP 文本使用 `/v1/messages`，不发强度。内置工具走精简环境的 `claude -p --bare` 和 `--effort`。无法确认 `--bare` 时拒绝启动。兼容脚本只接受支持的档位。 |
| `openai-api` | `/chat/completions` 纯文本，使用 `reasoning_effort`，可用 `effort_map` 映射或 `effort_param="none"` 省略。 |
| `anthropic-api` | `/v1/messages` 默认纯文本。指定强度时官方地址默认 `adaptive` 和 `output_config.effort`，兼容站默认 `none`。旧型号可设 `thinking_mode="budget"` 并指定小于 `max_tokens` 的各档预算。`driver="claude-code"` 显式切换到 `--bare` 工具驱动。 |

[双 API 大脑示例](../config.local.example.json) 用环境变量名引用密钥，magpie 可写力工需要本地服务和支持 `--bare` 的 Claude Code。只用 HTTP 时给力工设 `access="text"`。可用 DPAPI 文件代替密钥环境变量。禁止明文密钥、带凭据的 URL 和非回环明文 HTTP。服务返回 400 时保留错误，不自动删参重发。

**源码外发。** `materials.py` 对纯文本接收方按 `inline_max_chars` 限长，默认 120000 字符。项目材料按原始相对路径与接收方 `share_files` 求交集，排除敏感项。差异、新文件、执行摘录、补交和收尾沿用同一授权。复制到议题目录不会扩大权限。议题书本身会发送，工具型代理也可自行读项目，授权前须核对实际接收方。

全部可用大脑仅能处理文字时，调度器可请求授权范围内的 Git 差异预审。白名单为空、无法映射路径或没有可审差异就跳过。预审结果独立记账，不能置 `done`。即使选择 `auto`，也要等人工核验通过才能启动依赖任务。

**⚠ 公开默认只警告。** `risk.block=[]`。`risk.warn` 匹配 `gemini/google/antigravity/vertex` 四个关键词中的任一个会提示条款与封号风险，`^auto/` 提示路由和计费不透明，`^openai/` 提示订阅额度风险。规则只检查代理渠道，官方 agy 和 HTTPS 直连 `*.googleapis.com` 豁免。明确型号可在预览时检查，`pick:` 在获取目录并锁定真实型号后复查。硬阻断优先，逐层只增不减。

## 7. 额度容错与 Windows 运行机制

- **配额与续接容错**：每家有个人调用上限（`max_calls`），总预算到上限暂停等待追加正整数次数；识别额度用尽/限流错误为 `retryable=False` 避免盲目重试；识别会话失效（`resume_failed`）自动清除失效会话并免费新开重跑一次（可写任务若已产生改动则停止交人工核实）。
- **Windows 平台机制**（`gosanke/winutil.py`）：
  - 命名互斥量（`CreateMutexW`）：按议题路径哈希实现跨进程写锁，以及 `Local\gosanke-antigravity` 实现全机反重力串行排队（0.5s 分片轮询支持 `Ctrl+C` 取消）；
  - 作业对象脱离（`CREATE_BREAKAWAY_FROM_JOB`）：后台启动进程脱离宿主窗口作业；
  - 原子状态替换：临时文件带 PID/TID，`os.replace` 遇 Windows 短暂占用时退避重试约 2 秒；
  - Authenticode 签名校验与 DPAPI 解密（PowerShell）。

## 8. 本地工作台的写入边界

`gosanke web` 只绑定 `127.0.0.1`。页面用一次性引导凭据换取 256 位随机会话令牌。写请求要求精确 Host、同源 Origin、有效令牌和允许的动作与字段。预览有效期 5 分钟。服务用 `Idempotency-Key` 识别重复提交，跨进程启动互斥避免工作台和 CLI 同时拉起同一议题。`audit.jsonl` 独立记录操作、字段和结果，不记录令牌或议题书。

| 场景 | 实际写入 |
|---|---|
| 全局设置 | 先预览差异，保存时在锁内重查 `base_revision`。备份现有本机配置，再原子替换。隔离模式未指定写入目标时只读。只能填密钥变量名，不能改绑已有密钥地址、注入脚本或覆盖程序路径。网页新增 magpie 默认纯文本。 |
| 新建议题 | 近期目录可直选，新目录校验真实目标并要求确认，拒绝根目录、系统和凭据目录。本次覆盖只选已登记模型。预览名单、预算和风险后，仅创建或创建并启动。命中阻断不能创建。 |
| 查看与决策 | 快照只读。按 `state.json` 名册和稳定 ID 回放。对待办批准、打回或回答时，锁内重读并核对 `pending_id`。可选择记录后续跑。记录成功但启动失败时先查状态，只重试启动。 |

## 9. 运行限制

任务按依赖串行执行。Windows 的命名互斥量、作业对象、Authenticode 和 DPAPI 尚未抽象为跨平台实现。部分 CLI 允许无人值守执行命令，项目快照只能事后发现越界。请使用可信目录并单独备份未跟踪文件。模型支持的档位、计费和服务条款由提供方决定。
