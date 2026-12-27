# gosanke v0.5.11 · 历史提速与草稿保护

- 历史议题没有变化时只返回简短确认。损坏的记录不会拖住整张列表，恢复后会重新显示。
- 工作台隐藏后暂停定时读取列表和详情，返回时立即更新，不暂停讨论。
- 记录移走或暂时损坏时，撤下旧操作，保留原议题地址。首页搜索不会重建整页，也不会把回车带回原草稿。
- 新建讨论、预览和确认时，同一份近期目录列表不再反复检查同一项目。每次操作仍重新核实目录是否有效。
- [中文说明、实测条件与复查步骤](docs/OPTIMIZATIONS_ZH.md)

The workbench now avoids resending unchanged lists, retires stale actions when a topic is unavailable, and keeps search from editing the home draft.

# gosanke v0.5.10 · 光轨工作台与自由组队

- 上手页支持从本机工具、Ollama 和 magpie 中转站混选成员，可分别担任大脑、力工或兼任。新建讨论时可以直接调整分工，添加其他 API 或命令行模型。御三家只作推荐。
- 预演跟随型号和思考强度更新。提案、结论和导出报告可核对型号及来源。magpie 单列为中转渠道，保留完整线路名。
- 光轨按轮次展示讨论，缺时间的发言仍能跳转。多人或窄窗口改用独立名册，长时间线可横向滚动。支持按阶段折叠，取消按角色、任务筛选。
- 保留首页未提交的问题，修复搜索和轮询时的键盘焦点、英文窄屏裁切、主题切换和离页后的监听器残留。刷新或关闭窗口仍会清除未提交内容。

The new timeline separates revisions and keeps undated replies accessible. Mix installed tools, Ollama and specific model routes via the magpie gateway. Each connected model can be a brain, worker or both. Check proposal identities, effort and sources. Fix draft retention, keyboard focus, compact layouts, theme changes and cleanup on navigation. Role and task filters were retired.

# gosanke v0.5.9 · 重复启动时唤回已有工作台

- 同一个 Windows 登录会话内，安装版、便携版、`Start.cmd` 和 `gosanke web` 共用一个工作台。跨目录、换端口或同时点击多个入口，都只启动一个服务。
- 桌面窗口收进托盘后，再次启动可恢复原窗口。重复启动保留原来的设置和草稿，不会中断后台议题。默认浏览器和仅服务模式请使用原标签页或原控制台中的地址。
- 完全退出或异常结束后可以重新启动。升级时请先退出所有旧版，旧版程序本身没有跨目录限制。

Windows now runs a single workbench per sign-in session across installations, portable folders, browser launchers and ports. Launch again to restore the desktop window, including from the tray. Existing jobs keep running. Quit older releases before upgrading, as they do not share this safeguard.

# gosanke v0.5.8 · 草稿保留，开会前核对型号

- 在窗口内切换页面可保留草稿，回到草稿时关闭立即启动。清空草稿、用追问替换草稿都需要确认。刷新或关闭窗口会清除草稿。
- 导入 UTF-8 文件可追加或替换，遇到空文件、乱码、超长文本会保留原文。组队搜索提示被隐藏的已选成员，返回修改时保留搜索和主持人。
- 预览列出提案型号、思考强度和来源，动态线路标为预估。仅讨论时隐藏执行分工。
- 结论支持展开和复制摘要，按草案版本显示票数。筛选后只统计可见发言。导出报告补上各版票数和收尾人的模型记录。
- 追问兼容旧摘要，带入去重后的待核验事项、异议与建议。修复窄屏侧栏键盘操作和讨论结束时错过结论的问题。

Keep drafts while navigating, import text without accidental replacement, and see hidden team selections. Review requested models and effort before starting. Expand and copy summaries, inspect votes per version, and export wrap-up details. Follow-ups recover legacy summaries and carry unresolved items. Fix keyboard navigation and scrolling on completion.

# gosanke v0.5.7 · 开完会先看结论

重新设计上手指南、讨论工作台和深色主题。新建讨论时可以同时查看问题、参会成员、主持人和预计调用次数。每份提案标明具体型号、思考强度和信息来源。已结束的讨论会显示结论、异议、待核验事项和参与情况。结论页可展开机器数据，报告保留核对记录和重复出现的待核验标记。明确报告受阻的提案与投票不计入结果。修复 PowerShell 模块冲突造成的验签误报，保留 Google 签名检查。Claude Code 在只读阶段禁用内置文件编辑工具，直接返回发言。只读 Codex 可接收随请求附上的议题材料。增加订阅应走官方客户端的提醒。

