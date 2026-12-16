"""A task's life: create, set fields, start and end a stage, rewind, block, GitHub stages, staleness."""

import contextlib
import datetime
import glob
import json
import os
import re
import subprocess
import sys

import h0_platform
import h0_tbase
from h0_tbase import (
    ACCEPTANCE,
    BLOCK_REASONS,
    CODE_STAGES,
    GH_STAGES,
    INT_FIELDS,
    KEBAB,
    KINDS,
    LANES,
    LIST_FIELDS,
    NUMBERED,
    PROTECTED,
    RISK_LEVELS,
    SETTABLE,
    STRING_FIELDS,
    NotFound,
    Refused,
    default_target,
    editing,
    get_path,
    h0_commit,
    load,
    locked,
    needs_unmet,
    next_stages,
    now,
    order,
    order_list,
    parse_stage,
    pending_redo,
    pid_alive,
    read,
    redo_stage,
    stage_name,
    task_dir,
    task_ladder,
    write_atomic,
)
from h0_tchecks import (
    NOT_TRACKED,
    Check,
    changed_checks,
    checks_changed,
    hashes,
    index_fails,
    last_round,
    lock_acceptance,
    max_rounds,
    nothing_to_answer,
    risk_floor_ok,
    short_hash,
    stage_spec,
)

NO_RESULT = "the stage process ended without writing its result (killed, crashed or out of memory)"
TEXT_FIELDS = ("outcome", "reason", "question", "partial", "notes")
OBJECT_FIELDS = ("when", "limit", "job", "resources")


def new_task(task_id, kind, title=None, issue=None, pr=None, work=None, target=None, lane=None):
    """A fresh task record: needs triage, at no stage, its target the default for its kind and lane."""
    t = now()
    lane = lane or ("lean" if kind in ("change", "feedback") else None)
    return {
        "schema": 1, "id": task_id, "kind": kind, "title": title or task_id, "issue": issue, "pr": pr,
        "work": work, "stage": "none", "status": "needs-triage", "target": target or default_target(kind, lane),
        "needs": [], "parent": None, "lane": lane, "risk": {"level": "low", "floor": "low", "why": []},
        "areas": [], "resource_class": None,
        "resources": {"worktree": None, "branch": None, "db": None, "stack": None, "base_sha": None, "head_sha": None},
        "block": None, "lock": None, "history": [], "created": t, "updated": t,
    }


def create(ctx, task_id=None, kind="change", title=None, issue=None, pr=None, work=None, change=None,
           target=None, lane=None):
    """Creates the task's folder and task.json; a feedback or restack task goes under its change task, next free id.
    Refuses a bad kind, lane, target or id, and an id in use or archived. A feedback task bringing a PR
    its change task lacks marks that change pr-posted. The folder."""
    if kind not in KINDS:
        raise Refused(f"kind must be one of {', '.join(KINDS)}")
    if lane is not None and lane not in LANES:
        raise Refused(f"lane must be one of {', '.join(LANES)}")
    if target is not None:
        parse_stage(kind, target)
    if kind in ("feedback", "restack"):
        if not change:
            raise Refused(f"a {kind} task needs --change <change id>")
        parent_dir = task_dir(ctx, change)
        parent = load(parent_dir)
        sub = os.path.join(parent_dir, kind)
        suffix = "fb" if kind == "feedback" else "rs"
        taken = {int(m.group(1)) for p in glob.glob(os.path.join(sub, f"{change}-{suffix}*"))
                 if (m := re.fullmatch(rf"{re.escape(change)}-{suffix}(\d+)", os.path.basename(p)))}
        task_id = task_id or f"{change}-{suffix}{max(taken, default=0) + 1}"
        d = os.path.join(sub, task_id)
        issue, pr, work = issue or parent.get("issue"), pr or parent.get("pr"), work or parent.get("work")
    else:
        if not task_id:
            raise Refused("a task id is needed")
        if kind == "change":
            existing = glob.glob(os.path.join(ctx, "work", "*", "tasks", glob.escape(task_id)))
            if len(existing) > 1:
                raise Refused(f"task {task_id} is ambiguous: {' '.join(existing)}")
            d = existing[0] if existing else os.path.join(ctx, "work", work or task_id, "tasks", task_id)
            work = work or os.path.basename(os.path.dirname(os.path.dirname(d)))
        else:
            d = os.path.join(ctx, "work", work, "tasks", task_id) if work else os.path.join(ctx, "tasks", task_id)
    if not KEBAB.match(task_id):
        raise Refused(f"task id {task_id} is not kebab-case")
    if work and not KEBAB.match(work):
        raise Refused(f"work id {work} is not kebab-case")
    try:
        other = task_dir(ctx, task_id)
        raise Refused(f"task {task_id} already exists at {other}")
    except NotFound:
        pass
    archived = glob.glob(os.path.join(ctx, "archive", "work", "*", "tasks", glob.escape(task_id)))
    if archived:
        raise Refused(f"task {task_id} is archived at {archived[0]}; ids are never reused")
    os.makedirs(d, exist_ok=True)
    task = new_task(task_id, kind, title, issue, pr, work, target, lane)
    with locked(d):
        if os.path.exists(os.path.join(d, "task.json")):
            raise Refused(f"{d}/task.json already exists")
        write_atomic(d, task)
    if kind == "feedback" and pr and not parent.get("pr") and parent.get("kind") == "change" \
            and parent.get("status") != "running":
        gh_stage(parent_dir, "pr-posted", pr=pr, how=f"linked by its feedback task {task_id}")
    return d


