---
name: harness-refine
description: >
  Self-scores and refines the harness (skills and rules in .agents/; agents, teams and hook settings in .claude/) against the latest official best practices and keeps the JP/EN mirrors in sync.
  Use when asked to refine or self-audit the harness. Manual invocation only.
argument-hint: "<target-directory or refinement instruction (optional)>"
allowed-tools: Read, Glob, Grep, Bash(ls *, find *, wc *, diff *, grep *, git *), Edit, Write, WebFetch, WebSearch, Agent, mcp__context7__resolve-library-id, mcp__context7__query-docs, mcp__plugin_context7_context7__resolve-library-id, mcp__plugin_context7_context7__query-docs
effort: high
disable-model-invocation: true
---

# Harness Refine — Self-strengthening best-practice refinement (Round 0 refresh + 2 fixed rounds)

A meta-skill that refines the harness scaffolding under `project-blueprint/` and
`project-blueprint-en/` by running **self-score → self-improve → self-review** for
**2 rounds**, using **Claude Code official best practices** (re-fetched each run in Round 0)
and the **7 inviolable principles of `constitution.md`** as the dual rubric.

Source code, `docs/` content, `output/` deliverables, and `testreport/` raw data are
out of scope. **Only template scaffolding** is touched.

## Self-strengthening mechanism (the core of this skill)

This skill does not freeze its rubric; it gets stronger autonomously on every run, via three mechanisms:

