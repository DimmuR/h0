# Getting started

This page takes you from a fresh clone to your first change built and reviewed by h0: install,
set up one project, then refine and build one small task. Read it once before the use-case pages;
they assume you have done these steps.

h0 never pushes, opens a PR or posts a comment unless you switch that on for a project (off by
default, see [sending by itself](use-cases/run-overnight.md#sending-by-itself-off-by-default)). It drafts them; you post.

## 1. Requirements

- [Claude Code](https://docs.claude.com/en/docs/claude-code), logged in.
- `git`, and Python 3.11+ with `pyyaml` installed for the system `python3`: `sudo apt install
  python3-yaml` (Debian, Ubuntu), `sudo dnf install python3-pyyaml` (Fedora), `brew install pyyaml`
  (macOS) or `python3 -m pip install pyyaml`. Not `pip install --user`: h0 runs every script as
  `python3 -I`, which skips user packages. Without it a script says how to install it and stops.
- For a project on GitHub: `gh`, logged in (`gh auth login`). Refine reads the issue through it.
- For an app with a UI or a dev stack: `docker`, `ffmpeg`, Node.js (for `npx playwright`), and
  Chrome or Chromium.

Linux is the tested platform; Linux without systemd works with limits. h0 is built with macOS in
mind, but not tested. See
[reference/platforms.md](reference/platforms.md).

h0 runs several Claude Code sessions per task (reviewers in parallel, a fix round), so it uses far
more than one plain session. It is built for a Claude subscription.

## 2. Install

```bash
git clone https://github.com/DimmuR/h0.git
H0="$PWD/h0"
mkdir -p ~/.claude/skills
for d in "$H0"/skills/h0-*; do ln -sfn "$d" ~/.claude/skills/; done
```

The skills find `scripts/` and `templates/` through the symlink, so the clone can live anywhere.
These docs write `$H0` for that folder; in a new terminal set it again (`H0=/path/to/h0`).
To update later: `git pull` in the clone, then run the `for` line again, so a skill added since you
installed gets its link too.

Optional: the queue, which runs work unattended (overnight, while you do something else). Install
it once per machine as a user service:

```bash
python3 -I "$H0"/scripts/h0-service.py install
python3 -I "$H0"/scripts/h0-service.py status
```

On Linux with systemd it becomes the user unit `h0-queue.service`; on macOS a launchd agent.
Without systemd, `install` lists the other ways to keep it running (tmux, a terminal that stays
open). After a `git pull`, restart it:
`python3 -I "$H0"/scripts/h0-service.py restart`. You can skip
the queue for now: everything on this page runs in your Claude Code session.

### Remove h0

1. In each project: `/h0-cleanup` removes what finished work holds (worktrees, branches, databases,
   stacks). Then `git worktree list` shows what is left (unfinished tasks): remove those worktrees
   with `git worktree remove <path>` once nothing in them is needed. Task branches stay; delete
   them yourself.
2. Still in each project: delete `_h0_context/` (every task, decision and review is in it), the
   `/_h0_context` line in `.git/info/exclude`, and, if nothing else uses it,
   `git config --unset extensions.worktreeConfig`.
3. On the machine: `python3 -I "$H0"/scripts/h0-service.py uninstall`, then
   delete `~/.local/state/h0` and `~/.cache/h0`.
4. The skill links and the clone:
   `for d in "$H0"/skills/h0-*; do rm -f ~/.claude/skills/"${d##*/}"; done`, then
   delete the clone.

## 3. Set up a project: `/h0-init`

Open Claude Code in your project's main checkout and run:

```text
/h0-init
```

What it does, in order:

1. **Detects** the stack and the machine from what is on disk: languages, package managers, the
   task runner, the commands to install, test (the whole suite and one file), lint, format and
   migrate, compose services and ports, env keys, CI config, the repo's agent docs (`AGENTS.md`,
   `CLAUDE.md`, ...), the tracker from `git remote`, and the tools on this machine (gh, docker,
   memory, Chrome, ffmpeg). It shows one table: what it found, where, and what it could not find.
2. **Asks** only what detection could not settle, in one numbered round with a recommendation for
   each (reply `ok` to take them all, or `1 A, 3 B`). Typical questions: the base branch for new
   work; where task worktrees go (it proposes `<project>-worktrees` next to the checkout); a
   database per worktree and which databases it must never touch; a dev stack per run on spare
   ports; memory caps and parallel runs; test accounts; the language you want to read h0 in;
   whether a PR is one squashed commit or the commits as they are.
3. **Writes** the profile and the scripts h0 needs, then, with your OK, **checks** every command
   once in a scratch worktree (it installs dependencies there, so it can take a while). A command
   that fails changes the profile or becomes a question; it never writes a command it saw fail
   without saying so.
4. Builds the repo map and proposes the project's **worries** (what tends to go wrong here, from
   its history), which you confirm or edit.
5. Adds the project to this machine's queue.

What you get, all inside `<project>/_h0_context/`:

```text
_h0_context/
├── project/
│   ├── profile.md        # commands, ports, databases, caps, gotchas (YAML block + prose)
│   ├── lessons.md        # starts empty; runs add lessons later
│   ├── worries.md        # what can go wrong here
│   ├── map/              # repo map: territory, contributors, structure, synthesis
│   ├── scripts/          # worktree-setup, stack (only when the project needs them)
│   ├── workflow.yaml     # only when your flow differs from h0's default
│   └── words.md          # only when you read h0 in a language other than English
├── work/  queue/  reviews/  adr/  archive/  logs/
```

h0-init adds one line, `/_h0_context`, to `.git/info/exclude`, so git never sees the folder. The
first task or review worktree also sets `extensions.worktreeConfig=true` in the repository's
`.git/config`: it lets h0 turn push off in its own worktrees without touching your checkout. Git
2.20 and later understand it; a much older git tool may refuse the repository. h0 never edits your
project's files and never runs tests or installs in your main checkout.

Because git ignores the folder, `git clean -x` (and `-X`) deletes it, with every task, decision and
review in it. Keep it with `git clean -fdx -e _h0_context`, or leave out `-x`.

**Run it on every machine** you use h0 on: the profile describes this machine (memory, ports,
tools). Run it again later to refresh: it compares with what it found last time, shows what
changed, and changes the profile only with your OK, keeping what you wrote by hand.

More on the folder: [reference/context-folder.md](reference/context-folder.md).

## 4. A first task, end to end

The example below uses a made-up project, `tally` (a small Python CLI), and a made-up issue:

> **#57** `tally export --format csv` breaks rows whose note contains a comma.

Pick something this small for your first run: one bug or one small change, a few files at most.

### 4.1 Refine: agree what "done" means

```text
/h0-refine 57
```

Refine is a conversation. It reads, proposes, and asks; you decide. It never writes to the tracker.

1. It snapshots the issue (through `gh`) and lists the linked tickets, and asks which to keep as
   sources.
2. It reads the project's glossary (or starts one) so questions use one meaning per word.
3. It asks in rounds until nothing open would change what gets built. Facts come from the issue or
   the code, never from you; you decide behaviour, scope and approach. Each question has the same
   shape:

   ```text
   **2. What a note with a line break looks like in the CSV**
   Spreadsheet apps open the file either way; the difference is whether the note stays one cell.
   - **A** (recommended) quote the note, keep the line break inside the quotes → one row per
     entry, as the CSV standard says; small: one function, its tests
   - **B** replace line breaks with a space → simpler, but the exported note differs from the saved one
   Recommended: A, because the export module already quotes the title field the same way.
   Technical side: say `tech 2`.
   ```

   (Example only. The real format is in `templates/question-format.md`: options say what they lead
   to and their size, never a time estimate.) Answer in one line: `1 A, 2 ok` or `ok` for the
   whole round. Now and then a question comes with no recommendation shown, to keep the agreement
   honest; `blind` makes every question that way.
4. It settles the shape (a single task here), the kind (`bug`: it is reproduced first), the ids,
   and the approach decisions that would be costly to redo.
5. It writes a runnable **acceptance check** for every criterion a machine can check, and shows
   one plain line per criterion saying how ("AC-1: an entry whose note has a comma exports as one
   row with the note intact"). For a CLI that is a call of the app's own command; for a web app,
   curl calls or a Playwright script against the running app. A criterion is checked by hand
   only when no script can check it.

What gets written, under `_h0_context/work/57-csv-export-quotes-commas/` (single shape: the work
folder and the task share the change id):

```text
work/57-csv-export-quotes-commas/
├── feature.md                       # issue, change id, status
├── sources/issue-57.md              # the issue snapshot
└── tasks/57-csv-export-quotes-commas/
    ├── task.json                    # stage, status, history (owned by h0-task.py)
    ├── task.md                      # outcome, AC-1..n, out of scope, ## Approach constraints, ## Sources
    ├── decisions.md, decisions.jsonl  # your answers
    └── checks/acceptance/           # index.md + ac-<n>.<ext>, locked when refine ends
```

When refine ends, the checks are **locked**: a later stage may fix how a check drives the app, but
never what it expects. A check that would have to expect less becomes a question for you.

Refine ends with the next command: `/h0-hub add <task>` (the queue builds it unattended) or
`/h0-build <task>` (build it with you now). For a first run, build it with you.

### 4.2 Build: one session, review loop, handover

```text
/h0-build 57
```

`/h0-build` runs the task's next stages up to its target, recording each one in `task.json`. Before
each stage after the first it says in one line what happened and what runs next; you can stop
there or hand the rest to the queue. The default (lean) ladder is:

| stage | what happens |
| --- | --- |
| `refine` | done already (it runs here first if you skipped 4.1) |
| `implement:p1` | the whole change in one session, as a subagent: tests that fail without the change, the code, one commit `<type>(<id>): <title>`. A change you can see in the app is run on the task's stack and recorded (screenshots, a short video) into `proof/` |
| `self-check:r1` | `/h0-review` on the task: a blind adversarial reviewer and a project-rules reviewer in parallel (plus a browser pass when the UI changed), one merged report, the fixes in one commit `fix(<id>): Round 1 review fixes`. Another round only when the previous one fixed something major; the locked acceptance checks run on the final head |
| `handover` | `handover.md`: what is left before review, the biggest risks, a manual test script; then the post bundle and the report page |

Where it works: in the task's own **worktree** (`<worktrees root>/h0-<id>`) on branch `h0/<id>`,
with its own database when the project has one. Your main checkout is not touched. Every test and
stack run is memory-capped.

Where it stops and asks you:

- a self-check row that needs a decision (one round of questions before the fixer starts);
- the handover draft (one question: what to change);
- a stage that fails twice in a row, or a question only you can answer: the task is blocked and
  `/h0-build` stops, saying why.

`/h0-build 57 until=implement:p1` stops after the build. Saying "plan it first" or "full lane"
gives the task the full ladder instead (plan, plan-check, one implement stage per plan phase,
proof, pr-draft); see [concepts.md#stage](concepts.md#stage).

### 4.3 Read what it handed over

The task folder now holds:

- **`handover.md`**: start here. "In plain words" says what was broken, how it is fixed, why this
  fix and not another, and what the proof shows. Then "What's left before review" (in the order
  you do it, with the commands), "Biggest risks" (each with its evidence: a test, a probe or a
  `path:line`), "Manual test script" (only what no machine could check), "Known limitations" and a
  short tour of the code.
- **`report.html`**: a local page on how the work went: what you got, the decisions, what the
  reviews found, time and tokens, where the flow stumbled. It stays local; it is published as a
  private claude.ai page only when you ask.
- `self-check/r<N>/report.md` (the review), `checks/acceptance/results-*.md` (the checks against
  the built code), `proof.md` and `proof/` when there is something to see.

Ask `/h0-hub what's left on 57?` any time to get the path and the open items.

### 4.4 Post it yourself

h0 prepared the post bundle in `post/` (issue text, PR text, labels). Nothing has left your
machine. Look at the diff (`git diff` on branch `h0/<id>`) and the proof, then post with one go:

```bash
python3 -I "$H0"/scripts/h0-post.py send <task id> --mode draft   # or --mode ready
```

`send` opens the issue when the project wants one, pushes the branch (squashed or not, as the
profile says), and opens the PR. Or open the PR by hand from the branch. When it merges, tell the
hub (`/h0-hub 57 merged`): it confirms the merge on GitHub (never on your word alone), closes
the task, and frees its worktree and database (the branch stays).

## Where next

- [Fix a bug](use-cases/fix-a-bug.md) and [build a feature](use-cases/build-a-feature.md)
- [Run work overnight](use-cases/run-overnight.md) with the queue
- [Review someone's PR](use-cases/review-a-pr.md)
- [Answer review feedback](use-cases/answer-review-feedback.md) on your PR
- [Your day in the hub](use-cases/daily-hub.md)
- [Learn from runs](use-cases/learn-from-runs.md): lessons, review rules, the retro
- [Check a feature before launch](use-cases/launch-check.md)
- The words h0 uses: [concepts.md](concepts.md)
