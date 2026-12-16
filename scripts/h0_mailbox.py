"""h0 mailboxes: run outboxes delivered into append-only files that the consumer reads.

    python3 -I h0-mailbox.py [--ctx <_h0_context>] <command> ...

    deliver <run outbox dir> [--task <id>] [--run <run id>]
                    run end (a script, never the model): each outbox entry is appended to
                    <ctx>/mailbox/<task>.jsonl when it names an `task`, project.jsonl when its
                    `kind` is lesson, profile-fix or term, else backlog.jsonl (work with no task
                    yet). A lesson goes into lessons.md at once, on trial (h0_rules.take_lesson:
                    a new LS-xxxx, or support for the lesson it repeats), its entry marked used.
                    A re-delivery of the same entry is a no-op. --task/--run default to
                    the folders around the outbox (<task dir>/runs/<run>/outbox)
    read <mailbox>  pending entries (no mark, or last mark `carried`), one JSON object a line,
                    with their near-duplicates (`duplicates`, `also`)
    mark <mailbox> <entry id> used|rejected|carried [--why W] [--stage S] [--run R]
                    rejected needs --why; used and rejected are final
    pending         one line per mailbox with pending entries: new and carried counts
    due <mailbox> <entry id> <YYYY-MM-DD|none>
                    move a pending entry to another day or make it undated (appends a `due`
                    record; the newest one wins)
    rate <mailbox> <entry id> --reach R --often O --damage D --undo U --effect E --why W
                    rate a pending lead (appends a `rate` record; the newest one wins over the
                    rating the run wrote into the entry)
    leads [--all]   the backlog's leads by rating: the high ones first, one line each, then how
                    many are stored for a sweep and how many are not rated yet; --all lists the
                    stored and unrated ones too, worst first
    add <title> [--body B] [--work W] [--due YYYY-MM-DD] [--h0]
                    the user's own note for later: a backlog entry (by: user), listed under
                    "needs triage" in the hub's status until it becomes a task or is dropped;
                    --h0: a note about h0 itself, kept in this project like the runs' h0 notes
    export-h0 <id ...|all>
                    the h0 notes the user approved to leave the project: written to
                    <ctx>/h0-notes/<date>.md (readable, plus a JSON block) and marked used;
                    nothing is sent, the user carries the file
    import-h0 <file>
                    in h0's own context: each note of an exported file becomes an h0 note

Note types (backlog entries; `read` adds `note_type` to each): `reminder` (the user's own note,
so nothing is forgotten: `add`), `lead` (code L: something a run spotted outside its task, not
verified yet; the user checks it and makes it a ticket, a task or a bug, or drops it; older
entries say `follow-up`), `h0` (a fix for h0 itself, cleared in an h0 session). An entry may carry
`type`; without it, by: user is a reminder, an entry about h0's own scripts, skills or runner is
h0, the rest a lead. Entry ids may be given as their first 4+ characters, with or without `L-` / `N-`.

Lead rating (`rating` in the entry, or a later `rate` record): `reach` who can make it happen
(user: any user through the app or API; admin: staff or workspace admins only; internal: a
job, a race or code no user triggers directly; none: unreachable today), `often` (often,
sometimes, rare), `effect` (one line: what the user sees or loses when it happens), `damage`
(critical, major, minor: the review severity scale), `undo` (easy, hard, impossible), `why`.
Level: **high** when the damage is critical, or major and a user or admin can reach it; the
rest are **stored** for a sweep the user asks for; no valid rating is **unrated**. `read`
adds `rating` and `level` to every lead.

<mailbox> is a task id, `project` or `backlog`. Outbox entries are JSON objects, in
`outbox/*.jsonl` (one a line) or `outbox/*.json` (an object or a list): `kind` (inbox,
follow-up, note, lesson, profile-fix, backlog, ...), `task` (target task id), `title`, `body`,
optional `id` (stable within the run), optional `topic` (a short key: entries
with the same kind and topic are one proposal). Other outbox files (today's markdown) are
listed as not delivered. The entry id is a hash of the run and the entry's `id`, else its
content.

Near-duplicates: an entry of the same kind as a pending entry of its mailbox, with the same
`topic` (when both give one) or a title at least 0.75 similar to its title or one of its
duplicates' (difflib, on lowercase ascii words without stop words, plural s, hashes and
numbers; the most similar wins, the earliest on a tie), is stored as a `duplicate` record of
that first entry instead of a new pending one. `read` shows the first entry with its
`duplicates` and `also` (how many other runs proposed it); marking the first used or rejected
marks its duplicates the same way.

Mailbox lines are records: {"type": "entry", "id", "from": {task, run}, "delivered", "entry"},
{"type": "duplicate", "id", "duplicate_of", "from", "delivered", "entry"}, {"type": "mark",
"entry", "mark", "why", "stage", "run", "at"}, {"type": "due", "entry", "due", "at"} and
{"type": "rate", "entry", "rating", "at"}; files are only appended.
Exit codes: 0 ok, 1 refused or an entry not delivered, 2 usage.
"""

