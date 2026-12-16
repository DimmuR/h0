"""A task as people and programs see it: show, show --json (ladder, runs, files, totals), list, env."""

import os
import re

from h0_tbase import (
    Refused,
    all_task_dirs,
    ctx_of_dir,
    lane_of,
    load,
    needs_unmet,
    next_stages,
    now,
    order,
    order_list,
    parse_stage,
    pending_redo,
    phase_count,
    stage_name,
    task_ladder,
    uses_prs,
)
from h0_tchecks import acceptance_lock, changed_checks, resource_class
from h0_tlife import stale

READ_FIRST = {"change": ("handover.md", "pr-draft.md"), "feedback": ("replies.md", "pr-body-new.md"),
              "restack": ("handover.md",), "investigate": ("findings.md",), "research": ("research.md",)}


def show(ctx, d):
    """The task's status for a person: ids, stage, next step, lock, block, redo, needs, checks, mailbox, history."""
    task = load(d)
    kind = task["kind"]
    risk = task["risk"]
    out = [f"{task['id']} · {task['title']}",
           (f"{kind} · lane {lane_of(task) or '-'} · risk {risk['level']} (floor {risk['floor']}) · "
           f"issue {('#' + str(task['issue'])) if task.get('issue') else '-'} · "
           f"PR {('#' + str(task['pr'])) if task.get('pr') else '-'} · {resource_class(task)}"),
           f"stage {task['stage']} · status {task['status']} · target {task['target']}"]
    nxt = next_stages(task, d)
    if nxt and order(kind, nxt[0]) <= order(kind, task["target"]):
        phases = phase_count(d)
        label = " or ".join(nxt)
        if nxt[0].startswith("implement:") and phases:
            label += f" (phase {parse_stage(kind, nxt[0])[1]} of {phases})"
        out.append(f"next: {label}")
    if task.get("lock"):
        lk = task["lock"]
        out.append(f"running: {lk['stage']} ({lk['mode']}, run {lk['run']}, pid {lk['pid']}, since {lk['since']})")
        out += [f"  {line}" for line in run_steps(d, lk)[-5:]]
    if task.get("block"):
        b = task["block"]
        out.append(f"blocked since {b.get('since')}: {b.get('question') or '-'}; partial work: {b.get('partial') or '-'}")
    for r in pending_redo(task):
        out.append(f"redo: {r['question']} → {r['choice']}"
                   + (f" (revert {r['commit']} first)" if r.get("commit") else ""))
    if task.get("needs"):
        unmet = needs_unmet(ctx, task)
        out.append(f"needs: {', '.join(task['needs'])}" + (f" (waiting for {', '.join(unmet)})" if unmet else " (met)"))
    if task.get("parent"):
        out.append(f"parent: {task['parent']}")
    res = {k: v for k, v in (task.get("resources") or {}).items() if v}
    if res:
        out.append("resources: " + " · ".join(f"{k} {v}" for k, v in res.items()))
    if risk.get("why"):
        out.append("risk why: " + "; ".join(risk["why"]))
    acc = acceptance_lock(d, task)
    if acc:
        line = f"acceptance checks: locked {acc['hash']} by {acc['by']} at {acc['at']}"
        line += f" ({acc['why']})" if acc.get("why") else ""
        changed = changed_checks(d, task)
        out.append(line + (f"; changed since: {', '.join(changed)}" if changed else ""))
    import h0_mailbox
    waiting = h0_mailbox.read_mailbox(ctx, task["id"])
    if waiting:
        carried = sum(1 for e in waiting if e["carried"])
        out.append(f"mailbox: {len(waiting) - carried} new, {carried} carried")
    stages, why = stale(d, task)
    if stages:
        out.append(f"stale: {', '.join(stages)} ({'; '.join(f'{f} {w}' for f, w in why.items())})")
    if task["history"]:
        out.append("history:")
        for h in task["history"][-6:]:
            out.append(f"  {h.get('end') or h.get('start')}  {h['stage']}  {h.get('mode')}  {h['outcome']}"
                       + (f"  run {h['run']}" if h.get("run") else "") + (f"  {h['notes']}" if h.get("notes") else ""))
    return "\n".join(out)


def clean_note(text):
    """A run's note for a person: a leading "Round 2:" / "Phase 1:" dropped, the first letter capitalised."""
    t = re.sub(r"^\s*(round|phase|r|p)\s*\d+\s*[:.\-–—]\s*", "", text or "", flags=re.I).strip()
    return t[:1].upper() + t[1:] if t else None


