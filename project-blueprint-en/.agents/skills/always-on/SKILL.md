---
name: always-on
description: >
  Prepares and monitors the always-on agent runner, which keeps starting short runs in response to events (requests, timers, requirement memos, PR comments and CI failures, PROGRESS.md).
  Use when the user wants an agent that is always on, wants to queue requests and have them handled in order, wants periodic checks, or wants work to continue while they are away. Manual invocation only.
argument-hint: "[setup | status | stop] (default: setup)"
allowed-tools: Read, Glob, Grep, Edit, Write, Bash(python3 .agents/skills/always-on/scripts/always_on.py init), Bash(python3 .agents/skills/always-on/scripts/always_on.py status), Bash(python3 .agents/skills/always-on/scripts/always_on.py timer list), Bash(python3 .agents/skills/always-on/scripts/always_on.py outbox), Bash(python3 .agents/skills/always-on/scripts/always_on.py logs), Bash(python3 .agents/skills/always-on/scripts/always_on.py run --dry-run), Bash(python3 .agents/skills/always-on/scripts/always_on.py run * --dry-run), Bash(claude --version), Bash(codex --version), Bash(codex login status), Bash(gh auth status)
disable-model-invocation: true
---

# Always On — an agent that keeps working in response to events

The agent is not running all the time. What stays up is the runner (a small Python process); it starts a short "run" of
`claude -p` (or `codex exec`) only when an event arrives in the inbox. Nothing is spent on tokens while it is idle.
The layout follows the five primitives in Anthropic's "Building always-on agents": event inbox, timers, memory, permissions and outbox.

How this differs from a team (`TEAM_PJM.md` and the like): a team starts subtasks inside one session and stops when that session ends.
This skill's runner keeps going outside any session and starts a new run for each batch of events. A run is free to use skills and subagents.

**Do not launch the runner inside this session.** It is a process that stays up for days, and its lifetime does not match a session's.
The only commands this skill may run without asking are the ones that read state (`status` / `timer list` / `outbox` / `logs`), `init`, and a `run` that ends in `--dry-run`.
The user runs `start` / `resume` / `stop`, `send`, `answer` and `timer add`.

## Layout

