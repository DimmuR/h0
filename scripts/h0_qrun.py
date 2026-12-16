"""The always-on queue loop: picking what may start, dispatching stage sessions, reaping them, notices and upkeep."""

import contextlib
import datetime
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time

import h0_ghwatch
import h0_machine
import h0_mailbox
import h0_platform
import h0_qauto
import h0_qitem
import h0_qsend
import h0_tbase
import h0_tlife
import h0_today_hook
from h0_qbase import (
    DEFAULT_CONFIG,
    H0,
    HERE,
    LANES,
    REPORT,
    Refused,
    base_of,
    depth,
    first_line,
    hm,
    label,
    load_backlog,
    load_config,
    load_task,
    model_of,
    next_stage,
    overlap,
    pool,
    profile_conf,
    qdir,
    read_json,
    reads_skill,
    samples,
    skill_md,
    stage_class,
    stage_row,
    ts,
    when_text,
    write_json,
)
from h0_qcost import cap_tokens, estimate, limit_pause, run_cap
from h0_qquestions import blocking_questions, letter, q_field
from h0_qsummary import summary

LIMIT = re.compile(r"usage limit|hit your limit|limit reached|rate.?limit", re.I)


PICKABLE = ("ready", "needs-triage", "waiting:user")
SETUP_FAILED = "resources could not be set up (see queue.log)"
SETUP_RETRY_S = 600
SERVE_LOCK = "serve.lock"


def parent_blocked(ctx, task):
    """The status of the task's parent when that parent is blocked, else None."""
    p = task.get("parent")
    if not p or not isinstance(p, str):
        return None
    try:
        _, it = load_task(ctx, p)
    except h0_tbase.NotFound:
        return None
    return it["status"] if it["status"].startswith("blocked:") else None


def candidates(ctx, cfg, backlog, running=()):
    """Backlog rows in pick order: (id, dir, task, next stage, why not ready or None)."""
    rows = []
    for idx, entry in enumerate(backlog["tasks"]):
        try:
            rows.append(candidate(ctx, cfg, idx, entry["id"], running))
        except Exception as e:  # noqa: BLE001 - one task that can't be read never stops the others
            rows.append(((9, 0), entry["id"], None, None, None, f"can't be read: {type(e).__name__}: {e}"))
    rows.sort(key=lambda r: r[0])
    return [r[1:] for r in rows]


def candidate(ctx, cfg, idx, iid, running):
    """One backlog row: (sort key, id, dir, task, next stage, why not ready or None)."""
    try:
        d, task = load_task(ctx, iid)
    except h0_tbase.NotFound as e:
        return ((9, 0), iid, None, None, None, str(e))
    st = task["status"]
    if iid not in running and st == "done":
        return ((depth(ctx, task), idx), iid, d, task, None, "done")
    nxt = next_stage(d, task, cfg)
    why = None
    if iid in running:
        why = "running"
    elif st.startswith("blocked:"):
        why = st
    elif st == "running":
        lk = task.get("lock") or {}
        why = f"running elsewhere (run {lk.get('run')}, pid {lk.get('pid')})"
    elif nxt is None:
        why = f"at target {task['target']}" if st != "waiting:maintainer" else st
    elif st not in PICKABLE:
        why = st
    else:
        unmet = h0_tbase.needs_unmet(ctx, task)
        pb = parent_blocked(ctx, task)
        when = task.get("when") or {}
        now_s = ts()
        if unmet:
            why = "waits for " + ", ".join(unmet)
        elif pb:
            why = f"parent {task['parent']} is {pb}"
        elif when.get("start") and now_s < when["start"]:
            why = f"starts at {when_text(when['start'])}"
        elif when.get("stop") and now_s >= when["stop"]:
            why = (f"stopped at its stop time {when_text(when['stop'])} "
                   f"(`h0-queue.py when {iid} --stop none` lets it go on)")
    return ((depth(ctx, task), idx), iid, d, task, nxt, why)


def proc_children():
    """{pid: [child pids]} of every process on the machine."""
    import h0_platform
    kids = {}
    for pid, ppid, _, _, _ in h0_platform.procs():
        kids.setdefault(ppid, []).append(pid)
    return kids


def descendants(pid):
    """Every process under pid: children, their children and so on."""
    kids, out, todo = proc_children(), [], [pid]
    while todo:
        p = todo.pop()
        for c in kids.get(p, ()):
            out.append(c)
            todo.append(c)
    return out


def signal_all(pids, sig):
    """Sends sig to each pid; ones already gone or not ours are skipped."""
    for p in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(p, sig)


class Dispatch:
    """One running stage session: its task, stage, run, process, estimates and why it was stopped."""
    def __init__(self, task_id, d, task, stage, run, run_dir, proc, est_min, est_tokens, cls, stack):
        self.id, self.dir, self.task, self.stage, self.run, self.run_dir = task_id, d, task, stage, run, run_dir
        self.proc, self.est_min, self.est_tokens, self.cls, self.stack = proc, est_min, est_tokens, cls, stack
        self.start = time.time()
        self.stopped = None
        self.ctx = None
        self.push = None

    def used(self):
        """Tokens the run has used: its final count, else the last reading, else 0."""
        final, used = cap_tokens(self.run_dir)
        return final if final is not None else (used or 0)


class Night:
    """A project's queue log for one day (runs/<date>/): queue.log and run.json, with this process's run in it."""
    def __init__(self, ctx, night, cfg):
        """Opens the day's folder and run.json and adds a new run record for this process."""
        self.ctx, self.cfg, self.night = ctx, cfg, night
        self.dir = qdir(ctx, "runs", night)
        os.makedirs(self.dir, exist_ok=True)
        self.state = read_json(os.path.join(self.dir, "run.json")) or {"night": night, "runs": []}
        self.run = {"started": ts(), "ended": None, "pid": os.getpid(), "dispatches": [], "not_reached": {},
                    "stopped_by": None, "tokens": 0}
        self.state["runs"].append(self.run)

    def log(self, event, text=""):
        """Appends a timestamped event line to the day's queue.log."""
        with open(os.path.join(self.dir, "queue.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts()} {event} {text}".rstrip() + "\n")

    def save(self):
        """Writes this process's run into the day's run.json, keeping the runs other queue processes (a second
        `drain --only`) wrote there meanwhile."""
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, "run.json")
        with open(os.path.join(self.dir, ".run.lock"), "a", encoding="utf-8") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            state = read_json(path) or {"night": self.night, "runs": []}
            me = (self.run["pid"], self.run["started"])
            mine = [i for i, r in enumerate(state["runs"]) if (r.get("pid"), r.get("started")) == me]
            if mine:
                state["runs"][mine[0]] = self.run
            else:
                state["runs"].append(self.run)
            self.state = state
            write_json(path, state)