import argparse
import contextlib
import difflib
import fcntl
import glob
import hashlib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_rules
import h0_tbase
import h0_today_hook

PROJECT_KINDS = ("lesson", "profile-fix", "term")
NOTE_TYPES = ("reminder", "lead", "h0")
ABOUT_H0 = re.compile(r"(?<![a-z0-9_])(h0[-_](?!context)[a-z]|\$H0|h0 (script|skill|runner|hook|queue))", re.I)
MARKS = ("used", "rejected", "carried")
RATING = {"reach": ("user", "admin", "internal", "none"), "often": ("often", "sometimes", "rare"),
          "damage": ("critical", "major", "minor"), "undo": ("easy", "hard", "impossible")}
RATING_TEXT = ("effect", "why")
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DUP_RATIO = 0.75
STOP = frozenset("a an the to of on in for and or with add is are be by its it at from as into every each all "
                 "this that md po".split())
HEX = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")
H0_NOTES = "h0-notes"


class Refused(Exception):
    pass


def mailbox_path(ctx, name):
    """The file of a mailbox; refuses a name that is not lowercase words joined by dashes."""
    if not isinstance(name, str) or not NAME.match(name):
        raise Refused(f"bad mailbox name {name!r}")
    return os.path.join(ctx, "mailbox", f"{name}.jsonl")


@contextlib.contextmanager
def appending(path):
    """Holds the mailbox file locked for writing: yields (its records, the open file) to append to,
    then syncs it to disk and nudges the today page."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            text = f.read()
            if text and not text.endswith("\n"):
                f.write("\n")
            yield parsed(text), f
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    h0_today_hook.nudge(path)


def records(path):
    """The records of a mailbox file, read under a shared lock; [] when it does not exist."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        return parsed(f.read())


def parsed(text):
    """The records in a mailbox file's text; a line that is not a whole JSON object (a write cut short) is left out."""
    out = []
    for ln in text.splitlines():
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def append(f, record):
    """Appends one record to the open mailbox file as a JSON line."""
    f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def entry_id(run, entry):
    """The entry's stable id: a hash of the run and the entry's own id, else of its whole content."""
    key = {"run": run, "id": entry["id"]} if entry.get("id") else {"run": run, "entry": entry}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def route(entry):
    """The mailbox an entry goes to: project for lessons, profile fixes and terms, else its task, else backlog."""
    if entry.get("kind") in PROJECT_KINDS:
        return "project"
    return entry.get("task") or "backlog"


def outbox_entries(outbox):
    """(entries, files skipped as not JSON, problems) of every file in a run's outbox."""
    entries, skipped, problems = [], [], []
    for path in sorted(glob.glob(os.path.join(outbox, "**", "*"), recursive=True)):
        if os.path.isdir(path):
            continue
        rel = os.path.relpath(path, outbox)
        try:
            with open(path, encoding="utf-8") as f:
                if path.endswith(".jsonl"):
                    found = [json.loads(ln) for ln in f.read().splitlines() if ln.strip()]
                elif path.endswith(".json"):
                    data = json.load(f)
                    found = data if isinstance(data, list) else [data]
                else:
                    skipped.append(rel)
                    continue
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            problems.append(f"{rel}: unreadable ({e})")
            continue
        for e in found:
            if isinstance(e, dict):
                entries.append(e)
            else:
                problems.append(f"{rel}: entry is not an object: {str(e)[:60]}")
    return entries, skipped, problems


