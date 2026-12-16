"""h0 task state: one task.json per piece of work, changed only through this module.

    python3 -I h0-task.py [--ctx <_h0_context>] <command> ...

    create [<id>] --kind change|feedback|restack|investigate|research [--title T] [--issue N]
           [--pr N] [--work W] [--change <change id>] [--target S] [--lane L]
                     new task at stage `none`, status `needs-triage`. Folder: change
                     work/<W>/tasks/<id> (W defaults to the id; an existing task folder is
                     reused); feedback/restack <change dir>/{feedback,restack}/<change>-fb<N>
                     / -rs<N> (id generated from --change); investigate/research
                     work/<W>/tasks/<id>, or tasks/<id> without --work
    show <id>        one screen: stage, status, next stage, needs, resources, staleness, history
    show <id> --json the task, next stages and ladder (state, runs with tokens, usual tokens per run) for programs
    list             one line per task: id, kind, stage, status, target, lane
    get <id> <field>               a field (dotted for nested: risk.level, resources.branch)
    set <id> <field> <value> [--user] [--why W]
                     non-protected fields only. `lane` and `risk.level` only go up and
                     `areas` only grows, unless --user (then never below `risk.floor`);
                     `risk.floor` only goes up. A change task starts lean; full only on
                     request. --why is
                     appended to risk.why. Lists take JSON or a comma list
    start <id> <stage> [--mode interactive|auto] [--run <run id>] [--pid N] [--rounds N]
                     lock the task for one stage run: the stage must be the next one on the
                     kind's ladder (or the current one again), not past `target`, every
                     `needs` task at its target; status `running`. Hashes the stage's input
                     files and creates runs/<run>/. --pid (default $H0_SESSION_PID) is the
                     session that owns the lock: once that pid is dead the next start records
                     the run as failed and takes over. Without a pid, close a crashed run
                     with `end` (no result.json counts as failed)
    leftovers <id>   processes still running in the task's worktree (pid and command)
    end <id> <stage> [--result <result.json>]
                     reads runs/<run>/result.json (`outcome` done|blocked|failed|stopped,
                     optional `reason`, `question`, `partial`, `notes` (each one string; a
                     list is joined with "; "), `artifacts`
                     {read: [...], wrote: [...]}, `guard_block`, `suites_green`), runs the
                     stage's done check on outcome done, appends the history entry (h0
                     commit, input and output hashes), clears the lock and sets stage/status:
                     done check passed → stage moves; target reached → `waiting:user`, else
                     `ready`. Failed (or a failed done check) → `ready`, the second failure
                     in a row of that stage → `blocked:failed`
    rewind <id> <stage> --why W    go back so <stage> runs next (history outcome `rewound`)
    block <id> question|design|conflict|failed|needs [--question Q] [--partial P]
    unblock <id>
    gh <id> pr-posted|in-review|merged [--pr N | --commit SHA]
    sync-gh          what GitHub already says (h0_sync): a built change task gets the PR the user
                     opened for it (pr-posted), a review task whose review the user posted is done
    supersede <id> --by <task id> --why W
    drop <id> --why W
                     closes a task nobody will build (its issue was closed, fixed elsewhere, not
                     wanted): status done at its stage, `dropped` set to why, a history line
                     closes a task whose work another task carries on (a copy that was kept, a
                     redo): status done at its stage, `superseded_by` set, a history line with
                     why; lookups by issue skip it, and a task that needs it waits for its replacement
                     the GitHub stages by hand (sync-gh links PRs, merged stays the user's word): merged sets status `done` (and
                     closes its open feedback and restack tasks), the others `waiting:maintainer`; a project without a tracker marks merged
                     with the merge commit on the default branch
    next <id> [--rounds N]   the stage to run next toward the target (nothing at the target);
                     a self-check round repeats while its result.json says `again` and fewer
                     than N (default: the workflow's caps.self_check_rounds) rounds ran
    check <id> <stage>       the stage's done check on the files as they are, no state change;
                     exit 1 with the failures (h0-build reuses a stage whose check passes)
    stale <id>       stages whose inputs changed since they ran (outside any later stage),
                     and every later stage, or "nothing stale"; exit 0 either way (it is a
                     report, not a failure: an exit 1 made every chained command look failed)
    env <id>         KEY=value lines for h0-ctx.sh --task
    next-id <id | folder> D|Q|B|P
                     the next free id of that code for a task (or a review folder outside
                     any task): one past the highest of its counter (ids.json) and every
                     <code>-<n> in its text files outside runs/, under the folder's
                     .ids.lock, so parallel writers never share a number. Writers of
                     decisions (D), questions (Q), confirmed bugs (B) and review problems (P)
                     take their ids here instead of counting. A feedback or restack task
                     shares its change task's counters, so ids never collide between them
    relock-checks <id> --why W [--proof FILE]
                     the acceptance checks (checks/acceptance/) changed after refine: record
                     their new hash, who, why and the proof. Refine's `end` locks them; every
                     later stage's `end` (and a feedback or restack task's, against its change
                     task's checks) refuses when they changed since: the run is recorded failed
                     and the task blocked. Inside a stage run ($H0_STAGE set) only with --proof
                     in the task folder: a check-repair.md with a 'verdict: same' line naming each
                     changed file, or questions.md#Q-n answered by the user
                     (templates/acceptance-checks.md "A wrong check")
    redone <id> <Q-n> [--commit SHA]
                     a `redo` row is done (h0-queue.py answer adds them: a provisional answer
                     the user changed). While one waits, a stage that writes code (implement,
                     self-check, fix, restack) fails its done check, and a task past
                     implement runs a new self-check round next, even at its target

Only start, end, rewind, block, unblock, gh, supersede and drop change `stage` and `status`.
After end, rewind, block, unblock and gh, a change task's roadmap entry (work/<w>/roadmap.md, by the
task's `roadmap` id or its change id) gets its yaml `status` set from the task (todo,
in-progress, blocked, done; a dated `## Changes` line on done; h0_roadmap.sync_task) and, after
those and start, the feature's roadmap.html is rewritten (h0_roadmap_map.refresh; a failure is logged
to stderr and queue/writes.log, the transition stands). Every write holds
an flock on <task dir>/.task.lock and replaces task.json atomically (temp file + rename).
The context is --ctx, else found by walking up from the current directory, then next to the
main checkout of the current git repository.

Done checks (each stage's spec below) read task files; questions.md entries are
`## ` or `### ` sections, open while they say `blocks: yes` and their `Answer:` line is missing or empty.
`blocks: provisional` ones (the run applied A in its own commit and went on) never block.
Exit codes: 0 ok, 1 refused (illegal transition, failed check, stale), 2 usage, 4 no task.
"""

