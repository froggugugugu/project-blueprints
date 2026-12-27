# Project Configuration

> **Project parameter file filled in by humans.**
> Consolidates technology choices, quality standards, policies, and other "decisions that humans should make."
>
> **AI-managed areas (not included in this file):**
> - Routing definitions → AI auto-generates in `docs/project.md`
> - Store list → AI auto-generates in `docs/project.md`
> - Data model/schema → AI auto-generates in `docs/data-model.md`
>
> **AI maintenance:**
> Skills (`/implementing-features`, `/plan`, etc.) update Section 11 (Known Pitfalls)
> and Section 2 (Tech Stack) as needed during design and implementation,
> maintaining consistency with `docs/`.

---

## Section-by-Section Adoption Guide

**You don't need to fill in everything at once.** Add sections incrementally based on the skills you want to use.

```mermaid
flowchart LR
    subgraph MINIMAL["Minimal (S1+S2+S3)"]
        S1["S1 Project Basics"]
        S2["S2 Tech Stack"]
        S3["S3 Commands"]
    end

    subgraph RECOMMEND["Recommended (+S4)"]
        S4["S4 Architecture"]
    end

    subgraph FULL["Full (+remaining)"]
        S5["S5 Data Persistence"]
        S6["S6 Quality Standards"]
        S7["S7 Design System"]
        S8["S8 E2E Test Environment"]
        S9["S9 Git Policy"]
        S10["S10 Security Policy"]
        S11["S11 Known Pitfalls"]
        S12["S12 Plugin Config"]
        S13["S13 Models / Multi-LLM"]
    end

    MINIMAL -- "+add S4" --> RECOMMEND
    RECOMMEND -- "as needed" --> FULL
```

| Step | Sections to Fill | Skills & Features Unlocked |
| --- | --- | --- |
| **Minimal** | S1 + S2 + S3 | `/prd`, `/plan`, `/code-review` — design, analysis, review |
| **Recommended** | + S4 | `/architecture`, `/implementing-features`, `/refactoring`, all teams — implementation, refactoring |
| **Full** | Add sections as needed | `/security-scan`(S10), `/legal-check`, `/e2e-testing`(S8), `/performance`, etc. |

> **S6 (Quality Standards)** controls TDD, coverage targets, and quality gate activation. It's not a prerequisite for any skill — everything works with it blank — but filling it in enables automated quality management.
>
> **Blank sections** are simply skipped during skill execution. They do not cause errors.
>
> **Note**: the "minimal/recommended/full" guidance above is about *which project-config.md sections to fill in*.
> Which skills/agents/hooks/teams get physically bundled under `.claude/` is controlled by a
> **separate, independent axis**: `setup.sh --profile minimal|standard|full`. The names are similar but
> the two axes are unrelated (e.g. you can install with `setup.sh --profile minimal` and still fill in
> project-config.md all the way to full).

---

## 1. Project Basics <!-- Required -->

| Field | Value |
| --- | --- |
| Project Name | <!-- Enter project name --> |
| Description | <!-- Enter project description --> |
| Language | en |
| Node.js Requirement | <!-- e.g., 20+ --> |

---

## 2. Tech Stack <!-- Required -->

<!-- Enter the technologies used in the project. AI will append version changes during development. -->

| Category | Technology |
| --- | --- |
| Framework | <!-- e.g., React 19, TypeScript 5.x, Vite 7 --> |
| Styling | <!-- e.g., Tailwind CSS 4, shadcn/ui --> |
| State Management | <!-- e.g., Zustand 5 --> |
| Validation | <!-- e.g., Zod 3.x --> |
| Routing | <!-- e.g., React Router DOM 7 --> |
| Icons | <!-- e.g., lucide-react --> |
| Code Quality | <!-- e.g., Biome 2.x / ESLint 9 --> |
| Dependency Direction Check | <!-- e.g., dependency-cruiser 17 / None --> |
| Git Hooks | <!-- e.g., husky 9, lint-staged 16 / None --> |
| Testing | <!-- e.g., Vitest 4, Playwright 1.x --> |

---

## 3. Commands <!-- Required -->

<!-- Enter the project's development, test, and build commands -->
<!-- Replace `<pm>` with the project's package manager -->

**Package manager reference:**

