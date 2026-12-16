# Concepts

The words h0 uses, one section each: what it is, where it lives on disk, and which skill or script
makes or uses it. Use this page to look a word up; [getting-started.md](getting-started.md) shows
them in order on one task.

Paths are relative to the project's `_h0_context/` folder (`<ctx>`) unless they start with
`scripts/`, `skills/` or `templates/` (those are in the h0 clone). `<task>` is a task's folder.

## Task

One piece of work with a state: a change to build, a feedback round on a PR, a restack, a review
of someone's PR, a research or investigation question. Its state (kind, stage, status, target,
lane, history of runs) is `<task>/task.json`, changed only through `scripts/h0-task.py`
(`show`, `list`, `set`, `rewind`, `unblock`). A change task's folder is
`work/<work>/tasks/<id>/`; its id is `<issue>-<slug>`, given once and never renamed. Status is
`needs-triage` (new), `ready`, `running`, `blocked:<reason>`, `waiting:<what>` or `done`.

## Stage

One step of a task, run by one skill and recorded in `task.json`: `h0-task.py start` opens a run
folder `<task>/runs/<run>/`, the skill writes `result.json` there, `h0-task.py end` runs the
stage's done check and moves the task on. The stages of a kind form its **ladder**. Every change
task runs the **lean** lane: `refine`, `implement:p1`, `self-check:r<N>`, `handover`. The **full**
lane (`refine`, `plan`, `plan-check`, one `implement:p<N>` per plan phase, `self-check`, `proof`,
`pr-draft`, `handover`) runs only when you ask for it in words ("plan it first"). Ladders are in
`templates/workflow.yaml`; a project overrides them in `project/workflow.yaml`.

## Work

The folder for one ticket or one feature: `work/<work>/`. A **single** work folder holds one
small change or bug (`feature.md` with `issue:` and `change_id:`). A **feature** folder holds a
larger piece cut into tasks, listed in `roadmap.md` with ids `T-NN`. An **idea** is work whose
acceptance criteria can't be written yet. `sources/` holds the ticket snapshots. `/h0-refine`
creates it; `/h0-hub roadmap` and `h0-queue.py roadmap` read it.

## Acceptance criterion

What "done" means for a task, agreed with you in refine: numbered `AC-1`, `AC-2`, ... in
`<task>/task.md`, each with its source (the ticket, research, or you). A criterion that changes how
the app behaves today says `was: <old behaviour>`. Reviews check the code against them
(`<task>/ac-matrix.md`) and the handover reports them.

## Check

A runnable acceptance check: one per criterion a machine can check, written by `/h0-refine`
before any code exists, in `<task>/checks/acceptance/` (`index.md`, `ac-<n>.<ext>`). Checks talk
to the app only through its public surface (HTTP, a browser, its command line). They are
**locked** when refine ends: a later stage may fix how a check drives the app, never what it
expects. `scripts/h0-checks.py run <id>` runs them, `lint <id>` checks the files. Format:
`templates/acceptance-checks.md`.

## Decision

A choice that shapes behaviour, scope, data, API, UI or architecture, with the options and why
one was chosen. Each is a `D-n` block in `<task>/decisions.md`, with `By:` saying who decided
(`user`, `decider`, `implementer`, ...). Your answers in a session are also logged one line each
in `<task>/decisions.jsonl`, which compares your choices with what h0 recommended. A later stage
never reverses a decision you made.

## Question

A decision put to you, in the shared format of `templates/question-format.md`: plain words,
lettered options with what each leads to, option A recommended. In a session you answer in the
chat (`1 A, 2 ok`). A run without you writes it to `<task>/questions.md` as `Q-n` with
`blocks: yes | no | provisional`; a blocking one stops the task until you answer through
`/h0-hub` (`57 A`).

## Decider

How a run without you answers questions: it applies the same policy that produces the
recommendation in a session (`skills/h0-build/references/decisions.md`) and records
`By: decider` / `Answer: A (decider)`. A question the policy reserves for you (a new data model,
URL or response shape, a global mechanism, a departure from the closest feature, anything that
reverses your decision) blocks the task instead, unless it is cheap to undo; then it is built
provisionally with a `revert:` line you can run.