import argparse
import json
import os
import sys

from h0_tbase import (
    BLOCK_REASONS,
    CODES,
    GH_STAGES,
    KINDS,
    NotFound,
    Refused,
    find_ctx,
    get_path,
    load,
    next_id,
    task_dir,
)
from h0_tlife import (
    block,
    create,
    drop,
    end,
    gh_stage,
    leftovers,
    next_stage,
    probe,
    redone,
    relock_checks,
    rewind,
    set_field,
    stale,
    start,
    supersede,
    unblock,
)
from h0_tview import env_lines, list_tasks, show, show_json


def parser():
    """The command-line parser: one subcommand per task command in the module docstring."""
    p = argparse.ArgumentParser(prog="h0-task.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("id", nargs="?")
    c.add_argument("--kind", required=True, choices=KINDS)
    for opt in ("--title", "--work", "--change", "--target", "--lane"):
        c.add_argument(opt)
    c.add_argument("--issue", type=lambda s: int(s.lstrip("#")))
    c.add_argument("--pr", type=lambda s: int(s.lstrip("#")))
    for name in ("stale", "unblock", "env", "leftovers"):
        sub.add_parser(name).add_argument("id")
    sh = sub.add_parser("show")
    sh.add_argument("id")
    sh.add_argument("--json", action="store_true", help="for programs (h0-desk): the task, its next stages and its "
                    "ladder (each stage's state, runs with usage tokens, and what one run usually uses)")
    sub.add_parser("list")
    g = sub.add_parser("get")
    g.add_argument("id")
    g.add_argument("field")
    s = sub.add_parser("set")
    s.add_argument("id")
    s.add_argument("field")
    s.add_argument("value")
    s.add_argument("--user", action="store_true")
    s.add_argument("--why")
    st = sub.add_parser("start")
    st.add_argument("id")
    st.add_argument("stage")
    st.add_argument("--mode", default="interactive", choices=("interactive", "auto"))
    st.add_argument("--run")
    st.add_argument("--pid", type=int)
    st.add_argument("--rounds", type=int)
    e = sub.add_parser("end")
    e.add_argument("id")
    e.add_argument("stage")
    e.add_argument("--result")
    r = sub.add_parser("rewind")
    r.add_argument("id")
    r.add_argument("stage")
    r.add_argument("--why", required=True)
    nx = sub.add_parser("next")
    nx.add_argument("id")
    nx.add_argument("--rounds", type=int, default=None)
    ck = sub.add_parser("check")
    ck.add_argument("id")
    ck.add_argument("stage")
    sub.add_parser("sync-gh")
    gs = sub.add_parser("gh")
    gs.add_argument("id")
    gs.add_argument("stage", choices=GH_STAGES)
    gs.add_argument("--pr", type=lambda s: int(s.lstrip("#")))
    gs.add_argument("--commit", help="merge commit on the default branch, for a project without a tracker")
    su = sub.add_parser("supersede")
    su.add_argument("id")
    su.add_argument("--by", required=True)
    su.add_argument("--why", required=True)
    dr = sub.add_parser("drop")
    dr.add_argument("id")
    dr.add_argument("--why", required=True)
    ni = sub.add_parser("next-id")
    ni.add_argument("id")
    ni.add_argument("code", choices=CODES)
    rl = sub.add_parser("relock-checks")
    rl.add_argument("id")
    rl.add_argument("--why", required=True)
    rl.add_argument("--proof")
    rd = sub.add_parser("redone")
    rd.add_argument("id")
    rd.add_argument("question")
    rd.add_argument("--commit")
    b = sub.add_parser("block")
    b.add_argument("id")
    b.add_argument("reason", choices=BLOCK_REASONS)
    b.add_argument("--question")
    b.add_argument("--partial")
    return p


def cmd_show(ctx, d, a):
    print(json.dumps(show_json(ctx, d), ensure_ascii=False, indent=1) if a.json else show(ctx, d))


def cmd_get(ctx, d, a):
    v = get_path(load(d), a.field)
    print(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))


