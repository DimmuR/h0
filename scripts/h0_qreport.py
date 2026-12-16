"""Per-task numbers: runs, review findings, questions, the user's minutes (h0-queue.py report)."""

import datetime
import glob
import os
import re

import h0_tbase
from h0_qbase import (
    Refused,
    all_tasks,
    base_of,
    find_task,
    fmt_min,
    fmt_tokens,
    jsonl,
    label,
    load_config,
    short,
    span_min,
)
from h0_qcost import cap_tokens, usual_cost
from h0_qquestions import letter, q_field, q_sections

BUCKETS = (("patch", "patch"), ("decision", "decision"), ("defer", "defer"), ("defer", "follow"),
           ("dismissed", "dismiss"))


def md_sections(text):
    """(title, body) of each ## section of markdown text."""
    return re.findall(r"^## ([^\n]*)\n(.*?)(?=^## |\Z)", text or "", re.M | re.S)


def md_table(body):
    """(header cells, data rows) of the table lines in a section body; empty lists when there are none."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")]
            for ln in (body or "").splitlines() if ln.strip().startswith("|")]
    return (rows[0], rows[2:]) if len(rows) >= 2 else ([], [])


def review_buckets(text):
    """Findings per bucket (patch, decision, defer, dismissed) counted from a review report's tables; None when
    it has none."""
    counts = {}
    for title, body in md_sections(text):
        key = next((k for k, start in BUCKETS if title.strip().lower().startswith(start)), None)
        if key:
            counts[key] = counts.get(key, 0) + len(md_table(body)[1])
    return counts or None


def test_audit(text):
    """Line counts, test-to-production ratio and verdicts per added test from a test-audit.md; None when it has none."""
    out = {}
    for title, body in md_sections(text):
        head, rows = md_table(body)
        name = title.strip().lower()
        if name.startswith("lines"):
            for r in rows:
                if r and r[0].lower() in ("production", "tests") and len(r) > 2:
                    out[r[0].lower()] = (r[1], r[2])
                elif r and r[0].lower() == "ratio" and len(r) > 1:
                    out["ratio"] = re.split(r"\s*\(", r[1])[0]
        elif name.startswith("per added test") and "verdict" in [h.lower() for h in head]:
            col = [h.lower() for h in head].index("verdict")
            verdicts = {}
            for r in rows:
                v = (r[col].split() or ["?"])[0].strip("*").lower() if len(r) > col else "?"
                verdicts[v] = verdicts.get(v, 0) + 1
            out["verdicts"] = verdicts
    return out or None


def task_report(ctx, d, it, rows, since=None):
    """The numbers of one task: {runs, rounds, findings, questions, decisions, rewinds, failed, ...}."""
    by_run = {r["run"]: r for r in rows if r.get("task") == it["id"] and r.get("run")}
    runs, rewinds = [], []
    for h in it["history"]:
        if since and (h.get("start") or "") < since:
            continue
        if h["outcome"] == "rewound":
            rewinds.append(h)
            continue
        if h["outcome"] == "migrated":
            continue
        r = by_run.get(h.get("run"))
        if r:
            minutes, tokens = r.get("minutes") or 0.0, r.get("tokens")
        else:
            minutes = span_min(h.get("start"), h.get("end"))
            final, used = cap_tokens(os.path.join(d, "runs", h["run"])) if h.get("run") else (None, None)
            tokens = final if final is not None else used
        runs.append({"stage": h["stage"], "outcome": h["outcome"], "minutes": minutes, "tokens": tokens,
                     "run": h.get("run"), "start": h.get("start"), "mode": h.get("mode")})
    failed = [x for x in runs if x["outcome"] == "failed"]
    retried = sum(1 for i, x in enumerate(runs) if x["outcome"] == "failed"
                  and any(y["stage"] == x["stage"] for y in runs[i + 1:]))
    rounds = []
    for path in sorted(glob.glob(os.path.join(d, "self-check", "r*", "report.md")),
                       key=lambda p: int(re.sub(r"\D", "", os.path.basename(os.path.dirname(p))) or 0)):
        rnd = os.path.basename(os.path.dirname(path))
        rounds.append((rnd, review_buckets(h0_tbase.read(os.path.dirname(path), "report.md"))))
    audit = None
    for rnd, _ in reversed(rounds):
        audit = test_audit(h0_tbase.read(os.path.join(d, "self-check", rnd), "test-audit.md"))
        if audit:
            audit["round"] = rnd
            break
    qs = [(head, body) for head, body in q_sections(h0_tbase.read(d, "questions.md")) if q_field(body, "blocks")]
    blocking = [b for _, b in qs if (q_field(b, "blocks") or "").lower().startswith("yes")]
    provisional = [b for _, b in qs if (q_field(b, "blocks") or "").lower().startswith("provisional")]
    decisions = [x for x in jsonl(os.path.join(d, "decisions.jsonl"))
                 if not since or not x.get("at") or x["at"] >= since]
    matched = sum(1 for x in decisions if letter(str(x.get("chosen") or "")) and
                  letter(str(x.get("chosen"))) == letter(str(x.get("recommended") or "")))
    notes = [n for n in jsonl(os.path.join(d, "notes.jsonl")) if not since or not n.get("at") or n["at"] >= since]
    return {"runs": runs, "rewinds": rewinds, "failed": failed, "retried": retried,
            "stopped": sum(1 for x in runs if x["outcome"] == "stopped"), "rounds": rounds, "audit": audit,
            "questions": len(qs), "blocking": len(blocking), "provisional": len(provisional),
            "blocking_open": sum(1 for b in blocking if not h0_tbase.answered(b)),
            "decisions": len(decisions), "matched": matched,
            "user_minutes": [n["minutes"] for n in notes if isinstance(n.get("minutes"), (int, float))],
            "bugs": [n["bugs"] for n in notes if isinstance(n.get("bugs"), (int, float))],
            "notes": [n["text"] for n in notes if n.get("text")]}


def findings_line(counts):
    """Review findings per bucket in words."""
    return (f"{counts.get('patch', 0)} to patch, {counts.get('defer', 0)} for later, "
            f"{counts.get('decision', 0)} for you to decide, {counts.get('dismissed', 0)} dismissed")


def sum_findings(rounds):
    """Findings per bucket added up over review rounds."""
    total = {}
    for _, c in rounds:
        for k, v in (c or {}).items():
            total[k] = total.get(k, 0) + v
    return total


def report_lines(rep, short_id):
    """One task's numbers as plain text lines: machine time, review findings, questions, answers, lost runs,
    test weight, the user's minutes and bugs."""
    out = []
    runs = rep["runs"]
    mins = sum(x["minutes"] for x in runs)
    known = [x["tokens"] for x in runs if x["tokens"] is not None]
    toks = fmt_tokens(sum(known)) if known else "? tokens"
    out.append(f"machine time: {fmt_min(mins)}, {toks} usage tokens over {len(runs)} stage run"
               f"{'s' if len(runs) != 1 else ''}"
               + (f" ({len(runs) - len(known)} without a token count)" if known and len(known) < len(runs) else ""))
    for x in runs:
        tail = "" if x["outcome"] == "done" else f", {x['outcome']}"
        out.append(f"  {x['stage']}: {fmt_min(x['minutes'])}, {fmt_tokens(x['tokens'])}{tail}")
    if rep["rounds"]:
        counted = [(r, c) for r, c in rep["rounds"] if c]
        n = len(rep["rounds"])
        if counted:
            out.append(f"review found: {findings_line(sum_findings(counted))} "
                       f"({n} self-check round{'s' if n != 1 else ''})")
            if n > 1:
                out += [f"  {r}: {findings_line(c)}" for r, c in counted]
        else:
            out.append(f"review found: no findings table in self-check/*/report.md ({n} round{'s' if n != 1 else ''})")
    else:
        out.append("review found: no self-check ran")
    if rep["questions"]:
        line = f"questions: {rep['questions']} asked, {rep['blocking']} stopped the run"
        if rep.get("provisional"):
            line += f", {rep['provisional']} decided provisionally"
        out.append(line + (f" ({rep['blocking_open']} still open)" if rep["blocking_open"] else ""))
    else:
        out.append("questions: none asked")
    if rep["decisions"]:
        out.append(f"your answers matched the recommendation: {rep['matched']} of {rep['decisions']} "
                   f"({100 * rep['matched'] / rep['decisions']:.0f}%)")
    else:
        out.append("your answers matched the recommendation: no decisions logged")
    if rep["rewinds"]:
        out.append(f"went back: {len(rep['rewinds'])}")
        out += [f"  to {h['stage']}: {h.get('notes') or '-'}" for h in rep["rewinds"]]
    if rep["failed"] or rep["stopped"]:
        parts = []
        if rep["failed"]:
            names = {}
            for x in rep["failed"]:
                names[x["stage"]] = names.get(x["stage"], 0) + 1
            which = ", ".join(st + (f" x{n}" if n > 1 else "") for st, n in names.items())
            parts.append(f"{len(rep['failed'])} stage run{'s' if len(rep['failed']) != 1 else ''} failed "
                         f"({which}), {rep['retried']} retried")
        if rep["stopped"]:
            parts.append(f"{rep['stopped']} stopped by the queue")
        out.append("lost runs: " + "; ".join(parts))
    a = rep["audit"]
    if a:
        bits = []
        if "tests" in a and "production" in a:
            bits.append(f"+{a['tests'][0]}/-{a['tests'][1]} test lines for +{a['production'][0]}/-{a['production'][1]} "
                        f"production" + (f" ({a['ratio']})" if a.get("ratio") else ""))
        if a.get("verdicts"):
            bits.append("added tests: " + ", ".join(f"{n} {v}" for v, n in sorted(a["verdicts"].items())))
        if bits:
            out.append(f"test weight ({a['round']} audit): " + "; ".join(bits))
    if rep["user_minutes"]:
        out.append(f"your minutes after build: {sum(rep['user_minutes']):g}")
    else:
        out.append(f"your minutes after build: (not recorded; tell /h0-hub, e.g. `{short_id} took me 25 minutes`)")
    if rep["bugs"]:
        out.append(f"bugs found later: {sum(rep['bugs']):g}")
    elif rep["user_minutes"] or rep["notes"]:
        out.append("bugs found later: none recorded")
    out += [f"  note: {t}" for t in rep["notes"]]
    return out