def new_run_id(d, stage):
    """A run id for the stage from the time now, numbered when that folder exists already."""
    base = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S") + "-" + stage.replace(":", "-")
    run, n = base, 1
    while os.path.exists(os.path.join(d, "runs", run)):
        n += 1
        run = f"{base}-{n}"
    return run


def fill(text, values):
    """The text with every {key} replaced by its value."""
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def errand_session(ctx, cfg, now_=None):
    """The errand session the next errand continues: its id while the last errand ended well, less than
    `errand_resume_s` ago, and the session has run fewer than `errand_max_runs` errands; else None (a fresh one)."""
    st = read_json(qdir(ctx, "errand-session.json")) or {}
    fresh = (now_ or time.time()) - (st.get("ended") or 0) < cfg.get("errand_resume_s", 300)
    if st.get("session") and st.get("ok") and fresh and (st.get("runs") or 0) < cfg.get("errand_max_runs", 10):
        return st["session"]
    return None


def errand_ended(ctx, run_dir, ok):
    """Keeps the session an errand ran in (its cap.log's first line), so the next one may continue it."""
    sid = None
    with contextlib.suppress(OSError), open(os.path.join(run_dir, "cap.log"), encoding="utf-8") as f:
        m = re.search(r"session ([0-9a-f-]{36})", f.readline())
        sid = m and m.group(1)
    path = qdir(ctx, "errand-session.json")
    st = read_json(path) or {}
    runs = (st.get("runs") or 0) + 1 if sid and sid == st.get("session") and st.get("ok") else 1
    write_json(path, {"session": sid, "ended": time.time(), "runs": runs, "ok": bool(ok and sid)})


def _hook(script, *args):
    """A command hook entry that runs one of h0's scripts with these arguments."""
    return {"type": "command", "command": " ".join([shlex.quote(sys.executable), "-I",
                                                    shlex.quote(os.path.join(HERE, script)), *args])}


GUARD_SETTINGS = json.dumps({"hooks": {
    "PreToolUse": [{"matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit", "hooks": [_hook("queue_guard.py")]}],
    "PostToolUse": [{"matcher": "*", "hooks": [_hook("run_clock.py", "tick")]}],
    "Stop": [{"hooks": [_hook("run_clock.py", "stop")]}]}})


def stage_command(cfg, ctx, task, d, stage, run, run_dir, deadline, cap, resume=None):
    """The command line that runs one stage session: the configured command with the stage's values
    filled in, the queue's guard hooks added, and the errand session to resume when given."""
    base = base_of(stage)
    skill = stage_row(cfg, task["kind"], base)["skill"]
    values = {"h0": H0, "ctx": ctx, "main": os.path.dirname(ctx), "task": task["id"], "task_dir": d,
              "stage": stage, "run": run, "run_dir": run_dir, "skill": skill,
              "skill_md": skill_md(cfg, task["kind"], base), "model": model_of(cfg, task["kind"], base),
              "deadline": deadline, "cap": cap, "kind": task["kind"], "target": task["target"]}
    if task["kind"] == "job":
        job = task.get("job") or {}
        values.update(skill=job["skill"], skill_md=os.path.join(H0, "skills", job["skill"], "SKILL.md"),
                      job_args=job.get("args") or "")
        key = "errand_resume_prompt" if resume else "job_prompt"
        values["prompt"] = fill(cfg.get(key) or DEFAULT_CONFIG[key], values)
    else:
        values["prompt"] = fill(cfg["prompt"], values)
    cmd = [fill(a, values) for a in cfg["command"]]
    at = next((i for i, a in enumerate(cmd) if os.path.basename(a) == "claude"), None)
    if at is not None:
        cmd[at + 1:at + 1] = ["--settings", GUARD_SETTINGS]
    if resume and "--" in cmd and "token-cap.py" in " ".join(cmd[:cmd.index("--")]):
        cmd[cmd.index("--"):cmd.index("--")] = ["--resume", resume]
    return cmd


def clock_counts(run_dir):
    """What the run clock showed (run_clock.py): ticks shown and finish nudges, for the sample row."""
    c = read_json(os.path.join(run_dir, "clock.json")) or {}
    return {"clock_ticks": len(c.get("shown") or []), "finish_nudges": c.get("nudges") or 0}


