---
name: h0-implement
description: "h0: build a change task in its worktree, the whole change in one session from task.md and decisions.md (full lane: one phase), with tests and commits. Runs as the implement stage. Use when asked to implement a task or h0-implement."
argument-hint: "<task id | issue | roadmap id> [phase N (full lane)] [task=<id>] [mode=interactive|auto] [stage=implement:p<N> run=<run>] [deadline=<time>]"
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Bash
  - Task
---

# h0-implement

<!-- h0:load preamble stage-protocol -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/stage-protocol.md`: how a task stage starts, works and ends.
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

Build the change so that a reviewer finds in the code every criterion and agreed decision,
proved by tests that would fail without it, in one commit on the task's branch. `task.md`
and `decisions.md` say what to build; this skill decides only how, inside them.

Limits:

- The task's criteria and decisions only, the smallest change that meets them; nothing
  they don't ask for.
- Code only in `WT` on `BRANCH`. Never push, never write to the tracker.
- Never weaken a proof (§4).
- Every test, install, lint-with-tests or migration run goes through `$CAP -C "$WT" <cmd>`
  (h0-build's hard rule 4, `$H0/skills/h0-build/SKILL.md`), one at a time (`touched_checks.py`
  runs its suites side by side itself); a killed run is rerun narrower, never with higher limits.

## Task stage

Stage: `implement:p<N>` (kind change). Lean lane, every change task's lane: one stage,
`implement:p1`, the whole change. Full lane (on request): one plan phase per stage, as
[Full lane](#full-lane) says. Done check (`h0-task.py end`): every Progress box of the
stage's phase reads `- [x] … — <sha>`, the sha is on the task's branch, and `result.json`
reports no diff guard block. Before writing `done`, run `python3 -I "$H0/scripts/h0-task.py"
check <id> implement:p<N>` and fix what it prints.

| reads in `TASK_DIR` | writes |
| --- | --- |
| `task.md`, `decisions.md`, `questions.md` (answered), the mailbox; `$H0/skills/h0-build/references/tests.md` | the commit on `BRANCH` in `WT`; `plan.md` (Progress only, §6); `phase-notes.md`; `proof/` and `proof.md` for a change a user sees (§3); `RUN_DIR/partial-p1.patch` on failure; `decisions.md` (`By: implementer`) and `questions.md` for departures |

`result.json` also carries `"guard_block": <n>`: 0 once the commit passed the pre-commit
hook, else the number of diff guard `block` rows still failing.

Interactive (`/h0-implement <task>`, or `task=` without `mode=auto`): one stop before the
commit (§5) and one for a departure that changes what was agreed (§7). Auto: dirty paths it
didn't touch stay out of the commit, departures follow §7. No argument: list the change
tasks whose next stage is implement and ask which.

## 1. Start

1. **Worktree.** `WT` empty (the task's first heavy stage): `eval "$(python3 -I
   "$H0/scripts/h0-resources.py" ensure <id>)"` creates or reuses the task's worktree,
   branch and database (prints `WT`, `BRANCH`, `DB`, `BASE_SHA`); add `--env
   <feature_flags.env>=<flags>` when the task names a feature flag. Exit 1: end `failed`
   with its message. Interactive, the user may say to work in the current checkout.
2. **Watchdog.** `python3 -I "$H0/scripts/h0-resources.py" watchdog` starts the memory
   watchdog for the profile's worktree root unless one runs (it never stops one), so test
   runners are killed before the machine freezes, also when the queue started this stage.
   Exit 1 or `skipped`: say so in `notes` and go on.
3. **Read** the task, its criteria and decisions, then the code they touch: `python3 -I
   "$H0/scripts/implement_reading.py" --task-dir TASK_DIR --worktree "$WT" --out
   RUN_DIR/reading.md` gathers the files and functions they name (bodies, call sites, the
   tests that name them) into one file; read it whole, then search only for what it lacks. A commit of this task already on the branch: an earlier run got that far (`git -C
   "$WT" log`, `status`, `diff`); check its work and go on from there.

## 2. Build

Build the smallest change that meets every criterion and agreed decision, nothing they
don't ask for. Tests prove each criterion and fail without the change: red first where
they can be, expected values from the criterion, an existing test extended before a new
one added. Code reads without comments: when a line seems to need one, change the code (a
clearer name, a small named function, an assert, a test); a comment only for a trap or why
something unusual is needed, never what the code does, none in tests. No h0 ids (`AC-3`,
`D-4`) in code or test names. The project's rules bind (agent docs, the profile's project
rules and `rule_files`, lessons, the feature's overrides). The change carries what the project
wants in every PR of its kind, the profile's `changelog` entry first (its rule says when none:
then say why in the notes); send refuses a change without it.

## 3. Show it working

