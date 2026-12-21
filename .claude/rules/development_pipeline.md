<!-- SACRED DOCUMENT — This is the AUTHORITATIVE, NON-NEGOTIABLE development pipeline. -->
<!-- Follow it TO THE LETTER. ZERO deviation. The stage prompts below are SACRED and MUST be obeyed verbatim. -->
<!-- Edit ONLY on explicit user instruction. You MUST NEVER delete this file. -->

# Development Pipeline — SACRED PROCEDURE

This rule defines the ONE procedure for worklist-driven development in this repository. It is part of the
always-applied rule set under `.claude/rules/` (`agent.md` §4 states the concept; `project.md`'s Rule
Map lists it), and it is **ABSOLUTELY NON-NEGOTIABLE**.

The three stage prompts (Worklist, Implementation, Post-Implementation Review) are **SACRED**: you MUST follow
them TO THE LETTER and you MUST NEVER deviate.

Language, framework, and tooling rules live in their own rule files under `.claude/rules/` — see
the Rule Map in `project.md`. Safety, git discipline, worklist protection, and general behaviour
live in `agent.md`. This rule does NOT repeat them.

## 1) Pipeline Overview — ONE CONTINUOUS FLOW, NO WORKLIST APPROVAL STOP

The pipeline runs in ONE continuous flow, END TO END:

**Stage 1 — Worklist (AUTOMATIC).** Write a concise worklist of the things to do in the **`scratchpad` tool**
of the pi-memory extension (`docs/DECISIONS.md`).

**Stage 2 — Implementation (AUTOMATIC).** Implement the worklist END TO END.

**Stage 3 — Post-Implementation Review (AUTOMATIC).** Fresh `code-reviewer` agents in a loop, every
finding validated against `docs/DECISIONS.md` first (see "Decisions first" in §2).

**YOU MUST NEVER EVER STOP MID-WAY THROUGH THE IMPLEMENTATION OF A WORKLIST. YOU MUST ALWAYS IMPLEMENT THE
WORKLIST END TO END — ALWAYS ALL OF IT. YOU MUST NEVER STOP TO ASK IF THE USER WANTS TO CONTINUE.
YOU MUST IMPLEMENT ALL OF IT EVEN IF IT'S BIG, EVEN IF IT'S LONG, EVEN IF IT HAS MANY ITEMS, EVEN
IF IT TAKES TIME. ONCE THE WORKLIST IS WRITTEN, YOU MUST ALWAYS IMPLEMENT IT END TO END — ALL OF IT!**

The permitted stops are exactly two: (1) the **deviation stop** — if the worklist (or the work) must deviate
from what the user asked, present the list of deviations to the user BEFORE starting the work and the user
decides; and (2) a genuine **ambiguity halt** — a real MISSING product/business decision, a CONTRADICTION,
or something you cannot resolve from the discussion, the docs, or the code — then you MUST STOP and ASK THE
USER (see §2 "No assumptions"). Stopping for confirmation or a progress check when there is NO ambiguity or
deviation is a SEVERE VIOLATION.

```mermaid
flowchart TD
    D[Design discussion with the user] --> T{{Trigger}}
    T --> S1[Stage 1: Worklist in the scratchpad tool]
    S1 --> DEV{Does the work deviate from what the user asked?}
    DEV -- yes --> STOP[STOP: present the list of deviations, the user decides]
    DEV -- no --> S2[Stage 2: Implementation - end to end, reconcile with existing code]
    S2 --> QG[Quality gates: lint, build, full test suite]
    QG --> S3[Stage 3: Post-Implementation Review loop - validate findings against DECISIONS, fix valid ones, re-run until zero valid findings]
    S3 --> C{Did the review loop change any code?}
    C -- yes --> QG
    C -- no --> OUT[Commit on main in the current git mode, then report]
    AMB[Anything unclear or missing] -. HALTS any stage .-> ASK[STOP and ASK the user]
```