def source_of(outbox, task=None, run=None):
    """(task id, run id) an outbox came from: the ones given, else the folders around it."""
    run_dir = os.path.dirname(os.path.abspath(outbox.rstrip("/")))
    run = run or os.path.basename(run_dir)
    if not task:
        task_dir = os.path.dirname(os.path.dirname(run_dir))
        try:
            task = h0_tbase.load(task_dir)["id"]
        except (OSError, json.JSONDecodeError, KeyError):
            task = os.path.basename(task_dir)
    return task, run


def norm_title(text):
    """A title reduced for comparing: lowercase ascii words without stop words, plural s, hashes and numbers."""
    t = unicodedata.normalize("NFKD", (text or "").replace("ł", "l").replace("Ł", "L"))
    t = HEX.sub(" ", t.encode("ascii", "ignore").decode().lower())
    words = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z]+", t)]
    return " ".join(w for w in words if len(w) > 1 and w not in STOP)


def similarity(a, b):
    """How alike two titles are, 0 to 1, after norm_title; 0 when either is empty."""
    na, nb = norm_title(a), norm_title(b)
    return difflib.SequenceMatcher(None, na, nb).ratio() if na and nb else 0.0


def duplicate_of(entry, open_entries):
    """Id of the pending entry this one repeats (same kind; same topic, else a title similar to the entry's
    or one of its duplicates'), or None."""
    best, best_ratio = None, 0.0
    for p in open_entries:
        other = p["entry"]
        if other.get("kind") != entry.get("kind"):
            continue
        ta, tb = (str(x.get("topic") or "").strip().lower() for x in (entry, other))
        if ta and tb:
            if ta == tb:
                return p["id"]
            continue
        titles = [other.get("title")] + [d["title"] for d in p["duplicates"]]
        ratio = max(similarity(entry.get("title"), t) for t in titles)
        if ratio >= DUP_RATIO and ratio > best_ratio:
            best, best_ratio = p["id"], ratio
    return best


def titled(e):
    """An entry written as {text} (some runs do) gets a title (its first sentence) and a body, so the hub
    can show it; one with a title is left as it is."""
    if e.get("title") or not (e.get("text") or e.get("body")):
        return e
    e = dict(e)
    text = str(e.pop("text", None) or e.get("body") or "").strip()
    first = re.split(r"(?<!e\.g\.)(?<!i\.e\.)(?<=[.!?:;])\s", text, maxsplit=1)[0]
    e["title"] = first if len(first) <= 90 else first[:87].rsplit(" ", 1)[0] + " …"
    e["body"] = e.get("body") or text
    return e


def deliver(ctx, outbox, task=None, run=None):
    """Delivers a run's outbox: ([(entry id, mailbox, new, duplicate of)], skipped files, problems)."""
    if not os.path.isdir(outbox):
        raise Refused(f"no outbox dir {outbox}")
    src_task, src_run = source_of(outbox, task, run)
    entries, skipped, problems = outbox_entries(outbox)
    done = []
    for e in entries:
        try:
            target = mailbox_path(ctx, route(e))
        except Refused as err:
            problems.append(f"{e.get('title') or e.get('id') or '?'}: {err}")
            continue
        eid = entry_id(src_run, e)
        e = titled(e)
        with appending(target) as (recs, f):
            old = next((r for r in recs if r.get("type") in ("entry", "duplicate") and r.get("id") == eid), None)
            if old:
                done.append((eid, route(e), False, old.get("duplicate_of")))
                continue
            first = None if e.get("kind") == "lesson" else duplicate_of(e, pending(recs))
            rec = {"type": "entry", "id": eid, "from": {"task": src_task, "run": src_run},
                   "delivered": h0_tbase.now(), "entry": e}
            if first:
                rec.update(type="duplicate", duplicate_of=first)
            append(f, rec)
            if e.get("kind") == "lesson":
                try:
                    lid, new = h0_rules.take_lesson(ctx, e.get("title"), e.get("body"), f"{src_task} {src_run}", similarity,
                                                    DUP_RATIO)
                except h0_rules.Refused as err:
                    problems.append(f"{e.get('title')}: {err}; left pending in the hub")
                    done.append((eid, route(e), True, first))
                    continue
                append(f, {"type": "mark", "entry": eid, "mark": "used", "stage": "delivery", "run": src_run, "at": h0_tbase.now(),
                           "why": f"added on trial as {lid}" if new else f"repeats {lid}: counted as its support"})
        done.append((eid, route(e), True, first))
    return done, skipped, problems