def append_sample(ctx, row):
    """Appends one finished run's row to the project's metrics/stage-runs.jsonl, under a lock."""
    path = os.path.join(ctx, "metrics", "stage-runs.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def memory_short(cfg, booting, stacks):
    """Why a stage that starts a dev stack can't start now, else None: it needs `stack_gb` free
    (a stack was measured at up to 6.5 GB), and each stack still booting takes its share of
    what is free now. Without a memory reading: one stack at a time."""
    need = cfg["stack_gb"]
    if not need:
        return None
    avail = h0_platform.available_gb()
    if avail is None:
        return "memory: unknown here, one dev stack at a time" if stacks else None
    left = avail - need * booting
    if left < need:
        return f"memory: {max(left, 0):.0f} GB free, a dev stack needs {need} GB"
    return None


def running_areas(ctx, running):
    """[(areas, id, parent)] of the project's tasks that run now: this queue's stages, and any other task
    whose status is running and whose session still lives (a session run by hand, which is in no backlog)."""
    found = [(r.task.get("areas") or [], r.id, r.task.get("parent")) for r in running.values()]
    for d in h0_tbase.all_task_dirs(ctx):
        try:
            task = h0_tbase.load(d)
        except (OSError, ValueError):
            continue
        if task.get("status") != "running" or task.get("id") in running or not task.get("areas"):
            continue
        if h0_tlife.lock_alive(task.get("lock") or {}) is not False:
            found.append((task["areas"], task["id"], task.get("parent")))
    return found


def plan_pass(ctx, cfg, backlog, running, limits, rows, now_, only=None, gate=None):
    """One picking pass over one project: [(id, dir, task, stage, est_min, est_tokens, cls, stack, src)] that
    may start by this project's slots and areas, and {id: why} skipped. `running`: this project's; `only`:
    the task ids a `drain --only` runs (the others neither start nor take a slot); `gate(task, stage, stack)`:
    why that task alone can't start now, checked before it takes a slot."""
    starts, skipped = [], {}
    busy = {p: sum(1 for r in running.values() if pool(r.cls) == p) for p in LANES}
    areas = running_areas(ctx, running)
    for iid, d, task, stage, why in candidates(ctx, cfg, backlog, running):
        if only and iid not in only:
            continue
        if why:
            skipped[iid] = why
            continue
        base = base_of(stage)
        est_min, est_tok, src = estimate(cfg, rows, task["kind"], base, task.get("lane"))
        clash = [rid for a, rid, parent in areas
                 if overlap(task.get("areas") or [], a) and parent != iid and task.get("parent") != rid]
        if clash:
            skipped[iid] = f"areas overlap running {', '.join(clash)}"
            continue
        if reads_skill(cfg) and not os.path.isfile(skill_md(cfg, task["kind"], base)):
            skipped[iid] = f"no skill: {stage} runs {skill_md(cfg, task['kind'], base)}, which does not exist"
            continue
        cls = stage_class(task, base, cfg)
        stack = cls != "light" and (base in cfg["stack_stages"] or (base == "refine" and bool(task.get("source"))))
        held = gate and gate(task, stage, stack)
        if held:
            skipped[iid] = held
            continue
        if busy[pool(cls)] >= limits[pool(cls)]:
            name = pool(cls)
            holders = ", ".join(sorted(r.id for r in running.values() if pool(r.cls) == pool(cls))) or "another task"
            skipped[iid] = (f"slot: this project takes no {name} ({name} 0 at once)" if not limits[pool(cls)] else
                            f"slot: waits for a free {name} slot ({limits[pool(cls)]} at a time; {holders} runs)")
            continue
        busy[pool(cls)] += 1
        areas.append((task.get("areas") or [], iid, task.get("parent")))
        starts.append((iid, d, task, stage, est_min, est_tok, cls, stack, src))
    return starts, skipped


def slots(cfg):
    """How many review, work and errand stages this project runs at once (its stages.json `slots`, default 1 each)."""
    got = cfg.get("slots") or {}
    return {lane: int(got.get(lane, 1)) for lane in LANES}


def recover(ctx, night, backlog):
    """Closes the locks of queued tasks whose queue process is gone, logging what each became."""
    for entry in backlog["tasks"]:
        try:
            recover_one(ctx, night, entry["id"])
        except h0_tbase.NotFound:
            continue
        except h0_tbase.Refused as e:
            night.log("recover", f"{entry['id']}: {e}")
        except Exception as e:  # noqa: BLE001 - one task that can't be read never stops the others
            night.log("recover", f"{entry['id']}: can't be read: {type(e).__name__}: {e}")


def recover_one(ctx, night, iid):
    """Closes one queued task's lock when its queue process is gone, logging what the task became."""
    d, task = load_task(ctx, iid)
    lk = task.get("lock")
    it = h0_tlife.close_dead_lock(ctx, d, f"queue process {(lk or {}).get('pid')} gone; closed by the next run")
    if it:
        night.log("recover", f"{iid} {lk['stage']} run {lk['run']}: pid {lk['pid']} gone → {it['status']}")


def running_pid(ctx):
    """The pid of the queue that serves this project now: a `drain` of it, else the machine's queue
    when this project is one of its projects; else None."""
    with contextlib.suppress(OSError, ValueError):
        with open(qdir(ctx, "run.pid"), encoding="utf-8") as f:
            pid = int(f.read().strip())
        if pid != os.getpid() and h0_tbase.pid_alive(pid):
            return pid
    st = h0_machine.service_state()
    if st["state"] in ("running", "stuck") and os.path.realpath(ctx) in h0_machine.projects():
        return st["pid"]
    return None


def project_upkeep(ctx, n):
    """Once per project and day: the memory watchdog for its worktrees, and the repo map's git-only
    sections rebuilt when stale (seconds, no model); a stale written summary is only noted."""
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "h0-resources.py"), "--ctx", ctx, "watchdog"],
                       cwd=os.path.dirname(ctx), capture_output=True, text=True, check=False)
    n.log("watchdog", f"rc {r.returncode} {(r.stdout or r.stderr).strip()[-160:]}")
    mp = os.path.join(ctx, "project", "map")
    if not os.path.isdir(mp):
        return
    main, prof = os.path.dirname(ctx), os.path.join(ctx, "project", "profile.md")
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "repo_map.py"), "check", main, "--out", mp,
                        "--profile", prof], capture_output=True, text=True, check=False)
    if r.returncode not in (0, 1):
        n.log("repo-map", f"check failed: rc {r.returncode} {(r.stderr or r.stdout).strip()[-160:]}")
    stale = [ln.split()[1] for ln in r.stdout.splitlines() if ln.startswith("stale ") and len(ln.split()) > 1]
    git_only = [x for x in stale if x in ("territory", "contributors")]
    if git_only:
        b = subprocess.run([sys.executable, "-I", os.path.join(HERE, "repo_map.py"), "build", main, "--out", mp,
                            "--profile", prof, "--sections", ",".join(git_only)], capture_output=True, text=True, check=False)
        n.log("repo-map", f"rebuilt {','.join(git_only)}: rc {b.returncode}")
    if "synthesis" in stale:
        n.log("repo-map", "the written summary is stale: run /h0-init map in a session")


def stop_leftovers(ctx, run_dir, n):
    """After a stage: what its run's manifest (created.txt) lists and it left running: stacks still up, and
    test runners (the profile's resources.watchdog_pattern) inside its worktrees. Tasks keep their own."""
    path = os.path.join(run_dir, "created.txt")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        rows = [ln.split("\t", 1) for ln in f.read().splitlines() if "\t" in ln and not ln.startswith("#")]
    conf = profile_conf(ctx)
    stack = str(((conf.get("stack") or {}).get("script")) or "").replace("<CTX>", ctx)
    if stack and os.access(stack, os.X_OK):
        for name in sorted({v.strip() for k, v in rows if k == "stack"}):
            st = subprocess.run([stack, "status", name], capture_output=True, text=True, env=dict(os.environ, H0=H0), check=False)
            if "STATUS=running" in st.stdout:
                r = subprocess.run([stack, "stop", name], capture_output=True, text=True, env=dict(os.environ, H0=H0), check=False)
                n.log("leftover", f"stopped stack {name}: rc {r.returncode}")
    pattern = ((conf.get("resources") or {}).get("watchdog_pattern")) or "pytest|vitest|jest"
    wts = sorted({v.strip() for k, v in rows if k == "worktree"})
    if wts:
        for pid, cwd in h0_platform.kill_runners(wts, pattern):
            n.log("leftover", f"killed test runner {pid} in {cwd}")