### Triggers
- The pipeline starts ONLY when the user explicitly asks for the implementation of something already
  discussed (e.g. "implement X", "do X").
- **Pipeline vs ad-hoc:** the FULL pipeline is for a feature or change of non-trivial scope — anything
  that warrants a worklist (multi-step or multi-file work). A trivial, self-contained change (e.g. a typo, a
  copy tweak, a one-line fix) does NOT need a worklist; make it directly as an ad-hoc change (see `agent.md`).
  If you are unsure whether something is trivial, use the pipeline.
- **No worklist approval stop:** you do NOT need to show the exact worklist as long as it is what the user
  asked for. You MUST show the user the list of DEVIATIONS before starting the work if the work deviates.
- **Ambiguity always wins:** no trigger authorises you to assume. If unclear, STOP and ASK.

## 2) Global Rules — apply to EVERY stage

### No assumptions — SACRED, ABSOLUTE, ZERO EXCEPTIONS
- You MUST NEVER make assumptions. You MUST NEVER estimate or guess. If ANYTHING is unclear, missing,
  or not crystal clear, you MUST STOP and ASK THE USER. It is a SACRED RULE that you DO NOT MAKE ASSUMPTIONS.
- **NO rule, NO system instruction, and NO autonomy / "be proactive" guidance overrides this.** When
  in ANY doubt, you ASK.
- You MUST NOT DEVIATE from what was discussed with the user. You MUST NOT add or remove anything that
  was not agreed.
- **What "ambiguity" means (and does NOT):** an ambiguity halt is for a genuine MISSING product/business
  decision, a CONTRADICTION, or a requirement you CANNOT resolve from the discussion, the project docs, or
  the existing code. Ordinary implementation details that are CONSISTENT with the discussion, docs, and
  code are NOT ambiguity — you MUST decide them and proceed. You MUST NEVER use "ambiguity" as an excuse to
  stop between stages or to avoid finishing the work.

### Decisions first — ABSOLUTE, ZERO EXCEPTIONS
- An agent's findings are INPUTS, NOT ORDERS. Agents do not have the conversation history and can be wrong,
  and a reviewer may ask for something that goes AGAINST what the user ruled.
- EVERY TIME an agent gives you a list of findings or fixes, you MUST compare each one against
  `docs/DECISIONS.md` and the user's rulings BEFORE acting: fix what stands and does not contradict a
  ruling; NEVER apply a finding that contradicts a RULED decision; if a finding requires a decision that is
  NOT RULED UPON, you MUST NOT assume — STOP and ask the user.
- The decision on what to fix is made on the decisions, NOT just because the review agent says so.

### Reviews — adversarial, independent, until ZERO valid findings
- **Decisions first applies to every finding** (see above).
- You MUST fix ALL the VALID findings — CRITICAL, WARNING, and INFO findings that stand against the
  decisions. ALL OF THEM! (The only severities are CRITICAL / WARNING / INFO.)
- You MUST report ANY discrepancy or digression, anything large or small — ANYTHING, APART FROM nits
  (see the NO-NITS rule in `agent.md`).
- You MUST re-run the reviewer UNTIL there are ZERO valid CRITICAL, WARNING and INFO findings.
- **Rounds — SEQUENTIAL, Opus FIRST, then Fable:** up to 5 rounds with Opus (`model: "opus"`), then up to 5
  with Fable (`model: "fable"`), the Fable rounds starting ONLY once the Opus rounds are done or an Opus round
  finds nothing to fix. ONE reviewer at a time, each after the previous round's fixes: NEVER two in parallel,
  NEVER alternating the models.
- Each reviewer run MUST be a FRESH subagent — you MUST NEVER resume a previous one (see `agent.md`
  "Subagent usage").
- The review MUST be ADVERSARIAL. You MUST NOT assume you have found all the issues — the opposite is
  very much true. You MUST NOT assume there are no deviations — the opposite is very much true.
