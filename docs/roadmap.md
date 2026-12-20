# 路线图：修复与发布

当前公开配置采用 v2。下面先列当前行为与发布检查，后面保留早期版本的修复记录。配置示例见 [中文说明](../README.md) 与 [English](../README_EN.md)。

## v2 进展

| 范围 | 已实现的行为 | 回归检查 |
|---|---|---|
| 便携版自动更新 | 在“设置 → 软件更新”手动检查或开启自动更新。只接受指定 GitHub 仓库中更新的正式版。保留初始版本、个人设置和旧版回退入口。 | `test_updates.py` 与 `test_step5a.py` 覆盖无网络默认、频率、版本、校验、互斥和请求权限。`tools/check_portable_update.py` 用实际 ZIP 模拟升级、回退和启动损坏。 |
| 精确选模 | 本机 magpie 目录支持按完整线路搜索、批量勾选大脑和力工、核对风险并加入草稿。工作台可单独开启讨论时向力工求助。 | `test_step5a.py` 覆盖目录权限、去重、风险、离线校验、独立分工、保存和固定型号下线。 |
| Windows 桌面版 | 安装 MSI 或完整解压后双击 `gosanke.exe`。系统托盘管理窗口和通知。`Start.cmd` 可用作备用入口。上手指南提供本机检查、离线演示、接入向导和角色选择。 | `test_start_windows.py` 测试解压、损坏配置、文件缺失和打包范围。工作台测试检查令牌、演示隔离和多副本识别。 |
| 接入向导 | 按接口填写型号、阶段强度与分工。核对页列出能力、风险和参会名单，新增两位大脑后可单独组成讨论组。 | `test_step5a.py` 中的 wizard 测试覆盖六类接口、离线验证、角色保存、风险与地址绑定。 |
| 阵容模板 | 在设置或新建议题中保存、切换、撤销、更新和删除多套分工。模板只引用已登记成员，套用后仍按原流程预览。 | `test_step5a.py` 覆盖版本冲突、成员失效、模式与权限、只读隔离、写入失败和旧议题快照。 |
| 首次使用 | `demo` 用预设回复走完双人讨论。`init` 按用户指定的 API 成员生成本机配置，已有文件不会被覆盖。CLI 和立项预览共用调用量估算。 | `test_quickstart.py` 覆盖无密钥演示、配置隔离、多成员组合和两类本地 HTTP 接口的完整讨论。CI 也会在安装包上试运行两个入口。 |
| 模型与兼容 | `models` 登记接口，`brains` 选大脑，`workers` 选力工。兼任共享额度。v1 分层转换，旧 magpie 不会自动获得工具权限。 | `test_step1.py`，有无快照、同名隔离、接口更换、强度和启动互斥 |
| 调度 | 按任务能力派工，历史执行者回避审查，缺本地审查者交人工。 | `test_step2.py`，多人互评、兼任、额度和返工 |
| 代理 | 公开 `risk.block=[]`，`risk.warn` 提醒 Google 系代理封号、`^auto/` 路由与计费、`^openai/` 订阅额度三类风险。本机旧 `labor.exclude` 仍可硬阻断。 | `test_step3.py`，解析真实型号后复检、官方渠道豁免、强制 `--bare` |
| 接口与材料 | `claude-cli`、`codex-cli`、`agy`、`magpie`、`openai-api`、`anthropic-api` 支持按阶段配置，映射见[设计文档](design.md)。双 API 大脑与一个 magpie 力工见[配置示例](../config.local.example.json)。 | `test_step4.py`，本地假服务检查 `share_files`、补交和人工核验 |
| 工作台 | 设置预览与保存、本次覆盖、只读快照、新建议题、网页批准、打回和回答。仅回环访问，同源、令牌、白名单、去重、审计和互斥共同保护写入。 | `test_step5a.py`、`test_webui.py`，含过期决策与预览冲突 |

## 发布前检查

在完整仓库用 `python -B -X utf8 tools/build_portable.py --source-only` 离线生成精简源码包。去掉 `--source-only` 会下载固定版本的官方 CPython 嵌入包，并同时构建 Windows x64 便携包。已有官方 ZIP 时可改用 `--runtime-zip 文件路径`。核对 `dist/SHA256SUMS.txt`，在无系统 Python 的环境解压便携包，验证 `Start.cmd --check`、`Start.cmd --demo` 和首次打开工作台。桌面构建还会下载固定摘要的 WebView2 SDK，使用系统自带的 .NET Framework 64 位 C# 编译器。离线可传 `--webview2-sdk 文件路径`。便携包构建完成后用 `python -B -X utf8 tools/build_msi.py` 生成当前用户安装包，离线可传 `--wix-sdk 文件路径` 指定 WiX 3.14.1 的 NuGet 包。打包不会自动发布。