def cmd_start(ctx, d, a):
    task = start(ctx, d, a.stage, a.mode, a.run, a.pid, a.rounds)
    print(os.path.join(d, "runs", task["lock"]["run"]))


def cmd_end(ctx, d, a):
    """Ends a stage and prints the task's stage and status; returns 1 when the stage ended failed."""
    task, fails = end(ctx, d, a.stage, a.result)
    for f in fails:
        print(f"done check: {f}", file=sys.stderr)
    print(f"{task['id']}: stage {task['stage']}, status {task['status']}")
    return 1 if task["history"][-1]["outcome"] == "failed" else 0


def cmd_next(ctx, d, a):
    """Prints the next stage to run; prints nothing when none is left."""
    nxt = next_stage(d, rounds=a.rounds)
    if nxt:
        print(nxt)


def cmd_check(ctx, d, a):
    """Prints the stage's failed done checks without changing state; returns 1 when any fails."""
    fails = probe(ctx, d, a.stage)
    for f in fails:
        print(f"done check: {f}")
    return 1 if fails else 0


def cmd_rewind(ctx, d, a):
    task = rewind(d, a.stage, a.why)
    print(f"{task['id']}: stage {task['stage']}, next {a.stage}")


def cmd_leftovers(ctx, d, a):
    for pid, cmd in leftovers(d):
        print(f"{pid} {cmd}")