## Finding

What a reviewer reports, and only that. In a review report a finding is a problem `P-n`; one that
holds up in triage becomes a bug `B-n`. Findings are sorted into Patch, Decision needed,
Follow-ups, Accept, Dismissed and Not checked, in `self-check/r<N>/report.md` (a task) or
`reviews/<id>/report.md` (someone's PR). Made by `/h0-review` and the reviewers it runs.

## Bug

A confirmed problem, `B-n`, with its severity. In a task, every bug a review confirmed is in
`<task>/ledger.md` and keeps its id across rounds; a patch bug names the fix commit. Taken from
`h0-task.py next-id <id> B`, never renumbered. A bug task from an error tracker is made by
`scripts/h0-errors.py add`.

## Proof

What shows a change working, beyond the tests. In the lean lane `h0-implement` runs a change you
can see on the task's stack and records each user-visible criterion with `/h0-video` into
`<task>/proof/`; `<task>/proof.md` maps `AC-n` to the file. The review's UI pass adds screenshots
in `self-check/r<N>/screens/`. The full lane has its own `proof` stage.

## Handover

`<task>/handover.md`, written by `/h0-handover` as the last stage: what the change does in plain
words, what is left before review, the biggest risks (each with a test, probe or `path:line`), a
manual test script for what no machine checked, known limitations, and a tour of the code. It also
prepares the post bundle in `<task>/post/`, which `scripts/h0-post.py send` posts on your go.

## Report page

`<task>/report.html`: one local page on how a task went (what you got, decisions, review
findings, time and tokens, where the flow stumbled), built by `scripts/h0-report.py` at the end of
the handover. `h0-queue.py report --html` writes a page across tasks (`metrics/report.html`).
Neither is published unless you ask.

## Worktree

A task's own checkout, so your main checkout is never touched: `<worktrees.root>/h0-<id>` on
branch `h0/<id>`, created by `scripts/h0-resources.py ensure <id>` before the first heavy stage.
The profile's `worktrees.setup` script prepares it. `h0-resources.py release <id>` (run when the
task is merged) removes it and keeps the branch; `/h0-cleanup` removes leftovers.

## Task database

A database per task, when the project has one: named from the profile's `database.name_pattern`,
created with the worktree by `h0-resources.py ensure`, freed with it. Databases listed in the
profile's `database.forbidden` (your own) are never used.

## Note

Your own reminder for later, `N-<4 chars>`: "for later: ..." or "for 17.11: ..." in `/h0-hub`,
or `scripts/h0-mailbox.py add <title> [--due YYYY-MM-DD]`. Stored in `mailbox/backlog.jsonl`;
dated notes show on the day page when due. Runs also leave notes for a task (kind `inbox`), which
its next stage reads first.

## Lead

Something a run noticed outside its task (a bug elsewhere, a race, a missing ticket), not verified
yet: `L-<4 chars>`, in `mailbox/backlog.jsonl`, rated by who can reach it, how often, the damage
and how hard it is to undo. `/h0-hub leads` (or `h0-mailbox.py leads`) shows the high ones;
`check L-1a2b` looks into one; you make it a ticket, a task, or drop it.

## Lesson

A rule learned from a past run, `LS-<4 hex>`, a `##` section of `project/lessons.md`. A run
proposes it in its outbox; it goes in **on trial** without asking, and the data keeps or removes
it: no stage using it within 14 days, or two misses, removes it (`scripts/h0-rules.py`; removed
ones go to `project/removed.md`). Stages list the lessons that changed what they did in
`result.json` `lessons_used`.

## Review rule

How this project's maintainers review, `RR-<4 hex>`: a `##` section with `**Trigger:**`,
`**Failure:**` and `**Verification:**` in `project/review-rules/<topic>.md`. `/h0-project-review`
applies the ones whose trigger matches the diff; `h0-rules.py record` logs which rows each rule
produced and removes a rule whose rows keep getting dismissed. Added on trial by `/h0-calibrate`
and `/h0-retro`.