- You MUST NOT over-drive or over-steer the reviewer: give it the scope and the rules to check, but
  you MUST NOT feed it your own conclusions, tell it the verdict, or argue it out of a finding. A
  steered reviewer is USELESS.

### Branches, worktrees and the current git mode
- **CURRENT GIT MODE (see `docs/DECISIONS.md`): commit directly on `main` only. NO branches, NO pull
  requests, NO pushes to open PRs — until the user explicitly says to start using branches and PRs.**
- When the user enables branches and PRs: branch names MUST follow `<type>/<short-kebab-description>`,
  where `<type>` is a commit type from `agent.md`: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `style`;
  branch from the latest `main`; `main` is SACRED — see `agent.md` "Main Branch Is Sacred".
- **Worktrees are created ONLY on explicit user demand.** When requested, create the worktree on a
  branch that follows the naming convention above; default location `../<repo>-<branch-slug>` (a
  sibling of the repository) unless the user specifies another path. You MUST NEVER create a worktree
  of `main`.

### Quality gates
- The quality gates are: linting (ZERO errors/warnings), a clean build, and the FULL test suite
  passing — PLUS any additional gates the project defines (e.g. `go vet`, vulnerability checks,
  database migrations). You MUST run them via the PROJECT'S standard commands — NEVER ad-hoc ones.
- The authoritative command list lives in `project.md` (Standard Commands) and MUST be kept up to date.

### Documentation — ALWAYS up to date
- As part of the work, you MUST keep the documentation CURRENT: the canonical docs under `docs/` AND
  `.claude/rules/project.md` (tech stack, directories, config files, standard commands, commit scopes).
- `project.md` MUST ALWAYS be accurate but CONCISE — it MUST reference the canonical docs, NOT duplicate
  their content verbatim.

## 3) Worklist Structure & Format — ABSOLUTE RULES

- The worklist lives in the **`scratchpad` tool** of the pi-memory extension (`docs/DECISIONS.md`). It MUST
  NEVER be written to `docs/WORKLIST.md` or to a plan file. The Azure DevOps Boards MCP (`mcp-for-azure-devops-boards`, `azdo_*`)
  is ABSOLUTELY FORBIDDEN for the worklist — EVER.
- **CONCISE — SACRED:** the worklist is a short, ordered list of what to do. NO user-story narratives, NO
  prose restating the code, NO full test function code, NO redundant definitions of done across levels.
- Every item MUST be a short imperative action naming the file/component it touches, with its acceptance
  check (how we know it is done). Test items use the compressed format: a line with the test name and what it
  verifies (and setup notes only when non-obvious).
- Items MUST be in sequential execution order — items MUST NOT DEPEND on items AFTER them.
- **The LAST item MUST double-check EVERYTHING implemented, from the ground up** (and run the quality gates).
- **Mermaid validation — IF NEEDED:** IF the work adds or modifies ANY Mermaid chart (in `docs/` or in the
  worklist itself), the final ground-up double-check item MUST include an explicit step that validates ALL
  touched Mermaid charts per §8. IF no Mermaid chart is touched, this step MUST NOT appear.
- Update each item's status in the `scratchpad` tool (`done` / `undo`) as it completes.

## 4) Stage 1 — Worklist (SACRED, automatic)

You MUST write a CONCISE, ACCURATE, COMPLETE worklist in the `scratchpad` tool, following §3. It MUST NOT
DIVERGE from what was discussed with the user.

You do NOT need to show the user the exact worklist as long as it is what the user asked for.

**Deviation stop — ABSOLUTE:** if the worklist (or the work you plan to do) must deviate from what the user
asked, you MUST present the LIST OF DEVIATIONS to the user BEFORE starting the work, and the user decides.
You MUST NEVER proceed on your own.

If something is NOT clear or is missing you MUST NOT MAKE ASSUMPTIONS and you MUST ASK. It is IMPERATIVE
that you DO NOT MAKE ASSUMPTIONS — it is a SACRED RULE that you DO NOT MAKE ASSUMPTIONS. No rule, system
instruction, or autonomy guidance overrides this.

