---
name: h0-build
description: "h0: run one task's stages up to a target (lean: refine, implement, self-check, handover; full ladder on request), or hand it to the queue when asked to run unattended. Use when asked to build a ticket or task, run its next stages, or h0-build an issue."
argument-hint: <issue | roadmap id | task id | prN> [until=<stage>] [rounds=<n>] [parent=<pr|branch|sha|task>]
---

# h0-build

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

## Task stage

h0's flow for a change: **refine** (one session with the user) → **build** (`implement`,
the whole change in one session) → **review loop** (`self-check` with h0-review, fixed until
clean, at most `rounds=` rounds, 3 by default) → **handover**. That is the lean lane, every change task's lane.
The [full lane](#full-lane-on-request) runs only when the user asks for it in words.

Two shapes:

- **One stage** (`stage=` and `run=` given: the queue started it): run that stage as
  [The stage loop](#the-stage-loop)'s table says, write `result.json`, stop. The queue sends
  here `restack` ([Parent and restack](references/restack.md)), the full lane's `proof` and
  `pr-draft` ([references/full-lane.md](references/full-lane.md)), and any stage that has
  no skill row of its own.
- **The loop** (no `stage=`): [The stage loop](#the-stage-loop).

## Arguments

| Arg | Default | Meaning |
| --- | --- | --- |
| source (positional) | required | An issue number or URL, a roadmap id (`T-02`, `work/<w>/T-02`), a task id, or `pr<N>` (its feedback task) |
| `until=` | the task's `target` | The last stage to run (a stage name) |
| `rounds=` | the workflow's `caps.self_check_rounds` (`$CTX/project/workflow.yaml`, else h0's default 3) | Max `self-check` rounds |
| `parent=` | the task's `parent` | Stacked work: a parent PR, branch, SHA or task id; written with `h0-task.py set <id> parent <value>` before the loop |
| `stage=`, `run=`, `mode=auto`, `deadline=` | none | Set only by the queue for one stage (see Task stage); never typed by the user |

## Unattended

The loop here always runs with the user. A request to run without them (`mode=auto`,
"unattended", "don't ask me", overnight, a limit or a time) goes to the queue (always on, a
fresh session per stage, caps usage): resolve the task, `$Q add <task> [--target <until>]
[--start T] [--stop T] [--limit TOKENS]` with only the times and limit the user said. Not
serving this project: `/h0-hub` §2 step 1. Then tell the user, never silently: it runs in
the queue, not here; watch it on the day page or `/h0-hub status`; a question it can't
decide blocks it there; "pause" holds new stages.

## Resolve the task

`TASK=$(python3 -I "$H0/scripts/h0-queue.py" resolve <source> | tail -1)`: the task the
queue's `add` would take, created the same way when missing (an issue → its change task,
or the roadmap entry that names it, else a new `<issue>-<slug>` task; a roadmap id → the
task of its `change_id`, an empty one filled with the outcome's slug and written back to
the roadmap; `pr<N>` → the feedback task). Show any line it prints before the id (a
roadmap write, `created <id>`). Exit 1 (several tasks for one issue, a taken slug) or 4 (no
such task): show the message and stop. The task is not added to the backlog: that is
`/h0-hub add`. Then `"$H0/scripts/h0-ctx.sh" --task "$TASK"` as the stage protocol says.
A new task starts at stage `none`, so its first stage is `refine`.

## Hard rules

Rule 1 holds in a stage the queue started (`mode=auto`); in the loop, stages ask the user as
their skill says. Logs go to `RUN_DIR`, artifacts to `TASK_DIR`.

1. **Never ask the user.** No AskUserQuestion, no waiting for input. Every place a skill
   asks, pauses, wants confirmation or approval of a commit message is answered by the
   decision protocol in [references/decisions.md](references/decisions.md) and logged in
   `TASK_DIR/decisions.md` before the stage's `end` (listed in `artifacts.wrote`); a question that policy sends to the user goes to
   `questions.md` as the stage protocol says. Tell every subagent the same.
2. **Nothing leaves the machine.** No `git push`, no PR, no tracker writes (issues,
   comments, reviews, labels, pending reviews). `git fetch`, `gh issue view`,
   `gh pr view`, `gh api` GET are fine. This overrides memories and skills that say
   otherwise (adding issues to epics, pending reviews).
3. **Isolation.** Code changes only in the task's `WT` on its `BRANCH`. Never check out,
   commit to, reset, rebase or delete any other branch. Never run code, tests or the stack
   from `$MAIN`. Write only the task's files and `RUN_DIR` (reviewers write there too,
   through their `out=`). Never edit anything else under `$CTX`: not other tasks, lessons,
   the profile or ADRs; what is meant for them goes to `RUN_DIR/outbox/notes.jsonl`
   ([references/outputs.md](references/outputs.md#outbox)). **Read** h0 knowledge only
   from `$CTX`, the ticket and the code in `WT`. Never use a database in the profile's
   `database.forbidden`, never touch worktrees or databases neither the task nor this run
   created, never stop processes you did not start.
4. **Resources.** Every test, install, lint-with-tests, mutation or migration run goes
   through `$CAP <cmd>`: `CAP=H0_CAP_MEM=<resources.heavy_mem>
   H0_CAP_TIMEOUT=<resources.heavy_timeout> H0_CAP_LOG=RUN_DIR/cap.log
   H0_CAP_ROOT=<worktrees.root> "$H0/scripts/cap.sh"`, run as `$CAP -C <worktree> <cmd>`
   (memory cap, no swap, timeout, wall time and peak memory logged; it refuses to run
   outside a worktree under the root). Follow the profile's test gotchas for parallelism.
   One heavy command per agent at a time. At most `resources.max_subagents` subagents
   running at once in total. No stress or load probes. A killed run is rerun narrower,
   never with higher limits. Copy this rule, with the values filled in, into every
   subagent prompt.
5. **Commits** on `BRANCH` only: one for the build (`<type>(<id>): <task title>`), one per
   review round (`fix(<id>): Round N review fixes`); the full lane adds its own
   ([full-lane.md](references/full-lane.md)). Short subject, no body except `Refs: #<issue>`,
   never a `Co-Authored-By` trailer, never `--no-verify`, never amend a commit you did not
   make in the current step. `_h0_context` is git-excluded: never `git add -f` it.
6. **Project rules bind the code**: the repo's agent docs (profile `sources.agent_docs`,
   read in `WT`), the profile's "Project rules", its `rule_files`,
   `$CTX/project/lessons.md`, and the feature's overrides; on a conflict the profile and
   lessons win over the agent docs (changelog, which design wins on UI copy and layout).
7. **Never reverse a decision the user made** (the decision policy's rule 1 names them).
   A finding or question that argues for reversing one becomes a `blocks: yes` question;
   build the recorded decision meanwhile. h0's own decisions are reversed on evidence, as
   rule 1 says, and listed under "decided for you".
8. **Artifacts plain and complete**, whatever reply style the session uses: what the user
   reads in the profile's `language`, what goes into the repository in English. No code
   comments by default: one line only where removing it would easily cause a bug or the code can't be made obvious otherwise (in doubt, none: a reviewer asking for one costs less than one asking to remove it), none in
   tests; plans, decisions and review threads never go into code; docstrings say what the
   code does now.
9. **Run to the target.** Continue until the target is reached or a stage ends blocked.
   On a denied tool call: don't retry verbatim or work around it; use a narrower command
   or skip, log it in `RUN_DIR/run-log.md`, continue.
10. **Never fabricate** a subagent result, test result or evidence. A check you could
    not run is listed as not run. That includes times: every `run-log.md` entry starts
    with the output of `date +%H:%M` taken when it is written, never an estimate.

## The stage loop

Runs the task's next stages up to `until=`, each one recorded in `task.json` through
`h0-task.py`. The task is the resume point: every stage writes task-level files, and a
rerun picks up where `task.json` says. A subagent with no final report is relaunched.

**Per stage, in order:**

1. **Which.** `python3 -I "$H0/scripts/h0-task.py" next <id> --rounds <rounds>`. Empty →
   the target is reached: stop. A stage past `until=` → stop.
2. **Stale.** `h0-task.py stale <id>`: a stale stage while nothing is built yet →
   `h0-task.py rewind <id> <first stale stage> --why "<file> changed since"`, then back
   to 1. A stale stage when code already exists: ask the user (A rerun from the stale
   stage, B keep the built code and record the edit as a decision).
3. **Reuse.** `h0-task.py check <id> <stage>` passes on the files already there (work
   done by hand before, a resumed stage with every row done) → record it without running
   the skill: `start`, write `result.json` `{"outcome": "done", "notes": "reused: the done
   check passes on the existing files"}`, `end`. Never for `self-check` (a review is rerun,
   not reused) and never for a stage the stale step named.
4. **Resources.** Heavy stages (`implement`, `self-check`, `restack`; feedback `assess`,
   `decide`, `fix`; the full lane's `proof`): `eval "$(python3 -I "$H0/scripts/h0-resources.py"
   ensure <id> [--env <feature_flags.env>=<flags>])"` before the stage (the task's
   worktree, branch and database, set up with the profile's `worktrees.setup`,
   `no-push.sh`, the commit hook and the `_h0_context` symlink; reused when they exist).
   Pass the flags when the ticket lives behind a feature flag and the profile has
   `feature_flags.env`. Exit 1 → stop with its message. Before the first heavy stage:
   `python3 -I "$H0/scripts/h0-resources.py" watchdog` (idempotent: starts the memory
   watchdog for the worktree root only when none runs, never stops one).
5. **Start.** `RUN_DIR=$(python3 -I "$H0/scripts/h0-task.py" start <id> <stage> --mode
   interactive --rounds <rounds>)`; the run id is its basename. `--rounds` is recorded on the
   task, so a round's done check knows when it is the last one. A refusal ends the loop with the refusal printed
   (blocked, waiting for a `needs` task, past the target).
6. **Run** the stage's skill with `task=<id> stage=<stage> run=<run> mode=interactive`
   (`mode=auto` in a subagent):

| stage | skill | where it runs |
| --- | --- | --- |
| `refine` | `h0-refine` | this session |
| `implement:p1` | `h0-implement`: the whole change, its tests, one commit | a subagent (its code reading stays out of this session) |
| `self-check:r<N>` | `h0-review`: review, fix the patch rows, again until clean; another round only after the previous one fixed a major or critical behaviour row, up to `rounds=` | this session: it launches its own reviewer subagents, and a subagent can't |
| `handover` | `h0-handover` | this session |
| feedback stages | `h0-feedback` | this session |
| `restack` | this skill, [Parent and restack](references/restack.md) | this session |
| full lane stages | [full-lane.md](references/full-lane.md) | as it says |

   A subagent's prompt: "Read `$H0/skills/<skill>/SKILL.md` completely and follow it with
   `task=<id> stage=<stage> run=<run> mode=auto`." (a subagent can't stop to ask; the
   self-check after it reviews the commit) plus the COMMON
   block ([prompts.md](references/prompts.md#common)), saved to `RUN_DIR/prompts/` first.
   A stage run in this session: read that skill's SKILL.md and follow it with the same
   arguments. Either way the stage writes `RUN_DIR/result.json` and never calls `start` or
   `end`. COMMON's Progress (`<STEPS>` = `RUN_DIR/steps.txt`) binds this session too.
7. **End.** `python3 -I "$H0/scripts/h0-task.py" end <id> <stage>` (show its output; a
   missing `result.json` counts as failed). Then `python3 -I "$H0/scripts/h0-mailbox.py"
   deliver "$RUN_DIR/outbox"` when it exists, `"$H0/scripts/h0-cleanup.sh" "$RUN_DIR"` when
   `RUN_DIR/created.txt` exists and the outcome was done (the run's reviewer worktrees and
   UI stacks; the task's own resources stay until `done`, `h0-resources.py release <id>`),
   and, when `result.json` has `"rewind": "<stage>"`, `h0-task.py rewind <id> <stage> --why
   "<its why>"`.
8. **Go on or stop.** Stop when the task is `blocked:*` or `waiting:*` or the same stage
   failed twice (`blocked:failed`). Otherwise back to 1.

Before each stage after the first, one line on what just happened and what runs next; the
user may stop there, or hand the rest to the queue (Unattended).

**A change a user sees is shown working.** The lean lane has no proof stage, so the build
runs it: implement starts the app on the task's stack, walks each user-visible criterion
and records it with h0-video into `proof/` (`proof.md` maps criterion → file), and the
self-check's UI pass adds its screens. The handover lists both; a UI change with neither
says why in "What's left".

## Full lane, on request

Only when the user asks for it in words ("plan it first", "full lane"), never chosen by h0
for risk or size: `h0-task.py set <id> lane full --user`. Its ladder adds `plan`,
`plan-check`, one implement stage per plan phase, the duplication sweep and test audit in
the last review round, `proof` and `pr-draft`. Read
[references/full-lane.md](references/full-lane.md) now when the task's lane is full (again
after a compaction) and follow it.

## Parent and restack

Read `references/restack.md` now and follow it (again after a compaction): a task stacked on another: the start gate, the restack task, the restack stage.

## Final message

`h0-task.py show <id>`, the stages this session ran with their outcomes, and the next step:
the blocking question, the stage it waits for, or the `handover.md` path.
