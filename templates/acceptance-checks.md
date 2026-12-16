# Acceptance checks (h0)

"Done" means the user's acceptance criteria hold, checked by something the builder didn't
write. Refine writes one runnable check per criterion a machine can check, before any code
exists; `h0-task.py end` locks them when refine ends. The checks are h0's own tool, not the
user's: how a check drives the app may be corrected (below, "A wrong check"), what it
expects may not. The lock is there so nobody makes a check pass by expecting less: a check
that the app doesn't delete something may get a better selector, never a looser idea of
what "not deleted" means.

## Layout

```text
<task>/checks/acceptance/
├── index.md            # one line per AC: its check file, or manual: <why>
├── ac-1.sh             # an API criterion: curl against the running app
├── ac-2.mjs            # a UI criterion: Playwright, routes and labels from task.md's ## Screens
├── ac-3.py             # anything else through a public surface (a CLI call, HTTP)
└── results-<label>.md  # written by the runner (with .json and a results-<label>/ folder)
```

`index.md`, one line per `AC-n` of `task.md`, the how in the project's language (the user
reads it):

```
- AC-1 → ac-1.sh: <how it is checked, one plain line>
- AC-4 → manual: <why a machine can't check it: taste, a real outside service, …>
- AC-6 → ac-6.sh, holds today: <how>; a criterion the base already meets ("stays as today")
```

Check files are named `ac-<n>[-slug].<ext>`, ext `.sh`, `.bash`, `.py`, `.js`, `.mjs` or
`.cjs`. Refine's done check needs a line for every AC, each naming a file that exists or
giving the manual reason. `results-*` is the runner's output and is not part of the lock.

## What a check may do

- Talk to the app only through its public surface: HTTP to `H0_API_URL`, a browser on
  `H0_BASE_URL`, the app's own command line in `H0_WT`. Never import project code, never
  read its database or files, never call its internals: the check must hold for any
  implementation that meets the criterion.
- Log in, seed and drive the browser through the project's helper library
  (`$H0/templates/helpers.md`), imported, never copied into `checks/`.
