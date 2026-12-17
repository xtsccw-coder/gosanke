# gosanke

**English** | [简体中文](README.md)

**gosanke** is a zero-dependency Python CLI orchestrator that runs **Claude Code**, **OpenAI Codex CLI**, and **Google Antigravity CLI** as peer agents on a shared engineering topic: blind independent proposals → cross-critique → chair synthesis → voting & escalation → scoped task execution → independent cross-review → final verification, paired with a read-only local web observer (`gosanke web`).

See [docs/design.md](docs/design.md) (Chinese) for full architectural notes.

## Why gosanke?

- **End-to-end closed loop**: Unlike debate-only tools (e.g. `agent-discussion`), `gosanke` covers deliberation, structured voting, plan validation, scoped execution, cross-model code review, bounded rework, and independent finalization.
- **Deterministic neutral orchestrator**: Unlike ledger-only frameworks (e.g. `Cahoots`), phase transitions, vote tallying, per-phase session isolation, pre-execution snapshots, and scope circuit breakers are deterministic Python stdlib code—zero extra model tokens and no host bias.
- **File-first & crash-resumable**: Every prompt, response, diff, review, and state transition is persisted to disk as Markdown/JSON so long runs can pause for human decisions and resume cleanly across restarts.

## Platform & Requirements

- **Operating System**: **Windows only (Windows 10 / 11)** at present. `gosanke` relies on Windows named mutexes (`CreateMutexW` for per-topic and cross-topic locks), job-object breakaway (`CREATE_BREAKAWAY_FROM_JOB`), Windows Authenticode signature verification (`Get-AuthenticodeSignature`), and PowerShell (`Import-Clixml` DPAPI / process management). Running on non-Windows platforms exits cleanly with an informative message.
- **Python**: Python **3.12+** using the **standard library only** (zero third-party runtime dependencies).
- **Official Member CLIs** (at least 2 installed and signed in):
  - **Claude**: Official Claude Code CLI (`claude -p`, resolved in order: existing configured `exe` → `PATH` → `~/.local/bin/claude.exe`)
  - **Codex**: Official OpenAI Codex CLI (`codex exec`, resolved in order: existing configured `exe` → `PATH` → Microsoft Store `OpenAI.Codex`)
  - **Antigravity**: Official Google Antigravity CLI (`agy.exe -p`, Authenticode-verified as `O=Google LLC` before every call)

## Installation & Quick Start

```powershell
# Install CLI entry points from the repository root
pip install -e .
# Or non-editable install:
# pip install .

# 1. Check Python, record_root writability, local CLIs, and optional labor workers
#    (creates/probes record_root and invokes local CLI --version / auth status; makes no LLM requests)
gosanke doctor

# 2. Optional: create your local machine overrides (gitignored)
#    - Source checkout / editable install (pip install -e .): copy to <repo>\config.local.json (or ~\.gosanke\config.local.json)
#    - Non-editable wheel install (pip install .): place overrides in ~\.gosanke\config.local.json
Copy-Item config.local.example.json config.local.json

# 3. Create a topic and launch in the background (run in PowerShell to break away from host job objects)
gosanke new --title "Implement feature X" --dir "D:\path\to\project" --brief "issue.md" --start

# 4. Inspect progress in CLI or open the read-only local observer UI
gosanke status
gosanke web

# 5. Approve the voted plan to begin execution
gosanke approve "Implement feature X"
```

You can also run directly from a source checkout via `python -B -X utf8 gosanke.py <command>` or `gosanke.cmd`.

If you use Claude Code, copy `claude-skill\SKILL.md` to `~/.claude/skills/gosanke/SKILL.md` to let your interactive session act as a broker for topic creation, approvals, and final verification.

## Workflow & Core Safeguards

```text
propose (parallel, blind) -> critique (parallel) -> synthesize (chair) -> vote (peers)
   |- unanimous agree -> human approve (policy=plan) -> execute -> cross-review -> rework if fail
   |- amend / dissent -> chair revises (up to max_revisions=3)
   '- dissent after limit -> human escalation
-> finalize (chair or dedicated finalizer) -> done
```