def add(ctx, title, body="", work=None, now=None, due=None, note_type="reminder"):
    """The user's own note for later: one backlog entry ("for later: …" in the hub; `h0` for a note about h0
    itself, which stays in this project until the user exports it). Returns (id, duplicate of)."""
    title = (title or "").strip()
    if not title:
        raise Refused("a note needs a title")
    if note_type not in ("reminder", "h0"):
        raise Refused("a note is a reminder or about h0")
    e = {"kind": "backlog", "type": note_type, "title": title, "body": (body or "").strip(), "by": "user"}
    if work:
        e["work"] = work
    if due:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            raise Refused(f"due date {due} is not YYYY-MM-DD")
        e["due"] = due
    run = "user-" + (now or h0_tbase.now())[:10]
    eid = entry_id(run, e)
    with appending(mailbox_path(ctx, "backlog")) as (recs, f):
        if any(r.get("id") == eid for r in recs):
            return eid, None
        first = duplicate_of(e, pending(recs))
        rec = {"type": "entry", "id": eid, "from": {"task": None, "run": run}, "delivered": h0_tbase.now(), "entry": e}
        if first:
            rec.update(type="duplicate", duplicate_of=first)
        append(f, rec)
    return eid, first


def state(recs):
    """({id: entry record}, {id: last mark record}, {id: [duplicate records]}) of a mailbox's records."""
    entries, last, dups = {}, {}, {}
    for r in recs:
        if r.get("type") == "entry":
            entries.setdefault(r["id"], r)
        elif r.get("type") == "duplicate":
            dups.setdefault(r["duplicate_of"], []).append(r)
        elif r.get("type") == "mark":
            last[r["entry"]] = r
    return entries, last, dups


def also(e):
    """' (also proposed by N runs)' for a pending entry with duplicates, else ''."""
    n = e.get("also") or 0
    return f" (also proposed by {n} run{'s' if n != 1 else ''})" if n else ""


def due_dates(recs):
    """{entry id: due date or None}: the last `due` record per entry wins over the entry's own date."""
    out = {}
    for r in recs:
        if r.get("type") == "due":
            out[r["entry"]] = r.get("due")
    return out


def ratings(recs):
    """{entry id: rating}: the last `rate` record per entry."""
    return {r["entry"]: r.get("rating") for r in recs if r.get("type") == "rate"}


def clean_rating(r):
    """The rating with its known fields, or None when a choice is missing or unknown."""
    if not isinstance(r, dict):
        return None
    out = {k: str(r.get(k) or "").strip().lower() for k in RATING}
    if any(out[k] not in RATING[k] for k in RATING):
        return None
    out.update({k: " ".join(str(r.get(k) or "").split()) for k in RATING_TEXT})
    return out


def level(rating):
    """A lead's level: high when the damage is critical, or major and a user or admin can reach it;
    stored otherwise; unrated without a rating."""
    if not rating:
        return "unrated"
    if rating["damage"] == "critical" or (rating["damage"] == "major" and rating["reach"] in ("user", "admin")):
        return "high"
    return "stored"


def rank(rating):
    """Sort key: worse damage, wider reach, more often, harder to undo first."""
    if not rating:
        return (9,)
    return tuple(RATING[k].index(rating[k]) for k in ("damage", "reach", "often")) \
        + (-RATING["undo"].index(rating["undo"]),)


def note_type(entry):
    """Whether an entry is a reminder, a lead or an h0 note: its own type, else the user's notes are
    reminders, those about h0's own scripts and skills h0, the rest leads."""
    t = "lead" if entry.get("type") == "follow-up" else entry.get("type")
    if t in NOTE_TYPES:
        return t
    if entry.get("by") == "user":
        return "reminder"
    if ABOUT_H0.search(f"{entry.get('title') or ''}\n{entry.get('body') or ''}"):
        return "h0"
    return "lead"


