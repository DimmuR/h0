"""h0 retro: what finished h0 work can teach the next runs, gathered for /h0-retro.

    python3 -I h0_retro.py gather [<_h0_context>] [--since YYYY-MM-DD] [--offline] [--json]
                    read-only: what a retro would discuss since the last one (retro/last.json;
                    with none, everything): the tasks that reached done or the end of their
                    ladder (change: handover or later) and their numbers as `h0-queue.py report`
                    counts them (time, tokens, self-check rounds, failed runs, rewinds, blocked
                    hours, provisional answers reversed), the user's notes, maintainer comments
                    on their PRs (bench labels and escape scores when the PR is a bench case,
                    else read from GitHub with GET calls only; --offline or no tracker skips
                    GitHub), answers that went against the recommendation, pending lessons and
                    profile fixes, follow-ups, rated lines and recent lines to rate, what a refresh
                    of the worry profile would change (h0_worries.py, read-only); then the top
                    candidates, strongest first
    mark [<_h0_context>] --file retro/<date>.md
                    writes retro/last.json: a retro ended now, its notes are in --file
    due [<_h0_context>]
                    prints the line status shows when a retro is due, or nothing

A retro is due when DUE_DAYS (2) days passed since the last one (or there was none) and something waits
for it: finished tasks, lessons or profile fixes to approve, notes about h0, unrated leads.
Exit codes: 0 ok, 2 usage.
"""

import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bench
import h0_knowledge
import h0_mailbox
import h0_qbase
import h0_qquestions
import h0_qreport
import h0_tbase
import h0_worries

END = {"change": "handover", "feedback": "replies", "restack": "self-check", "investigate": "findings",
       "research": "research"}
DUE_DAYS = 2
THEMES = (("apply", "lessons and profile fixes to approve"), ("lesson", "what runs got wrong"),
          ("check", "what runs got wrong"), ("label", "what runs got wrong"), ("decision", "what runs got wrong"),
          ("note", "your numbers after builds"), ("triage", "leads and follow-ups"), ("rate leads", "leads and follow-ups"),
          ("sweep leads", "leads and follow-ups"), ("worry", "worry profile"), ("knowledge", "project knowledge"),
          ("lessons:", "project knowledge"), ("contradictions", "project knowledge"), ("tickets", "tickets default"),
          ("ratings", "lines to rate"), ("h0 notes", "h0 itself"))
HUMAN = ("handover.md", "pr-draft.md", "replies.md", "findings.md")
EXAMPLES = os.path.join("_h0_context", "machine", "user-writing-examples.md")
TICKET_LETTER = re.compile(r"^([A-D])(?:\b|$)")
LEADS_SWEEP = 20


def parse_t(s):
    """A timestamp as a naive local datetime (an aware one converted); None when it can't be read."""
    try:
        t = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def after(t, since):
    """Whether a time is at or after `since`; always with no `since`, never when either can't be read."""
    if not since:
        return True
    a, b = parse_t(t), parse_t(since)
    return bool(a and b and a >= b)


def marker_path(ctx):
    """Where the last retro's marker is kept."""
    return os.path.join(ctx, "retro", "last.json")


def last(ctx):
    """The last retro's marker {at, file, previous}, or None when there was none."""
    return h0_qbase.read_json(marker_path(ctx))


def mark(ctx, file, now=None):
    """Writes the marker of a retro that ended now, with its notes file and the previous retro's time."""
    prev = last(ctx) or {}
    data = {"at": now or h0_tbase.now(), "file": file, "previous": prev.get("at")}
    h0_qbase.write_json(marker_path(ctx), data)
    return data


def finished_at(it):
    """When the task reached done or the end of its ladder, else None."""
    kind = it.get("kind")
    end = END.get(kind)
    if not end:
        return None
    rank = h0_tbase.order_list(kind).index(end)

    def reached(stage):
        """Whether a stage is at or past the end of the task's ladder."""
        try:
            base, _ = h0_tbase.parse_stage(kind, stage)
        except h0_tbase.Refused:
            return False
        return base != "none" and h0_tbase.order_list(kind).index(base) >= rank

    if it.get("status") != "done" and not reached(it.get("stage", "none")):
        return None
    for h in it.get("history") or []:
        if h.get("outcome") == "done" and reached(h.get("stage", "none")) and h.get("end"):
            return h["end"]
    return it.get("updated") or it.get("created")


def finished(ctx, since=None, tasks=None):
    """[(finished at, folder, task)] for the tasks that finished since `since`, oldest first."""
    out = []
    for d, it in tasks if tasks is not None else h0_qbase.all_tasks(ctx):
        at = finished_at(it)
        if at and after(at, since):
            out.append((at, d, it))
    return sorted(out, key=lambda x: parse_t(x[0]) or datetime.datetime.min)


