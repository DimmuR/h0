"""h0 roadmaps: each work folder's roadmap.md read as entries whose state comes from their tasks.

Used by h0-queue.py (`roadmap [<work> | --all] [--json]`, `roadmap --fix [--apply]`) and by
h0_tlife.py (sync_task after every stage or status change).

Roadmap shape (work/<w>/roadmap.md): `# Roadmap: <title>`, per entry a `### <id>: <title>`
heading and a ```yaml block (id, change_id, deps, stack_parent, status, ...), and a
`## Changes` list of dated lines. Ids are `T-<nn>`, numbered in file order; a new entry takes
the next one (next_id). `kind: foundation` marks groundwork the user does not see in the app
(no kind: a visible step); `kind: idea` a part whose acceptance criteria can't be written yet: it
has no task, and its state is a count of the task entries under it (never "done": its owner
archives it). `parent:` names the entry it is a part of (at most 3 levels; `--fix` reports a
deeper one, an unknown parent and a cycle, and changes none of them). An entry's task is the change task of that work folder whose
`roadmap` is the entry's id, else the one whose id is the entry's change_id. An optional yaml
`story:` (one sentence: what the user gets) is shown instead of the title when present. Its state in
words comes from the task (stage, status, lock, block, PR) when there is one, else from the
yaml `status`. A work folder without roadmap.md is a single ticket: its change task, else its
feature.md `status`.

    find(entries, ref)                 the entry whose id is ref, else None
    lookup(ctx, ref, work=None)        [(roadmap.md path, work id, entry)] for a roadmap id
    next_id(path)                      the id for a new entry: T-<highest + 1>
    view(ctx, work=None, all_=False)   {"works": [...], "single": [...]}: entries with state,
                                       category, source (task | roadmap), waits_for, drift
    text(view)                         the plain-text screen
    resolve_work(ctx, ref)             a work id from an exact id or a unique part of an id
                                       or title
    sync_task(d, task)                 the task's entry gets its yaml `status` from the task
    fix(ctx, work=None, apply=False)   every entry with a task, reconciled; lines saying what
                                       changed (or would, without apply)

Sync writes only the entry's `status:` line (todo, in-progress, blocked, done) and, when it
becomes done, one dated line under `## Changes` (the section is added when missing). Each
write takes <work dir>/.roadmap.lock and is logged in <ctx>/queue/writes.log. Never
overwritten: a status other than those four or empty (dropped, ...: the user's call), and
`done` while the task is not done (the task lags behind GitHub until `h0-task.py gh <id>
merged`; fix reports it).
"""

import contextlib
import datetime
import fcntl
import glob
import os
import re
import shutil
import tempfile

import h0_tbase

YAML_BLOCK = re.compile(r"```yaml\n(.*?)```", re.S)
EMPTY = ("", "null", "~", "none")
DROPPED = ("dropped", "cancelled", "canceled", "wontfix")
ARCHIVED = "archived"
SYNCED = ("todo", "in-progress", "blocked", "done")
CATEGORY_WORDS = (("done", "done"), ("review", "in review"), ("yours", "ready for you"),
                  ("progress", "in progress"), ("blocked", "blocked"), ("todo", "not started"),
                  ("dropped", "dropped"), ("archived", "archived"), ("other", "other"))
CLOSED = ("done", "dropped", "archived")
IDEA = "idea"
MAX_DEPTH = 3
ROADMAP_WORDS = {"todo": ("not started", "todo"), "in-progress": ("in progress", "progress"),
                 "done": ("done", "done"), "blocked": ("blocked", "blocked")}
STATUS_OF = {"done": "done", "blocked": "blocked", "todo": "todo"}
BLOCK_WORDS = {"question": "open question", "design": "design question", "conflict": "merge conflict",
               "failed": "failed twice", "needs": "needs another task"}
RUN_WORDS = {"refine": "refining", "plan": "planning", "plan-check": "checking the plan",
             "implement": "building (implement {n})", "self-check": "self-check {n}", "proof": "recording proof",
             "pr-draft": "drafting the PR", "handover": "writing the handover",
             "snapshot": "reading feedback", "assess": "assessing feedback", "decide": "deciding on feedback",
             "fix": "fixing feedback", "replies": "drafting replies", "restack": "restacking",
             "gather": "gathering", "findings": "writing findings", "research": "researching"}