def report_json(ctx, task=None, since=None):
    """report as data for a program (h0-desk): per task its runs (stage, outcome, minutes, usage tokens, run id,
    start, mode, usual_run: what one run of that stage usually uses), totals, review findings per round, questions, the user's
    minutes and bugs, and its test."""
    rows = jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    cfg = load_config(ctx)
    picked = [find_task(ctx, task)] if task else all_tasks(ctx)
    out = []
    for d, it in picked:
        rep = task_report(ctx, d, it, rows, since)
        if not (task or rep["runs"] or rep["rewinds"]):
            continue
        known = [x["tokens"] for x in rep["runs"] if x["tokens"] is not None]
        usual = usual_cost(cfg, rows, it, {base_of(x["stage"]) for x in rep["runs"]})
        for x in rep["runs"]:
            x["usual_run"] = usual[base_of(x["stage"])]
        out.append({"id": it["id"], "kind": it["kind"], "stage": it["stage"], "status": it["status"],
                    "lane": it.get("lane"), "limit": (it.get("limit") or {}).get("tokens"), "tested": it.get("tested"),
                    "runs": rep["runs"], "minutes": round(sum(x["minutes"] or 0 for x in rep["runs"]), 2),
                    "tokens": sum(known) if known else None, "unknown_tokens": len(rep["runs"]) - len(known),
                    "rounds": [{"round": r, "findings": c} for r, c in rep["rounds"]],
                    "questions": rep["questions"], "blocking": rep["blocking"], "rewinds": len(rep["rewinds"]),
                    "failed": len(rep["failed"]), "user_minutes": sum(rep["user_minutes"]) if rep["user_minutes"] else None,
                    "bugs": sum(rep["bugs"]) if rep["bugs"] else None})
    return out