def pending(recs):
    """The pending entries (no mark, or last marked carried), each with its duplicates, the latest due date,
    its note type and, for a lead, its rating and level."""
    entries, last, dups = state(recs)
    moved, rated = due_dates(recs), ratings(recs)
    out = []
    for eid, r in entries.items():
        m = last.get(eid)
        if m is None or m["mark"] == "carried":
            carried = m and {k: m.get(k) for k in ("stage", "run", "why")}
            mine = dups.get(eid, [])
            runs = {(d["from"].get("task"), d["from"].get("run")) for d in mine}
            shown = [{"id": d["id"], "from": d["from"], "title": d["entry"].get("title")} for d in mine]
            entry = titled(r["entry"])
            if eid in moved:
                entry = {k: v for k, v in entry.items() if k != "due"}
                if moved[eid]:
                    entry["due"] = moved[eid]
            row = {"id": eid, "from": r["from"], "carried": carried, "entry": entry,
                   "note_type": note_type(entry), "duplicates": shown, "also": len(runs)}
            if row["note_type"] == "lead":
                row["rating"] = clean_rating(rated.get(eid)) or clean_rating(entry.get("rating"))
                row["level"] = level(row["rating"])
            out.append(row)
    return out


def read_mailbox(ctx, name):
    """The pending entries of a named mailbox."""
    return pending(records(mailbox_path(ctx, name)))


def resolve_id(ids, given):
    """The full entry id for `given`: the id itself, or its first 4+ characters (an `L-`, `N-` or `A-` in
    front allowed) when only one id starts with them."""
    g = re.sub(r"^[LlNnAa]-", "", (given or "").strip())
    if g in ids:
        return g
    hits = [i for i in ids if len(g) >= 4 and i.startswith(g)]
    if len(hits) == 1:
        return hits[0]
    raise Refused(f"{given}: {'several entries start with it' if hits else 'no such entry'}")


def mark(ctx, name, eid, how, why=None, stage=None, run=None):
    """Marks a pending entry used, rejected or carried, and its duplicates the same way unless carried.
    Refuses a duplicate, an unknown entry, an entry already used or rejected, and rejected without a why."""
    if how not in MARKS:
        raise Refused(f"mark is one of {', '.join(MARKS)}")
    if how == "rejected" and not why:
        raise Refused("rejected needs --why")
    path = mailbox_path(ctx, name)
    if not os.path.isfile(path):
        raise Refused(f"no mailbox {name}")
    with appending(path) as (recs, f):
        entries, last, dups = state(recs)
        known = set(entries) | {r["id"] for rs in dups.values() for r in rs}
        eid = resolve_id(known, eid) if eid not in known else eid
        if eid not in entries:
            first = next((k for k, rs in dups.items() for r in rs if r["id"] == eid), None)
            if first:
                raise Refused(f"entry {eid} is a duplicate of {first}; mark {first}")
            raise Refused(f"no entry {eid} in mailbox {name}")
        if eid in last and last[eid]["mark"] != "carried":
            raise Refused(f"entry {eid} is already {last[eid]['mark']}")
        at = h0_tbase.now()
        append(f, {"type": "mark", "entry": eid, "mark": how, "why": why, "stage": stage, "run": run, "at": at})
        if how != "carried":
            for d in dups.get(eid, []):
                append(f, {"type": "mark", "entry": d["id"], "mark": how, "why": f"duplicate of {eid}"
                           + (f": {why}" if why else ""), "stage": stage, "run": run, "at": at})


def set_due(ctx, name, eid, due):
    """Move a pending entry to another day, or make it undated (due None); the entry itself stays as written."""
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        raise Refused(f"due date {due} is not YYYY-MM-DD")
    path = mailbox_path(ctx, name)
    if not os.path.isfile(path):
        raise Refused(f"no mailbox {name}")
    with appending(path) as (recs, f):
        open_ids = {e["id"] for e in pending(recs)}
        eid = resolve_id(open_ids, eid) if eid not in open_ids else eid
        if eid not in open_ids:
            raise Refused(f"no pending entry {eid} in mailbox {name}")
        append(f, {"type": "due", "entry": eid, "due": due, "at": h0_tbase.now()})