def parse_value(field, raw):
    """A field's value from command-line text: JSON when it parses, comma lists for list fields, #12 as 12."""
    if field in STRING_FIELDS:
        return raw
    try:
        v = json.loads(raw)
    except json.JSONDecodeError:
        v = raw
    if field in LIST_FIELDS and isinstance(v, str):
        v = [x.strip() for x in v.split(",") if x.strip()]
    if field in INT_FIELDS and isinstance(v, str) and v.lstrip("#").isdigit():
        v = int(v.lstrip("#"))
    return v


def set_field(d, field, raw, user=False, why=None):
    """Sets one settable field (dotted paths too) and returns the task. Refuses protected fields and bad values.
    Lane and risk only go up unless `user`, risk never below its floor; areas are added to unless `user`."""
    top = field.split(".")[0]
    if top in PROTECTED or top not in SETTABLE:
        raise Refused(f"{field} is not settable (protected fields change only through start/end/rewind/block)")
    value = parse_value(field, raw) if isinstance(raw, str) else raw
    with editing(d) as task:
        if field == "lane":
            if value not in LANES:
                raise Refused(f"lane must be one of {', '.join(LANES)}")
            cur = task.get("lane")
            if cur in LANES and LANES.index(value) < LANES.index(cur) and not user:
                raise Refused(f"lane only goes up ({cur} → {value} needs --user)")
            task["lane"] = value
        elif field in ("risk.level", "risk.floor"):
            if value not in RISK_LEVELS:
                raise Refused(f"risk must be one of {', '.join(RISK_LEVELS)}")
            risk = task["risk"]
            key = field.split(".")[1]
            if key == "floor" and not risk_floor_ok(value, risk["floor"]):
                raise Refused(f"risk.floor only goes up ({risk['floor']} → {value})")
            if key == "level":
                if not risk_floor_ok(value, risk["level"]) and not user:
                    raise Refused(f"risk only goes up ({risk['level']} → {value} needs --user)")
                if not risk_floor_ok(value, risk["floor"]):
                    raise Refused(f"risk can't go below its floor ({risk['floor']})")
            risk[key] = value
            if not risk_floor_ok(risk["level"], risk["floor"]):
                risk["level"] = risk["floor"]
            if why:
                risk.setdefault("why", []).append(why)
        elif field == "risk.why":
            task["risk"]["why"] = task["risk"].get("why", []) + [v for v in value if v not in task["risk"].get("why", [])]
        elif top == "risk":
            raise Refused("set risk.level, risk.floor or risk.why")
        elif field == "areas":
            if not isinstance(value, list):
                raise Refused("areas is a list")
            if user:
                task["areas"] = value
            else:
                task["areas"] = task["areas"] + [a for a in value if a not in task["areas"]]
        elif field == "target":
            parse_stage(task["kind"], value)
            task["target"] = value
        elif field == "needs" and not isinstance(value, list):
            raise Refused("needs is a list of task ids")
        elif field in OBJECT_FIELDS and value is not None and not isinstance(value, dict):
            raise Refused(f"{field} is an object (JSON such as {{\"start\": ...}}) or null")
        elif field == "resource_class" and value not in ("light", "heavy", None):
            raise Refused("resource_class is light, heavy or null")
        elif "." in field:
            parent = get_path(task, field.rsplit(".", 1)[0])
            if not isinstance(parent, dict):
                raise Refused(f"{field.rsplit('.', 1)[0]} is not an object")
            parent[field.rsplit(".", 1)[1]] = value
        else:
            task[top] = value
        return task


def session_pid(start=None):
    """The Claude Code process this command runs under (the nearest ancestor named claude), or None."""
    pid = start or os.getppid()
    for _ in range(12):
        r = subprocess.run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], capture_output=True, text=True, check=False)
        parts = r.stdout.split(None, 1)
        if r.returncode != 0 or len(parts) < 2:
            return None
        if os.path.basename(parts[1].strip()) == "claude":
            return pid
        pid = int(parts[0])
        if pid <= 1:
            return None
    return None