DONE_WORDS = {"refine": "refined", "plan": "planned", "plan-check": "planned",
              "implement": "building (implement {n})", "self-check": "self-check {n}", "proof": "proof recorded",
              "pr-draft": "PR drafted", "handover": "handover ready",
              "snapshot": "feedback read", "assess": "feedback assessed", "decide": "feedback decided",
              "fix": "feedback fixed", "replies": "replies drafted", "restack": "restacked",
              "gather": "gathered", "findings": "findings ready", "research": "research ready"}
TITLE_MAX = 46
ID_NUM = re.compile(r"^T-(\d+)$")
BUILT = ("implement", "self-check", "fix", "restack", "proof", "pr-draft", "handover", "pr-posted", "in-review")


def yaml_fields(block):
    """{key: value} of a flat yaml block, quotes stripped, empty-like values as ""; the first key wins."""
    fields = {}
    for k, v in re.findall(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)[ \t]*$", block, re.M):
        v = v.strip()
        if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        fields.setdefault(k, "" if v.lower() in EMPTY else v)
    return fields


def as_list(v):
    """The items of a yaml inline list (`[T-01, T-02]` or `T-01, T-02`), quotes stripped."""
    return [x.strip().strip("'\"") for x in (v or "").strip("[]").split(",") if x.strip().strip("'\"")]


def h1(text):
    """The text of the first `# ` heading, or None."""
    m = re.search(r"^# (.+)$", text or "", re.M)
    return m.group(1).strip() if m else None


def read_roadmap(path):
    """The roadmap file read as {"path", "title", "entries"}."""
    with open(path, encoding="utf-8") as f:
        return read_roadmap_text(f.read(), path)


def read_roadmap_text(text, path=None):
    """{"path", "title", "entries"} of a roadmap's text: one entry per yaml block with an id,
    titled by its heading, else its outcome, else its id."""
    title = h1(text)
    if title:
        title = re.sub(r"^roadmap\w*\s*:\s*", "", title, flags=re.I)
    entries = []
    for m in YAML_BLOCK.finditer(text):
        f = yaml_fields(m.group(1))
        if not f.get("id"):
            continue
        head = next((ln for ln in reversed(text[:m.start()].splitlines()) if ln.startswith("#")), "")
        hm = re.match(rf"^#{{2,4}}\s+{re.escape(f['id'])}\b\s*[:.\-–—]?\s*(.*)$", head)
        entries.append({"id": f["id"], "title": (hm and hm.group(1).strip()) or f.get("outcome") or f["id"],
                        "story": f.get("story") or None, "fields": f, "deps": as_list(f.get("deps")),
                        "kind": f.get("kind") or None, "parent": f.get("parent") or None})
    return {"path": path, "title": title, "entries": entries}


def is_idea(entry):
    """Whether the entry is an idea (kind: idea)."""
    return (entry.get("kind") or "") == IDEA


def parents(entries):
    """{entry id: parent id or None}."""
    return {e["id"]: e.get("parent") for e in entries}


def chain(entries, rid):
    """[rid, parent, grandparent, ...] up to the root or a cycle/unknown parent."""
    up, out = parents(entries), [rid]
    while up.get(out[-1]) and up[out[-1]] in up and up[out[-1]] not in out:
        out.append(up[out[-1]])
    return out


def descendants(entries, rid):
    """The ids of every entry under rid, parts of parts included, nearest first."""
    kids = {}
    for e in entries:
        if e.get("parent"):
            kids.setdefault(e["parent"], []).append(e["id"])
    out, todo = [], list(kids.get(rid, []))
    while todo:
        x = todo.pop(0)
        if x not in out and x != rid:
            out.append(x)
            todo += kids.get(x, [])
    return out


def shape_problems(entries):
    """Lines for parents that break the shape: unknown, a cycle, deeper than MAX_DEPTH."""
    up, out = parents(entries), []
    for e in entries:
        p = e.get("parent")
        if not p:
            continue
        if p not in up:
            out.append(f"{e['id']}: parent {p} is not an entry of this roadmap")
            continue
        seen, x = [e["id"]], p
        while x and x in up and x not in seen:
            seen.append(x)
            x = up.get(x)
        if x in seen:
            out.append(f"{e['id']}: its parents loop back to it ({' → '.join(seen + [x])})")
        elif len(seen) > MAX_DEPTH:
            out.append(f"{e['id']}: level {len(seen)} under {seen[-1]}; at most {MAX_DEPTH} levels: "
                       "make it a sibling one level up or an idea of its own")
    return out


