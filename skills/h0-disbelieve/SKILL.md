---
name: h0-disbelieve
description: "h0: blind, adversarial, execution-first review of a PR or branch: tests, probes and guard removals, each finding with proof. Use when asked to review a PR, check whether a fix is real, or disbelieve a change."
argument-hint: <pr-url | pr-number | branch> [out=<dir>] [ids=<task id | folder>] [worktree=<path>] [db=<name>] [mutants=<n>] [facts=<dir>] [contract=<file>]
---

# Disbelieve

<!-- h0:preamble-blind -->
## h0 context (run first, blind)

This skill is part of h0. It reads project facts from the git-excluded `_h0_context/` but
stays blind to everything decided about the change:

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. Run `"$H0/scripts/h0-ctx.sh"` (no arguments) from the working directory. It prints
   `KEY=value` lines: `H0`, `MAIN`, `CTX`, `PROFILE`, and `HAS_<FILE>=0|1` for optional
   project files (`HAS_REVIEW_RULES`, `HAS_APP_MAP`, …): never read one marked 0. Exit 3: no `_h0_context` here (`/h0-init` creates it); use the
   repository's own conventions (justfile, CI config) and say so in the report.
3. Read `PROFILE` only: default base, worktree root, env file, database commands and
   forbidden databases, test commands and gotchas, stack script, browser settings,
   resource caps. Do **not** read `LESSONS`, work folders, tasks, runs, decisions or any
   other file under `CTX`, except files your caller names explicitly: blindness is the
   point of this review.
4. A denied tool call means: skip that step, say so in the report, carry on. Never get the
   same data or effect another way (another tool, WebFetch, curl, a script).
5. Shell rules (each is refused or kills your own call): wait for your background job with
   `timeout 540 bash -c 'until [ -f <done marker> ]; do sleep 10; done'`, repeated, never
   `sleep N; cat <file>`. `rm` only literal paths, never `$VAR/…` or a glob on a variable.
   Stop a process by the PID you saved (`echo $! > <dir>/x.pid`), never `pkill -f
   <pattern>` (it matches your own shell). Never `cat` an `.env*` file: read the one key you need
   with `grep -E '^KEY=' <file>`. `git grep`: options, `-e <pattern>`, revision,
   `-- <paths>`. `tail -n N`, never `tail -N` (refused with two files). As a subagent, report files (report, findings, summary, analysis) are
   your final reply, never a Write.
