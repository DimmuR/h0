"""The queue as people and programs see it: state, rows with causes, the machine view, list/status text, leftovers."""

import contextlib
import datetime
import glob
import os
import re
import subprocess
import time

import h0_machine
import h0_mailbox
import h0_platform
import h0_roadmap
import h0_tbase
import h0_tchecks
import h0_tview
from h0_qbase import (
    DEFAULT_CONFIG,
    LANES,
    REPORT,
    all_tasks,
    base_of,
    jsonl,
    label,
    load_backlog,
    load_config,
    load_task,
    many,
    next_stage,
    p75,
    qdir,
    queue_ref,
    queue_title,
    read_json,
    rel,
    retro_offer,
    samples,
    short,
    stage_class,
    task_pool,
    ts,
    when_text,
)
from h0_qcost import BUDGET_Q, LIMIT_Q, cap_tokens, comparable, expected_usage, stage_budget, usage_text, usual_cost
from h0_qquestions import again, blocking_questions, open_questions, q_field, question_details
from h0_qrun import PICKABLE, candidates, memory_short, running_pid, slots

STOPPED_BY = {"nothing left that fits": "nothing left it could start"}
WHY_CODES = (("starts at", "not_before"), ("stopped at its stop time", "stop_time"), ("waits for you", "question"),
             ("waits for ", "needs"), ("parent ", "needs"), ("memory", "stack_memory"), ("slot:", "slot"),
             ("areas overlap", "areas"), ("queue paused", "paused"), ("project paused", "paused"),
             ("usage limit", "held"), ("weekly usage", "held"), ("usage ", "held"),
             ("running elsewhere", "running_elsewhere"), ("resources could not", "setup"), ("start refused", "setup"),
             ("no skill", "setup"), ("at target", "at_target"))
LEFTOVER_KINDS = {"worktree": ("worktree", "worktrees"), "db": ("database", "databases"),
                  "stack": ("dev stack", "dev stacks"), "branch": ("branch", "branches"), "dir": ("temp dir", "temp dirs")}


def going_run(ctx):
    """The queue serving this project now: {pid, started, until (None), limits, not_reached}, else None."""
    pid = running_pid(ctx)
    if pid is None or h0_machine.paused() or h0_machine.paused(ctx):
        return None
    lim = slots(load_config(ctx))
    for path in sorted(glob.glob(qdir(ctx, "runs", "*", "run.json")), reverse=True):
        for r in reversed((read_json(path) or {}).get("runs") or []):
            if r.get("pid") == pid and not r.get("ended"):
                return {"pid": pid, "started": r.get("started"), "until": None, "limits": lim,
                        "not_reached": r.get("not_reached") or {}}
    return {"pid": pid, "started": None, "until": None, "limits": lim, "not_reached": {}}


def last_run(ctx):
    """The newest run record of this project (run.json entries), else None."""
    best = None
    for path in glob.glob(qdir(ctx, "runs", "*", "run.json")):
        for r in (read_json(path) or {}).get("runs") or []:
            if r.get("started") and (best is None or r["started"] > best["started"]):
                best = r
    return best


def idle_state(ctx, now_=None):
    """Why nothing is served here now: {"kind": never|stopped|crashed|paused|not served, "text", "start"};
    None while the queue serves this project."""
    if going_run(ctx):
        return None
    mp, pp = h0_machine.paused(), h0_machine.paused(ctx)
    if mp or pp:
        rec = mp or pp
        return {"kind": "paused", "text": f"{'queue' if mp else 'project'} paused {when_text(rec.get('since'), now_)}"
                + (f" · {rec['why']}" if rec.get("why") else ""),
                "start": "h0-queue.py resume" + ("" if mp else " --project")}
    st = h0_machine.service_state(now_)
    if st["state"] == "running":
        return {"kind": "not served", "text": "the queue runs but doesn't serve this project",
                "start": "h0-queue.py projects add ."}
    start = "systemctl --user start h0-queue" if h0_platform.systemd_user() else "h0-queue.py serve"
    return {"kind": st["state"], "text": st["text"], "start": start}


