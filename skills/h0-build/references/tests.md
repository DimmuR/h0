# Tests: what earns one

One policy for every h0 role that writes, asks for, judges or cuts tests: planner,
plan-review, implementer, fixer, reviewers, triage and the test audit. A test is code a
reviewer has to read. It stays only when it protects something that can really break.
Fewer, sharper tests are the goal; the risky paths below never lose theirs.

## A test earns its place when all three hold

1. **It has a reason on paper**: a row of the plan's risk and test map (`R-n`), the main
   path of an AC, or a refusal or failure the AC names that gives the user a different
   answer (each distinct answer once).
2. **Its trigger is real today**:
   - a user action through a real entry point (endpoint, UI action, task);
   - a realistic concurrent edit or race (two users, two requests, a request and a job);
   - a retry or redelivery the infrastructure really performs;
   - a known production failure (lock limits, timeouts, worker time limits);
   - a bug reproduced red first.
3. **It goes red when the risk happens**: it asserts what the user or the stored data
   shows, with expected values taken from the AC or the fixture inputs, never from the
   code under test.

## Stand-ins a person can see

A stand-in for an outside service (an AI model, payments, mail, a market feed) that answers
anywhere a person looks (a dev or try stack, a proof video, a screenshot) answers with
content nobody could take for real: it says it is a test reply and uses invented names,
and the screen shows that a stand-in is answering. A realistic stand-in is a defect: the
user judges the feature by what it shows, and in an app that shows money or advice a
plausible fake verdict is worse than an error. Where the user tests by hand, whether the
real service or a stand-in answers is the user's choice, never a run's default.

## Always tested

When the change touches them, these keep a real test at their owner layer, whatever the
budget says: locks and commit order, permissions and tenant access, deletion, purge and
other data loss, migrations, job commit and cancel paths. Same list as the checkpoint
tags.

## Never needs a test

- **Dead code**: delete it, and say so; a test that cannot go red proves nothing.
- **A guard nothing can reach**: a check behind another guard, a state no code path
  produces today. Remove it, or keep it and list it under the plan's `### Not tested`
  with the reason.
- **Failures injected at an arbitrary line** (a mock that raises between two
  statements) when a real failure already proves the rollback.
- **A second actor or parameter on the same branch** (staff takes the viewer's path).
- **Implementation details**: call counts, the query count of one fixed path, store
  shape, copy text, framework validation, "the old endpoint is gone".
- **Logging and messages**, and states the data model cannot hold (a state the schema
  allows but no UI sets yet belongs in a class table).

## One owner layer per behaviour

| Role | Owns |
| --- | --- |
| logic | rules, access checks, state changes |
| contract | what a request or page answers: status, shape, auth; one access row per distinct answer |
| jobs | lifecycle: run, retry, redelivery, cancel, failure rollback |
| ui state | one test per state the user sees |
| browser | only a risk that exists only in the rendered page; at most 1–2 per task |

Which test layer plays each role is the project's: the profile's `test_layers`. A role
the profile leaves empty does not exist in that project.

Test each behaviour once, at the cheapest layer that reaches the real path. A second
layer gets a test only when the risk lives in the seam (the contract maps the logic's
error to the wrong status), and the map row says so.

## Writing them

- **Extend before adding**: a parameter, an assert or a step in an existing test that
  already builds the state. A new test function needs a row that no existing test covers.
- **Shared setup**: fixtures or the test package's helpers. Build only the data the case
  needs (one app type, not four). Never import helpers from another test module.
- **Break it once**: for High-impact rows and every always-tested path, after green,
  revert or weaken the guarded code, watch the test go red, restore. Log the red run
  (implementer: phase notes; fixer: `fixes.md`). A test that stays green is rewritten or
  deleted.
- No h0 ids in repo code or test names.
- **Remove a test only after its replacement kills everything it killed**: run the old
  tests green on unmutated code, then 3+ mutants of the guarded code against old and new;
  log the table (`mutant | old | new`). A mutant only the old test kills keeps it.

## Class tables

When two or more rows, ACs or threads check one rule across states (what the user is told
vs what happens; list vs count vs access; bulk vs single path; server vs UI):

1. Search the repo for an existing matrix strategy first (parametrized state tables,
   `docs/**/*test*plan*`, `*matrix*`); copy its format and ids.
2. Write one parametrized table over the states the data model can hold (not only the
   ones today's UI sets), with an `expected` column taken from the AC or ADR, never from
   the code; every path the rule runs through is asserted against the same row.
3. Record it in the risk and test map: `table: <test> replaces <tests>`. Cut the replaced
   tests only per the mutant rule above.

"Lean" never argues against a table that replaces case tests or covers states no test
reaches: judge it on net lines plus states covered.

## Budget

Aim for added test lines at most the profile's `guards.test_budget` times the added code
lines (default 1.5; a project whose maintainers want leaner tests sets less). Above it, the
plan says why and the test audit runs; tests on the always-tested list are never cut to meet
it. Count is never the goal: a small change with three risky paths may need more.

| Map row (impact × likelihood) | Gets |
| --- | --- |
| H×H, H×M | one test at the owner layer, plus break it once |
| H×L | a test when it is on the always-tested list or guards a permission, limit or validation; else `Not tested` |
| M×any | extend an existing test; a new one only when none reaches the path |
| L×any | `Not tested`, with the reason |

## Who does what

| Role | Uses this file to |
| --- | --- |
| planner | build the risk and test map and `### Not tested`; state the budget; plan a class table where a rule spans states |
| plan-review | challenge each row: source, real trigger, cheapest layer, "fails if", over budget |
| implementer | write tests only for map rows and AC paths; break it once where required |
| fixer | give a behaviour fix one red-first test, extending first; leave review probes in the review folder |
| reviewers | name the trigger (actor, entry point, input or state) for any missing-test or mutant finding |
| triage | reject a test gap with no trigger ([reviews.md](reviews.md#triage--triagemd)) |
| test audit | count tests per row; flag duplicates and tests with no row |