- Get everything from the environment below: no ports, accounts or paths written into it.
- Never guess how the app works. Every selector, label, route, request field and error code
  is read from the base code (or `## Screens` for a screen that doesn't exist yet) before it
  goes into a check: an error's value, not its constant's name; the fields the API's
  serializer requires; where a fresh account lands after sign-up.
- Wait for what the expectation reads (the element, the response, the row), never for a
  quiet network or a fixed time: a page is often idle before its content loads (lint
  refuses `networkidle`).
- Make the data it needs through the same surface, with names that carry `H0_RUN_ID`, so it
  runs again on the same stack and in any order with the other checks. These names stay in
  the checks: media for people (proof, PR, review comments) is made with `h0-video` on data
  that reads like a real person's work.
- Assert what the criterion promises, with expected values from the criterion, never from
  how the code is built. Plain and short: a reviewer reads it in a minute.
- Write files only under `H0_CHECK_OUT` (its working directory): screenshots, responses.
- On failure, print one line that says what was expected and what the app did
  (`expected 403 for another member's table, got 200`).

## Environment (set by `h0-checks.py run`)

| variable | what |
| --- | --- |
| `H0_BASE_URL` | the app in a browser (the task stack's `FE`) |
| `H0_API_URL` | the API (the stack's `BE`; the same as `H0_BASE_URL` when one server serves both) |
| `H0_USER_EMAIL`, `H0_USER_PASSWORD` | the profile's first account that is not an admin (else the first one) |
| `H0_ADMIN_EMAIL`, `H0_ADMIN_PASSWORD` | the profile's first admin account; empty when there is none |
| `H0_ACCOUNTS` | every account of the profile as JSON (`[{"email", "password", "name", "role"}]`), for a criterion about a second person |
| `H0_WT` | the task's worktree: the build under test, for a command-line criterion |
| `H0_BROWSER` | the browser for Playwright's `executablePath` (the profile's `browser.executable`) |
| `NODE_PATH` | includes the profile's `browser.node_path`, so `require('playwright')` resolves |
| `H0_RUN_ID` | unique per run, for names of the data a check creates; no long numbers (time spelled in letters), since some apps refuse them in names |
| `H0_CHECK_OUT` | a folder of its own to write into; also its working directory |
| `H0_CHECK_TIMEOUT` | seconds before the runner kills it (default 120) |
| `H0_TASK` | the task id |

## Exit codes

| exit | result |
| --- | --- |
| 0 | pass: the criterion holds |
| 2 | error: the check could not check (a variable missing, a login refused, a setup step failed) |
| killed at the timeout | error |
| anything else | fail: the app answered, and not as the criterion says |

Exit 1 only from an explicit expectation (`expected 403 for another member's table, got
200`). Anything else that throws (a selector that never shows, a setup call refused, a
control that doesn't hold) exits 2: the check could not check. The check's `lib` wraps its
main this way, so a broken check reads as broken, never as a missing feature.

## Running them

`python3 -I "$H0/scripts/h0-checks.py" run <task> [--url $FE] [--api $BE] [--label L]`
runs every check against the running app, one at a time, and writes
`results-<label>.md` (AC → pass, fail, error or manual → the end of its output) and
`results-<label>.json`. It exits 1 when any check fails or errors. The label is the running
stage (`proof`, `self-check-r2`) unless given. When the app does not answer at the URL, no
check runs. `h0-checks.py lint <task>` checks the index, that every file parses and that no
file waits for `networkidle`. `run <task> --base` is the proof on base (below).

Who runs them: the last self-check round (a failing check is a major patch row), the proof
stage (each check passes, or `proof.md` says `AC-n unproven: <why>`), and anyone by hand.
The handover shows the newest results first.

## Prove on base

Before the first line of code (implement's first phase, on the task's stack with the
worktree still at the base), `h0-checks.py run <task> --base` runs every check and judges
it: a check of new behaviour must fail at its expectation (exit 1, the message about that
behaviour), a `holds today` one must pass. An error, a timeout, a pass where it should fail,
or a fail whose message isn't about the criterion means the check is broken: correct it as
below now, before any code can bias it. No stack: say `base proof skipped: <why>` in the
notes and go on.

## A wrong check

Any stage that finds a check broken (base proof, a self-check round, proof, feedback)
corrects it in the same run, without the user, when the fix only changes **how the check
drives the app**: selectors, waits, setup data, helpers, values copied wrongly from the
code, a control that can't hold. A broken shared helper is fixed in the library
(`$H0/templates/helpers.md`), not in the check. The fix never changes **what it expects**: every app the
old check (and the criterion) meant to refuse is still refused, every outcome it asked for
is still asked for.

1. Write the fix and run it: on base (new behaviour fails at its expectation, `holds today`
   passes) and on the head when code exists.
2. A fresh agent that wrote neither the code nor the fix gets the criterion from `task.md`,
   the old and new check and both results, and answers one question: does the new check
   expect the same as the criterion and the old check, no less? `same` or `less: <what>`.
3. `same`: write `RUN_DIR/check-repair.md` (each changed file: what was wrong, the fix,
   a `<file>: verdict: same` line, the base and head results), then `h0-task.py relock-checks <id> --why "<what
   was wrong>" --proof RUN_DIR/check-repair.md`. The handover lists every repair.
4. `less`, or a fix that needs a different expectation: undo it; that is a change of the
   criterion, a question for the user (`blocks: yes`).

A criterion the user changed (an answer to a question, a feedback decision) gets its check
rewritten to the new wording in the same run, and relocked with `--proof` naming the answer
(`questions.md#Q-n`, answered by the user): the check follows the criterion, never the code.

## Changing them by hand

The user edits the files, then `h0-task.py relock-checks <id> --why "<what changed and why>"`
records the new lock, who and why. Until a change is relocked, every stage's `end` is
refused and the task blocks.