| Tool | Run Command | Install | Notes |
| --- | --- | --- | --- |
| npm | `npm run` | `npm install` | Node.js standard |
| yarn | `yarn` | `yarn` | yarn can omit `run` |
| pnpm | `pnpm run` | `pnpm install` | Disk-efficient |
| bun | `bun run` | `bun install` | Fast alternative runtime |

```bash
<pm> run dev              # Development server
<pm> run build            # Production build
<pm> run lint             # Lint
<pm> run test             # Test
<pm> run test:run         # Run tests once
<pm> run test:coverage    # Test with coverage
# <pm> run e2e            # E2E tests (if applicable)
# <pm> run depcruise      # Dependency direction check (if applicable)
```

---

## 4. Architecture <!-- Recommended -->

### 4.1 Pattern

<!-- Select a pattern based on your project scale. Use the guide below as reference. -->

**Pattern selection guide:**

| Scale | Team | Recommended Pattern | Characteristics |
| --- | --- | --- | --- |
| MVP / Small | 1-2 people | Simple | Flat structure with low learning curve. Quick to set up |
| Medium | 2-5 people | Modular / Feature-Based | Isolated by feature. Flexible without being as strict as FSD |
| Large / Long-term | 5+ people | FSD (Feature-Sliced Design) | Strict layer constraints. Maintains order in large teams |
| Next.js / Nuxt | --- | Pages-Based | Follows file-system routing conventions |

Selected pattern: <!-- e.g., Simple / Modular / FSD / Pages-Based -->

### 4.2 Path Aliases

<!-- e.g., `@/` → `src/` -->

### 4.3 Directory Structure (Overview)

<!-- Enter the source code directory structure. Details will be generated by AI in docs/architecture.md. -->
<!-- Fill in according to the pattern selected in 4.1. See the collapsible section below for pattern-specific examples. -->

```text
src/
├── <!-- Enter your project's directory structure -->
```

### 4.4 Dependency Direction Rules

<!-- Enter the project's dependency direction rules. Include the detection command. -->
<!-- Fill in according to the pattern selected in 4.1. See the collapsible section below for pattern-specific examples. -->

- <!-- Enter dependency direction rules -->
- Circular dependencies: Prohibited
- Detection command: <!-- e.g., `npx depcruise src --config` / None -->

---

<details>
<summary>Directory structure and dependency direction rule examples by pattern (click to expand)</summary>

#### A. Simple — For MVPs and small projects

Flat layout with `components/hooks/utils`. Migrate to Modular when features grow.

```text
src/
├── main.tsx               # Entry point
├── App.tsx                # Routing definitions
├── components/            # UI components
├── hooks/                 # Custom hooks
├── utils/                 # Utility functions
├── types/                 # Type definitions
├── stores/                # State management
└── test/                  # Test setup
```

Dependency direction rule examples:
- `utils` → `components`: Prohibited (utils should contain pure functions only)
- `stores` → `components`: Prohibited
- Circular dependencies: Prohibited

#### B. Modular / Feature-Based — For medium projects

Self-contained module structure organized by feature. Flexible without being as strict as FSD.

```text
src/
├── main.tsx               # Entry point
├── App.tsx                # Routing definitions
├── features/              # Feature modules (each feature is self-contained)
│   ├── auth/              #   Authentication (components, hooks, utils, types)
│   ├── dashboard/         #   Dashboard
│   └── settings/          #   Settings
├── shared/                # Cross-feature shared code
│   ├── components/        #   Shared UI components
│   ├── hooks/             #   Shared hooks
│   └── utils/             #   Shared utilities
├── stores/                # Global state management
└── test/                  # Test setup
```

Dependency direction rule examples:
- `features/X` → `features/Y` direct dependency: Prohibited (coordinate via shared)
- `shared` → `features`: Prohibited
- `stores` → `features`: Prohibited
- Circular dependencies: Prohibited

#### C. FSD (Feature-Sliced Design) — For large-scale / long-term projects

Strict layer constraints and dependency direction control. Suitable for maintaining order in large teams.

```text
src/
├── main.tsx               # Entry point
├── App.tsx                # Routing definitions
├── features/              # Feature modules
├── shared/                # Shared layer
├── infrastructure/        # Infrastructure layer (API communication / external services)
├── stores/                # State management
├── test/                  # Test setup
└── lib/                   # General-purpose utilities
```

