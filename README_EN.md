# gosanke

English · [简体中文](README.md) · [Design](docs/design.md) · [Roadmap](docs/roadmap.md)

Give at least two models the same brief. Each writes a proposal independently, critiques its peers, and votes on a plan drafted by the chair. Stop at a written conclusion or let the team execute tasks, review changes and request rework. A Python scheduler counts votes and calls, records decisions and resumes interrupted topics.

**Brains** deliberate and make decisions. **Workers** help on request or take assigned tasks. For example, two text-only brains can agree on a fix and assign it to a worker that can edit files. The roster determines roles. The interface determines what each model can do.

## Quick start

Use Windows 10/11, Python 3.12+ and PowerShell. The scheduler uses only the standard library at runtime. The public configuration selects Claude Code, Codex and Google Antigravity. Install and sign in to the CLIs you select. All three `model` values are empty so each CLI picks its own model. The choice is yours; for Claude we recommend Opus, which gives better deliberation and review quality with fewer rework cycles and better overall token efficiency. With API keys only, start with the [HTTP example](#api-keys-only).

From the repository root, run the following commands. You can explore the workbench without starting a topic.

```powershell
python -m pip install -e .
gosanke doctor
gosanke web
```

You can also replace `gosanke` with `python -B -X utf8 gosanke.py` in a checkout. `doctor` checks the records directory, CLI login or version, signatures and selected proxy catalogs without requesting generation. `doctor --offline` checks configuration and local paths only.

```powershell
gosanke new --title "Cache design" --dir "$PWD" --mode discuss --text "Compare two cache invalidation strategies. List risks and verification steps."
gosanke start "Cache design"
gosanke status "Cache design"
```

`new` alone creates a topic. `start`, `run` and the `--start` or `--run` flags can incur charges. Replace the current directory with your project directory as needed. For a longer brief, use `--brief issue.md` instead of `--text`. Include the goal, context, constraints, allowed files and acceptance checks. The optional [Claude Code skill](claude-skill/SKILL.md) helps create topics, relay decisions and verify results.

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

| `interface` | Capabilities and effort |
|---|---|
| `claude-cli` | Claude Code can read, edit and run commands. It receives `--effort` unless empty or `none`. |
| `codex-cli` | Direct `codex exec` and resume use `model_reasoning_effort` and force `service_tier="default"`. Script mode passes `-Effort`. An execution sandbox of `read-only` prevents write assignments. |
| `agy` | Google-signed CLI, serialized across processes. Keep a complete model label or use a base name and `effort`. Map levels with `model_labels` when necessary. Conflicting label suffixes and levels are rejected. |
| `magpie` | `access="text"` uses HTTP without effort fields. New hand-written v2 entries default to `agent` and use `claude -p --bare --effort …` for tools. With `adapter="script"` use levels the script accepts. |
| `openai-api` | Text only. The base URL usually ends in `/v1`. Sends `reasoning_effort`. Map levels with `effort_map` or omit the parameter with `effort_param="none"`. |
| `anthropic-api` | HTTP by default. With effort set, the official endpoint uses `adaptive` and `output_config.effort`. Compatible sites default to `thinking_mode="none"`. For older models use `budget` with `effort_budgets` below `max_tokens`. Explicit `driver="claude-code"` enables tools with `--bare` and `--effort`. |

## API keys only

This local configuration needs no CLI login. Set both key variables in the environment where you launch gosanke. Substitute model IDs available to your accounts and start a magpie service with a matching model. `pick:` tries keywords in order against the current catalog. Without a proxy, set `workers` to `[]` and disable `labor.enabled`.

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

All three entries here are text-only. Use `--mode discuss` or `kind="text"` tasks. HTTP models cannot take `read`, `write` or `requires_commands` tasks. For a worker that edits files, see [config.local.example.json](config.local.example.json). Set `access="agent"`, install Claude Code with `--bare` support and make sure you trust the proxy with tool context. The built-in driver refuses to fall back to a normal signed-in session.

**Authorize source sharing per recipient.** HTTP brains default to an empty `share_files` list. Allow specific project-relative paths such as `["src/cache.py","tests/test_cache.py"]` on the recipient. Filtering covers diffs, new files, repairs and finalization. If no independent local reviewer is available, missing authorization, ambiguous paths or no usable Git diff cause remote pre-review to be skipped. Even an authorized pre-review is advisory. Verify locally and approve before dependent tasks can start, including under `auto`. Briefs and pasted text can reach providers, so remove sensitive content yourself.

## Proxy risks

> **⚠ Public defaults warn and continue. Calls can incur charges or put accounts at risk.** `risk.block=[]`. The six case-insensitive patterns in `risk.warn` cover three categories. Unofficial routes matching `gemini`, `google`, `antigravity` or `vertex` may violate terms of service and lead to permanent suspension. `^auto/` obscures routing and billing. `^openai/` may consume subscription quota.

Checks apply to magpie and unofficial API relays. Official `agy` and direct HTTPS calls to `*.googleapis.com` with your own key are exempt. Dynamic selections are checked again before sending topic content. Check `doctor`, `labor`, the workbench preview, logs, ledger and state for warnings. To block all three categories, add this local setting. Blocks take priority and accumulate across layers. A topic cannot relax them.

```json
{"risk":{"block":["gemini","google","antigravity","vertex","^auto/","^openai/"]}}
```

Use an environment variable name in `api_key_env` or a Windows DPAPI file in `api_key_dpapi` created with `tools/save-key.ps1`. Keep actual keys out of JSON, URLs and briefs. Plain HTTP is limited to loopback. Claude CLI clears inherited Claude and Anthropic variables and supports an explicit `oauth_token_dpapi`. Failed Codex calls may trigger a bounded, read-only check of the session log tail.

## Local workbench

Run `gosanke web` or the installed `gosanke-observer` launcher. Use `--browser` for the default browser or `--no-open` for server only. The default port is 8770 with an automatic fallback.

1. In **Settings**, edit models, roles, stage effort and budgets. Review changes before saving local defaults for future topics. The server checks the revision, backs up existing settings and replaces the file atomically. New magpie entries created in the UI start in text mode.
2. In **New topic**, choose a recent project or confirm an existing directory by absolute path. Drive roots, system and credential directories are rejected. Write or import a brief, set topic overrides and preview the budget, risks and equivalent command. Choose **Create only** or **Create and start**.
3. **Topic settings** shows the frozen snapshot, current defaults and effective values read-only. Check a pending plan or actual changes before approving, rejecting with feedback or answering. Choose whether to resume. Refresh if the decision is stale or the launch result is unclear.

The server binds only to `127.0.0.1`. Writes require the expected Host, same-origin Origin, a 256-bit random token and allowed actions and fields. Decisions carry a `pending_id`. Writes are deduplicated, CLI and web launches share a lock, and operations go to `audit.jsonl`. The UI cannot inject scripts, replace executables or redirect an existing key to a new endpoint. Keep the port private and grant tools only in trusted projects.

## Running and recovering

`work` executes an agreed plan. `discuss` stops at a conclusion. The default `plan` policy waits for approval, `strict` adds approval before each automated task, and `auto` still pauses for scope violations or required local verification. `--fast` normally selects two brains, skips cross-critique and retains voting and independent review. After three revisions by default, unresolved dissent goes to a human.

| Command | Purpose |
|---|---|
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

```powershell
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 tools/check_release_hygiene.py
```
