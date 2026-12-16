---
name: h0-plan-review
description: "h0: check a plan.md before code is written: every criterion and risk has a test, every promise a phase, the plan fits the decisions and the code. Runs as the plan-check stage. Use when asked to review or check a plan."
argument-hint: "<task id | issue | roadmap id> [task=<id>] [mode=interactive|auto] [stage=plan-check run=<run>]"
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Bash
  - Task
---

# h0-plan-review

<!-- h0:load preamble stage-protocol question-format -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/stage-protocol.md`: how a task stage starts, works and ends;
   - `$H0/templates/question-format.md`: how decisions are put to the user (before the first question).
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

A plan is cheap to change and code is not. This skill reads a plan the way the implementer
and the reviewers will later lean on it, and says where it will let them down: a criterion
nothing proves, a failure the pre-mortem named but nothing answers, a claim about the code
that is false, a Progress list the implementer can't follow.

Limits:

- Review the plan, not the code: read code and run read-only probes (`grep`, `git log`,
  the profile's guards), never tests, builds or migrations.
- Write only in `<task>/`: `plan-review.md`; `plan.md`, `plan-brief.md` and `decisions.md`
  when a fix is applied; `questions.md` and `decisions.jsonl`.
- Consequence first, plain words, one idea a line, in findings and questions alike.

## Task stage

Stage: `plan-check` (kind change). Done check (`h0-task.py end`): `plan-review.md` has a
verdict, and every list or table line in it that names `critical` or `major` says `applied`
or `rejected: <why>`. A plan edited after the review makes the review stale, so
`plan-review.md` is written after the last plan edit. Before writing `done`, run
`python3 -I "$H0/scripts/h0-task.py" check <id> plan-check` and fix what it prints.

| reads in `TASK_DIR` | writes in `TASK_DIR` |
| --- | --- |
| `plan.md`, `plan-brief.md`, `task.md`, `decisions.md`, `research.md`, `checks/` when present (the acceptance checks: read only; a check that contradicts the agreed criteria is a question, never a fix); the glossary (`<ctx>/project/glossary.md`, `<WORK>/glossary.md`); UI changes: the app map (`h0-appmap.py show`), the UX baseline; the behaviour rules of the areas the change touches (`h0-appmap.py rules --area`) | `plan-review.md` (§4, always); `plan.md` and `plan-brief.md` when a fix is applied; a glossary entry when a fix adds one; one ledger block per applied or rejected finding in `decisions.md` (format of `$H0/skills/h0-build/references/decisions.md`, `By: user` or `By: triage`); `questions.md` (auto); `decisions.jsonl` (interactive). Every changed file goes under `artifacts.wrote` |

Interactive: §5's questions, each answer a `decisions.jsonl` line. Auto: plan-layer fixes
are applied by the rules of §5; intent-layer findings are blocking questions.

## Modes

Every run does all of §2 and §3 (the plan's claims checked against the code).

| called as | triage by | output |
| --- | --- | --- |
| `/h0-plan-review <task>`, or `task=<id>` without `mode=auto` | the user, in the question format | `plan-review.md`, the plan edits |
| `task=<id> mode=auto` (the queue) | §5's auto rules | the same, plus `questions.md` |

An issue or roadmap id is resolved to its task first (stage protocol, step 0).

## 1. Load

Read fully: `plan.md`, `plan-brief.md`, `task.md` (criteria, `## Approach constraints`,
`## Sources`), `decisions.md`, `research.md`, the user's `notes.md`, answered
questions, the mailbox entries, `feature.md`, the glossary, the lessons, the review
rules' `README.md`, the profile's `test_layers` and `testing:`,
`$H0/skills/h0-build/references/tests.md`. The plan's only valid shape is
`$H0/skills/h0-plan/references/plan-format.md` with Progress as `progress-format.md`
beside it.

A plan with `### Success Criteria` under a phase, Progress boxes grouped under
`#### Automated` / `#### Manual`, or an `## AC map` / `## AC traceability` instead of
`## Risk and test map`: say "this plan uses the old layout; re-plan it with /h0-plan" and
stop. Task mode: write no review, end `failed` with that line as `notes`.

A `plan-review.md` newer than `plan.md` with rows still `pending`: take up those rows (§5)
instead of reviewing again.

## 2. Checks against the plan's own promises

Each check names the finding it produces; the severity scale is in §4.

1. **Criteria.** Every `AC-n` of `task.md` is in a row of `## Risk and test map`, or under
   `### Not tested` with a reason a reviewer would accept. Each row's Layer is one of the
   seams in `## Test strategy`. A missing AC or a row at an unlisted seam: critical.
