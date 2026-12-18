# gosanke v0.5.0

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
| `gosanke-windows-x64.zip` | Windows 10/11 x64 用户完整解压后双击 `Start.cmd` |
| `gosanke-source.zip` | 精简源码运行包，需自备 Python 3.12+。完整开发与测试文件在对应标签的仓库中 |
| `SHA256SUMS.txt` | 核对这两个 ZIP 的 SHA-256 |

从旧版首次升级，请解压到新目录，备份并按需迁移旧目录的 `config.local.json` 和 `config.local.json.teams.json`。默认用户目录中的设置与议题可能由多个副本共用。便携版后续可在 **设置 → 软件更新** 中开启自动更新。

真实模型调用可能计费。文本成员只能处理文字，工具成员可能读写项目并执行命令。请先核对项目目录、成员权限和发送给外部服务的内容。gosanke 采用 MIT 许可证，随附的 CPython 保留其原有许可。

## From discussion to reviewed work

Start with independent proposals and peer review. The chair combines the proposals and the other brains vote. Keep the conclusion or approve a plan, delegate tasks and have other members review the results. Resume interrupted topics from their saved state.

### What's new

- Double-click `Start.cmd` on Windows. The portable ZIP includes Python. Try the offline demo with seven simulated calls and no credentials.
- Set up six interface types in the workbench or start with two API models using `gosanke init`. Start with 2–3 brains and add workers as needed.
- Select exact routes from a local magpie catalog. Each selected model has its own roles and budget. Existing `pick:` rules still work.
- Save and switch teams, undo roster changes and preview estimated calls before starting a topic.
- Opt into verified portable downloads, switching on the next launch and rollback. Automatic updates are off by default. Run `gosanke --version` to check the active version.
- Same-second results now retain scheduler order. Separate installations identify their own workbench instances.

### Downloads and upgrades

On Windows 10/11 x64, extract all of `gosanke-windows-x64.zip` and double-click `Start.cmd`. The lightweight `gosanke-source.zip` requires Python 3.12+. Development tools and tests are in the tagged repository. Use `SHA256SUMS.txt` to check both archives.

For the first upgrade, extract to a new folder. Back up and migrate `config.local.json` and `config.local.json.teams.json` as needed. Copies can share user-level settings and topic history. Future portable updates are available under **Settings → Updates**.

Real model calls may incur charges. Text-only members handle text. Tool-enabled members may edit files and run commands. Check project scope, permissions and shared content first. gosanke uses the MIT license. Bundled CPython retains its own license.