def in_tree_order(entries):
    """Entries with each one's parts right after it, file order otherwise; [(entry, level)]."""
    ids = {e["id"] for e in entries}
    kids, roots = {}, []
    for e in entries:
        p = e.get("parent")
        (kids.setdefault(p, []) if p in ids and p != e["id"] else roots).append(e)
    out, seen = [], set()

    def walk(e, lv):
        """Adds an entry and its parts below it once, one level deeper each step."""
        if e["id"] in seen:
            return
        seen.add(e["id"])
        out.append((e, lv))
        for k in kids.get(e["id"], []):
            walk(k, lv + 1)

    for e in roots:
        walk(e, 0)
    for e in entries:
        walk(e, 0)
    return out


def find(entries, ref):
    """The entry whose id is ref, else None."""
    return next((e for e in entries if ref and ref == e["id"]), None)


def lookup(ctx, ref, work=None):
    """[(roadmap.md path, work id, entry)] for a roadmap id, in every work folder or the one given."""
    out = []
    for path in sorted(glob.glob(os.path.join(ctx, "work", work or "*", "roadmap.md"))):
        e = find(read_roadmap(path)["entries"], ref)
        if e:
            out.append((path, os.path.basename(os.path.dirname(path)), e))
    return out


def next_id(path):
    """The id for a new entry: T-<highest number + 1>, T-01 for a new roadmap."""
    entries = read_roadmap(path)["entries"] if os.path.isfile(path) else []
    nums = [int(m.group(1)) for e in entries if (m := ID_NUM.match(e["id"]))]
    return f"T-{max(nums, default=0) + 1:02d}"


def work_dirs(ctx):
    """The project's work folders, sorted."""
    return sorted(p for p in glob.glob(os.path.join(ctx, "work", "*")) if os.path.isdir(p))


def work_title(work_dir):
    """A work folder's title: its roadmap's, else feature.md's heading, else the folder name."""
    path = os.path.join(work_dir, "roadmap.md")
    if os.path.isfile(path):
        t = read_roadmap(path)["title"]
        if t:
            return t
    return h1(h0_tbase.read(work_dir, "feature.md")) or os.path.basename(work_dir)


def resolve_work(ctx, ref):
    """A work id from an exact id or a unique part of an id or title (a folder with a roadmap wins);
    refuses no match and several."""
    dirs = {os.path.basename(d): d for d in work_dirs(ctx)}
    if ref in dirs:
        return ref
    want = ref.casefold()
    hits = [w for w, d in dirs.items() if want in w.casefold() or want in work_title(d).casefold()]
    featured = [w for w in hits if os.path.isfile(os.path.join(dirs[w], "roadmap.md"))]
    if len(hits) == 1 or len(featured) == 1:
        return (featured or hits)[0]
    if not hits:
        raise h0_tbase.Refused(f"no work folder matches {ref!r}; work folders: {', '.join(dirs) or 'none'}")
    raise h0_tbase.Refused(f"{ref!r} matches several work folders: {', '.join(hits)}")


def work_of(ctx, d, task):
    """The work a task belongs to: the work folder it sits in, else its task.json `work`."""
    parts = os.path.relpath(d, ctx).split(os.sep)
    return parts[1] if parts[0] == "work" and len(parts) > 1 else task.get("work")


def tasks_by_work(ctx):
    """{work id: [(task dir, task)]} of every readable task of the project."""
    out = {}
    for d in h0_tbase.all_task_dirs(ctx):
        try:
            it = h0_tbase.load(d)
        except (OSError, ValueError):
            continue
        out.setdefault(work_of(ctx, d, it), []).append((d, it))
    return out


def entry_task(entry, tasks):
    """(task dir, task) of the entry's change task: the one whose roadmap is the entry's id, else the one
    whose id is its change_id; None when neither exists."""
    changes = [(d, it) for d, it in tasks if it["kind"] == "change"]
    hit = next(((d, it) for d, it in changes if it.get("roadmap") == entry["id"]),
               None)
    cid = entry["fields"].get("change_id")
    return hit or next(((d, it) for d, it in changes if cid and it["id"] == cid), None)