def lock_alive(lock):
    """Whether a process the lock names still runs: the session or runner (`pid`) or the stage's own
    process (`stage_pid`); None when it names none."""
    pids = [(lock.get(p), lock.get(p + "_start"), lock.get(at)) for p, at in (("pid", "since"), ("stage_pid", "stage_pid_at"))
            if lock.get(p) is not None]
    return any(ran_since(p, at, mark) for p, mark, at in pids) if pids else None


def ran_since(pid, at, mark=None):
    """Whether the process with this pid runs and is the one recorded: the same start mark when one was
    recorded, else it already ran at `at` (a task file time). A later process that took the number of a
    dead one is not it. Without a time or a start time, alive is enough."""
    if not pid_alive(pid):
        return False
    try:
        then = datetime.datetime.strptime(at, "%Y-%m-%dT%H:%M:%S").timestamp()
    except (TypeError, ValueError):
        then = None
    return h0_platform.same_process(pid, mark, then)


def set_stage_pid(d, pid):
    """Records the stage's own process in the running task's lock; nothing without a lock."""
    with editing(d) as task:
        if task.get("lock"):
            task["lock"]["stage_pid"] = pid
            task["lock"]["stage_pid_at"] = now()
            task["lock"]["stage_pid_start"] = h0_platform.start_mark(pid)


def close_dead_lock(ctx, d, why):
    """A running task whose processes are all gone, closed through `end` with what its run wrote
    (a finished stage stays finished), or as stopped when it wrote no result. The task, or None."""
    task = load(d)
    lk = task.get("lock")
    if task["status"] != "running" or not lk or lock_alive(lk) is not False:
        return None
    res = os.path.join(d, "runs", lk["run"], "result.json")
    if not os.path.exists(res):
        os.makedirs(os.path.dirname(res), exist_ok=True)
        tmp = res + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"outcome": "stopped", "notes": why}, f)
        os.replace(tmp, res)
    return end(ctx, d, lk["stage"])[0]


def leftovers(d):
    """Processes still running inside the task's worktree (a test run or build a dead session left):
    [(pid, command)]. Linux reads /proc; elsewhere lsof."""
    wt = ((load(d).get("resources") or {}).get("worktree") or "").rstrip("/")
    if not wt or not os.path.isdir(wt):
        return []
    out, me = [], os.getpid()
    if os.path.isdir("/proc/self"):
        for p in os.listdir("/proc"):
            if not p.isdigit() or int(p) == me:
                continue
            try:
                cwd = os.readlink(f"/proc/{p}/cwd")
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
            except OSError:
                continue
            if cwd == wt or cwd.startswith(wt + "/"):
                out.append((int(p), cmd[:200]))
        return out
    r = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpn", "+D", wt], capture_output=True, text=True, check=False)
    pid = None
    for line in r.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid and pid != me:
            out.append((pid, ""))
    return out


def as_text(v):
    """A result.json field meant as one string, as one string: a list joined with '; '."""
    if v is None or isinstance(v, str):
        return v
    if isinstance(v, list):
        return "; ".join(t for t in map(as_text, v) if t)
    return json.dumps(v, ensure_ascii=False)


def history_entry(lock, outcome, notes=None, artifacts=None, end=None):
    """The history row of a run ending now (or at `end`), built from its lock."""
    return {"stage": lock["stage"], "mode": lock["mode"], "run": lock["run"], "start": lock["since"],
            "end": end or now(), "outcome": outcome, "notes": notes, "h0": h0_commit(),
            "artifacts": artifacts or {"in": lock.get("inputs", {}), "out": {}}}


