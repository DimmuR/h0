---
name: h0-feedback
description: "h0: answer review feedback on an open PR or pasted review notes: check every claim with evidence, settle fix / argue / ask / defer with the user, fix, self-check and draft replies. Use when a PR got review comments or changes were requested."
argument-hint: "<PR URL | owner/repo#n | prN | task id> [pasted notes] [rounds=<n>]"
---

# h0-feedback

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

## Task stage

Kind `feedback`: one task per round of feedback on a PR, in the change task's folder under
`feedback/<change id>-fb<N>/` (`h0-task.py create --kind feedback --change <change id>
[--pr <n>]`; `h0-queue.py add --pr <n>` does the same). Lane lean (the default): `snapshot` →
`decide` → `fix` → `self-check:r<N>` → `replies`. `decide` checks every thread itself (§2,
in this session) and settles it: interactive with the user (§3), in the queue with the decider
under the stop rules below; `fix` builds every agreed change in one session, one phase. Default
target `replies`: the queue runs the whole round and it ends as a bundle the user sends from
h0-desk; it stops earlier only on a question (`--target snapshot` when the user wants to decide by day). Lane full, only when asked (`--lane full`): `assess` (§2 by a
subagent, a queue takes it overnight) is its own stage before `decide`; default target `assess`.

Paths: every file below is in `TASK_DIR` (the feedback task). `CHANGE_DIR` is the change
task's folder it sits under (from `h0-ctx.sh`): read it, write only its `task.md`, only in an
interactive `decide`. The task's history and `result.json` are the record of each stage.

**Which task (interactive).** `/h0-feedback <PR | task id> [notes]`: a task id resolves
with `h0-ctx.sh --task`. A PR: `python3 -I "$H0/scripts/h0-queue.py" resolve pr<n>` gives the
PR's feedback task whose status is not `done`, else a new one for its change task (the one
whose `pr` is the PR, else whose `issue` the PR closes). No such change task: `resolve` refuses;
then you create it with `h0-queue.py resolve <the PR's issue>` (or the PR's head branch as its id
when it is kebab-case, `h0-task.py create <id> --kind change --issue <n> --pr <n>`), then
resolve the PR again. Notes the user pastes (a review from chat, a call, an
email) go verbatim into `TASK_DIR/input/message-<n>.md` with who said it and when; they are
threads like the PR's. `start` refuses a stage past the task's target, so first move the
target to where the user takes it today (`h0-task.py set <id> target replies`, or
`decide`). Then run the stages from the task's current one, each with `h0-task.py start`
(a `self-check` round with `--rounds <rounds>`) and `end` as the protocol says.

**Worktree.** `assess` (probes), `fix`, `self-check` and `replies` work in `WT` on `BRANCH`:
the task's resources, a worktree (the change's own when it is free: see §1) from the **PR head** on `h0/<feedback id>`, `BASE_SHA` the
merge-base with the PR's base branch, `HEAD_SHA` the PR head. Empty `WT`: auto ends
`failed`, notes "no worktree: the task's resources were not set up"; interactive sets it up
as §1 says under those names and records it (`h0-task.py set <id> resources.worktree
<path>`, `resources.branch`, `resources.base_sha`, `resources.head_sha`).