1. 运行 `python -B -X utf8 -m unittest discover -s tests`、`python -B -X utf8 tools/check_release_hygiene.py` 和 `git diff --check`。检查源码与包内默认一致，三家 CLI 型号留空，Codex 直连 `exec`，力工名单为空，无本机配置进入发布文件。
2. 分别隔离和加载本机配置，核对大脑、力工、警告与硬阻断。用 `doctor` 检查已选接口。只读回放旧议题，确认状态和快照未被改写。
3. 在源码树外的干净环境安装 wheel，检查两个入口、`--help`、默认配置、20 个提示词、工作台静态文件及多尺寸 ICO。CI 另查 PowerShell 5.1 脚本编码和语法。
4. 离线测试无法确认各厂商线上型号与档位的兼容性。发布前若有实机授权，再核实 agy 完整标签与原生强度、Codex 续接、magpie 工具调用及 HTTP 端点。检查桌面图标显示效果。

### 便携版更新发布要求

1. 首次提供自动更新的包也要完整解压。构建前同步 `pyproject.toml` 和 `gosanke/__init__.py` 的版本。后续版本号须递增，正式标签采用 `v主版本.次版本.修订号`。
2. 本地执行 `python -B -X utf8 tools/check_portable_update.py dist/gosanke-windows-x64.zip`。它只在临时目录模拟下一版，测试切换、回退、读取原目录配置与损坏版本拒绝。手动触发的 CI 也运行此检查。
3. 维护者批准公开与发布后，将 `gosanke-windows-x64.zip` 作为同名附件放入本项目正式 Release，另附 `gosanke-source.zip` 和 `SHA256SUMS.txt`。确认 [GitHub 最新正式版接口](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) 可匿名访问，并检查便携包的 `digest` 为 `sha256:` 加上清单中的对应摘要。避免覆盖已发布的同名版本。
4. 从上一版的干净副本验证检查、下载、重启切换与回退。更新器依赖原始启动器的协议，变更启动入口、包布局或协议前需做跨版本验证。仓库地址、所有者或更新信任方式改变时要安排迁移。

## v0.5.0 发布候选

项目采用 [MIT 许可证](../LICENSE)，版本变化见 [发布说明](../CHANGELOG.md)。发布前分别检查候选文件、已有公开历史和最终附件，确认不包含个人设置、运行记录或凭据。

## 历史修复记录

### 第一批：严重问题（v0.2 必修，已完成）