def built_ahead(entries, tasks, done):
    """{entry id: [dep ids]}: work whose code is being built or is built while a dependency is not merged
    yet, unless it is stacked on that dependency on purpose (stack_parent, the task's parent).
    done: the entry ids that count as merged or dropped."""
    match = {e["id"]: entry_task(e, tasks) for e in entries}
    names = {e["id"]: {e["id"], e["fields"].get("change_id"), match[e["id"]] and match[e["id"]][1]["id"]} - {None, ""}
             for e in entries}
    out = {}
    for e in entries:
        m = match[e["id"]]
        if not m or m[1]["status"] == "done":
            continue
        it = m[1]
        stages = [it["stage"], (it.get("lock") or {}).get("stage")]
        bases = set()
        for st in filter(None, stages):
            with contextlib.suppress(h0_tbase.Refused):
                bases.add(h0_tbase.parse_stage(it["kind"], st)[0])
        if not bases & set(BUILT):
            continue
        parents = {e["fields"].get("stack_parent"), it.get("parent")} - {None, ""}
        late = [x for x in e["deps"] if x in names and x not in done and not names[x] & parents]
        if late:
            out[e["id"]] = late
    return out


def open_feedback(d, tasks):
    """(dir, task) of the change task's last feedback round not done yet, or None."""
    fbs = [(fd, it) for fd, it in tasks if it["kind"] == "feedback"
           and os.path.dirname(os.path.dirname(fd)) == d and it["status"] != "done"]
    return fbs[-1] if fbs else None


def stage_words(table, kind, stage, d):
    """How the task's stage reads in the given words table, with its phase or round number."""
    base, n = h0_tbase.parse_stage(kind, stage)
    num = ""
    if base == "implement":
        phases = h0_tbase.phase_count(d)
        num = f"p{n}" + (f" of {phases}" if phases else "")
    elif base == "self-check":
        num = f"r{n}"
    return table.get(base, base).format(n=num)


def task_state(d, it):
    """(words, category) of a task; category is one of CATEGORY_WORDS."""
    kind, st = it["kind"], it["status"]
    try:
        base, _ = h0_tbase.parse_stage(kind, it["stage"])
    except h0_tbase.Refused:
        return f"{it['stage']}, {st}", "other"
    if st.startswith("blocked:"):
        reason = st.split(":", 1)[1]
        ref = ((it.get("block") or {}).get("question") or "").partition("#")[2]
        return f"blocked: {BLOCK_WORDS.get(reason, reason)}" + (f" {ref}" if ref else ""), "blocked"
    if base == "merged":
        return "merged", "done"
    if st == "done":
        return "done", "done"
    if base in ("pr-posted", "in-review"):
        pr = f"PR #{it['pr']}" if it.get("pr") else "PR"
        return f"{pr} {'in review' if base == 'in-review' else 'posted'}", "review"
    lock = it.get("lock") or {}
    if st == "running" and lock.get("stage"):
        return f"{stage_words(RUN_WORDS, kind, lock['stage'], d)} now", "progress"
    if base == "none":
        return "not started", "todo"
    words = stage_words(DONE_WORDS, kind, it["stage"], d)
    if st == "waiting:user":
        return (words if base == "handover" else f"{words}, your turn"), "yours"
    return words, "progress"


def roadmap_state(status):
    """(words, category) from a roadmap entry's own yaml status, for an entry without a task."""
    s = (status or "").lower()
    if s in ROADMAP_WORDS:
        return ROADMAP_WORDS[s]
    if s in DROPPED:
        return "dropped", "dropped"
    if s == ARCHIVED:
        return "archived", "archived"
    return (s or "no status"), "other"


def status_for(category):
    """The yaml status a task's category syncs to: done, blocked, todo, else in-progress."""
    return STATUS_OF.get(category, "in-progress")


def idea_words(cats):
    """The state of an idea from its parts' categories: a count, never "done"."""
    if not cats:
        return "idea, no parts yet"
    n, merged = len(cats), sum(1 for c in cats if c == "done")
    rest = [f"{sum(1 for c in cats if c == k)} {w}" for k, w in CATEGORY_WORDS
            if k not in ("done", "todo") and any(c == k for c in cats)]
    return f"idea: {merged} of {n} parts merged" + (", " + ", ".join(rest) if rest else "")