2. **Pre-mortem.** Every reason has its answer, and the answer is really there: the phase
   change it names appears in that phase's Changes, the `R-n` it names exists with Source
   `pre-mortem` and a "Fails if" that the failure would trigger. Missing: major.
   `### Worries` has a row for each worry `h0_worries.py match` returns for the plan's files
   and the task's ACs (rerun it); a `prevent` row's step or `R-n` exists; a `watch` row is a
   check a reviewer can actually run; an `accept` row says why. A missing row, or `accept`/
   `watch` on a consequence that is serious and hard to undo with cheap prevention: major.
3. **Test strategy.** Per `tests.md`: each row has a source and a trigger that can happen
   today, the cheapest layer that reaches the real path, a "Fails if" that would go red;
   an abuse row when the change checks access or takes input; a rule checked across states
   is one class table; helpers named once, existing first; the stated budget within the
   profile's `guards.test_budget` (tests.md "Budget"), or argued. `Not tested` past five lines means the task is too
   big. A gap on a risk path (locks, permissions, deletion, migrations, job commit or
   cancel): major; elsewhere minor.
4. **Progress.** One `### Phase N: <title>` per `## Phase N: <title>`, same order and
   title; one box per item of the phase's Checks and Manual, numbered `<phase>.<n>` in the
   same order, manual boxes starting `manual:`; no checkbox outside Progress. h0-implement
   and the done checks read only this section, so any mismatch is critical.
5. **Promises.** What `## Overview` says is true when done, each promise and watch-out in
   the brief or mailbox, and each `## Starting point` unknown the approach rests on, is
   built or probed by a named phase and proved by a row or a check. A promise no phase
   builds: major.
6. **Checkpoints and order.** `[checkpoint]` on the last backend phase, the last phase,
   and every phase touching a migration, permissions, deletion or job commit and cancel
   paths. Each phase leaves the code working on its own. Missing on a risk path: major.
7. **Scope of the diff.** Every change in a phase that the feature doesn't need has a row;
   each rule the change enforces has its sibling paths listed as changed, checked or
   reported; a `changed` row has a reason a reviewer would accept and its own commit.
   `## Rule owners` gives each rule one owner; a second copy without a recorded reason:
   major.
8. **Agreement.** The plan does what `## Approach constraints`, answered questions,
   `decisions.md` and the notes settled; `## Not in this change` drops no
   criterion; `## Why this approach` compares real alternatives and each claim cites a
   Starting point fact or a D-id. A contradiction with a decision the user made is never fixed
   by editing the plan alone (§4, intent). A criterion that changes a behaviour rule of its
   areas (`h0-appmap.py rules`) without saying `was: …`: a question (intent).
9. **Screens**, only when the change touches the UI (`task.md` has `## Screens`, or a
   planned file is under the profile's `paths.frontend`); skip it otherwise. Hold
   `## Screens` against the app map (`h0-appmap.py show`, with `HAS_APP_MAP=1`),
   the task's `## Screens`, the UX baseline (`ux.baseline`, default `$H0/templates/ux-baseline.md`)
   and `ux.conventions`, and read the sibling screen it names:
   - a new screen nobody can reach without typing its URL (no menu entry, link or
     redirect a phase builds), or a way in no phase builds: major;
   - a section missing on a UI change, or a screen with no row: major;
   - a state skipped (empty, loading, error, pending) where it can happen, or a state
     that can break with no map row and no `Not tested` line: major when data can be lost
     or a user is stuck, else minor;
   - a departure from the baseline, a convention or the matching screen with no reason,
     a phone layout missing while `ux.phone` is `required`: minor; major when it changes
     what people do (a new navigation model, a changed start screen nobody decided);
   - a design followed where it conflicts with the app, contradicts itself or is plainly
     bad UX, or a design changed silently: intent, major (the question the plan should
     have asked);
   - app map changes no phase makes: minor.
10. **Terms.** Hold the task's criteria, the plan's risk rows, `## Screens` and the
   phases' new names against the glossary (plan-format.md, "Terms"). A domain term used
   but missing, or a label, name or wording that differs from its entry or is an _Avoid_
   word: plan layer, minor (the fix adds the entry from its sources, or uses the term);
   major when two readings give different numbers or behaviour. A missing or `Open:` term
   whose meaning no source settles: intent, major (the definition question to ask).
11. **Sources.** `## Sources` exists and each line says what the source gave. Every source
   `task.md` lists, and each design, ADR or review thread the change falls under, is there
   or has a line saying why it doesn't apply: a skipped one is major (the plan may contradict
   it). A Starting point fact whose file is not in Sources: minor. Read the plan's sources
   from there instead of searching again.

## 3. Deep: the riskiest claims against the code

