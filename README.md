# h0

**Nothing assumed. Everything proven.**

h0 ("hypothesis zero") is a set of skills for [Claude Code](https://docs.claude.com/en/docs/claude-code)
that takes a ticket to a reviewed pull request and treats every claim as unproven until there is
evidence. Your AI says it's done; h0 assumes it isn't.

- **Done is agreed first.** `/h0-refine` asks until "done" is settled: numbered acceptance
  criteria, each with a runnable check, locked before any code is written.
- **Tests that fail without the change.** The build works in its own worktree (and database),
  writes tests that fail before the change and pass after, and records what you can see.
- **A reviewer that tries to break it.** A blind reviewer runs the code and must bring proof for
  every problem it claims; a second one checks your project's review rules. Fixes, then again.
- **An honest handover.** What is proven, what is not, the biggest risks, a manual test script.
- **You post.** h0 drafts the PR, the review comments and the replies; you send them. Sending on its
  own is a switch per project, off by default ([details](docs/use-cases/run-overnight.md#sending-by-itself-off-by-default)).

It also keeps track of the work around the code: what waits on you today, what runs noticed,
and what your project taught it, in plain files next to your project.

Website: [hypothesis-zero.si](https://hypothesis-zero.si)

## Status

Early, used daily on real projects (Django + Vue, Elixir) on Linux. Expect rough edges and say what
breaks. Experimental: `/h0-calibrate` (review benchmark), the usage reader (`h0-usage.py`, reads
Claude Code's experimental usage report) and Sentry intake (`h0-errors.py`).

h0 runs several Claude Code sessions per task (reviewers in parallel, a fix round), so it uses far
more than one plain session. It is built for a Claude subscription; the queue starts no new work
above a weekly usage threshold (90% unless you set another). The usage reading is
experimental: when it can't be read, it never holds the queue.

| Platform | State |
| --- | --- |
| Linux with systemd | tested daily |
| Linux without systemd (containers, WSL) | tested on a clean container; soft memory caps |
| macOS | built with macOS in mind, but not tested |
| Windows | through WSL |

## Quickstart

You need Claude Code (logged in), `git` and Python 3.11+ with `pyyaml` installed for the system
`python3` (`apt install python3-yaml`, `brew install pyyaml` or `python3 -m pip install pyyaml`;
not `pip install --user`, which h0's `python3 -I` skips); `gh` for projects on GitHub. Apps with a UI or a dev stack also need `docker`, `ffmpeg`, Node.js and Chrome or Chromium.

```bash
git clone https://github.com/DimmuR/h0.git
H0="$PWD/h0"
mkdir -p ~/.claude/skills
for d in "$H0"/skills/h0-*; do ln -sfn "$d" ~/.claude/skills/; done
```

Clone it wherever you keep code; the docs write `$H0` for that folder.

Then, in Claude Code, in your project's checkout:

1. `/h0-init`: detects the stack, asks what it can't detect, checks every command, and writes
   `_h0_context/` (kept out of your project's git).
2. `/h0-refine <issue number, URL or a sentence>`: agree what done means, with checks.
3. `/h0-build <task>`: build, review until clean, hand over. Read `handover.md`, then post.

The full walk-through: [docs/getting-started.md](docs/getting-started.md). To update, `git pull` in the clone
and run the `for` line again (a new skill gets its link); to remove h0, see
[Remove h0](docs/getting-started.md#remove-h0).

## What h0 never does

- push, open a PR or an issue, or post a comment unless you switched on sending for that project
  (off by default; a new change is never sent by itself);
- edit files in your checkout: each task works in its own worktree, and h0's notes live in
  `_h0_context/`, kept out of git. It does change two git settings: `/_h0_context` goes into
  `.git/info/exclude`, and the first worktree sets `extensions.worktreeConfig=true` in `.git/config`
  (so push is off in h0's worktrees and not in yours);
- weaken a test or a check to make it pass (a red check stops the stage and says why);
- decide what only you can decide when it runs unattended (it stops and asks);
- review a PR from a fork or an outside author without asking you first. A review runs the PR's
  code (its tests, probes) on your machine with your account, keys and files, without a sandbox:
  read such a PR's diff before you say yes ([review a PR](docs/use-cases/review-a-pr.md)).

## What h0 deletes

h0 deletes by itself, without asking, but only what it made:

- at the end of each stage that ends done, what that run lists in its `created.txt`: reviewer
  worktrees, pointer branches (`h0/…`, `h0-<kind>/…`), test databases (dropped with the profile's
  `database.drop`), stacks and cache indexes;
- when you mark a task merged, the task's own worktree, database and stack (its branch stays).

It never deletes your checkout, a product branch or any task's branch, a worktree holding
uncommitted work (it lists the files and keeps it; files git ignores, such as a local `.env`
or database file, are not counted and go with the worktree: `h0-cleanup.sh <run> --dry-run`
names them first; nor is Python bytecode in `__pycache__`), a database named in `database.forbidden`
or outside `database.name_pattern`, or a task's folder whose task was not dropped. Point
`database.drop` only at a server where dropping h0's databases is fine.

Found a way to make it do one of these? Report it privately: [SECURITY.md](SECURITY.md).

## Docs

- [Getting started](docs/getting-started.md): install, set up a project, a first task end to end
- [Concepts](docs/concepts.md): tasks, stages, checks, notes, leads, lessons, review rules and the rest of h0's words
- Use cases:
  [fix a bug](docs/use-cases/fix-a-bug.md) ·
  [build a feature](docs/use-cases/build-a-feature.md) ·
  [run work overnight](docs/use-cases/run-overnight.md) ·
  [review a PR](docs/use-cases/review-a-pr.md) ·
  [answer review feedback](docs/use-cases/answer-review-feedback.md) ·
  [your day with the hub](docs/use-cases/daily-hub.md) ·
  [learn from runs](docs/use-cases/learn-from-runs.md) ·
  [check a feature before launch](docs/use-cases/launch-check.md)
- Reference:
  [skills](docs/reference/skills.md) ·
  [scripts](docs/reference/scripts.md) ·
  [the `_h0_context` folder](docs/reference/context-folder.md) ·
  [platforms](docs/reference/platforms.md)

## Contributing

Tests: `python3 -m pytest -q scripts/tests` (the lint test needs `uv`). Skill size check:
`scripts/sync-preamble.sh --check`. Issues and pull requests are welcome; say what you ran and
what broke.

## License

MIT, see [LICENSE](LICENSE).
