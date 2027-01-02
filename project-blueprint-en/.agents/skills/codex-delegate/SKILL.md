---
name: codex-delegate
description: >
  Switches the mode that hands reviews, investigation and implementation to OpenAI's Codex CLI (for Claude Code).
  Use for "let Codex do it", "use up my OpenAI plan" or "save Claude usage". Manual invocation only.
argument-hint: "[on [full | review] | off | status] (defaults to status)"
allowed-tools: Read, Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on --level full), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py on --level review), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py off), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py status), Bash(python3 .agents/skills/codex-delegate/scripts/codex_delegate.py run jobs)
disable-model-invocation: true
---

# Codex Delegate — a mode that routes work to Codex

While it is on, Claude hands reviews, investigation and (at level `full`) implementation to the Codex CLI without being asked each time.
The mode carries over to later sessions, where the SessionStart hook announces the rules. On / off is per repository.

| Installed in | Applies to | Mode record |
| ------------ | ---------- | ----------- |
| A project (`setup.sh <dir> --with codex-delegate`) | That project | `testreport/codex-delegate/` |
| The user environment (`setup.sh --user --with codex-delegate`) | The git repository you are in | `~/.claude/codex-delegate/` (nothing is created in the repository) |

When both are installed, the user environment's copy runs (Claude Code prefers personal skills).

Calls go through OpenAI's official plugin [codex-plugin-cc](https://github.com/openai/codex-plugin-cc). Except for `/codex:rescue` and `/codex:setup`,
its commands run only when the user types them. Turning this mode on is the user's permission for Claude to start them.

When invoked from Codex as `$codex-delegate`, say that this mode is for Claude Code and stop (Codex does not delegate to Codex).

## Branching on the argument

`$D` is `.agents/skills/codex-delegate/scripts/codex_delegate.py`. Run it from the project root.

| Argument | What to do |
| -------- | ---------- |
| `on` / `on full` | Run `python3 $D on --level full` |
| `on review` | Run `python3 $D on --level review` |
| `off` | Run `python3 $D off` and stop routing work to Codex |
| `status` (default) | Run `python3 $D status` and `python3 $D run jobs`; report the mode, setup, counts and running jobs |

Once `on` prints the rules, follow them in this session right away. If it prints `NG:`, the mode is not on: pass the fix on to the user as is
(installing the plugin and `codex login` are done by the user). When it is on, tell the user points 1 and 2 under "Cautions".

## Levels

| Level | Reviews | Investigation | Implementation and fixes | When it fits |
| ----- | ------- | ------------- | ------------------------ | ------------ |
| `full` (default) | Codex | Codex | Codex once the spec is settled; Claude reads the diff and verifies | Saving Claude usage |
| `review` | Codex | Codex | Claude | Adding a second model's eyes without handing over writes |

## How this maps to the plugin's commands

| Plugin (typed by the user) | What Claude runs in this mode |
| -------------------------- | ----------------------------- |
| `/codex:review` | `python3 $D run review [--base <ref>]` |
| `/codex:adversarial-review` | `python3 $D run adversarial-review [--base <ref>] "<focus>"` |
| `/codex:rescue` | `python3 $D run task [--write] [--resume] "<request>"` (for a long request, pass it on standard input with `--prompt-file -`, or write it under `testreport/codex-delegate/` or `output/` and pass `--prompt-file <path>`) |
| `/codex:transfer` | `python3 $D run transfer`, only when the user says they want to continue in Codex |
| `/codex:status` `/codex:result` `/codex:cancel` | `python3 $D run jobs` / `run result [id]` / `run cancel [id]` |

Job records are shared, so a job started either way shows up in both.

## Exit codes

| Code | Meaning | Next step |
| ---- | ------- | --------- |
| 0 | Done | Review: judge each finding. Write task: read the diff and run the verification command |
| 2 | The mode is off, `--write` was used at level `review`, another write task is running, or `--prompt-file` is outside the allowed directories | Do not call Codex another way; Claude does the work or asks the user |
| 3 | Protected files (`.claude/`, `.agents/`, `AGENTS.md` and so on) changed during the run, or a previous write task was interrupted | Show the files and ask the user whether to keep or restore them. For an interrupted task, run `python3 $D recover` to stop Codex and clear it (the user runs `--force`) |
| Other | Codex failed (usage limit, not logged in and so on) | Report the output and continue with Claude |

## Cautions

1. **Code is sent to OpenAI**. Do not turn this on in a project whose code must not leave the company
2. **The `.env` read denial does not apply to Codex here**. The plugin starts Codex with an explicit sandbox, which drops the permission profile in
   `.codex/config.toml` (measured with codex-cli 0.180.0). The request text forbids reading it, but nothing enforces that. Keep real secrets out of the working tree
3. Write tasks run without confirmation (the plugin sets approvals to `never`). The sandbox still blocks the network and writes outside the working tree
4. Running jobs stop when the Claude Code session ends. To stop a write task midway, stop the Bash call that started it.
   `/codex:cancel` and `run cancel` only stop Codex's turn; shell commands it already started keep running (measured with codex-cli 0.180.0). For a write task, the script that started it cleans them up
5. This mode leaves the plugin's review gate (`/codex:setup --enable-review-gate`) off: it runs Codex after every response and drains the limits quickly
6. When installed in a project, the `minimal` profile has no SessionStart hook. Run `/codex-delegate on` in each session
