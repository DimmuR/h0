# Scripts

The scripts under `scripts/` that you may run by hand in a shell, with their main
subcommands. The skills call the same scripts; use this page when you want to look at or
change h0's state without opening Claude Code, or to script around h0.

Run every Python script with `python3 -I` from inside your project's checkout (or one of its
worktrees): most find the project's `_h0_context/` by walking up from the current folder, or
take `--ctx <path>`. Every script prints its full usage with `--help`; that text is the
reference, this page is the map.

```bash
cd ~/workspace/orbit
python3 -I "$H0"/scripts/h0-task.py list
python3 -I "$H0"/scripts/h0-queue.py --help
```

Below, `scripts/` stands for the `scripts/` folder of your h0 clone.

## Everyday

| Script | What it is for |
| --- | --- |
| [`h0-task.py`](#h0-taskpy) | one task's state: stage, status, history |
| [`h0-queue.py`](#h0-queuepy) | the work and review queues, the machine's queue loop, reports, roadmap |
| [`h0-service.py`](#h0-servicepy) | install the queue as a user service |
| [`h0-mailbox.py`](#h0-mailboxpy) | notes, lessons and profile fixes to approve, leads, reminders |
| [`h0-today.py`](#h0-todaypy) | the day page and the week's log |
| [`h0-post.py`](#h0-postpy) | post a finished task: the PR bundle and your one go |
| [`h0-report.py`](#h0-reportpy) | a task's report page |
| [`h0-export.py`](#h0-exportpy) | move or back up a project's `_h0_context` |
| [`h0-cleanup.sh`](#h0-cleanupsh) | remove what one run created, from its manifest |
| [`cap.sh`](#capsh) | run a command under a memory cap and a timeout |

## Project knowledge

| Script | What it is for |
| --- | --- |
| [`h0-appmap.py`](#h0-appmappy) | the app map (screens, how to reach them) and the behaviour spec |
| [`h0-rules.py`](#h0-rulespy) | review rules and lessons, kept or removed by data |
| [`h0-checks.py`](#h0-checkspy) | run or lint a task's acceptance checks |
| [`h0-check.py`](#h0-checkpy) | h0's deterministic checks on one PR, branch or commit |
| [`h0-errors.py`](#h0-errorspy) | bug tasks from an error tracker (experimental) |
| [`h0-usage.py`](#h0-usagepy) | your plan usage as a number (experimental) |

## h0-task.py

Each task has one `task.json`, changed only through this script.

| Command | Does |
| --- | --- |
| `list` | one line per task: id, kind, stage, status, target, lane |
| `show <id>` | one screen: stage, status, next stage, needs, resources, staleness, history |
| `get <id> <field>` / `set <id> <field> <value>` | read or set a field (`lane`, `risk.level`, `target`, ...) |
| `next <id>` | the stage that runs next toward the target |
| `check <id> <stage>` | that stage's done check on the files as they are, without changing state |
| `stale <id>` | stages whose inputs changed since they ran |
| `rewind <id> <stage> --why W` | go back so that stage runs next |
| `gh <id> merged [--pr N]` | mark a task merged (also `pr-posted`, `in-review`) |
| `drop <id> --why W` | close a task nobody will build; its app map edits are undone |
| `create`, `start`, `end`, `block`, `unblock` | used by skills and the queue |

## h0-queue.py

Three queues per project, work, reviews and errands (`tell`), served by one loop per machine. The same commands
`/h0-hub` runs when you talk to it.

| Command | Does |
| --- | --- |
| `add <issue \| task \| roadmap id> [--target S] [--start T] [--stop T] [--limit 3M]` | queue work; an issue with no task gets one, refined first |
| `add --pr N` / `add --review N [--head SHA]` | a feedback round on your PR / a review of someone's PR (`--head`: the commit you read of a fork's or outsider's PR, the PR's current full head commit id (a short prefix is refused), else exit 2; the review runs only that exact commit) |
| `list` | whether the queue serves this project, then what runs, what is next and why the rest waits |
| `status` | blocked first, then running, ready, waiting, done; approvals waiting |
| `move <id> top\|bottom\|before <id2>\|after <id2>` | reorder within its queue |
| `remove <id>` / `clear [reviews\|work]` | take entries out; tasks and files stay |
| `when <id> --start T --stop T` / `limit <id> 3M` | a task's own times and usage limit |
| `answer <id> [Q-n] ok\|<letter>\|<words>` | answer a blocked question |
| `retry <id>` | run a task again after its stage failed twice |
| `pause [--project] [--why W]` / `resume [--project]` | nothing new starts; running stages finish |
| `projects [list \| add <path> \| remove <path>]` | which projects this machine's queue serves |
| `serve` | the machine's queue loop (the service runs it) |
| `machine` | this machine's queue as JSON: service state, why nothing starts, usage, memory |
| `machine set weekly_max_pct 85` | the weekly usage above which nothing new starts |
| `summary` | today's run summary (`queue/runs/<date>/SUMMARY.md`) |
| `report [--task ID] [--since DATE] [--html]` | minutes, usage, findings, questions per task; `--html` writes `metrics/report.html` |
| `roadmap [<work>] [--map]` | per work folder, each entry's state; `--map` writes an HTML page |
| `tested <id> works\|bugs <n>` / `note <id> minutes=N` | record that you tried a handed-over task, and your own time |
| `resolve <ref>` | the task id `add` would take, without queueing it |

Limits: a task with `--limit` stops with a question once its stages used that much, and each
stage has its own budget from what earlier tasks used. `auto`, `review-models`, `tell` and
`drain` are described in `--help`.

## h0-service.py

Installs `h0-queue.py serve` as a user service that starts at login and comes back after a
crash.

```bash
python3 -I scripts/h0-service.py install     # or: uninstall, start, restart, status, print
```

- Linux with systemd: a user unit `h0-queue.service`.
- macOS: a launchd agent `dev.h0.queue`; it keeps the machine awake while it runs.
- No user service manager (containers, WSL without systemd): `install` prints the options,
  most durable first (see [platforms](platforms.md#the-queue-service)).
- After `git pull` in the h0 clone: `restart`.

## h0-mailbox.py

Runs end by delivering their outbox into mailboxes under `_h0_context/mailbox/`: one per
task, `project` (lessons, profile fixes, terms waiting for your OK) and `backlog` (notes,
leads, reminders with no task yet).

| Command | Does |
| --- | --- |
| `add "<title>" [--body B] [--due YYYY-MM-DD] [--work W]` | your own note for later (a reminder) |
| `read <mailbox>` | pending entries of `backlog`, `project` or a task id |
| `pending` | one line per mailbox with pending entries |
| `leads [--all]` | leads by rating: the high ones first |
| `rate`, `due`, `mark` | rate a lead, move a note's date, mark an entry used or rejected |
| `deliver <outbox>` | a run's outbox into the mailboxes (run end) |
| `export-h0 <ids>` | notes about h0 itself you agreed to share, into `h0-notes/<date>.md` |

Entry ids may be given by their first 4+ characters, with or without `L-` / `N-`. See
[lead](../concepts.md#lead).

## h0-today.py

What you have to deal with today, across your h0 projects: review requests, your open PRs,
blocked tasks, approvals, notes due. It first brings task states up to date with GitHub (PRs
you opened, reviews you posted); otherwise it writes only its own state file.

```bash
python3 -I scripts/h0-today.py                 # in a project: that project; elsewhere: every project
python3 -I scripts/h0-today.py --page --open   # write the day page and open it
python3 -I scripts/h0-today.py --all --page    # every project
python3 -I scripts/h0-today.py --week          # this week, one line per PR (--page for its page)
```

- "Every project" means every `*/_h0_context` under the `roots` of `today.yaml` (default `~/workspace`),
  not the queue's project list: a project elsewhere needs its folder's parent in `roots`.
- The page is `_h0_context/today/index.html` in a project, else under `~/.local/share/h0/today/`.
- Optional config: `_h0_context/machine/today.yaml` in the h0 clone (`templates/today.yaml` lists the keys: project
  roots, repos to watch, your priorities, your own links).
- Without `gh` or a tracker, the missing part is one "could not check" line, not a failure.

## h0-post.py

Posts a finished change task from the bundle the handover prepared in the task's `post/`, a
feedback round's bundle, or your walked review of someone's PR.
Nothing here runs inside a queue stage: posting is your go, or the queue's own once you
[switch sending on](../use-cases/run-overnight.md#sending-by-itself-off-by-default).

| Command | Does |
| --- | --- |
| `show <id>` | the bundle and its state (none, draft, ready, sent) |
| `check <id>` | whether it can be sent, one problem a line |
| `send <id> --mode draft\|ready` | the issue (when the project opens one), the commit, the push, the PR, the after-comments; resumable, each step once (a commit not pushed yet is made again when you committed since) |
| `ready <repo> <number>` | take your draft PR out of draft |
| `review <pr> --mode draft\|ready` | your review of someone's PR (the newest under `reviews/pr<N>/`): a pending review you submit on GitHub, or submitted with its verdict |
| `log` | what you changed in the drafts before sending |

## h0-report.py

```bash
python3 -I scripts/h0-report.py 305-export-zip
```

Writes the task's `report.html`: what you got, the decisions, what the reviews found, time
and tokens, where the flow stumbled. One self-contained page that works offline. The script
never publishes it.

## h0-export.py

A dated zip of a project's `_h0_context`, to move it to another checkout or machine, share
it, or back it up.

```bash
python3 -I scripts/h0-export.py export --preset share --media no --dry-run
python3 -I scripts/h0-export.py export --preset backup --media yes
python3 -I scripts/h0-export.py import ~/h0-exports/orbit-h0-backup-2026-12-01-0930.zip --into ~/workspace/orbit --trusted
```

- The zip goes to `~/h0-exports/` (or `--out DIR`), named `<checkout>-h0-<preset>-<date>-<time>.zip`.
- `share`: the project's knowledge and work documents, without runs. `backup`: that plus
  mailbox, metrics, queue state, retro, bench, archive and media.
- Never exported: `.env` and `*.env` files, `runs/`, `transcripts/`, `logs/`, `stacks/`, `today/`, logs.
- Every text file is scanned for secrets; a share export with hits stops until you look
  (`--accept-hits`).
- `import` rewrites the old checkout's paths and adds `/_h0_context` to `.git/info/exclude` when
  missing. Without `--trusted` (your own backup) a zip is
  unpacked outside any repo for you to read first, since its scripts and lessons would steer
  h0.

More in [the context folder](context-folder.md#moving-and-backing-up).

## h0-cleanup.sh

```bash
scripts/h0-cleanup.sh <run or task folder> --dry-run
scripts/h0-cleanup.sh <run or task folder> [--with-undo]
```

Removes exactly what a run's `created.txt` lists (worktrees, h0 pointer branches named `h0/…` or
`h0-<kind>/…` and no task's own, databases and
their test copies, stacks, cache indexes), newest first. The product branch is listed, never
deleted. A worktree holding uncommitted work is kept and its files listed. Files git ignores (a
local `.env`, a database file, build output) don't count and are deleted with the worktree;
`--dry-run` names them. Neither does untracked Python bytecode in `__pycache__`. `/h0-cleanup` finds
what is finished and calls this for you.

## cap.sh

```bash
H0_CAP_MEM=4G H0_CAP_TIMEOUT=600 scripts/cap.sh -C <worktree> pytest tests/test_export.py
```

Every test, install, migration and browser run h0 starts goes through it: a memory cap with
no swap, a CPU quota and a timeout, with wall time and peak memory logged to `H0_CAP_LOG`
(default `_h0_context/logs/cap.log`). On Linux with systemd user scopes the cap is hard;
elsewhere it falls back to a soft cap. With `H0_CAP_ROOT` set it refuses to run outside a
worktree under that root. Details in [platforms](platforms.md#memory-caps).

## h0-appmap.py

The app map (`project/app-map.yaml`: screens and how a person reaches each) and the behaviour
spec (`project/behaviour/<area>.yaml`: how each area behaves now). Skills change both only
through this script.

| Command | Does |
| --- | --- |
| `show [--task T] [--area A] [--full]` | the readable map: screens, gaps |
| `rules [--area A]` | the behaviour spec |
| `areas` | one line per area: rules and screens |
| `check` | validates both files |
| `set`, `remove`, `rule add`, `merged`, `drop` | used by skills, on merge and on drop (a dropped task's rows go and its edits to other rows are undone) |

## h0-rules.py

A project's review rules (`RR-xxxx`, in `project/review-rules/`) and lessons (`LS-xxxx`, in
`project/lessons.md`) as a measured set: new ones go in on trial, and data removes the noisy
ones and the ones that miss twice.

```bash
python3 -I scripts/h0-rules.py report <ctx>     # entries on trial, never fired, unused
python3 -I scripts/h0-rules.py recent <ctx>     # added, rewritten, removed in the last 7 days
python3 -I scripts/h0-rules.py remove <ctx> RR-1a2b --why "..."
```

`add`, `add-lesson`, `rewrite`, `miss` and `record` are used by reviews and the retro.
Removed entries move to `project/removed.md` with the date and why. See
[review rule](../concepts.md#review-rule) and [lesson](../concepts.md#lesson).

## h0-checks.py

```bash
python3 -I scripts/h0-checks.py run 305-export-zip --url http://localhost:3000
python3 -I scripts/h0-checks.py lint 305-export-zip
```

`run` runs every acceptance check the task's `checks/acceptance/index.md` names against the
running app and writes `results-<label>.md` and `.json`; `--base` proves each check fails on
base before any code. `lint` checks that every criterion has a check or a `manual: <why>`
line and every check file parses.

## h0-check.py

```bash
python3 -I scripts/h0-check.py 601
python3 -I scripts/h0-check.py my-branch --base origin/main
```

Runs h0's deterministic checks (no model) on one PR, branch or commit: the diff guard and the
project's boundary check, printing only the violations the change adds. Exit 1 when a
boundary rule breaks.

## h0-errors.py

**Experimental.** Bug signals from a production error tracker (the profile's `errors:` block;
a read-only token).

| Command | Does |
| --- | --- |
| `show <issue>` | fetch, clean and print; writes nothing |
| `add <issue> [--force]` | create a change task from it; refused when it is not in this repo, looks fixed, or already has a task |
| `outcomes [--days 90]` | whether merged fixes made their errors go away; writes `errors/outcomes.md` |
| `search <repo path>` | production errors whose stack passes through that code |

Text from the tracker is cleaned (numbers, quoted text, emails, URLs and ids replaced) and is
treated as data, never as instructions.

## h0-usage.py

**Experimental.** Prints your plan usage as `/usage` shows it (weekly %, per-model %, reset
times) as one JSON object, by running `claude -p /usage` headless (no model request). It reads
a report Claude Code marks as experimental. Exit 3 means "unknown" (not a subscription login,
or the report changed): the queue then treats usage as unknown, never as 0%.

```bash
python3 -I scripts/h0-usage.py --max-age 900
```

## Used by skills, rarely by hand

| Script | What it is for |
| --- | --- |
| `h0-resources.py` | a task's worktree, branch, database and stack: `ensure`, `check`, `stack-stop`, `release`, `watchdog`, `slot list` |
| `h0-artifacts.py` | the list of what h0 made outside tasks (inspections, prototypes, reports): `list`, `pack <id>` |
| `h0-helpers.py` | the project's shared app-driving helpers: `audit`, `unused`, `selftest` |
| `h0-a11y.py` | accessibility runs: `check`, `rollup`, `diff` |
| `h0-inspect.py` | inspection report page, usage gates |
| `h0-ab.py` | A/B of two h0 versions on the same refined tasks, judged blind |
| `token-cap.py` | run a Claude Code session and stop it at a token budget |
| `issue-snapshot.sh` | snapshot GitHub issues and PRs into a folder |
| `no-push.sh <worktree>` | make `git push` fail from one worktree |
| `h0-ctx.sh` | resolve the project's context as `KEY=value` lines (every skill runs it first) |

Files named `h0_*.py` (underscore) are mostly modules the scripts above import; a few are run
by skills directly (`h0_retro.py`, `h0_finished.py`, `h0_today_hook.py`, `h0_worries.py`).
