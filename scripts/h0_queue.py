"""h0 queue: a backlog of tasks per project and one loop per machine that runs one `claude -p` session per stage.

    python3 -I h0-queue.py [--ctx <_h0_context>] <command> ...

    add <task id | issue | roadmap id | PR> [--pr N | --review N [--head SHA]] [--target S] [--needs a,b]
        [--title T] [--note N] [--start T] [--stop T] [--limit TOKENS] [--force]
                    puts a task at the bottom of its queue. --start: not before that time;
                    --stop: no stage of it starts after that time (a running one finishes; there
                    is no stop by default; a stop given as HH:MM is the first one after the start,
                    and one not after the start is refused); --limit: its usage limit (3M), each stage also
                    stops at its budget (Limits below). Then checks that its next heavy stage could set up its worktree
                    (h0-resources.py check) and warns now, not hours later. Two queues run side by
                    side: reviews (`--review N`: an h0 review of someone's PR N, task review-N,
                    one stage `review`) and work (every other task). One whose review
                    ran is rewound so it runs again (a re-review: the next round folder).
                    An issue number with no task creates a change
                    task (stage none, refine runs first, in auto); `--pr N` (or `pr3661`) finds
                    the change task of that PR and creates a feedback task for it (an open one
                    is reused); a new one is refused when the PR is merged or closed, or nothing
                    waits on the user there (no ask from anyone since the user's last word:
                    h0_prfeedback.py), unless --force (open PRs only). A roadmap id (`T-02`, or `work/<w>/T-02` when several work
                    folders have one) takes the
                    change task of its `change_id` (created in that
                    work folder when missing); an empty change_id becomes the outcome's kebab
                    slug (ascii, ≤40 characters), written back into the roadmap's yaml (the one
                    write outside the task, logged in queue/writes.log). The task records
                    `roadmap: <id>`. --target and --needs are written to task.json
    tell <message>  an errand: the message goes to a one-off h0-hub job (kind job) in the errand queue,
                    which has its own slot (`slots.errand`, 1), so it never waits for a review or a
                    build. An errand that starts within `errand_resume_s` (300) of the last one ending
                    well continues that session (`--resume`, its cache still warm) with a short
                    prompt, up to `errand_max_runs` (10) errands a session; else a fresh session.
                    Jobs from h0-desk (`add --job`) run in the same queue
    resolve <task id | issue | roadmap id | change id | PR> [--pr N | --review N] [--title T]
                    the task id `add` would queue, created the same way when missing, printed
                    alone on the last line; the backlog is not touched (h0-build and the stage
                    skills start from it)
    remove <id>     out of the queue; a running stage finishes, nothing new starts. <id> may
                    be a task id, an issue or PR number, or `review-N`'s N; several matches:
                    refused, naming them (so for move)
    move <id> top|bottom|before <id2>|after <id2>
                    reorders the entry within its queue (reviews or work); prints its place
    clear [reviews|work]
                    takes every entry (or every review / work entry) out of the queue; the
                    tasks and their files stay, a running stage finishes
    when <id> [--start T] [--stop T]   the task's own times (`none` clears one)
    limit <id> <3M | 5% | 3M 5% | none> the task's usage limit (a % needs the project's measured tokens_per_pct)
    list [--work W] the queue: whether the machine's queue serves it (how many at once), then reviews and
                    work in the order they start: running (stage, since), next, waiting (why),
                    blocked; finished ones counted; then how many notes and leads wait in
                    mailbox/backlog
    status [--work W]
                    first h0_sync (PRs the user opened for built tasks, reviews they posted),
                    then one screen: blocked first, then running, ready, waiting, done; pending
                    mailbox counts, the approvals waiting in mailbox/project, and one line
                    offering a retro when one is due (h0_retro.py: 2 days since the last
                    one and something waits for it). --work: only the tasks of
                    that work folder (id or a unique part of an id or title, as for `roadmap`),
                    without the mailbox, approval and retro lines
    serve           the machine's queue (one per machine, run by the user service): serves every
                    project in h0_machine's list (`projects`), always, until stopped. Each tick, per
                    project (unless the machine or the project is paused): pick ready tasks (in the
                    backlog, status ready, needs-triage or waiting:user below target, needs met,
                    parent not blocked, past their own start and before their own stop, areas not
                    overlapping a running task of the project), parents first, then queue order;
                    slot them by the project's `slots` (stages.json, default work 1, review 1, errand 1). What
                    is shared goes machine-wide, earliest start first (the task's start, else when it
                    was added): a stage that starts a dev stack needs `stack_gb` free memory (8 GB,
                    less what stacks still booting take); a new stage doesn't start while the
                    provider's weekly usage is at its threshold (h0_machine settings). Dispatch
                    (h0_task start in auto with a run id and this pid, then the stage command with
                    the task's stop time as deadline and a cap no higher than its limit left); reap
                    (h0_task end on the stage's result.json, a missing one is a failure: retried
                    once, then blocked:failed; the run's outbox goes to the mailboxes; a task that
                    blocks, reaches its limit or reaches its target shows a desktop notification,
                    held inside `notify_quiet` (22:00-07:00) until it ends). The account's usage
                    limit holds new stages for `usage_pause_min`. SIGTERM stops running stages
                    (outcome stopped, task ready). Writes a heartbeat (h0_machine) each tick.
                    A project whose stages.json has `auto_github` {"feedback": true, "reviews": true}
                    queues by itself, on new GitHub notifications and every 30 minutes (h0_qauto):
                    a feedback round on the user's open PR where someone asked something since the
                    user's last word, and review-<n> when a PR asks the user personally for a review
                    (again after new commits); each marked `auto:` in the backlog note and logged.
                    Queue runs never reach GitHub themselves (queue_guard.py hook); what goes out is
                    sent by the queue after a run, only with `auto_push` on (h0_qsend): reviews posts a
                    finished review, code pushes a feedback round and posts its replies
    auto [reviews|feedback off|prepare|send]
                    show or set what starts and goes out by itself per kind (h0_qitem): off, prepare
                    (rounds start, nothing is sent) or send (start and send); all off by default
    auto <pr> on|off|project --kind review|feedback
                    one PR on auto by itself (starts and sends whatever the project says), off (nothing
                    by itself), or back to the project; ends when the PR is merged or closed; at most
                    5 rounds by themselves without the user's word
    review-models [primary=<provider:model>] [secondary=<provider:model>] [switch_at_pct=N] | off [--json]
                    show or set the blind reviewers' models (h0_reviewmodel): a first pass on the primary
                    until its usage reaches switch_at_pct, then the secondary; later rounds on the secondary
    drain [--only a,b] [--night NAME]
                    the same loop for this project only, ending once nothing runs and nothing can
                    start (A/B runs, tests); writes the day's summary at the end. --only: these
                    tasks alone (two drains of disjoint tasks may run on one project at once)
    pause [--project] [--why W] / resume [--project]
                    nothing new starts on the machine (or on this project); running stages finish
    projects [list | add <path> | remove <path>]
                    the projects this machine's queue serves (h0-init adds a new one)
    machine [--json]  this machine's queue as JSON (no --ctx): service (running, stuck, stopped, crashed,
                    never), pause, `held` (why no new stage starts anywhere: paused, usage_limit,
                    weekly_usage), weekly usage from the cached reading, memory and dev stacks, CPU,
                    tokens today and in the last hour, per project slots and row counts
    machine history [--hours 6] [--json]
                    the stages of every served project in that window (running ones end null) and
                    the memory samples the queue writes every 4th tick
    machine set weekly_max_pct|<Model>_max_pct|stack_gb <value>
                    a machine setting in queue.json; out of range: exit 2
    summary [--night DATE] [--show]
                    writes queue/runs/<date>/SUMMARY.md (a Retro section when one is due)
                    and prints it; --show prints the one already there without rewriting. Tasks waiting for the user link their
                    report.html (h0-report.py, made by the handover) first, in the summary
                    and in status
    report [--task ID] [--since YYYY-MM-DD] [--html [--no-estimate]]
                    per task that ran a stage (and totals): each stage run's minutes and usage
                    tokens (metrics/stage-runs.jsonl, else the task's history), self-check
                    findings by bucket (the Patch / Decision / Follow-ups / Dismissed tables of
                    self-check/r<N>/report.md), questions asked and how many blocked, how often
                    the user's answers matched the recommendation (decisions.jsonl), rewinds,
                    failed and retried runs, the last test audit's line counts and verdicts,
                    and the user's notes. --task takes an id, issue or roadmap id; --since
                    counts runs, rewinds and decisions from that day on
                    --html: the project at a glance instead, as metrics/report.html (h0_metrics:
                    where the time went, tokens, stopped stages; --no-estimate skips session-log
                    token estimates)
    roadmap [<work> | --all] [--json]
                    per work folder with a roadmap.md, one line per entry: id, title, state, deps,
                    and a one-line count. The state comes from the entry's task (its `roadmap`
                    id, else its change_id) when there is one ("building (implement p2 of 4)",
                    "PR #3696 in review", "blocked: open question Q-1", "merged"), else from the
                    yaml `status`. "waits for T-03": a dep is not done yet; "(foundation)" marks
                    groundwork the user does not see in the app. Single-ticket work
                    folders get one count line (`--all` or a work id lists them). <work> is a work
                    id or a unique part of one or of its title. --json: the same as data
    roadmap <work> --next-id
                    the id a new entry of that roadmap takes (T-<highest + 1>)
    roadmap [<work>] --map [-o <path>] [--lang <code>]
                    the roadmap as one self-contained HTML page (h0_roadmap_map): a count line
                    per feature, what needs the user, the dependency map in build order with
                    each entry's story (yaml `story:`, else its outcome) and live state, a
                    legend; boxes link to the task's report.html when it exists. Default
                    work/<work>/roadmap.html; without <work> every feature's page plus the
                    overview <ctx>/roadmap.html (-o: only the overview there). Words in the
                    roadmap's language. Task transitions and --fix --apply refresh it.
                    Never published by the script
    roadmap <work> --move <T-id> (--to <work> [--parent <T-id>] | --alone) [--apply]
                    a wrap-up answer for an unfinished part (h0_roadmap_move): the entry and its
                    parts go to another idea's roadmap with new T-ids (`was: <work>/<old>`) and
                    their task folders follow; --alone makes one task entry its own single work
                    folder. Branches and PRs stay. Refuses a running or queued task. Dry run
                    without --apply
    roadmap <work> --archive [<T-id>] [--apply]
                    only on the owner's word: the whole work folder to archive/work/<w>/, or one
                    part and its subtree (task folders to archive/work/<w>/tasks/, entries
                    `status: archived`). Refuses while a part is unfinished and unanswered (not
                    moved, dropped, archived or done) or a task is running or queued
    roadmap [<work>] --fix [--apply]
                    reconciles every roadmap entry that has a task with that task: prints
                    each yaml `status` it would set (todo, in-progress, blocked, done; done adds
                    a dated `## Changes` line); writes only with --apply (logged in
                    queue/writes.log). Task changes (h0-task.py end, rewind, block, unblock,
                    gh) sync their entry the same way. A non-standard status (dropped) and a
                    `done` whose task is not done are left and reported
    answer <id> [Q-<n>] ok|<letter>|<words>
                    writes the user's answer into the question's `Answer:` line (the task's
                    only open blocking or provisional question, else the one named) and the
                    agreement line in decisions.jsonl; `ok` is the recommended letter. The
                    last open blocking one unblocks the task. A provisional one answered with
                    anything but its recommendation adds a `redo` row to task.json: the next
                    run reverts its commit and applies the choice first
    retry <id>      a task whose stage failed twice (blocked:failed) runs again; anything else is
                    refused (exit 1) naming what it waits for
    tested <id> works|bugs <n> [minutes=N] [text ...]
                    the user tried the built task (the "test it" step after the handover): recorded
                    as task.json `tested` and a notes.jsonl line; next is "make PR" in a project with
                    pull requests (workflow `prs`, default yes), "merge" without, or fixing
                    the bugs and testing again
    note <id> [minutes=N] [bugs=N] [text ...]
                    appends {at, minutes, bugs, text} to the task's notes.jsonl: the user's
                    own minutes after the build and bugs found later, for `report`

Files: <ctx>/queue/backlog.json (membership and order; state lives in task.json),
<ctx>/queue/stages.json (optional, merged over the built-in config: stage command, prompt,
model, the stage table (a row's optional "model" overrides the model for that stage; estimates then use
that model's samples once there are enough), per-stage minutes/tokens/cap, slots, provider),
<ctx>/queue/runs/<date>/ (queue.log, one line per decision; run.json, one record per queue process
and day; SUMMARY.md on demand), <ctx>/queue/paused.json, <ctx>/metrics/stage-runs.jsonl (one
row per reaped stage: the usage shown per queued task and the stage budgets' source).
Machine: h0_machine.py (settings, pause, heartbeat). The stage command gets H0_CTX, H0_TASK,
H0_TASK_DIR, H0_STAGE, H0_RUN, H0_RUN_DIR in its environment and must write
<run dir>/result.json.

Limits: a task with `--limit` waits with a question (A stop and look, B raise it) once its stages used
that much. Each stage has a token budget: `stage_ratio` (2) × what the whole stage usually costs one task
(all its runs: phases, rounds, reruns; p75 of other tasks that finished it), at least `stage_min_extra`
(500k) above that usual, counted since the task last went back to or before that stage. Each run's
token cap is what is left of it (and of the task's limit). A run stopped at its cap, or a stage with
nothing left, waits with a question: A stop and look, B allow one usual more. Until a stage has
`min_samples` measured tasks, its config `cap` is the per-run cap and there is no stage budget.

Dispatch by path: the config's `skills` table maps every `kind:stage` to a skill and a
resource class. The session's prompt names `<h0>/skills/<skill>/SKILL.md` of the h0 checkout
this script runs from and forbids the Skill tool and `/h0-…` commands, because
~/.claude/skills may link to another checkout. A stage whose SKILL.md is missing is skipped
(`no skill: …`), not started.
A self-check round's result.json may say `"again": true` to ask for another round.

Questions in a task's questions.md (`## ` or `### ` sections): `blocks: yes|provisional|no`,
`recommended: <letter>`, `confidence: high|medium|low`, `commit:` (provisional), `Answer:
<letter> ...` (empty while open). The summary quotes blocking ones as written, lists open
provisional ones (applied in their own commit, the run went on) under "Decided for you —
confirm" with their answer form, and `blocks: no` ones answered against the recommendation
or with low confidence.
"""