| stage | does (§) | writes in `TASK_DIR` | done check (`h0-task.py end`) | auto blocks on |
| --- | --- | --- | --- | --- |
| `snapshot` | §1's snapshot of the PR and its issue; the pasted notes in `input/` | `snapshot/` (the raw snapshot) and `snapshot/threads.md`: one line per open thread, review-body ask or pasted ask: `thread-<n>` (numbered on from the change's earlier feedback tasks, never reused), the GitHub thread or comment id or `input/<file>`, reviewer, `path:line`, the ask in one sentence; resolved threads under `## Resolved` | `snapshot/` not empty | nothing (`gh` failing ends `failed`) |
| `assess` | §2 | `feedback.md`, one row per `thread-n` of `threads.md` with verdict and evidence; the evidence (probe or test output) in `evidence/thread-<n>.*`; probe and test code stays in `WT` on a scratch branch, or is removed before the round ends (`WT` left clean); `escapes.md` and the review fixes for what h0's review let through, in the outbox | `feedback.md` has its `thread-n` rows | nothing |
| `decide` | lean: §2 then §3; full: §3, as the interview below | lean: `feedback.md` and `evidence/` as `assess` writes them; `decisions.md` (one block per thread or group, naming its `thread-n` and one of FIX, FIX-OTHER, ARGUE, ASK, DEFER, ACCEPT on the same line), `frame.md`, `questions.md`; `CHANGE_DIR/task.md` only with the user | `feedback.md` has its `thread-n` rows, each with a verb in `decisions.md`; or no rows and a `NOTHING TO ANSWER` line (§2): the round ends `done` | a thread that needs the user (below) |
| `fix` | §4.1 | `plan.md`: a small plan in `$H0/skills/h0-plan/references/progress-format.md` (lean: one phase, a row per thread or group; full: one phase per thread or group of FIX and FIX-OTHER rows; the change's `plan.md` and `frame.md` as background), built as h0-implement does it (read `$H0/skills/h0-implement/SKILL.md`), one commit per thread or group named for what it fixes (§4.1), every Progress row ticked `— <sha>`. No FIX rows: one phase "no code change", ticked `— <HEAD sha> (no diff)` | every Progress row done with a sha on `BRANCH` | checks red after one narrower retry (`RUN_DIR/partial-fix.patch`, reason `failed`); a fix that would change an answered decision |
| `self-check:r<N>` | §4.2 | `self-check/r<N>/`: the reviewers' reports, merged `pr-comments.md`, triage; fix commits for patch-now rows; full lane: the last round adds `dupes.md` and `test-audit.md` | `self-check/r<N>/pr-comments.md` exists; suites not red | a finding that would reverse a user decision |
| `replies` | §5 | `replies.md`: `## Before you post` (diff guard flags, unrequested files as drop-or-mention with a recommendation, the shortstat per kind, the stacked children's restack commands, none run; bring-in commands only without a bundle), then `### thread-n` per open thread with its draft; `post/` (the bundle h0-desk sends, §5) | every `thread-n` of `feedback.md` is in `replies.md`; a GitHub project's bundle was prepared | nothing |

**`decide` is an interview over the comments, like planning a feature**, in the question
format above: interactive goes one thread at a time in the PR's order, clear ones shown as
settled (§3); auto asks the decider in rounds, one question per thread or group of threads
that share a cause. Each opens
with what the reviewer asked and what the evidence says (`evidence/thread-<n>.*`); its options
are the verbs, each saying what it leads to (FIX as asked, FIX-OTHER with its shape, ARGUE
with the evidence, ASK with the question, DEFER with the ticket, ACCEPT with the three
conditions shown). Recompute the frontier
after each round, as §3 says; done when every thread has a verb.
- Interactive: the user answers; each answer is a `decisions.md` block (`By: user`) and a
  `decisions.jsonl` line (category `behaviour`, `scope`, `api`, `data`, `tests` or `ui`
  as the thread is about). A redesign may edit `CHANGE_DIR/task.md` with the user (name it
  in `result.json` as `../../task.md`). Then offer: **A** run the rest unattended now (`fix`
  to `replies` in the queue, started as h0-build's "Unattended" says), **B** continue here
  with the user, **C** stop here (queue it later with `/h0-hub add`).
- Auto: the same interview, the decider answering under
  `$H0/skills/h0-build/references/decisions.md` (`By: decider`), each question also a
  `questions.md` entry. **Needs user (the stop rules):** an answer that reverses the PR's approach
  (a recorded decision, an approach constraint or an answered question of the change), a product or
  architecture call, an edit to `task.md`, a one-way door (a migration or stored-data change, a
  public API or webhook shape, security or permission wording to the reviewer), or a complex fix
  (more than a small change: a new module, several areas, or a redesign the reviewer only hinted
  at). Everything else the decider settles: a clear ask is FIX, a wrong one ARGUE with the evidence. That thread becomes ASK in `decisions.md`
  with a `blocks: yes` question whose options are the answers you would give; the stage
  ends `blocked`, reason `question`. The decision policy's "Keep the run moving" may make it
  provisional instead; then `fix` fills the question's `commit:` and `revert:` lines.

`self-check:r<N>`: h0-review (`$H0/skills/h0-review/SKILL.md`, read by path), on the round's
own changes, `resources.start_sha..HEAD` of `BRANCH` (the reviewers already saw everything below
the PR head; `BASE_SHA..start_sha`, the PR itself, is background a finding may read), out to
`TASK_DIR/self-check/r<N>/`. A round whose `fix` committed nothing has no self-check: `replies`
comes next; their contract is
`CHANGE_DIR/task.md`, `frame.md` and `feedback.md`. `result.json` adds `"suites_green"`
from the facts and `"again": true` when the stop rule (h0-review's task mode) wants another round.

`replies`: run the diff guard first (§5). The last self-check round's own commits (its
fixes, duplication sweep, test audit, acceptance fixes) count as reviewed. An `unreviewed`
flag means commits made after that round ended (a hand edit): end `failed`, notes naming
them; the way out is another round first (`h0-task.py start <id> self-check:r<N+1>`).

Turn a PR's review feedback into evidence, agreed decisions, fix commits and reply drafts.
Never posts, pushes or writes to the tracker: replies are drafts, commits stay local.

It reuses h0-build's references; read and follow, with `$H0/skills/h0-build/references/`:
`decisions.md` (ledger, decider policy), `reviews.md` (triage, fix, stop rule), `prompts.md`
(subagent templates, COMMON block, reviewer reports), `outputs.md` (outbox), and the hard
rules of h0-build's SKILL.md. Where this skill differs, this skill wins.

## 1. The PR

- Resolve it: `gh pr view <PR> --json number,title,url,headRefName,headRefOid,baseRefName,state`
  (a URL or `owner/repo#n` names the repo). Not open: say so and stop (a stage ends `failed`
  with `"retry": false`: another try cannot change it).
- Snapshot it with its linked issue: `"$H0/scripts/issue-snapshot.sh" <repo> <pr> <issue>
  --out TASK_DIR/snapshot/`.
- Red CI on the PR head is a thread too (reviewer `CI`, id `ci:<check name>`), one per failing
  job: `gh pr checks <PR>`, then `gh run view <run> --log-failed` → the failing tests and their
  errors into `snapshot/ci-<n>.md`. Assess settles whose it is like any claim: the PR broke it
  (red at the PR head, green on base: FIX), pre-existing (red on base or on the base branch's
  latest CI too) or flaky (passes when run again here): those two are no fix, a line in the
  review body. No thread reply for CI.
- The worktree: `python3 -I "$H0/scripts/h0-resources.py" ensure <feedback id>`. It branches
  from the **PR head** as GitHub has it (after any squash or hand fix; when it can't be fetched,
  stderr says it starts from the last fetched `origin/<branch>`: tell the user), sets `BASE_SHA` to the
  merge-base with the PR's own base branch (what the PR changes) and records both; `HEAD_SHA`
  is the PR head (what the reviewers saw). When the change's worktree is live, clean and idle,
  the round works there on its own branch (its database and setup reused, deps reinstalled when
  a lock file changed); else it gets its own. Leave `WT` clean at the end of each stage (probes
  committed on a scratch branch or removed): the next round or the change switches it back.

## 2. Assess

Lean: the `decide` session does it itself, before the first question, probing independent
threads in parallel calls. Full: the `assess` stage, one subagent.
Read `references/assess.md` now and follow it (again after a compaction): the assessor writes a `feedback.md` row per open thread with its verdict, evidence, whose it is (new, core, side promise, not promised, from a base run), impact, fix shapes and the proposed action; then the escapes: what h0's own review let through becomes a proposed review rule or lesson.

## 3. Decide (interactive by default)

Interactive: one thread at a time, in the order of `threads.md` (the PR's order), so the user
always knows where they are and what comes next. Per thread, in the question format above:
the reviewer's own words first, quoted (the whole comment when it is short, else its key
sentences with "…"), then **whose** in one line with its evidence ("on develop too, probe …;
#<issue> doesn't ask for it; the PR body doesn't promise it"), then **today** (what the code does now, from the
evidence), **history** (where it came from: an earlier round, a decision, a design, a
ticket), then the verbs as options with the recommendation and why. The user may ask
follow-ups and explain; when an answer could be read two ways, say how you read it, then
settle the thread and go to the next. A thread whose decision is clear (the evidence leaves
one sensible verb, or it is already done) is not asked: show it in its place with the
quote, the decision and a one-line reason ("settled: FIX, the probe shows the leak"), and go
straight on to the next thread in the same message, without waiting; the user can object
to it any time. Threads that share a cause are settled at the first of them, which says the later
ones it covers; the later ones still appear in their place as settled. Facts come from the
assessment or new probes, never from the user. After each answer:

- An answer that changes the approach (a redesign) opens new questions for the threads that
  depend on it. Record the agreed direction as a decision; when it changes what the PR must
  do, update `CHANGE_DIR/task.md` (acceptance criteria, out of scope) with the user, and
  rewrite the changed criterion's check in the same run (`$H0/templates/acceptance-checks.md`
  "A wrong check", `--proof questions.md#Q-n` or the decision). A
  redesign too big for this round: rewind the change task to `plan` (`h0-task.py rewind
  <change id> plan --why …`) and plan it with the user.
- Done when every open thread has a decision: FIX or FIX-OTHER (its agreed shape), ARGUE
  (the evidence to cite), ASK (the question), DEFER (the ticket), ACCEPT (the conditions).

Before the closing summary, check the agreed set as the reviewer will, and show it unasked
with the summary: per thread, whether the outcome matches the reviewer's own "Expected" word
for word, and where it differs, how and why the reply must say so; agreed shapes that were
trialled apart but touch the same code (the corner none of the trials ran, e.g. the
interrupted path of a combined fix); risks ranked biggest first. Each unproven corner becomes
a test the fix must add.

Every decision is a ledger row in `TASK_DIR/decisions.md` (`By: user`). Then write
`TASK_DIR/frame.md`: the agreed changes, the threads each closes, what is argued or asked,
and the corners the fix must prove.

Auto: the decider answers the rounds as the Task stage's `decide` says.

## 4. Fix and self-check

h0-build's hard rules apply (rule 1 in auto: never ask).

1. **fix**: a small `TASK_DIR/plan.md` with `frame.md` and `decisions.md` as settled input;
   small agreed changes may be one phase. Every FIX row maps to a phase; it maps to a test
   only when `$H0/skills/h0-build/references/tests.md` says one earns its place (a
   docstring, a rename or a refactor under existing tests needs none). Built as
   h0-implement does it, one commit per thread or thread group, named for what it fixes in
   plain words in the project's commit style (no task id, no thread number: the commits are
   pushed as they are and are the answer a bot gets). A behaviour fix that earns a test gets one that
   fails without it, extending an existing test before adding one. A thread asking for
   fewer or merged tests is answered with a trim table (test, scenario, real trigger?, keep
   / merge / cut, AC) in its own commit.
2. **self-check:r<N>**: h0-review in task mode, as the Task stage says (triage, fixes, stop
   rule, and on the full lane the last round's duplication sweep and test audit); `rounds=` as h0-build,
   `deadline=` as the stage protocol. The sweep's area is the PR's feature area, base-branch
   code included. A finding that would reverse a user decision becomes a `blocks: yes` question.

## 5. Replies

Read `references/replies.md` now and follow it (again after a compaction): the reply drafts per thread, in the reviewer's thread order, never posted.
