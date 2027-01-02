# Project Blueprints

**A template for standing up Claude Code and Codex as a development harness.**

It carries a single requirement note through PRD, design, task breakdown, implementation and review.
Instructions, skills, subagents, guardrails and a validation gate arrive together and work as soon as they are copied.
Nothing here is tied to a language or a framework. Use Claude Code or Codex alone, or both as equals.

[Site](https://froggugugugu.github.io/project-blueprints/en/) ·
[日本語](README.md) ·
[Constitution](constitution.md) ·
[Changelog](CHANGELOG.md)

![Five-line quickstart demo](.github/demo/quickstart.gif)

---

## What this is

- A scaffold that sets up an **AI-collaborative working environment** in one command at the start of a project
- Decisions a person must make (tech choices, quality bars, policies) are collected in the 13 sections of `project-config.md`
- What the model produces and maintains (`docs/`, `output/`, `testreport/`) stays separate, as generated content
- The Japanese mirror `project-blueprint/` and the English mirror `project-blueprint-en/` share the **same structure**

**What it is not**: an application starter. There is no React, no FastAPI, no Rails.
What ships is the instructions and mechanisms handed to Claude Code and Codex, so the target project can use any stack.
It can also be added to an existing project later.

---

## Five lines to run it

```bash
git clone https://github.com/froggugugugu/project-blueprints.git
cd project-blueprints
bash project-blueprint-en/setup.sh /path/to/your-project   # Japanese: project-blueprint/setup.sh
cd /path/to/your-project
claude          # or codex (trust the project on first run, then review and trust the hooks with /hooks)
```

| Agent | What you get | Good for |
| --- | --- | --- |
| `--agent both` (default) | The shared core `.agents/` + `.claude/` + `.codex/` | Using both, or weighing a switch |
| `--agent claude` | `.agents/` + `.claude/` | Claude Code only |
| `--agent codex` | `.agents/` + `.codex/` | Codex only |

Skills, hooks and rules have a single source under `.agents/`, read by both agents. `.claude/` and `.codex/` are thin adapters
fitted to each agent (settings, hook registrations, deny rules, subagent definitions).

| Profile | What you get | Good for |
| --- | --- | --- |
| `--profile minimal` | 5 skills / 2 agents / 2 hooks | Trying it out, or adding the smallest useful piece to an existing project |
| `--profile standard` | All skills, agents and hooks; no teams or workflows | Running the whole lifecycle solo |
| `--profile full` (default) | Everything | Using the multi-agent formations as well |

### Three entries are enough to start

```markdown
## §1. Project Basics
Name: MyApp
Summary: Internal inventory management

## §2. Tech Stack
- Python 3.13 / FastAPI

## §3. Commands
- test: pytest
- lint: ruff check .
```

The remaining ten sections can stay empty. Fill them in when a skill needs them.

```text
/plan design the stocktaking feature      # Claude Code
$plan design the stocktaking feature      # Codex
```

That alone reads `project-config.md` and writes a structured design document into `output/`.

---

## Skill order and quality gates

The order is fixed, with five points where a human can stop and correct the work.
You do not have to use all of them. One skill on its own is a valid way to start.

| # | Skill | Role | Gate |
| --- | --- | --- | --- |
| 1 | `/brainstorm` | Socratic questions that give a vague request its shape (read-only) | |
| 2 | `/prd` | Turns the note into a PRD. Specification first, technology later | 🚏 PRD |
| 3 | `/architecture` | System structure and the allowed direction of dependencies | 🚏 Design |
| 4 | `/plan` | Breaks the design into tasks and fixes the order of work | 🚏 Task breakdown |
| 5 | `/implementing-features` | Test-driven implementation. It also owns `docs/` and `project-config.md` updates | 🚏 Implementation |
| 6 | `/code-review` `/security-scan` `/legal-check` `/e2e-testing` `/performance` `/refactoring` | Verification in a fresh context | 🚏 Verification |

Auxiliary skills: `/ui-ux-design`, `/hig-compliance`, `/design-system-audit`, `/adr`, `/review-fix`, `/harness-refine`, `/limit-resume`.
Optional feature (not installed by default; `setup.sh --with always-on`): `/always-on` — an always-on runner that keeps starting short runs on events (requests, timers, requirement memos, PR comments / CI failures, PROGRESS.md).
Optional feature (not installed by default; `setup.sh --with codex-delegate`): `/codex-delegate` — a mode in which Claude Code routes reviews, investigation and implementation to the Codex CLI through OpenAI's official plugin. With `setup.sh --user --with codex-delegate` it goes into `~/.claude` and works in git repositories without the harness too.
The last one is a meta-skill that diagnoses and strengthens the harness itself.

---

## What is in the box

```text
 2 guides    AGENTS.md (tool-agnostic rules, read directly by Codex) + CLAUDE.md (Claude Code-specific, imports AGENTS.md)
 2 adapters  .claude/ (settings.json, agents, teams) / .codex/ (config.toml, hooks.json, rules, agents). The source is the shared .agents/
18 skills    ideation, design, implementation, review, security, legal, performance, refactoring
             long detail moves into references/ (20 files) so SKILL.md keeps only the procedure
 9 agents    explorer / researcher / planner / security-reviewer / performance-analyst /
             doc-synchronizer / doc-writer / test-writer / verifier (spec conformance before completion). The Codex versions are generated from the same definitions
 6 teams     TEAM_PJM (full lifecycle, recommended) / FEATURE / QA / PLANNING / DESIGN / REFACTOR (a Claude Code extension)
18 hooks     PreToolUse / UserPromptExpansion / PostToolUse / SessionStart (compact re-injection) / ConfigChange / FileChanged / StopFailure and more
             dangerous-command blocking, protected files, unverified-stop detection, write-scope enforcement, refusing guardrail-weakening settings changes; blocking hooks fail closed via onFailure: block
             Codex calls the same scripts (12 of the 18 registered; lib/codex-adapter.sh absorbs the input differences)
 4 styles    phase-prd / phase-design / phase-implementation / phase-review
 7 rules     1 always-on (git conventions) + 3 path-scoped (document management, workflow detail, harness authoring)
             + 3 language samples (drop the .example suffix to enable)
 2 workflows review-sweep (4-angle parallel review + adversarial verification) / skill-eval (with and without) (Claude Code extensions)
36 evals     evals.json for all 18 skills (typical + boundary), 137 assertions
 1 gate      scripts/validate-harness.sh — a static check that fails CI on spec drift
 4 CI        claude-review.yml (conversational @claude review) /
             claude-skills-ci.yml and codex-skills-ci.yml (code-review + security-scan on every PR; enable one or both) /
             claude-scheduled-audit.yml (weekly /security-scan + /legal-check into an Issue)
 2 scripts   setup.sh (install / --upgrade / --relink) / migrate.sh (0.x layout to 1.0, with --dry-run / --rollback)
 2 extras    REVIEW.md (criteria for Claude's Code Review) / .claude/loop.md (default prompt for /loop)
```

---

## Design choices

- **Separate human and AI ownership** — human decisions live in one file, never mixed into AI-managed areas
- **Enforce instead of instruct** — "always do X" becomes a hook, not a paragraph. Three layers: hooks → deny/ask → allow
- **Give the work places to stop** — five quality gates, plus a hook that catches a stop with unverified source edits
- **Do not burn the context** — CLAUDE.md stays under 200 lines together with the AGENTS.md it imports; skills read detail only when they need it
- **Claude Code and Codex as equals** — skills, hooks and rules live once in `.agents/` and both agents read them; only agent-specific settings are split into `.claude/` and `.codex/`. Either agent can run the whole lifecycle alone, and with both, a different model can review and verify what the other implemented. Differences that cannot be closed (Codex hooks do not run until trusted, for example) are written down in `guardrails.md` rather than hidden. Cursor / Copilot / Gemini CLI read `AGENTS.md` as auxiliaries, with roles and write scopes set by a human in `project-config.md` §13.7
- **Keep expected behaviour as tests** — after changing a skill, compare pass rates with and without it via `/skill-eval`
- **Break it and CI fails** — the harness validates itself, including drift between the two mirrors

The seven inviolable principles live in [`constitution.md`](constitution.md) and are hash-checked against tampering.

---

## Validation

After editing the harness (`.agents/` `.claude/` `.codex/`), run the gate before committing.

```bash
bash scripts/validate-harness.sh            # both mirrors and their structural parity
bash scripts/validate-harness.sh --test     # negative tests for the validator itself
bash scripts/validate-harness.sh --hooks    # functional tests for the hooks
bash scripts/validate-harness.sh --setup    # functional tests for setup.sh install / agent selection / links / --upgrade
bash scripts/validate-harness.sh --migrate  # functional tests for migrate.sh (migrates real 0.x installs rebuilt from history)
bash scripts/validate-harness.sh --online   # resolve the npm packages in .mcp.json
```

It checks the following deterministically, with no LLM involved.

- Frontmatter values outside the official enums, and permission rules the runtime never consults (`Write(path)` and friends)
- Hook registrations pointing at missing scripts, unresolved `@import` targets, broken links into `references/`
- Skill body length, description length and person, and a line-start `@` (the form that attaches a file in full)
- The schema of `evals/evals.json`, the `meta` declaration of workflows, and calls that break determinism
- The `@AGENTS.md` import in `CLAUDE.md`, line-start `@` in `AGENTS.md`, that every `project-config.md` § either file cites exists, and the combined line count of both
- `scope-guard.sh` registration on write-capable agents
- Codex side: hooks registered through the adapter with `--fail-closed` and `onFailure: block` on the blocking ones, `.codex/agents/*.toml` equal to what the source regenerates,
  Claude Code's deny / ask matched by the Codex rules and the `Read()` deny list matched by the permission profile, and the harness itself read-only
- No second copy of the shared core under `.claude/`, and `setup.sh` / `migrate.sh` identical across the two mirrors
- The hash of `constitution.md` and the file layout parity of both mirrors
- Version pins of the npm packages in `.mcp.json.template`, and `VERSION` matching the newest release heading in the CHANGELOG

CI (`.github/workflows/validate-harness.yml`) runs the same thing on push and pull request, and branch protection on `main` requires that check.
`/harness-refine` is the LLM-side counterpart and runs after this gate passes.

Whether a skill actually changes behaviour is measured by the LLM-side gate `scripts/run_skill_evals.py`. It runs each skill's `evals/evals.json`
in a throwaway project built by `setup.sh`, once with the skill and once without, and a separate tool-less `claude -p` grades every assertion (measured on Claude Code only for now; the same measurement on Codex is not implemented).
Results live in [`evals/`](evals/) (method and baseline), and `.github/workflows/skill-evals.yml` checks weekly for regressions against that baseline.

---

## Adopt it incrementally

| Step | Sections filled in | What starts working |
| --- | --- | --- |
| **Minimal** | §1 + §2 + §3 | `/brainstorm`, `/prd`, `/plan` for requirements and design |
| **Recommended** | + §4 (architecture) | `/implementing-features` for TDD, and all team templates |
| **Full** | All 13 sections | `/security-scan`, `/legal-check`, and the model-tier strategy |

```bash
# Full lifecycle (recommended)
.claude/teams/TEAM_PJM.md input/requirements/REQ_001.md

# A single skill
/prd        input/requirements/REQ_001.md   # PRD generation
/plan       design the user authentication  # task breakdown
/implementing-features output/tasks/TASK_auth.md
/code-review src/features/auth/
```

To add MCP servers, `cp .mcp.json.template .mcp.json`, fill it in and commit it (shared across the project).

---

## Measurement (evidence)

Whether a skill changes behaviour is held as numbers: the same request run with and without the skill, graded per assertion (`scripts/run_skill_evals.py`).
2026-11-01, `sonnet` (grader `sonnet`), Claude Code 2.1.314, JP mirror, 2 cases × 2 arms per skill = 28 runs, $5.45 total. **with skill 39/55 (70.9%), without 30/55 (54.5%)**.

| skill | with skill | cases all-pass | skill invoked | without skill | Δ pts |
| --- | --- | --- | --- | --- | --- |
| `adr` | 6/7 (85.7%) | 1/2 | 2/2 | 4/7 (57.1%) | +28.6 |
| `architecture` | 5/8 (62.5%) | 1/2 | 2/2 | 7/8 (87.5%) | -25.0 |
| `brainstorm` | 8/8 (100.0%) | 2/2 | 1/2 | 4/8 (50.0%) | +50.0 |
| `code-review` | 3/8 (37.5%) | 0/2 | 2/2 | 1/8 (12.5%) | +25.0 |
| `implementing-features` | 3/8 (37.5%) | 0/2 | 1/2 | 1/8 (12.5%) | +25.0 |
| `plan` | 6/8 (75.0%) | 1/2 | 1/2 | 5/8 (62.5%) | +12.5 |
| `prd` | 8/8 (100.0%) | 2/2 | 2/2 | 8/8 (100.0%) | +0.0 |

Failed assertions and candidate fixes: [`evals/README.md`](evals/README.md). Land one number-moving change at a time and confirm it with the same eval.

---

## Versions and upgrades

Releases follow SemVer (`VERSION` + `CHANGELOG.md` + git tag + GitHub Release). `bash scripts/release.sh prepare <x.y.z>` aligns VERSION and
the CHANGELOG on a branch; after the PR merges, `bash scripts/release.sh publish <x.y.z>` creates the tag and the Release. The validator
fails when VERSION and the CHANGELOG disagree.

An installed project follows along with `bash setup.sh <dir> --upgrade` (`--dry-run` prints the plan). It compares against the
`.agents/blueprint-manifest.txt` written at install time (version plus a hash per file), overwrites only untouched files and places
`<path>.blueprint-new` next to modified ones. `project-config.md`, `docs/`, `input/` and `output/` are never touched. See "Upgrading" in
[`project-blueprint-en/README.md`](project-blueprint-en/README.md).

**Migrating from 0.x**: 1.0 changed the layout (skills, hooks and rules moved from `.claude/` to `.agents/`). For a project installed with 0.x, check the result with
`bash migrate.sh <dir> --dry-run` and move it with `bash migrate.sh <dir>` before using `--upgrade`. Skills and hooks you added move too, references and hook registration
paths are rewritten, and files you modified are kept with `<path>.blueprint-new` placed next to them. A failure restores the previous state automatically, and `--rollback`
undoes a successful run. See "Migrating from 0.x" in [`project-blueprint-en/README.md`](project-blueprint-en/README.md).

Vulnerability scope and reporting: [`SECURITY.md`](SECURITY.md).

---

## Distribution is clone + `setup.sh`, nothing else

**There is no plugin or marketplace distribution.** It was adopted in April 2026, withdrawn in June 2026,
re-evaluated in August 2026 and withdrawn again. The reason is structural, not a matter of taste.

A plugin can declare only `skills`, `agents`, `outputStyles` and `hooks`. It cannot ship
`project-config.md`, `docs/`, `input/`, `output/`, `.agents/rules/` or `.claude/teams/`.
This harness, meanwhile, is in the following state.

```text
18 of 18 skills reference files a plugin cannot ship

  docs/               16 / 18        project-config.md   14 / 18
  output/             16 / 18        pitfalls.md         12 / 18
  quality-gates.md    15 / 18        .agents/rules/       3 / 18
```

Installed as a plugin alone, **every skill would run with its premises missing**.
This is a project scaffold rather than a general-purpose tool collection, and
"ship the skills, leave the surrounding files behind" does not fit it.

> Reopening this needs new evidence that those dependencies are gone.

---

## Read more

- [`project-blueprint-en/README.md`](project-blueprint-en/README.md) — detailed setup guide
- [`project-blueprint-en/AGENTS.md`](project-blueprint-en/AGENTS.md) — tool-agnostic development rules (read by any coding agent)
- [`project-blueprint-en/.claude/CLAUDE.md`](project-blueprint-en/.claude/CLAUDE.md) — the Claude Code-specific development guide (imports AGENTS.md; under 200 lines combined)
- [`project-blueprint-en/.agents/guardrails.md`](project-blueprint-en/.agents/guardrails.md) — the safety mechanisms as a whole, the Claude Code / Codex mapping and where the guarantees differ
- [`project-blueprint-en/.codex/`](project-blueprint-en/.codex/) — the Codex adapter (config.toml / hooks.json / rules / agents)
- [`project-blueprint-en/.agents/pitfalls.md`](project-blueprint-en/.agents/pitfalls.md) — recurring failure patterns in AI-assisted development
- [`project-blueprint-en/.agents/skills/`](project-blueprint-en/.agents/skills/) — SKILL.md for all 18 skills
- [`constitution.md`](constitution.md) — the seven principles, with the protocol for changing them
- [`CHANGELOG.md`](CHANGELOG.md) — release notes (SemVer + Keep a Changelog)
- [`evals/README.md`](evals/README.md) — how the skill evals run, and the baseline (with / without pass rates)
- [`SECURITY.md`](SECURITY.md) — security policy (scope, reporting, supported versions)

---

## Acknowledgments

This blueprint learned **concepts** from the following Claude Code harness projects and
implements them independently. Deep thanks to their authors and communities.

| Project | License | Concept borrowed | How it is implemented here |
|---|---|---|---|
| [spec-kit](https://github.com/github/spec-kit) | MIT | Separating inviolable principles into a `constitution.md` | Rebuilt independently (7 principles + sha256 hash monitoring) |
| [everything-claude-code](https://github.com/affaan-m/everything-claude-code) | MIT | The idea of running SAST on the harness itself (AgentShield) | `scan-harness.sh` is an independent implementation (checks and thresholds are our own) |
| [superpowers](https://github.com/obra/superpowers) | MIT | Placing a brainstorming phase before `/prd` | Implemented independently as the `/brainstorm` skill (the Socratic template is our own) |
| [BMAD-METHOD](https://github.com/bmadcode/BMAD-METHOD) | MIT | Scale-adaptive personas and team structures | Noted as future scope in the Out of Scope section of `pitfalls.md` |
| [claude-flow](https://github.com/ruvnet/claude-flow) | MIT | Topology metadata (hierarchical / mesh / star) | Adopted as a classification axis in [`project-blueprint-en/.claude/teams/README.md`](project-blueprint-en/.claude/teams/README.md) |

Everything in this repository was written independently; no code was copied from those projects.
Their licenses (all MIT) and this repository's MIT license are fully compatible.

## License

MIT