Redesigned onboarding, discussion views and dark mode. The composer shows participants, chair and expected calls alongside your question. Proposals identify model, reasoning effort and source. Completed topics now show conclusions, disagreements, pending checks and participation. Reports retain verification notes. Explicitly blocked proposals and votes no longer count. Fix Windows signature checks, restrict Claude Code editing tools during discussion, include context for read-only Codex and remind subscribers to use official clients.

# gosanke v0.5.6 · 找回商店版 Codex，首次组队支持多人

修复从 Windows 桌面启动时漏掉 Microsoft Store 版 Codex 的问题。首次组队可多选并指定主持人，检测到御三家时预选三位。已保存的阵容也能单独加入漏选的本机工具，无需重置设置。

Detect the Microsoft Store installation of Codex even when it is outside PATH. Choose two or more participants and a chair during setup. When all three default CLIs are detected, all three are preselected. Add missing tools to an existing team without resetting it.

# gosanke v0.5.5 · 从本机 Ollama 选模型

在上手指南选两个 Ollama 型号快速组队，或从设置里按具体型号混搭其他成员。向导按需读本机目录，无需密钥，不下载模型。请核对实际运行位置。v0.5.1 至 v0.5.4 是分步开发记录，全部改动随 v0.5.5 一次发布。

Pick two Ollama models or mix individual models with existing members. Catalog access is opt-in and requires no API key. Check where your service runs models. This release includes all changes from the four development milestones below.

# gosanke v0.5.4 · 接着上次的结论问

完成的议题可摘取收尾摘要和后续建议，编辑或清空后再追问。新草稿只讨论，不自动启动，不沿用旧项目目录、会话和权限。

Start a new discussion from an editable conclusion and follow-ups. The draft never auto-starts or inherits previous sessions, project folders or permissions.

# gosanke v0.5.3 · 按议题查看成员表现

运行概况和报告显示成员成功返回次数、平均耗时、用量与已报价费用。旧版和未完成的调用按未知处理，不参与成功率计算。

The overview and Markdown report show responses, durations and reported usage per participant. Missing outcomes do not count as failures.

# gosanke v0.5.2 · 讨论预设与个人预算预警

新建议题可选快速讨论、标准讨论或全面互评。预设保留名单和预算，切到只讨论并取消立即启动。预览会标明每人的预计调用次数及个人上限。

Quick, standard and full review presets preserve the roster and caps. Preview estimates each participant’s calls and highlights insufficient limits.

# gosanke v0.5.1 · 更新检查与限流恢复

区分 GitHub 限流、访问被拒、服务异常和离线。收到恢复时间后会显示本地时间，并在此之前暂停重复请求。可复制发布页网址手动下载。

Update checks distinguish rate limits, access denial, service outages and network failures. A known reset time pauses requests until retry is allowed.

# gosanke v0.5.0

## AI 讨论助手（gosanke）/ AI discussion assistant

首次使用时可直接看免费演示。已有工具或 magpie 时，选两位 AI，核对后再保存。保存只会准备讨论组，不会自动把问题发给 AI。

Try the free demo or choose two AIs from installed tools or magpie. Review the selection before saving. Saving does not send a question or use a model.

Windows x64 提供当前用户安装包 `gosanke-setup-x64.msi`。便携版解压后双击 `gosanke.exe`。关闭窗口会收进托盘，从托盘右键菜单退出。保留 `Start.cmd` 作为备用入口。

Install `gosanke-setup-x64.msi` for the current Windows user or launch `gosanke.exe` from the portable ZIP. Close to tray and quit from the tray menu. `Start.cmd` remains available for browser mode.

### 讨论用量与报告 / Usage and reports

新建议题可按一轮预计次数设置预算，单独调整临时重试和格式补交。运行概况按次汇总已报告的用量和费用。可预览、复制和导出 Markdown 讨论报告，离线演示也能看示例。

Set a call cap from the estimated round size, tune retries and format repairs separately, and review reported usage per attempt. Preview, copy or export Markdown reports. The offline demo includes a sample.

