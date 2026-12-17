# 独立只读审查任务书模板（gosanke 自审 / 版本验收）

> 用法：作为只读审查提示交给独立模型，或配合 `gosanke new --title "评审 gosanke" --dir <gosanke_repo> --brief docs/review-brief.md --mode discuss` 发起多方只读评审。

## 0. 只读与安全规矩

- **严格只读**：不许修改、新建或删除目标仓库里的任何文件（审查报告写到外部指定输出位置）。
- **只跑离线/只读命令**：可运行 `python -B -X utf8 -m unittest discover -s tests -v`、`python -B -X utf8 tools/check_release_hygiene.py`、`gosanke list`、`gosanke status`。（注意：`gosanke doctor` 会创建并探测 `record_root` 可写性、调用本机 CLI `--version`/`auth status` 及已启用的可选力工代理，虽不调用模型生成但存在目录/子进程副作用，严格离线只读审查时不要直接实跑未隔离的 `doctor`。）
- **严禁消耗额度或联网**：不许运行 `gosanke new / run / start / approve / answer` 触发真实模型调用。
- **安全红线**：禁止提议抽取任何官方 CLI 的登录凭据、绕过官方签名校验、或自动回滚用户工作区未提交改动。

## 1. 审查材料

先阅读 `README.md`、`docs/design.md`、`pyproject.toml`、`config.json`，再逐模块核对 `gosanke/*.py`、`gosanke/prompts/*.md`、`gosanke/static/*`、`tests/test_gosanke.py`、`tests/test_webui.py` 与 `.github/workflows/ci.yml`。

## 2. 审查维度

### A. 代码缺陷与边界逻辑（只报可复现或有明确代码证据的问题）
- 状态机分支、续跑幂等性、预算暂停与恢复；
- 并发安全（跨进程互斥量、线程锁、`state.json` 原子替换重试）；
- 人工回复白名单校验、子进程超时与 UTF-8/GBK 混合解码；
- 越界快照检测、Git 安全点、`auto` 策略熔断边界；
- JSON 协议提取、校验与补交替换逻辑；
- Web 观察台安全边界（`127.0.0.1`、Host 校验、`405` 只读、XSS 转义、路径沙盒）。

每条问题须注明：严重程度（严重 / 一般 / 轻微）、具体 `file:line`、最小复现方式（最好可写成离线单测）以及建议修法。

### B. 架构与工程化评审
- 分层配置（`config.json` / `config.local.json` / `config.snapshot.json`）与安全限制收紧逻辑；
- 官方 CLI 适配器（Claude / Codex `exec` & `script` / Antigravity）与可选力工边界；
- 打包安装（`pyproject.toml`、包内资源读取）与 CI 覆盖度。

### C. 提示模板一致性
- `gosanke/prompts/*.md` 中的示例、字段类型与 `gosanke/protocol.py` / `gosanke/orchestrator.py` 是否完全自洽；
- 是否存在诱导偷懒、破坏盲写隔离或误导越界修改的表述。

## 3. 验收要求

- 按 A / B / C 三部分输出结构化报告；无问题项写明“未发现”。
- 所有结论以实际读到的文件行号和命令输出为准，未核实内容显式标明“未核实”。
