# The context folder

Everything h0 knows and does for a project lives in one folder next to the code:
`<project>/_h0_context/`. This page lists what is in it, what each part is for and which skill
or script writes it. Use it when you want to read h0's files directly, back them up, move a
project to another machine, or clean up by hand.

## What kind of folder it is

- **Plain files.** Markdown, JSON, YAML and HTML. Not a git repository, no database. You can
  read every file in an editor.
- **Kept out of git.** `/h0-init` adds one line, `/_h0_context`, to the checkout's
  `.git/info/exclude`, so git never sees the folder and nothing in your repository changes.
  The project's own `.gitignore` is not touched. Each task's worktree gets a symlink
  `_h0_context` back to it, which the same line also hides. Never `git add -f` it.
- **Per machine.** `project/profile.md` describes this machine (memory, ports, docker,
  worktree folder), so run `/h0-init` on every machine you use h0 on. To carry the rest
  across, use [h0-export.py](#moving-and-backing-up).
- **Changed through h0.** Skills and scripts write it. Task state (`task.json`), the queue
  (`queue/backlog.json`), the mailboxes, the app map and the review rules each have a script
  that owns them; edit those through the script (see [scripts](scripts.md)), not by hand.
  Markdown you write yourself (gotchas in the profile, glossary entries, notes) is fine to
  edit.

## Layout

```text
<project>/_h0_context/
├── project/                   what h0 knows about the project (h0-init, then runs and the retro)
│   ├── profile.md             commands, ports, databases, memory caps, gotchas, guards
│   ├── scripts/               worktree setup and dev stack scripts h0 calls
│   ├── lessons.md             lessons LS-xxxx, on trial until data keeps them
│   ├── review-rules/          review rules RR-xxxx, one file per topic
│   ├── removed.md             rules and lessons data removed, with why
│   ├── rules-log.jsonl        when each rule or lesson was added, used, rewritten, removed
│   ├── worries.md             what tends to go wrong here, from its history
│   ├── glossary.md            domain terms
│   ├── words.md               h0's words in your language (non-English profiles)
│   ├── workflow.yaml          how work flows here, only where it differs from h0's default
│   ├── map/                   the repo map: territory, contributors, structure, synthesis
│   ├── app-map.yaml           screens and how to reach them      ┐ only through
│   ├── behaviour/<area>.yaml  how each area behaves now           ┘ h0-appmap.py
│   ├── helpers/               shared scripts that drive the app (log in, seed data)
│   └── worth-calls.jsonl      reviewers' calls on h0 doing too much or too little
├── adr/                       your architecture decisions kept outside the repo (read, never edited)
├── work/<work>/               one ticket or one feature
│   ├── feature.md             what it is, its tracker link
│   ├── roadmap.md             a feature's tasks (T-01, T-02, ...); roadmap.html its page
│   ├── sources/               ticket snapshots
│   ├── glossary.md            the feature's own terms (optional)
│   └── tasks/<id>/            one task (below)
├── tasks/<id>/                tasks outside a work folder: queued reviews (review-<N>), research
├── mailbox/                   <task>.jsonl, project.jsonl, backlog.jsonl
├── reviews/pr<N>/             reviews of other people's PRs (r2/, r3/ for later rounds)
├── queue/                     backlog.json, stages.json, runs/<date>/, paused.json
├── metrics/                   stage-runs.jsonl, report.html
├── today/                     the day page (index.html), one file per day, week pages
├── notes/                     lead-<id>.md: what was checked when you asked about a lead
├── prototypes/<date>-<slug>/  prototypes made from a description
├── inspections/<slug>-<date>/ launch inspections
├── a11y/                      accessibility scope and runs
├── media/<pr-or-change>/      videos and screenshots made outside a task
├── bench/reviews/             the review benchmark (experimental)
├── retro/                     one file per retro, last.json
├── h0-notes/                  notes about h0 itself you agreed to share
├── errors/                    outcomes.md: did merged fixes make their errors go away
├── archive/                   finished work folders, moved on the owner's word
├── artifacts.jsonl            the list of what h0 made outside tasks
├── roadmap.html               every feature's roadmap on one page
├── logs/                      cap.log, ticket snapshots during refine, watchdog log
├── stacks/<name>/             dev stack state and logs
├── tools/                     tools h0 installs for this project outside the repo
└── transcripts/               the queue's stage transcripts, kept after Claude Code drops them
```

Folders appear when something first writes them; a new project has only a few.

## project/

| Entry | What it is for | Written by |
| --- | --- | --- |
| `profile.md` | a fenced YAML block (commands, paths, base branch, worktree root, database names and the ones never to touch, stack script, test accounts, browser, memory caps, language, platform) plus prose: project rules, test gotchas, a detection record | `/h0-init`; fixes runs propose wait for your OK in `/h0-hub` |
| `scripts/` | `worktree-setup` (env, database, dependencies for a new worktree) and `stack` (a dev stack on spare ports) | `/h0-init` |
| `lessons.md` | rules learned from past runs, id `LS-xxxx`; a new one is on trial and removed if no stage uses it | run outboxes at delivery, `/h0-retro`, `h0-rules.py` |
| `review-rules/` | how this project's maintainers review, one `## RR-xxxx` section per rule with its trigger | `h0-rules.py` (from `/h0-calibrate`, `/h0-feedback`, team answers in `/h0-retro reviewers`) |
| `removed.md`, `rules-log.jsonl` | rules and lessons data removed, and every event | `h0-rules.py` |
| `worries.md` | what can go wrong here, where, how hard to undo; every plan's pre-mortem starts from it | `/h0-init` (with your OK), `/h0-retro` |
| `glossary.md` | domain terms the criteria and questions use | `/h0-refine`, `/h0-plan` |
| `words.md` | the table of h0's words translated into the profile's language | `/h0-init` |
| `workflow.yaml` | only where the project differs from h0's default (for example no pull requests, review bots it trusts) | `/h0-init` |
| `map/` | `territory.md`, `contributors.md`, `structure.md`, `synthesis.md`: a prior for where things live | `/h0-init map`; the queue refreshes the git-only parts daily |
| `app-map.yaml`, `behaviour/` | screens and how to reach them; how each area behaves now, from merged tasks' criteria | `h0-appmap.py` only (plan, reviews, merge) |
| `helpers/` | `README.md` (index), `app.mjs`, `selftest.mjs`: one library for logging in and seeding | UI passes and checks add to it; `h0-helpers.py` audits it |
| `worth-calls.jsonl` | how often reviewers found h0 doing too much or too little | `/h0-feedback`; read by `/h0-retro` |

## work/ and tasks/

A **work folder** is one ticket (single) or one feature cut into tasks. `/h0-refine` creates
it; `/h0-hub wrap up` closes it, and `h0-queue.py roadmap <work> --archive` moves it to
`archive/` on your word.

A **task folder** (`work/<work>/tasks/<id>/`) holds one change. Which files exist depends on
the stages it ran:

| File or folder | What it is | Written by |
| --- | --- | --- |
| `task.json` | stage, status, target, lane, resources, history | `h0-task.py` only |
| `task.md` | outcome, `AC-n` criteria, out of scope, approach constraints, sources, screens | `/h0-refine` |
| `checks/acceptance/` | `index.md` and one check per criterion, locked when refine ends; `results-<label>.*` after each run | `/h0-refine`, `h0-checks.py` |
| `questions.md`, `decisions.md`, `decisions.jsonl` | questions asked (and whether they block), decisions with who made them, your answers | every stage that asks or decides |
| `research.md` | facts that limit the design, with `path:line` | `/h0-research` |
| `design/` | the chosen prototype: `design.md` and screenshots | `/h0-prototype` |
| `plan.md`, `plan-brief.md`, `plan-review.md` | full lane only | `/h0-plan`, `/h0-plan-review` |
| `phase-notes.md`, `proof/`, `proof.md` | build notes; screenshots and videos per visible criterion | `/h0-implement` |
| `self-check/r<N>/` | each review round: `report.md`, `pr-comments.md`, `facts.md`, `fixes.md`; the last round adds screens, and on the full lane `dupes.md` and `test-audit.md` | `/h0-review` |
| `ledger.md`, `ac-matrix.md`, `follow-ups.md` | what reviews found and fixed, criterion by criterion, what is left for later | `/h0-review` |
| `handover.md`, `post/`, `report.html` | what is left before review; the PR bundle; how the work went | `/h0-handover`, `h0-report.py` |
| `feedback/<id>-fb<N>/` | one task per round of review feedback on the PR | `/h0-feedback` |
| `restack/<id>-rs<N>/` | a stacked task brought up to date after its parent moved | created when a stage starts and finds the parent moved; run by `/h0-build` or the queue |
| `notes.jsonl` | your own minutes and bugs found after the build | `h0-queue.py note`, `tested` |
| `created.txt` | the task's worktree, branch, database and stack, for cleanup | `h0-resources.py` |
| `runs/<run>/` | one folder per stage run: `result.json`, `outbox/`, prompts, logs, its own `created.txt` | the stage, the queue |

The code itself is never in the task folder: it is on the task's branch `h0/<id>`, in the
worktree `<worktrees.root>/h0-<id>`.

`tasks/<id>/` at the top level holds tasks that belong to no work folder: a queued review of
someone's PR (`review-<N>`) and research or investigate tasks created without one.

## The rest

| Entry | What it is for | Written by |
| --- | --- | --- |
| `adr/` | architecture decisions you keep outside the repository; reviews check code against them | you; h0 reads, never edits |
| `mailbox/` | run outboxes, delivered: one file per task, `project.jsonl` (lessons, profile fixes, terms to approve), `backlog.jsonl` (reminders, leads, notes about h0). Append-only | `h0-mailbox.py` |
| `reviews/pr<N>/` | `report.md`, `pr-comments.md`, media and evidence of a review of someone's PR | `/h0-review`, `/h0-disbelieve`, `/h0-project-review` |
| `queue/` | `backlog.json` (what is queued, in order), `stages.json` (optional project settings: slots, models, `auto_github` and `auto_push`; the auto round cap is `caps.auto_rounds` in `workflow.yaml`), `runs/<date>/` (`queue.log`, `SUMMARY.md`), `paused.json`, `writes.log` | `h0-queue.py` |
| `metrics/` | `stage-runs.jsonl` (minutes and usage per stage run), `report.html` | the queue, `h0-queue.py report --html` |
| `today/` | `index.html` (the day page), `<date>.json`, `week-<monday>.html` | `h0-today.py --page` |
| `notes/` | `lead-<id>.md` after you ask the hub to check a lead | `/h0-hub` |
| `prototypes/`, `inspections/`, `a11y/`, `media/` | outputs of those skills, outside any task | `/h0-prototype`, `/h0-inspect`, `/h0-a11y`, `/h0-video` |
| `bench/reviews/` | cases, runs and reports of the review benchmark | `/h0-calibrate` (experimental) |
| `retro/` | `<date>.md` per retro, `last.json` | `/h0-retro` |
| `h0-notes/` | notes about h0 itself, exported for whoever maintains h0; nothing is sent | `h0-mailbox.py export-h0` |
| `errors/` | `outcomes.md` | `h0-errors.py outcomes` |
| `artifacts.jsonl` | the list of reports, prototypes and pages made outside tasks | `h0-artifacts.py` |
| `logs/` | `cap.log`, ticket snapshots while refine runs, the watchdog's log | `cap.sh`, `/h0-refine`, the watchdog |
| `stacks/<name>/` | a dev stack's state and logs while it runs | the project's stack script |
| `tools/` | tools installed for this project outside the repo (for example axe-core) | `/h0-a11y`, `/h0-init` |
| `transcripts/` | the queue's stage transcripts, kept after Claude Code deletes old sessions | the queue |

## Outside the folder

Settings for the whole machine live with h0's own notes, in the h0 clone's `_h0_context/machine/`
(the clone's `.gitignore` keeps `_h0_context/` out of git). A few other paths belong to no project:

| Path | What |
| --- | --- |
| `<h0 clone>/_h0_context/machine/queue.json` | the projects this machine's queue serves, the weekly usage threshold, memory per dev stack (`h0-queue.py projects`, `machine set`) |
| `<h0 clone>/_h0_context/machine/today.yaml` | optional day page settings (`templates/today.yaml` lists the keys) |
| `<h0 clone>/_h0_context/machine/user-writing-examples.md` | the lines h0 wrote that you rated in a retro, which h0 reads as examples of how to write for you; created by the first rating (`templates/user-writing-examples.md` shows the format; always in the clone, `H0_MACHINE_DIR` does not move it) |
| `~/.local/state/h0/` | the queue's heartbeat, pause and log; the day page's state (live state, not settings) |
| `<worktrees.root>/` | the task and review worktrees, next to your checkout, on the folder the profile names |

`H0_MACHINE_DIR` moves the machine settings, `XDG_STATE_HOME` the live state.

## Moving and backing up

`h0-export.py` packs a project's `_h0_context` into a dated zip and unpacks one into another
checkout.

```bash
python3 -I scripts/h0-export.py export --preset backup --media yes --dry-run
python3 -I scripts/h0-export.py export --preset backup --media yes
python3 -I scripts/h0-export.py import ~/h0-exports/<zip> --into ~/workspace/orbit --trusted
```

- **`share`**: what someone else can use: `project/`, `adr/`, `work/`, `reviews/`,
  `inspections/`, `a11y/`, `prototypes/`, `artifacts.jsonl`, without runs.
- **`backup`**: `share` plus what only you need back: notes, mailbox, metrics, queue state,
  retro, bench, errors, archive and media.
- **Never exported:** `.env` and `*.env` files, `runs/`, `transcripts/`, `logs/`, `stacks/`, `tools/`,
  `today/`, `*.log`, symlinks. A top-level folder neither preset names is listed as left out.
- **Names:** a name an import would refuse (a backslash, a decomposed accent, two names that
  differ only by case) stops the export and is named, to rename first.
- **Media** (screenshots, videos) is a choice per export: `--media yes|no`.
- **Secrets:** every text file is scanned; a share export with hits stops until you look
  (`--accept-hits`), a backup only lists them.
- **Import** rewrites the old checkout's absolute paths to the new one, adds `/_h0_context`
  to the checkout's `.git/info/exclude` when missing, and refuses a non-empty target unless `--merge`. Without `--trusted` it unpacks into
  `~/h0-exports/staged/` instead, outside any repo: an imported profile, lessons and scripts
  would steer h0, so read them first.

After importing on a new machine, run `/h0-init update`: the profile describes the machine it
was made on.