- **Presets & Policies**:
  - `--mode work` (default) or `--mode discuss` (decision only, no edits).
  - `--policy plan` (default, approve plan before execution), `auto` (autonomous except on safety/scope violations, budget, or member shortages), or `strict` (approve plan and every automated task).
  - `--fast` / `--preset fast`: 2-member fast track (defaults to chair + its default reviewer, skipping cross-critique while preserving voting and post-execution cross-review). Single-member runs are rejected (`>= 2` members always required).
- **True Blind Isolation & Per-Phase Sessions**:
  - `propose` prompts omit the ledger and topic directory; absent notices and warnings are buffered until the entire parallel round finishes.
  - Deliberation phases share a per-member `deliberate:<member>` session; each task gets its own `execute:<task_id>:<member>` session (reused only for its own rework/JSON repair); every `review` and `finalize` starts a fresh session.
- **Scope Circuit Breaker & Pre-Execution Git Safe Point (No Auto-Rollback)**:
  - Before and after every call, `gosanke` snapshots the target project (Git status + SHA-1 hashes, or file walk for non-Git projects). It **never auto-rolls back** user files.
  - Under `--policy auto`, any project modification during a read-only phase pauses with `scope_violation`; out-of-scope edits during `execute` are reviewed first by an independent reviewer and then paused before any subsequent task or rework.
  - Before execution begins in a Git repo, `gosanke` records `HEAD` and a non-destructive `git stash create` dangling snapshot SHA in the ledger (without touching working tree, index, or `git stash list`).
- **Chair Audit Trail & Dedicated Finalizer**:
  - Plans and final conclusions record decided items, open disagreements, items to verify, and ground-truth participating/absent members injected by the orchestrator.
  - `--finalizer <member>` lets a different member perform independent final verification instead of the chair.

## CLI Reference

| Command | Description |
|---|---|
| `gosanke new --title T --dir D (--brief F \| --text S) [options]` | Create a topic (`--mode`, `--policy`, `--fast`, `--preset`, `--chair`, `--finalizer`, `--members`, `--no-critique`, `--no-labor`, `--max-calls`, `--set k=v`, `--start`/`--run`) |
| `gosanke start [topic]` / `gosanke run [topic]` | Advance in background / foreground until human input or completion |
| `gosanke status [topic] [--tail N]` | Show phase, call counts, config diffs, tasks, pending actions, and ledger tail |
| `gosanke list` | List all topics in `record_root` |
| `gosanke approve <topic> [note]` | Approve a plan, task start, human task completion, or scope violation continuation |
| `gosanke answer <topic> "<text>"` | Answer chair questions, resolve escalations (`A`/`B`/custom), instruct blocked tasks, `"重试"` to retry absent members, or positive integer to extend budget |
| `gosanke reject <topic> "<reason>"` | Reject a pending plan for revision |
| `gosanke skip <topic>` | Skip a blocked, pending-approval, scope-paused, or human task |
| `gosanke revive <topic> [member]` | Clear absent flags (and release member waits once `>= 2` members are available) |
| `gosanke cancel <topic>` | Cancel a topic |
| `gosanke doctor` | Probe `record_root` writability, check local member CLIs (`--version`/`auth status`), and probe configured optional labor workers (no LLM calls) |
| `gosanke labor` | Show configured optional labor workers |
| `gosanke web [--port 8770] [--browser\|--no-open]` | Launch the read-only local web observer |

## Layered Configuration (`config.json` + `config.local.json`)

Configuration merges in four layers:

1. **Repository defaults**: `config.json` in a source checkout, or packaged `gosanke/config.default.json` when installed from a wheel (isolated from unrelated files in `site-packages`).
2. **Machine-local overrides (gitignored)**: `~/.gosanke/config.local.json`, plus `<repo>/config.local.json` in source/editable checkouts (non-editable wheel installs read `~/.gosanke/config.local.json` only; set `GOSANKE_NO_LOCAL_CONFIG=1` for process-wide isolation).
3. **Per-topic frozen snapshot**: `<topic>/config.snapshot.json` captured at topic creation so resumed topics keep consistent models/timeouts/budgets while surfacing global config diffs in `status` and logs.
4. **Per-topic overrides**: `<topic>/config.json` (`--set` / CLI flags). Security constraints (`labor.exclude`, `antigravity.verify_signature`, `antigravity.serial`, `min_interval_sec`) are tightened at every merge layer and on legacy snapshot-less topics so they can never be weakened.

Key configuration notes:
- **Models are user-chosen**: Model fields default to empty strings (inheriting each CLI's own default). For Claude, **Opus is recommended** for higher deliberation/review quality and fewer rework cycles.
- **Codex adapter**: Defaults to `"adapter": "exec"`, invoking official `codex exec --json` directly (no external wrapper scripts required). Advanced users may opt into `"adapter": "script"` (with custom `task_script` and optional local gateway) in `config.local.json`.
- **Optional labor workers**: Disabled by default (`"labor.enabled": false`). Users can optionally enable OpenAI-compatible HTTP endpoints (API key via `api_key_env` or Windows DPAPI via `tools\save-key.ps1` → `~/.gosanke/keys/<name>.xml`) or a local proxy worker (`magpie`) in `config.local.json`.

## Official CLI Policy & Disclaimer

- **Official CLIs only**: `gosanke` invokes each provider strictly through its own official local CLI (`claude -p`, `codex exec`, `agy -p` with `O=Google LLC` Authenticode verification).
- **Credential isolation & file-access boundaries**: By default, `gosanke` does **not** read, extract, copy, forward, or proxy login cookies, OAuth tokens, or session credentials (`~/.gemini` is never touched; `~/.codex` and `~/.claude` are never modified). Inherited `CLAUDE*`/`ANTHROPIC*` env vars are stripped before calling `claude` to avoid unintended API billing; `agy` is serialized across processes with a minimum cooldown interval; `labor.exclude` blocks `gemini`, `google`, `antigravity`, `vertex`, `^auto/`, and `^openai/` patterns by default. Two narrow, explicit behaviors exist:
  1. **Opt-in user-configured DPAPI token**: Only if the user explicitly configures `members.claude.oauth_token_dpapi` in `config.local.json`, `gosanke` decrypts that user-specified Windows DPAPI file and passes `CLAUDE_CODE_OAUTH_TOKEN` exclusively to the `claude` subprocess.
  2. **Read-only Codex failure log lookup**: Only after a failed Codex call, `gosanke` reads a bounded tail window (at most 256 KiB / 60 lines, read-only) of `~/.codex/sessions/**/rollout-*<sid>.jsonl` solely to identify quota exhaustion or root error messages, without ever modifying `~/.codex`.
- **Terms of Service responsibility**: Provider Terms of Service and automation policies may change at any time. Users are solely responsible for ensuring their usage complies with each provider's terms and bear all associated quota or account risks.

## Read-Only Web Observer (`gosanke web`)

`gosanke web` (or `gosanke-observer` / `pythonw observer.pyw`) serves a stdlib-only local dashboard on `127.0.0.1` (default port `8770`), opening in Edge/Chrome app mode and exiting cleanly when the window closes. It validates `Host` headers against DNS rebinding, enforces `GET`/`HEAD` only (`405` on writes), restricts file reads to allowlisted topic artifacts, and supports a bilingual CN/EN toggle.

## Offline Testing

All unit tests run completely offline using mock members/workers without calling real models or consuming quota:

```powershell
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 tools/check_release_hygiene.py
```

## Known Limitations

- Windows-only (see Platform & Requirements).
- Task execution is intentionally serial (no `git worktree` parallel execution yet).
- Scope violations pause execution under `auto` policy without auto-rollback.
- Cost estimates are only reported by Claude Code CLI; Codex and Antigravity report call counts and durations.
