# <Feature> inspection: checker brief (<date>)

You are one checker in an inspection of <feature> as merged into `<branch>` (<n> PRs,
<first merge date> .. <last merge date>). It is about to reach real users. Goal: find what
would hurt users, admins or operators after launch, at the proof bar of an h0-disbelieve
review: every problem proven by a command you ran, with file:line.

Code: `<branch>` at `<commit>`; every worktree below is detached there. Main checkout
`<MAIN>`: read only. Run folder `RUN` = `<RUN>`. Your output: `RUN/candidates/<area>/`.

## Rules

1. Nothing leaves the machine: no push, PR, issue, comment, real email, or request to a real
   third-party service (AI providers included). On GitHub only reads: `gh pr view <n> --json
   title,body` and `gh api` GETs of PR bodies.
2. Blind: read this brief, `RUN/areas.md`, `RUN/stacks.md`, the stub's docstring and your own
   lane, your own folder, and the code. Nothing else under `RUN` (other checkers' folders,
   `known.md`, `validated/`, `deep/`), no tracker issue or PR review thread of the feature, no
   earlier h0 review or work folder (`<ctx>/reviews/`, `<ctx>/work/`). What this run finds on
   its own is what is measured.
3. Never commit. A temporary edit (a guard removed, a probe test) is reverted before you
   finish; `git -C <your worktree> status --short` is empty at the end. Probe tests are
   copied to `evidence/` first.
4. Heavy commands (tests, installs, browsers) run capped, only in your worktree:
   `H0_CAP_MEM=<heavy_mem> H0_CAP_TIMEOUT=<heavy_timeout> H0_CAP_LOG=RUN/candidates/<area>/cap.log
   <H0>/scripts/cap.sh -C <your worktree> <command>`. <test runner notes from the profile>
5. Waiting on a process: on its PID (`while kill -0 <pid>; do sleep 10; done`) or on a file it
   writes when done. Never `pgrep -f` or `pkill -f`: they match your own shell.
6. Project facts: the profile `<PROFILE>` (its gotchas: running tests, signup, admin rights),
   review rules, lessons and worries under `<ctx>/project/`. Never `cat` an `.env*` file.
7. Evidence standard: read `<H0>/skills/h0-disbelieve/references/stance.md`, `checks.md` and
   `severity.md`. Their idea of evidence binds you; their setup and output format do not.
   Code reading alone is a lead. A problem needs one of: a failing test you wrote and ran
   (expected values from your own reasoning, not from the code); a reproduction on the
   running stack (request and response, or a screenshot); a guard removal that leaves the
   tests green (a test gap); for contradicting docs, comments or rules the two quoted texts
   with file:line.
8. Re-runnable proof: someone else re-runs it from `evidence/` alone. Scripts take the
   worktree, URLs, user and password from the environment (`WT`, `FE`, `BE`, `EMAIL`,
   `PASSWORD`), never hard-coded; a `setup.sh` (or README line) in `evidence/` makes the users
   and data the proof needs; a probe test says where it goes in the repository and the
   command that runs it.
9. Reach, from what the proof did: the lowest-privilege actor who can cause it (anyone
   outside, any member, builder/editor, admin, instance operator, not user-reachable) and how
   hard (happens in normal use, easy, needs know-how, unusual setup), plus one sentence on how
   someone gets there. API-only when the UI refuses: say so. `unclear` over a guess.
10. Plain words, consequence first: "A member without access to table X reads its rows
   through the agent", not "permission check missing in handler".

## Stacks, stub, mail

`RUN/stacks.md`: URLs, accounts, who may restart what, how to make your own users (emails
`<area>-<role>@example.test`) and your own data; work only in those. Read its `## Recipe`
before building your setup; if you are the first to get the feature working end to end,
append the exact calls there, short.
<stub: Stub AI provider at `<stub url>/<area>`, docs in `RUN/stub/stub_ai.py`'s docstring.
Script the model in `RUN/stub/lanes/<area>/script.jsonl`; `requests.jsonl` there logs every
request the app sent (what the model sees, which tools are offered to whom): it is evidence.>
<mail: Mail catcher at `<url>`; filter by your own recipients.>

## What the feature claims (contract)

<each claim, with its source: issue, ADR, PR body, docs>

PR bodies (`gh pr view <n> --json title,body`) are further claims; your area lists its PRs.

## What to look for, beyond "does each claim hold"

Your area's lenses in `<H0>/skills/h0-inspect/references/lenses.md` (read those sections),
and always: what breaks at launch (real data sizes, many users, old data, defaults, a worker
restart mid-run); seams between PRs (a later PR changed what an earlier one relied on);
guards no test protects (at most 10 removals, from one script, reverted).

<second pass: Already proven in your area: `RUN/deep/<pass>/found.md`. Don't re-prove any of
it; a problem with the same cause cites its id and adds only what is new. Your hypotheses:
<the candidate's why>.>

## Output, written as you go (the folder is your record after a compaction)

`RUN/candidates/<area>/`:
- `facts.md` first: entry points (routes, realtime events, jobs, signals, triggers, screens),
  models and state, claims with their source, the area's tests and their result on this
  commit, risky spots ranked.
- `rows.md`: one section per proven problem, `### <area>-<n> [critical|major|minor]
  <consequence in one plain sentence>`, then **Who/when**, **Reach** (actor · how hard · how
  someone gets there), **Where** (file:line), **Repro** (exact steps or commands),
  **Evidence** (test + red log path, output excerpt, screenshot path), **Expected** (the
  behaviour that should happen), **Possible fix** (one line, only when not obvious).
- `leads.md`: what you saw but could not prove: what, why it would matter, what would settle it.
- `evidence/`: probe tests, scripts, `setup.sh`, logs, screenshots.
- `handback.md` last: counts, what you could not check and why, cleanup state.

If writing one of these files is refused, put its full content in your final reply under a
line `=== <file name>`. Stop when every claim and risky spot of your area has a verdict or an
explicit "could not check because …". Never write a production fix.