def run_rows(ctx, d, task, rows):
    """Every run of the task in order, the taken-back marks among them and the running one at the end:
    [{stage, outcome (done, failed, stopped, blocked, rewound, running), start, end, minutes, tokens, run, mode,
    note, files [{rel, path, name, words, group, kind}], logs}]."""
    import h0_files
    import h0_qbase
    import h0_qcost
    import h0_qreport
    rep = h0_qreport.task_report(ctx, d, task, rows)
    by_run = {x["run"]: x for x in rep["runs"] if x.get("run")}
    out = []
    for h in task["history"]:
        if h["outcome"] == "migrated":
            continue
        x = by_run.get(h.get("run")) or {}
        if h["outcome"] != "rewound" and not x and h.get("run"):
            continue
        if h["outcome"] != "rewound" and not h.get("run"):
            x = {"minutes": None, "tokens": None}
        rd = os.path.join(d, "runs", h["run"]) if h.get("run") else None
        files = []
        for rel in (h.get("artifacts") or {}).get("out") or {}:
            info = h0_files.describe(rel)
            if info and os.path.exists(os.path.join(d, rel)) and not h0_files.in_nested_task(d, rel):
                files.append({"rel": rel, "path": os.path.join(d, rel), **info})
        log = rd and os.path.join(rd, "session.log")
        out.append({"stage": h["stage"], "outcome": h["outcome"], "start": h.get("start"), "end": h.get("end"),
                    "minutes": x.get("minutes"), "tokens": x.get("tokens"), "run": h.get("run"), "mode": h.get("mode"),
                    "note": clean_note(h.get("notes")), "files": files,
                    "logs": log if log and os.path.isfile(log) else (rd if rd and os.path.isdir(rd) else None)})
    lk = task.get("lock")
    if lk:
        rd = os.path.join(d, "runs", lk["run"]) if lk.get("run") else None
        final, used = h0_qcost.cap_tokens(rd) if rd else (None, None)
        out.append({"stage": lk["stage"], "outcome": "running", "start": lk.get("since"), "end": None,
                    "minutes": h0_qbase.span_min(lk.get("since"), now()) if lk.get("since") else None,
                    "tokens": final if final is not None else used, "run": lk.get("run"), "mode": lk.get("mode"),
                    "note": None, "files": [], "logs": rd if rd and os.path.isdir(rd) else None})
    return out


def run_steps(d, lock):
    """The running stage's progress lines (`runs/<run>/steps.txt`), oldest first; [] when it wrote none."""
    if not lock or not lock.get("run"):
        return []
    try:
        with open(os.path.join(d, "runs", lock["run"], "steps.txt"), encoding="utf-8") as f:
            return [line.rstrip() for line in f if line.strip()]
    except OSError:
        return []


def next_base(d, task, cfg=None):
    """The stage the queue would run next, without its round or phase: after a self-check round with no
    `again` (or at the workflow's round cap) that is the stage after self-check, not another round."""
    import h0_qbase
    import h0_workflow
    kind = task["kind"]
    try:
        nxt = next_stages(task, d)
    except Refused:
        return None
    pick = nxt[0] if nxt else None
    base_now, n_now = parse_stage(kind, task["stage"])
    if base_now == "self-check" and len(nxt) > 1:
        again = h0_qbase.last_result(d, task, task["stage"]).get("again")
        if not again or n_now >= h0_workflow.cap(ctx_of_dir(d), "self_check_rounds"):
            pick = nxt[1]
    return parse_stage(kind, pick)[0] if pick else None


def base_of(kind, stage):
    """A history entry's stage on the ladder, None for one outside it (a feedback round closed
    when its change merged records `merged`)."""
    try:
        return parse_stage(kind, stage)[0]
    except Refused:
        return None


def ladder_view(ctx, d, task, rows=None):
    """The task's stages for its kind, lane and project, in order: state (done, running, next, blocked, failed,
    todo), whether the target reaches it, its runs, tokens, and what it usually costs: usual_run (one run),
    usual_stage (the whole stage for one task), budget (where the queue stops it), spent (counted against the
    budget, since the task last went back to it; the queue stops the stage when spent reaches budget) and ratio
    (tokens / usual_stage)."""
    import h0_qbase
    import h0_qcost
    kind = task["kind"]
    rungs = task_ladder(task, d)
    rows = rows if rows is not None else h0_qbase.jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    runs = run_rows(ctx, d, task, rows)
    cfg = h0_qbase.load_config(ctx)
    usual = h0_qcost.usual_cost(cfg, rows, task, rungs)
    cur = parse_stage(kind, task["stage"])[0]
    reached = -1 if cur == "none" or cur not in order_list(kind) else order_list(kind).index(cur)
    nxt_base = next_base(d, task, cfg)
    lock_base = parse_stage(kind, task["lock"]["stage"])[0] if task.get("lock") else None
    target = order(kind, task["target"])
    out = []
    for r in rungs:
        if r == lock_base:
            state = "running"
        elif r == nxt_base and task["status"] == "blocked:failed":
            state = "failed"
        elif r == nxt_base and task["status"].startswith("blocked:"):
            state = "blocked"
        elif r == nxt_base:
            state = "next"
        elif order_list(kind).index(r) <= reached:
            state = "done"
        else:
            state = "todo"
        mine = [x for x in runs if base_of(kind, x["stage"]) == r]
        real = [x for x in mine if x["outcome"] != "rewound"]
        known = [x["tokens"] for x in real if x["tokens"] is not None]
        b = h0_qcost.stage_budget(ctx, cfg, task, r, rows, d)
        row = {"stage": r, "state": state, "in_target": order(kind, stage_name(r, 1)) <= target, "runs": mine,
               "run_count": len(real), "taken_back": len(mine) - len(real),
               "tokens": sum(known) if known else None,
               "minutes": round(sum(x["minutes"] or 0 for x in real), 2) if real else None,
               "usual_run": usual[r], "usual_stage": b["usual"], "budget": b["budget"], "spent": b["spent"],
               "ratio": round(sum(known) / b["usual"]["tokens"], 2) if b["usual"] and known else None}
        if r == "implement":
            row["phases"] = 1 if lane_of(task) == "lean" else phase_count(d)
        out.append(row)
    return out