def waiting(ctx, since=None, tasks=None):
    """Cheap signals that something waits for a retro: [(theme, words)], no network, no model."""
    out = []
    done = finished(ctx, since, tasks)
    if done:
        out.append(("what runs got wrong", f"{len(done)} task{'s' if len(done) != 1 else ''} finished"))
    try:
        appr = h0_mailbox.read_mailbox(ctx, "project")
        back = h0_mailbox.read_mailbox(ctx, "backlog")
    except Exception:  # noqa: BLE001
        appr, back = [], []
    if appr:
        out.append(("lessons and profile fixes to approve", f"{len(appr)} to approve"))
    h0n = sum(1 for e in back if e["note_type"] == "h0")
    if h0n:
        out.append(("h0 itself", f"{h0n} note{'s' if h0n != 1 else ''} about h0"))
    unrated = sum(1 for e in back if e.get("level") == "unrated")
    if unrated:
        out.append(("leads and follow-ups", f"{unrated} leads not rated"))
    return out


def due(ctx, now=None, tasks=None):
    """The one status line offering a (small) retro, or None: two days since the last one and something waits."""
    now = now or datetime.datetime.now()
    mk = last(ctx) or {}
    start = parse_t(mk.get("at"))
    if start and (now - start).days < DUE_DAYS:
        return None
    w = waiting(ctx, mk.get("at"), tasks)
    if not w:
        return None
    themes = sorted({t for t, _ in w})
    return (f"retro: {len(themes)} theme{'s' if len(themes) != 1 else ''} wait ({'; '.join(x for _, x in w)}); "
            "say `retro` to pick 1-2 (/h0-retro, a few minutes)")


def blocked_hours(it, since=None, now=None):
    """Hours the task sat blocked since `since`: from each blocked run's end to the next run's start, or to now
    while it is still blocked."""
    now = now or datetime.datetime.now()
    hist = it.get("history") or []
    total = 0.0
    for i, h in enumerate(hist):
        if h.get("outcome") != "blocked" or not after(h.get("end"), since):
            continue
        a = parse_t(h.get("end"))
        nxt = next((x.get("start") for x in hist[i + 1:] if x.get("start")), None)
        b = parse_t(nxt) if nxt else (now if str(it.get("status", "")).startswith("blocked:") else None)
        if a and b and b > a:
            total += (b - a).total_seconds() / 3600
    return total


def reversals(d, it, since=None):
    """Provisional answers the user changed: redo rows, else answered `blocks: provisional` sections."""
    rows = [r for r in it.get("redo") or [] if after(r.get("at"), since)]
    if rows:
        return [f"{r.get('question')} → {r.get('choice')}" for r in rows]
    out = []
    for head, body in h0_qquestions.q_sections(h0_tbase.read(d, "questions.md")):
        if not (h0_qquestions.q_field(body, "blocks") or "").lower().startswith("provisional"):
            continue
        ans, rec = h0_qquestions.letter(h0_qquestions.q_field(body, "Answer")), h0_qquestions.letter(h0_qquestions.q_field(body, "recommended"))
        if ans and rec and ans != rec:
            out.append(f"{head} → {ans}")
    return out


def overrides(ctx, tasks, since=None):
    """The answers that went against the recommendation since `since`, from the tasks' decisions.jsonl, each
    (task, question, choice) once."""
    out = []
    for d, it in tasks:
        for x in h0_qbase.jsonl(os.path.join(d, "decisions.jsonl")):
            if since and x.get("at") and not after(x["at"], since):
                continue
            rec, ch = h0_qquestions.letter(str(x.get("recommended") or "")), h0_qquestions.letter(str(x.get("chosen") or ""))
            if rec and ch != rec:
                out.append({"task": h0_qbase.short(it), "stage": x.get("stage"), "category": x.get("category") or "other",
                            "question": x.get("question"), "recommended": rec, "chosen": x.get("chosen"),
                            "blind": bool(x.get("blind")), "note": x.get("note")})
    seen, uniq = set(), []
    for o in out:
        key = (o["task"], o["question"], o["chosen"])
        if key not in seen:
            seen.add(key)
            uniq.append(o)
    return uniq


def decisions_total(tasks, since=None):
    """How many answers the tasks recorded since `since`."""
    n = 0
    for d, _ in tasks:
        n += sum(1 for x in h0_qbase.jsonl(os.path.join(d, "decisions.jsonl"))
                 if not since or not x.get("at") or after(x["at"], since))
    return n


