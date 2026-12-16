---
name: h0-plan
description: "h0: plan one change with the user until both understand it the same way: research, rounds of questions, pre-mortem, test seams, then a phased plan.md. Runs as the plan stage (full lane). Use when asked to plan a ticket or task, or h0-plan."
argument-hint: "<task id | issue | roadmap id> [task=<id>] [mode=interactive|auto] [stage=plan run=<run>] [notes]"
allowed-tools:
  - Read
  - Glob
  - Grep
  - Write
  - Edit
  - Bash
  - Task
---

# h0-plan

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

Turn an agreed task into a plan that the implementer follows phase by phase and a reviewer
holds the code against. The plan is done when the user and h0 understand the change the
same way: what the user will see, what is left out, how it is most likely to fail, and how
the tests will prove it doesn't.

Limits:

- Plan only: no commits and nothing on the task's branch. Read-only probes are fine, and so
  is a throwaway trial of a recommended option in a scratch worktree, removed after.
- Write only in `<task>/`: `plan.md`, `plan-brief.md`, `decisions.md`, `questions.md` and
  `decisions.jsonl`; `research.md` only through h0-research. Two exceptions: a UI change
  with no app map, or one behind the base, builds or refreshes it through `h0-appmap.py`
  as `$H0/templates/app-map.md` says (facts from the code, not this change's rows); and
  the glossary gets the terms the plan uses or settles, as `$H0/templates/glossary.md` says.
- Never ask what is settled: the task's `## Approach constraints`, answered questions,
  `decisions.md` blocks, the user's notes. An answer that would reverse one of
  them is asked as exactly that, or blocks in auto.
- No open question inside the written plan: each one is answered, decided under the
  decision policy, or a blocking question.
- Say what changes and why, not the code. A snippet only where a contract is not obvious
  (an unusual call, an ordering that matters, a signature other phases rely on).

## Task stage

Stage: `plan` (kind change). Done check (`h0-task.py end`): `plan.md` has `## Progress`,
a `## Sources` section with at least one entry,
every `AC-n` of `task.md` appears in `## Risk and test map`, `## Scope of the diff`
exists, and when the task touches the UI
(`task.md` has `## Screens`, or a planned file or a task area is under the profile's
`paths.frontend`) `## Screens` exists and none of its lines says `URL only` without
`deliberate`. Before writing `done`, run
`python3 -I "$H0/scripts/h0-task.py" check <id> plan` and fix what it prints.

`plan.md` takes the layout of `references/plan-format.md`, plus these requirements:
every AC and every promise or risk in the mailbox is a row of the risk and test map or
a `Not tested` line with its reason; every action ships with permission checks per actor,
an audit log entry where the codebase has one, and tests; every guard a user, job or API
call can reach has a test that fails without it, and a guard nothing can reach is removed,
not tested; migrations follow the profile's project rules (zero-downtime, merge vs add);
tests follow `$H0/skills/h0-build/references/tests.md` (which earn a place, one owner layer
each, budget); a change that touches the UI has `## Screens` (plan-format.md): every new
screen reachable without typing a URL, its states, its phone layout, the screen it
matches, and every design-vs-app conflict as a question. `plan-brief.md` is read by
people (§7).

| reads in `TASK_DIR` | writes in `TASK_DIR` |
| --- | --- |
| `task.md` (criteria, `## Approach constraints`, `## Sources`, `## Screens`), `checks/acceptance/` (read only), `research.md` and `decisions.md` when present; the glossary (`<ctx>/project/glossary.md`, `<WORK>/glossary.md`); its areas' behaviour rules; UI changes: the app map, the UX baseline | `plan.md`, `plan-brief.md`; the glossary's entries for terms settled here; `research.md` when §2 runs h0-research for the task; one block per decision made here in `decisions.md` (the ledger format of `$H0/skills/h0-build/references/decisions.md`, `By: user` when the user answered, `By: planner` otherwise); `questions.md` (auto); `decisions.jsonl` (interactive) |

A lean-lane task has no plan stage (h0-implement writes its short plan).

Auto: the decider rule settles the questions of §3-§6, each recorded as a `decisions.md`
block and a `questions.md` entry. What blocks is the decision policy's list
(`$H0/skills/h0-build/references/decisions.md`); everything else is decided and logged. Seeing proposals (§3) is never run in auto: when
interactive would offer it, a `blocks: no` question suggests `/h0-prototype <task>`. No
review loop (§8); the result's `notes` is the reply.

## Modes

| called as | who answers | where answers go |
| --- | --- | --- |
| `/h0-plan <task>`, or `task=<id>` without `mode=auto` | the user, in the question format | `decisions.md` (`By: user`), `decisions.jsonl` |
| `task=<id> mode=auto` (the queue) | the decider rule; needs-user questions block | `decisions.md` (`By: planner`), `questions.md` |

An issue or roadmap id is resolved to its task first (stage protocol, step 0). An
archived task: say it is archived, a new change is needed, and stop. No argument: list the
change tasks whose next stage is `plan` (`h0-task.py list`), newest first, and ask which.

## 1. Inputs

Read fully, yourself, before any helper runs: `task.md`, `feature.md` (its Overrides win),
the user's `notes.md`, answered questions, `decisions.md`, `research.md`, the mailbox
entries, the glossary (missing, or lacking a domain term the
criteria or the plan use: build or extend it for those terms, as
`$H0/templates/glossary.md` says), the repo map (`<ctx>/project/map/`,
`synthesis.md` first; a prior, each fact checked in the code), the lessons and the review
rules' `README.md`. List what is settled and by what: it is cited, never asked.

An existing `plan.md`: interactive, say in three lines what it plans and ask what to
change; auto, revise only what the inputs changed. Phases with ticked Progress boxes are
history: change later phases only, new boxes numbered on.

## 2. Research what the plan needs

Facts are looked up, never asked. The plan needs: the closest existing feature and its
mechanism (`path:line`), the code each criterion touches and its callers, the tests and
fixtures already in that area and how maintainers test such code, the profile's
`test_layers` and `testing:`, the scale of the data it runs over, and the boundary checks
(`guards.graph`, `guards.boundary_check`) on the files it will touch. Every file, document,
ticket and thread read, by you or a helper, gets its line in `## Sources` as it is read (what
it is, the commit or date, what it gave), so no later stage reads it again to find out.
Label each fact
`evidence`, `inference` or `unknown`; an unknown the approach depends on becomes a
phase-1 probe.

Every change reads its areas' behaviour rules (`h0-appmap.py rules`): `## Sources`
names those it keeps or changes. A UI change also needs: the app map (`h0-appmap.py show`;
missing or behind the base: build or refresh it, `$H0/templates/app-map.md`), the sibling of each new screen (the existing screen of
the same kind, from the map, read in the code: layout, components, wording, how it shows
empty and failing states), the rules a screen is held to (`ux.conventions`, the review
rules and lessons on UI, `ux.baseline` or `$H0/templates/ux-baseline.md`, `ux.phone`),
and the design frames `task.md` names, read. Designs and strict UI requirements are
requirements to validate, not the source of truth.

- Lane full with no `research.md`, or one older than the base: run h0-research for the task
  as a helper (a subagent that reads `$H0/skills/h0-research/SKILL.md` and follows it for
  this change, with `refresh` when one exists; unattended in auto). It writes
  `<task>/research.md`.
- Wide searches go to parallel read-only subagents with a narrow question each; they return
  conclusions with `path:line`, you check the ones the plan rests on.

Lookups and questions overlap: ask the questions that don't wait for a running lookup now.

## 3. Grill until nothing that changes the plan is open

Build the tree of open decisions from: each criterion as each actor meets it (who may,
what they see, the empty, error and limit states), for a UI change each screen the
task's `## Screens` leaves open (how it is reached, the start screen, phone, a gap the
map shows on it) and each place a design breaks the app's consistency, contradicts
itself or is plainly bad UX (asked, consequence first, never followed or changed
silently), what the task leaves open
(`open:` lines under `## Approach constraints`), research's open questions, mailbox
promises and watch-outs, likely pushback from the review rules and lessons, and every way
the plan would differ from the closest feature. Ask it in rounds, in the question format,
until the frontier is empty; the format's last step (say what is agreed, ask what is
missing) closes it.