Dependency direction rule examples:
- `features/X` → `features/Y` direct dependency: Prohibited (coordinate via shared)
- `shared` → `features`: Prohibited
- `infrastructure` → `features`: Prohibited
- `stores` → `features`: Prohibited
- Circular dependencies: Prohibited
- Detection command: `npx depcruise src --config`

#### D. Pages-Based — For Next.js App Router / Nuxt

File-system-based routing structure. Follows framework conventions.

```text
src/  # or app/ (Next.js App Router)
├── app/                   # Routing (App Router)
│   ├── layout.tsx         #   Root layout
│   ├── page.tsx           #   Top page
│   ├── dashboard/         #   /dashboard
│   └── settings/          #   /settings
├── components/            # UI components
├── hooks/                 # Custom hooks (use-client)
├── lib/                   # Utilities / API functions
├── stores/                # Client state management
└── types/                 # Type definitions
```

Dependency direction rule examples:
- Server Components → Client Components: Allowed (reverse is prohibited)
- `lib` → `components`: Prohibited
- `stores` → `components`: Prohibited
- Circular dependencies: Prohibited

</details>

---

## 5. Data Persistence <!-- Optional -->

| Field | Value |
| --- | --- |
| Strategy | <!-- e.g., localStorage / IndexedDB / REST API --> |
| Storage Key | <!-- e.g., `app-data` (business data) --> |
| Migration Policy | <!-- e.g., optional + default values for backward compatibility --> |

---

## 6. Quality Standards <!-- Recommended -->

| Field | Value |
| --- | --- |
| Test Coverage Target | <!-- e.g., 80% --> |
| TDD | <!-- yes / no --> |
| Quality Gates | <!-- yes / no --> |
| Tool Output Directory | `testreport/` |
| Summary Output Directory | `output/reports/` |

### 6.1 Report Output Structure

Reports are separated into two directories by purpose:

- `testreport/` --- Raw data generated by tools (HTML/JSON/LCOV, etc.). Add to `.gitignore`
- `output/reports/` --- Markdown summaries for human review. Managed in Git

```text
testreport/                    <- Direct tool output (.gitignore target)
├── coverage/              # Unit test coverage (HTML/LCOV)
├── e2e/                   # Playwright E2E test reports and traces
└── security/              # Security scan reports (JSON/HTML)

output/reports/                <- Human-readable summaries (Git-managed)
├── review/                # Code review results
├── test/                  # Test result summaries
├── security/              # Security scan summaries
└── legal/                 # Legal check results
```

---

## 7. Design System <!-- Recommended -->

| Field | Value |
| --- | --- |
| Reference Design System | <!-- URL or "None" --> |
| UI Component Library | <!-- e.g., shadcn/ui (Radix UI) --> |
| Icon Library | <!-- e.g., Lucide Icons --> |
| Accessibility Standard | <!-- e.g., WCAG 2.1 AA --> |
| Color Token Definition File | <!-- e.g., src/index.css --> |

---

## 8. E2E Testing Environment <!-- Optional -->

| Field | Value |
| --- | --- |
| Browser | <!-- e.g., Chromium --> |
| Base URL | <!-- e.g., http://localhost:5173 --> |
| Test File Location | <!-- e.g., e2e/ --> |
| Test Data Injection Method | <!-- e.g., Direct localStorage injection --> |

---

## 9. Git Policy <!-- Optional -->

| Field | Value |
| --- | --- |
| pre-commit | <!-- e.g., lint-staged (Biome check) --> |
| pre-push | <!-- e.g., lint + type check + test --> |
| `--no-verify` | Prohibited |
| `--force` | Prohibited in principle |

---

## 10. Security Policy <!-- Optional -->

<!-- Enter the project's security policy -->

- All user input must be validated
- Dependency vulnerabilities should be checked regularly
- <!-- Add other project-specific policies -->

### Harness-side safety mechanisms (provided by this template)

- **3-layer defense**: hooks (Layer 1) → deny rules (Layer 2) → allow rules (Layer 3). Details in `.agents/guardrails.md`
- **Self-SAST**: `scan-harness.sh` (PreToolUse: Skill) detects secret leaks / constitution drift / weakened local denies
- **Inviolable principles**: 7 principles in `@constitution.md`, hash-monitored via `.agents/.constitution.sha256`
- **Hook profile**: `BLUEPRINT_HOOK_PROFILE=minimal|standard|strict` toggles inspection strictness
- **High-risk skill blocking**: `deploy*` skills are blocked at all times by `scan-harness.sh` (only `minimal` profile lets them through)
- **3-tier permission operation**: allowlist / auto / sandbox usage detailed in `.claude/permissions-guide.md`