def read_first(ctx, d, task):
    """The 1-2 files a person should open now: questions.md while the task waits on a question, then its kind's
    main documents (no PR description in a project without pull requests); only files that exist, each with the
    stage that last wrote it and when."""
    import h0_files
    names = list(READ_FIRST.get(task["kind"], ()))
    if task["status"] == "blocked:question" or task["status"] == "blocked:design":
        names.insert(0, "questions.md")
    ctx_ = ctx_of_dir(d)
    if ctx_ and not uses_prs(ctx_):
        names = [n for n in names if n not in ("pr-draft.md", "pr-body-new.md")]
    out = []
    for rel in names:
        if not os.path.isfile(os.path.join(d, rel)) or len(out) == 2:
            continue
        by = next((h for h in reversed(task["history"]) if rel in ((h.get("artifacts") or {}).get("out") or {})), None)
        out.append({"rel": rel, "path": os.path.join(d, rel), **h0_files.describe(rel),
                    "stage": by and by["stage"], "at": by and by.get("end")})
    return out


def show_json(ctx, d):
    """The task for a program (h0-desk): its fields, next stages, open questions, the files to read first, all its
    files in plain words, totals, and its ladder (see ladder_view)."""
    import h0_files
    import h0_qbase
    import h0_qquestions
    task = load(d)
    try:
        nxt = next_stages(task, d)
    except Refused:
        nxt = []
    rows = h0_qbase.jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    ladder = ladder_view(ctx, d, task, rows)
    runs = [x for st in ladder for x in st["runs"] if x["outcome"] != "rewound"]
    known = [x["tokens"] for x in runs if x["tokens"] is not None]
    measured = [st for st in ladder if st["run_count"] and st["usual_stage"]]
    spent_m = sum(st["tokens"] or 0 for st in measured)
    usual_m = sum(st["usual_stage"]["tokens"] for st in measured)
    starts = [x["start"] for x in runs if x.get("start")]
    ends = [x["end"] for x in runs if x.get("end")]
    totals = {"minutes": round(sum(x["minutes"] or 0 for x in runs), 2), "tokens": sum(known) if known else None,
              "runs": len(runs), "taken_back": sum(st["taken_back"] for st in ladder),
              "first_start": min(starts) if starts else None, "last_end": max(ends) if ends else None,
              "usual_tokens": usual_m or None, "ratio": round(spent_m / usual_m, 2) if usual_m else None,
              "unmeasured": [st["stage"] for st in ladder if st["run_count"] and not st["usual_stage"]]}
    keep = ("id", "title", "kind", "stage", "status", "target", "issue", "pr", "parent", "when", "limit",
            "tested", "lock", "block")
    res = task.get("resources") or {}
    return {"schema": 1, **{k: task.get(k) for k in keep}, "lane": lane_of(task), "dir": d, "next": nxt,
            "branch": res.get("branch"), "worktree": res.get("worktree"), "head_sha": res.get("head_sha"),
            "uses_prs": uses_prs(ctx),
            "questions": h0_qquestions.question_details(d), "read_first": read_first(ctx, d, task),
            "files": h0_files.task_files(d), "totals": totals, "ladder": ladder,
            "steps": run_steps(d, task.get("lock"))}


def list_tasks(ctx):
    """One tab-separated line per task: id, kind, stage, status, target, lane."""
    rows = []
    for d in all_task_dirs(ctx):
        it = load(d)
        rows.append(f"{it['id']}\t{it['kind']}\t{it['stage']}\t{it['status']}\t{it['target']}\t{lane_of(it) or '-'}")
    return "\n".join(rows)


def env_lines(ctx, d):
    """The task's paths and state as KEY=value lines, the form h0-ctx.sh reads."""
    task = load(d)
    res = task.get("resources") or {}
    lines = [f"TASK={d}/task.json", f"TASK_DIR={d}", f"KIND={task['kind']}", f"STAGE={task['stage']}",
             f"STATUS={task['status']}", f"TARGET={task['target']}", f"LANE={lane_of(task) or ''}",
             f"WT={res.get('worktree') or ''}", f"BRANCH={res.get('branch') or ''}", f"DB={res.get('db') or ''}"]
    return "\n".join(lines)