class Served:
    """One project the queue serves: its config, today's log (runs/<date>/) and what it already logged."""

    def __init__(self, ctx):
        self.ctx, self.cfg, self.night, self.logged, self.recovered = ctx, load_config(ctx), None, {}, False
        self.day_name = None
        self.upkeep = False
        self.setup_retry = {}

    def day(self, name=None):
        """The project's log for today (or the fixed day), opening a new one and running the day's upkeep
        when the day changed."""
        today = name or self.day_name or datetime.date.today().isoformat()
        if self.night is None or self.night.night != today:
            held = []
            if self.night:
                held = self.night.run.pop("held_alerts", None) or []
                self.night.run["ended"] = ts()
                self.night.save()
            self.night = Night(self.ctx, today, self.cfg)
            if held:
                self.night.run["held_alerts"] = held
            self.night.run.update({"limits": slots(self.cfg), "until": None})
            self.logged = {}
            if self.upkeep:
                with contextlib.suppress(Exception):
                    project_upkeep(self.ctx, self.night)
        return self.night


def note_skips(n, logged, skipped):
    """Records why each task was not started in the day's run; logs a reason only when it changed."""
    for iid, why in skipped.items():
        if why == "running":
            n.run["not_reached"].pop(iid, None)
            continue
        key = why.split(":")[0].split(" (")[0]
        if logged.get(iid) != key and not why.startswith("running"):
            n.log("skip", f"{iid}: {why}")
            logged[iid] = key
        n.run["not_reached"][iid] = why


def missing_program(cfg):
    """Why no stage of this project can start: the program its stage command runs (the one after token-cap's
    `--`, else the first word) is not found on the queue's PATH; else None."""
    cmd = cfg.get("command") or []
    program = cmd[cmd.index("--") + 1] if "--" in cmd[:-1] else cmd[0] if cmd else ""
    if not program or "{" in program or shutil.which(program):
        return None
    return (f"`{program}` not found on the queue's PATH ({os.environ.get('PATH', '')}): install it, or start the "
            "queue from a shell whose PATH finds it (cron: add a PATH= line)")


def order_key(backlog, start, rank):
    """Machine-wide order for what is shared (memory, stacks, usage): the earliest start time first (the
    task's own start, else when it was added), then the project's queue order."""
    iid, task = start[0], start[2]
    row = next((r for r in backlog["tasks"] if r["id"] == iid), {})
    return ((task.get("when") or {}).get("start") or row.get("added") or "", rank)