---

## 11. Project-Specific Notes <!-- Recommended -->

> This section is updated by AI as issues are discovered during development.
> Humans may also enter initial values.

### Known Pitfalls

<!-- AI appends issues and notes discovered during development. Enter any known issues as initial values. -->

| Issue | Cause | Mitigation |
| --- | --- | --- |
| <!-- Issue summary --> | <!-- Root cause --> | <!-- Mitigation --> |

### Framework-Specific Patterns

<!-- Enter notes specific to the frameworks/libraries in use. AI will also append entries. -->

---

## 12. Claude Code Plugin Settings <!-- Optional -->

<!-- Enter the plugins to use. Remove any that are not needed. -->

| Plugin | Enabled | Purpose |
| --- | --- | --- |
| context7 | yes | Library documentation reference |
| playwright | yes | E2E test execution and debugging |
| mermaid | yes | Architecture diagrams and flow charts (inline in Markdown) |
| pr-review-toolkit | yes | GitHub PR integration |
| sentry | no | Production error investigation (enable as needed) |

---

## 13. Model Selection Strategy <!-- Recommended -->

> Which Claude model — Opus / Sonnet / Haiku — to use for each skill / team / agent.
> Makes the cost / quality / speed trade-off explicit. If unspecified, falls back to the session default.
> Using agents other than Claude Code (Codex / Cursor / Copilot / Gemini CLI, etc.) is covered in §13.7.

### 13.1 Tier definitions

| Tier | Alias | Pinned ID | Use | Cost level |
| ---- | ----- | --------- | --- | ---------- |
| **Frontier** | `fable` | `claude-fable-5-2` | Multi-hour to multi-day autonomous runs, root-cause investigations, hard design decisions (never the default; select it explicitly) | Highest |
| **Critical** | `opus` | `claude-opus-5-6` | Architecture decisions, security audits, complex refactors | High |
| **Complex** | `sonnet` | `claude-sonnet-5-6` | Design, implementation, code review, E2E authoring | Medium (recommended) |
| **Operational** | `haiku` | `claude-haiku-5-5` | Exploration, doc sync, lightweight repetitive work | Low |