def queue_state(ctx, work=None):
    """The queue as the user sees it: the going run (or why none is going), then reviews and work in
    the order they start. Each entry: id, label, pr, state (running, next, waiting, blocked,
    finished), stage, next, why."""
    cfg = load_config(ctx)
    run_ = going_run(ctx)
    rows_ = samples(ctx)
    out = {"run": run_, "idle": None if run_ else idle_state(ctx), **{lane: [] for lane in LANES}}
    for iid, d, task, nxt, why in candidates(ctx, cfg, load_backlog(ctx)):
        if work and (task is None or h0_roadmap.work_of(ctx, d, task) != work):
            continue
        row = {"id": iid, "label": label(task) if task else iid, "pr": (task or {}).get("pr"),
               "ref": queue_ref(task) if task else iid, "title": queue_title(task) if task else None,
               "stage": (task or {}).get("stage"), "next": nxt, "why": why,
               "again": again(task, nxt) if task else None, "when": (task or {}).get("when") or None,
               "limit": ((task or {}).get("limit") or {}).get("tokens")}
        if task is not None and nxt:
            exp = expected_usage(ctx, cfg, task, rows_)
            row.update(expected=exp, usage=usage_text(cfg, exp))
        st = (task or {}).get("status") or ""
        if task is None:
            row["state"] = "blocked"
        elif st == "running":
            lk = task.get("lock") or {}
            row.update(state="running", stage=lk.get("stage") or task["stage"], since=lk.get("since"))
        elif st.startswith("blocked:"):
            row["state"] = "blocked"
        elif st == "done" or nxt is None:
            row["state"] = "finished"
        elif why:
            row["state"] = "waiting"
        else:
            row["state"] = "next"
            late = (run_ or {}).get("not_reached", {}).get(iid)
            if late:
                row.update(state="waiting", why=late)
            elif not run_:
                base = base_of(nxt)
                cls = stage_class(task, base, cfg)
                stack = cls != "light" and base in cfg["stack_stages"]
                short_mem = memory_short(cfg, 0, 0) if stack else None
                if short_mem:
                    row.update(state="waiting", why=short_mem)
        out[task_pool(task)].append(row)
    return out


def why_code(why):
    """A stable code for why a row waits, for a program that groups them: not_before, stop_time, question,
    needs, stack_memory, slot, areas, paused, held, running_elsewhere, setup, at_target, other."""
    if not why:
        return None
    for start, code in WHY_CODES:
        if why.startswith(start) or (start in ("memory", "usage ", "weekly usage", "usage limit") and start in why):
            return code
    return "other"


def cause(d, task):
    """Why a task stopped and what the user does about it: {"code", "text", "action", "question"} with code
    cost_cap (action raise: answer its question B), question (answer), failed (retry), conflict (open), needs
    (none), user (open: it waits for the user to test it), or None while nothing stops it."""
    st = task.get("status") or ""
    if st in ("blocked:question", "blocked:design"):
        qs = question_details(d)
        q = qs[0] if qs else None
        title = (q or {}).get("title") or ""
        if BUDGET_Q in title or LIMIT_Q in title:
            return {"code": "cost_cap", "text": title, "action": "raise", "question": q}
        return {"code": "question", "text": title or "waits for your answer", "action": "answer", "question": q}
    if st == "blocked:failed":
        last = next((h for h in reversed(task.get("history") or []) if h.get("outcome") == "failed"), {})
        return {"code": "failed", "text": h0_tview.clean_note(last.get("notes")) or f"{last.get('stage')} failed twice",
                "action": "retry", "question": None}
    if st == "blocked:conflict":
        return {"code": "conflict", "text": "its branch conflicts with the base", "action": "open", "question": None}
    if st == "blocked:needs":
        return {"code": "needs", "text": "waits for another task", "action": None, "question": None}
    if st == "waiting:user":
        return {"code": "user", "text": "ready for you to test it", "action": "open", "question": None}
    return None


