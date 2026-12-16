"""The day's summary (queue/runs/<date>/SUMMARY.md)."""

import datetime
import glob
import os
import re

import h0_mailbox
import h0_roadmap_map
import h0_rules
import h0_tbase
from h0_qbase import (
    HUMAN_FILES,
    REPORT,
    depth,
    first_line,
    label,
    load_backlog,
    load_config,
    load_task,
    next_stage,
    overlap,
    qdir,
    read_json,
    rel,
    retro_offer,
    short,
)
from h0_qcost import week_pct
from h0_qquestions import blocking_questions, letter, open_questions, other_letters, q_field, q_head, q_sections

SUMMARY = "SUMMARY.md"


def night_runs(ctx, night):
    """The run records of one night's queue run; empty when it left no run.json."""
    st = read_json(qdir(ctx, "runs", night, "run.json")) or {"runs": []}
    return st["runs"]


def latest_night(ctx):
    """The date of the newest queue run folder, or today when there is none."""
    nights = sorted(os.path.basename(p) for p in glob.glob(qdir(ctx, "runs", "*")) if os.path.isdir(p))
    return nights[-1] if nights else datetime.date.today().isoformat()


def readable_tasks(ctx, ids):
    """([(folder, task)], ["<id>: can't be read: <error>"]) for the ids; a missing task is left out."""
    tasks, unreadable = [], []
    for iid in ids:
        try:
            tasks.append(load_task(ctx, iid))
        except h0_tbase.NotFound:
            pass
        except (OSError, ValueError) as e:
            unreadable.append(f"{iid}: can't be read: {type(e).__name__}: {e}")
    return tasks, unreadable