def entry_view(entry, match, tasks):
    """One row of the roadmap screen for an entry: its state in words, category and where it came from,
    and with a task whether roadmap.md's status differs from the task's (drift)."""
    rs = (entry["fields"].get("status") or "").lower()
    row = {"id": entry["id"], "title": entry["title"], "story": entry.get("story"), "deps": entry["deps"],
           "kind": entry.get("kind"), "parent": entry.get("parent"), "roadmap_status": rs or None,
           "change_id": entry["fields"].get("change_id") or None, "task": None,
           "required_by": entry["fields"].get("required_by") or None}
    if is_idea(entry) and rs not in (*DROPPED, ARCHIVED):
        row.update({"state": "idea", "category": "idea", "source": "roadmap", "drift": False, "want": None})
    elif match:
        d, it = match
        words, cat = task_state(d, it)
        fb = open_feedback(d, tasks)
        if fb and cat == "review":
            fw, fcat = task_state(*fb)
            if fcat in ("yours", "blocked", "progress"):
                words += f", {'feedback ' if fcat == 'blocked' else ''}{fw}"
        want = status_for(cat)
        row.update({"state": words, "category": cat, "source": "task", "task": it["id"], "stage": it["stage"],
                    "status": it["status"], "pr": it.get("pr"),
                    "want": want, "drift": rs in ("", *ROADMAP_WORDS) and (rs or "todo") != want})
    else:
        words, cat = roadmap_state(rs)
        row.update({"state": words, "category": cat, "source": "roadmap", "drift": False, "want": None})
    return row


def summary(rows, noun):
    """(count line, {category: n}) of the rows, with how many not-started ones can start; noun is
    (singular, plural)."""
    counts = {}
    for r in rows:
        counts[r["category"]] = counts.get(r["category"], 0) + 1
    parts = []
    for cat, words in CATEGORY_WORDS:
        if counts.get(cat):
            part = f"{counts[cat]} {words}"
            waiting = sum(1 for r in rows if r["category"] == cat and r.get("waits_for"))
            if cat == "todo" and waiting:
                part += f" ({counts[cat] - waiting} can start, {waiting} wait for deps)"
            parts.append(part)
    return f"{len(rows)} {noun[len(rows) != 1]}" + (": " + ", ".join(parts) if parts else ""), counts


def work_view(ctx, work_dir, tasks):
    """The view of one feature: its entries in tree order with their state, what they wait for, the ones built
    ahead of a dependency, the summary line and the shape problems."""
    rm = read_roadmap(os.path.join(work_dir, "roadmap.md"))
    order = in_tree_order(rm["entries"])
    rows = []
    for e, lv in order:
        r = entry_view(e, None if is_idea(e) else entry_task(e, tasks), tasks)
        r["level"] = lv
        rows.append(r)
    cats = {r["id"]: r["category"] for r in rows}
    for r in rows:
        if r["category"] == "idea":
            r["state"] = idea_words([cats[x] for x in descendants(rm["entries"], r["id"]) if cats[x] != "idea"])
    ahead = built_ahead(rm["entries"], tasks, {i for i, c in cats.items() if c in CLOSED})
    for r in rows:
        r["waits_for"] = [] if r["category"] in CLOSED else \
            [x for x in r["deps"] if x in cats and cats[x] not in CLOSED]
        r["ahead"] = ahead.get(r["id"], [])
    line, counts = summary([r for r in rows if r["category"] != "idea"], ("task", "tasks"))
    ideas = sum(1 for r in rows if r["category"] == "idea")
    if ideas:
        line += f"; {ideas} {'idea' if ideas == 1 else 'ideas'} not cut into tasks yet"
    return {"work": os.path.basename(work_dir), "title": rm["title"] or work_title(work_dir),
            "path": os.path.relpath(rm["path"], ctx), "summary": line, "counts": counts, "entries": rows,
            "problems": shape_problems(rm["entries"])}


def single_view(ctx, work_dir, tasks):
    """The row of a work folder without a roadmap: its change task's state, else feature.md's status."""
    work = os.path.basename(work_dir)
    changes = [(d, it) for d, it in tasks if it["kind"] == "change"]
    match = next(((d, it) for d, it in changes if it["id"] == work), changes[0] if changes else None)
    fm = re.match(r"---\n(.*?)\n---", h0_tbase.read(work_dir, "feature.md") or "", re.S)
    title = match[1]["title"] if match and match[1]["title"] != match[1]["id"] else None
    entry = {"id": work, "title": title or work_title(work_dir), "deps": [],
             "fields": {"status": yaml_fields(fm.group(1)).get("status", "") if fm else ""}}
    row = entry_view(entry, match, tasks)
    row.update({"waits_for": [], "drift": False})
    return row


