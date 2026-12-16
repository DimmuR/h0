---
name: h0-research
description: "h0: research the codebase for a task or question and write research.md: the facts that constrain the design, each with file:line. Use when asked to research a task, an issue or a question about the code."
argument-hint: "[task=<id> | <issue | roadmap id>] [<question>] [refresh] [mode=auto|interactive] [stage=<stage> run=<run>]"
---

# h0-research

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

Find out what is true in the code before anyone designs the change. The product is
`<task>/research.md`: facts a planner can build on without opening the files again,
each one checked by you at a known commit. Describe what exists; do not propose the
solution (that is h0-plan's job). Naming code worth reusing is fine.

Write only `<task>/research.md`. Never edit the repository, never run its tests, never
start services. Read-only git commands are fine.

## Task stage

Stages: `research` (kind research), `gather` and `findings` (kind investigate). For a change
task this skill is not a stage of its own: it runs inside `refine` or `plan`, writes
`TASK_DIR/research.md`, and never calls `h0-task.py start` or `end`.

The question of a research or investigate task is its `task.json` title, `notes.md` and
whatever the user left in `input/` (message, screenshots, logs). The Mode table's
Unattended column is auto. Nothing blocks these stages: what can't be settled goes under
Open questions (or Open in `findings.md`). For investigate tasks the files below take the
place of `research.md`. No question at all: end `failed`, notes "no question". The
read-only rule holds for every stage: no tests, no services.

| kind: stage | writes in `TASK_DIR` | done check |
| --- | --- | --- |
| research: research | `research.md` as step 4, with a `## Answer` before `## Question`: the answer in plain words, what it means for the user first | cites `path:line` or a source URL |
| investigate: gather | `gather/input.md` (what was reported, in the reporter's words), `gather/trace.md` (the code path, facts as step 4), `gather/repro.md` (steps tried and what happened; one that needs a running app: `not attempted: needs a stack`, with the steps to try) | `gather/` not empty |
| investigate: findings | `findings.md`: opens with the effect the user sees, then each finding with the `gather/` file it rests on, then Open; optionally `## Refine into a ticket` (title, candidate criteria) | cites a `gather/` file |

## Arguments

| Arg | Meaning |
| --- | --- |
| `task=<id>` | The task to research: a research or investigate task, or a change task when refine or plan run this as a helper. An issue or roadmap id is resolved first (stage protocol, step 0) |
| `<question>` | What to find out. Default: the task's acceptance criteria |
| `refresh` | Re-check the existing `research.md` instead of starting over (see Refresh) |

## Mode

**Unattended** with `mode=auto`, or when the caller says nobody will answer (h0-build's
COMMON block does). Ask nothing. Settle every point below with
`$H0/skills/h0-build/references/decisions.md` and return each as a block in its ledger
format, `By: researcher`. The question is the caller's; for a change task it is its
`task.md` criteria plus the mailbox entries.

**Interactive** otherwise: the user runs the skill and answers the asks below.

| Point | Interactive | Unattended |
| --- | --- | --- |
| Task archived | Refuse; say where it is | Refuse; say where it is |
| Question broad or vague | Ask to narrow it, and which area matters most first | Cover every AC and watch-out; order areas by how much the design depends on them |
| `research.md` exists, no `refresh` | Ask: refresh, start over, or add the new question to it | Refresh |
| Worktree dirty or not at the expected commit | Say so, ask whether to go on | Go on; record the commit and the dirty paths in the doc; log it |

It runs on an existing task: `/h0-refine` creates the task before it asks for research.

## 1. Read the inputs

In one batch: `<task>/task.md`, the mailbox entries, an existing `research.md`,
`<WORK>/feature.md`, the profile and lessons (preamble), and the repo map (`<CTX>/project/map/`, or the path the
caller gives: `synthesis.md`, `territory.md`, `contributors.md`, `structure.md`) as a
prior for the areas and where to start; a map fact goes in the doc only once checked in
the code. Note the commit: `git -C <worktree> rev-parse --short HEAD`
and `git status --short`. Every line reference you write is valid at that commit.

Write the question down in one to three sentences before searching. Then split it into
areas, each a thing you can look up: an entry point, a data model, a permission path, a
job or task, an API, a UI flow, the tests around it. Lessons and inbox entries often name
an area on their own.

## 2. Search

Broad searches go to read-only subagents (`subagent_type: Explore`), launched together,
at most the profile's `resources.max_subagents`. If you cannot launch subagents, search
yourself. Each prompt is self-contained:

- the worktree path and the commit;
- one area and the exact questions for it ("where is X created, who calls it, what checks
  run before it");
- where to start, if you know (a file, a symbol, a route name);
- the reply shape: one fact per line, `path:line` or `path:start-end`, with the symbol
  name; no pasted file bodies; "not found" with where it looked.

Narrow lookups (one symbol, one file) you do yourself with grep and read. Follow
callers and consumers: a shared helper, base class, registry or setting reaches further
than the file it lives in.

## 3. Verify

Subagent replies are leads, not facts. Before a fact goes into the doc:

- open the file at the cited lines yourself (batch the reads) and confirm the symbol and
  the behaviour claimed;
- a path or symbol you did not see does not go in: search again, or list it under Open
  questions;
- when docs, comments or ticket text disagree with the code, the code is the fact; note
  the disagreement.

## 4. Write `<task>/research.md`

```
---
git_commit: <short sha the facts were checked at>
date: <YYYY-MM-DD>
---

# Research: <task title or question>

Worktree and abbreviations, e.g. `B` = `backend/src/<pkg>`. Dirty paths, if any.

## Question
## Constraints        ranked: the facts that most limit the design, first
## Reuse              patterns, helpers, base classes the change can build on
## Tests and fixtures existing tests, fixtures, factories, test helpers nearby
## Missing            what the question needs that does not exist yet
## Scale              every operation in reach whose work grows with data (see below)
## Open questions     each with what would settle it (a probe, a person, a ticket)
## Area: <name>       one per area, the detail behind the lines above
```

- Every fact carries `path:line` or `path:start-end` and a label: `evidence` (you saw it
  at that line or in a command's output), `inference` (what it rests on) or `unknown`
  (goes under Open questions with what would settle it). One fact per bullet, one line where
  possible. Tables where many tasks share a shape (claims, endpoints, fields).
- The top sections are short, so a reader can stop after Missing. Details go in the Area
  sections; refer to them instead of repeating.
- Say what code does, not what it should do. "No permission check before X
  (`file:120-140`)" is a fact; "add a check" is not.
- Scale is a fact to look up, not a preference to ask. For each operation the change
  touches or will need that runs over many rows (a bulk update, a status flip of every
  pending X, an export, a migration's data step, a fan-out of events or calls), one row:
  what it iterates (table, filter); rows at prod size (the profile's `scale.tables`, else
  an open question, never the dev database's count); where it runs (request, job,
  migration, signal); the work per row (queries, saves, signals, external calls) with
  `path:line`. "None in reach" is a valid answer.
- Write the doc as you go; the conversation may be compacted.

## Refresh

Use when `refresh` is given, or per the Mode table. The old doc's `git_commit` is `<old>`;
the current commit is `<new>`.

1. `git log --oneline <old>..<new>` (in a stacked build these are the parent's new
   commits) and `git diff --stat <old> <new>`. If `<old>` is not in the history, say so
   and check everything by hand.
2. Re-check every path, symbol, line reference and claim. A cited file with no diff
   between the two commits (`git diff --quiet <old> <new> -- <file>`) keeps its
   references; open the rest and fix what moved, changed or went away.
3. Read the new commits for anything that touches the question and add it.
4. Answer the caller's new questions (in a build, the watch-outs research does not cover
   yet; interactively, the user's question).
5. Set `git_commit` to `<new>` and `date` to today, edit the sections in place, and
   append:

```
## Refresh <YYYY-MM-DD> (<new>)
- Since <old>: <n> commits; the ones that matter: <sha> <subject> …
- Moved: `old ref` -> `new ref` …
- Wrong or gone: <claim>: <what is true now> …
- New: <fact> `path:line` …
- New questions answered: <question> -> <section> …
```

## Reply

Both modes, in this order:

1. The facts that most constrain the design, ranked, one line each with `path:line`.
2. Open questions, each with what would settle it.
3. Decisions made: ledger blocks (unattended), or the choices the user made.
4. The path written and its `git_commit`.

Interactive: before that, show a short summary (the question, how many areas, the
biggest surprises). After it, offer next steps: `/h0-plan <change-id>` when the open
questions don't block a design; otherwise settle them first (a probe, the ticket author,
or `/h0-research` again on the narrower question). When refine called this, go back to
refine's acceptance criteria.