def new_run_id(d):
    """A run id named for this minute whose folder under runs/ is not taken: -2, -3… for a later run
    in the same minute, so it never reads an earlier run's result.json."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    run, n = stamp, 1
    while os.path.exists(os.path.join(d, "runs", run)):
        n += 1
        run = f"{stamp}-{n}"
    return run


def start(ctx, d, stg, mode="interactive", run=None, pid=None, rounds=None):
    """Starts a stage run: locks the task as running with run id, process and input hashes, and records
    `rounds` (the most self-check rounds) when given. The task. Closes a dead run first; refuses a done,
    blocked or running task, a stage not next or past the target, and unmet needs."""
    if mode not in ("interactive", "auto"):
        raise Refused("mode is interactive or auto")
    with contextlib.suppress(Refused):
        close_dead_lock(ctx, d, "its process was gone; closed by the next start")
    with editing(d) as task:
        kind = task["kind"]
        base, _ = parse_stage(kind, stg)
        if base in GH_STAGES or base == "none":
            raise Refused(f"{stg} is set by sync-gh, never started")
        st = task["status"]
        if st == "done":
            raise Refused("task is done")
        if st.startswith("blocked:"):
            raise Refused(f"task is {st}; unblock it first")
        lock = task.get("lock")
        if st == "running" and lock:
            raise Refused(f"task is running {lock['stage']} (run {lock['run']}, pid {lock.get('pid')}); "
                          "a crashed run is closed with `end`")
        if stg not in next_stages(task, d) and stg != task["stage"]:
            nxt = ", ".join(next_stages(task, d)) or "nothing (end of the ladder)"
            raise Refused(f"{stg} can't start at stage {task['stage']}; next: {nxt}")
        if order(kind, stg) > order(kind, task["target"]) and stg != redo_stage(task):
            raise Refused(f"{stg} is past the target {task['target']}")
        unmet = needs_unmet(ctx, task)
        if unmet:
            raise Refused("needs not met: " + ", ".join(unmet))
        run = run or new_run_id(d)
        os.makedirs(os.path.join(d, "runs", run), exist_ok=True)
        if pid is None and os.environ.get("H0_SESSION_PID", "").isdigit():
            pid = int(os.environ["H0_SESSION_PID"])
        if pid is None and mode == "interactive":
            pid = session_pid()
        task["lock"] = {"run": run, "pid": pid, "pid_start": pid and h0_platform.start_mark(pid), "since": now(),
                        "stage": stg, "mode": mode, "inputs": hashes(d, stage_spec(kind, stg)["reads"])}
        task["status"] = "running"
        if rounds:
            task["rounds"] = rounds
    refresh_map(d)
    return task


def prior_hashes(task):
    """Each file's hash as the task's history last recorded it (the state a new stage starts
    from): a file a stage both reads and writes is an input at that hash, not at its own
    output's."""
    out = {}
    for h in task["history"]:
        arts = h.get("artifacts") or {}
        out.update(arts.get("in") or {})
        out.update(arts.get("out") or {})
    return out


def consecutive_failed(task, stg):
    """Whether the stage's last run failed."""
    for h in reversed(task["history"]):
        if h["stage"] == stg:
            return h["outcome"] == "failed"
    return False


def result_artifacts(result):
    """The run's `artifacts` as {"read": [...], "wrote": [...]}: a bare list or path is what it wrote, and
    anything that is not a path is left out, so an odd result.json never stops the stage's end."""
    extra = result.get("artifacts") or {}
    if isinstance(extra, (list, str)):
        extra = {"wrote": extra}
    if not isinstance(extra, dict):
        return {}
    paths = {k: [v] if isinstance(v, str) else v if isinstance(v, list) else [] for k, v in extra.items()}
    return {k: [x for x in paths.get(k, []) if isinstance(x, str)] for k in ("read", "wrote")}


def end(ctx, d, stg, result_path=None):
    """Ends the running stage from its result.json: done check, history row, new status. (task, fails).
    A missing or bad result, a failed check or changed acceptance checks fail the run; a second failure
    in a row, or `retry: false`, blocks the task."""
    with editing(d) as task:
        lock = task.get("lock")
        if task["status"] != "running" or not lock:
            raise Refused("task is not running a stage")
        if lock["stage"] != stg:
            raise Refused(f"the running stage is {lock['stage']}, not {stg}")
        kind = task["kind"]
        spec = stage_spec(kind, stg)
        path = result_path or os.path.join(d, "runs", lock["run"], "result.json")
        try:
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
        except FileNotFoundError:
            result = {"outcome": "failed", "notes": NO_RESULT}
        except (OSError, json.JSONDecodeError) as e:
            result = {"outcome": "failed", "notes": f"no readable result.json: {e}"}
        if not isinstance(result, dict):
            result = {"outcome": "failed", "notes": f"result.json is a {type(result).__name__}, not an object"}
        result = {k: as_text(v) if k in TEXT_FIELDS else v for k, v in result.items()}
        outcome = result.get("outcome")
        if outcome not in ("done", "blocked", "failed", "stopped"):
            result, outcome = {"outcome": "failed", "notes": f"bad outcome {outcome!r}"}, "failed"
        extra = result_artifacts(result)
        inputs = dict(lock.get("inputs", {}))
        outputs = hashes(d, tuple(spec["writes"]) + tuple(extra.get("wrote", ())))
        before = prior_hashes(task)
        for k, v in hashes(d, extra.get("read", ())).items():
            if k in inputs:
                continue
            if k in outputs:
                if k in before:
                    inputs[k] = before[k]
                continue
            inputs[k] = v
        fails = []
        refine = kind == "change" and parse_stage(kind, stg)[0] == "refine"
        tampered = None if refine else checks_changed(d, task)
        if outcome == "done":
            fails = spec["check"](Check(ctx, d, task, parse_stage(kind, stg)[1], result))
            if parse_stage(kind, stg)[0] in CODE_STAGES:
                fails += [f"redo waiting: {r['question']} ({r['choice']})" for r in pending_redo(task)]
            fails += helper_fails(ctx, d, lock)
            if fails:
                outcome = "failed"
        if tampered:
            fails.append(tampered)
            outcome = "failed"
        notes = "; ".join(filter(None, [result.get("notes"), *(f"done check: {f}" for f in fails)])) or None
        again = outcome == "failed" and (consecutive_failed(task, stg) or bool(tampered) or result.get("retry") is False)
        task["history"].append(history_entry(lock, outcome, notes, {"in": inputs, "out": outputs}))
        task["lock"] = None
        if outcome == "done":
            if refine:
                lock_acceptance(d, task, "refine", run=lock["run"])
            task["stage"] = stg
            task["block"] = None
            task["status"] = done_status(ctx, d, task, stg)
        elif outcome == "blocked":
            reason = result.get("reason", "question")
            if reason not in BLOCK_REASONS:
                reason = "question"
            task["status"] = f"blocked:{reason}"
            task["block"] = {"since": now(), "question": result.get("question"), "partial": result.get("partial")}
        elif outcome == "failed":
            task["status"] = "blocked:failed" if again else "ready"
            if again:
                task["block"] = {"since": now(), "question": None, "partial": result.get("partial")}
        else:
            task["status"] = "ready"
        close_if_change_merged(d, task)
    sync_roadmap(d, task)
    return task, fails


