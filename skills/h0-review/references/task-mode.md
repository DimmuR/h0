# h0-review: 5. Task mode: fix, audit, stop rule

Part of `h0-review/SKILL.md` ("5. Task mode: fix, audit, stop rule"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

- **Fix**: a fixer subagent in `WT` takes the patch rows ("fixer" template in h0-build's
  prompts.md; rules in its `references/reviews.md` "Fix": simplest correct shape, red once,
  what stays in the suite, run under `$CAP`), one commit `fix(<id>): Round <N> review
  fixes`, `OUT/fixes.md`. It fills the `commit` column. A fix it can't make green is
  reverted and the row moves to decision needed with what was tried.
- **AC audit** (as h0-build's reviews.md "AC audit") → `TASK_DIR/ac-matrix.md`: every AC
  of `task.md` and every row of the plan's risk and test map, `covered` / `partial` /
  `missing` / `not tested by design` / `not checked` (the UI pass or the acceptance checks
  could not run). `partial`/`missing` → a major patch row; `not checked` → a decision-needed
  row "AC-n not checked: <reason>", never a patch row and never a reason for `again`.
- **Ledger**: every confirmed row (`B-n`) is in `TASK_DIR/ledger.md`: new ones appended,
  known ones updated in place (later rounds treat it as known). Known follow-up rows are
  judged again each round against `task.md` and the current rules: one that breaks an AC
  becomes a decision-needed row (root fix / narrow fix / accept, decisions.md rule 5),
  never a follow-up because it is rare.
- **Stop rule → `again`**: `again: true` when patch rows still need a look after this
  round's fixes and the round cap is not hit. Need a look = a behaviour patch row of major
  or critical was fixed, a code fix touched a risk path (h0-build's tests.md "Always
  tested"), or the AC matrix still has `partial`/`missing` after this round's fixer. Test-only
  rows and fixes (their red run proves them), follow-up rows and checks that could not run
  never do. **Not converging**: when this round's confirmed rows are new cases of the class
  the previous round's fix targeted (round 1 of a feedback task: the fix stage's fixes, and
  the earlier feedback rounds' fixes of the same thread), or regressions from that fix, more rounds won't close
  it: stop patching that class (`again: false` for it) and end with a `blocks: yes`
  question giving the three ways of decisions.md rule 5 ("Open class"). Cap: `rounds=`, else the workflow's
  `caps.self_check_rounds` (the project's workflow.yaml, else 3); past `deadline=` counts as hit.
- **Last round** (`again: false`): the duplication sweep and the test audit run here, as
  h0-build's reviews.md describes them ("Duplication sweep", "Test audit"; prompts: role
  `dupe-sweep` of `review_prep.py prompts`, h0-build's "test audit"), writing `OUT/dupes.md`
  (copied from `RAW/dupes/dupes.md`) and `OUT/test-audit.md`, each
  with its own fixer commit (`fix(<id>): Duplication sweep`, `fix(<id>): Test audit
  trims`) when it found something. Lane lean: neither runs.
- **Acceptance checks early**, every round with checks in `TASK_DIR/checks/acceptance/`: start
  them in the background when the reviewers launch (§2), on the head under review: the task's
  stack (`eval "$(python3 -I "$H0/scripts/h0-resources.py" ensure <id> --stack)"`; no slot
  free at once: skip the early run), then `h0-checks.py run <id> --url "$FE" --api "$BE"`.
  While the reviewers work, look at each check that did not pass: the app is wrong → a
  patch row; the check is wrong → corrected now, as below. When the round ends with no
  commit after that run, it is the final run below; otherwise the final run is still due.
- **Related tests**, last round, on the final head (with the acceptance checks below; any
  later commit means running both again): the tests of other code the change can break,
  which the facts never run (a helper's other callers, mocks of what it calls).
  `python3 -I "$H0/scripts/related_checks.py" --worktree "$WT" --base <BASE_SHA> --out
  RAW/related --record OUT/related.json` (nothing in the profile's `related_runs`: skip). Each
  `new` failure is a major patch row "breaks <test file>: <what the log shows>" for the fixer,
  then one more run; flaky and pre-existing ones are a line in the report, never a row. Red
  on the final head fails the done check.
- **Acceptance checks**, last round, as the very last step: after every other commit of
  the round (fixer, sweep, audit, check repairs), on the final head. Any commit after this
  run means running it again; results on an older head fail the done check. The task's
  stack (`eval "$(python3 -I "$H0/scripts/h0-resources.py" ensure <id> --stack
  --slot-wait 1800)"`), then `python3 -I "$H0/scripts/h0-checks.py" run <id> --url "$FE"
  --api "$BE"` (the results take the running stage's name; `stack-stop <id>` after, also
  on failure). A failing check whose output shows the app is wrong is a major patch row,
  "AC-n check fails: <what the output shows>", for the fixer (`fix(<id>): Acceptance check
  fixes`), then one more run. A check that is itself wrong is corrected as
  `$H0/templates/acceptance-checks.md` "A wrong check" says, then one more run; one that
  would have to expect less is a decision-needed row. No stack (exit 3): run it without
  `--url`, so the results record that nothing could be checked.
  **Every check that didn't pass in the final results has a row in the report naming its
  `AC-n`**, whatever the reason: a patch row, a decision-needed row, or "AC-n not checked:
  <reason>" (no stack: the exit 3 reason; a check waiting on Q-n). An error is never left
  without a row.
- Copy `RAW/facts/facts.md` to `OUT/facts.md`.
- **Screens** (when the UI pass ran its app-as-a-whole check): copy its screenshots of
  each new or changed page (full width, and 375px when taken) to `OUT/screens/` and write
  `OUT/screens.md`, one line per page: name, route, how it is reached, the screenshot
  paths. Then set this task's screens to what the pass saw: `h0-appmap.py set <screen> --by
  <task id> --json '{"route": …, "reached_by": […], "states": {…}}'` (fields in the app map
  template), as `$H0/templates/app-map.md` "Keeping it
  current" says; a row the plan's `## Screens` promised that the app doesn't have is a
  patch row, not a map edit.

## Lean lane

A task on lane `lean` runs this same review (§1-§5: facts, disbelieve, project-review, the UI pass when the
frontend changed, fixer, acceptance checks), with three differences. Its `plan.md` is a stub: the AC audit and
project-review's document check work from `task.md` and `decisions.md`. Another round runs only when the previous one
fixed a major or critical behaviour row, up to the cap above; the round at the cap is the last (`again: false`). The duplication sweep and the
test audit don't run.