def view(ctx, work=None, all_=False):
    """{"works": [...], "single": [...]}: each feature's view and each single ticket's row, with the summary
    line of the single tickets; for one work when given."""
    tasks = tasks_by_work(ctx)
    works, single = [], []
    for wd in work_dirs(ctx):
        w = os.path.basename(wd)
        if work and w != work:
            continue
        if os.path.isfile(os.path.join(wd, "roadmap.md")):
            works.append(work_view(ctx, wd, tasks.get(w, [])))
        else:
            single.append(single_view(ctx, wd, tasks.get(w, [])))
    line, counts = summary(single, ("single ticket", "single tickets"))
    return {"works": works, "single": single, "single_summary": line, "single_counts": counts,
            "list_single": bool(all_ or work)}


def short(text, n=TITLE_MAX):
    """The text on one line, cut to n characters with … at the end when longer."""
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def table(rows, deps=True):
    """The text lines of a roadmap table: id, title indented by level, state, and what it waits for or the drift."""
    idw = max((len(r["id"]) for r in rows), default=0)
    stw = min(max((len(r["state"]) for r in rows), default=0), 44)
    out = []
    for r in rows:
        tail = ""
        if deps and r.get("ahead"):
            tail = f"built before {', '.join(r['ahead'])} merged: update it once that merges"
        elif deps and r.get("waits_for"):
            tail = "waits for " + ", ".join(r["waits_for"])
        elif deps and r["category"] == "todo":
            tail = "can start" + (f" (after {', '.join(r['deps'])})" if r["deps"] else "")
        if r.get("drift"):
            tail = (tail + "; " if tail else "") + f"roadmap.md says {r['roadmap_status'] or 'no status'}"
        label = {"foundation": "(foundation) ", IDEA: "(idea) "}.get(r.get("kind") or "", "")
        indent = "  " * (r.get("level") or 0)
        title = indent + short(label + (r.get("story") or r["title"]), TITLE_MAX - len(indent))
        line = f"  {r['id']:<{idw}}  {title:<{TITLE_MAX}}  {r['state']:<{stw}}  {tail}"
        out.append(line.rstrip())
    return out


def text(v):
    """The plain-text roadmap screen of a view."""
    out = []
    for w in v["works"]:
        name = w["title"][:1].upper() + w["title"][1:]
        work = "" if name.casefold() == w["work"] else f" ({w['work']})"
        out.append(f"{name}{work}: {w['summary']}")
        out += table(w["entries"])
        out += [f"  shape: {p}" for p in w.get("problems") or []]
        out += [f"  required: {r['id']} by {r['required_by']}" for r in w["entries"] if r.get("required_by")]
        drift = [r["id"] for r in w["entries"] if r.get("drift")]
        if drift:
            out.append(f"  roadmap.md differs from the tasks on {', '.join(drift)}: `roadmap --fix` shows the change")
        out.append("")
    if v["single"]:
        out.append(v["single_summary"][:1].upper() + v["single_summary"][1:])
        if v["list_single"]:
            out += table(v["single"], deps=False)
    elif not v["works"]:
        out.append("no work folders")
    return "\n".join(out).rstrip() + "\n"


def entry_of(entries, task):
    """The roadmap entry of a task: the one its roadmap names, else the one whose change_id is its id."""
    by_rid = find(entries, task.get("roadmap"))
    return by_rid or next((e for e in entries if e["fields"].get("change_id") == task["id"]), None)


def decide(current, want):
    """same | write | user (a status sync never overwrites) | ahead (roadmap done, task not)."""
    if (current or "todo") == want:
        return "same"
    if current not in ("", *SYNCED):
        return "user"
    if current == "done":
        return "ahead"
    return "write"


def set_status(text, rid, value):
    """The roadmap text with the entry's yaml status set to value (added when missing); refuses a missing entry."""
    for m in YAML_BLOCK.finditer(text):
        block = m.group(1)
        if yaml_fields(block).get("id") != rid:
            continue
        if re.search(r"^status:", block, re.M):
            new = re.sub(r"^status:[^\n]*", lambda _: f"status: {value}", block, count=1, flags=re.M)
        else:
            new = block + f"status: {value}\n"
        return text[:m.start(1)] + new + text[m.end(1):]
    raise h0_tbase.Refused(f"roadmap entry {rid} vanished")