def done_status(ctx, d, task, stg):
    """The status a stage that ended done leaves: done for a feedback decide that found nothing to answer (the round
    ends, no later stage runs) and for a one-off job at its target (it leaves nothing for the user to look at),
    waiting:user for any other task at its target, else ready."""
    kind = task["kind"]
    if (kind, parse_stage(kind, stg)[0]) == ("feedback", "decide") and nothing_to_answer(Check(ctx, d, task, 0, {})):
        return "done"
    if order(kind, stg) < order(kind, task["target"]) or redo_stage(task):
        return "ready"
    return "done" if kind == "job" else "waiting:user"


def close_if_change_merged(d, task):
    """A feedback or restack round whose change merged while it ran a stage: done, with a history line,
    as close_rounds does for the rounds that were not running."""
    if task["kind"] not in ("feedback", "restack"):
        return
    try:
        merged = load(os.path.dirname(os.path.dirname(d))).get("stage") == "merged"
    except (OSError, ValueError, AttributeError):
        return
    if not merged:
        return
    t = now()
    task["history"].append({"stage": "merged", "mode": "interactive", "run": None, "start": t, "end": t,
                            "outcome": "done", "notes": "the change merged while this round ran a stage",
                            "h0": h0_commit(), "artifacts": {}})
    task["status"] = "done"
    task["block"] = None