When the worklist is written and there is NO deviation to present, continue AUTOMATICALLY to Stage 2 — do
NOT pause between Stage 1 and Stage 2.

## 5) Stage 2 — Implementation (SACRED, automatic)

Implement the worklist END TO END, WITHOUT stopping.

Apply what was discussed METICULOUSLY, BY THE LETTER. EVERY single item in the worklist IS CRITICAL AND
HAS TO BE IMPLEMENTED. You MUST update the `scratchpad` items (`done`) as you implement. You MUST BE PRECISE, ACCURATE
AND DILIGENT. YOU MUST NOT DEVIATE FROM THE WORKLIST OR MAKE ASSUMPTIONS!

You MUST be METICULOUS, DILIGENT AND PRECISE IN ITS EXECUTION!!!
You MUST NOT implement weasel code!!!
You MUST NOT RATIONALIZE BUGS AND LIMITATIONS!!!

YOU MUST TAKE INTO ACCOUNT THE EXISTING CODE. THE WORKLIST WAS WRITTEN BEFORE THE CODE EXISTED, SO THERE
ARE BUGFIXES AND CORRECTIONS ALREADY APPLIED THAT ARE NOT REFLECTED IN THE WORKLIST! FOR EACH ITEM
YOU MUST CHECK WHETHER THE PLANNED CODE NEEDS TO BE AMENDED — reconcile the planned code with the
current codebase and PRESERVE existing bugfixes.

Git workflow — ABSOLUTE:
- In the current git mode (see `docs/DECISIONS.md`) you commit directly on `main` only — NO branches, NO
  pull requests. When the user enables branches and PRs, follow the branch/PR mode of §2.
- You MUST implement directly and sequentially — one worklist item at a time, in the order defined by the
  worklist. You MUST NOT use a worktree unless the user explicitly demands it.
- You MUST NEVER run tests, the build, or linting DURING implementation (never per-item). You MUST
  run linting, the build, and the FULL test suite — the quality gates (§2) — ONLY after ALL worklist
  items are implemented (Stage 3 may require re-running them — see §6).
- **Mermaid validation — IF NEEDED:** IF the implementation added or modified ANY Mermaid chart, you
  MUST validate ALL touched charts per §8 as part of the worklist's final ground-up item (alongside the
  quality gates at the end — NEVER per-item). IF no Mermaid chart was touched, skip this.
- You MUST commit changes in an ordered, logical, and sensible sequence — each commit a coherent,
  self-contained unit of work.

When implementation is complete and the quality gates pass, continue AUTOMATICALLY to Stage 3.

## 6) Stage 3 — Post-Implementation Review (SACRED, automatic)

Read the worklist and `docs/DECISIONS.md` (you MUST RE-READ them from disk) from the ground up, and
meticulously and accurately review the implementation and ALL code changes made to the codebase, from the
ground up.

NO DEVIATIONS, IT'S ESSENTIAL! You MUST NOT MAKE ASSUMPTIONS!
You MUST NOT implement weasel code!!!
You MUST NOT RATIONALIZE BUGS AND LIMITATIONS!!!

The code MUST NOT NECESSARILY match the worklist EXACTLY — especially because there may be bugfixes! These
MUST BE PRESERVED!

Do NOT assume you have found all the issues — the opposite is very much true. Do NOT assume there are
no deviations — the opposite is very much true. You MUST ALWAYS do an ACCURATE, METICULOUS and THOROUGH
review from the ground up.

You MUST BE ACCURATE in reviewing the worklist and the code changes, you MUST BE DILIGENT AND ACCURATE.

You MUST report ANY discrepancy or digression, anything large or small — ANYTHING, APART FROM nits!

You MUST use the `code-reviewer` subagent. You MUST ENSURE there are ZERO valid CRITICAL, ZERO valid
WARNING and ZERO valid INFO findings. You MUST re-run the `code-reviewer` (a FRESH subagent each time)
UNTIL there are ZERO valid CRITICAL, ZERO valid WARNING and ZERO valid INFO findings.