class Loop:
    """One queue process: the projects it serves, the stages it runs, and what holds new ones."""

    def __init__(self, ctxs, drain, day, only):
        self.ctxs, self.drain, self.day, self.only = ctxs, drain, day, set(only) if only else None
        self.pid, self.started = os.getpid(), ts()
        self.pidfile = "run.pid" if not self.only else f"run-{day or self.pid}.pid"
        self.served, self.running, self.auto_next = {}, {}, {}
        self.reading, self.reading_at, self.limit_until, self.ticks = None, 0.0, 0.0, 0
        self.lockf = None

    def claim(self):
        """Refuses when another queue serves these projects; a drain marks each project with its pid file.
        The machine's queue holds its lock file for as long as it runs and beats at once, so a second one
        started during the first one's first pass refuses too."""
        if not self.drain:
            os.makedirs(h0_machine.state_dir(), exist_ok=True)
            self.lockf = open(os.path.join(h0_machine.state_dir(), SERVE_LOCK), "a", encoding="utf-8")  # noqa: SIM115
            try:
                fcntl.flock(self.lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.release()
                raise Refused("this machine's queue runs already (it holds its lock)") from None
            st = h0_machine.service_state()
            if st["state"] in ("running", "stuck") and st["pid"] != self.pid:
                self.release()
                raise Refused(f"this machine's queue runs already (pid {st['pid']})")
            h0_machine.beat(self.pid, self.started, [], DEFAULT_CONFIG["tick_s"])
            return
        for c in self.ctxs:
            going = None if self.only else running_pid(c)
            if going:
                raise Refused(f"a queue serves {c} already (pid {going})")
            os.makedirs(qdir(c), exist_ok=True)
            with open(qdir(c, self.pidfile), "w", encoding="utf-8") as f:
                f.write(str(self.pid))

    def release(self):
        """Closes the machine queue's lock file, letting another queue start."""
        if self.lockf:
            self.lockf.close()
            self.lockf = None

    def projects(self):
        """The projects this loop serves now (given ones, else the machine's list), new ones set up."""
        ctx_list = list(self.ctxs) if self.ctxs else h0_machine.projects()
        for c in ctx_list:
            if c not in self.served:
                sv = self.served[c] = Served(c)
                sv.day_name = self.day
                sv.upkeep = not self.drain and sv.cfg.get("upkeep", True)
        return ctx_list

    def tick_s(self):
        """Seconds between ticks: the shortest of the served projects' tick_s."""
        return min((sv.cfg["tick_s"] for sv in self.served.values()), default=DEFAULT_CONFIG["tick_s"])

    AUTO_EVERY_S = 1800

    def watch_github(self, ctx_list):
        """New GitHub notifications on a project's repo: its day page reads GitHub again now, not at its
        next periodic full run, and a project with `auto_github` on (or a PR on auto by itself) queues what GitHub asks of the user
        (h0_qauto; also every 30 minutes, since a notification can be missed). Never fails the loop."""
        try:
            changed = h0_ghwatch.poll() or set()
            import h0_today
            now = time.time()
            for c in ctx_list:
                kind, repo = h0_today.profile_tracker(c)
                if kind != "github":
                    continue
                if repo in changed and h0_ghwatch.refresh(c):
                    self.served[c].day().log("github", f"new activity on {repo}: day page reads GitHub again")
                auto = h0_qauto.settings(c)
                due = now >= self.auto_next.get(c, 0)
                if (auto["feedback"] or auto["reviews"] or h0_qitem.modes(c)) and (repo in changed or due) \
                        and not self.drain:
                    self.auto_next[c] = now + self.AUTO_EVERY_S
                    h0_qauto.scan(c, self.served[c].day().log)
        except Exception:  # noqa: BLE001 - the queue keeps running whatever GitHub does
            return

    def reap_finished(self):
        """Reaps every stage session that has ended; one stopped by the usage limit holds new stages
        for the configured pause."""
        for key in [k for k, r in self.running.items() if r.proc.poll() is not None]:
            disp = self.running.pop(key)
            sv = self.served[disp.ctx]
            n = sv.day()
            reap(disp.ctx, n, disp)
            if disp.stopped == "usage limit":
                self.limit_until = time.time() + sv.cfg["usage_pause_min"] * 60
                n.log("limit", f"{disp.id} {disp.stage} hit the account usage limit: no new stage until "
                               f"{hm(self.limit_until)}")

    def stop_all(self, why):
        """Stops every running stage session (term, then kill after the grace time) and reaps them."""
        for disp in self.running.values():
            n = self.served[disp.ctx].day()
            if not disp.stopped:
                disp.stopped = "signal"
                n.log("kill", f"{disp.id} {disp.stage} run {disp.run}: {why}")
                terminate(disp, self.served[disp.ctx].cfg["kill_grace_s"])
        for disp in list(self.running.values()):
            reap(disp.ctx, self.served[disp.ctx].day(), disp)
        self.running.clear()

    def propose(self, ctx_list, mhold, now_):
        """What may start now, in start order across projects: [(order key, ctx, start)]; skips are logged."""
        proposals = []
        for rank_p, c in enumerate(ctx_list):
            sv = self.served[c]
            sv.cfg = load_config(c)
            n = sv.day()
            if not sv.recovered:
                n.log("serve", f"pid {self.pid} serves this project"
                               + (" (drain)" if self.drain else f" with {len(ctx_list)} projects"))
                recover(c, n, load_backlog(c))
                sv.recovered = True
            backlog = load_backlog(c)
            here = {k[1]: r for k, r in self.running.items() if k[0] == c}
            ppause = None if self.drain else h0_machine.paused(c)
            hold = mhold["text"] if mhold else f"project paused: {ppause['why']}" if ppause else missing_program(sv.cfg)
            if hold:
                starts, skipped = [], {row[0]: row[4] or hold for row in candidates(c, sv.cfg, backlog, here)}
            else:
                starts, skipped = plan_pass(c, sv.cfg, backlog, here, slots(sv.cfg), samples(c), now_, self.only,
                                            lambda t, s, stack, sv=sv: self.held(sv, t, s, stack, now_))
            if self.only:
                skipped = {k: v for k, v in skipped.items() if k in self.only}
                starts = [st_ for st_ in starts if st_[0] in self.only]
            for idx, st_ in enumerate(starts):
                proposals.append((order_key(backlog, st_, (rank_p, idx)), c, st_))
            before = dict(n.run["not_reached"])
            note_skips(n, sv.logged, skipped)
            if n.run["not_reached"] != before:
                h0_today_hook.nudge(qdir(c))
        return sorted(proposals, key=lambda p: p[0])

    def held(self, sv, task, stage, stack, now_):
        """Why this task alone can't start now: its resources failed to set up lately, its model is over its
        weekly threshold, or no memory for the dev stack it starts; else None."""
        retry = sv.setup_retry.get(task["id"])
        if retry and now_ < retry:
            return f"{SETUP_FAILED}, tried again at {hm(retry)}"
        return self.over_usage(sv.cfg, task, stage) or (self.memory_hold(sv.cfg, now_) if stack else None)

    def memory_hold(self, cfg, now_):
        """Why a stage that starts a dev stack can't start beside the stacks running now, naming who holds them;
        else None."""
        boot_s = DEFAULT_CONFIG["stack_boot_min"] * 60
        booting = sum(1 for r in self.running.values() if r.stack and now_ - r.start < boot_s)
        short_mem = memory_short(cfg, booting, sum(1 for r in self.running.values() if r.stack))
        if not short_mem:
            return None
        holders = sorted(f"{os.path.basename(os.path.dirname(r.ctx))}:{r.id}" for r in self.running.values() if r.stack)
        return short_mem + (f" ({', '.join(holders)} hold stacks)" if holders else "")

    def over_usage(self, cfg, task, stage):
        """Why a stage can't start because the weekly usage is over its threshold, else None.
        Rereads usage when the last reading is too old; a drain never checks it."""
        provider = None if self.drain else cfg.get("provider")
        if not provider:
            return None
        max_age = h0_machine.settings().get("usage_max_age_s", 900)
        if time.time() - self.reading_at > max_age:
            self.reading, self.reading_at = h0_machine.usage(H0, max_age), time.time()
        return h0_machine.over_threshold(provider, model_of(cfg, task["kind"], base_of(stage)), self.reading)

    def start(self, proposals, now_):
        """Starts what the shared limits (memory for dev stacks, counting the ones this tick started) allow;
        returns how many started or failed their setup (either changes what the next tick picks)."""
        started_n = 0
        for _key, c, st_ in proposals:
            sv = self.served[c]
            n, cfg = sv.day(), sv.cfg
            iid = st_[0]
            short_mem = self.memory_hold(cfg, now_) if st_[7] else None
            if short_mem:
                note_skips(n, sv.logged, {iid: short_mem})
                continue
            disp = dispatch(c, cfg, n, st_)
            if disp:
                self.running[(c, iid)] = disp
                n.run["not_reached"].pop(iid, None)
                sv.logged.pop(iid, None)
                sv.setup_retry.pop(iid, None)
                started_n += 1
            elif n.run["not_reached"].get(iid) == SETUP_FAILED:
                if iid not in sv.setup_retry:
                    alert_setup_failed(n, st_[2], time.time() + SETUP_RETRY_S)
                sv.setup_retry[iid] = time.time() + SETUP_RETRY_S
                started_n += 1
        return started_n

    def release_alerts(self):
        """Sends the notifications held during quiet hours once they end, and saves each day's run."""
        for sv in self.served.values():
            n = sv.day()
            held = n.run.get("held_alerts") or []
            if held and not quiet_now(sv.cfg.get("notify_quiet")):
                notify(sv.cfg, f"h0: {len(held)} updates while you were away", "\n".join(held[:6]))
                n.run["held_alerts"] = []
            n.save()

    def beat(self, mhold, now_, tick):
        """Writes the machine queue's heartbeat (what runs, holds, stacks) and now and then a memory sample."""
        def name(k):
            """The project folder name of a running key."""
            return os.path.basename(os.path.dirname(k[0]))
        stack_rows = [{"project": name(k), "task": k[1], "stage": r.stage} for k, r in self.running.items() if r.stack]
        held = mhold or h0_machine.hold(None, 0, self.reading, now=now_)
        h0_machine.beat(self.pid, self.started, sorted(f"{name(k)}:{k[1]} {r.stage}" for k, r in self.running.items()),
                        tick, {"held": held, "stacks": stack_rows, "usage_at": self.reading and self.reading.get("at")})
        if self.ticks % 4 == 1:
            with contextlib.suppress(OSError):
                h0_machine.sample_memory(h0_platform.available_gb(), len(stack_rows), now_)

    def finish(self, why_end, rc):
        """Closes each project's day run with why the loop ended; a drain removes its pid files and writes
        the summary, the machine queue records its end."""
        for sv in self.served.values():
            n = sv.day()
            n.run["ended"] = ts()
            n.run["stopped_by"] = why_end
            n.save()
            n.log("end", f"{why_end}; {len(n.run['dispatches'])} stages today")
            if self.drain:
                with contextlib.suppress(OSError):
                    os.remove(qdir(sv.ctx, self.pidfile))
                with contextlib.suppress(Exception):
                    path, _ = summary(sv.ctx, n.night)
                    n.log("summary", path)
        if not self.drain:
            h0_machine.ended(self.pid, why_end, rc)
            self.release()

    def run(self, stop_event, got_signal):
        """Ticks until a stop, a signal, or (drain) nothing left to run; returns why it ended."""
        while True:
            self.ticks += 1
            ctx_list = self.projects()
            tick = self.tick_s()
            self.reap_finished()
            if stop_event is not None and stop_event.is_set() and not self.running:
                return "stopped"
            if got_signal:
                why = f"signal {signal.Signals(got_signal[0]).name}"
                self.stop_all(why)
                return why
            now_ = time.time()
            mpause = None if self.drain else h0_machine.paused()
            mhold = h0_machine.hold(mpause, self.limit_until, None, now=now_)
            started_n = self.start(self.propose(ctx_list, mhold, now_), now_)
            self.release_alerts()
            if not self.drain:
                self.beat(mhold, now_, tick)
                self.watch_github(ctx_list)
            if self.drain and not self.running and not started_n:
                return "nothing left that fits"
            time.sleep(tick)


def serve(ctxs=None, drain=False, day=None, out=print, stop_event=None, only=None):
    """The queue loop. Without ctxs: the machine's queue, serving every project in h0_machine's list, for
    as long as it runs (a user service). With ctxs and drain: only those projects, ending once nothing
    runs and nothing can start (A/B runs, tests). Returns {ctx: Served}."""
    loop = Loop(ctxs, drain, day, only)
    loop.claim()
    got_signal, old = [], {}
    if threading.current_thread() is threading.main_thread():
        old = {sg: signal.signal(sg, lambda sig, _f: got_signal.append(sig)) for sg in (signal.SIGTERM, signal.SIGINT)}
    why_end, rc = None, 0
    try:
        why_end = loop.run(stop_event, got_signal)
    except Exception as e:
        why_end, rc = f"crashed: {type(e).__name__}: {e}", 1
        raise
    finally:
        for sg, h in old.items():
            signal.signal(sg, h)
        loop.finish(why_end, rc)
    return loop.served


def quiet_now(spec, now=None):
    """True inside the quiet hours "HH:MM-HH:MM" (local time; may wrap past midnight)."""
    m = re.fullmatch(r"(\d\d):(\d\d)-(\d\d):(\d\d)", (spec or "").strip())
    if not m:
        return False
    a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
    t = time.localtime(now)
    cur = t.tm_hour * 60 + t.tm_min
    return a <= cur < b if a <= b else cur >= a or cur < b


def notify(cfg, title, body, urgent=False):
    """Show a desktop notification; "off" or no way to show one: nothing. Never fails the run."""
    how = cfg.get("notify", "auto")
    if how in (None, False, "off"):
        return False
    if how == "auto":
        cmd = h0_platform.notify_command(title, body, urgent)
    else:
        cmd = [a.replace("{title}", title).replace("{body}", body) for a in how]
    if not cmd:
        return False
    try:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def blocked_note(ctx, d, task):
    """(title, body) telling the user what a blocked task needs from them and where to read it."""
    who, reason = label(task), task["status"].split(":", 1)[1]
    if reason == "failed":
        notes = next((h.get("notes") for h in reversed(task["history"]) if h["outcome"] == "failed"), None)
        return (f"h0: {who} stopped",
                (f"{task['stage']} failed twice: {first_line(notes) or 'no notes'}\n"
                f"In Claude: /h0-hub continue {task['id']}\n{d}"))
    qs = blocking_questions(d, task)
    path = os.path.join(d, "questions.md")
    if not qs:
        q = (task.get("block") or {}).get("question") or "no question written"
        return f"h0: {who} needs you", f"{q}\nIn Claude: /h0-hub continue {task['id']}\n{path}"
    head, body = qs[0]
    m = re.match(r"(Q-\d+)\s*[:.\-–—]?\s*(.*)", head)
    words = (m.group(2) or m.group(1)) if m else head
    rec = letter(q_field(body, "recommended")) or "A"
    opt = re.search(rf"^\s*(?:- )?\*{{0,2}}{rec}\*{{0,2}}(?:\s*\([^)\n]*\))?\s*[.:)]\s*(.+)", body, re.M)
    why = (opt.group(1) if opt else "").strip()
    more = f" (+{len(qs) - 1} more)" if len(qs) > 1 else ""
    return (f"h0: {who} needs your answer{more}",
            f"{words}\nRecommended {rec}: {why[:160]}\nIn Claude: /h0-hub continue {task['id']}\n{path}")


def alert_ready(ctx, n, disp):
    """Tells the user a task is ready for them (held during quiet hours); never fails the stage."""
    try:
        task = h0_tbase.load(disp.dir)
    except Exception as e:  # noqa: BLE001 - a notification never fails a stage
        n.log("notify", f"{disp.id}: no notification: {e}")
        return
    title = f"h0: {label(task)} is ready for you"
    rep = os.path.join(disp.dir, REPORT)
    body = f"{task['stage']} done" + (f"\n{rep}" if os.path.isfile(rep) else f"\n{disp.dir}")
    if quiet_now(n.cfg.get("notify_quiet")):
        n.run.setdefault("held_alerts", []).append(title)
        n.log("notify", f"{disp.id}: held until quiet hours end")
    elif notify(n.cfg, title, body):
        n.log("notify", f"{disp.id}: {title}")


def alert_blocked(ctx, n, disp):
    """Tells the user a task is blocked and what it needs (held during quiet hours); never fails the stage."""
    try:
        task = h0_tbase.load(disp.dir)
        title, body = blocked_note(ctx, disp.dir, task)
    except Exception as e:  # noqa: BLE001 - a notification never fails a stage
        n.log("notify", f"{disp.id}: no notification: {e}")
        return
    if quiet_now(n.cfg.get("notify_quiet")):
        n.run.setdefault("held_alerts", []).append(title)
        n.log("notify", f"{disp.id}: held until quiet hours end")
    elif notify(n.cfg, title, body, urgent=True):
        n.log("notify", f"{disp.id}: {title}")


def alert_setup_failed(n, task, retry):
    """Tells the user a task's resources could not be set up and when the queue tries again (held during
    quiet hours); never fails the loop."""
    title = f"h0: {label(task)} can't start"
    body = f"its resources could not be set up; the queue tries again at {hm(retry)}\n{os.path.join(n.dir, 'queue.log')}"
    if quiet_now(n.cfg.get("notify_quiet")):
        n.run.setdefault("held_alerts", []).append(title)
        n.log("notify", f"{task['id']}: held until quiet hours end")
    elif notify(n.cfg, title, body, urgent=True):
        n.log("notify", f"{task['id']}: {title}")


def dispatch(ctx, cfg, n, start):
    """Starts one stage session in the background: checks the limit, sets up resources for a heavy stage,
    marks the stage started and launches the command. The Dispatch, or None when it could not start."""
    iid, d, task, stage, est_min, est_tok, cls, stack, src = start
    push = {**h0_qsend.settings(ctx), "items": h0_qitem.modes(ctx)}
    if task["status"] != "running":
        try:
            qid, why = limit_pause(ctx, cfg, d, task, stage, None)
        except (h0_tbase.Refused, OSError) as e:
            qid, why = None, str(e)
        if qid:
            n.log("limit", f"{iid}: {stage} has nothing left of its {why} limit, paused ({qid})")
            n.run["not_reached"][iid] = f"waits for you: {qid}"
            return None
    run_id = new_run_id(d, stage)
    if cls == "heavy" and cfg.get("ensure_resources", True):
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "h0-resources.py"), "--ctx", ctx,
                            "ensure", iid], cwd=os.path.dirname(ctx), capture_output=True, text=True, check=False)
        n.log("resources", f"{iid}: ensure rc {r.returncode} {(r.stdout or r.stderr).strip()[-200:]}")
        if r.returncode:
            n.run["not_reached"][iid] = SETUP_FAILED
            return None
    try:
        task = h0_tlife.start(ctx, d, stage, mode="auto", run=run_id, pid=os.getpid())
    except h0_tbase.Refused as e:
        n.log("refused", f"{iid} {stage}: {e}")
        n.run["not_reached"][iid] = f"start refused: {e}"
        return None
    run_dir = os.path.join(d, "runs", run_id)
    cap = run_cap(ctx, cfg, task, stage, d)
    deadline = (task.get("when") or {}).get("stop") or "none"
    resume = errand_session(ctx, cfg) if cls == "errand" else None
    cmd = stage_command(cfg, ctx, task, d, stage, run_id, run_dir, deadline, cap, resume)
    env = dict(os.environ, H0_CTX=ctx, H0_TASK=iid, H0_TASK_DIR=d, H0_STAGE=stage, H0_RUN=run_id,
               H0_RUN_DIR=run_dir, H0_QUEUE="1", H0_RUN_START=str(int(time.time())),
               H0_USUAL_MIN=f"{est_min:.0f}", H0_DEADLINE=deadline)
    env.setdefault("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", str(cfg["bg_wait_ms"]))
    with open(os.path.join(run_dir, "session.log"), "w", encoding="utf-8") as log:
        try:
            proc = subprocess.Popen(cmd, cwd=os.path.dirname(ctx), stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True, env=env)
            err = None
        except OSError as e:
            log.write(f"could not start: {e}\n")
            err = e
    if err:
        h0_tlife.end(ctx, d, stage)
        n.log("failed", f"{iid} {stage}: could not start {cmd[0]}: {err}")
        return None
    h0_tlife.set_stage_pid(d, proc.pid)
    model = model_of(cfg, task["kind"], base_of(stage))
    n.log("dispatch", f"{iid} {stage} run {run_id} pid {proc.pid} {cls}{' stack' if stack else ''}"
                      f"{'' if model == cfg['model'] else ' model ' + model} "
                      f"est {est_min:.0f} min {est_tok} tokens ({src}) cap {cap}"
                      + (f" resumes {resume[:8]}" if resume else ""))
    disp = Dispatch(iid, d, task, stage, run_id, run_dir, proc, est_min, est_tok, cls, stack)
    disp.ctx, disp.push = ctx, push
    return disp