Pick the three to five claims that would cost the most if wrong: a function exists and
behaves as described, a list of callers is complete, a seam really reaches the path, an
existing pattern is reused rather than rebuilt, the data scale. For each, read the code:
paths exist, symbols grep, callers the plan doesn't name (each one changes behaviour too),
an existing copy of a rule the plan adds, an import the profile's `guards.graph` or
`guards.boundary_check` would refuse. Wide searches go to one read-only subagent with
narrow questions and the paths; check yourself every result a finding rests on. Record each
claim with `confirmed`, `wrong` (a finding) or `unknown` (what would settle it).

## 4. Findings and the report

One finding per problem, related ones merged, at most ten. A clean plan is a result: say so
in the verdict and pad nothing.

- **Id** `P-n` from `h0-task.py next-id <id> P`, kept across re-reviews
  (`$H0/skills/h0-build/references/findings.md`). A plan finding stays a `P-n`: its fix
  goes into the plan, not into the ledger of bugs.
- **Severity.** critical: the plan as written builds the wrong thing, can't be built, or
  breaks what reads it. major: a likely bug, rework or reverted PR. minor: a reviewer
  comment or wasted time. Below that (wording a reader gets anyway): not a finding.
- **Layer** (where the fix goes back to). `plan`: the plan misses or contradicts what is
  agreed; the fix is a plan edit. `intent`: the plan follows the agreement but the
  agreement looks wrong or incomplete (a criterion that can't be met as written, a
  decision the code facts contradict, a pre-mortem reason only a behaviour change answers,
  a criterion nobody wrote). The fix is a decision by the user first, then a plan edit;
  never patch the plan around it.

Verdict, as findings.md: `Approve`, `Approve with fixes` (only plan-layer critical or major,
each with a fix), `Rework` (an intent-layer critical or major, or the approach doesn't hold),
`Incomplete` (§3's code checks couldn't run; say which).

`<task>/plan-review.md`:

```
# Plan review: <change id>

Verdict: <verdict> · <one line, consequence first>
Plan: <base sha from the plan's front matter>, <date>
Checked: <claims confirmed / wrong / unknown, probes run>

## Findings

### P-1 · critical · plan: <what goes wrong, for whom>
<one or two lines: what a user, the implementer or a reviewer runs into>
Evidence: <plan section, path:line, command and output>
Fix: <the plan edit; A (recommended) and B only for a real choice>

## Triage

| finding | severity | layer | decision |
| --- | --- | --- | --- |
| P-1 | critical | plan | applied (Fix A) |
| P-2 | major | intent | applied (Q-4: B) |
| P-3 | minor | plan | deferred: phase 2 rewrites that helper anyway |
```

The done check reads every list and table line that names critical or major, so those words
appear only in `###` headings and Triage rows, and Evidence and Fix are plain lines, not
bullets. Decision words: `applied (Fix A|B|own)`, `applied (Q-<n>: <letter>)`,
`rejected: <why>`, `deferred: <why>` (minor only), `pending` (not decided yet).

## 5. Triage

**Applying a fix.** Edit `plan.md` as little as the fix needs, in every place it shows (the
phase, the map, Progress kept in step with Checks and Manual, the Overview); the brief when
its lines change. Then `h0-task.py check <id> plan` must still pass and §2's Progress check
still holds. One ledger block per applied or rejected finding. A fix that would reverse a
decision the user made is intent-layer, whatever it looked like.

**Interactive.** Show the verdict and one line per finding, consequence first. Then ask in
the question format: critical and major first, one question each (A the recommended fix, B
another fix or "keep the plan" with what that risks); the minor ones together as one
question (A apply all, B name the ones to skip). An intent finding is asked as the
decision itself ("an archived notebook can still be copied: A block it, B allow it"), not as
"apply the fix?". Apply each answer, log it (`decisions.jsonl`, a ledger block
`By: user`), then write the Triage table. `stop` keeps the rest `pending`.

**Auto.**
- Plan layer: apply the recommended fix of every critical and major, and of a minor
  when the edit is a line or two; the rest `deferred: <why>`. Ledger blocks `By: triage`.
- Intent layer: one `blocks: yes` question each in `questions.md`, the finding's
  consequence as its title, the row `pending`. Apply the plan fixes first, then end
  `blocked`, reason `question`. On the run after the answer, apply it and write
  `applied (Q-<n>: <letter>)` or `rejected: <the answer's reason>`.

## 6. Finish

- Interactive: reply with the verdict line, one line per applied fix, what is still open,
  and the next step (`/h0-implement <change> phase 1`, `/h0-build <id>`, or `/h0-hub add
  <id>`). End the stage as the protocol says.
- Auto: `result.json`; `notes` is the verdict and the counts (applied, deferred, blocking).