A change a user sees (an AC tagged user-visible in `task.md`, or a changed path under the
profile's `paths.frontend`) is run before the commit, since this lane has no proof stage:
on the task's stack (`eval "$(python3 -I "$H0/scripts/h0-resources.py" ensure <id> --stack
--slot-wait 600)"`; `stack-stop <id>` after, also on failure), walk each user-visible
criterion as its user would and record it with the h0 recorder
(`$H0/skills/h0-video/SKILL.md`): a screenshot of each state that shows a criterion, a
short video for a flow, into `TASK_DIR/proof/`. `TASK_DIR/proof.md` has one line per
user-visible criterion: `AC-n` → file → what it shows. What you see contradict a criterion
is fixed now, like a red test. No stack (exit 3): `AC-n unproven: no stack (<reason>)`
lines, and go on. Nothing a user sees: no `proof/`.

## 4. Checks, never weakened

Run the touched tests and lint on the touched files in one call, side by side:
`python3 -I "$H0/scripts/touched_checks.py" --worktree <WT> --base <base> [--add <test file or
folder>]...` (the change's test files and lint come from the diff; `--add` the areas it
touches; its docstring says the rest). A line it prints as unmatched is run by hand. Red: fix
the cause, in the code, or in the test when the test is wrong about the task, then rerun only
the red run's command (its log's first line).

A proof is never weakened to get green. None of these, in tests, config or code:

- an expected value, snapshot or fixture changed to match what the code does;
- `skip`, `xfail`, `only`, `todo`, a deleted or commented-out test or assert, a narrower
  selection in the check command;
- a longer timeout, a retry, a sleep or a wait added to make a run pass;
- `noqa`, `eslint-disable`, `type: ignore`, `@ts-ignore`, a relaxed lint, type or
  coverage setting.
- an edit to `<task>/checks/acceptance/` outside `$H0/templates/acceptance-checks.md` "A wrong check" (a check
  that would have to expect less is a question, §7).

Exception: a test whose old behaviour `task.md` or a recorded decision retires; name it in
the notes. Before committing, read the staged diff of test and config files for these. A
check that passes only by one of them is red (§8).

## 5. Commit

1. **The set**: the repo files this stage edited or created, never `_h0_context` (shown by
   `git status`, the checkout's `.git/info/exclude` lacks it: say so). Other dirty paths
   stay out; auto lists them in the notes.
2. **Stop (interactive)**: one message with the tests and pass counts, what §3 showed, the
   dirty paths, the commit message. Answers: `ok`, free text to change the message or the
   set, `stop`.
3. **Commit**: `git -C "$WT" add -- <paths>` (never `-A` or `.`); message `<type>(<id>):
   <task title>`, type by what the change does (`feat`, `fix`, `refactor`, `test`,
   `chore`); body only `Refs: #<issue>` when the task has one (`h0-task.py get <id>
   issue`); no `Co-Authored-By`.
4. **Hook**: it runs the project's checks, the diff guard and the boundary checks.
   Blocked: fix the cause, commit again; never `--no-verify`, `--amend` or a changed
   `core.hooksPath`. A diff-guard flag judged wrong: `H0_GUARD_SKIP=<reason> git commit …`,
   the reason in `notes`.

## 6. Progress and notes

Write `plan.md` with only this (the done check reads it):

```
## Progress

### Phase 1: <task title>
- [x] built, tests and lint green — <short sha>
```

Then a `## Phase 1: <task title> — <short sha>` block in `phase-notes.md` (read by the
review, the handover and a later run): `Changed:` what changed; `Tests:` new or extended
tests and their red runs; `Checks:` commands with pass counts; `Shown:` `proof.md`, or why
not; `Departures:` none, or where the code differs from the task, why, D-id or Q-n;
`Dirty paths left:`; open points.

## 7. When the task doesn't fit

The code or a check says the change can't be built as `task.md` and the decisions say.

- Interactive: what was agreed, what you found, what it means for the user; then a
  question in `$H0/templates/question-format.md`'s shape (A the adaptation).
- Auto: adapt and go on while the criteria, `## Approach constraints` and the recorded
  decisions hold (a `decisions.md` block, a `blocks: no` question, a `Departures:` line).
  One that changes any of them: `blocks: yes`, A the adaptation, B back to refine
  (`h0-task.py rewind <id> refine`); save the work as §8 does, end `blocked`, reason
  `question`.

## 8. When checks stay red

After a fix fails, one narrower retry (a smaller change, the failing test alone, the
cause read from its output). Still red: `git -C "$WT" add -N <new files of the set>`,
`git -C "$WT" diff HEAD > "$RUN_DIR/partial-p1.patch"`, leave the worktree as it is, a
`Blocked:` line in the notes (the command, its last error, what was tried), end `blocked`,
reason `failed`, `partial: runs/<run>/partial-p1.patch`. Past `deadline=`: at the next safe
point save the patch the same way, outcome `stopped`.

## 9. Finish

- Auto: `result.json` with `guard_block`; `notes` one line: sha, tests with pass counts,
  what §3 showed, departures. `artifacts.wrote` names every task file changed.
- Interactive: the sha, the tests, what §3 showed, and the next step: `/h0-build <id>`
  (self-check next) or `/h0-hub add <id>`. End the stage as the protocol says.

## Full lane

A task on lane `full` (the user asked for it) has a phased `plan.md`, and each
`implement:p<N>` stage builds one phase of it, with checkpoint reviews. Read
`references/phases.md` now (again after a compaction) and follow it: it replaces §1.3,
§2, §3 and §6 and adds to the rest.