def running_result(d, task, stg):
    """The result.json the running run of this stage already wrote (a review names its out there), else {}."""
    lock = task.get("lock") or {}
    if lock.get("stage") != stg or not lock.get("run"):
        return {}
    with contextlib.suppress(OSError, json.JSONDecodeError):
        with open(os.path.join(d, "runs", lock["run"], "result.json"), encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    return {}


def helper_fails(ctx, d, lock):
    """A stage's scripts that re-write the project's shared app helpers (templates/helpers.md)."""
    import h0_helpers
    if not lock or not lock.get("run"):
        return []
    folders = [os.path.join(d, "runs", lock["run"]), os.path.join(d, "proof"), os.path.join(d, "checks")]
    return h0_helpers.run_fails(ctx, [f for f in folders if os.path.isdir(f)], lock.get("since"))


def probe(ctx, d, stg):
    """The stage's done check on the files as they are now, with no lock and no state change."""
    task = load(d)
    base, n = parse_stage(task["kind"], stg)
    if base in GH_STAGES or base == "none":
        raise Refused(f"{stg} has no done check")
    fails = stage_spec(task["kind"], stg)["check"](Check(ctx, d, task, n, running_result(d, task, stg)))
    lock = task.get("lock") or {}
    fails += helper_fails(ctx, d, lock) if lock.get("stage") == stg else []
    tampered = None if (task["kind"], base) == ("change", "refine") else checks_changed(d, task)
    return fails + ([tampered] if tampered else [])


def proof_fails(d, task, proof):
    """Why a stage's --proof doesn't show that the changed checks expect no less, or None."""
    name, _, anchor = proof.partition("#")
    path = os.path.realpath(name if os.path.isabs(name) else os.path.join(d, name))
    if not path.startswith(os.path.realpath(d) + os.sep) or not os.path.isfile(path):
        return f"--proof {proof}: no such file in the task folder"
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if os.path.basename(path) == "questions.md":
        m = re.search(rf"^## {re.escape(anchor)}\b.*?(?=^## Q-|\Z)", text, re.S | re.M) if anchor else None
        answer = m and re.search(r"^Answer:(.*)$", m.group(), re.M)
        if not answer or "user" not in answer.group(1):
            return f"--proof {proof}: names no question the user answered"
        return None
    missing = [n for n in changed_checks(d, task)
               if not re.search(rf"{re.escape(n)}\b.*verdict: same|verdict: same.*{re.escape(n)}\b", text)]
    if missing:
        return f"--proof {proof}: no 'verdict: same' line for {', '.join(missing)}"
    return None


def relock_checks(d, why, proof=None):
    """Lock the acceptance checks as they are now, with who, why and, from a stage run, the proof that the
    change kept what they expect."""
    if not why:
        raise Refused("relock-checks needs --why")
    stage = os.environ.get("H0_STAGE")
    if stage and not proof:
        raise Refused("a stage run relocks the acceptance checks only with --proof <check-repair.md>, as "
                      "templates/acceptance-checks.md \"A wrong check\" says; a check that expects less is a "
                      "question for the user")
    if proof:
        fail = proof_fails(d, load(d), proof)
        if fail:
            raise Refused(fail)
        name, _, anchor = proof.partition("#")
        rel = os.path.relpath(os.path.realpath(name if os.path.isabs(name) else os.path.join(d, name)),
                              os.path.realpath(d))
        proof = f"{rel}#{anchor}" if anchor else rel
    with editing(d) as task:
        if task["kind"] != "change":
            raise Refused("the acceptance checks belong to the change task; relock them there")
        fails = index_fails(read(d, "task.md"), os.path.join(d, ACCEPTANCE))
        if fails:
            raise Refused("; ".join(fails))
        who = f"h0 ({stage})" if stage else f"user ({os.environ.get('USER') or 'user'})"
        lock_acceptance(d, task, who, run=os.environ.get("H0_RUN") if stage else None, why=why, proof=proof)
    return task


def last_result(d, task, stg):
    """result.json of the stage's last done run; {} when there's none or it can't be read."""
    for h in reversed(task["history"]):
        if h["stage"] == stg and h["outcome"] == "done" and h.get("run"):
            with contextlib.suppress(OSError, json.JSONDecodeError):
                with open(os.path.join(d, "runs", h["run"], "result.json"), encoding="utf-8") as f:
                    return json.load(f)
    return {}


def next_stage(d, task=None, rounds=None):
    """The stage to run next toward the target, or None (always for a done task): a self-check round repeats while
    its result.json says `again` and fewer than `rounds` rounds ran (default: the rounds the task's start
    recorded, else the workflow's caps.self_check_rounds)."""
    task = task or load(d)
    if task["status"] == "done":
        return None
    if rounds is None:
        rounds = max_rounds(h0_tbase.ctx_of_dir(d), task)
    kind = task["kind"]
    nxt = next_stages(task, d)
    if not nxt:
        return None
    choice = nxt[0]
    if choice == redo_stage(task):
        return choice
    last = task["history"][-1] if task["history"] else {}
    if last.get("outcome") == "rewound" and last.get("stage") == choice:
        return choice if order(kind, choice) <= order(kind, task["target"]) else None
    base, n = parse_stage(kind, task["stage"])
    if base == "self-check" and len(nxt) > 1:
        if last_round(last_result(d, task, task["stage"]), n, rounds):
            choice = nxt[1]
    return choice if order(kind, choice) <= order(kind, task["target"]) else None


def rewind(d, stg, why):
    """Sends the task back so `stg` runs next, with why in its history. Refuses a running task or a stage ahead."""
    if not why:
        raise Refused("rewind needs --why")
    with editing(d) as task:
        kind = task["kind"]
        if task["status"] == "running":
            raise Refused("task is running; end the stage first")
        if not isinstance(stg, str) or stg == "none":
            raise Refused(f"{stg!r} is not a stage to go back to")
        if order(kind, stg) > order(kind, task["stage"]):
            raise Refused(f"{stg} is ahead of the current stage {task['stage']}")
        base, n = parse_stage(kind, stg)
        rungs = task_ladder(task, d)
        if base in NUMBERED and n > 1:
            back = stage_name(base, n - 1)
        else:
            earlier = [r for r in rungs if order_list(kind).index(r) < order_list(kind).index(base)]
            back = "none"
            if earlier:
                prev = earlier[-1]
                back = prev
                if prev in NUMBERED:
                    runs = [parse_stage(kind, h["stage"])[1] for h in task["history"]
                            if h["outcome"] == "done" and parse_stage(kind, h["stage"])[0] == prev]
                    back = stage_name(prev, max(runs, default=1))
        t = now()
        task["history"].append({"stage": stg, "mode": "interactive", "run": None, "start": t, "end": t,
                                "outcome": "rewound", "notes": why, "h0": h0_commit(), "artifacts": {}})
        task["stage"] = back
        task["status"] = "ready"
        task["block"] = None
    sync_roadmap(d, task)
    return task


def block(d, reason, question=None, partial=None):
    """Blocks the task for `reason`, with its question and what is done so far. Refuses a running or done task."""
    if reason not in BLOCK_REASONS:
        raise Refused(f"reason must be one of {', '.join(BLOCK_REASONS)}")
    with editing(d) as task:
        if task["status"] == "running":
            raise Refused("task is running; the stage ends blocked through its result.json")
        if task["status"] == "done":
            raise Refused("task is done")
        task["status"] = f"blocked:{reason}"
        task["block"] = {"since": now(), "question": question, "partial": partial}
    sync_roadmap(d, task)
    return task


def add_redo(d, question, choice, commit=None):
    """The user picked another option than a provisional answer: the next code stage undoes it."""
    with editing(d) as task:
        if task["status"] == "done":
            raise Refused("task is done; undo it by hand")
        rows = [r for r in task.get("redo") or [] if r["question"] != question or r.get("done")]
        task["redo"] = rows + [{"question": question, "choice": choice, "commit": commit, "at": now(), "done": None}]
    return task


def redone(d, question, commit=None):
    """Marks the waiting redo of `question` done (at `commit`, else now). Refuses when none waits."""
    with editing(d) as task:
        rows = [r for r in task.get("redo") or [] if r["question"] == question and not r.get("done")]
        if not rows:
            raise Refused(f"no redo waiting for {question}")
        for r in rows:
            r["done"] = commit or now()
    return task


def unblock(d):
    """Makes a blocked task ready again. Refuses one that isn't blocked."""
    with editing(d) as task:
        if not task["status"].startswith("blocked:"):
            raise Refused(f"task is {task['status']}, not blocked")
        task["status"] = "ready"
        task["block"] = None
    sync_roadmap(d, task)
    return task


def gh_stage(d, stg, pr=None, commit=None, how="set by hand"):
    """Records a GitHub stage (pr-posted, in-review, merged) on a change task, with a history row.
    Merged makes it done, settles its app map rows and closes its open feedback and restack tasks.
    Refuses a running task, and one without a PR unless merged with a commit."""
    if stg not in GH_STAGES:
        raise Refused(f"stage must be one of {', '.join(GH_STAGES)}")
    with editing(d) as task:
        if task["kind"] != "change":
            raise Refused("only change tasks have GitHub stages")
        if task["status"] == "running":
            raise Refused("task is running; end the stage first")
        if pr is not None:
            task["pr"] = pr
        if not task.get("pr") and not (stg == "merged" and commit):
            raise Refused("the task has no PR; pass --pr N (a project without a tracker: merged --commit <sha>)")
        t = now()
        what = f"PR #{task['pr']}" if task.get("pr") else f"commit {commit[:10]} on the default branch"
        task["history"].append({"stage": stg, "mode": "interactive", "run": None, "start": t, "end": t,
                                "outcome": "done", "notes": f"{what} {stg}, {how}", "h0": h0_commit(),
                                "artifacts": {}})
        if commit:
            task.setdefault("resources", {})["merge_commit"] = commit
        task["stage"] = stg
        task["status"] = "done" if stg == "merged" else "waiting:maintainer"
        task["block"] = None
    sync_roadmap(d, task)
    if stg == "merged":
        settle_app_map(d, task["id"])
        close_rounds(d, f"{what} merged with its change task")
    return task


def close_rounds(d, why):
    """The change's feedback and restack tasks still open when it merged: done, a history line with
    why; a running one is closed when its stage ends (close_if_change_merged). Returns their ids."""
    closed = []
    for sub in sorted(glob.glob(os.path.join(d, "feedback", "*", "task.json"))
                      + glob.glob(os.path.join(d, "restack", "*", "task.json"))):
        with editing(os.path.dirname(sub)) as task:
            if task["status"] in ("done", "running"):
                continue
            t = now()
            task["history"].append({"stage": "merged", "mode": "interactive", "run": None, "start": t, "end": t,
                                    "outcome": "done", "notes": why, "h0": h0_commit(), "artifacts": {}})
            task["status"] = "done"
            task["block"] = None
            closed.append(task["id"])
    return closed


def settle_app_map(d, task_id, merged=True):
    """A merged task's app map rows become base, a dropped task's go with its edits; a failure is logged,
    never raised."""
    import h0_appmap
    ctx = os.path.dirname(os.path.abspath(d))
    while ctx != os.path.dirname(ctx) and os.path.basename(ctx) != "_h0_context" \
            and not os.path.isdir(os.path.join(ctx, "project")):
        ctx = os.path.dirname(ctx)
    try:
        rows = h0_appmap.settle(ctx, task_id, merged=merged)
    except (OSError, ValueError, h0_appmap.yaml.YAMLError) as e:
        print(f"app map not settled: {e}", file=sys.stderr)
        return
    if rows:
        print(f"app map: {', '.join(rows)} " + ("now on base" if merged else "back as they were before the task"))


def review_posted(d, why):
    """A review task whose report the user posted on GitHub: done, a history line with when."""
    with editing(d) as task:
        if task["kind"] != "review":
            raise Refused("only review tasks are posted")
        if task["status"] != "waiting:user":
            raise Refused(f"task is {task['status']}, not waiting for the user")
        t = now()
        task["history"].append({"stage": "review", "mode": "interactive", "run": None, "start": t, "end": t,
                                "outcome": "done", "notes": why, "h0": h0_commit(), "artifacts": {}})
        task["status"] = "done"
        task["block"] = None
    return task


def supersede(ctx, d, by, why):
    """Closes the task as done, superseded by task `by`, with why. Refuses a running task and itself."""
    other = load(task_dir(ctx, by))
    with editing(d) as task:
        if task["status"] == "running":
            raise Refused("task is running; end the stage first")
        if other["id"] == task["id"]:
            raise Refused("a task can't supersede itself")
        t = now()
        task["history"].append({"stage": task["stage"], "mode": "interactive", "run": None, "start": t, "end": t,
                                "outcome": "done", "notes": f"superseded by {other['id']}: {why}", "h0": h0_commit(),
                                "artifacts": {}})
        task["superseded_by"] = other["id"]
        task["status"] = "done"
        task["block"] = None
    return task


def drop(d, why):
    """Closes the task as done and dropped, with why, and takes its app map edits away. Refuses a running or
    done task."""
    with editing(d) as task:
        if task["status"] == "running":
            raise Refused("task is running; end the stage first")
        if task["status"] == "done":
            raise Refused("task is done")
        t = now()
        task["history"].append({"stage": task["stage"], "mode": "interactive", "run": None, "start": t, "end": t,
                                "outcome": "done", "notes": f"dropped: {why}", "h0": h0_commit(), "artifacts": {}})
        task["dropped"] = why
        task["status"] = "done"
        task["block"] = None
    settle_app_map(d, task["id"], merged=False)
    return task


def sync_roadmap(d, task):
    """The task's roadmap entry and map brought up to date; failures are logged, never raised.
    The roadmap line, or None."""
    import h0_roadmap
    try:
        line = h0_roadmap.sync_task(d, task)
    except (OSError, ValueError, Refused) as e:
        print(f"roadmap not synced: {e}", file=sys.stderr)
        line = None
    refresh_map(d)
    return line


def refresh_map(d):
    """Rewrite the feature's roadmap.html; a failure is logged, never raised."""
    try:
        import h0_roadmap_map
        h0_roadmap_map.refresh(d)
    except Exception as e:  # noqa: BLE001
        print(f"roadmap map not rendered: {e}", file=sys.stderr)
        with contextlib.suppress(Exception):
            import h0_roadmap
            ctx, _ = h0_roadmap_map.place(d)
            if ctx:
                h0_roadmap.log_write(ctx, f"roadmap map not rendered for {os.path.relpath(d, ctx)}: {e}")


def stale(d, task=None):
    """Return (stale stages in ladder order, {file: why})."""
    task = task or load(d)
    kind = task["kind"]
    cur = order(kind, task["stage"])
    latest = {}
    for i, h in enumerate(task["history"]):
        if h["outcome"] in ("done", "migrated") and h["stage"] != "none" and order(kind, h["stage"]) <= cur:
            latest[h["stage"]] = i
    entries = sorted((i, task["history"][i]) for i in latest.values())
    known, readers, first_bad, why = {}, {}, None, {}

    def mark(f, at, reason):
        """When a stage read `f` before entry `at`: why `f` is stale, and the earliest such stage as the first stale."""
        nonlocal first_bad
        before = [s for s in readers.get(f, ()) if latest[s] < at]
        if before:
            s = min(before, key=lambda x: order(kind, x))
            if first_bad is None or order(kind, s) < order(kind, first_bad):
                first_bad = s
            why[f] = reason

    for i, h in entries:
        arts = h.get("artifacts") or {}
        for f, hsh in (arts.get("in") or {}).items():
            if f.rstrip("/") in NOT_TRACKED:
                continue
            if f in known and known[f] != hsh:
                mark(f, i, f"changed before {h['stage']} ran")
            known[f] = hsh
            readers.setdefault(f, []).append(h["stage"])
        for f, hsh in (arts.get("out") or {}).items():
            if f.rstrip("/") in NOT_TRACKED:
                continue
            known[f] = hsh
    for f, hsh in known.items():
        p = os.path.join(d, f.rstrip("/"))
        current = short_hash(p) if os.path.exists(p) else None
        if current != hsh:
            mark(f, len(task["history"]), "changed since" if current else "missing since")
    if first_bad is None:
        return [], {}
    bad = order(kind, first_bad)
    stages = sorted({h["stage"] for _, h in entries if order(kind, h["stage"]) >= bad}, key=lambda s: order(kind, s))
    return stages, why