## Approval

A change a run proposed that affects every later run, so it waits for your word: a profile fix or
a glossary term. `/h0-hub` shows each as `A-<4 chars>` with the exact text it would write; `ok`
takes all, `ok A-4aef` some, `A-4aef no: <why>` declines one. Stored in `mailbox/project.jsonl`
until answered. Lessons and review rules don't wait for approval.

## Outbox and mailbox

How runs leave messages without editing each other's files. A run writes to its outbox,
`<task>/runs/<run>/outbox/notes.jsonl`; at the end `scripts/h0-mailbox.py deliver` appends each
entry to a mailbox: `mailbox/<task>.jsonl` for a task, `mailbox/project.jsonl` for lessons,
profile fixes and terms, `mailbox/backlog.jsonl` for leads and notes. The next stage reads its
mailbox first (`h0-mailbox.py read <task>`) and marks each entry used, rejected or carried.

## Profile

`project/profile.md`: what h0 knows about this project on this machine: commands, ports,
databases, worktree root, memory caps, accounts, language, gotchas, as a fenced YAML block plus
prose sections. Written by `/h0-init` after its commands pass in a scratch worktree; every skill
reads it. h0 changes it only when you re-run `/h0-init` or approve a profile fix.

## Glossary

The project's words, each defined once: `project/glossary.md`, and `work/<work>/glossary.md` for
terms only one feature uses. Questions, criteria and screen labels use only its terms. You own it:
refine writes terms you settle with it; a run without you proposes them as approvals. Format:
`templates/glossary.md`.

## Worries

`project/worries.md`: what tends to go wrong in this project, where (`paths`), and how hard it is
to undo and to fix, with evidence from its history. `scripts/h0_worries.py build` proposes it;
`/h0-init` writes it after you confirm. The plan's pre-mortem picks prevent, watch or accept per
worry; reviews check the worries a diff touches. Format: `templates/worries.md`.

## App map

`project/app-map.yaml`: which screens the app has and how a person reaches each, so UI tasks don't
build pages nobody can find. Read and changed only through `scripts/h0-appmap.py` (`show`, `set`,
`check`). Refine builds it when missing, the review's UI pass records what it saw, and a merged
task's rows become base rows; a dropped task's rows go and its edits to other rows are undone. Format: `templates/app-map.md`.

## Behaviour spec

`project/behaviour/<area>.yaml`: how each area of the app behaves now, one rule per behaviour,
folded in from each merged task's criteria (`h0-appmap.py rule add`, run by `/h0-hub <task>
merged`). Refine reads it so a criterion that changes current behaviour says `was: ...`;
project-review flags a change that breaks a rule its criteria don't mention.
`h0-appmap.py rules` shows it.

## Queue

Runs work without you. One loop per machine (`scripts/h0-queue.py serve`, installed as a user
service by `scripts/h0-service.py`), one fresh Claude Code session per stage. Per project it keeps
a backlog (`queue/backlog.json`) in three queues, work, reviews and errands (one-off hub jobs
you hand it with `tell`), each with its own slots (one at a time by default). It starts nothing new above the weekly usage threshold you set; a task may
have its own start time, stop time and usage limit. You talk to it through `/h0-hub` ("queue
57", "57 from 22:00", "pause").

## Day page

A local page of what needs you today: today's plan (your notes due), reviews asked of you, your
own work (one row per task or PR), then leads and housekeeping. Made by
`scripts/h0-today.py --page` (`--open` opens it); `/h0-hub today` tells it in the chat. Per
project it is `today/index.html`; `--week` gives the week's log.

## Hub

`/h0-hub`: where you talk to h0 between builds, in plain words. Status with blocked questions
first, answers ("57 A"), approvals ("ok"), the queue and its times, notes and leads, the roadmap,
"57 merged". It runs the scripts above and never edits `task.json` or the backlog by hand.

## h0-desk

A desktop app over the same files and scripts (queue, day page, the Send and Post buttons). It is
not released yet. Everything it does has a command: where skills or pages say "h0-desk's Send",
`h0-post.py send` does the same.