def terminate(disp, grace):
    """Stops a stage session and everything under it: term, then kill after the grace time."""
    pids = [disp.proc.pid] + descendants(disp.proc.pid)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(disp.proc.pid, signal.SIGTERM)
    signal_all(pids, signal.SIGTERM)
    deadline = time.time() + grace
    while time.time() < deadline and disp.proc.poll() is None:
        time.sleep(0.1)
    signal_all([p for p in pids if h0_tbase.pid_alive(p)], signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(disp.proc.pid, signal.SIGKILL)
    disp.proc.wait()


def cleanup_dirs(ctx, run_dir, out):
    """The manifests a finished stage cleans: its run's, and its result's `out` folder (a PR review's) when
    that is inside ctx."""
    out = os.path.realpath(os.path.join(ctx, out)) if isinstance(out, str) and out else None
    out = out if out and out.startswith(os.path.realpath(ctx) + os.sep) else None
    return [d for d in dict.fromkeys(x for x in (run_dir, out) if x) if os.path.exists(os.path.join(d, "created.txt"))]


def after_stage(ctx, n, disp, outcome, status):
    """What follows a stage's end: a rewind it asked for, cleanup of its manifests when done, and the
    task's resources released when the task is done."""
    res = read_json(os.path.join(disp.run_dir, "result.json")) or {}
    if outcome == "done" and res.get("rewind"):
        try:
            h0_tlife.rewind(disp.dir, res["rewind"], f"{disp.stage} asked to go back to {res['rewind']}")
            n.log("rewind", f"{disp.id} → {res['rewind']} (asked by {disp.stage})")
        except (h0_tbase.Refused, h0_tbase.NotFound) as e:
            n.log("rewind-refused", f"{disp.id} {res['rewind']}: {e}")
    if outcome == "done":
        for d in cleanup_dirs(ctx, disp.run_dir, res.get("out")):
            r = subprocess.run([os.path.join(HERE, "h0-cleanup.sh"), d], capture_output=True, text=True, check=False)
            n.log("run-cleanup", f"{disp.id} run {disp.run} {os.path.relpath(d, ctx)}: rc {r.returncode}")
    if status == "done":
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "h0-resources.py"), "--ctx", ctx,
                            "release", disp.id], capture_output=True, text=True, check=False)
        n.log("release", f"{disp.id}: rc {r.returncode} {r.stdout.strip()[-200:]}")


