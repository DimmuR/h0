# Reviews, triage and fix rounds

Two loops. The **inner** loop is the plan phases (`implement:p<N>`); after each
`[checkpoint]` phase a light review (`h0-project-review depth=checkpoint`) catches drift
while it is cheap. The **outer** loop is the `self-check:r<N>` stages: h0-review runs the
independent reviewers and uses the triage, fix, AC audit, stop rule, duplication sweep and
test audit below.

Resource rules (h0-build's hard rule 4) go into every reviewer and fixer prompt verbatim.
At most `resources.max_subagents` subagents at once in total. Which tests are worth having,
for reviewers, triage and fixers alike: [tests.md](tests.md).

## Checkpoint review (inside `implement:p<N>`)

h0-implement runs it (its references/phases.md "Checkpoint review") in the same stage run, right after it commits a
`[checkpoint]` phase P, before the stage ends:

1. The reviewer ([prompts.md](prompts.md#checkpoint-review): the plan, decisions, ADRs
   and ACs against the code, plus the review rules for the touched files): reads the
   task's `WT` at the phase commit, runs no tests, edits nothing; output
   `TASK_DIR/self-check/cp<P>/`. A subagent. An implementer that is itself a subagent ends
   with `checkpoint review pending`, and the session that started it runs the review
   (h0-implement's "Checkpoint review").
2. Triage (below) into `TASK_DIR/self-check/cp<P>/triage.md`. `decision needed` rows become
   `blocks: no` questions that keep the recorded decision meanwhile; the self-check
   triage takes up the answers.
3. The implementer applies the `patch` rows in `WT` as "Fix" says: one commit
   `fix(<id>): Checkpoint <P> review fixes`; `fixes.md` next to the triage.
4. The checkpoint after the last phase is the same; `self-check:r1` runs the tests at
   full depth right after.

A finding the reviewer could only confirm by running something is marked `needs run` in
its table; the fixer runs it (red first) and drops the row when it passes.

## AC audit → `TASK_DIR/ac-matrix.md`

Every self-check round:

| AC | Text (short) | Evidence | Status |
| --- | --- | --- | --- |
| AC-3 | removed for good later | `test_prune_deleted_recipes` (pass, r1 run log line) + probe | covered |

Status: `covered` (a test through the real entry point, a passing acceptance check in
`checks/acceptance/results-*.md`, or proof, shows it), `partial`,
`missing`, `not checked` (the UI pass or the acceptance checks could not run). Also every row of the plan's risk and test map (which carries the promises
and watch-outs); a row the plan lists under `Not tested` with a reason is
`not tested by design`, not a gap. `partial`/`missing` → a `patch` row (severity major); `not checked` → a `decision needed` row.

## Triage → `triage.md`

Merge every finding (checkpoint review, both reviewers, the UI pass, AC audit, the diff
guard: source `guard`; a `flag` row is `patch` unless you write why not, a candidate is `patch` only
when you confirm it; every `H0_GUARD_SKIP` in the worktree's `hook.log` since the last round:
source `hook`, the skipped flag re-judged here). Re-check each yourself
(re-run the probe or read the code); drop what you can't reproduce, with a note. One row
each:

`id | source(s) | location | claim | evidence you checked | severity | bucket | reason | judgement?`

The id: a `dismissed` row keeps the reviewer's `P-n`; every other row is a confirmed bug,
`B-n`: the ledger's id when `ledger.md` has the same mechanism, else a new one from
`h0-task.py next-id <task id> B`.

Severity: critical / major / minor, as `$H0/skills/h0-disbelieve/references/severity.md`
says (the one scale). A
**test-only** row (the code is right, a test is missing) is never critical: major when its
trigger is on a **risk path** (tests.md "Always tested": locks and commit order,
permissions and tenant access, deletion and data loss, migrations, job commit and
cancel), else minor.

A finding from a surviving mutant, or any "no test covers this", needs the trigger the
reviewer named: actor, entry point, input or state, and a `file:line` chain or a probe.
Without one it is `dismissed` (no trigger). A survivor in dead code may be fixed by deleting
the code, never by a test that cannot go red.

**Fit.** Before a `patch`, check the shape the finding asks for: it must not import feature
code into shared/core code, call across a layer the project forbids, or add a second copy
of a rule. If it would, the row is `patch` with another shape, written in `reason`.

Each row gets `whose` (new / worse / core / side promise / not promised) and `from`, as
h0-review's `references/triage.md` step 4 says, then one bucket, the same words every h0
review uses:

- `patch` — new, worse or core: every critical and major; minor only when it
  fixes wrong behaviour a user can see, or breaks a project rule or lesson, in lines this
  change adds or touches (a human reviewer would ask for it), or a comment, docstring or
  name in touched lines that misleads. A test-only row is `patch` only when tests.md says
  the test earns a place. A ledger row marked fixed whose bug shows again is `patch` under
  its old `B-n`.
- `follow-up` — real, not fixed on this branch, with where it goes: not promised (the
  base has it, the task doesn't cover it), or a minor outside the touched lines or not
  visible to a user →
  `TASK_DIR/follow-ups.md` (location, what, why it can wait; the PR draft's notes list them);
  a later plan phase or a named ticket covers it → that phase or ticket, named; another
  ticket of the same epic → an outbox note for it (`RUN_DIR/outbox/notes.jsonl`, `kind:
  inbox`, `task` its change id when it has a task, else `kind: note`); unrelated to the epic
  → a draft issue (product level, repro steps, "Must not change") as a `kind: backlog`
  outbox entry, never created on GitHub. A feature flag that hides the bug is never a reason
  to make it a follow-up: flags are temporary.
- `decision needed` — a side promise that doesn't hold (fix it or narrow the promise),
  would reverse a decision the user made (decision policy rule 1),
  needs mixed-version compatibility against data loss, a product or ADR call, or a fix that
  failed after real effort: a question with options and a recommendation (one-sentence
  reason) in `questions.md` (the stage protocol's shape).
- `accept` — an edge case the decision policy's "Accept the risk" rule covers, all three
  of its conditions shown in `reason`: a ledger row `accepted: …`, not fixed, no follow-up.
- `dismissed` — false positive, can't reproduce, no trigger, below minor, or an open
  ledger row (accepted, follow-up, decision pending) with the same mechanism; say why.

A security finding is never dismissed: it is `patch`, a `follow-up` when the base has the
same hole and the task doesn't cover it, or a `follow-up` to the task that owns it
with an acceptance criterion there, only when nobody can reach the hole before that task
lands (its flag off, this PR not merged alone). Each of project-review's predicted comments
is a row with `judgement? = yes`.

Rows where severity or bucket is arguable get `judgement? = yes`: settle them by the
decision policy and say why in `reason`. Every row but `dismissed` is in `TASK_DIR/ledger.md` under its `B-n`
(cumulative; later rounds treat it as known). Fix approaches with real alternatives are
decided like any decision (options, recommendation with its reason) and logged in `decisions.md` (`by: triage`).

## Fix

Fixer subagent in `WT`:

- The acceptance checks (`TASK_DIR/checks/acceptance/`) are the target, locked at refine:
  run them, never edit them. A failing one is fixed in the code; when the check itself is
  wrong the fixer says so with the evidence, and the stage corrects it as
  `$H0/templates/acceptance-checks.md` "A wrong check" says (decision needed only when it would have to expect less).

- Simplest correct shape, not the smallest diff. Before editing, write in `fixes.md` two
  alternatives to the obvious fix (one that deletes code, one that drops the construct the
  finding names) and why the chosen one is simplest for a reader. A null guard is not a
  fix for a thrown error: remove the cause. A rule the plan's `## Rule owners` names is
  called, never copied. A comment or docstring row is
  fixed by rewriting it to its shortest true form, or deleting it; never by appending. A behaviour fix is proved
  red once (revert the fix, record the red run; Python fixes all at once with
  `$H0/scripts/guard_runs.py`: each fix as `old`, the code before it as `new`, killed = red);
  what stays in the suite, in this order:
  (1) an existing test already goes red without the fix → nothing new; (2) a row, an
  assert or a step in an existing test, the most general one that builds the state (a
  flow or table test over a single-case test); (3) a new test function only when no
  existing test can carry it and tests.md says the risk earns one. Otherwise the red run
  is a probe in the review folder, not a kept test. Record which of the three in
  `fixes.md`.
- Test-only rows: add the test only when [tests.md](tests.md) says it earns one; else the
  row is `dismissed` with the reason. Never add a test for a `dismissed`, `accept` or `follow-up`
  row, or an unreachable one.
- Reviewers' tests and probes (`review-tests.patch`, probe specs) stay in the review
  folder. Take one over only as the red-first test of a behaviour fix that no kept test
  already covers.
- Run, side by side in one call: `python3 -I "$H0/scripts/touched_checks.py" --worktree
  <WT> --base <base> --add <touched backend area>...` (plus `--add` the migration tests when
  a migration changed; the change's test files, touched frontend specs and lint on touched
  files come from the diff and the profile; what it prints as unmatched, by hand under `$CAP` with the
  profile's `commands` and gotchas).
- A fix that can't be made green: revert it, row → `decision needed` with what was tried.
- One commit per round. `fixes.md`: row id → files, test (new, extended, or none and
  why), red run, commands with pass counts.

## Stop rule

After round N's fixes, start round N+1 only if:

- the round fixed a behaviour finding of major or critical; or
- a code fix touched a risk path (above); or
- the AC matrix still has `partial`/`missing` after this round's fixer closed what it could.

Test-only rows and fixes (the fixer's red run already proves them), `accept` and `follow-up`
rows never start a round on their own, nor does a check that could not run.
A round whose confirmed rows are new cases or regressions of the class the previous fix
targeted stops that class instead (h0-review's task-mode.md, "Not converging").
Otherwise stop. Always stop after `rounds`, or when the clock is past `deadline=` (then
finish the current fix step, run the touched tests, and go to the duplication sweep).
h0-review turns this into the round's `again`.

## Rounds after the first

Round 1 reviews the whole change (a feedback task's round 1: the feedback's fix commits).
Round N ≥ 2 checks round N−1's fixes, and its reading starts from them: h0-review's
`review_start.py --since <head round N−1 reviewed>` bundles only the commits since, pointing
at round N−1's `facts/context.md` for the rest.

- **Light** (default): disbelieve only, on round N−1's fix commits (and a restack delta),
  plus the leads round N−1 left open, given as claims to check by running: its follow-up
  rows marked as leads and its rows dismissed for no trigger, one line each (id, location,
  claim). No project-review: the triage itself checks the decisions round N−1's fixer
  logged against `task.md` and the ADRs they cite. UI pass only when those fix commits
  touch `paths.frontend`: the screens they change, plus the scripts of earlier UI findings.
- **Full** (both reviewers, the UI pass as usual): when round N−1's fix commits touch
  permissions or tenant access, migrations, or deletion, purge and other data loss.
- The last round's acceptance checks run either way, and on the full lane its duplication sweep and test audit.

Why: every major that rounds 2-3 found came from the previous round's fixes; a second full
look elsewhere found a few minor rows and none of what maintainers later raised.

## Duplication sweep (last self-check round; every h0-review of someone's PR)

One read-only subagent (role `dupe-sweep` of h0-review's `review_prep.py prompts`), no test runs, over the
touched modules plus their feature area (the repo map's area for each touched file),
base-branch code included. Its leads start with `facts/dupes-scan.md` (`dup_scan.py`:
added blocks that repeat code elsewhere, new files like an existing one); read both sides
of each before calling it. It writes `dupes.md` in the round's folder, one row per pair:

`id (a P-n) | location A | location B | what each computes | input where they disagree, or "can't disagree: <what ties them>" | history | intentional?`

- Candidates: a rule decided twice (SQL and code, server and UI, bulk and single path,
  two handlers, two or more components); a project helper a touched site re-implements;
  a new file, component, modal or list that mostly copies an existing one (head, sidebar,
  paging, the confirm flow); the same value computed in more than one layer (handler,
  service, action); one cleanup or check repeated in two entry points (create and
  rename); a hard-coded list that mirrors a list kept elsewhere.
- `history`: before calling a pair a duplicate, `git log -L` / `git blame` on both sides
  and the ADRs that name them: a split someone made on purpose (a commit or ADR says why)
  is `intentional`, with the citation.
- Rejected candidates listed with the reason; pairs already fixed or in the ledger skipped.

**Parity with the closest feature**, in the same pass. For each new endpoint, action, job,
event, form, modal or overlay the change adds, find the closest existing one of the same
kind (same module first, then the codebase) and compare what the existing ones share:
request parameters and schema, permission checks, what the audit or action entry records,
undo and redo, events sent to other clients, error codes, the props siblings pass to the
same component. Each difference the PR body, the plan or a decision doesn't explain is a
row in `dupes.md` too: `parity | new location | closest feature path:line | what differs |
what a user or maintainer notices`.

Triage: a parity row is a `patch` row (minor; major when the difference is in permissions,
data kept or lost, or undo). A pair with a disagreeing input, or a re-implemented helper,
is a `patch` row (one owner, the other calls it; a mutant on the owner must fail both paths'
tests). A copy that
can't disagree today is still a `patch` row (minor) when the change creates it: every later
fix has to land twice, which maintainers flag. `intentional` pairs are logged only. Fixes go in one commit,
`fix(<id>): Duplication sweep`, then the test audit. Nothing found → no commit.

## Test audit (last self-check round, before proof)

Cheap and read-only: one subagent ([prompts.md](prompts.md#test-audit)), no test runs.
It reads the tests the branch adds or changes (`git diff <base_sha>..HEAD`, test paths)
against the plan's risk and test map and [tests.md](tests.md), and writes `test-audit.md`
in the round's folder:

- counts: tests (with parametrized cases) per map row and per AC; added test lines
  against added code lines;
- one row per added test: the map row or AC it serves, `keep`, `merge into <test>` or
  `cut`, and the reason; flags `duplicate` (same behaviour, no seam reason), `no row`,
  `unreachable`, `implementation detail`;
- never cut: a test on a risk path, or the last test of a row or AC;
- a `cut` or `merge` whose test another (a class table, a broader test) replaces needs the
  mutant table from [tests.md](tests.md#class-tables) showing the replacement kills every
  mutant the cut test killed; without it the row is `keep`.

A fixer applies the merges and cuts in one commit, `fix(<id>): Test audit trims`,
then runs the change's test paths and lint on touched files under `$CAP`. A merge or cut
that breaks the run is undone. Nothing to cut → no commit; say so in `RUN_DIR/run-log.md`.