- What the user is asked: behaviour, flows, scope, approach and their trade-offs.
  Technical choices are decided from the conventions (the format's "Who decides what") and
  go to the plan's `## Decisions` with their source; the closing summary names them in one
  line so the user can object.
- A correction from the user about a fact: check it in the code before building on it.
- Auto: the same tree, answered by the decider rule under the policy; the policy's costly
  kinds block (Task stage).
- A UI change that adds a screen, changes the start screen or changes a flow, with no
  design source yet (`design/design.md` or frames under `## Sources`) and no `proposals:
  declined` line in `## Screens`: one question in the
  first round, "want to see 2-3 proposals in the app before deciding?", recommended yes
  for those, no for a small change to one screen. Yes: run `/h0-prototype <task>` in this
  session (read `$H0/skills/h0-prototype/SKILL.md` and follow it); the screen questions it
  settles are not asked again.

## 4. Pre-mortem

With the approach agreed: imagine the change merged and then failed (a bug report, a
revert, a maintainer asking for it done another way). Find the 2-3 likeliest reasons from
this change's own evidence: the closest feature's bug history (`git log` on its files),
the review rules and lessons, related PR feedback, the brief's watch-outs, the scale.

Each reason gets an answer in the plan: a phase change that prevents it or a risk-map row
(Source `pre-mortem`) whose test catches it. A reason only a change of agreed behaviour
would answer is a question for the next round. Interactive: show the reasons, one line
each with its answer, in the next message, and ask whether the user fears something else;
their fear is a reason too. The table goes to `## Pre-mortem` (plan-format.md).

Then the project's worries the task touches: `python3 -I "$H0/scripts/h0_worries.py" match
"$CTX" --paths <the files the plan touches, comma-separated> --text "<the task's ACs>"`
(no `project/worries.md`: h0's seed list). For each: if it happened in this change, what would
users see, and what would preventing it cost here? With the worry's own `undo` and `fix` that
gives one action: **prevent** (serious or hard to undo, and prevention is reasonable: a phase
step or a map row), **watch** (easy to undo and to fix: one concrete check the reviewers run)
or **accept** (preventing costs more than the bug: one line why). A worry that can't happen in
this change says so in one line. The table goes under `### Worries` in `## Pre-mortem`. The
actions are per worry only: never a reason to change the lane, the review rounds or the
acceptance checks. Interactive: show the table with the reasons above, one line per worry.

## 5. Test strategy

Decide the seams before any map row: the public interfaces the tests go through (an
endpoint, a handler action, a job run, a store action, a page), each with what it catches
and what it misses. Take them from the profile's `test_layers` and `testing:` and from how
the closest feature is tested; a task of a feature reuses the seams an earlier task
agreed. Name them in one line of the closing summary, in user terms ("the checks go
through the import endpoint and the job; what the toast shows is not covered"), so the
user can object. Ask only when those sources conflict or say nothing.

Then, per `$H0/skills/h0-build/references/tests.md`: business behaviour asserted through a
seam with expected values from the criteria; a rule checked across states becomes one
parametrized table; shared helpers and fixtures named once, existing ones first; the
budget stated. The risk and test map follows, each row at one agreed seam, every `AC-n`
and pre-mortem reason in a row or under `### Not tested` with the reason.

The acceptance checks refine wrote (`checks/acceptance/index.md`) are fixed targets, not
part of the plan: the outermost seam, run against the running app at the last self-check
and at proof. A map row may rely on one (`AC-3: acceptance check ac-3.sh, end to end`) and
then needs no second test of the same path through the same surface; the plan says which
rows do. The plan never changes a check; one that contradicts what was agreed is a
question for the user.

## 6. Phases

Each phase leaves the code working and committed on its own, ordered by what depends on
what. Per phase: a goal sentence, the changes by file with new names spelled out, the map
rows it proves by test name (new, extend, existing), the exact checks from the profile, and
the manual checks with the criterion each proves. `[checkpoint]` on the last backend
phase, the last phase, and every phase touching a migration, permissions, deletion or job
commit and cancel paths.

A UI change: `## Screens` from the task's `## Screens`, the answers and the sibling, as
plan-format.md says; every state a row lists that can break is a map row or a `Not
tested` line; the phase that builds a screen or a way to it names the app map screens it
sets in its Changes. What the baseline, the conventions or the sibling settle is built
that way without a question; a departure from them is named with its reason.

Fill the rest of plan-format.md from §2-§5: `## Why this approach` (two or three real
alternatives against the same criteria, why this one, what would make us switch),
`## Scope of the diff` (refactors, fixes along the way, sibling paths, each changed,
checked or reported), `## Rule owners`, the boundaries under `## Starting point`.

Interactive: show the phase outline, one line each with its tags. Ask about it only when the
split is a real choice for the user (one PR or two, what ships first).

## 7. Write

Read `references/write.md` now and follow it (again after a compaction): the plan.md and plan-brief.md to write, with the brief's template.

## 8. Finish

- Interactive: reply with the brief's path first, then the plan's, the change in five plain
  lines (what the user gets, the phases with tags, the likeliest failure and its answer,
  the seams), and the next step: `/h0-plan-review <change>` on lane full, else
  `/h0-implement <change> phase 1`, or `/h0-build <id>` for the rest, or queue it
  (`/h0-hub add <id>`). Then take the user's comments: each changes `plan.md` and the
  brief together, and §7's check runs again. End the stage as the protocol says once the
  user is done.
- Auto: `result.json` as the protocol says; `notes` names the phases and any `blocks: no`
  question decided at low confidence.