def live_run(d, task, cfg):
    """The running stage's numbers: {"tokens" so far, "cap" it runs under, "stack": holds a dev stack}."""
    lk = task.get("lock") or {}
    rd = os.path.join(d, "runs", lk["run"]) if lk.get("run") else None
    tokens = cap = None
    if rd and os.path.isfile(os.path.join(rd, "cap.log")):
        with open(os.path.join(rd, "cap.log"), encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = re.search(r"used (\d+) of (\d+)", ln)
                if m:
                    tokens, cap = int(m.group(1)), int(m.group(2))
    final, _ = cap_tokens(rd) if rd else (None, None)
    base = base_of(lk.get("stage") or task["stage"])
    known = base in h0_tchecks.STAGES.get(task["kind"], {})
    cls = stage_class(task, base, cfg) if known else "light"
    return {"tokens": final if final is not None else tokens, "cap": cap,
            "stack": cls != "light" and (base in cfg["stack_stages"] or (base == "refine" and bool(task.get("source"))))}


def runner_tool(cfg):
    """The AI tool the queue's stage command runs (claude by default), by its executable's name."""
    names = [os.path.basename(str(x)) for x in cfg.get("command") or []]
    for known in ("claude", "codex", "agy", "gemini"):
        if known in names:
            return known
    return names[0] if names else None


def review_models(ctx):
    """The project's review model setting and the models it can pick, for h0-desk."""
    import h0_reviewmodel
    return h0_reviewmodel.summary(ctx)


def queue_json(ctx, work=None, now_=None):
    """queue_state as data for a program (h0-desk): the going run or why none is going, then reviews
    and work in start order, each with where it stands on its ladder (progress done/total), minutes
    since its running stage started, its open question when it waits on one, and the tool that runs
    the stages. Nothing a caller would have to work out from h0's files."""
    st = queue_state(ctx, work)
    cfg = load_config(ctx)
    tool = runner_tool(cfg)
    rows_ = jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    now = datetime.datetime.fromtimestamp(now_ or time.time())

    def item(r):
        """One queue row for the desk: the row plus kind, lane, why it waits, cause, progress, question, costs."""
        out = dict(r, tool=tool, progress=None, question=None, elapsed_min=None, kind=None, lane=None,
                   why_code=None, cause=None, tokens=None, cap=None, stack=None, usual_tokens=None,
                   usual_minutes=None, budget=None)
        try:
            d, task = load_task(ctx, r["id"])
        except (h0_tbase.NotFound, OSError, ValueError, KeyError):
            return out
        out["kind"] = task["kind"]
        out["lane"] = task_pool(task)
        out["why_code"] = why_code(r.get("why")) if r["state"] in ("waiting", "next") and r.get("why") else (
            {"paused": "paused", "never": "queue_down", "stopped": "queue_down", "crashed": "queue_down",
             "not served": "not_served"}.get((st["idle"] or {}).get("kind")) if r["state"] in ("waiting", "next") else None)
        out["cause"] = cause(d, task) if r["state"] in ("blocked", "finished") else None
        nxt_base = base_of(r.get("next") or r.get("stage") or "none")
        if r["state"] == "running":
            out.update(live_run(d, task, cfg))
            nxt_base = base_of(r.get("stage") or "none")
        if nxt_base in h0_tchecks.STAGES.get(task["kind"], {}) and r["state"] in ("running", "next", "waiting"):
            u = usual_cost(cfg, rows_, task, [nxt_base])[nxt_base]
            m = comparable(cfg, [x for x in rows_ if x.get("task") != task["id"]], task["kind"], nxt_base, task.get("lane"))
            out["usual_tokens"] = u["tokens"] if u else None
            out["usual_minutes"] = round(p75([x["minutes"] for x in m if x.get("minutes")]), 1) if u and any(
                x.get("minutes") for x in m) else None
            b = stage_budget(ctx, cfg, task, nxt_base, rows_, d)
            out["budget"] = {"budget": b["budget"], "spent": b["spent"]}
        steps = list(h0_tbase.task_ladder(task, d))
        base = (r.get("stage") or "none").split(":", 1)[0]
        if r["state"] == "finished" or (base not in steps and base != "none"):
            done = len(steps)  # past its ladder: on GitHub, merged, done
        else:
            done = steps.index(base) + (0 if r["state"] == "running" else 1) if base in steps else 0
        out["progress"] = {"done": done, "total": len(steps)}
        if r["state"] in ("blocked", "waiting"):
            qs = question_details(d)
            out["question"] = qs[0] if qs else None
        if r["state"] == "running" and r.get("since"):
            try:
                out["elapsed_min"] = max(0, int((now - datetime.datetime.fromisoformat(r["since"])).total_seconds() // 60))
            except ValueError:
                pass
        return out

    return {"schema": 1, "project": os.path.basename(os.path.dirname(os.path.realpath(ctx))), "ctx": os.path.realpath(ctx),
            "run": st["run"], "idle": st["idle"], "auto": auto_summary(ctx), "review_models": review_models(ctx),
            **{lane: [item(r) for r in st.get(lane, [])] for lane in LANES}}


def auto_summary(ctx):
    """The project's auto block for h0-desk, or None when it can't be read."""
    import h0_qauto
    try:
        return h0_qauto.summary(ctx)
    except (OSError, ValueError, KeyError):
        return None


def _age(iso, now):
    """Seconds since an ISO time (0 at least), or None when it can't be read."""
    with contextlib.suppress(TypeError, ValueError):
        t = datetime.datetime.fromisoformat(iso)
        if t.tzinfo:
            return max(0, int(now - t.timestamp()))
        return max(0, int(now - time.mktime(t.timetuple())))
    return None


def machine_json(now_=None):
    """This machine's queue for a program (h0-desk), every served project at once, without starting anything
    (the usage reading comes from h0-usage.py's cache): service, pause, what holds new stages (`held`: the
    dispatcher's own reason from its last beat, else worked out by the same function), weekly usage, memory and
    dev stacks, CPU load, tokens today and in the last hour, and per project its slots and row counts."""
    now = now_ or time.time()
    s = h0_machine.settings()
    svc = h0_machine.service_state(now)
    hb = h0_machine._read(h0_machine.heartbeat_path()) or {}
    reading = h0_machine.read_usage_cache()
    mpause = h0_machine.paused()
    if svc["state"] == "running" and "held" in hb:
        held = hb.get("held")
    else:
        held = h0_machine.hold(mpause, 0, reading, now=now, s=s)
    claude = (s.get("providers") or {}).get("claude") or {}
    weekly = (reading or {}).get("weekly") or {}
    usage = {"known": bool(reading and weekly.get("percent") is not None), "weekly_pct": weekly.get("percent"),
             "resets_at": weekly.get("resets_at"), "threshold_pct": claude.get("weekly_max_pct"),
             "reading_at": (reading or {}).get("at"), "reading_age_s": _age((reading or {}).get("at"), now),
             "models": {name: {"pct": (m or {}).get("percent"), "threshold_pct": (claude.get("models") or {}).get(name)}
                        for name, m in ((reading or {}).get("models") or {}).items()}}
    day = datetime.date.fromtimestamp(now).isoformat()
    hour_ago = ts(now - 3600)
    projects, today_all, hour_all = [], 0, 0
    for c in h0_machine.projects():
        cfg = load_config(c)
        rows = jsonl(os.path.join(c, "metrics", "stage-runs.jsonl"))
        today = sum(r.get("tokens") or 0 for r in rows if (r.get("end") or "")[:10] == day)
        hour = sum(r.get("tokens") or 0 for r in rows if (r.get("end") or "") >= hour_ago)
        counts = {lane: {"running": 0, "stopped": 0, "you": 0, "next": 0} for lane in LANES}
        with contextlib.suppress(Exception):
            q = queue_json(c, now_=now)
            for lane in LANES:
                for r in q[lane]:
                    k = counts[lane]
                    code = (r.get("cause") or {}).get("code")
                    if r["state"] == "running":
                        k["running"] += 1
                        today += r.get("tokens") or 0
                        hour += r.get("tokens") or 0
                    elif code in ("question", "cost_cap", "user"):
                        k["you"] += 1
                    elif r["state"] == "blocked":
                        k["stopped"] += 1
                    elif r["state"] in ("next", "waiting"):
                        k["next"] += 1
        today_all, hour_all = today_all + today, hour_all + hour
        projects.append({"name": os.path.basename(os.path.dirname(c)), "path": os.path.dirname(c), "ctx": c,
                         "served": True, "paused": h0_machine.paused(c), "slots": slots(cfg), "counts": counts,
                         "uses_prs": h0_tbase.uses_prs(c),
                         "tokens_today": today})
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    return {"schema": 1, "at": ts(now),
            "service": {**{k: svc.get(k) for k in ("state", "pid", "since", "text")}, "heartbeat_at": hb.get("at"),
                        "heartbeat_age_s": int(now - hb["epoch"]) if hb.get("epoch") else None,
                        "tick_s": hb.get("tick_s"), "log": os.path.join(h0_machine.state_dir(), "serve.log")},
            "paused": mpause, "held": held, "usage": usage,
            "memory": {"total_gb": round(h0_platform.total_gb() or 0, 1) or None,
                       "available_gb": None if h0_platform.available_gb() is None else round(h0_platform.available_gb(), 1),
                       "stack_gb": s.get("stack_gb", DEFAULT_CONFIG["stack_gb"]),
                       "stacks": hb.get("stacks") or [] if svc["state"] in ("running", "stuck") else []},
            "cpu": {"load1": None if load1 is None else round(load1, 2), "cores": os.cpu_count()},
            "tokens": {"today": today_all, "last_hour": hour_all},
            "projects": projects}


def task_title(ctx, iid, cache):
    """The task's title, read once per id into cache; None when the task can't be loaded."""
    if iid not in cache:
        try:
            cache[iid] = load_task(ctx, iid)[1].get("title")
        except (h0_tbase.NotFound, OSError, ValueError, KeyError):
            cache[iid] = None
    return cache[iid]


def machine_history(hours=6, now_=None):
    """The stages that ran on this machine in the last `hours` (every served project; the running ones with end
    null) and the memory samples in that window, for a timeline."""
    now = now_ or time.time()
    since = ts(now - hours * 3600)
    stages = []
    for c in h0_machine.projects():
        name = os.path.basename(os.path.dirname(c))
        cfg = load_config(c)
        rows = jsonl(os.path.join(c, "metrics", "stage-runs.jsonl"))
        titles = {}
        for r in rows:
            if (r.get("end") or "") < since:
                continue
            m = comparable(cfg, [x for x in rows if x.get("task") != r.get("task") and x.get("outcome") == "done"],
                           r.get("kind"), base_of(r.get("stage", "")), r.get("lane"))
            mins = [x["minutes"] for x in m if x.get("minutes")]
            stages.append({"project": name, "task": r.get("task"), "title": task_title(c, r.get("task"), titles),
                           "lane": task_pool({"kind": r.get("kind")}), "stage": r.get("stage"),
                           "start": r.get("start"), "end": r.get("end"), "outcome": r.get("outcome"),
                           "tokens": r.get("tokens"),
                           "usual_minutes": round(p75(mins), 1) if len(mins) >= cfg["min_samples"] else None})
        with contextlib.suppress(Exception):
            q = queue_json(c, now_=now)
            for lane in LANES:
                for r in q[lane]:
                    if r["state"] == "running":
                        stages.append({"project": name, "task": r["id"], "title": r.get("title") or r.get("label"),
                                       "lane": lane, "stage": r.get("stage"), "start": r.get("since"), "end": None,
                                       "outcome": "running", "tokens": r.get("tokens"),
                                       "usual_minutes": r.get("usual_minutes")})
    stages.sort(key=lambda x: x.get("start") or "")
    mem = [{"at": m["at"], "available_gb": m.get("available_gb"), "stacks": m.get("stacks")}
           for m in h0_machine.memory_rows(now - hours * 3600)]
    return {"schema": 1, "from": since, "to": ts(now), "stages": stages, "memory": mem}


def list_text(ctx, work=None):
    """The `list` text: whether the queue serves the project, then reviews, work and errands with their state and next
    stage; without work, also how many notes wait in the backlog mailbox."""
    st = queue_state(ctx, work)
    if work and not any(st[lane] for lane in LANES):
        return f"nothing of {work} in the backlog"
    run_ = st["run"]
    lines = [f"project {os.path.basename(os.path.dirname(os.path.abspath(ctx)))}"]
    if run_:
        lim = run_["limits"]
        lines.append(f"queue serving (pid {run_['pid']}): reviews {lim['review']} at once, work {lim['work']} at once, "
                     f"errands {lim.get('errand', 1)} at once")
    else:
        idle = st["idle"] or {}
        lines.append(f"not served: {idle.get('text', '?')} (start: {idle.get('start', '?')})")
    for name, key in (("reviews", "review"), ("work", "work"), ("errands", "errand")):
        rows = [r for r in st[key] if r["state"] != "finished"]
        done = len(st[key]) - len(rows)
        lines.append(f"{name}: {len(rows) or 'empty'}" + (f" (+{done} finished, waiting for you)" if done else ""))
        for i, r in enumerate(rows, 1):
            what = (f"{r['stage']} since {r.get('since') or '?'}" if r["state"] == "running"
                    else f"next {r['next'] or '-'}")
            lines.append(f"  {i}. {r['label']}\t{r['state']}\t{what}" + (f"\t{r['why']}" if r["why"] and
                                                                          r["state"] != "running" else "")
                         + (f"\t{r['usage']}" if r.get("usage") else ""))
    if work:
        return "\n".join(lines)
    triage = h0_mailbox.read_mailbox(ctx, "backlog")
    if triage:
        lines.append(f"not queued: {len(triage)} notes and leads in mailbox/backlog (h0-mailbox.py read backlog)")
    return "\n".join(lines)


def status_text(ctx, work=None):
    """The `status` text: the backlog's tasks grouped as blocked, to confirm, running, ready, waiting and other;
    without work, also mailboxes, pending approvals, a retro offer and leftovers."""
    cfg = load_config(ctx)
    backlog = load_backlog(ctx)
    ids = [e["id"] for e in backlog["tasks"]]
    groups = {"blocked": [], "confirm": [], "running": [], "ready": [], "waiting": [], "other": []}
    for iid in ids:
        try:
            d, it = load_task(ctx, iid)
        except h0_tbase.NotFound:
            if not work:
                groups["other"].append(f"{iid}: no task")
            continue
        except (OSError, ValueError) as e:
            if not work:
                groups["blocked"].append(f"{iid}: can't be read: {type(e).__name__}: {e}")
            continue
        if work and h0_roadmap.work_of(ctx, d, it) != work:
            continue
        st = it["status"]
        line = f"{label(it)}: {it['stage']}, {st}, target {it['target']}"
        groups["confirm"] += [f"{short(it)} {head} (applied in {q_field(body, 'commit') or '?'})"
                              for _, head, body, kind in open_questions(d) if kind == "provisional"]
        if st.startswith("blocked:"):
            qs = blocking_questions(d, it)
            if qs:
                line += f" — {qs[0][0]}"
            groups["blocked"].append(line)
        elif st == "running":
            lk = it.get("lock") or {}
            groups["running"].append(line + f" ({lk.get('stage')} since {lk.get('since')})")
        elif st in PICKABLE and next_stage(d, it, cfg):
            groups["ready"].append(line + f", next {next_stage(d, it, cfg)}")
        elif st.startswith("waiting:") or st in PICKABLE:
            page = os.path.join(d, REPORT)
            groups["waiting"].append(line + (f" (report: {rel(ctx, page)})" if os.path.exists(page) else ""))
        else:
            groups["other"].append(line)
    out = []
    for name, rows in groups.items():
        if rows:
            out.append(f"{name}:")
            out += [f"  {r}" for r in rows]
    if work:
        return "\n".join(out) or f"nothing of {work} in the backlog"
    counts = h0_mailbox.counts(ctx)
    if counts:
        out.append("mailboxes: " + ", ".join(f"{k} {new} new" + (f" {c} carried" if c else "")
                                             for k, (new, c) in counts.items()))
    approvals = h0_mailbox.read_mailbox(ctx, "project")
    if approvals:
        out.append(f"pending approvals ({len(approvals)}):")
        out += [f"  {e['id']} {e['entry'].get('kind', '?')}: {e['entry'].get('title', '')}{h0_mailbox.also(e)}"
                for e in approvals]
    retro = retro_offer(ctx)
    if retro:
        out.append(retro)
    left = leftovers_text(ctx)
    if left:
        out.append(left)
    return "\n".join(out) or "backlog empty"


def leftovers(ctx):
    """What finished work left behind and still exists: open manifest lines of runs nobody runs now
    and of done tasks. Worktrees, dirs, stacks and branches are checked on disk; a database counts
    only in a manifest with something else still there (status never queries the database)."""
    busy = {os.path.realpath(d) for d, it in all_tasks(ctx) if it.get("status") != "done"}
    heads = {}
    counts, places = {}, 0
    for man in glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "created.txt"), recursive=True):
        d = os.path.realpath(os.path.dirname(man))
        if d in busy or any(d.startswith(b + os.sep) for b in busy):
            continue
        main, found, dbs = None, {}, 0
        with open(man, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if ln.startswith("main:"):
                    main = ln.split(":", 1)[1].strip()
                parts = ln.split() if not ln.startswith("#") else []
                if len(parts) < 2 or parts[0] not in LEFTOVER_KINDS:
                    continue
                kind, what = parts[0], parts[1]
                if kind == "db":
                    dbs += 1
                    continue
                if kind == "branch":
                    if main not in heads:
                        r = subprocess.run(["git", "-C", main or ctx, "for-each-ref", "--format=%(refname:short)",
                                            "refs/heads"], capture_output=True, text=True, check=False)
                        heads[main] = set(r.stdout.split()) if r.returncode == 0 else None
                    there = heads[main] is None or what in heads[main]
                elif kind == "stack":
                    there = os.path.isdir(os.path.join(ctx, "stacks", what))
                else:
                    there = os.path.exists(what)
                if there:
                    found[kind] = found.get(kind, 0) + 1
        if found:
            if dbs:
                found["db"] = dbs
            for k, n in found.items():
                counts[k] = counts.get(k, 0) + n
            places += 1
    return counts, places


def leftovers_text(ctx):
    """One line counting what finished work left behind, '' when nothing."""
    counts, places = leftovers(ctx)
    if not counts:
        return ""
    what = ", ".join(("up to " if k == "db" else "") + many(counts[k], *LEFTOVER_KINDS[k])
                     for k in LEFTOVER_KINDS if k in counts)
    return f"leftovers of finished work: {what} (from {many(places, 'run', 'runs')}); say 'clean up' to see and remove them"