def rate(ctx, name, eid, rating):
    """Rates a pending lead with a `rate` record; returns (entry id, level). Refuses an incomplete rating."""
    r = clean_rating(rating)
    if not r:
        raise Refused("a rating needs " + "; ".join(f"{k}: {'|'.join(v)}" for k, v in RATING.items()))
    if not (r["effect"] and r["why"]):
        raise Refused("a rating needs --effect (what the user sees or loses) and --why")
    path = mailbox_path(ctx, name)
    if not os.path.isfile(path):
        raise Refused(f"no mailbox {name}")
    with appending(path) as (recs, f):
        open_ids = {e["id"] for e in pending(recs)}
        eid = resolve_id(open_ids, eid) if eid not in open_ids else eid
        if eid not in open_ids:
            raise Refused(f"no pending entry {eid} in mailbox {name}")
        append(f, {"type": "rate", "entry": eid, "rating": r, "at": h0_tbase.now()})
    return eid, level(r)


def leads(ctx):
    """(high leads worst first, stored count, unrated leads)."""
    rows = [e for e in read_mailbox(ctx, "backlog") if e["note_type"] == "lead"]
    high = sorted((e for e in rows if e["level"] == "high"), key=lambda e: rank(e["rating"]))
    return high, sum(1 for e in rows if e["level"] == "stored"), [e for e in rows if e["level"] == "unrated"]


def lead_line(e):
    """One line for a lead: short id, title and its rating, or (not rated)."""
    r = e["rating"]
    if not r:
        return f"L-{e['id'][:4]} {e['entry'].get('title')} (not rated)"
    return (f"L-{e['id'][:4]} {e['entry'].get('title')}: {r['effect']} ({r['damage']}, reach {r['reach']}, "
            f"{r['often']}, undo {r['undo']})")


def leads_text(ctx, all_=False):
    """The backlog's high leads worst first and a count line; with all_ also the stored and unrated ones."""
    high, stored, unrated = leads(ctx)
    out = [lead_line(e) for e in high]
    if all_:
        rest = sorted((e for e in read_mailbox(ctx, "backlog") if e.get("level") == "stored"), key=lambda e: rank(e["rating"]))
        out += (["stored:"] if rest else []) + [lead_line(e) for e in rest]
        out += (["not rated:"] if unrated else []) + [lead_line(e) for e in unrated]
    out.append(f"{len(high)} high, {stored} stored for a sweep, {len(unrated)} not rated yet")
    return "\n".join(out) + "\n"


def export_h0(ctx, ids, now=None):
    """Write the chosen h0 notes to <ctx>/h0-notes/<date>.md (what goes to h0's maintainer: the user
    carries it, nothing is sent) and mark them used. Returns the file's path."""
    notes = {e["id"]: e for e in read_mailbox(ctx, "backlog") if e["note_type"] == "h0"}
    if not notes:
        raise Refused("no h0 notes waiting in this project")
    chosen = list(notes) if ids == ["all"] else [resolve_id(set(notes), i) for i in ids]
    day = (now or h0_tbase.now())[:10]
    path = os.path.join(ctx, H0_NOTES, f"{day}.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rows = [{"id": i, "title": notes[i]["entry"].get("title"), "body": notes[i]["entry"].get("body") or "",
             "from": notes[i].get("from") or {}, "project": os.path.basename(os.path.dirname(os.path.abspath(ctx)))}
            for i in chosen]
    old = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            m = re.search(r"```json\n(.*?)```", f.read(), re.S)
        old = [r for r in json.loads(m.group(1)) if r["id"] not in chosen] if m else []
    rows = old + rows
    text = [f"# Notes about h0 from {rows[0]['project']}, {day}", "",
            "Approved by the project's user to leave the project. Give this file to whoever maintains h0;",
            "in an h0 session: `h0-mailbox.py --ctx \"$H0/_h0_context\" import-h0 <this file>`.", ""]
    for r in rows:
        src = r["from"].get("task") or "the user"
        text += [f"## {r['title']}", "", r["body"] or "(no details)", "", f"From: {src}, note {r['id'][:8]}", ""]
    text += ["```json", json.dumps(rows, ensure_ascii=False, indent=1), "```", ""]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(text))
    os.replace(tmp, path)
    for i in chosen:
        mark(ctx, "backlog", i, "used", why=f"exported to {H0_NOTES}/{day}.md")
    return path


def import_h0(ctx, path):
    """h0's side: each note of an exported file becomes an h0 note in this (h0's own) backlog."""
    with open(path, encoding="utf-8") as f:
        m = re.search(r"```json\n(.*?)```", f.read(), re.S)
    if not m:
        raise Refused(f"{path} has no notes block")
    out = []
    for r in json.loads(m.group(1)):
        body = (r.get("body") or "") + f"\n\nFrom {r.get('project')}, {(r.get('from') or {}).get('task') or 'the user'}."
        out.append(add(ctx, r.get("title") or "h0 note", body.strip(), note_type="h0")[0])
    return out