def tracker(ctx):
    """(kind, owner/repo) of the profile's tracker block; None for what it doesn't name."""
    text = h0_tbase.read(os.path.join(ctx, "project"), "profile.md") or ""
    m = re.search(r"^tracker:[ \t]*\n((?:[ \t]+[^\n]*\n)+)", text, re.M)
    block = m.group(1) if m else ""
    kind = re.search(r"^\s+kind:\s*\"?([\w-]+)", block, re.M)
    repo = re.search(r"^\s+repo:\s*\"?([\w.-]+/[\w.-]+)", block, re.M)
    return (kind.group(1) if kind else None), (repo.group(1) if repo else None)


def gist(body, n=90):
    """Text on one line, cut to n characters with an ellipsis."""
    s = " ".join((body or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def pr_comments(ctx, repo, pr, offline=False):
    """Maintainer comments of one PR: from its bench case, else from GitHub (GET), else nothing."""
    case_dir = os.path.join(ctx, "bench", "reviews", "cases", str(pr))
    case = h0_qbase.read_json(os.path.join(case_dir, "case.json"))
    src = "bench" if case else None
    if not case:
        if offline or not repo:
            return {"pr": pr, "source": None}
        try:
            case = bench.collect_case(repo, pr)
        except Exception as e:
            return {"pr": pr, "source": None, "error": gist(str(e) or type(e).__name__, 120)}
        src = "github"
    comments = case.get("comments") or []
    labelled = [c for c in comments if c.get("label")]
    subst = [c for c in labelled if c["label"].get("sev") == "S"]
    escapes = None
    runs = sorted(glob.glob(os.path.join(case_dir, "scores", "run-*.json")))
    if runs:
        score = h0_qbase.read_json(runs[-1]) or {}
        miss = {m["id"] for m in score.get("matches") or [] if m.get("verdict") == "MISS"}
        escapes = [c for c in subst if c["id"] in miss]
    return {"pr": pr, "source": src, "state": case.get("state"), "rounds": len(case.get("rounds") or []),
            "comments": len(comments), "labelled": len(labelled),
            "substantive": [{"kind": c["label"].get("kind"), "gist": c["label"].get("gist") or gist(c.get("body")),
                             "path": c.get("path")} for c in subst],
            "escapes": None if escapes is None else [c["label"].get("gist") for c in escapes],
            "unlabelled": [gist(c.get("body")) for c in comments if not c.get("label")][:3]}


def task_prs(ctx, done):
    """The PR numbers of the finished tasks, each once, in order."""
    prs = []
    for _, _, it in done:
        pr = it.get("pr")
        if pr and pr not in prs:
            prs.append(pr)
    return prs


def lines_to_rate(ctx, done, since, rated, limit=5):
    """Up to `limit` bullet lines h0 wrote for the user (finished tasks' human files and queue summaries since
    `since`), not rated yet, taken in turn from each file: [{line, from}]."""
    files = [os.path.join(d, f) for _, d, _ in done for f in HUMAN if os.path.isfile(os.path.join(d, f))]
    files += [p for p in sorted(glob.glob(os.path.join(ctx, "queue", "runs", "*", "SUMMARY.md")))
              if not since or os.path.basename(os.path.dirname(p)) >= since[:10]]
    pools = []
    for path in files:
        pool = []
        with open(path, encoding="utf-8") as f:
            for ln in f:
                s = ln.strip()
                if not s.startswith(("- ", "* ")):
                    continue
                s = re.sub(r"\*\*|__", "", s[2:]).strip()
                if 40 <= len(s) <= 220 and s.count("`") < 4 and s not in rated:
                    pool.append(s)
        if pool:
            pools.append((os.path.relpath(path, ctx), pool))
    out = []
    while pools and len(out) < limit:
        for rel, pool in list(pools):
            if len(out) >= limit:
                break
            out.append({"line": pool.pop(0), "from": rel})
            if not pool:
                pools.remove((rel, pool))
    return out


def rated_lines(h0):
    """(how many lines are rated, the set of rated lines) from the user-writing examples; (None, set()) without
    the file."""
    text = h0_tbase.read(h0, EXAMPLES)
    if text is None:
        return None, set()
    rows = [r for r in (h0_qreport.md_table(text)[1]) if r]
    return len(rows), {r[0].strip("„”\" ") for r in rows}


def age_days(t, now):
    """Whole days from a timestamp to now; None when it can't be read."""
    a = parse_t(t)
    return (now - a).days if a else None


def follow_ups(done):
    """How many bullets the finished tasks' follow-ups.md files hold."""
    n = 0
    for _, d, _ in done:
        n += len(h0_tbase.bullets(h0_tbase.read(d, "follow-ups.md")))
    return n


def worries(ctx, now):
    """{exists, changes}: what refreshing <ctx>/project/worries.md from the project's signals would change."""
    current, src = h0_worries.load(ctx)
    exists = src != h0_worries.SEED
    try:
        built, _ = h0_worries.build(ctx, today=now.date())
    except (h0_worries.Refused, OSError) as e:
        return {"exists": exists, "changes": [], "error": str(e)}
    return {"exists": exists, "changes": h0_worries.changes(current if exists else [],
                                                            h0_worries.merge(built, current if exists else []))}


def ticket_key(answer):
    """The key that groups equal tickets answers: a letter A-C, else the whole answer casefolded."""
    m = TICKET_LETTER.match(answer.strip())
    return m.group(1) if m and m.group(1) != "D" else " ".join(answer.split()).casefold()


def ticket_answers(ctx):
    """The ideas' `tickets:` answers (feature.md frontmatter, live and archived) and the profile's default:
    two or more ideas giving the same answer with no default is a retro candidate (decision 13)."""
    seen = {}
    for path in sorted(glob.glob(os.path.join(ctx, "work", "*", "feature.md"))
                       + glob.glob(os.path.join(ctx, "archive", "work", "*", "feature.md"))):
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.match(r"---\n(.*?)\n---", f.read(), re.S)
        t = m and re.search(r"^tickets:[ \t]*(.+?)[ \t]*$", m.group(1), re.M)
        if t and t.group(1).strip("\"' "):
            answer = t.group(1).strip("\"' ")
            seen.setdefault(ticket_key(answer), []).append((os.path.basename(os.path.dirname(path)), answer))
    try:
        import h0_resources
        default = h0_resources.load_profile(ctx)[0].get("tickets")
    except Exception:  # noqa: BLE001
        default = None
    common = max(seen.values(), key=len, default=[])
    return {"default": default or None, "ideas": sum(len(v) for v in seen.values()),
            "common": {"answer": common[0][1], "works": [w for w, _ in common]} if len(common) >= 2 else None}


def lead_counts(ctx):
    """{high, stored, unrated} counts of the project's leads; zeros when they can't be read."""
    try:
        high, stored, unrated = h0_mailbox.leads(ctx)
    except Exception:  # noqa: BLE001
        return {"high": 0, "stored": 0, "unrated": 0}
    return {"high": len(high), "stored": stored, "unrated": len(unrated)}


def gather(ctx, since=None, h0=H0, offline=False, now=None):
    """Everything a retro discusses since `since` (else the last retro), with the candidates and themes; read-only.
    Unless `offline`, PRs that are no bench case are read from GitHub (GET only)."""
    now = now or datetime.datetime.now()
    mk = last(ctx)
    since = since or (mk or {}).get("at")
    tasks = h0_qbase.all_tasks(ctx)
    done = finished(ctx, since, tasks)
    rows = h0_qbase.jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))

    fin = []
    for at, d, it in done:
        rep = h0_qreport.task_report(ctx, d, it, rows)
        fin.append({"task": h0_qbase.short(it), "title": it.get("title"), "kind": it["kind"], "stage": it["stage"],
                    "status": it["status"], "finished": at, "pr": it.get("pr"),
                    "minutes": sum(x["minutes"] for x in rep["runs"]),
                    "tokens": sum(x["tokens"] for x in rep["runs"] if x["tokens"] is not None),
                    "stage_runs": len(rep["runs"]), "self_check_rounds": len(rep["rounds"]),
                    "failed": len(rep["failed"]), "rewinds": len(rep["rewinds"]), "stopped": rep["stopped"],
                    "blocked_hours": round(blocked_hours(it, now=now), 1),
                    "reversals": reversals(d, it), "decisions": rep["decisions"], "matched": rep["matched"],
                    "user_minutes": rep["user_minutes"], "bugs": rep["bugs"], "notes": rep["notes"]})

    failures, rewinds, waits = collections.Counter(), [], []
    why_failed = collections.defaultdict(list)
    for d, it in tasks:
        rep = h0_qreport.task_report(ctx, d, it, rows, since)
        for x in rep["failed"]:
            base = x["stage"].split(":")[0]
            failures[base] += 1
        for h in it.get("history") or []:
            if h.get("outcome") == "failed" and after(h.get("start"), since) and h.get("notes"):
                why_failed[h["stage"].split(":")[0]].append(gist(h["notes"], 100))
        rewinds += [{"task": h0_qbase.short(it), "to": h["stage"], "why": gist(h.get("notes"), 120)}
                    for h in rep["rewinds"]]
        hours = blocked_hours(it, since, now)
        if hours >= 1:
            waits.append({"task": h0_qbase.short(it), "hours": round(hours, 1), "status": it["status"]})

    kind, repo = tracker(ctx)
    prs = [pr_comments(ctx, repo, pr, offline or kind not in ("github",)) for pr in task_prs(ctx, done)]
    over = overrides(ctx, tasks, since)
    total_dec = decisions_total(tasks, since)
    approvals = h0_mailbox.read_mailbox(ctx, "project")
    triage = h0_mailbox.read_mailbox(ctx, "backlog")
    n_rated, rated = rated_lines(h0)
    to_rate = lines_to_rate(ctx, done, since, rated)

    def oldest(entries):
        """The age in days of the oldest delivered entry, or None."""
        ages = [a for a in (age_days(e.get("delivered") or (e.get("from") or {}).get("delivered"), now)
                            for e in entries) if a is not None]
        return max(ages) if ages else None

    mb_records = {}
    for name in ("project", "backlog"):
        recs = h0_mailbox.records(h0_mailbox.mailbox_path(ctx, name))
        mb_records[name] = {r["id"]: r.get("delivered") for r in recs if r.get("type") == "entry"}
    for e in approvals:
        e["delivered"] = mb_records["project"].get(e["id"])
    for e in triage:
        e["delivered"] = mb_records["backlog"].get(e["id"])

    data = {
        "ctx": ctx, "since": since, "last_retro": mk, "now": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "due": due(ctx, now, tasks), "finished": fin, "failures": dict(failures),
        "failure_notes": {k: v[:3] for k, v in why_failed.items()}, "rewinds": rewinds,
        "waits": sorted(waits, key=lambda w: -w["hours"]), "tracker": {"kind": kind, "repo": repo}, "prs": prs,
        "overrides": over, "decisions": total_dec,
        "approvals": [{"id": e["id"], "kind": e["entry"].get("kind"), "title": e["entry"].get("title"),
                       "from": (e.get("from") or {}).get("task"), "also": e.get("also") or 0} for e in approvals],
        "approvals_oldest_days": oldest(approvals),
        "follow_ups": {"mailbox": len(triage), "mailbox_oldest_days": oldest(triage), "tasks": follow_ups(done)},
        "rated": n_rated, "to_rate": to_rate, "worries": worries(ctx, now),
        "knowledge": h0_knowledge.stale(ctx, h0_knowledge.default_base(ctx))[0],
        "tickets": ticket_answers(ctx),
        "leads": lead_counts(ctx),
        "h0_notes": [{"id": e["id"], "title": e["entry"].get("title")} for e in triage if e["note_type"] == "h0"],
        "lessons_unused": h0_knowledge.unused(ctx, now.date()),
        "contradictions_due": h0_knowledge.contradictions_due(ctx),
    }
    data["candidates"] = candidates(data)
    data["themes"] = themes(data["candidates"])
    return data