def add_change(text, line):
    """The roadmap text with the line added under `## Changes` (the section added when missing), once."""
    if line in text.splitlines():
        return text
    m = re.search(r"^## Changes[^\n]*\n", text, re.M)
    if not m:
        return text.rstrip("\n") + f"\n\n## Changes\n\n{line}\n"
    nxt = re.search(r"^## ", text[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    body = text[m.end():end]
    new = (body.rstrip() + "\n" if body.strip() else "\n") + line + "\n" + ("\n" if nxt else "")
    return text[:m.end()] + new + text[end:]


def write_text(path, text):
    """Writes the roadmap atomically (a temp file then a rename), keeping the file's mode."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".roadmap.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def log_write(ctx, line):
    """Appends a timestamped line to the queue's writes.log."""
    os.makedirs(os.path.join(ctx, "queue"), exist_ok=True)
    with open(os.path.join(ctx, "queue", "writes.log"), "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')} {line}\n")


@contextlib.contextmanager
def locked(work_dir):
    """Holds the work folder's .roadmap.lock while the block runs."""
    with open(os.path.join(work_dir, ".roadmap.lock"), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def write_status(ctx, path, entry, task, words, want, why):
    """Writes the entry's new status (and a Changes line when it becomes done) and logs the write;
    returns the line saying what changed."""
    rid, old = entry["id"], entry["fields"].get("status") or "no status"
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = set_status(text, rid, want)
    if want == "done":
        pr = f" (PR #{task['pr']})" if task.get("pr") and "PR #" not in words else ""
        text = add_change(text, f"- {datetime.date.today().isoformat()}: {rid} done: {task['id']} {words}{pr}; "
                                f"status synced from the task by h0.")
    write_text(path, text)
    log_write(ctx, f"roadmap: {os.path.relpath(path, ctx)} {rid} status {old} → {want} "
                   f"(task {task['id']}: {words}; {why})")
    return f"{rid}: {old} → {want}"


def sync_task(d, task):
    """Set the task's roadmap entry's status from the task; the change line, or None."""
    if task.get("kind") != "change" or os.path.basename(os.path.dirname(d)) != "tasks":
        return None
    work_dir = os.path.dirname(os.path.dirname(d))
    path = os.path.join(work_dir, "roadmap.md")
    if not os.path.isfile(path):
        return None
    ctx = os.path.dirname(os.path.dirname(work_dir))
    with locked(work_dir):
        entry = entry_of(read_roadmap(path)["entries"], task)
        if entry is None or is_idea(entry):
            return None
        words, cat = task_state(d, task)
        want = status_for(cat)
        if decide((entry["fields"].get("status") or "").lower(), want) != "write":
            return None
        return write_status(ctx, path, entry, task, words, want, f"stage {task['stage']}, {task['status']}")


def fix(ctx, work=None, apply=False):
    """Reconcile every roadmap entry that has a task; one line per difference."""
    tasks = tasks_by_work(ctx)
    lines = []
    for wd in work_dirs(ctx):
        w, path = os.path.basename(wd), os.path.join(wd, "roadmap.md")
        if (work and w != work) or not os.path.isfile(path):
            continue
        with locked(wd):
            entries = read_roadmap(path)["entries"]
            lines += [f"{w} {p}; not changed: decide where it goes" for p in shape_problems(entries)]
            for entry in entries:
                if is_idea(entry):
                    continue
                match = entry_task(entry, tasks.get(w, []))
                if not match:
                    continue
                d, it = match
                words, cat = task_state(d, it)
                want = status_for(cat)
                current = (entry["fields"].get("status") or "").lower()
                verdict = decide(current, want)
                label = f"{w} {entry['id']}"
                if verdict == "write":
                    if apply:
                        write_status(ctx, path, entry, it, words, want, "roadmap --fix")
                    lines.append(f"{label}: {current or 'no status'} → {want} (task {it['id']}: {words})")
                elif verdict == "user":
                    lines.append(f"{label}: left {current}, the user's call (task {it['id']}: {words})")
                elif verdict == "ahead":
                    lines.append(f"{label}: left done although task {it['id']} is {words}; if it merged: "
                                 f"h0-task.py gh {it['id']} merged")
    return lines