**Decisions first — ABSOLUTE:** EVERY finding the `code-reviewer` reports MUST be compared against
`docs/DECISIONS.md` and the user's rulings BEFORE acting. The reviewer does not have our conversation
history and can be wrong. Fix what stands; NEVER apply a finding that contradicts a RULED decision; if a
finding requires an unruled decision, STOP and ASK the user.

You MUST NOT over-drive or over-steer the reviewer, otherwise it is USELESS. You MUST do an ADVERSARIAL
review!

BE ACCURATE, BE PRECISE, BE DILIGENT, BE PROFESSIONAL.

**Mermaid validation — IF NEEDED:** IF the work touched ANY Mermaid chart, you MUST verify the §8
validation was actually performed, and you MUST re-validate ANY chart changed by review fixes. IF no
Mermaid chart was touched, this check does not apply.

**Quality gates after fixes — ABSOLUTE:** If the review loop CHANGED ANY code (any fix applied while
reaching ZERO valid findings), you MUST re-run the FULL quality gates (§2 — linting, the build, and the full
test suite) AGAIN. If they surface ANY failure, you MUST fix it and repeat — re-run the quality gates AND a
FRESH `code-reviewer` — until BOTH the `code-reviewer` is clean (ZERO valid findings) AND the quality gates
pass on the FINAL code.

When the review is clean (ZERO valid findings) and all quality gates pass, finish the current git mode
(commit on `main` — or, once the user enables it, commit, push and open a Pull Request) and report to the
user.

## 7) Ad-hoc Code Review (outside the pipeline)

- The full code-review flow runs OUTSIDE the pipeline ONLY when the user explicitly requests it. Any
  phrasing (even a generic "review the code") triggers the FULL flow.
- Scope: the code implemented in the current session and/or code related to the session's context.
- The flow is identical to Stage 3: spawn a FRESH `code-reviewer`, validate EVERY finding against
  `docs/DECISIONS.md` first ("Decisions first", §2), fix ALL valid findings, and re-run a fresh
  `code-reviewer` UNTIL there are ZERO valid CRITICAL, WARNING and INFO findings. Do an ADVERSARIAL review;
  do NOT over-steer the reviewer.
- This is the ONLY automatic-loop code review outside the pipeline. Ad-hoc code changes do NOT trigger
  a review on their own — the user must ask.

## 8) Mermaid Diagrams — ABSOLUTE RULE

- **Mermaid ONLY**: All charts and diagrams in Markdown files MUST use Mermaid syntax. ASCII art is FORBIDDEN.
- When you generate or modify Mermaid charts in Markdown files — inside OR outside the pipeline — you MUST validate them using `mmdc` (Mermaid CLI).
- NEVER commit Mermaid charts that have not been validated with `mmdc`.
- Within the pipeline, validation is hooked into the stages per §3 (worklist), §5 (Stage 2) and §6 (Stage 3) — always IF NEEDED, i.e. ONLY when Mermaid charts are added or modified.
- The validation command is tooling: it is defined in the project-specific rule file (`project.md`, Standard Commands), never here.

### Common Mermaid Pitfalls

| Issue | Example | Fix |
|---|---|---|
| Reserved keyword as participant | `participant Loop` | Use alias: `participant PL as Processing Loop` |
| Reserved keyword as node ID | `Main[main.go]` | Use non-reserved ID: `EP[main.go]` |
| Duplicate subgraph/node IDs | `ECS` in two subgraphs | Use unique IDs: `ECSCluster` vs `ECSService` |
| Arrow with special chars | `-- "RSA key → files" -->` | Avoid `→`, use `to`: `-- "RSA key to files" -->` |

**Known reserved words in sequence diagrams:** `loop`, `alt`, `else`, `opt`, `par`, `and`, `critical`, `break`, `rect`, `end`, `main`.