def theme_of(fix):
    """The theme a candidate's fix belongs to, by its first words; "other" for none."""
    f = fix.casefold()
    return next((name for key, name in THEMES if f.startswith(key)), "other")


def themes(cands):
    """Candidates grouped by what they change, strongest theme first: what the user picks 1-2 of."""
    out = {}
    for c in cands:
        t = out.setdefault(theme_of(c["fix"]), {"theme": theme_of(c["fix"]), "weight": 0, "lines": [], "fixes": []})
        t["weight"] += c["weight"]
        t["lines"].append(c["line"])
        t["fixes"].append(c["fix"])
    return sorted(out.values(), key=lambda t: -t["weight"])


def candidates(g):
    """What the retro could change, each with a weight, a line for the user and the kind of fix; strongest first."""
    out = []

    def add(weight, line, fix):
        out.append({"weight": weight, "line": line, "fix": fix})

    if g["approvals"]:
        n, old = len(g["approvals"]), g["approvals_oldest_days"]
        add(min(n + (old or 0) / 2, 8), f"{many(n, 'lesson or profile fix waits', 'lessons and profile fixes wait')} for your OK"
            + (f" (oldest {many(old, 'day')})" if old else "") + "; night runs work without them until then", "apply")
    by_cat = collections.Counter(o["category"] for o in g["overrides"])
    for cat, n in by_cat.most_common():
        if n < 2:
            break
        ex = next(o["question"] for o in g["overrides"] if o["category"] == cat)
        add(3 * n, f"you went against the recommendation {n} times on {cat} questions (e.g. \"{gist(ex, 60)}\"): "
            "night runs would have picked wrong", "lesson or profile")
    kinds = collections.Counter()
    where = collections.defaultdict(set)
    for p in g["prs"]:
        for c in p.get("substantive") or []:
            kinds[c["kind"]] += 1
            where[c["kind"]].add(p["pr"])
    for k, n in kinds.most_common():
        if n < 2:
            break
        ex = next(c["gist"] for p in g["prs"] for c in p.get("substantive") or [] if c["kind"] == k)
        add(3 * n, f"maintainers flagged {k} {n} times on {many(len(where[k]), 'PR')} (e.g. \"{gist(ex, 60)}\"): "
            "review could catch it first", "check or review rule")
    esc = [(p["pr"], e) for p in g["prs"] for e in p.get("escapes") or []]
    if esc:
        add(4 * len(esc), f"{many(len(esc), 'maintainer comment')} got past every self-check round (e.g. #{esc[0][0]}: "
            f"\"{gist(esc[0][1], 60)}\")", "check or review rule")
    unl = [p for p in g["prs"] if p.get("comments") and p.get("labelled", 0) < p["comments"]]
    if unl:
        n = sum(p["comments"] - p["labelled"] for p in unl)
        add(n / 2, f"{many(n, 'maintainer comment')} on {', '.join('#' + str(p['pr']) for p in unl)} not sorted yet: "
            "labelling them shows what review missed", "label (h0-calibrate)")
    for stage, n in sorted(g["failures"].items(), key=lambda x: -x[1]):
        if n < 2:
            continue
        why = (g["failure_notes"].get(stage) or ["no notes"])[0]
        add(2 * n, f"{stage} failed {n} times ({why}): each one is a lost run", "check, guard or skill proposal")
    hours = sum(w["hours"] for w in g["waits"])
    if hours >= 4:
        top = g["waits"][0]
        add(min(hours / 8, 5), f"runs waited {hours:.0f} h for your answers (longest: {top['task']}, {top['hours']:.0f} h); "
            "some of those questions may not need you", "decision policy proposal")
    rev = [(f["task"], r) for f in g["finished"] for r in f["reversals"]]
    if rev:
        add(3 * len(rev), f"{many(len(rev), 'answer')} h0 took on its own {'was' if len(rev) == 1 else 'were'} reversed by you (e.g. {rev[0][0]}: "
            f"{gist(rev[0][1], 60)})", "lesson or decision policy")
    bugs = sum(sum(f["bugs"]) for f in g["finished"])
    if bugs:
        add(5 * bugs, f"you found {many(bugs, 'bug')} after the build that no review caught", "check or review rule")
    unrec = [f["task"] for f in g["finished"] if not f["user_minutes"]]
    if unrec:
        add(1, f"your minutes after the build are not recorded for {len(unrec)} of {len(g['finished'])} finished "
            "tasks: say them and 'time after build' becomes measurable", "note")
    fu = g["follow_ups"]["mailbox"]
    if fu >= 5:
        old = g["follow_ups"]["mailbox_oldest_days"]
        add(fu / 3, f"{fu} follow-ups belong to no task yet" + (f" (oldest {many(old, 'day')})" if old else "")
            + ": triage or drop, or they keep coming back", "triage")
    wr = g.get("worries") or {}
    if wr.get("changes"):
        if not wr["exists"]:
            add(3, f"no worry profile yet: the pre-mortem starts from the task alone, not from what went wrong here before; the "
                f"proposal has {many(len(wr['changes']), 'worry', 'worries')} from this project's history",
                "worry profile (h0_worries.py build --write)")
        else:
            add(2 + len(wr["changes"]) / 2, f"the worry profile is behind what happened since ({'; '.join(wr['changes'][:2])}): "
                "pre-mortems start from the old picture", "worry profile refresh")
    kn = g.get("knowledge") or []
    if kn:
        ex = kn[0]
        add(min(1 + len(kn) / 3, 5), f"{many(len(kn), 'project note')} may be stale (e.g. {ex['file']} \"{gist(ex['entry'], 40)}\": "
            f"{ex['kind']} {ex['what']}): runs follow what they say", "knowledge: fix, drop or keep each")
    un = g.get("lessons_unused") or []
    if un:
        add(min(1 + len(un) / 3, 4), f"{many(len(un), 'lesson')} no run applied for 60 days (e.g. \"{gist(un[0]['lesson'], 50)}\"): "
            "every run still reads them", "lessons: keep or drop each")
    if g.get("contradictions_due"):
        add(2, "the project notes changed since they were last read side by side: two of them may now say opposite "
            "things, and runs follow whichever they read last", "contradictions: read and propose")
    hn = g.get("h0_notes") or []
    if hn:
        add(1 + len(hn) / 2, f"{many(len(hn), 'note')} about h0 itself wait in this project (e.g. \"{gist(hn[0]['title'], 50)}\"): "
            "approved ones go to h0's maintainer as a file", "h0 notes: export the approved ones")
    ld = g.get("leads") or {}
    if ld.get("unrated"):
        add(1 + ld["unrated"] / 10, f"{many(ld['unrated'], 'lead')} from runs not rated yet: the ones users can hit "
            "hide among the rest", "rate leads (hub)")
    if ld.get("stored", 0) > LEADS_SWEEP:
        add(1 + ld["stored"] / 20, f"{ld['stored']} stored leads wait: a sweep drops the fixed ones and groups the rest",
            "sweep leads (hub)")
    tk = g.get("tickets") or {}
    if tk.get("common") and not tk.get("default"):
        c = tk["common"]
        add(1 + len(c["works"]) / 2, f"{many(len(c['works']), 'idea')} chose the same tickets answer ({', '.join(c['works'])}: "
            f"\"{gist(c['answer'], 50)}\"): as the project default, the next idea refine offers it first",
            "tickets default (profile)")
    if g["to_rate"]:
        add(1.5, f"{many(len(g['to_rate']), 'recent line')} h0 wrote for you to rate (rated so far: {g['rated'] or 0}); "
            "the ratings become the examples every skill writes to", "ratings")
    out.sort(key=lambda c: -c["weight"])
    return out