def reap(ctx, n, disp):
    """Ends a finished stage session: records its outcome, cleans up, delivers its outbox, writes its metrics
    row, pauses at a limit, sends what auto allows and notifies. Returns the tokens it used."""
    rc = disp.proc.wait()
    with open(os.path.join(disp.run_dir, "session.log"), encoding="utf-8", errors="replace") as f:
        tail = f.read()[-2000:]
    if disp.stopped is None and rc not in (0, 99) and LIMIT.search(tail):
        disp.stopped = "usage limit"
    if disp.stopped is None and rc == 99:
        disp.stopped = "token cap"
    if disp.stopped is None and rc in (-signal.SIGTERM, -signal.SIGINT):
        disp.stopped = "signal"
    res = os.path.join(disp.run_dir, "result.json")
    if disp.stopped and not os.path.exists(res):
        write_json(res, {"outcome": "stopped", "notes": f"stopped by the queue: {disp.stopped}"})
    status, fails, outcome = "?", [], "?"
    try:
        task, fails = h0_tlife.end(ctx, disp.dir, disp.stage)
        status, outcome = task["status"], task["history"][-1]["outcome"]
    except (h0_tbase.Refused, h0_tbase.NotFound) as e:
        n.log("end-refused", f"{disp.id} {disp.stage}: {e}")
    after_stage(ctx, n, disp, outcome, status)
    if disp.cls == "errand":
        with contextlib.suppress(OSError):
            errand_ended(ctx, disp.run_dir, outcome == "done" and not disp.stopped)
    with contextlib.suppress(Exception):
        stop_leftovers(ctx, disp.run_dir, n)
    if status.startswith("blocked:"):
        alert_blocked(ctx, n, disp)
    try:
        import run_stats
        run_stats.archive(disp.run_dir)
    except Exception as e:  # noqa: BLE001 - keeping transcripts never fails a stage
        n.log("archive", f"{disp.id}: transcripts not kept: {e}")
    outbox = os.path.join(disp.run_dir, "outbox")
    if os.path.isdir(outbox):
        try:
            done, skipped, problems = h0_mailbox.deliver(ctx, outbox, disp.id, disp.run)
            for eid, target, new, first in done:
                if new:
                    n.log("deliver", f"{disp.id} run {disp.run}: {eid} → mailbox/{target}"
                          + (f" (duplicate of {first})" if first else ""))
            for p in problems + [f"{s}: not JSON, left in the outbox" for s in skipped]:
                n.log("deliver-problem", f"{disp.id} run {disp.run}: {p}")
        except h0_mailbox.Refused as e:
            n.log("deliver-problem", f"{disp.id}: {e}")
    final, used = cap_tokens(disp.run_dir)
    tokens = final if final is not None else (used or 0)
    minutes = round((time.time() - disp.start) / 60, 2)
    lane = h0_tbase.lane_of(disp.task)
    append_sample(ctx, {"task": disp.id, "kind": disp.task["kind"], "stage": disp.stage, "lane": lane,
                        "run": disp.run, "start": ts(disp.start), "end": ts(), "minutes": minutes,
                        "tokens": tokens, "rc": rc, "outcome": outcome, "night": n.night,
                        "model": model_of(n.cfg, disp.task["kind"], base_of(disp.stage)),
                        "usual_min": round(disp.est_min, 1), **clock_counts(disp.run_dir)})
    n.run["dispatches"].append({"task": disp.id, "stage": disp.stage, "run": disp.run, "start": ts(disp.start),
                                "end": ts(), "minutes": minutes, "tokens": tokens, "rc": rc,
                                "outcome": outcome, "status": status, "stopped": disp.stopped})
    if status == "ready" and (outcome == "done" or disp.stopped == "token cap"):
        try:
            qid, kind = limit_pause(ctx, n.cfg, disp.dir, h0_tbase.load(disp.dir), disp.stage, disp.run)
        except (h0_tbase.Refused, h0_tbase.NotFound, OSError) as e:
            qid = kind = None
            n.log("limit", f"{disp.id}: not checked: {e}")
        if qid:
            status = "blocked:question"
            n.log("limit", f"{disp.id}: reached its {kind} limit, paused ({qid})")
            alert_blocked(ctx, n, disp)
    if status in ("waiting:user", "done") and outcome == "done":
        with contextlib.suppress(Exception):
            h0_qsend.after_run(ctx, h0_tbase.load(disp.dir), n.log, at_start=disp.push)
        alert_ready(ctx, n, disp)
    n.log("reap", f"{disp.id} {disp.stage} run {disp.run} rc {rc} {minutes} min {tokens} tokens → {outcome}, "
                  f"{status}" + (f" ({disp.stopped})" if disp.stopped else "")
          + (f"; done check: {'; '.join(fails)}" if fails else ""))
    n.run["tokens"] = (n.run.get("tokens") or 0) + tokens
    n.save()
    return tokens
