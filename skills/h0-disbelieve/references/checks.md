# Checks

## By shape

- **Bug fix.** Reproduce from the issue alone before reading the author's
  explanation; capture the actual failing statement, value or request; trace
  it back to where the value was decided, not where it blew up. A fix at the
  crash site when the value was decided elsewhere is a finding. Run every
  factual sentence the fix rests on as a literal probe; a false premise is a
  finding and everything built on it is suspect.
- **Feature or behaviour change.** No crash to chase; the oracle is the
  stated behaviour. Exercise each stated behaviour through its real entry
  point (handler, task, API, consumer), not the PR's test functions, and
  record actual versus stated. A guard the change adds on a risk path (access and tenant checks, deletion, overwrite or
  loss of stored data, limits, locks and commit order, the job state a user sees) that no
  test seems to cover is a suspect: remove it, rerun the change's targeted tests, restore.
  Python guards all run at once with `$H0/scripts/guard_runs.py` (each in its own test
  process, removed in memory, the worktree untouched; `--help` for the guards.json shape),
  with the profile's `test_targeted` as `--cmd`, `guard_env` as `--env` and your database as
  `--db`; its results table
  goes in report.md. `unclear` because a test runs the guarded module in a Python subprocess
  (the removal is in memory only): remove that guard by hand in a copy before calling it untested.
  Other languages: one at a time.
  Only guards you named as suspects, no quota (`mutants=` caps it when a caller gives it);
  re-review: only lines changed since the last review. For every error path: what persists afterwards, what should
  have, and who is told; persisted-and-silent is a finding.
- **UI and wire claims.** Store and component logic: the profile's `test_frontend`, if any. Anything
  observable only as what the frontend sends or what the user sees: don't
  reason about it from the code. Write it to `<out>/ui-checks.md`
  — one entry per claim: the claim, the steps a person would take, what to
  capture (request payload or screen), what base did if known, what you
  suspect — plus a draft Playwright spec under `<out>/e2e/`
  using the page objects in the profile's `paths.e2e` folder, if any. List them under "not tested".
  End the file with a "Surfaces" list: every control, menu, modal, form and
  page the diff adds or changes, how a user reaches it, and the design frame
  it should match if one is linked — the second pass runs keyboard, design
  and actor/state checks on each. Mark each page (own route) and each
  navigation change (menu, layout, start screen), and name the existing page
  of the same kind it should look like (its sibling): the second pass checks
  those against the app as a whole. A second pass (`/h0-disbelieve-ui <id> out=<out>`)
  runs all of it against a stack it starts from the review worktree.
- **Re-review** (the PR has prior review comments). Each unresolved comment
  is a claim "addressed". Verify it by running; report addressed / partially
  / not, keyed by comment. Then review the new diff as above.

## Reachability gate

A surviving mutant is a question until you can make it matter:

- **Reachable**: name who (actor), through what (endpoint, task, UI action)
  and with what input or state, and show the path: a `file:line → file:line`
  chain, or a probe through the real entry point that reaches the line.
  Then run the touched apps' tests; still green → a finding (severity per `severity.md`) with a
  test that goes red.
- **Unreachable**: a dead branch, a check behind another guard, a state the
  code cannot produce, an equivalent mutant. One line under "Unreachable
  survivors" in `report.md`: `unreachable: <id> <file:line> — <why>`. No
  test, no finding, no PR comment. Dead code is called
  dead in that line, and that is all.
- **Not sure**: count it unreachable and say what would settle it. No
  trigger named means no trigger found.

The same gate holds for every finding, not only mutants. A probe that builds its state
through an internal step (a lower-level call the real entry point wraps, a direct model or
table write) proves only that state; a real user or caller may never reach it (the entry
point may clean up first). Before a finding is major or above, reach the same state through
the entry point the actor uses (API, public handler, task), or show the `file:line` path that
produces it. Repro steps written as user steps are steps you ran that way.

## Always

- Look for the mechanism this codebase already uses for this shape of
  problem, in other layers and other types; a second implementation of an
  existing rule is a finding.
- Sibling footprint. When the change adds a new kind of an existing thing (a type in a
  registry, a subclass, a job, an endpoint family, a component next to similar ones), pick
  its closest sibling and find the commit that introduced it (`git log --diff-filter=A
  --format=%h -- <sibling file>`, `git log -S <sibling name> --reverse`). `git show --stat`
  of that commit, plus every place the sibling's name appears, is a checklist: each hook,
  registration, serializer, export/import path, permission, frontend piece or test the
  sibling has and the change lacks is a suspect. Say which sibling you used.
- If it touches rollout or compatibility: run the old code against the new
  artifact and the new code against an old one.
- If it touches an API, permissions, serializers or anything tenant-scoped:
  call every touched entry point as a second user against the first user's
  objects, and say what came back.
- If it adds queries, loops over rows, or a migration: query count at N=1
  and N=100, the plan for any new SQL on a sized table, the lock a migration
  takes.
- If its work grows with rows (a bulk update, a toggle that flips every
  pending X, an export, a migration's data step): show what it costs at the
  profile's `scale.tables` size for that table, else 100k (say so). Seed with
  bulk SQL or the ORM's bulk insert, never through the API, never more than
  `scale.seed_max` rows. A run that exceeds `scale.request_timeout` inside a
  request is the evidence; label an extrapolated number with the largest size
  measured.
- Repeat, overlap, interrupt. For each entry point the diff changes that writes state and
  runs as a job or task, holds a lock, or spans more than one transaction or request: run
  it twice in a row; start it again (or let a user edit the same rows) while the first is
  in progress; stop it at each commit boundary (kill the worker, raise after the first
  write). For each, record what persists, what the next run does with it, and who is told.
  Leftover or lost state nobody is told about is a finding.
- Walk the neighbours.
  For each piece of state the change writes or newly reads (a field, an
  assign, a setting, a status), grep every other place that reads or writes
  it, and every entry point that reaches it: other buttons, tabs, routes,
  events, jobs, the way back. Drive each one the change's own tests don't
  through its real entry point, in a state the code can reach today, and
  record actual versus what the change promises. A path the change forgot
  is a behaviour finding, not a test gap. Write the walk to report.md as a
  short "Paths tried" table (entry point → result).
- Check the change's own claims, as a table in report.md ("Claims":
  claim | where | check | result):
  1. List them: comments and docstrings the diff adds or touches, the PR
     body, commit messages, DECISIONS / ADR / docs entries, known limits.
     Keep the ones a check can settle ("only X calls Y", "every handler
     checks Z", "nothing else writes F", "never", "always", numbers).
  2. Structural claims: `ast-grep run -p '<pattern>' -l <lang> <paths>`
     (when `ast-grep` or `sg` is installed; else grep), over the whole repo,
     base-branch code included. Numbers, geometry, query counts: a probe.
  3. Every zero ast-grep returns is confirmed with a plain `grep -rn` of
     the name: a pattern that misses on syntax proves nothing.
  4. A false claim is a finding at the severity of what it hides (a wrong
     "nothing else writes F" hides a writer: that writer's behaviour).
- Ask for a missing test only when
  `$H0/skills/h0-build/references/tests.md` says it earns one.