def many(n, one, more=None):
    """A count with the singular word, or the plural (`more`, else the word plus s)."""
    return f"{n:g} {one if n == 1 else more or one + 's'}"


def fmt_h(h):
    """Hours as text, with one decimal under ten."""
    return f"{h:.0f} h" if h >= 10 else f"{h:.1f} h"


def text(g, top=7):
    """The gathered data as the plain-text report: finished tasks, failures, maintainer comments, answers,
    approvals, follow-ups, knowledge, themes and top candidates."""
    out = [f"retro gather (read-only): {g['ctx']}"]
    mk = g["last_retro"]
    out.append(f"since: last retro {mk['at']} ({mk.get('file') or '-'})" if mk and mk.get("at") == g["since"]
               else f"since: {g['since']}" if g["since"] else "since: no retro yet, everything")
    fin = g["finished"]
    out.append(f"finished: {len(fin)} task{'s' if len(fin) != 1 else ''}")
    for f in fin:
        bits = ([f"{h0_qbase.fmt_min(f['minutes'])}", h0_qbase.fmt_tokens(f["tokens"]) if f["tokens"] else "? tokens",
                 f"{f['stage_runs']} run{'s' if f['stage_runs'] != 1 else ''}"] if f["stage_runs"] else ["no h0 runs recorded"])
        if f["self_check_rounds"]:
            bits.append(f"{f['self_check_rounds']} self-check round{'s' if f['self_check_rounds'] != 1 else ''}")
        if f["failed"] or f["stopped"]:
            bits.append(f"{f['failed']} failed, {f['stopped']} stopped")
        if f["rewinds"]:
            bits.append(f"{f['rewinds']} went back")
        if f["blocked_hours"]:
            bits.append(f"blocked {fmt_h(f['blocked_hours'])}")
        if f["reversals"]:
            bits.append(f"{len(f['reversals'])} provisional reversed")
        if f["decisions"]:
            bits.append(f"answers {f['matched']}/{f['decisions']} as recommended")
        bits.append(f"your minutes {sum(f['user_minutes']):g}" if f["user_minutes"] else "your minutes not recorded")
        if f["bugs"]:
            bits.append(f"{sum(f['bugs']):g} bugs later")
        out.append(f"  {f['task']} ({f['stage']}, {f['status']}, {f['finished'][:10]}): " + ", ".join(bits))
        out += [f"    note: {gist(n, 120)}" for n in f["notes"]]
    if g["failures"] or g["rewinds"] or g["waits"]:
        parts = []
        if g["failures"]:
            parts.append("failed runs " + ", ".join(f"{k} {v}" for k, v in sorted(g["failures"].items(), key=lambda x: -x[1])))
        if g["rewinds"]:
            parts.append(f"went back {len(g['rewinds'])}")
        if g["waits"]:
            parts.append("waited for you " + ", ".join(f"{w['task']} {fmt_h(w['hours'])}" for w in g["waits"][:4]))
        out.append(("all tasks since then: " if g["since"] else "all tasks: ") + "; ".join(parts))
    tr = g["tracker"]
    if not g["prs"]:
        out.append("maintainer comments: " + ("no PRs among the finished tasks" if tr["kind"] == "github"
                                              else f"skipped (tracker {tr['kind'] or 'none'})"))
    for p in g["prs"]:
        if not p.get("source"):
            out.append(f"maintainer comments #{p['pr']}: not read" + (f" ({p['error']})" if p.get("error") else " (offline)"))
            continue
        s = p["substantive"]
        line = (f"maintainer comments #{p['pr']} ({p['source']}, {p['state']}, {p['rounds']} rounds): {p['comments']}, "
                f"{p['labelled']} labelled, {len(s)} substantive")
        if s:
            line += " (" + ", ".join(f"{k} {n}" for k, n in collections.Counter(c["kind"] for c in s).most_common()) + ")"
        if p["escapes"] is not None:
            line += f", {len(p['escapes'])} got past self-check"
        out.append(line)
        out += [f"    unlabelled: {u}" for u in p["unlabelled"]]
    ov = g["overrides"]
    out.append(f"answers against the recommendation: {len(ov)} of {g['decisions']}"
               + (" (" + ", ".join(f"{k} {n}" for k, n in collections.Counter(o['category'] for o in ov).most_common()) + ")"
                  if ov else ""))
    out += [f"    {o['task']} {o['stage']}: \"{gist(o['question'], 70)}\" {o['recommended']} → {o['chosen']}"
            + (" (blind)" if o["blind"] else "") for o in ov[:5]]
    ap = g["approvals"]
    out.append(f"pending approvals: {len(ap)}" + (f", oldest {g['approvals_oldest_days']} days"
                                                  if g["approvals_oldest_days"] else "")
               + (" (" + ", ".join(f"{k} {n}" for k, n in collections.Counter(a['kind'] for a in ap).most_common()) + ")"
                  if ap else ""))
    fu = g["follow_ups"]
    out.append(f"follow-ups: {fu['mailbox']} in mailbox/backlog"
               + (f" (oldest {fu['mailbox_oldest_days']} days)" if fu["mailbox_oldest_days"] else "")
               + f", {fu['tasks']} in the finished tasks' follow-ups.md")
    out.append(f"rated lines: {g['rated']} in {EXAMPLES}" if g["rated"] is not None
               else f"rated lines: no {EXAMPLES} in this h0")
    out += [f"  to rate: \"{t['line']}\" ({t['from']})" for t in g["to_rate"]]
    wr = g.get("worries") or {}
    if not wr.get("exists"):
        out.append(f"worry profile: none yet; a build proposes {len(wr.get('changes') or [])}")
    else:
        out.append("worry profile: " + ("a refresh would change " + "; ".join(wr["changes"]) if wr.get("changes")
                                        else "up to date"))
    out += [f"stale knowledge: {c['file']} \"{gist(c['entry'], 50)}\": {c['kind']} {c['what']}"
            for c in g.get("knowledge") or []]
    out += [f"unused lesson: \"{gist(r['lesson'], 60)}\" (last used {r['last_used'] or 'never'})"
            for r in g.get("lessons_unused") or []]
    if g.get("contradictions_due"):
        out.append("contradictions: project notes changed since last read; due")
    tk = g.get("tickets") or {}
    if tk.get("ideas"):
        out.append(f"tickets: {many(tk['ideas'], 'idea')} answered" + (f", default \"{tk['default']}\"" if tk.get("default") else ", no project default")
                   + (f"; {len(tk['common']['works'])} chose \"{gist(tk['common']['answer'], 50)}\"" if tk.get("common") else ""))
    out.append("themes (pick 1-2):")
    out += [f"  {i}. {t['theme']}: {t['lines'][0]}" + (f" (+{len(t['lines']) - 1} more)" if len(t["lines"]) > 1 else "")
            for i, t in enumerate(g.get("themes") or [], 1)] or ["  none"]
    out.append("top candidates:")
    out += [f"  {i}. {c['line']} [{c['fix']}]" for i, c in enumerate(g["candidates"][:top], 1)] or ["  none"]
    out.append(f"offer now: {g['due']}" if g["due"] else "offer now: not due")
    return "\n".join(out) + "\n"