def summary_text(ctx, night):
    """The night's SUMMARY.md text: blocked questions first, then decisions to confirm, ready work, follow-ups,
    approvals, rule changes, the retro, work not reached and the numbers."""
    cfg = load_config(ctx)
    runs = night_runs(ctx, night)
    dispatches = [x for r in runs for x in r.get("dispatches", [])]
    touched = {x["task"] for x in dispatches}
    backlog = load_backlog(ctx)
    ids = [e["id"] for e in backlog["tasks"]] + sorted(touched - {e["id"] for e in backlog["tasks"]})
    tasks, unreadable = readable_tasks(ctx, ids)
    out = [f"# Run summary, {night}", ""]

    out += ["## Blocked: answer these first", ""]
    blocked = [(d, it) for d, it in tasks if it["status"].startswith("blocked:")]
    for d, it in blocked:
        reason = it["status"].split(":", 1)[1]
        out.append(f"### {label(it)} ({reason}, at {it['stage']})")
        out.append("")
        qs = blocking_questions(d, it)
        if reason == "failed":
            notes = next((h.get("notes") for h in reversed(it["history"]) if h["outcome"] == "failed"), None)
            out.append(f"Stage failed twice in a row: {notes or 'no notes'}.")
            part = (it.get("block") or {}).get("partial")
            if part:
                out.append(f"Partial work: {part}")
            out += ["", f"Answer: `{short(it)} retry` or `{short(it)} drop`", ""]
            continue
        if not qs:
            out.append((it.get("block") or {}).get("question") or "No question written (see the task's last run).")
            out += ["", f"Answer: `{short(it)} <answer>`", ""]
            continue
        for head, body in qs:
            rec = letter(q_field(body, "recommended")) or "A"
            body = re.sub(r"\n*^Answer:[ \t]*$\s*\Z", "", body, flags=re.M)
            out += [f"**{q_head(ctx, d, head)}**", "", body, "", f"Answer: `{short(it)} {rec}`", ""]
    out += [f"- {line}" for line in unreadable] + ([""] if unreadable else [])
    if not blocked and not unreadable:
        out += ["Nothing blocked.", ""]

    out += ["## Decided for you — confirm", ""]
    confirm = []
    for d, it in tasks:
        opened = open_questions(d)
        for qid, head, body, kind in opened:
            if kind != "provisional":
                continue
            rec = letter(q_field(body, "recommended")) or "A"
            sha = q_field(body, "commit") or "?"
            form = f"{short(it)} {qid} " if len(opened) > 1 and qid else f"{short(it)} "
            alt = (other_letters(body, rec) or ["B"])[0]
            opts = [ln.strip() for ln in body.splitlines() if re.match(r"\s*- \*\*[A-Z]\*\*", ln)]
            confirm += [f"**{short(it)}: {q_head(ctx, d, head)}**", "", f"Applied {rec} in `{sha}` and went on.", *opts, "",
                        f"Answer: `{form}ok` keeps it · `{form}{alt}` → the next run reverts `{sha}` and applies {alt}",
                        ""]
        for r in h0_tbase.pending_redo(it):
            confirm += [f"- {short(it)} {r['question']}: you chose {r['choice']}; the next run "
                        + (f"reverts `{r['commit']}` and " if r.get("commit") else "") + "applies it first", ""]
    out += confirm or ["Nothing to confirm.", ""]

    out += ["## Ready for you", ""]
    waiting = [(d, it) for d, it in tasks if it["status"] == "waiting:user"]
    for d, it in waiting:
        files = [f for f in HUMAN_FILES if os.path.exists(os.path.join(d, f))]
        text = h0_tbase.read(d, "handover.md")
        what = next(filter(None, (first_line(h0_tbase.read(d, f)) for f in files)), None) or it["title"]
        risk = (h0_tbase.bullets(h0_tbase.section(text, "risk")) or [None])[0]
        page = [REPORT] if os.path.exists(os.path.join(d, REPORT)) else []
        links = " · ".join(rel(ctx, os.path.join(d, f)) for f in page + files[:2])
        out.append(f"- **{label(it)}** ({it['stage']}): {what}"
                   + (f" Biggest risk: {risk}" if risk else "") + (f" ({links})" if links else ""))
    if not waiting:
        out.append("Nothing reached its target.")
    out.append("")

    out += ["## Decided for you", ""]
    decided = []
    for d, it in tasks:
        if it["id"] not in touched:
            continue
        for head, body in q_sections(h0_tbase.read(d, "questions.md")):
            if not re.search(r"blocks:\s*no", body, re.I):
                continue
            ans, rec = q_field(body, "Answer"), q_field(body, "recommended")
            conf = (q_field(body, "confidence") or "").lower()
            against = letter(ans) and letter(rec) and letter(ans) != letter(rec)
            if conf.startswith("low") or against:
                why = f"picked {letter(ans)} against the recommended {letter(rec)}" if against else "low confidence"
                decided.append(f"- {short(it)}: {q_head(ctx, d, head)}: {ans or '-'} ({why})")
    out += decided or ["Nothing low-confidence or against the recommendation."]
    out.append("")

    out += ["## Follow-ups", ""]
    triage = h0_mailbox.read_mailbox(ctx, "backlog")
    out += [f"- {e['entry'].get('title') or e['entry'].get('body', '')[:80]} "
            f"(from {e['from'].get('task')}){h0_mailbox.also(e)}" for e in triage] or ["None."]
    out.append("")

    out += ["## Pending approvals", ""]
    approvals = h0_mailbox.read_mailbox(ctx, "project")
    for e in approvals:
        en = e["entry"]
        out.append(f"- {en.get('kind', '?')}: {en.get('title') or en.get('body', '')[:80]} "
                   f"(from {e['from'].get('task')}){h0_mailbox.also(e)} — `A-{e['id'][:4]} ok` / `A-{e['id'][:4]} no`")
    if not approvals:
        out.append("None.")
    out.append("")

    changed = [ln for ln in h0_rules.recent(ctx, 1) if not ln.startswith("no rule")]
    if changed:
        out += ["## Rules and lessons changed (no answer needed)", ""] + [f"- {ln}" for ln in changed] + [""]

    retro = retro_offer(ctx)
    if retro:
        out += ["## Retro", "", retro, ""]

    out += ["## Not reached", ""]
    reasons = {}
    for r in runs:
        reasons.update(r.get("not_reached") or {})
    stopped = {x["task"]: x["stopped"] for x in dispatches if x.get("stopped")}
    nr = []
    for d, it in tasks:
        if it["status"].startswith("blocked:") or it["status"] in ("waiting:user", "done"):
            continue
        nxt = next_stage(d, it, cfg)
        if nxt is None:
            continue
        why = reasons.get(it["id"]) or (f"stopped: {stopped[it['id']]}" if it["id"] in stopped else "not tried")
        if it["id"] in stopped and it["status"] == "ready":
            why = f"stopped: {stopped[it['id']]}"
        nr.append(f"- {label(it)}: at {it['stage']}, next {nxt}; {why}")
    out += nr or ["Everything in the backlog was reached."]
    out.append("")

    out += ["## Numbers", ""]
    tokens = sum(r.get("tokens") or 0 for r in runs)
    wall = 0.0
    for r in runs:
        if r.get("started") and r.get("ended"):
            wall += (datetime.datetime.fromisoformat(r["ended"]) - datetime.datetime.fromisoformat(r["started"])
                     ).total_seconds() / 60
    stops = ", ".join(sorted({r["stopped_by"] for r in runs if r.get("stopped_by")}))
    out.append(f"- wall time {wall:.0f} min; {tokens / 1e6:.1f}M usage tokens{week_pct(tokens, cfg)}"
               + (f"; ended by: {stops}" if stops else ""))
    per = {}
    for x in dispatches:
        per.setdefault(x["task"], []).append(f"{x['stage']} {x['outcome']}")
    for iid, stages in per.items():
        out.append(f"- {iid}: {', '.join(stages)}")
    if waiting:
        order_ = sorted(waiting, key=lambda p: depth(ctx, p[1]))
        out.append("- push order: " + " → ".join(short(it) for _, it in order_))
        clashes = [f"{short(a)} / {short(b)}" for i, (_, a) in enumerate(order_) for _, b in order_[i + 1:]
                   if overlap(a.get("areas") or [], b.get("areas") or [])]
        if clashes:
            out.append("- overlapping areas: " + ", ".join(clashes))
    return "\n".join(out) + "\n"


def summary_file(ctx, night=None):
    """The run's summary, SUMMARY.md, or None."""
    path = qdir(ctx, "runs", night or latest_night(ctx), SUMMARY)
    return path if os.path.isfile(path) else None


def summary(ctx, night=None):
    """Writes the night's SUMMARY.md (latest night by default); returns its path and text."""
    night = night or latest_night(ctx)
    path = qdir(ctx, "runs", night, SUMMARY)
    text = summary_text(ctx, night)
    h0_roadmap_map.write_file(path, text)
    return path, text
