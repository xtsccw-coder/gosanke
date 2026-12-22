![gosanke · Independent proposals. One shared plan.](docs/assets/gosanke-en.svg)

[Product site](https://xtsccw-coder.github.io/gosanke/) · [简体中文](README.md) · [Start on Windows](#start-on-windows) · [Two APIs](#start-with-two-api-models) · [Pick magpie models](#choose-exact-magpie-models) · [Design](docs/design.md) · [Roadmap](docs/roadmap.md)

**gosanke is a local Windows workbench for teams of AI models.** Give two or more models the same brief and see where they agree and which risks remain. Stop at a written conclusion or approve a plan for capable members to execute, review and revise. Resume interrupted topics where they left off.

**Brains** deliberate and decide. **Workers** help on request or take assigned tasks. Start with 2–3 brains and add workers as needed. Mix CLIs and APIs or select different models from one provider. The default trio is optional.

In **New discussion → Choose brains & workers**, each enabled model can take either role or both. Pick at least two available brains. To register a model, select **Add other models** and save it in Settings. Text-only workers can analyze and write text. Editing project files requires separate permissions. Worker assistance uses extra calls.

**magpie is a gateway.** Select a specific model by its full route ID. Two routes to the same model can take different roles. For `pick:` rules, compare the preview estimate with the selected route recorded for each reply.

![Propose, cross-review, synthesize, vote and conclude. Revisions go back to synthesis.](docs/assets/flow-en.svg)

> **Try the offline demo** in Getting started. A bookstore needs new prices on its website within a minute. One simulated member suggests expiring cached prices. Another suggests clearing the cache on every price change. See how peer review handles a lost update.

![Offline bookstore example showing the conclusion, participants and pending checks](docs/assets/topic-en.png)

*Captured with demo data in an isolated workspace. The sample discussion is in Chinese. The offline demo shows a report and leaves your history unchanged.*

## License and sources

gosanke is released under the [MIT License](LICENSE). You may use, modify, sell and redistribute it if you keep the copyright and license notice. The portable ZIP preserves CPython's own license and notices in [third-party notices](THIRD_PARTY_NOTICES.md). Model providers, CLIs and magpie remain subject to their own terms.

## Quick start

> **[Windows installer](https://github.com/xtsccw-coder/gosanke/releases/latest/download/gosanke-setup-x64.msi)** · [Portable ZIP](https://github.com/xtsccw-coder/gosanke/releases/latest/download/gosanke-windows-x64.zip) · [Release notes and checksums](https://github.com/xtsccw-coder/gosanke/releases/latest). Both builds include Python. The MSI and executables are unsigned.

### Ollama and discussion tools

Navigate within the same window to keep an unsent question, folder and team. Auto-start is cleared on return. Check the team and mode again if your settings changed. **Refreshing or closing the window discards the draft.** Import UTF-8 text by appending to the brief or replacing it.

Preview lists requested proposal models and reasoning effort. Dynamic routes are estimates. Expand or copy the summary and check the vote for the current version. Reports include votes by version and wrap-up model details. Follow-ups include selected pending checks, disagreements and suggestions, with draft material marked.

Start [Ollama](https://ollama.com/) and prepare two text models that can follow JSON instructions. Choose **Getting started → Choose Ollama models**, or add one under **Settings → Models & effort → Add model** and pair it with another service. The opt-in catalog reads `127.0.0.1:11434/api/tags`. It downloads no models and sends no prompt. The wizard uses [OpenAI-compatible chat completions](https://docs.ollama.com/api/openai-compatibility) without an API key. Known cloud entries are filtered. Verify your [Ollama configuration](https://docs.ollama.com/cloud) before sharing sensitive data. A local endpoint can forward requests. Set parallel calls to one if memory is limited.

Quick skips critiques. Standard reviews all other proposals for up to four submissions and two each for larger teams. Full review covers every other proposal. Presets retain voting, rosters and limits, switch to discussion only and clear auto-start. Preview estimates individual calls. **Overview → Member performance** shows response counts, timing and reported usage. Response success does not measure quality. Unknown outcomes are excluded. On completed topics with a valid final summary, **Follow up** lets you edit the excerpt and choose a new folder. The new draft uses the current team and inherits no prior sessions or approvals.

**Settings → Software updates** shows GitHub rate limits and a retry time when available. You can also copy the release URL for a manual download.

### Start on Windows

**Try the source on Windows.** [Download the source ZIP](https://github.com/xtsccw-coder/gosanke/archive/refs/heads/main.zip) and extract all files to a new folder. Install [Python 3.12 or later](https://www.python.org/downloads/windows/), double-click `Start.cmd` and choose **Getting started → Try a free demo**. No API key is required.

The GitHub source archive excludes desktop binaries. The MSI and portable instructions below apply to packaged builds. To build both from source, run `python tools/build_portable.py` followed by `python tools/build_msi.py` from the repository root. Look in `dist` for the output.

1. On Windows 10/11 x64, run **`gosanke-setup-x64.msi`** for a per-user installation under `%LOCALAPPDATA%\Programs\gosanke`. Open gosanke from Start or the desktop. For portable use, **extract all of `gosanke-windows-x64.zip`** and double-click **`gosanke.exe`**. Both include Python.
2. Closing the window sends it to the tray. Double-click the tray icon or launch again to restore it. Right-click the icon to see counts or quit the workbench. Background jobs continue independently. Notifications for completed topics and pending decisions omit topic content.
3. Click **Try a free demo**. The example uses prepared answers in Chinese. No login, API key or credits are needed. If you already have topics, use **Getting started** in the sidebar.

### Ask your first question

Choose **Use installed tools** to select two or more tools and a chair, **Local catalogs → magpie** to read the local catalog on demand, or **API keys → Add model** for a provider key. Finding a program or a model name does not verify sign-in or credit. When Claude Code, Codex and Antigravity are detected, all three are preselected. The launcher checks Microsoft Store installations of Codex even outside PATH. Click **Review team → Save and write a question**. Saving starts no calls. For existing teams, select **Getting started → Check again → Add Codex to discussions → Save team**. Existing topics retain their original roster. Check **Review discussion** before starting. Starting a real discussion sends your question to the selected services and may incur charges.

**One workbench per Windows sign-in session.** The installer, portable copies, `Start.cmd` and `gosanke web` share one workbench. Launching again tries to restore the original window and keeps its settings. To switch copies, quit from the tray or press Ctrl+C in the original browser-mode console. For the default browser or `--no-open`, use the original tab or the URL in that console. Background jobs continue independently.

The desktop window needs the [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). For browser mode or the smaller `gosanke-source.zip` (local Python 3.12+), use `Start.cmd`. Keep the console open and press Ctrl+C to exit. Before uninstalling the MSI through Windows Settings, quit from the tray and let jobs finish. Personal settings, update copies and topics are retained.

In PowerShell, run `.\Start.cmd --check` in the extracted folder to check local files and settings or `.\Start.cmd --demo` to bypass local settings. Checks do not install software or verify logins or balances. For temporary API key variables, stop the old workbench and run `.\Start.cmd` in the same shell where you set the variables.

**Manual updates and sharing** — Extract updates to a fresh folder. Back up `config.local.json` and `config.local.json.teams.json` from the old folder before migrating them. Copies can share settings and default topic history under `~/.gosanke`. Share the original ZIP. A used folder may contain private settings.

### Call limits, retries and reports

1. In **New topic**, set a call limit. Two brains with cross-review typically use seven calls including wrap-up. Choose seven or leave room for revisions with fourteen. When the limit is reached, the next call waits for your approval to add calls. Prices vary, so this limit cannot guarantee a maximum bill.
2. Set **Automatic retries per request** and **Format repairs per reply** separately from 0 to 3. Both default to one. Standard discussion requests retry after a delay on connection refusal or HTTP 502, 503 or 504. Authentication failures, rate limits and client timeouts do not trigger automatic HTTP retries. A provider may have processed a failed request and may charge for another attempt. Connection failures do not automatically rerun execution tasks. A confirmed expired session may allow one extra fresh session. Every attempt counts.
3. **Overview** shows remaining calls, retries, repairs and reported usage. Only calls with an explicit USD amount contribute to the subtotal. Check your provider for actual charges.
4. Select **Export report** to preview a Chinese Markdown summary, copy it or save a new file in the topic folder. Unfinished topics are marked as interim reports. Raw prompts, logs and configuration are excluded. Check summaries and verification notes for private information before sharing.

Each proposal identifies the model and reasoning effort separately from its author. The source distinguishes CLI metadata, a selected route and configured settings. Missing information is marked as not recorded. When Codex omits its model, gosanke checks local turn metadata for the matching session ID, workspace and call time. The report excludes raw session logs.

Completed discussions show the outcome, disagreements, pending checks and participation at the top of the Discussion tab. Expand machine-readable data on the Conclusion tab if needed. Proposals and votes explicitly marked `blocked` do not count. Restore the affected member after resolving the cause. A proposal passing format checks does not guarantee its contents were verified. Old responses are not reclassified.

Try **Getting started → Try a free demo → View sample report** to preview and copy a sample without a key or a new history entry.

### Automatic updates

In the Windows x64 desktop or portable edition, open **Settings → Updates**. Automatic updates are off by default. Use **Check for updates** for a one-time check and choose whether to download. **Turn on** enables background checks at workbench startup, at most once per 24 hours, and downloads newer stable releases automatically. Checks use this project's [GitHub Releases](https://github.com/xtsccw-coder/gosanke/releases) without uploading credentials, settings or topics. A private repository or missing release may show as unavailable.

When **Restart** appears, save drafts, quit from the tray and reopen the original shortcut or `gosanke.exe`. In browser mode, close the original console and rerun `Start.cmd`. The updater checks size, SHA-256, version and startup with your existing settings. Versions live side by side under `.gosanke-updates`. Settings, teams and topics stay in place. Existing background jobs continue. Let them finish before switching to avoid opening a topic with two versions.

- **Cancel switch** discards a pending switch. After switching, choose the previous version on the same page and restart to roll back. Both actions turn off automatic updates. Rolling back does not undo changes to settings or project files.
- Network or verification failures leave the current version in place. A failed startup check restores the working version and disables automatic updates. To recover from a damaged update folder, close all processes, rename the folder as a backup and launch the original version. Retained versions consume disk space.
- Older builds without the updater need a one-time manual upgrade. Source checkouts, source ZIPs, pip installs and isolated mode never auto-update. `--check` and `--demo` do not check for or apply new releases.

### Run from a full checkout

Use Windows 10/11, Python 3.12+ and PowerShell. The scheduler needs only the Python standard library. Try it from the repository root **without installing anything else, signing in or setting API keys**.

```powershell
python -B -X utf8 gosanke.py demo
```

Two simulated brains discuss a bookstore price change using scripted replies. Follow their proposals, peer reviews, the chair's synthesis, the other member's vote and the final report. All seven calls are simulated. The demo skips local settings and credentials and removes its temporary project on exit.

### Choose your team

In the portable folder, use `.\gosanke.cmd` for `gosanke` below. With a local Python installation, install the command with `python -m pip install -e .` or use `python -B -X utf8 gosanke.py`.

- **Already using CLIs?** The recommended default team is Claude Code, Codex and Google Antigravity. Each CLI chooses its own model by default. We recommend Opus for complex deliberation and review with Claude. Run `gosanke web` and select your team under **Settings → Roles & chair**. Install and sign in to only the CLIs you select.
- **Using API keys only?** The two-brain setup below runs without any model CLI or magpie. You can mix interfaces or use different models from one provider.
- **Want a mix?** Add models under **Models & effort** and assign their roles. Start with **2–3 brains and add workers as needed**. Deliberation requires at least two available brains. Workers are optional. Neither roster has a fixed upper limit. Provider limits and call budgets still apply.

### Start with two API models

Replace `MODEL_A` and `MODEL_B` with model IDs available to your accounts. Repeat `--api` for each brain. The first chairs the discussion by default. These commands create local settings and check configuration and local paths offline.

```powershell
gosanke init --api openai-api MODEL_A --api anthropic-api MODEL_B
gosanke doctor --offline
```

Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in the PowerShell window that will run gosanke. These prompts mask input and set the variables for the current process and its children. Keep keys out of command arguments, JSON and briefs.

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'OpenAI key' -AsSecureString)).Password
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Anthropic key' -AsSecureString)).Password
gosanke doctor
```

For these HTTP interfaces, `doctor` checks configuration and the presence of key sources. It cannot verify key validity, model access or balances. For selected CLIs and magpie it can also check login, versions, signatures or model catalogs. It sends no generation requests.

`init` writes `~/.gosanke/config.local.json` by default and stops if local settings already exist. Use `--output team.example.json` to save a new file for manual merging. See [API keys only](#api-keys-only) for custom endpoints, same-provider teams and workers.

### Run a discussion

Choose a trusted project directory. The example uses the current one. `new` creates a topic and prints a call estimate.

```powershell
gosanke new --title "Cache design" --dir "$PWD" --mode discuss --text "Compare two cache invalidation strategies. List risks and verification steps."
```

**Even a discussion can incur charges once started.** Check your team and budget first. Use `run` for the foreground or `start` for the background. The `--run` and `--start` flags on `new` also start immediately.

```powershell
gosanke run "Cache design"
gosanke status "Cache design"
```

For a longer brief, use `--brief issue.md` instead of `--text`. Include the goal, context, constraints, allowed files and acceptance checks. The optional [Claude Code skill](claude-skill/SKILL.md) helps create topics, relay decisions and verify results.

## Models and roles

Put overrides in `~/.gosanke/config.local.json`. A checkout or editable install also reads `config.local.json` at the repository root last. A wheel uses packaged defaults and the home override. Merge examples into any existing local configuration carefully. Set `GOSANKE_NO_LOCAL_CONFIG=1` to isolate the public defaults.

- `models` maps IDs to settings. Give new entries an `interface`. APIs also need a model and a key source. IDs start with a letter or digit, may include `_` and `-`, and must be unique ignoring case, up to 32 characters. `display` is a label.
- `brains` and `workers` are ordered ID lists. They default to `["claude","codex","antigravity"]` and `[]`. Disabled and unlisted entries do not run. A model on both lists shares one `max_calls` allowance. Every call also counts against the topic budget.
- Choose `chair`, `chair_fallback` and `finalizer` from the brains. `reviewers` defaults to `"brains"`. An explicit list can include workers with write access. Current and previous writers cannot review their own task.
- In v2, `labor.enabled` controls requests for help during deliberation. It defaults to false. `max_per_phase` and `max_total` cap these requests. Formal assignments use the roster and capabilities. `--no-labor` clears this topic's worker list and disables assistance.

This local override selects two default brains and changes only the Codex review effort.

```json
{
  "schema_version": 2,
  "brains": ["claude", "codex"], "workers": [],
  "chair": "claude", "chair_fallback": ["codex"],
  "models": {"codex": {"effort": {"review": "xhigh"}}}
}
```

### Who can take tasks

Use **Settings → Roles & chair → Eligible executors** or set `"executors": ["codex"]` in a v2 configuration layer. In this example only Codex can take model assignments. Other brains can still deliberate, chair and review. The separate `reviewers` setting defaults to all brains.

Omit the field to allow all enabled brains and workers by default. Set it to `null` to restore that default. In `work` mode a custom list must include at least one enabled writer with calls available. Plans and reassignments must respect both the list and task capabilities. `executor_order` only prioritizes eligible replacements. Tasks can always go to `human`.

### Six interfaces and reasoning effort

Use a single `effort` such as `"high"` or a stage map such as `{"deliberate":"high","execute":"medium","review":"xhigh","assist":"low"}`. The stages cover deliberation, execution, review and finalization, and temporary assistance. Lookup uses the stage, then `default`. Assistance also falls back to `deliberate`. The same structure works for `model`, `timeout_sec` and `sandbox`. Common levels are `low / medium / high / xhigh / max`. Check model support or leave effort empty. An HTTP 400 is reported without silently dropping fields and retrying.

**Use official clients for subscriptions.** Sign in through Google Antigravity or Claude Code and follow the applicable service terms. Do not relay subscription requests through a reverse proxy or share login credentials with third parties. Run `agy models` to see available models. If Claude appears, you can use it within Antigravity. Choose `claude-cli` to run Anthropic’s Claude Code client.

| `interface` | Capabilities and effort |
|---|---|
| `claude-cli` | Claude Code replies directly with built-in edit tools disabled in read-only stages. Set `readonly_no_shell=true` to also disable Bash. This does not provide OS-level isolation. Use trusted projects only. It receives `--effort` unless empty or `none`. |
| `codex-cli` | Direct `codex exec` and resume use `model_reasoning_effort` and force `service_tier="default"`. Script mode passes `-Effort`. An execution sandbox of `read-only` prevents write assignments. |
| `agy` | Google-signed CLI, serialized across processes. Keep a complete model label or use a base name and `effort`. Map levels with `model_labels` when necessary. Conflicting label suffixes and levels are rejected. |
| `magpie` | `access="text"` uses HTTP without effort fields. New hand-written v2 entries default to `agent` and use `claude -p --bare --effort …` for tools. With `adapter="script"` use levels the script accepts. |
| `openai-api` | Text only. The base URL usually ends in `/v1`. Sends `reasoning_effort`. Map levels with `effort_map` or omit the parameter with `effort_param="none"`. |
| `anthropic-api` | HTTP by default. With effort set, the official endpoint uses `adaptive` and `output_config.effort`. Compatible sites default to `thinking_mode="none"`. For older models use `budget` with `effort_budgets` below `max_tokens`. Explicit `driver="claude-code"` enables tools with `--bare` and `--effort`. |

## API keys only

`init` creates a discussion team with IDs `brain1`, `brain2` and so on. Each generated member is text-only and starts with an empty `share_files` list. The short forms use the official OpenAI Chat Completions and Anthropic Messages endpoints. To try two models from one compatible service, save a sample like this. Replace the URL, model IDs and `MY_KEY` with your service details and the **name of a key environment variable**.

```powershell
gosanke init --api openai-api MODEL_A https://example.invalid/v1 MY_KEY --api openai-api MODEL_B https://example.invalid/v1 MY_KEY --output team.example.json
```

- Supply the base URL only. The driver appends `/chat/completions` or `/v1/messages`. Check the destination before providing a key.
- Repeat `--api` for more brains or add `--worker-api openai-api MODEL_C` for a text worker. Each `--worker-api` adds a worker and enables assistance. Requests for help can cost extra.
- A normal round including wrap-up takes about `3n + 1` calls for `n` available brains including the chair. Expect 7 for two brains, 10 for three, or 16 for five. Skipping peer review gives `2n + 1`. Revisions, retries, assistance, execution and task reviews add calls. Each brain reviews all other proposals for up to four submissions, then two by default. Set `critique_peers` to a positive integer or `"all"` to change the number of proposals per reviewer.
- HTTP members can take `kind="text"` tasks. For file access see the [two APIs plus magpie example](config.local.example.json). Its tool worker requires a local magpie service, Claude Code with `--bare` support and your consent to send tool context to the proxy.

**Authorize source sharing per recipient.** HTTP brains default to an empty `share_files` list. Allow specific project-relative paths such as `["src/cache.py","tests/test_cache.py"]` on the recipient. Filtering covers diffs, new files, repairs and finalization. If no independent local reviewer is available, missing authorization, ambiguous paths or no usable Git diff cause remote pre-review to be skipped. Even an authorized pre-review is advisory. Verify locally and approve before dependent tasks can start, including under `auto`. Briefs and pasted text can reach providers, so remove sensitive content yourself.

## Proxy risks

> **⚠ Public defaults warn and continue. Calls can incur charges or put accounts at risk.** `risk.block=[]`. The six case-insensitive patterns in `risk.warn` cover three categories. Unofficial routes matching `gemini`, `google`, `antigravity` or `vertex` may violate terms of service and lead to permanent suspension. `^auto/` obscures routing and billing. `^openai/` may consume subscription quota.

Checks apply to magpie and unofficial API relays. Official `agy` and direct HTTPS calls to `*.googleapis.com` with your own key are exempt. Dynamic selections are checked again before sending topic content. Check `doctor`, `labor`, the workbench preview, logs, ledger and state for warnings. To block all three categories, add this local setting. Blocks take priority and accumulate across layers. A topic cannot relax them.

```json
{"risk":{"block":["gemini","google","antigravity","vertex","^auto/","^openai/"]}}
```

Choose one source per member. Use [Windows storage](#desktop-keys-and-connection-checks), an environment variable name in `api_key_env` or a DPAPI file in `api_key_dpapi` created with `tools/save-key.ps1`. Keep actual keys out of JSON, URLs and briefs. Plain HTTP is limited to loopback. Claude CLI clears inherited Claude and Anthropic variables and supports an explicit `oauth_token_dpapi`. Failed Codex calls may trigger a bounded, read-only check of the session log tail.

## Local workbench

Run `gosanke web` or the installed `gosanke-observer` launcher. Use `--browser` for the default browser or `--no-open` for server only. The default port is 8770 with an automatic fallback.

1. In **Settings**, edit models, roles, stage effort and budgets. Review changes before saving local defaults for future topics. The server checks the revision, backs up existing settings and replaces the file atomically. New magpie entries created in the UI start in text mode.
2. In **New topic**, choose a recent project or confirm an existing directory by absolute path. Drive roots, system and credential directories are rejected. Write or import a brief, set topic overrides and preview the budget, risks and equivalent command. Choose **Create only** or **Create and start**.
3. **Topic settings** shows the frozen snapshot, current defaults and effective values read-only. Check a pending plan or actual changes before approving, rejecting with feedback or answering. Choose whether to resume. Refresh if the decision is stale or the launch result is unclear.

The server binds only to `127.0.0.1`. Writes require the expected Host, same-origin Origin, a 256-bit random token and allowed actions and fields. Decisions carry a `pending_id`. Writes are deduplicated, CLI and web launches share a lock, and operations go to `audit.jsonl`. The UI cannot inject scripts, replace executables or redirect an existing key to a new endpoint. Keep the port private and grant tools only in trusted projects.

### Desktop keys and connection checks

Open `gosanke.exe` and choose **Settings → Models & effort → Add model**. For OpenAI or Anthropic HTTP models, select Windows storage. Save the model first. In **Connections**, choose **Enter key** and check the full service address in the separate Windows prompt. You can replace or remove the key there. Switching from an environment variable requires entering a key again and leaves the variable intact.

**Check locally** checks configuration and the key source. **Check catalog** authenticates with the saved provider to request model IDs without sending a topic. Some providers omit this endpoint. Catalog access does not prove generation access, pricing or remaining credit. For CLI models, Claude Code and direct Codex check sign-in. Codex scripts check the tools. Antigravity verifies signature and version. magpie checks the default selection against its catalog.

Windows DPAPI protects each key under the current user. Encrypted files live in `~/.gosanke/keys/desktop`. Settings and snapshots contain a random reference bound to the provider interface and endpoint. Other programs running as the same user may still decrypt the data. Re-enter keys after moving to a different user or computer. Removing a key affects topics using that reference and does not revoke it at the provider. Uninstalling leaves keys intact. Browser, source and isolated modes do not provide the Windows prompt.

### Add a model in the workbench

Run `gosanke web` and open **Settings → Models & effort → Add model**. For APIs, set keys in the environment that launches the workbench as described in [Start with two API models](#start-with-two-api-models). Only enter variable names in the form.

1. **Interface**. Choose OpenAI API, Anthropic API, magpie or one of the three local CLIs. New magpie entries are text-only. When duplicating a model, choosing the same interface carries over the model, effort and call limit. Enter the endpoint, key variable and roles separately.
2. **Model & roles**. Keep the generated member ID and optionally add a display name. Enter the provider's model ID for APIs or leave it blank for CLI defaults. For a custom service, use its base URL and check the key variable. Choose one effort level or set it by stage. Select brain, worker, both or neither to register without assigning roles.
3. **Review**. Check capabilities, the four stage settings, risk notices and the resulting roster. The offline check cannot verify login, balance or remote availability. Click **Add to draft** to continue adding models.

For an API-only discussion, add two brains to the same draft and select **Discuss with new brains only**. Check the list before applying. This clears workers from the draft and keeps existing models registered. Alternatively, choose members under **Roles & chair**. Confirm **Review & save** to write local settings. To fetch the model catalog, reopen a saved model and click **Refresh saved models**. This requests a directory without requesting generation.

### Choose exact magpie models

magpie is a gateway. Different routes can offer the same model, so check the full ID.

1. Go to **Settings → Models & effort → Add model** and click **Choose one or more local magpie models**. This reads `http://127.0.0.1:3425/v1/models` on demand without starting inference. For custom addresses or offline setup, use **Enter manually**.
2. Search by model or route. Check **Brain**, **Worker** or both for each model. Searching preserves earlier choices. Select **Next · Review**, check the full IDs and roles, then add them to the draft.
3. In **Roles & chair**, deselect unused defaults. Enable worker assistance if desired. It consumes additional calls. Finish with **Review & save**. New magpie entries in the UI are text-only.

| Example member | Exact route ID | Role |
|---|---|---|
| First brain | `workbuddy/deepseek-v4.1-flash` | Propose and review |
| Second brain | `workbuddy/kimi-k3.1-pro` | Propose and review |
| Optional worker | `raccoon/sn-qwen4-max` | Take assigned text tasks |

![Selecting two participants and one assistant in a sample magpie catalog](docs/assets/catalog-en.png)

The screenshot shows a sample subset. Availability depends on your local catalog. **Each selected row becomes one member** with its own name and call limit. Dual roles share that limit. An unavailable exact ID fails without switching routes. The legacy `pick:deepseek,kimi` rule tries keywords in order to select **one** model. Select two separate rows for two participants.

### Save and switch teams

Under **Settings → Roles & chair**, select brains, workers, executors, task reviewers, chair, fallback chairs and final verifier. Click **Save as team**. For example, save a two-brain discussion team, then add a worker that can edit files and save a second team for development. Save new models to the registry first.

- **One topic**. Pick a team under **New topic → Topic overrides**. Review the roster and estimated calls. The title, brief, budget, mode and approval policy stay unchanged. You can undo the last switch.
- **Future topics**. Selecting a team in Settings changes the draft. Confirm **Review & save** to change defaults. Existing topics keep their snapshots.
- **Manage teams**. Use the pencil icon to rename a team, update it from the draft or delete it. Each member ID uses the current model and effort from the registry. Fix the registry or update the team if a member is missing, disabled, has a zero call limit or has changed interface type.

The workbench keeps `config.local.json.teams.json` beside its local settings. It stores names, roles, IDs and interface types only. Keys, endpoints, scripts, project content and model parameters stay out of this file. Switching teams does not turn on worker assistance or start a model.

## Running and recovering

The public defaults use `work`, which executes an agreed plan. The API setup created by `init` uses `discuss`, which stops at a conclusion. The default `plan` policy waits for approval, `strict` adds approval before each automated task, and `auto` still pauses for scope violations or required local verification. `--fast` normally selects two brains, skips cross-critique and retains voting and independent review. After three revisions by default, unresolved dissent goes to a human.

| Command | Purpose |
|---|---|
| `demo` | Try a simulated discussion in a temporary directory without model access, credentials or local settings. |
| `init --help` | Learn how to create an API team with one `--api` per brain and optional `--worker-api` entries. |
| `new --brains claude,codex --workers helper --set models.codex.effort.review=high` | Add title, project and brief arguments. Use registered IDs. `--members` remains an alias for `--brains`. |
| `list`, `status [topic] --tail 15` | Check phase, calls, absences, settings and pending decisions. Omit the topic for the latest one. |
| `start [topic]`, `run [topic]` | Resume in the background or foreground. Use PowerShell for background launches. |
| `approve topic [note]`, `reject topic "reason"` | Approve the pending action or return a plan or locally reviewed task for revision. |
| `answer topic "text"`, `skip topic` | Answer, arbitrate, add a positive number of calls or skip an eligible task. Replies resume by default. Add `--no-start` to record only. |
| `revive topic [ID]`, `cancel topic` | Clear absences or cancel a topic. |

Topics under `~/.gosanke/topics/` contain the brief (`议题.md`), ledger (`账本.md`), `state.json`, `run.log`, plans, execution and review records, and the conclusion (`结论.md`). Check status and logs before retrying. Execution records Git HEAD and a `git stash create` safety point, excluding untracked files. Snapshots detect changes after the fact. They provide no OS sandbox or automatic rollback.

### v1 compatibility

Existing `members`, `labor.workers` and `labor.exclude` still work. Each layer is normalized before merging. Exclusions become `risk.block`. Keep v1 and v2 role fields in separate files. Legacy worker arrays replace earlier arrays, including disabled and empty cases. Switching an ID to another interface replaces its whole entry. Legacy magpie without a script stays text-only. A missing script never enables built-in tools. Open old topics without rewriting `state.json`. New topics freeze settings at creation while newer security restrictions still apply.

## Offline checks

Run these developer checks from a full checkout. Both ZIPs omit tests and build tools.

```powershell
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 tools/check_release_hygiene.py
```