6. What the user reads (progress messages, summaries, finding lines, handovers): one line per
   point, the consequence for the user first (behaviour, data, stability, security, UI),
   then what happens to it: fixed now, fixed in the next round, not worth it (why, in a few
   words), or a follow-up. Mechanisms, test names and run counts stay in the files; give
   them when asked. Name things by what the user recognizes, not by how h0 or the code is
   built: h0's own words and statuses go through the word table (`<ctx>/project/words.md`
   when the project has one, else `$H0/templates/user-words.md`), and a code (its
   "Codes") never stands alone: what it is first, the code after it. Rated examples, when it exists: `$H0/_h0_context/machine/user-writing-examples.md`.
   Write all of it in the profile's `language` (natively, not translated), including the
   one-line progress notes and the lines other stages quote: findings, notes in
   `result.json`, fixes, follow-ups. Everything in the repository stays English: code,
   names, comments, tests, commits, branches, PR text. The product's own UI text follows
   the product (the glossary's labels).
7. Called without what this skill needs (no ticket, task or PR): don't report wrong usage;
   find the best next thing to do here (the hub's status, the roadmap, open tasks) and offer
   it as one question with a recommendation.
8. Nothing leaves the machine unless the user's current message asks for it: no push, PR,
   issue or comment, for the rest of the conversation.
<!-- /h0:preamble-blind -->

Target: `$ARGUMENTS` — a PR URL, a PR number, or a branch name, plus optional
overrides from a caller: `out=` (output directory), `worktree=`, `db=`, `mutants=`
(a cap on guard removals, none by default), `facts=` (a facts folder h0-review already
started for every reviewer), `contract=` (a file with the acceptance criteria, read in
place of the PR body's), `ids=` (where finding ids come from: a task id or a folder).
Resolve it with `gh pr view` (title, body, linked issues, review comments,
head branch) or, for a bare branch, `git log <base>..<branch>` and the diff.
Base is the profile's `default_base` unless the PR (or the caller) says
otherwise. `<id>` is `pr<N>` for PR N (the folder h0-review uses) or the branch slug. `<out>` is `out=`, else
`<CTX>/reviews/<id>/`.

**Run as a subagent** (a caller gave `out=` and asks for the reports as your reply, such
as h0-build): `report.md` and `pr-comments.md` are your final reply, not files. Never try
to write them: subagents can't write report files, and the caller saves the reply. Every
"in report.md" below means that reply. Keep it within the caller's line budget: findings
first, details short, long walks and tables in files under `<out>` (logs, probes),
referenced by path.

## Set up, before reading anything

- Pick the commit to review: for a PR URL or number, the PR's head on the
  remote (`origin/<head-branch>`); for a branch name, the **local** branch —
  what is on this machine, including unpushed commits. Uncommitted changes
  cannot be reviewed from a worktree: if `git status --short` on that branch
  is not empty, stop and ask the user to commit (a WIP commit is fine) before
  continuing.
- `git worktree add --detach <worktree> <that ref>`, then
  `"$H0/scripts/no-push.sh" <worktree>` (nothing can be pushed from it), where `<worktree>` is
  `worktree=`, else `<profile worktrees.root>/review-<id>` (a disk
  path — never `/tmp`, which is RAM-backed tmpfs on most systems and has
  held whole worktrees with `node_modules` in memory) and work only there.
  Never run tests in the main checkout. Record the exact SHA reviewed in
  `report.md`.
- Give the worktree its own database, `db=` or a name from the profile's
  `database.name_pattern` (slug `review_<id>`), never one in
  `database.forbidden`: run the profile's `worktrees.setup` command with it
  (env file, database, dependencies, migrations). Without a setup command:
  copy the profile's `worktrees.env_file`, point it at the database, and
  create it with `database.create` if missing. Never run two test sessions
  against one database.
- Heavy commands (tests, installs, migrations, mutants) run under
  `"$H0/scripts/cap.sh"` with the profile's `resources` caps
  (`H0_CAP_MEM`, `H0_CAP_TIMEOUT`, `H0_CAP_LOG=<out>/cap.log`).
- Test commands come from the profile (`commands`, and its gotchas), else
  the repo (`justfile`, CI config). Read no notes, skills, or prior reviews
  of yours about this change.
- Don't rerun what `facts.md` already ran: its head and base runs are the change's tests on
  both commits. Guard removals, if you do any (`references/checks.md`): Python ones through
  `guard_runs.py`, others from one script started once (apply, targeted tests, restore, log
  `id | rc | first failing test`).
- Waiting on your own background job: it writes a done marker as its last step; wait in the
  foreground with the preamble's bounded until-loop until the marker exists or the process is
  gone. Never rely on a monitor or notification alone.
- Re-review: verify the comment ledger (every thread and review-body ask) first, then the
  new diff.
- Output goes to `<out>` (git-excluded).

## Facts in the background, suspects first

Right after setup, before reading the code (with `facts=<dir>`: skip steps 1-2, the facts
are `<dir>/facts.md` and its run may still be going in your worktree, so the same rule
holds: run nothing there until `<dir>/facts.done` exists):

1. `python3 -I "$H0/scripts/review_prep.py" facts-plan --worktree <worktree> --head <head>
   --base <base> --out <out>` writes `<out>/facts-plan.json` from the profile's `facts_runs`;
   add a run only for a test file it prints as unmatched. Exit 3 (no `facts_runs`): write it
   by hand (format in `$H0/scripts/disbelieve_facts.py`'s docstring): one `tree: head` run
   per test runner over the change's test files, the same with `tree: base`, `profile` set.
   Then `review_prep.py bundle <worktree> <base> <head> --out <out>/context.md`.
2. Start `python3 -I "$H0/scripts/disbelieve_facts.py" <out>/facts-plan.json; touch
   <out>/facts.done` in the background. While it runs the worktree goes to base and back:
   read code only through `git -C <worktree> show <head>:<path>` or `git grep <pattern>
   <head>`, and run nothing in the worktree until `facts.done` exists.
3. Meanwhile read `<facts>/context.md` (`<out>/context.md` without `facts=`) whole, in one
   turn: the commits, the diff with each changed Python function whole. Send independent
   reads and greps together. Then write `<out>/suspects.md` from the PR body, linked issues
   and the diff only:
   everything that could be wrong, before any evidence, one row each (when ⟨this⟩, the code
   does ⟨that⟩ | where | the probe that settles it), with `references/checks.md` as the
   checklist.
4. Then read `facts.md` and add rows for what it shows (a new test that passes on base, a
   guard candidate, a BROKEN run to redo by hand). Facts are counts, not verdicts: a green
   run removes no suspect. A new test that passes on base proves nothing.

Then work the suspects with the checks below.

## Stance, checks, severity

Read these three files now, fully, from the `references/` folder next to this SKILL.md; they
are part of this skill and apply as if written here:
`references/stance.md` (what counts as evidence), `references/checks.md` (by shape, the
reachability gate, the always-checks), `references/severity.md`.

## Finish

Write to `<out>` as you go — each probe's command and output,
each test and its red log, each finding as soon as it has evidence, under its
`P-n` from `python3 -I "$H0/scripts/h0-task.py" next-id <ids> P` (`ids=` from the
caller, else `<out>`) — not at the end. The conversation may be compacted mid-run; the directory is the
record. After a compaction, re-read the directory before continuing and do
not redo what is already there. If resumed, start from the directory, not
from the PR.

Keep going until every claim has a verdict with its command, or an explicit
"couldn't verify because". Then stop. Don't approve; don't write the
production fix. Leave the worktree clean (`git status --short` empty) and
say what you couldn't isolate. Called by another h0 skill (it gave `out=`): print the
worktree and database removal commands, don't run them; the caller cleans. Called alone:
append each worktree, database and cache index to `<out>/created.txt` as you create it
(`<kind><TAB><value>`, the kinds of `$H0/scripts/h0-cleanup.sh`), and once the review is
written run `"$H0/scripts/h0-cleanup.sh" <out>`.

Hand back in `<out>` exactly as `references/outputs.md` (next to this SKILL.md) says; read it
now, fully.