def report_text(ctx, task=None, since=None):
    """The report for one task, or every task that ran a stage (since a date when given), with totals over
    several tasks; refuses a --since that is not YYYY-MM-DD."""
    if since:
        try:
            datetime.date.fromisoformat(since)
        except ValueError:
            raise Refused(f"bad --since {since!r}: YYYY-MM-DD") from None
    rows = jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    picked = [find_task(ctx, task)] if task else all_tasks(ctx)
    reps = []
    for d, it in picked:
        rep = task_report(ctx, d, it, rows, since)
        if task or rep["runs"] or rep["rewinds"]:
            reps.append((it, rep))
    reps.sort(key=lambda p: min((h.get("start") or "" for h in p[0]["history"]), default=""))
    if not reps:
        return "no stage ran" + (f" since {since}" if since else "")
    out = []
    for it, rep in reps:
        out.append(f"{label(it)} ({it['kind']}, at {it['stage']}, {it['status']})")
        out += [f"  {ln}" for ln in report_lines(rep, short(it))]
        out.append("")
    if len(reps) > 1:
        runs = [x for _, r in reps for x in r["runs"]]
        known = [x["tokens"] for x in runs if x["tokens"] is not None]
        dec = sum(r["decisions"] for _, r in reps)
        mat = sum(r["matched"] for _, r in reps)
        um = [m for _, r in reps for m in r["user_minutes"]]
        bugs = [b for _, r in reps for b in r["bugs"]]
        out.append(f"all {len(reps)} tasks" + (f" since {since}" if since else ""))
        out.append(f"  machine time: {fmt_min(sum(x['minutes'] for x in runs))}, "
                   f"{fmt_tokens(sum(known)) if known else '? tokens'} usage tokens over {len(runs)} stage runs")
        f = sum_findings([c for _, r in reps for c in r["rounds"]])
        if f:
            out.append(f"  review found: {findings_line(f)}")
        out.append(f"  questions: {sum(r['questions'] for _, r in reps)} asked, "
                   f"{sum(r['blocking'] for _, r in reps)} stopped the run")
        out.append("  your answers matched the recommendation: "
                   + (f"{mat} of {dec} ({100 * mat / dec:.0f}%)" if dec else "no decisions logged"))
        out.append(f"  went back: {sum(len(r['rewinds']) for _, r in reps)}; failed stage runs: "
                   f"{sum(len(r['failed']) for _, r in reps)}, {sum(r['retried'] for _, r in reps)} retried")
        noted = sum(1 for _, r in reps if r["user_minutes"])
        out.append(f"  your minutes after build: {sum(um):g} over {noted} of {len(reps)} tasks" if um
                   else "  your minutes after build: (not recorded)")
        if bugs:
            out.append(f"  bugs found later: {sum(bugs):g}")
    return "\n".join(out).rstrip() + "\n"