| Part | Location | Role |
| ---- | -------- | ---- |
| Runner | `.agents/skills/always-on/scripts/always_on.py` | Stays up and hands batches of events to a run (standard library only; Python 3.9+) |
| Inbox | `testreport/always-on/inbox/` | One file per event. Processed events go to `done/`, the ones that could not be processed to `failed/` |
| Timers | `testreport/always-on/timers.json` | Schedules and the follow-ups a run books for itself |
| Memory | `output/always-on/memory/` | `instructions.md` (the user's instructions) / `index.md` / `reported.md` (already reported) / `notes/` / `progress/` |
| Questions | `testreport/always-on/pending/` | Questions waiting for a human decision, with the session id to resume |
| Outbox | `testreport/always-on/outbox/` | Reports from runs. The ones delivered by the notification command move to `sent/` |
| Log | `testreport/always-on/runs.jsonl` | Runs, waits and notifications (with API-equivalent cost or token counts) |

What arrives in the inbox:

| Source | Trigger | Treated as |
| ------ | ------- | ---------- |
| `send "<request>"` | The user queues it with the command | A request from the user |
| Timers | A schedule from `timer add` / a follow-up booked by a run | A schedule is a user request; a follow-up is a note to self |
| `requirements` | A file was added or changed under `input/requirements/` | A user request (the path is passed, not the body) |
| `github` | CI failed, or a comment or review arrived, on one of your open PRs (checked with `gh` every 5 minutes) | External data. Bodies are imported only for OWNER / MEMBER / COLLABORATOR and the accounts named in `--github-trust` |
| `progress` | `output/tasks/PROGRESS.md` exists (every 60 minutes; not fired while the file is unchanged since the last time) | Advance the first item under the next steps |

What the runner does:

1. Hands the pending events to one run, in arrival order (up to 20). Every run gets `instructions.md`, `index.md` and the tail of `reported.md` in its prompt
2. A run ends with a report block (`notify` / `question` / `followups` / `memory`). The runner reads it and updates the outbox, questions, timers and memory.
   Notes (lines starting with `[external]`) and follow-ups left by a run that saw an external event stay marked as external in later runs
3. When a human decision is needed, the run asks a question and ends. When `answer <id> "<answer>"` arrives, the same session continues with `--resume` (`codex exec resume` for Codex)
4. On a usage limit it waits until the reset time (read the same way as `/limit-resume`). Other failures are tried twice, then the events move to `failed/` and a report is sent
5. Brakes: runs per hour (default 12), notifications per hour (default 6), follow-ups a single run may book (5, between 5 minutes and 30 days), total timers (100)

## Branching by argument

| Argument | What to do |
| -------- | ---------- |
| `setup` (default) | Go through "Setup" below to the end and hand over how to start |
| `status` | Read the output of `status` / `outbox` / `logs` and report the runner state, inbox, open questions, failures, undelivered reports and the next step |
| `stop` | Have the user run `python3 .agents/skills/always-on/scripts/always_on.py stop`, and tell them that `resume` picks it up again |

## Setup

Work through these in order.

1. **Billing check**: confirm with the user the same three points as step 1 of `/limit-resume` (usage credits, API keys or another auth target, `apiKeyHelper`).
   Because the runner stays up, running on pay-per-use without noticing costs more here
2. **CLI check**: `claude --version` (or `codex --version`). For the GitHub source, `gh auth status`
3. **Memory skeleton**: run `python3 .agents/skills/always-on/scripts/always_on.py init`, then write `output/always-on/memory/instructions.md` with the user.
   State the role being delegated, what is allowed, what is not, and the reporting policy, briefly and concretely. The runner does not start while this file is missing
4. **Permission check**: the default `dontAsk` refuses anything that is not in allow. Check that the commands the delegated work needs (tests, lint, `git commit`, ...) are in the
   allow list of `.claude/settings.json` or `.claude/settings.local.json`, and propose additions if not (change the file only with the user's consent).
   Memory writes are done by the runner from the report block, so they need no permission
5. **Choose the sources**: all three are on by default. Leave out the ones you do not use with `--sources` (for example `--sources requirements,progress`). `send` and timers always work
6. **Dry run**: run `python3 .agents/skills/always-on/scripts/always_on.py run --dry-run` and confirm there are no `NG:` lines (one makes the exit code 2).
   When you add options, always keep `--dry-run` at the end
7. **Hand over how to start**: show the user "Usage" below and finish

## Usage

From the project root, paste the commands below as they are. Running it with no arguments (`python3 .agents/skills/always-on/scripts/always_on.py`) prints the same list.

```bash
# Once, at the beginning
python3 .agents/skills/always-on/scripts/always_on.py init
python3 .agents/skills/always-on/scripts/always_on.py run --dry-run

# Start / see where things stand
python3 .agents/skills/always-on/scripts/always_on.py start
python3 .agents/skills/always-on/scripts/always_on.py status

# Ask for something (change only what is inside "...")
python3 .agents/skills/always-on/scripts/always_on.py send "your request here"

# Read reports / answer a question (<id> is shown by status)
python3 .agents/skills/always-on/scripts/always_on.py outbox --ack
python3 .agents/skills/always-on/scripts/always_on.py answer <id> "your answer here"

# Ask on a schedule / once, later
python3 .agents/skills/always-on/scripts/always_on.py timer add --every 24h "your request here"
python3 .agents/skills/always-on/scripts/always_on.py timer add --in 2h "your request here"
python3 .agents/skills/always-on/scripts/always_on.py timer list

# Stop / stop at once / pick up where it stopped
python3 .agents/skills/always-on/scripts/always_on.py stop
python3 .agents/skills/always-on/scripts/always_on.py stop --now
python3 .agents/skills/always-on/scripts/always_on.py resume

# See what happened
python3 .agents/skills/always-on/scripts/always_on.py logs
```

To avoid typing that every time, give it a short name (paste once into the shell; put it in `~/.zshrc` to keep it). After that: `ao start` / `ao send "..."` / `ao status` / `ao stop` / `ao resume`.

```bash
alias ao='python3 .agents/skills/always-on/scripts/always_on.py'
```

In the table below, `$A` stands for `.agents/skills/always-on/scripts/always_on.py`.

| To | Command | Notes |
| -- | ------- | ----- |
| Start | `python3 $A start` | Stays up in the background. Output goes to `testreport/always-on/runner.log`. It survives closing the terminal |
| Ask for something | `python3 $A send "<request>"` | Works while the runner is down (processed when it next runs) |
| Ask on a schedule | `python3 $A timer add --every 24h --at <YYYY-MM-DDTHH:MM> "<request>"` | `--in 2h` for a one-off. `timer list` lists, `timer rm <id>` removes |
| See where things stand | `python3 $A status` | Shows up / running / waiting / stopped and the next step |
| Read reports | `python3 $A outbox --ack` | Delivered automatically when a notification command is set |
| Answer a question | `python3 $A answer <id> "<answer>"` | The id is in `status` and in the question's notification. The session that asked continues |
| Stop | `python3 $A stop` | Stops once the run in progress ends. `stop --now` stops at once |
| Resume | `python3 $A resume` | Carries over the inbox, open questions and timers |
| See what happened | `python3 $A logs` | Runs, waits and notifications |

Rules for stopping and resuming:

- `stop` deletes nothing. The inbox, timers, memory and open questions are kept. The events of a run stopped with `stop --now` go back to the inbox and run again on resume (so write delegated work to be idempotent)
- After `stop`, use `resume`, not `start`. `start` and a foreground `run` refuse while STOP exists (so `stop` keeps working under something that restarts the runner automatically)
- A schedule that came due while the runner was down fires once on resume (not once per missed interval)
- After a reboot, run `start` (`resume` if it had been stopped with `stop`). To start it at login, call `run` from launchd / systemd
- Launch options (`--agent`, `--notify-cmd`, ...) are passed on every `start` / `resume`. They are not saved

Main options of `start` / `resume` / `run`:

| Option | Default | Use |
| ------ | ------- | --- |
| `--agent claude\|codex` | `claude` | Agent to run |
| `--permission-mode` | `dontAsk` | Claude Code permission mode. `bypassPermissions` is refused (not used with Codex) |
| `--sources` | `requirements,github,progress` | Event sources. Empty for `send` and timers only |
| `--notify-cmd "<cmd>"` | none | Delivers reports with `<cmd> <message>` (e.g. `terminal-notifier -message`). Without it they stay in the outbox |
| `--max-runs-per-hour` / `--max-notify-per-hour` | `12` / `6` | Brakes against runaway loops and over-notifying |
| `--github-trust <login,...>` | none | Accounts whose comment bodies are imported (a review bot, for example) |
| `--once` | off | Exit once the pending events are processed (for `run --once` from cron) |

When something is wrong:

| Symptom | Where to look |
| ------- | ------------- |
| `start` fails | The `ERROR:` lines and the end of `runner.log`. Redo the preflight with `run --dry-run` |
| A request is not processed | The first line of `status` (stopped, waiting for a limit, run-rate cap). `wait` entries in `logs` |
| A run fails | `outcome` and `tail` in `logs`. If `dontAsk` refused something, allow is missing an entry (setup step 4) |
| A report does not arrive | `outbox`. When the notification command fails the report stays queued and is retried on the next pass |
| The same thing is reported again and again | Whether `output/always-on/memory/reported.md` is readable, and the reporting policy in `instructions.md` |

## Report (status)

```markdown
## always-on status
- Runner: <up | stopped (STOP exists) | waiting for a limit (until <time>)>
- Inbox: N pending / N failed (ids and the gist of the tail in runs.jsonl)
- Open questions: <id and question> ("none" if there are none)
- Undelivered reports: N (gist)
- Next step: <answer a question / deal with failed events / revise instructions.md / nothing>
```

## With Codex

- `--agent codex` uses `codex exec`. Permissions follow `.codex/config.toml` (the runner passes no dangerous flags)
- Questions and resuming work the same way as with Claude Code (`question` in the report block → `codex exec resume <thread_id>`)
- Codex's limit message wording has not been verified on the real CLI. When no reset time can be read, the runner waits with exponential backoff

## Rules

- Do not delegate irreversible operations (push, merge, publish, delete, deploy) to a run. A run prepares; a person does the rest after reading the report. `ask` rules act as refusals in an unattended run
- The inbox and the state live where the agent can write. An event's `trust` is a hint to the model, not an enforcement boundary.
  The boundary is the permission mode, deny rules and hooks. So do not widen permissions to make delegation "easier"
- Do not widen `--github-trust` to import comment bodies from outside accounts. Add only accounts whose content you can vouch for
- Only `instructions.md` enters the prompt as instructions. The notes index, the already-reported list and event bodies are passed as data inside tags that carry a per-run nonce
- Start quiet. Begin the reporting policy in `instructions.md` with "failures and decisions only" and add more if that is not enough
- A run cannot rewrite `instructions.md`. The user changes the policy; a run's suggestions arrive in its report
- Do not put secrets in requests or reports (they remain in `runs.jsonl` and `reported.md`)

The official `defer` (holding a tool call from a hook) is not used. `AskUserQuestion` is not offered to the model in a plain `claude -p` run;
it needs a separate receiver (a permission host). The `question` in the report block gives both agents the same flow: ask and end, then resume on the answer.