def counts(ctx):
    """{mailbox name: (new, carried)} of every mailbox with pending entries."""
    out = {}
    for path in sorted(glob.glob(os.path.join(ctx, "mailbox", "*.jsonl"))):
        p = pending(records(path))
        if p:
            carried = sum(1 for e in p if e["carried"])
            out[os.path.basename(path)[:-6]] = (len(p) - carried, carried)
    return out


def main(argv):
    """The command line; exit 0 ok, 1 refused or an entry not delivered, 2 without a context."""
    p = argparse.ArgumentParser(prog="h0-mailbox.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deliver")
    d.add_argument("outbox")
    d.add_argument("--task")
    d.add_argument("--run")
    sub.add_parser("read").add_argument("mailbox")
    m = sub.add_parser("mark")
    m.add_argument("mailbox")
    m.add_argument("entry")
    m.add_argument("how", choices=MARKS)
    for opt in ("--why", "--stage", "--run"):
        m.add_argument(opt)
    sub.add_parser("pending")
    n = sub.add_parser("add")
    n.add_argument("title")
    n.add_argument("--body", default="")
    n.add_argument("--work")
    n.add_argument("--due", help="YYYY-MM-DD: shown by h0-today from that day on")
    n.add_argument("--h0", action="store_true", help="a note about h0 itself: stays here until exported")
    x = sub.add_parser("export-h0")
    x.add_argument("ids", nargs="+")
    sub.add_parser("import-h0").add_argument("file")
    r = sub.add_parser("rate")
    r.add_argument("mailbox")
    r.add_argument("entry")
    for k in (*RATING, *RATING_TEXT):
        r.add_argument(f"--{k}", required=True)
    sub.add_parser("leads").add_argument("--all", action="store_true")
    u = sub.add_parser("due")
    u.add_argument("mailbox")
    u.add_argument("entry")
    u.add_argument("date", help="YYYY-MM-DD, or 'none' to make it undated")
    a = p.parse_args(argv)
    ctx = a.ctx and os.path.realpath(a.ctx) or h0_tbase.find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
        return 2
    try:
        if a.cmd == "deliver":
            done, skipped, problems = deliver(ctx, a.outbox, a.task, a.run)
            for eid, target, new, first in done:
                print(f"{'delivered' if new else 'already delivered'} {eid} → mailbox/{target}.jsonl"
                      + (f" (duplicate of {first})" if first else ""))
            for rel in skipped:
                print(f"not JSON, left for the user: {rel}")
            for prob in problems:
                print(f"not delivered: {prob}", file=sys.stderr)
            return 1 if problems else 0
        if a.cmd == "read":
            for e in read_mailbox(ctx, a.mailbox):
                print(json.dumps(e, ensure_ascii=False))
        elif a.cmd == "mark":
            mark(ctx, a.mailbox, a.entry, a.how, a.why, a.stage, a.run)
        elif a.cmd == "add":
            eid, first = add(ctx, a.title, a.body, a.work, due=a.due, note_type="h0" if a.h0 else "reminder")
            print(f"saved for later: {eid}" + (f" (same as {first})" if first else ""))
        elif a.cmd == "export-h0":
            print(export_h0(ctx, a.ids))
        elif a.cmd == "import-h0":
            got = import_h0(ctx, a.file)
            print(f"{len(got)} h0 notes added: {' '.join(i[:8] for i in got)}")
        elif a.cmd == "due":
            set_due(ctx, a.mailbox, a.entry, None if a.date == "none" else a.date)
            print(f"{a.entry}: " + ("undated" if a.date == "none" else f"due {a.date}"))
        elif a.cmd == "rate":
            eid, lv = rate(ctx, a.mailbox, a.entry, {k: getattr(a, k) for k in (*RATING, *RATING_TEXT)})
            print(f"L-{eid[:4]}: {lv}")
        elif a.cmd == "leads":
            print(leads_text(ctx, a.all), end="")
        elif a.cmd == "pending":
            for name, (new, carried) in counts(ctx).items():
                print(f"{name}\t{new} new\t{carried} carried")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return 0
