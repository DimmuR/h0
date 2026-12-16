# Run work overnight

This page sets up h0's queue so tasks build while you are away, and shows how to pick up the
results in the morning. Use it once you have refined a task or two and would rather read a
handover at breakfast than watch a build.

The queue runs one fresh Claude Code session per stage, answers what it can with a decider,
and stops a task with a question when only you can decide. It pushes and posts nothing unless you
[switch sending on](#sending-by-itself-off-by-default). Shell
commands use `$H0` for the folder you cloned h0 into.

## 1. Install the queue, once per machine

```bash
python3 -I "$H0"/scripts/h0-service.py install
python3 -I "$H0"/scripts/h0-service.py status
```

On Linux with systemd it installs a user service (`h0-queue`); on macOS a launchd agent. It
starts at login and comes back after a crash. Without a service manager (a container, WSL
without systemd) `install` prints the other options: tmux, cron, or a terminal left open.
The service runs from this h0 checkout; after `git pull` there, run `h0-service.py restart`.

One queue serves every project on the machine. `/h0-init` adds a project to it; to add one by
hand, from the project's checkout:

```bash
python3 -I "$H0"/scripts/h0-queue.py projects add "$PWD"
```

## 2. Queue work from the hub

In `/h0-hub`, in plain words:

| You say | What happens |
| --- | --- |
| "queue 512" | the issue's task goes to the work queue, target handover; a task that doesn't exist yet is created and refined first, unattended |
| "queue 512 until built", "queue 512 just refine" | stops after the build, or after refine |
| "queue T-02" | the task of that roadmap entry |
| "queue review 94" | an h0 review of someone's PR, in the review queue; the report lands on the day page |
| "512 from 22:00", "512 by 5:00", "512 no stop" | the task's own start and stop times |
| "512 at most 3M" | the task's usage limit, in tokens |
| "queue", "move 505 to the top", "remove 498" | see and reorder the queues |
| "pause", "resume" | nothing new starts; running stages finish |

Times and limits come only from what you say: no stop time is set by default. A stop time
means no new stage of that task starts after it; a stage already running finishes. `/h0-build`
asked to run "unattended" or "overnight" hands the task to the queue the same way.

From a shell, the same works with `h0-queue.py add 512 --start 22:00 --stop 05:00 --limit 3M`.
A stop given as a time is the first one after the start, so 22:00 to 05:00 is one night.
`h0-queue.py --help` lists every command.

## 3. What decides when a stage starts

Each tick the queue picks ready tasks in queue order and starts a stage only when all of these
hold:

| Gate | Default | Change it |
| --- | --- | --- |
| a free slot in the project | 1 work, 1 review, 1 errand at a time | `slots` in `<project>/_h0_context/queue/stages.json` |
| the task's own start time has come and its stop time hasn't | none | "512 from 22:00" |
| its `needs` are met, and no running task of the project touches the same code areas | | |
| a stage that starts a dev stack (such as the review loop or a PR review) has enough free memory | 8 GB per stack | `h0-queue.py machine set stack_gb 6` |
| the plan's weekly usage is under the threshold | 90% | "pause the queue above 85%", or `h0-queue.py machine set weekly_max_pct 85` |

The weekly reading comes from `h0-usage.py`, which runs Claude Code's `/usage` headless and
reads its usage report. That report is experimental: when Claude Code gives none (not a
subscription login, or the format changed) the reading is unknown, and an unknown reading
never holds the queue. When a stage hits the account's usage limit, no new stage starts for
30 minutes.

Each stage also has a budget once h0 has measured it on a few tasks: twice what it usually
costs, and at least 500k tokens more than it usually costs. A stage that runs out, or a task
that reaches the limit you set, waits with a question: A stop and look, B allow more.

Example `stages.json` that lets one project run two builds side by side:

```json
{"slots": {"work": 2, "review": 1, "errand": 1}}
```

## 4. What the decider answers, and when it stops

Nobody answers questions in a queued stage. The stage applies h0's decision policy, the same
one that recommends option A when you are in the session, and writes each choice to the task's
`decisions.md` so you can audit it. In order:

1. A decision you already made wins: an answered question, the task's approach constraints,
   an ADR, the ticket.
2. Correctness, security, data safety, zero-downtime migrations and permissions are never
   traded away.
3. Anything costly to redo goes to you: a new model, table, field or migration, a new URL or
   response shape, a new global mechanism, a way of differing from the closest feature.
4. Otherwise: reuse what the codebase already has, then the most correct option, cheaper or
   faster only with a stated reason, nothing beyond the criteria.

When it stops, the task ends `blocked` with a question in `questions.md`, after finishing
everything that doesn't depend on the answer. Unattended refine also blocks on missing or
vague criteria, with candidate sets of criteria as the options. A cheap-to-undo choice is
applied in its own commit and marked provisional: the run goes on and you confirm it later.

A task that blocks, reaches its limit or reaches its target shows a desktop notification,
held during quiet hours (22:00-07:00 by default) until they end.

## 5. In the morning

```text
/h0-hub status
```

Blocked tasks come first, each with its question, the options with A recommended, and the
answer form. Then what is running, what is ready for you (with the path to `report.html` or
`handover.md`), what waits and why, and approvals.

Example (illustrative, shape only):

```text
487 is blocked: hiding a shared report would also hide it from members who already use it.
  A (recommended) keep it visible to existing members, hide it from new ones
  B hide it from everyone
  Answer: 487 A
512 is ready: export keeps the active filters. Read first:
  ~/workspace/orbit/_h0_context/work/512-export-keeps-filters/tasks/512-export-keeps-filters/report.html
```

| You say | What happens |
| --- | --- |
| "487 A", "487 ok" | records your answer (`ok` takes the recommendation); the last blocking answer unblocks the task, and h0 asks whether to run the rest unattended, here with you, or later |
| "continue 487" | the stopped task's questions one at a time in the chat, with room to ask first |
| "530 ok", "530 B" | confirms a provisional choice, or replaces it: the next run reverts that commit and applies yours first |
| "487 retry", "487 drop" | runs a stage that failed twice again, or closes the task |
| "what happened" | the night's summary, also in `_h0_context/queue/runs/<date>/SUMMARY.md` |

The day page shows the same, with history per row: "today page" in the hub, or
`python3 -I "$H0"/scripts/h0-today.py --page --open`. See [your working
day](daily-hub.md).

## Sending by itself (off by default)

Out of the box the queue sends nothing: reviews stay local and feedback rounds stop at drafted
replies. A project can switch that on per kind, in the project's checkout:

```bash
python3 -I "$H0"/scripts/h0-queue.py auto                    # show what is on
python3 -I "$H0"/scripts/h0-queue.py auto reviews prepare    # start rounds, send nothing
python3 -I "$H0"/scripts/h0-queue.py auto feedback send      # start and send
python3 -I "$H0"/scripts/h0-queue.py auto 412 off --kind feedback   # one PR differs
```

With `send`, a finished review is posted on the PR as a review, and a finished feedback round on
your PR is pushed with its replies. It refuses when the PR moved past what was reviewed, is
closed, or comes from a fork or someone without access; a new change is never sent by itself,
and a PR gets at most 5 rounds on its own before it waits for your word. When CI is red on your
PR and nobody asked anything, `feedback send` first runs the failed jobs once more on GitHub (a
flaky test gets a second chance) and starts a round only if they fail again; `prepare` does
nothing on GitHub and starts the round on the first red. An approval that says something ("Works great.
Let's merge.") starts one round, since it may carry a nit; when that round finds nothing to answer it ends
done, the PR shows as approved, and the same approval starts no other round. Every send or refusal
is logged in `_h0_context/queue/auto.jsonl`.

## What a queued stage may run

Each stage is `claude -p --permission-mode auto`: Claude Code's classifier approves every tool
call, and no person sees them. h0 adds a hook (`scripts/queue_guard.py`) that refuses a Bash
command which pushes (`git push`, `git send-pack`, `git subtree push`), or which runs a writing
`gh` command or a writing `gh api` call, also inside `bash -c`, `env`, `xargs` or a git alias (set on the command line or in your git
config); it also keeps the agent off the queue's own switch files. Review worktrees also get a push URL that can't be pushed to (`no-push.sh`).

The hook reads the command's text, so it does not see a write made another way: a script that
starts `gh` or `git push` itself (`python3 -c "subprocess.run(['gh', …])"`), a command built
from variables (`G=gh; $G pr create`), a git alias set only in another repo's config and run after
`cd` into it (`git -C <repo> …` is checked), or `curl` to the GitHub API with your token. It keeps
an agent from sending by mistake; it is not a wall. For a real fence, run the queue where `gh`
has only a read-only token (a fine-grained token with read access, in `GH_TOKEN` for the
service), and keep sending off.

## Stopping it

"pause" holds new stages on every project ("pause" with a project name: that one only);
running stages finish. To stop running stages too: `systemctl --user stop h0-queue` (macOS:
`launchctl unload ~/Library/LaunchAgents/dev.h0.queue.plist`). Stopped stages stay ready;
`h0-service.py install` starts the queue again.