import argparse
import json
import os
import sys

import h0_lang
import h0_machine
import h0_mailbox
import h0_roadmap
import h0_roadmap_map
import h0_tbase
from h0_qactions import answer, note, retry, tested
from h0_qbacklog import BadHead, add, add_job, clear, move, remove, resolve, set_limit, set_when
from h0_qbase import Refused, fmt_tokens
from h0_qreport import report_json, report_text
from h0_qrun import serve
from h0_qsummary import latest_night, summary, summary_file
from h0_qview import list_text, machine_history, machine_json, queue_json, status_text

LEVEL_WORDS = {"off": "off, nothing starts by itself", "prepare": "prepare, rounds start by themselves, nothing is sent",
               "send": "send, rounds start by themselves and what they leave is sent",
               "sends what you queue": "sends what you queue, nothing starts by itself"}


def parser():
    """The command line: one subcommand per queue command, as the module docstring describes them."""
    p = argparse.ArgumentParser(prog="h0-queue.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("ref", nargs="?")
    a.add_argument("--pr", type=lambda s: int(s.lstrip("#")))
    a.add_argument("--review", type=lambda s: int(s.lstrip("#")))
    a.add_argument("--head", help="with --review: the PR head commit the user read and agreed to run (its full commit id; a short prefix is refused)")
    a.add_argument("--target")
    a.add_argument("--needs")
    a.add_argument("--title")
    a.add_argument("--note")
    a.add_argument("--start", help="start no earlier than HH:MM or 'YYYY-MM-DD HH:MM'")
    a.add_argument("--stop", help="no stage of it starts after this time (a running one finishes)")
    a.add_argument("--force", action="store_true", help="with --pr: queue a feedback round even when nothing new waits on the PR")
    a.add_argument("--limit", help="its usage limit: tokens (3M), a %% of the week (5%%), or both (\"3M 5%%\"); default: from what its stages usually cost")
    a.add_argument("--job", metavar="SKILL", help="a one-off job: follow this h0 skill on --args, unattended")
    a.add_argument("--args", help="with --job: the skill's arguments, one line")
    tl = sub.add_parser("tell")
    tl.add_argument("words", nargs="+")
    rs = sub.add_parser("resolve")
    rs.add_argument("ref", nargs="?")
    rs.add_argument("--pr", type=lambda s: int(s.lstrip("#")))
    rs.add_argument("--review", type=lambda s: int(s.lstrip("#")))
    rs.add_argument("--title")
    sub.add_parser("remove").add_argument("id")
    mv = sub.add_parser("move")
    mv.add_argument("id")
    mv.add_argument("where", choices=("top", "bottom", "before", "after"))
    mv.add_argument("other", nargs="?")
    sub.add_parser("clear").add_argument("which", nargs="?", choices=("reviews", "work"))
    wh = sub.add_parser("when")
    wh.add_argument("id")
    wh.add_argument("--start")
    wh.add_argument("--stop")
    li = sub.add_parser("limit")
    li.add_argument("id")
    li.add_argument("tokens", nargs="+")
    ls = sub.add_parser("list")
    ls.add_argument("--work")
    ls.add_argument("--json", action="store_true", help="the queue as JSON, for programs (h0-desk)")
    sub.add_parser("status").add_argument("--work")
    sub.add_parser("serve")
    dr = sub.add_parser("drain")
    dr.add_argument("--only", help="only these task ids (comma separated); two drains of disjoint tasks may share a project")
    dr.add_argument("--night", help="the name of its log folder under queue/runs/ (default today)")
    pz = sub.add_parser("pause")
    pz.add_argument("--project", action="store_true", help="only this project, not the whole machine")
    pz.add_argument("--why")
    sub.add_parser("resume").add_argument("--project", action="store_true")
    pj = sub.add_parser("projects")
    pj.add_argument("action", nargs="?", choices=("list", "add", "remove"), default="list")
    pj.add_argument("path", nargs="?")
    m = sub.add_parser("summary")
    m.add_argument("--night")
    m.add_argument("--show", action="store_true")
    rp = sub.add_parser("report")
    rp.add_argument("--task")
    rp.add_argument("--since")
    rp.add_argument("--html", action="store_true")
    rp.add_argument("--no-estimate", action="store_true")
    rp.add_argument("--json", action="store_true", help="the report as data, for programs (h0-desk)")
    rm = sub.add_parser("roadmap")
    rm.add_argument("work", nargs="?")
    rm.add_argument("--all", action="store_true")
    rm.add_argument("--json", action="store_true")
    rm.add_argument("--fix", action="store_true")
    rm.add_argument("--apply", action="store_true")
    rm.add_argument("--map", action="store_true")
    rm.add_argument("-o", "--out")
    rm.add_argument("--lang", choices=h0_lang.available())
    rm.add_argument("--next-id", action="store_true")
    rm.add_argument("--move")
    rm.add_argument("--to")
    rm.add_argument("--parent")
    rm.add_argument("--alone", action="store_true")
    rm.add_argument("--archive", nargs="?", const="")
    mc = sub.add_parser("machine", help="this machine's queue as JSON; history; set a machine setting")
    mc.add_argument("what", nargs="?", default="show", choices=("show", "history", "set"))
    mc.add_argument("rest", nargs="*")
    mc.add_argument("--hours", type=float, default=6)
    mc.add_argument("--json", action="store_true")
    sub.add_parser("retry", help="start a task whose stage failed twice again").add_argument("id")
    an = sub.add_parser("answer")
    an.add_argument("id")
    an.add_argument("words", nargs="+")
    tt = sub.add_parser("tested")
    tt.add_argument("id")
    tt.add_argument("words", nargs="+")
    au = sub.add_parser("auto", help="what starts and goes out by itself: per kind for the project, or one PR")
    au.add_argument("what", nargs="?", help="reviews, feedback, or a PR number")
    au.add_argument("state", nargs="?", help="off|prepare|send for a kind; on|off|project for a PR")
    au.add_argument("--kind", choices=("review", "feedback"), help="with a PR: someone's PR you review, or your own")
    au.add_argument("--json", action="store_true")
    rm = sub.add_parser("review-models", help="the blind reviewers' primary and secondary model and when to switch")
    rm.add_argument("pairs", nargs="*", help="primary=claude:fable secondary=claude:opus switch_at_pct=80, or off")
    rm.add_argument("--json", action="store_true")
    nt = sub.add_parser("note")
    nt.add_argument("id")
    nt.add_argument("words", nargs="+")
    return p


def cmd_serve(args):
    serve()


def cmd_projects(args):
    """`projects`: lists the projects this machine's queue serves, or adds or removes one; 2 without a path."""
    if args.action == "list":
        ctxs = h0_machine.projects()
        for c in ctxs:
            print(os.path.dirname(c))
        if not ctxs:
            print("no projects yet: run /h0-init in a project, or h0-queue.py projects add <path>")
        return 0
    if not args.path:
        print(f"projects {args.action} needs a path", file=sys.stderr)
        return 2
    if args.action == "add":
        main_, new = h0_machine.add_project(args.path)
        print(f"{'added' if new else 'already served'}: {main_}")
    else:
        print(f"removed: {h0_machine.remove_project(args.path)}")
    return 0


def cmd_machine(args):
    """`machine`: prints the machine's queue or its recent history as JSON, or sets one machine setting."""
    if args.what == "set":
        if len(args.rest) != 2:
            print("machine set <weekly_max_pct|<Model>_max_pct|stack_gb> <value>", file=sys.stderr)
            return 2
        try:
            v = h0_machine.set_setting(*args.rest)
        except h0_machine.Refused as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
        print(f"{args.rest[0]} = {v}")
        return 0
    data = machine_history(args.hours) if args.what == "history" else machine_json()
    print(json.dumps(data, ensure_ascii=False, indent=None if args.json else 1))
    return 0


def cmd_machine_pause(args):
    """`pause` / `resume` for the whole machine: running stages finish, nothing new starts."""
    if args.cmd == "pause":
        h0_machine.pause(None, args.why)
        print("queue paused: nothing new starts on any project; running stages finish")
    else:
        print("queue resumed" if h0_machine.resume() else "queue was not paused")


def cmd_tell(ctx, args):
    """`tell`: queues the message as a one-off h0-hub errand."""
    text = " ".join(" ".join(args.words).split())
    print(f"queued errand {add_job(ctx, 'h0-hub', text, 'tell: ' + text[:60])}")
    return 0


def cmd_add(ctx, args):
    """`add`: queues a task, or a one-off job with --job; 2 with nothing to add.
    A PR added by hand, not by the queue, resets its count of rounds that started by themselves."""
    if args.job:
        print(f"created and added {add_job(ctx, args.job, args.args, args.title)}")
        return 0
    if not args.ref and not args.pr and not args.review:
        print("add needs a task id, issue number, roadmap id, --pr N or --review N", file=sys.stderr)
        return 2
    if args.head and (not args.review or os.environ.get("H0_QUEUE") == "1"):
        print("--head goes with --review, from the user only (not from a queue run)", file=sys.stderr)
        return 2
    needs = [x.strip() for x in args.needs.split(",") if x.strip()] if args.needs else None
    if (args.pr or args.review) and os.environ.get("H0_QUEUE") != "1":
        import h0_qitem
        h0_qitem.user_word(ctx, args.pr or args.review)
    try:
        iid, created = add(ctx, args.ref, args.pr, args.target, needs, args.title, args.note,
                           out=print, review=args.review, start=args.start, stop=args.stop, limit=args.limit,
                           force=args.force, head=args.head)
    except BadHead as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(f"{'created and added' if created else 'added'} {iid}")
    return 0


def cmd_resolve(ctx, args):
    """`resolve`: prints the task id `add` would queue, creating the task when missing, on the last line."""
    if not args.ref and not args.pr and not args.review:
        print("resolve needs a task id, issue number, roadmap id, --pr N or --review N", file=sys.stderr)
        return 2
    iid, created = resolve(ctx, args.ref, args.pr, args.title, out=print, review=args.review)
    if created:
        print(f"created {iid}")
    print(iid)
    return 0


def cmd_remove(ctx, args):
    iid, running = remove(ctx, args.id)
    print(f"removed {iid}" + ("; its running stage finishes, nothing new starts" if running else ""))


def cmd_move(ctx, args):
    """`move`: moves an entry within its queue and prints its new place; 2 when before/after has no other entry."""
    if args.where in ("before", "after") and not args.other:
        print(f"move {args.where} needs the other entry", file=sys.stderr)
        return 2
    iid, pos, total = move(ctx, args.id, args.where, args.other)
    print(f"{iid}: {pos} of {total} in its queue")
    return 0


def cmd_clear(ctx, args):
    gone = clear(ctx, {"reviews": "review", "work": "work"}.get(args.which))
    print(f"removed {len(gone)}: {', '.join(gone)}" if gone else "nothing to remove")


def cmd_when(ctx, args):
    """`when`: sets or clears the task's own start and stop times; 2 with neither given."""
    if args.start is None and args.stop is None:
        print("when needs --start and/or --stop (a time, or none)", file=sys.stderr)
        return 2
    iid, when = set_when(ctx, args.id, args.start, args.stop)
    print(f"{iid}: " + (", ".join(f"{k} {v}" for k, v in when.items()) or "no own times"))
    return 0


def cmd_limit(ctx, args):
    iid, lim = set_limit(ctx, args.id, args.tokens)
    print(f"{iid}: limit {fmt_tokens(lim['tokens']) + ' tokens' if lim else 'from what its stages usually cost'}")


def cmd_drain(ctx, args):
    """`drain`: runs this project's queue (or only the --only tasks) until nothing runs and nothing can start."""
    only = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
    served = serve([ctx], drain=True, day=args.night, only=only)
    print(f"drained: {len(served[ctx].night.run['dispatches'])} stages")


def cmd_project_pause(ctx, args):
    """`pause --project` / `resume --project`: the same for this project only."""
    if args.cmd == "pause":
        h0_machine.pause(ctx, args.why)
        print("project paused: nothing new of it starts; running stages finish")
    else:
        print("project resumed" if h0_machine.resume(ctx) else "project was not paused")


def cmd_list(ctx, args):
    work = args.work and h0_roadmap.resolve_work(ctx, args.work)
    print(json.dumps(queue_json(ctx, work), ensure_ascii=False) if args.json else list_text(ctx, work))


def cmd_status(ctx, args):
    """`status`: syncs task states from GitHub, prints what changed, then the queue's status."""
    import h0_sync
    synced = h0_sync.sync(ctx)
    if synced:
        print("from GitHub:\n" + "\n".join(f"  {x}" for x in synced))
    print(status_text(ctx, args.work and h0_roadmap.resolve_work(ctx, args.work)))


def cmd_summary(ctx, args):
    """`summary`: writes and prints a night's run summary, or with --show prints the saved one; 4 when none."""
    if not args.show:
        path, text = summary(ctx, args.night)
        print(text)
        print(path)
        return 0
    path = summary_file(ctx, args.night)
    if not path:
        print(f"no run summary for {args.night or latest_night(ctx)}", file=sys.stderr)
        return 4
    with open(path, encoding="utf-8") as f:
        print(f.read())
    print(path)
    return 0


def cmd_report(ctx, args):
    """`report`: time and tokens per task, as text, JSON, or the local HTML page with --html."""
    if args.html:
        import h0_metrics
        path, tasks = h0_metrics.write(ctx, args.since, not args.no_estimate)
        print(f"{path}: {len(tasks)} tasks")
    elif args.json:
        print(json.dumps(report_json(ctx, args.task, args.since), ensure_ascii=False))
    else:
        print(report_text(ctx, args.task, args.since), end="")


def roadmap_move(ctx, work, args):
    """`roadmap --move` / `--archive`: prints what would move; with --apply moves it.
    Refuses without a work folder."""
    import h0_roadmap_move
    if not work:
        raise Refused("--move and --archive need the work folder")
    if args.move:
        lines, do = h0_roadmap_move.move(ctx, work, args.move, args.to and h0_roadmap.resolve_work(ctx, args.to),
                                         args.parent, args.alone)
    else:
        lines, do = h0_roadmap_move.archive(ctx, work, args.archive or None)
    print("\n".join(lines))
    if args.apply:
        do()
        print("done")
    else:
        print("dry run, nothing moved: add --apply to do it")
    return 0


def roadmap_fix(ctx, work, args):
    """`roadmap --fix`: where roadmap.md differs from the tasks; with --apply writes it and redraws the map."""
    lines = h0_roadmap.fix(ctx, work, args.apply)
    print("\n".join(lines) if lines else "roadmap.md matches the tasks")
    if lines and not args.apply and any("→" in ln for ln in lines):
        print("dry run, nothing written: add --apply to write these")
    if args.apply:
        try:
            for path in h0_roadmap_map.write(ctx, work):
                print(f"map: {path}")
        except Exception as e:  # noqa: BLE001
            print(f"roadmap map not rendered: {e}", file=sys.stderr)
    return 0


def cmd_roadmap(ctx, args):
    """`roadmap`: shows a work folder's roadmap, or moves, fixes, numbers or draws it, by flag.
    2 for --apply without --fix or -o without --map."""
    work = h0_roadmap.resolve_work(ctx, args.work) if args.work else None
    if args.move or args.archive is not None:
        return roadmap_move(ctx, work, args)
    if args.apply and not args.fix:
        print("--apply goes with --fix", file=sys.stderr)
        return 2
    if args.out and not args.map:
        print("-o goes with --map", file=sys.stderr)
        return 2
    if args.fix:
        return roadmap_fix(ctx, work, args)
    if args.next_id:
        if not work:
            raise Refused("--next-id needs the work folder")
        print(h0_roadmap.next_id(os.path.join(ctx, "work", work, "roadmap.md")))
        return 0
    if args.map:
        for path in h0_roadmap_map.write(ctx, work, args.out and os.path.abspath(args.out), args.lang):
            print(path)
        return 0
    v = h0_roadmap.view(ctx, work, args.all)
    print(json.dumps(v, indent=1, ensure_ascii=False) if args.json else h0_roadmap.text(v).rstrip("\n"))
    return 0


def cmd_answer(ctx, args):
    print("; ".join(answer(ctx, args.id, args.words)[2]))


def cmd_retry(ctx, args):
    print(f"{retry(ctx, args.id)['id']}: unblocked; its stage runs again")


def cmd_tested(ctx, args):
    """`tested`: records the user's hand test of a task and prints what comes next."""
    it, rec, nxt = tested(ctx, args.id, args.words)
    say = {"fix": f"{rec['bugs']} bug{'s' if rec['bugs'] != 1 else ''} noted; next: fix them, then test again",
           "make PR": f"works; next: send it (`h0-post.py send {it['id']} --mode draft`)",
           "merge": f"works; next: merge {(it.get('resources') or {}).get('branch') or 'its branch'}"}[nxt]
    print(f"{it['id']}: {say}")


def cmd_note(ctx, args):
    """`note`: records the user's note on a task (minutes, bugs, text) and prints what was read from it."""
    it, rec = note(ctx, args.id, args.words)
    got = [f"{rec['minutes']:g} min" if rec["minutes"] is not None else None,
           f"{rec['bugs']:g} bug{'s' if rec['bugs'] != 1 else ''}" if rec["bugs"] is not None else None, rec["text"]]
    print(f"noted for {it['id']}: " + "; ".join(x for x in got if x))


def cmd_auto(ctx, args):
    """`auto`: sets what starts and goes out by itself, per kind or for one PR, then prints the settings."""
    import h0_qitem
    if args.what and not args.state:
        raise Refused("say a level or a mode: h0-queue.py auto reviews prepare, h0-queue.py auto 4150 on --kind review")
    if args.what in ("reviews", "feedback"):
        h0_qitem.set_level(ctx, {"reviews": "review"}.get(args.what, args.what), args.state)
    elif args.what:
        try:
            pr = int(args.what.lstrip("#"))
        except ValueError:
            raise Refused(f"{args.what}: say reviews, feedback or a PR number") from None
        h0_qitem.set_mode(ctx, pr, args.state, args.kind)
    sm = h0_qitem.summary(ctx)
    if args.json:
        print(json.dumps(sm, ensure_ascii=False))
        return
    for k, word in (("review", "reviews"), ("feedback", "feedback"), ):
        print(f"{word}: {LEVEL_WORDS[sm['levels'][k]]}")
    for it in sm["items"]:
        print(f"PR #{it['pr']} ({it['kind']}): {it['mode']}" + (f", {it['rounds']} of {sm['cap']} rounds by itself"
                                                              if it["mode"] == "on" else ""))


def cmd_review_models(ctx, args):
    """`review-models`: sets or turns off the blind reviewers' models, then prints the current setting."""
    import h0_reviewmodel
    if args.pairs == ["off"]:
        h0_reviewmodel.set_models(ctx, off=True)
    elif args.pairs:
        kv = dict(p.split("=", 1) for p in args.pairs if "=" in p)
        if len(kv) != len(args.pairs) or set(kv) - {"primary", "secondary", "switch_at_pct"}:
            raise Refused("say primary=, secondary= or switch_at_pct=, or off")
        h0_reviewmodel.set_models(ctx, kv.get("primary"), kv.get("secondary"), kv.get("switch_at_pct"))
    sm = h0_reviewmodel.summary(ctx)
    if args.json:
        print(json.dumps(sm, ensure_ascii=False))
        return
    c = sm["current"]
    print("reviewers on the session's model (no review_models)" if not c else
          f"first pass on {c['primary']} until it reaches {c.get('switch_at_pct', 80)}%, then {c['secondary']}; "
          f"later rounds on {c['secondary']}")


MACHINE_CMDS = {"serve": cmd_serve, "projects": cmd_projects, "machine": cmd_machine}
CTX_CMDS = {"add": cmd_add, "tell": cmd_tell, "resolve": cmd_resolve, "remove": cmd_remove, "move": cmd_move, "clear": cmd_clear,
            "when": cmd_when, "limit": cmd_limit, "drain": cmd_drain, "pause": cmd_project_pause,
            "resume": cmd_project_pause, "list": cmd_list, "status": cmd_status, "summary": cmd_summary,
            "report": cmd_report, "roadmap": cmd_roadmap, "answer": cmd_answer, "retry": cmd_retry,
            "tested": cmd_tested, "note": cmd_note, "auto": cmd_auto, "review-models": cmd_review_models}


def main(argv):
    """Runs one command and returns its exit code: 1 refused, 2 no context or bad use, 4 not found."""
    args = parser().parse_args(argv)
    machine = MACHINE_CMDS.get(args.cmd) or (cmd_machine_pause if args.cmd in ("pause", "resume") and not args.project
                                            else None)
    if machine:
        try:
            rc = machine(args)
            return rc if isinstance(rc, int) else 0
        except (Refused, h0_machine.Refused) as e:
            print(f"refused: {e}", file=sys.stderr)
            return 1
    ctx = args.ctx and os.path.realpath(args.ctx) or h0_tbase.find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
        return 2
    try:
        rc = CTX_CMDS[args.cmd](ctx, args)
        return rc if isinstance(rc, int) else 0
    except (Refused, h0_tbase.Refused, h0_mailbox.Refused, h0_machine.Refused) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except h0_tbase.NotFound as e:
        print(e, file=sys.stderr)
        return 4