> **Prefer aliases**: write an alias (`opus` / `sonnet` / `haiku`) in the `model:` field of
> `.claude/agents/*.md`. Aliases follow model generations, which avoids the failure mode where a
> stale ID stops an agent from launching. Use a pinned ID only in production deployments that must
> lock a version. Check the exact current IDs on the
> [Anthropic Console Models page](https://console.anthropic.com/settings/models).

Older models (`claude-opus-4`, `claude-sonnet-3-5`, `claude-haiku-3-5`, etc.) are discouraged in this template.

> **The default effort differs per model**: `medium` on Opus 5.5 and later / Sonnet 5.5 and later / Haiku 5.5 / Fable 5.2, `high` on every other model that supports effort (`xhigh` on Opus 4.7). A skill's or agent's `effort:` overrides the
> session default, so when review or design work runs on Opus, check that `high` or above is set explicitly. A level saved for Opus 5.5 / Sonnet 5.5 does not carry over to 5.6 (v2.1.354).
> From v2.1.354 `opus` / `sonnet` resolve to 5.6 on most plans (on Enterprise, 5.5 until an admin allows 5.6). Since v2.1.321 the `best` alias resolves to the same model as `opus`. Fable suits multi-hour autonomous runs, but its safety classifiers fall
> back to Opus in the cybersecurity / biology domains.

### 13.1b The effort (reasoning depth) axis

Independently of model choice, **effort** controls reasoning depth (`low` / `medium` / `high` /
`xhigh` / `max`). It acts as a cost/quality dial within a single model, so **where the Opus budget
is limited (for example on a Pro plan), raising effort is more cost-effective than raising the model tier**.

| Where | Field | Example |
| ----- | ----- | ------- |
| skill | `effort:` | `/security-scan`, `/code-review`, `/architecture`, `/refactoring`, `/harness-refine` = `high`; `/adr` = `low` |
| subagent | `effort:` | `security-reviewer`, `planner`, `performance-analyst` = `high`; `explorer` = `low` |
| whole session | `/effort <level>` or `effortLevel` in `settings.json` | — |

> The skills and agents in this template **pin `effort:` but deliberately leave `model:` unpinned**.
> Which model to run is left to the session (`/model`); this section is the guidance for that choice.

> Sonnet 5.5 at `low` tends to report completion without running a real check (official prompting guide; the Sonnet 5.6 guide also says lower effort means the model checks its work less). Keep implementation
> work at `medium` or above and leave the verification gate (`verify-gate.sh`) on the standard profile or stricter.

When to move effort (official best practices; `medium` is the baseline for everyday feature work):

| Situation | Setting |
| --------- | ------- |
| Correctness depends on cases that are easy to overlook (a bug in someone else's code, a flaky test, every reader of a changed schema) | `high` / `xhigh` |
| Quick back-and-forth where a person reviews every result (brainstorming, a first sketch, a rename across a few files) | `low` |
| A hard problem Claude works through alone (hunting a vulnerability). On ordinary tasks it overthinks and rarely beats `high` | `max` |
| Deeper reasoning on one turn only | put `ultrathink` in that prompt (since v2.1.311 the turn runs at `xhigh`; the setting is untouched) |
| Default for a subagent without `effort:` | on the parent's model it inherits the session's effort; on another model it uses that model's saved effort or its default (v2.1.317). Pin it with the env `CLAUDE_CODE_SUBAGENT_EFFORT` (v2.1.316) |

### 13.1c Advisor (consulting a stronger model, optional)

Keep a cheaper main model and have it consult a stronger one only at decision points: plans, recurring errors, completion checks
(`/advisor` or the `advisorModel` setting; Anthropic API only). Sonnet main + Opus advisor and Sonnet main + Fable advisor are the
usual pairings. It costs less than running the stronger model every turn and pays off on long multi-step tasks. It adds little on
short tasks or work that needs the strongest model every turn (raise the main model instead). Switching the advisor also invalidates
the cache, so pick it at session start.

### 13.2 Skill × model recommendations

| Skill | Recommended tier | Rationale |
| ----- | ---------------- | --------- |
| `/prd` | Complex | Requirements structuring; moderate reasoning |
| `/architecture` | Critical | Design mistakes ripple downstream |
| `/plan` | Complex | Task breakdown, dependency mapping |
| `/implementing-features` | Complex | Main TDD implementation workload |
| `/ui-ux-design` | Complex | Design-system alignment judgment |
| `/hig-compliance` | Complex | Cross-screen consistency |
| `/design-system-audit` | Complex | Ratio / token calculations |
| `/code-review` | Critical | Finding quality drives downstream quality |
| `/security-scan` | Critical | Missed vulnerabilities have large impact |
| `/legal-check` | Complex | License / GDPR text matching |
| `/e2e-testing` | Complex | Page Object design, stability |
| `/performance` | Complex | Measurement data interpretation |
| `/refactoring` | Critical | Structural change risk management |
| `/adr` | Operational | Templated record keeping |
| `/review-fix` | Complex | Must correctly understand review intent |
| `/limit-resume` | Operational | Queue formatting and launch prep (the heavy work happens in each task the runner drives) |
| `/always-on` (optional) | Operational | Memory skeleton and launch prep (the heavy work happens in each run the runner starts) |

### 13.3 Team × model recommendations

| Team | PJM | Analyst | Planner | Developer | Reviewer | Tester |
| ---- | --- | ------- | ------- | --------- | -------- | ------ |
| `TEAM_PJM` | Critical | Complex | Complex | Complex | Critical | Complex |
| `TEAM_FEATURE` | — | — | Complex | Complex | Complex | Complex |
| `TEAM_QA` | — | — | — | — | Critical | Complex |
| `TEAM_PLANNING` | Critical | Complex | Complex | — | — | — |
| `TEAM_DESIGN` | — | Complex | — | Complex | Complex | — |
| `TEAM_REFACTOR` | — | — | Complex | Critical | Complex | Complex |

The PJM (lead) role uses Critical because of the judgment precision required.
Reviewer is Critical since audit misalignment is costly.

### 13.4 Subagent × model recommendations

| Agent | Tier | Rationale |
| ----- | ---- | --------- |
| `explorer` | Operational | Lightweight Grep/Read iteration |
| `planner` | Complex | Impact analysis |
| `security-reviewer` | Critical | Missed vulnerabilities are critical |
| `performance-analyst` | Complex | Measurement data interpretation |
| `doc-synchronizer` | Operational | Deterministic diff updates |
| `test-writer` | Complex | Edge-case coverage |
| `verifier` | Complex | Checks the diff against acceptance criteria and verification results |

### 13.5 Cost optimization principles

1. **Use Operational aggressively**: Exploration / sync / templated generation runs fine on Haiku. No need for Opus
2. **Mix tiers in parallel runs**: For `TEAM_PJM --parallel`, don't put everyone on Opus; mix tiers by role
3. **Subagents prefer Haiku**: Single-shot delegation stays lightweight; upgrade to Critical only when needed
4. **Set cost limits on the API key**: See `.agents/pitfalls.md` #6
5. **Monthly usage review**: Check the Anthropic Console; revise tiers if usage drifts from expectations
6. **Never switch models mid-session**: a switch invalidates the prompt cache. Put per-role differences in the `model:` of skills / agents (a subagent has its own cache)

### 13.6 Behavior when unspecified

- A skill / agent with omitted frontmatter `model:` inherits the session default
- The tables here are **recommendations** and may be overridden by project needs
- For a personal "always use Opus" preference, set `model` in `~/.claude/settings.json`

### 13.7 Agent setup (Claude Code and Codex, plus auxiliary agents)

> **Claude Code and Codex are treated as equals**. Both read the shared core (`AGENTS.md` and the skills, hooks and rules under `.agents/`) and each can run every phase alone.
> Whether you use both or one is decided at install time with `setup.sh --agent claude|codex|both` and in the table below.
> Any other agent is auxiliary and acts **read-only** unless it is marked `yes` here (stated in `AGENTS.md`).

| Agent | Use | Role | Write scope | What it reads |
| ----- | --- | ---- | ----------- | ------------- |
| Claude Code | yes | e.g. every phase (owns implementation) | As defined by skills / agents | `CLAUDE.md` (imports `@AGENTS.md`) and `.claude/` |
| OpenAI Codex | yes | e.g. every phase (owns review and verification) | As defined by skills / agents | `AGENTS.md` and `.codex/` |
| Cursor | no | e.g. small in-editor fixes | e.g. `src/**` | `AGENTS.md` (read by default) |
| GitHub Copilot | no | e.g. completion, PR summaries | e.g. none (read-only) | `AGENTS.md` (VS Code needs the setting `chat.useAgentsMdFile: true`) |
| Gemini CLI | no | e.g. cross-cutting research over a large codebase | e.g. none (read-only) | Defaults to `GEMINI.md`. Put `{"context": {"fileName": ["AGENTS.md"]}}` in `.gemini/settings.json` |

> Set the row of the agent you do not use to `no` and leave its adapter out (do not install, or delete, `.claude/` or `.codex/`). How each tool loads files changes between versions, so check the official documentation when you adopt it.

**Rules for using several agents** (defaults; adjust them to the project):

- When you use both, assign each phase an owner. Having a different agent review and verify what the other implemented is a check that does not share the same model's assumptions
- Never have several agents edit the same file at once, and never let auxiliary agents' write scopes overlap
- Quality-gate verdicts and finalized deliverables under `output/` come from the phase owner's skills. When you take in another agent's result, name its source (the agent)
- The mapping of safety mechanisms and their differences is in "Per-agent mapping" in `.agents/guardrails.md`. Prohibitions that must hold regardless of the agent
  (secrets, `--no-verify`, pushing with `--force`) also belong in CI or git hooks, especially when an auxiliary agent may write
- Manage API keys and billing in each tool and never commit them (constitution ⑦)
- If you add an instruction file for an auxiliary agent (`GEMINI.md`, `.github/copilot-instructions.md`, etc.), make it point to `AGENTS.md` instead of duplicating rules
- The model names in §13.1–§13.6 are Claude's. Under Codex, apply the same idea (a stronger model for heavy judgment, a lighter one for exploration) through `[agents]` in `.codex/config.toml`