def main(argv):
    """Runs gather, mark or due; 2 when there is no _h0_context or --since is not a date."""
    p = argparse.ArgumentParser(prog="h0_retro.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gather")
    g.add_argument("ctx", nargs="?")
    g.add_argument("--since")
    g.add_argument("--offline", action="store_true")
    g.add_argument("--json", action="store_true")
    m = sub.add_parser("mark")
    m.add_argument("ctx", nargs="?")
    m.add_argument("--file", required=True)
    sub.add_parser("due").add_argument("ctx", nargs="?")
    a = p.parse_args(argv)
    ctx = a.ctx and os.path.realpath(a.ctx) or h0_tbase.find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass it)", file=sys.stderr)
        return 2
    if a.cmd == "gather":
        if a.since:
            try:
                datetime.date.fromisoformat(a.since)
            except ValueError:
                print(f"bad --since {a.since!r}: YYYY-MM-DD", file=sys.stderr)
                return 2
        data = gather(ctx, a.since, offline=a.offline)
        print(json.dumps(data, indent=1, ensure_ascii=False) if a.json else text(data), end="" if not a.json else "\n")
    elif a.cmd == "mark":
        data = mark(ctx, a.file)
        print(f"retro marked at {data['at']} ({a.file})")
    elif a.cmd == "due":
        line = due(ctx)
        if line:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
