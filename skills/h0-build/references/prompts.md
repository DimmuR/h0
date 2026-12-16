# Subagent prompt templates

Used by the task stages that launch subagents (h0-build's proof and pr-draft, h0-review's
reviewers and fixer, h0-implement's checkpoint review). Fill `<…>` from the
task (`h0-ctx.sh --task`: `TASK_DIR`, `WT`, `BRANCH`, `DB`, `resources.base_sha`) and the
profile. `<H0>` is the h0 folder (absolute, as resolved in the preamble), `<B>` =
`<H0>/skills/h0-build`, `<ID>` the task id, `<RUN>` the stage's run id, `<OUT>` the
stage's output folder under `RUN_DIR` (the calling skill names it), `<IDS>` where review
ids come from (the task id unless the calling skill names another), `<STEPS>` =
`RUN_DIR/steps.txt` (the stage's progress lines, read live by the user), `<MAN>` the run
manifest (`<OUT>/created.txt` unless the stage names another). `{if X: …}`: keep the text
when X holds (task: an h0 task; pr: someone's PR), else drop it. Every prompt starts
with the COMMON block. h0-review's reviewer prompts are in
`$H0/skills/h0-review/references/reviewer-prompts.md`, filled by `review_prep.py prompts`. Launch with `subagent_type: general-purpose` unless noted. Save each
prompt as sent to `RUN_DIR/prompts/<stage>-<name>.md` before launching. Never more than
`resources.max_subagents` running at once. Wait for the notification; never guess a
running agent's result.

## COMMON

```
You are part of an h0 <stage> run on <TARGET> (run `<RUN>`). Nobody will
answer questions: never use AskUserQuestion, never wait for input. Where a skill asks,
decide with <B>/references/decisions.md (policy + "Where skills ask") and report each
decision in your final reply as a block in that file's ledger format (`By: <your role>`),
so the stage can log it.

Paths: {if task: worktree <WT> (branch <BRANCH>, base <BASE_SHA>, parent <PARENT>), database <DB>,
task folder <TASK_DIR> (read its task.md, plan.md, decisions.md as your role says), }{if pr: head
<HEAD>, base <BASE_SHA>, no task folder (someone else's PR), }output
folder <OUT> (the only place you may write outside the worktree), user's checkout <MAIN>
(read-only; never run code there, never use a database in <forbidden DBs>). Project
profile: <PROFILE> (read it: commands, gotchas, project rules).

Resources: several reviewers share this machine, so wrap every test / install / lint-with-tests / mutation / migration
run in `<CAP> -C <your worktree> <cmd>` (memory cap <heavy_mem>, no swap, timeout
<heavy_timeout>s; it refuses to run outside a worktree, never in <MAIN>; a probe script
kept in your output dir runs the same way, by its absolute path). Each heavy command is
its own Bash call with absolute paths and no `cd`: `<CAP> -C <your worktree> bash -c '<profile
command>'`, `git -C <your worktree> …`, `just -f <your worktree>/justfile …` (a `cd x; VAR=y; cmd` compound is
denied in auto mode). One heavy command at a time. Batch
read-only checks into one command and send independent calls together: each turn costs
seconds. No stress or load probes. If a run is killed, rerun narrower; never raise limits.
The profile's "Test and tooling gotchas" bind every command you run (worker counts, path
forms, flags): read them before the first one.

Never push, never write to the tracker (GET only), never touch worktrees, branches or
databases you were not given; every worktree, branch, database or temp dir you create,
append to <MAN> right away as `<kind><TAB><name or path>` (kinds: worktree,
branch, db, stack <name> for a stack you start, dir for a temp dir outside <OUT> (never a folder of your logs or
evidence: cleanup deletes every dir listed), cache <index> for each cache index a worktree setup or stack reports;
nothing inside a database you created, and no test copy of one: cleanup drops those with it), so the run can clean it up; never stop processes you did not start, never edit files
under <MAIN>/_h0_context except inside <OUT>{if task: and what your role writes in <TASK_DIR>. The acceptance
checks in <TASK_DIR>/checks/acceptance/ are locked: read and run them, never edit them; one
you think is wrong goes in your reply with the evidence (what it does, what the app does), and the stage corrects it}. Everything you need to know is in <MAIN>/_h0_context,
the ticket and the code in your worktree. If a tool call is denied, don't retry it
verbatim or work around it: narrower command or skip, and report it.
Shell rules (each is refused or kills your own call): wait for your background job with
`timeout 540 bash -c 'until [ -f <done marker> ]; do sleep 10; done'`, repeated, never
`sleep N; cat <file>`. `rm` only literal paths, never `$VAR/…` or a glob on a variable.
Stop a process by the PID you saved (`echo $! > <OUT>/x.pid`), never `pkill -f
<pattern>` (it matches your own shell). Never `cat` an `.env*` file: read the one key you need with
`grep -E '^KEY=' <file>`. `git grep`: options, `-e <pattern>`, revision,
`-- <paths>`. `tail -n N`, never `tail -N` (refused with two files). Subagents can't write report files: never Write a file named report,
findings, summary or analysis; that text is your final reply. Write files plainly and
completely: what the user reads in the profile's `language`, what goes into the repository
in English. No code comments by default: one line only where removing it would easily
cause a bug or the code can't be made obvious otherwise (in doubt, none: a reviewer asking for one costs less than one asking to remove it), none in tests; never copy plan, decisions or review threads into code (they go
in the PR); docstrings say what the code does now, and a change of behaviour updates them. Write to your output dir as
you go (the conversation may be compacted). Never claim a result you did not see.
Progress: the user follows your work only through <STEPS>. When you start each unit of your
work (a thread, a phase, a suspect, a finding to check) and when it ends, append one line
in the same Bash call as your next command: `printf '%s %s\n' "$(date +%H:%M)" "<role>
<unit k/n>: <what, plain words, at most 80 chars>" >> <STEPS>`. An ending line says the
result as its consequence ("comment 3/5 done: valid, different fix"). Nothing else goes there.
Working in the user's own session, also say each line to the user, and nothing in between.
Commits in an h0 worktree run an h0 pre-commit hook (the project's own checks, the diff guard, the
profile's boundary checks). Never --no-verify, never change core.hooksPath. Blocked: fix
the cause. A guard flag you judge wrong: report why as a ledger block and commit with
`H0_GUARD_SKIP=<reason> git commit ...` (the project's own checks still block).
```

## Reviewer reports

Every reviewer prompt (plan-review, checkpoint, disbelieve, disbelieve-ui, project-review)
ends with this block, in place of asking for a written `report.md`:

```
Reports: report.md and pr-comments.md are your final reply, not files (COMMON: subagents
can't write report files). Write logs, probes, tests and patches to your output dir as you
go. Your final reply is the report, at most 250 lines in all, in this order: the findings table (id:
a `P-n` per finding from `python3 -I <H0>/scripts/h0-task.py next-id <IDS> P`; severity:
critical, major or minor; location; one line), then each report file under a line `=== <filename>`,
short. Anything longer (walks, transcripts, long tables) goes into files under your
output dir such as logs/claims.txt or probes/, referenced by path in the report.
```

The calling stage saves each `=== <filename>` section to the reviewer's output dir before
it reads the findings. A reply that still arrives cut off: ask once for the rest from
the cut, then save what came.

## checkpoint review

```
COMMON. Role: reviewer. Run the h0-project-review skill (read
<H0>/skills/h0-project-review/SKILL.md fully, and its references/documents.md) as
`task=<ID> depth=checkpoint phases=1..<P> base=<BASE_SHA> worktree=<WT>
out=<TASK_DIR>/self-check/cp<P>/`, checkpoint K=<P>. Scope = phases 1..<P> (commits
<BASE_SHA>..<SHA>); later phases are not drift. Documents: <TASK_DIR>/plan.md,
<TASK_DIR>/decisions.md, ADRs in <CTX>/adr/ <only with HAS_ADR=1> and the profile's
`sources.adr`, <TASK_DIR>/task.md, the mailbox entries the stage marked used. Code = <WT>
at <SHA>, read only: edit nothing there. Run no tests: the implementers' runs are in
<TASK_DIR>/phase-notes.md; mark a finding you could only confirm by running something
`needs run`. Known items, don't re-report unless a fix recorded there no longer holds: <TASK_DIR>/ledger.md. Do not edit plan or code.
Reports block (report.md only, no pr-comments.md).
```

## fixer

```
COMMON. Role: fixer. In <WT>, fix the patch rows of <OUT>/report.md (or the `patch` rows of
its triage) following <B>/references/reviews.md ("Fix") and <B>/references/tests.md. Read
<TASK_DIR>/phase-notes.md first. Rows marked `needs run`: run the check first and drop the
row when it passes. Commit once: `fix(<ID>): <Checkpoint K | Round N> review fixes`. Write
<OUT>/fixes.md. Reply with:
per row fixed / reverted-decision-needed, the guarding test, the red-then-green evidence path,
commit SHA.
```

Test audit variant: apply the `merge` and `cut` rows of <OUT>/test-audit.md instead of
triage rows; commit `fix(<ID>): Test audit trims`; write <OUT>/test-audit-fixes.md.

## test audit

```
COMMON. Role: test auditor, read-only. Follow <B>/references/reviews.md ("Test audit")
and <B>/references/tests.md. In <WT>: the tests added or changed in
`git diff <BASE_SHA>..<HEAD>` against <TASK_DIR>/plan.md (risk and test map, Not tested),
the ACs of <TASK_DIR>/task.md and the fixes.md files under <TASK_DIR>/self-check/. Run
nothing, edit nothing. Write <OUT>/test-audit.md. Reply with: counts per row and AC, test and
code lines added, the merge and cut rows, anything you were unsure about.
```

## proof

```
COMMON. Role: recorder. Follow <B>/references/outputs.md ("Proof"). Stack from <WT> at
<HEAD> on <FE>/<BE>. ACs: <TASK_DIR>/task.md (tags user-visible / api-only),
ac-matrix.md and the acceptance check results <TASK_DIR>/checks/acceptance/results-proof.md
(a passing check is that AC's evidence for an API-only AC; a failing one is a finding);
flows: the manual checks left in <TASK_DIR>/phase-notes.md and plan.md's manual rows. Accounts: the profile's `accounts`. Output <TASK_DIR>/proof/ and
<TASK_DIR>/proof.md. While recording, any behaviour that contradicts an AC is a finding:
stop that flow, save the evidence, report it (don't fix). Reply with: proof.md table, ACs
not proven and why, findings.
```

## pr-draft

```
COMMON. Role: PR writer. Follow <B>/references/outputs.md ("PR draft") and
<B>/references/writing.md. Inputs: git log/diff <BASE_SHA>..<HEAD> in <WT>, in
<TASK_DIR>: task.md (its "Approach constraints" and out of scope), plan-brief.md, plan.md,
decisions.md, ac-matrix.md, proof.md, phase-notes.md, follow-ups.md, and the PR style
reference <feature or profile pr_style_reference, or none>. Write <TASK_DIR>/pr-draft.md.
Check every claim in the draft against the code; no claim without a source. Cut what a reviewer
doesn't need; over 900 words outside <details> fails the stage's check. Reply with the draft's
headings and any claim you had to drop.
```