def cmd_relock(ctx, d, a):
    task = relock_checks(d, a.why, a.proof)
    print(f"{task['id']}: acceptance checks locked {task['acceptance']['hash']} by {task['acceptance']['by']}")


def cmd_supersede(ctx, d, a):
    task = supersede(ctx, d, a.by, a.why)
    print(f"{task['id']}: done, superseded by {task['superseded_by']}")


def cmd_drop(ctx, d, a):
    task = drop(d, a.why)
    print(f"{task['id']}: done, dropped: {task['dropped']}")


def cmd_gh(ctx, d, a):
    task = gh_stage(d, a.stage, a.pr, a.commit)
    print(f"{task['id']}: stage {task['stage']}, status {task['status']}")


def cmd_stale(ctx, d, a):
    """Prints the stale stages and why each file made them stale, or `nothing stale`."""
    stages, why = stale(d)
    if not stages:
        print("nothing stale")
        return 0
    print("stale: " + ", ".join(stages))
    for f, w in why.items():
        print(f"  {f} {w}")
    return 0


def cmd_create(ctx, a):
    d = create(ctx, a.id, a.kind, a.title, a.issue, a.pr, a.work, a.change, a.target, a.lane)
    print(os.path.join(d, "task.json"))


def cmd_sync_gh(ctx, a):
    """Brings tasks up to what GitHub already says and prints what changed; problems go to stderr."""
    import h0_sync
    problems = []
    print("\n".join(h0_sync.sync(ctx, problems=problems)) or "nothing to sync")
    for x in problems:
        print(x, file=sys.stderr)


PROJECT_CMDS = {"create": cmd_create, "list": lambda ctx, a: print(list_tasks(ctx)), "sync-gh": cmd_sync_gh}
TASK_CMDS = {"show": cmd_show, "next-id": lambda ctx, d, a: print(next_id(d, a.code)),
             "env": lambda ctx, d, a: print(env_lines(ctx, d)), "get": cmd_get,
             "set": lambda ctx, d, a: set_field(d, a.field, a.value, a.user, a.why), "start": cmd_start,
             "end": cmd_end, "next": cmd_next, "check": cmd_check, "rewind": cmd_rewind,
             "block": lambda ctx, d, a: block(d, a.reason, a.question, a.partial),
             "unblock": lambda ctx, d, a: unblock(d), "leftovers": cmd_leftovers,
             "redone": lambda ctx, d, a: redone(d, a.question, a.commit), "relock-checks": cmd_relock,
             "supersede": cmd_supersede, "drop": cmd_drop, "gh": cmd_gh, "stale": cmd_stale}


def main(argv):
    """Runs one command; returns the exit code (0 ok, 1 refused, 2 no _h0_context, 4 no task)."""
    a = parser().parse_args(argv)
    if a.cmd == "next-id" and os.path.isdir(a.id):
        print(next_id(os.path.abspath(a.id), a.code))
        return 0
    ctx = a.ctx and os.path.realpath(a.ctx) or find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
        return 2
    try:
        if a.cmd in PROJECT_CMDS:
            rc = PROJECT_CMDS[a.cmd](ctx, a)
        else:
            rc = TASK_CMDS[a.cmd](ctx, task_dir(ctx, a.id), a)
        return rc if isinstance(rc, int) else 0
    except NotFound as e:
        print(e, file=sys.stderr)
        return 4
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