### 密钥与连接 / Keys and connections

桌面版可在 Windows 独立窗口里保存、替换或删除 HTTP 模型的密钥。接口与连接页区分本机检查、服务商目录检查和工具登录状态。缺少 WebView2 时可以选择打开微软的下载页或定位备用入口。

Manage HTTP API keys in a separate Windows prompt. Connections distinguish local checks, provider catalogs and supported CLI sign-in checks. A missing WebView2 Runtime offers a Microsoft download link and a browser fallback.

## 从讨论到验收

先让两位模型各自提案，互相挑错，再由主席综合、其他成员投票。你可以只拿走结论，也可以在批准计划后，让有权限的成员执行任务，由其他成员审查结果。中途暂停后可查看记录并续跑。

### 这一版新增了什么

- **Windows 双击启动**。便携包自带 Python。首次使用可以体验离线讨论，7 次模拟调用，无需密钥。
- **按需组队**。通过向导接入六类接口，或使用 `gosanke init` 从两个 API 模型开始。大脑至少两位，建议先选 2～3 位，力工按需添加。
- **精确选型**。从本机 magpie 目录按完整线路选择一个或多个型号，分别分配角色与额度。旧的 `pick:` 规则仍可用。
- **复用阵容**。保存多套分工，在新议题中切换、撤销或调整。启动前可预览预计调用次数。
- **可选自动更新**。便携版支持下载正式版、校验文件、下次启动时切换和回退。默认关闭。`gosanke --version` 显示实际运行版本。
- **修复**。同一秒内完成的讨论步骤按调度器写入顺序显示。多个解压副本会区分工作台实例。

### 下载与升级

| 文件 | 用途 |
|---|---|
| `gosanke-setup-x64.msi` | 安装到当前用户，桌面和开始菜单显示“AI 讨论助手 (gosanke)” |
| `gosanke-windows-x64.zip` | Windows 10/11 x64 用户完整解压后双击 `gosanke.exe` |
| `gosanke-source.zip` | 精简源码运行包，需自备 Python 3.12+。完整开发与测试文件在对应标签的仓库中 |
| `SHA256SUMS.txt` | 核对安装包和两个 ZIP 的 SHA-256 |

从旧版首次升级，请解压到新目录，备份并按需迁移旧目录的 `config.local.json` 和 `config.local.json.teams.json`。默认用户目录中的设置与议题可能由多个副本共用。便携版后续可在 **设置 → 软件更新** 中开启自动更新。

真实模型调用可能计费。文本成员只能处理文字，工具成员可能读写项目并执行命令。请先核对项目目录、成员权限和发送给外部服务的内容。gosanke 采用 MIT 许可证，随附的 CPython 保留其原有许可。

## From discussion to reviewed work

Start with independent proposals and peer review. The chair combines the proposals and the other brains vote. Keep the conclusion or approve a plan, delegate tasks and have other members review the results. Resume interrupted topics from their saved state.

### What's new

- Double-click `gosanke.exe` on Windows. The portable ZIP includes Python. Try the offline demo with seven simulated calls and no credentials.
- Set up six interface types in the workbench or start with two API models using `gosanke init`. Start with 2–3 brains and add workers as needed.
- Select exact routes from a local magpie catalog. Each selected model has its own roles and budget. Existing `pick:` rules still work.
- Save and switch teams, undo roster changes and preview estimated calls before starting a topic.
- Opt into verified portable downloads, switching on the next launch and rollback. Automatic updates are off by default. Run `gosanke --version` to check the active version.
- Same-second results now retain scheduler order. Separate installations identify their own workbench instances.

### Downloads and upgrades

On Windows 10/11 x64, extract all of `gosanke-windows-x64.zip` and double-click `gosanke.exe`. The lightweight `gosanke-source.zip` requires Python 3.12+. Development tools and tests are in the tagged repository. Use `SHA256SUMS.txt` to check both archives.

For the first upgrade, extract to a new folder. Back up and migrate `config.local.json` and `config.local.json.teams.json` as needed. Copies can share user-level settings and topic history. Future portable updates are available under **Settings → Updates**.

Real model calls may incur charges. Text-only members handle text. Tool-enabled members may edit files and run commands. Check project scope, permissions and shared content first. gosanke uses the MIT license. Bundled CPython retains its own license.