| # | 问题 | 改法要点 |
|---|---|---|
| 1 | 人工回复被宽松放行：`reject` 误开工/记完成、空回复算同意、`approve` 附言丢失、`A.` 不算选 A | 每种待办建立允许操作白名单；不认识的回复报错且状态不变；附言一律记下 ✅ 已修（`test_reply_whitelist`） |
| 2 | 追加预算：拒绝反而加次数，负数照减 | 只接受正整数，其他报错 ✅ 已修（`test_budget_positive_only`） |
| 3 | 只剩一家时自己批准自己；执行前不查有没有审查者 | 综合、表决、执行前检查人数和独立审查者，不够就暂停 ✅ 已修（`test_quorum_before_work`） |
| 4 | 无效票直接消失，仍记“全票同意” | 记应投、实投、无效、缺席；账本写清楚 ✅ 已修（`test_invalid_vote_not_unanimous`、`test_absent_vote_is_disclosed`、`test_resume_counts_saved_dissent`） |
| 5 | 审查判通过却列了阻塞级问题也算完成 | 校验矛盾并要求补交；修正模板示例 ✅ 已修（`test_review_conflict_needs_fix`） |
| 6 | 运行锁竞态；取锁前读状态；`revive` 不加锁 | 按议题路径哈希的命名互斥量；拿锁后重读状态；所有写状态命令共用锁 ✅ 已修（`test_mutex_and_reload`、`test_cli_writers_share_lock`、`test_topic_lock_across_processes`、`test_same_thread_cannot_reenter_topic`） |
| 7 | 并发读 `state.json` 时 `os.replace` 报拒绝访问 | 替换失败退避重试；临时文件名带 PID/TID ✅ 已修（`test_state_io_retry`、`test_state_replace_while_reading`） |
| 8 | 执行后、拍快照前中断导致续跑丢改动清单 | 执行前把快照存盘，续跑沿用 ✅ 已修（`test_resume_keeps_before_snapshot`、`test_legacy_state_defaults`） |
| 9 | 可写阶段超时重试或补交遇预算暂停导致重复执行 | 可写阶段失败先核对现场不盲目重派；补交状态持久化 ✅ 已修（`test_no_write_retry_after_timeout`、`test_budget_resumes_fix_only`、`test_interrupted_writer_never_relaunched`） |
| 10 | 失败调用留下的旧文件被复用，作者记错 | 每次尝试独立输出文件，带调用者和尝试号 ✅ 已修（`test_attempt_files_are_isolated`、`test_failed_chair_output_not_reused`） |
| 11 | 换主席后原主席恢复导致计划作者给自己投票 | 记录每版计划的实际作者 ✅ 已修（`test_plan_author_cannot_vote`） |
| 12 | Codex 收尾时派活记录写到上层目录 | `CallSpec` 显式带议题目录 ✅ 已修（`test_finalize_log_in_topic`） |
| 13 | `revision` 混作版本号和表决修订次数 | 拆成版本号与 `vote_revisions` ✅ 已修（`test_human_revision_not_vote_revision`） |
| 14 | 收尾 JSON 不合格时兜底覆盖原 `结论.md` | 保留原稿，兜底追加 ✅ 已修（`test_finalize_keeps_draft`） |
| 15 | `.runtime\` 放在代码目录里触发自身越界告警 | 默认移到 `~/.gosanke`；快照排除 ✅ 已修（`test_runtime_outside_project`） |

### 第一批审查后小修（全部完成）

1. ✅ 重做和成员重试时释放该任务的审查者（`test_redo_resets_review_skip`、`test_retry_clears_only_blocked_reviewers`）
2. ✅ 个人额度用尽后，历史无效票不再卡住表决（`test_retry_exhausted_invalid_voter`）
3. ✅ 首次回复不能抹掉否决，补交可用合法回复纠正结果并写回（`test_initial_reply_cannot_hide_review`、`test_review_fix_accepts_reply_only`、`test_review_fix_can_correct_severity`）
4. ✅ 统一中英文阻塞级严重度（`test_blocking_severity_aliases`）
5. ✅ 时间记录默认放在用户主目录，支持顶层 `runtime_dir` 覆盖（`test_runtime_home_and_override`）
6. ✅ 执行记录错位时暂停，核实后可重做或跳过（`test_execution_mismatch_answer_or_skip`、`test_mismatch_does_not_reopen_completed_task`）
7. ✅ 分歧裁决支持整句明确同意（`test_escalation_exact_agreement`）
8. ✅ 补交错误详情随预算暂停保存（`test_fix_error_survives_budget_pause`）
9. ✅ 通过预算检查后才保存执行现场（`test_budget_before_dispatch_has_no_active`）
10. ✅ 保留只在补交文件中出现的收尾草稿（`test_finalize_preserves_fix_only_draft`）
11. ✅ 提案前先核对可用人数和个人额度（`test_propose_checks_limits_first`）
12. ✅ 成员配置缺项时使用默认值（`test_quorum_missing_member_settings`）
13. ✅ 力工开工前补建执行目录（`test_labor_recreates_execution_dir`）
14. ✅ 跳过任务不接受附言，帮助与参数一致（`test_skip_help_rejects_note`）

### 第二批：一般问题与观察台（已完成）

- ✅ **越界检测与 diff**：Git 根目录与子目录换算、暂存改动、点文件/Windows 大小写/通配符、非 Git 超上限补扫（`test_git_subdir_watch_diff`、`test_scope_segments`、`test_watch_beyond_limit`、`test_git_index_prefix_case_rename`、`test_walk_watch_case_dedup`、`test_walk_case_across_cutoffs`、`test_wildcard_directory_descendants`）
- ✅ **JSON 协议**：围栏宽度与倒序解析、禁止从截断对象提取局部结果、尾逗号与字段类型校验、提案/评审/投票最低内容与任务 ID 限制（`test_json_priority_and_truncation`、`test_json_reverse_complete_blocks`、`test_unfinished_file_needs_fix`、`test_json_strings_and_types`、`test_json_invalid_fields_are_errors`、`test_minimum_content`、`test_critique_must_review_real_peer`、`test_task_ids_and_reviewer`、`test_fence_width_and_bare_objects`、`test_agree_empty_dissent_list`）
- ✅ **状态机细节**：跳过前置暂停与恢复、审查卡住仅重审、自动返工清空 `review_skip`、严格策略人工任务仅确认一次（`test_skipped_dependency_pauses`、`test_restore_skipped_prerequisite`、`test_retry_review_only`、`test_auto_rework_resets_reviewers`、`test_strict_human_once`、`test_empty_index_no_io`、`test_skip_review_then_redo_execution`、`test_skip_dependency_branch_preserves_done`、`test_pending_action_beats_stale_flags`）
- ✅ **失败处理**：只读失败快照、补交额度即停、续接失败清会话额外重试一次（计入调用预算）、词边界防误判、混合编码逐行解码（`test_readonly_failures_snapshot`、`test_fix_quota_stops`、`test_resume_free_retry_and_sessions`、`test_resume_write_and_fix`、`test_resume_error_after_writing_stops`、`test_resume_budget_rechecks_project`、`test_adapter_empty_and_limits`、`test_decode_mixed_lines`、`test_resume_word_boundaries`）
- ✅ **力工与 CLI**：统一计费与持久限额、现查模型不静默改派、支持阶段白名单、`doctor`/`revive`/`--set` 校验、后台启动 3 秒取锁确认（`test_labor_budget_resume_and_status`、`test_labor_limits_persist`、`test_labor_lookup_and_bad_payload`、`test_labor_request_phases`、`test_doctor_worker_verdict`、`test_revive_only_releases_members`、`test_set_conflict`、`test_start_checks_child`、`test_fast_child_exit_codes`）
- ✅ **反重力安全**：精确核对 `O=Google LLC` 签名、排队 0.5s 分片与中断取消、时间记录异常保守等待（`test_agy_exact_signer_before_version`、`test_agy_queue_and_cancellation`、`test_parallel_interrupt_cancels_queue`、`test_agy_interval_io_failure`）
- ✅ **早期本地观察台（现已升级为工作台）**：`127.0.0.1` 绑定、Host 防重绑定、只读文件沙盒、Edge/Chrome 独立窗口与自动退出（`tests/test_webui.py` 全量测试）

### 第三批：设计改进（已完成）

1. **按阶段切分会话**：协商共用会话；每项任务执行独立会话；每次审查与收尾开新会话。 ✅ 已完成（`test_sessions_split_by_phase_and_task`、`test_legacy_flat_session_migrates_only_for_deliberate`、`test_read_fix_after_budget_uses_new_session`）
2. **盲写真隔离**：`propose` 隐藏账本与议题目录；缺席与告警等整轮结束后统一写账本。 ✅ 已完成（`test_propose_blind_prompt_hides_ledger_and_topic_dir`、`test_propose_defers_absent_ledger_until_round_end`）
3. **立项固定配置快照**：续跑展示配置变化；安全限制始终以最新全局为准。 ✅ 已完成（`test_config_snapshot_freezes_defaults_and_applies_latest_security`）
4. **提示模板清洗**：示例自洽、`agree` 写核实项与残留风险、表决带修订轮次/上限、交叉评审按成员列待评名单与缺席名单、补交替换原块、理清继续/停下边界、Windows/PowerShell 与 `python -B` 提醒、力工边界说明。 ✅ 已完成（`test_prompt_templates_batch3_cleaning`、`test_vote_agree_checked_and_residual_risk`）
5. **快速模式预设**：`--fast` / `--preset fast` 两家参与、跳过交叉评审、保留表决和执行后交叉审查，拒绝单家模式。 ✅ 已完成（`test_fast_preset_picks_two_members_skips_critique_keeps_review`、`test_fast_preset_with_chair_and_custom_members`、`test_single_member_rejected`、`test_strict_preset_and_conflict`）
6. **越界分级熔断与 Git 安全点**：`auto` 下只读越界或执行清单外改动暂停（先完成只读审查再暂停），开工前留 `git stash create` 安全点，绝不自动回滚。 ✅ 已完成（`test_git_safe_point_clean_dirty_and_non_git`、`test_auto_readonly_violation_pauses_without_rollback`、`test_auto_execute_outside_scope_reviews_then_pauses`、`test_readonly_labor_and_budget_pause`）
7. **独立收尾核验人**：`--finalizer` 可指定另一家做最终核验，缺席回退主席。 ✅ 已完成（`test_custom_finalizer_runs_independent_finalize`、`test_custom_finalizer_absent_falls_back_to_chair`、`test_cli_finalizer_option_and_disabled_error`）
8. **主席留痕**：计划与结论固定记录已定事项、关键异议、待验证项及真实参与/缺席成员（含执行/审查阶段缺席跟踪）。 ✅ 已完成（`test_chair_audit_trail_injected_and_normalized`、`test_batch3_review_polish_fixes`）
9. 暂不做：`git worktree` 并行执行；强制唱反调（魔鬼代言人）。