1. **Round 0 refresh** (non-mutating): re-fetch the official primary sources (see "Best-practice
   reference sources" below) via WebFetch / Context7, and fold the delta against the latest guidance
   into the **provisional scoring criteria for this run**. Never judge from training data alone.
2. **Adaptive loop**: read prior reports (`output/reports/harness-refine/`), extract **unresolved
   findings** and **issues that recurred 2+ times**, and promote them to top-priority fixes
   (turning failure into learning rather than a loop).
3. **Rubric self-evolution**: if Round 0 discovers a new official best practice, **propose a new
   scoring item**. Any change touching `constitution.md` is never auto-adopted — it requires human approval.

## Prerequisites

| Reference | Purpose | Editable? |
| --------- | ------- | --------- |
| `constitution.md` (repo root) | 7 inviolable principles (rubric supremum) | ❌ Immutable |
| `project-config.md` §1 / §4-§10 / §12 / §13 | Human decision area | ❌ Immutable |
| `project-config.md` §2 / §3 / §11 | AI-mutable sections | ⚠️ Structure only (do not change values) |
| `project-config.md` §13 | Opus/Sonnet/Haiku tier strategy (referenced by item 11) | ❌ Immutable (reference only) |
| `AGENTS.md` | Tool-agnostic cross-cutting rules (counted with `CLAUDE.md` for principle ⑥) | ✅ |
| `.claude/CLAUDE.md` | Claude Code-specific cross-cutting rules (principle ⑥: ≤200 lines target together with `AGENTS.md`) | ✅ |
| `.agents/skills/*/SKILL.md` | Skill skeletons (frontmatter / pipeline / description) | ✅ |
| `.claude/agents/*.md` | Single-shot specialist definitions (least privilege / single responsibility). After editing, regenerate `.codex/agents/` with `python3 scripts/sync_codex_agents.py` | ✅ |
| `.claude/teams/TEAM_*.md` | Orchestration | ✅ |
| `.agents/hooks/*.sh`, `.codex/` (config.toml / hooks.json / rules) | 3-layer defense — Layers 1 and 2 (including the Codex side) | ❌ Out of scope for this skill (debate in a separate PR) |
| `.agents/rules/*.md` | Path / language rule extensions | ✅ (preserve `.example` convention) |
| Prior reports (`output/reports/harness-refine/`) | Learning input for the adaptive loop | Read-only |
| Official docs | Latest best practice | WebFetch / Context7 MCP |

## Principles (edit boundary — MUST hold)

| Area | Editable? | Notes |
| ---- | --------- | ----- |
| `constitution.md` | ❌ | Changes require a separate PR + `.constitution.sha256` update |
| `project-config.md` §1 / §4-§10 / §12 / §13 | ❌ | Human decision area |
| `project-config.md` §2 / §3 / §11 | ⚠️ | Structural tidying only; values untouched |
| `.claude/CLAUDE.md` + `AGENTS.md` | ✅ | Stay within a combined 200-line target (220-line hard ceiling). Keep the `@AGENTS.md` import. No line-start `@` in AGENTS.md |
| `.agents/{skills,rules}/`, `.claude/{agents,teams,output-styles}/` | ✅ | No name clashes / cyclic references. Do not stop at a change that reaches only one agent (`harness-authoring.md`) |
| `.agents/hooks/*.sh`, `.codex/` | ❌ | Editing the script bodies and the Codex-side defense settings is forbidden here (principle ⑤) |
| `docs/`, `output/`, `testreport/` content | ❌ | Out of scope (only `output/reports/harness-refine/` is written) |
| `input/requirements/` | ❌ | Human input |

If any of the immutable boundaries would be crossed, **halt immediately and ask the human**.
`scan-harness.sh` may also block via hooks.

## Usage

```text
/harness-refine <target-dir or instruction>
```

When the argument is omitted, the entire `project-blueprint/` and `project-blueprint-en/` tree is targeted. Representative triggers:

- "Refine the harness"
- "Restructure to follow best practices"
- "Run a self-refine pass"
- "Audit the .claude/ layout"
- "Re-align skill / agent / team placement"
- "Bring `project-blueprint/` and `project-blueprint-en/` back in sync"

## Overall workflow (Round 0 + 2 fixed rounds — no auto round 3)

```text
Round 0 (non-mutating / self-strengthening)   Round 1                       Round 2
  ┌─────────────────┐                          ┌─────────────┐               ┌─────────────┐
  │ Re-fetch BP      │                          │ 1-A Score    │               │ 2-A Score   │
  │ Learn from past  │ ─── rubric delta ──────→ │   (rubric)   │               │   (delta)   │
  │ Rubric delta     │     injected             └─────┬────────┘               └─────┬───────┘
  └─────────────────┘                                 ▼                              ▼
                                                ┌─────────────┐               ┌─────────────┐
                                                │ 1-B Improve  │─JP/EN sync──→ │ 2-B Improve │─sync→
                                                └─────┬────────┘               └─────┬───────┘
                                                      ▼                              ▼
                                                ┌─────────────┐               ┌─────────────┐
                                                │ 1-C Review   │(code-reviewer)│ 2-C Review  │(code-reviewer)
                                                └─────┬────────┘               └─────┬───────┘
                                                      └──────► Round 2 input ──────┘
                                                                                     ▼
                                                                              Final report
```

- **Round 0** does **best-practice re-fetch + learning from past reports** (edits no files at all)
- Round 1 handles **broad corrections** (naming drift, misplacement, missing frontmatter, mirror divergence)
- Round 2 handles **round-1 residuals + second-order effects** (broken `@import`, CLAUDE.md catalog drift, 404 links)
- Each round's review is delegated to the `pr-review-toolkit:code-reviewer` agent for **independent judgement**
- If round 2 does not get an approval, **escalate to a human** — no automatic round 3

## Round 0 — best-practice refresh (self-strengthening preflight / non-mutating)

Edits **no files**. Research and delta generation only. Steps:

1. **Fetch the latest official guidance**: WebFetch the URLs in "Best-practice reference sources"
   below; use Context7 for library-style docs. On fetch failure, continue in **degraded mode** using
   training data + prior reports, and state this explicitly in conversation and the report
   (never silently regress to training data).
   Also add the output of `/skill-doctor` (unused skills and listing cost), `/doctor` (CLAUDE.md trimming proposals), and `/doctor prompt-audit` (older-model phrasing, dangling references, contradictions) to the scoring evidence.
2. **Learn from past reports**: read `output/reports/harness-refine/REFINE_*.md` (the latest 2-3, if any)
   and extract (a) **unresolved findings** (b) **issues that recurred 2+ times**.
3. **Control inventory**: aggregate `testreport/instructions/` (rule loads), `testreport/denials/`, `testreport/failures/` and
   `testreport/config-changes/` with `bash .agents/scripts/harness-stats.sh --since 30`, then, by the criteria in the "Control inventory" section of `.agents/guardrails.md`, list the instructions
   that are pruning candidates and the enforcements with no recorded origin (pitfall number). Back this with `/usage` (usage per skill /
   subagent / plugin / MCP server, plus cache-miss warnings). If the model has been updated, nominate removable instructions one at a time.
4. **Generate the live rubric delta**: compare the fetched guidance against the 15-item rubric below, and
   - if an item's criteria are stale, update them as the **provisional criteria for this run**
   - if there is a strong new official recommendation, record it as a **candidate new scoring item**
   - promote recurring findings to **top-priority fixes**
5. **Human approval gate**: proposing a new scoring item, or any change that ripples into
   `constitution.md`, must be **presented to the human for approval before adoption** (no auto-edits).

Round 0 output (recorded in conversation + final report): "fetched sources and success/degraded status",
"list of recurring findings", "rubric delta applied this run".

## Round 1 — broad corrections

### 1-A. Self-score (15 items × 0/1/2 points = 30 max)

Score as an **acceptance checklist** (spec-kit style): judge YES/NO whether each item's 2-point
condition holds, with evidence attached.

**Group A — constitution / structural invariants**

| # | Item | 0 pts | 1 pt | 2 pts |
| - | ---- | ----- | ---- | ----- |
| 1 | Adherence to constitution 7 principles | Violation present | Formally compliant | + Tested by `scan-harness.sh` |
| 2 | CLAUDE.md + AGENTS.md ≤200 lines (principle ⑥) | >220 lines | 200-220 lines | ≤200 lines + true reduction via path-scoped `rules/` (understand `@import` does not cut context) |
| 3 | Skill frontmatter convention | Missing name / description | All present | + allowed-tools (least privilege) / context / argument-hint complete |
| 4 | 3-layer separation (skill ⇄ agent ⇄ team, principle ④) | Cycles / mixing | Linear | + Selection guide in `agents/README.md` |
| 5 | 3-layer defense preserved (principle ⑤) | Hooks removed | Count preserved | + Responsibility header comment on each hook |
| 6 | JP/EN mirror sync (principle ②) | File count / structure diff | File count matches | + Headings & line counts match (mechanical diff = 0) |
| 7 | Rules opt-in pattern | `.example` missing or directly loaded | `.example` present | + Naming convention (`language-*`, `path-*`, `rule-*`) held |
| 8 | 5 quality gates (principle ③) | Reduced | All 5 present | + Each skill points to gate criteria (`.agents/quality-gates.md`) with a reading condition (no line-start `@` attachment) |

**Group B — Anthropic official best practices + GitHub TOP5 essence**

| # | Item | 0 pts | 1 pt | 2 pts |
| - | ---- | ----- | ---- | ----- |
| 9 | Pipeline links & discoverability (superpowers style) | No upstream/downstream note / dead skills | Partial | "prev → this → next" table on all skills + no skill orphaned from every entry path |
| 10 | Official best-practice compliance | Outdated form | Partial | Conforms to the latest form fetched in Round 0 |
| 11 | Skill description quality (third person / what + when) | First/second person or vague | Third person | + ≤1024 chars (aim for 300) / key use case first / no constraints or argument help / no duplicate triggers |
| 12 | Progressive disclosure | SKILL.md bloated (>500 lines) / verbose background | ≤500 lines | + No line-start `@` attachments / detail in `references/` one level deep / ToC on references over 100 lines |
| 13 | Agent least privilege & single responsibility | Read-only agent has Write/Edit / multi-responsibility | tools allowlist present | + Read-only agents lack Write / write-capable agents enforce scope with frontmatter hooks / "returns summary only" contract stated |
| 14 | Model tier placement (§13 / BMAD style) | No tier note | Tier noted | + Sound placement: planning = high tier / mechanical work = low tier |
| 15 | Eval-first / acceptance checklist | No verification angle | Output contract present | + Every skill has `evals/evals.json` (typical + boundary cases, verifiable assertions) |

**Targets** (expressed as % so future item additions don't break them): round 1 ≥ **80% (≥24/30)**, round 2 ≥ **95% (≥28/30)**.

Always cite **file path + line number** for every score (no "feels low" justifications).
Judge items 10 / 11 / 12 against the latest official guidance fetched in Round 0.

### 1-B. Self-improve (apply fixes)

Address every item scoring 0 / 1, in this priority order (recurring findings promoted in Round 0 come first):

1. **Constitution violations**: halt → human confirmation (never auto-fix; report bullet-by-bullet)
2. **CLAUDE.md + AGENTS.md overflow**: extract a topic into `.agents/rules/<topic>.md` → path-scope it to truly cut context
3. **Missing frontmatter / naming drift / description quality**: unify to third person, explicit triggers, least-privilege allowlist
4. **3-layer separation violations**: re-orient calls to one direction (skill → agent OK, agent → team forbidden)
5. **Mirror divergence**: copy to the missing side, translate prose to match `README-en.md` tone
6. **`.example` convention breach**: revert real files to `.example` or rename to follow convention

**Mirror application rules**:

- Whenever JP is changed, **apply the EN change in the same turn** (do not stop with one side updated)
- Structure must be bit-identical; only prose is translated. Section numbering, table columns, code blocks stay identical
- Preserve EN-only formatting (e.g., serial commas) where intentional

### 1-C. Self-review (independent judgement)

Invoke `pr-review-toolkit:code-reviewer` once via `Agent`. Context passed in:

- The full `git diff` of round-1 Edit / Write actions
- An explicit request to verify the constitution 7 principles
- JP/EN diff (`diff -r project-blueprint/.agents/skills/ project-blueprint-en/.agents/skills/`)

Roll review findings (MUST / SHOULD / CONSIDER) into the round 2 input.

## Round 2 — residuals and second-order effects (adaptive)

### 2-A. Self-score (delta-focused + resolution rate)

Re-score every item that came in at **1 or 0** in round 1. Add the following new score targets:

- Side-effects of round-1 edits (broken `@import`, broken links, mismatched CLAUDE.md skill catalog)
- Changes the mirror failed to pick up
- The code-reviewer's findings (every MUST must be reflected in the score)
- **Resolution-rate tracking**: were the recurring findings extracted in Round 0 resolved this run?
  (a 3rd-or-more recurrence is a human-escalation candidate)

### 2-B. Self-improve (closing pass)

- Only nudge remaining items up to 2 points; no new large-scale changes
- Verify every `@import` target exists:

  ```bash
  grep -rh '^@\.claude' project-blueprint/ project-blueprint-en/ | sort -u | \
    while read line; do
      path="${line#@}"
      test -e "project-blueprint/$path" || echo "MISSING(JP): $path"
      test -e "project-blueprint-en/$path" || echo "MISSING(EN): $path"
    done
  ```

- Rebuild the `CLAUDE.md` skill catalog table (cross-check `.agents/skills/*/SKILL.md` `name:` fields)
- Drive the file-count delta to 0:

  ```bash
  diff <(cd project-blueprint && find .agents .claude .codex -type f | sort) \
       <(cd project-blueprint-en && find .agents .claude .codex -type f | sort)
  ```

### 2-C. Self-review (final)

Invoke `pr-review-toolkit:code-reviewer` again. Decision matrix:

| Reviewer verdict | Next action |
| ---------------- | ----------- |
| **Approved** | Emit final report → end the skill |
| **Conditional approval** | Check if remaining MUSTs are fixable; if yes, fix; otherwise escalate |
| **Requires rework** | **Halt and escalate to human** — auto round 3 is forbidden |

## Output Contract

### Final report (required)

Write to `output/reports/harness-refine/REFINE_<YYYY-MM-DD>_<HHMM>.md`:

The skeleton is in [references/report-template.md](references/report-template.md). Read it when needed and copy it as is.

### Live commentary

- At Round 0 start, state "the official sources to fetch and the prior-report learning result"
- Announce each round explicitly ("Now running round N scoring")
- Score output is **one line per item** (bulleted)
- For improvements, always report **what / why / where** (no silent edits)
- Mirror application is reported as **JP → EN in the same turn**

## Pipeline links

| Upstream | This skill | Downstream |
| -------- | ---------- | ---------- |
| (none — meta-skill) | `/harness-refine` | `/code-review` (code side) / `/refactoring` (code side) |

`/refactoring` restructures source code; this skill restructures harness scaffolding. Do not conflate.

## Prohibitions

- Editing `constitution.md` (fully immutable)
- Editing `project-config.md` §1 / §4-§10 / §12 / §13
- Editing `.agents/hooks/*.sh` bodies (principle ⑤)
- Treating one-sided updates as complete (principle ②)
- Using `--no-verify` / `--force` in git operations
- **Running 3+ rounds automatically** (round-2 non-approval → human)
- Editing files during Round 0 (Round 0 is non-mutating / research only)
- **Auto-adopting** new scoring items or constitution-rippling changes without human approval
- Touching source code / `docs/` content / `output/` (outside this skill's report) / `testreport/`
- Presenting scores without per-item evidence / silently regressing to training data on a Round 0 fetch failure

## Best-practice reference sources (re-fetched in Round 0 — official primary sources preferred)

| Source | Purpose | Rubric items |
| ------ | ------- | ------------ |
| platform.claude.com/docs `agents-and-tools/agent-skills/best-practices` | SKILL.md / frontmatter / progressive disclosure / eval-first | 3, 11, 12, 15 |
| code.claude.com/docs `best-practices` | giving Claude verification / plan → code / adversarial review / auto mode / failure patterns | 9, 10, 15 |
| code.claude.com/docs `sub-agents` / `skills` / `hooks` / `permissions` / `settings-reference` | official enums and defaults (fork mode / bundled skill override / `Tool(param:value)` rules etc.) | 3, 5, 10, 13 |
| code.claude.com/docs `memory` / `context-window` / `prompt-caching` / `costs` | CLAUDE.md line count / startup load cost / cache invalidation / compact instructions | 2, 12 |
| claude.com/blog `steering-claude-code-skills-hooks-rules-subagents-and-more` | when to use CLAUDE.md / rules / skills / hooks / subagents / output styles | 4, 10 |
| code.claude.com/docs `changelog` (last 30 versions; `whats-new` sometimes stops updating, so treat it as secondary) | detecting new features, default changes and removed behaviors (input to rubric self-evolution) | all |
| code.claude.com/docs `tools-reference` | per-model tool availability (Task tools etc.) | 5, 10 |
| platform.claude.com/docs `prompt-engineering/prompting-claude-{opus-5,opus-5-5,opus-5-6,sonnet-5-6,fable-5,fable-5-1,fable-5-2}` + `claude-prompting-best-practices` | removing instructions that backfire on Claude 5-family models (over-verification, over-delegation, conservative review, reasoning disclosure) | 10, 11, 12 |
| agentskills.io `specification` / `skill-creation/evaluating-skills` | description limit / `evals/evals.json` format / writing assertions | 11, 15 |
| claude.com/blog `a-harness-for-every-task-dynamic-workflows-in-claude-code` | workflow patterns (fan-out / adversarial verify / loop-until-done) | 4, 9 |
| anthropic.com/research (formerly engineering) `writing-tools-for-agents` | tool-definition clarity / token efficiency | 10, 11 |
| anthropic.com/research `effective-context-engineering-for-ai-agents` | context curation / sub-agent isolation | 12, 13 |
| anthropic.com/research `effective-harnesses-for-long-running-agents` | startup orientation / verification loop | 9, 15 |
| GitHub: spec-kit / BMAD-METHOD / SuperClaude / agent-os / superpowers | acceptance checklist / model tier / standards consolidation / discoverability | 9, 14, 15 |

> Flag any source that fails to fetch as degraded and score its rubric items provisionally against the prior criteria. A code.claude.com/docs page returns raw Markdown with `.md` appended to its URL (index at `/docs/llms.txt`); WebFetch over HTML often loses the body, so try `.md` first.

## Related references

Read only when needed:

- `.agents/guardrails.md` — when checking how hooks and deny rules behave
- `.agents/quality-gates.md` — when checking gate pass criteria and the measurement table
- `.agents/rules/workflow-advanced.md` — when checking pre-completion verification or long-running handoff steps
- `.agents/pitfalls.md` — when a known failure pattern may apply (read only the matching section)
