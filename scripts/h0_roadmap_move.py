"""Moving and archiving roadmap parts: what a wrap-up does with each part once the owner has answered.

    move(ctx, work, rid, to=..., parent=None)   the entry and every part under it go to another
                                                idea's roadmap with new T-ids (`was: <work>/<old>`),
                                                their task folders to that work folder; deps and
                                                stack_parent between what moves and what stays
                                                are dropped and named in the lines
    move(ctx, work, rid, alone=True)            one task entry becomes its own single work folder
    archive(ctx, work, rid=None)                a whole work folder to archive/work/<w>/, or one
                                                part and its subtree: their task folders to
                                                archive/work/<w>/tasks/, entries `status: archived`

Each returns (lines, do): the lines say what would change; do() changes it. Nothing is
written before do(). Refused (h0_tbase.Refused) while a task that would move is running or
queued; archive also while an unfinished part has no answer (moved away, `dropped`,
`archived`, or its task done) or a task still holds a worktree, database or stack (its
created.txt: /h0-cleanup only sees work/). Branches, PRs and worktrees stay where they are. Text files
h0 owns that name a moved folder (the moved tasks' own files, mailbox/, queue/, metrics/)
get the new path; run logs and sources keep theirs.
"""
import datetime
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import h0_roadmap as hr
import h0_tbase

Refused = h0_tbase.Refused
TEXT = (".md", ".json", ".jsonl", ".txt", ".html", ".yaml", ".yml")
SKIP_DIRS = {".git", "node_modules", "sources", "transcripts"}
SKIP_FILES = {"writes.log"}
MAX_BYTES = 5 * 1024 * 1024


def today():
    """Today's date as YYYY-MM-DD."""
    return datetime.date.today().isoformat()


def read(path, errors="strict"):
    """The text of the file at path."""
    with open(path, encoding="utf-8", errors=errors) as f:
        return f.read()


def own_heading(text, m, rid):
    """The heading match just before yaml block m when it names rid (the entry's own heading), else None."""
    heads = list(re.finditer(r"^(#{2,4}) .*$", text[:m.start()], re.M))
    hm = heads[-1] if heads else None
    tm = hm and re.match(rf"^#{{2,4}}\s+{re.escape(rid)}\b\s*[:.\-–—]?\s*(.*)$", hm.group(0))
    return (hm, tm) if tm else None


def entry_starts(text):
    """[(start, yaml block match, own heading or None)] of every entry with an id, in file order: an
    entry starts at its own heading, else at its yaml block."""
    out = []
    for m in hr.YAML_BLOCK.finditer(text):
        rid = hr.yaml_fields(m.group(1)).get("id")
        if rid:
            own = own_heading(text, m, rid)
            out.append((own[0].start() if own else m.start(), m, own))
    return out


def enclosing_level(text, m):
    """The level (2-4) of the last heading before yaml block m: a heading-less entry ends at the next
    heading that is not nested deeper than that one."""
    heads = re.findall(r"^(#{1,6}) ", text[:m.start()], re.M)
    return min(max(len(heads[-1]) if heads else 2, 2), 4)


def section(text, rid):
    """(start, end, title) of the entry's part of roadmap.md: its own heading (else its yaml block) to the
    next heading of the same or a higher level (with no heading of its own: than the last heading above
    it) or the next entry's start."""
    starts = entry_starts(text)
    for start, m, own in starts:
        if hr.yaml_fields(m.group(1)).get("id") != rid:
            continue
        level = len(own[0].group(1)) if own else enclosing_level(text, m)
        nxt = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, m.end())
        end = min([nxt.start() if nxt else len(text), *(s for s, _, _ in starts if s >= m.end())])
        return start, end, (own and own[1].group(1).strip()) or hr.yaml_fields(m.group(1)).get("outcome") or rid
    raise Refused(f"roadmap entry {rid} has no yaml block")


def cut(text, rids):
    """The roadmap text without the parts of these entries."""
    for rid in rids:
        s, e, _ = section(text, rid)
        text = text[:s] + text[e:]
    return text


def set_line(block, key, value):
    """A yaml block with `key: value` set (None removes the line)."""
    rx = re.compile(rf"^{key}:[^\n]*\n?", re.M)
    if value is None:
        return rx.sub("", block)
    if rx.search(block):
        return rx.sub(lambda _: f"{key}: {value}\n", block, count=1)
    return re.sub(r"^(id:[^\n]*\n)", lambda m: m.group(1) + f"{key}: {value}\n", block, count=1, flags=re.M)


def set_field(text, rid, key, value):
    """The roadmap text with `key: value` set in the entry's yaml block (None removes the line)."""
    for m in hr.YAML_BLOCK.finditer(text):
        if hr.yaml_fields(m.group(1)).get("id") == rid:
            return text[:m.start(1)] + set_line(m.group(1), key, value) + text[m.end(1):]
    raise Refused(f"roadmap entry {rid} vanished")


def moved_part(src_text, e, new, top, to, work):
    """(part text for the target roadmap, title, dry-run lines) of moved entry e: new id, `was`, parent
    (top for the moved root), deps and stack_parent that moved along renamed, the others dropped."""
    s, end, title = section(src_text, e["id"])
    chunk = src_text[s:end]
    m = next(b for b in hr.YAML_BLOCK.finditer(chunk) if hr.yaml_fields(b.group(1)).get("id") == e["id"])
    block = set_line(m.group(1), "id", new[e["id"]])
    block = set_line(block, "was", f"{work}/{e['id']}")
    block = set_line(block, "parent", new.get(e.get("parent")) or top)
    lines = [f"dep dropped (not in {to}): {e['id']} → {x}" for x in e["deps"] if x not in new]
    if "deps" in e["fields"] or e["deps"]:
        block = set_line(block, "deps", f"[{', '.join(new[x] for x in e['deps'] if x in new)}]")
    sp = e["fields"].get("stack_parent")
    if sp in new:
        block = set_line(block, "stack_parent", new[sp])
    elif sp and re.fullmatch(r"T-\d+", sp):
        block = set_line(block, "stack_parent", None)
        lines.append(f"stack_parent dropped (not in {to}): {e['id']} → {sp}")
    body = chunk[m.end():].strip("\n")
    part = f"### {new[e['id']]}: {title}\n\n```yaml\n{block}```\n" + (f"\n{body}\n" if body else "")
    return part, title, lines


def unlink_left(text, entries, new, to):
    """(roadmap text, dry-run lines) with the deps and stack_parent that entries staying behind have on
    moved entries dropped: those ids leave this roadmap and may be handed out again."""
    lines = []
    for e in entries:
        if e["id"] in new:
            continue
        gone = [x for x in e["deps"] if x in new]
        if gone:
            text = set_field(text, e["id"], "deps", f"[{', '.join(x for x in e['deps'] if x not in new)}]")
            lines += [f"dep dropped (moved to {to}): {e['id']} → {x}" for x in gone]
        if e["fields"].get("stack_parent") in new:
            text = set_field(text, e["id"], "stack_parent", None)
            lines.append(f"stack_parent dropped (moved to {to}): {e['id']} → {e['fields']['stack_parent']}")
    return text, lines


def insert(text, part):
    """The roadmap text with part added just before `## Changes`, else at the end."""
    m = re.search(r"^## Changes", text, re.M)
    if not m:
        return text.rstrip("\n") + "\n\n" + part.rstrip("\n") + "\n"
    return text[:m.start()] + part.rstrip("\n") + "\n\n" + text[m.start():]


def tasks_in(folder):
    """Every task folder under folder, nested rounds included."""
    return [os.path.dirname(p) for p in glob.glob(os.path.join(folder, "**", "task.json"), recursive=True)]


def check_idle(ctx, folders):
    """Refuses while a task under these folders is running or queued."""
    import h0_qbase
    queued = {r["id"] for r in h0_qbase.load_backlog(ctx)["tasks"]}
    for folder in folders:
        for d in tasks_in(folder):
            it = h0_tbase.load(d)
            if it["status"] == "running":
                raise Refused(f"task {it['id']} is running; it moves once its stage ends (`h0-queue.py pause` stops new ones)")
            if it["id"] in queued:
                raise Refused(f"task {it['id']} is queued; `h0-queue.py remove {it['id']}` first")


def check_released(ctx, folders):
    """Archived tasks drop out of /h0-cleanup's view, so what they still hold is released first."""
    for folder in folders:
        for m in glob.glob(os.path.join(folder, "**", "created.txt"), recursive=True):
            held = [ln.split("\t", 1)[0] for ln in read(m).splitlines() if "\t" in ln and not ln.startswith("#")]
            if held:
                rel = os.path.relpath(os.path.dirname(m), ctx)
                raise Refused(f"{rel} still holds {', '.join(sorted(set(held)))}: /h0-cleanup first")


def rewrite_paths(ctx, roots, old, new):
    """Every text file under roots naming ctx-relative `old` (a folder) names `new` instead."""
    rx = re.compile(r"(?<!archive/)(?<![\w.-])" + re.escape(old) + r"(?![\w.-])") if old.startswith("work/") \
        else re.compile(r"(?<![\w.-])" + re.escape(old) + r"(?![\w.-])")
    changed = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
            for f in files:
                path = os.path.join(d, f)
                if not f.endswith(TEXT) or f in SKIP_FILES or os.path.getsize(path) > MAX_BYTES:
                    continue
                text = read(path, errors="surrogateescape")
                out = rx.sub(new, text)
                if out != text:
                    tmp = path + ".h0move.tmp"
                    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as fh:
                        fh.write(out)
                    os.replace(tmp, path)
                    changed.append(path)
    return changed


def owned_roots(ctx):
    """The ctx folders whose files may name a moved folder: mailbox, queue, metrics."""
    return [os.path.join(ctx, x) for x in ("mailbox", "queue", "metrics")]


def load(ctx, work):
    """(work folder, roadmap.md path, its entries). Refuses a work folder without roadmap.md."""
    wdir = os.path.join(ctx, "work", work)
    path = os.path.join(wdir, "roadmap.md")
    if not os.path.isfile(path):
        raise Refused(f"work/{work} has no roadmap.md")
    return wdir, path, hr.read_roadmap(path)["entries"]


def subtree(entries, rid):
    """The entry and every part under it, in tree order. Refuses an unknown id."""
    if not hr.find(entries, rid):
        raise Refused(f"no entry {rid} in this roadmap")
    ids = [rid] + hr.descendants(entries, rid)
    return [e for e, _ in hr.in_tree_order(entries) if e["id"] in ids]


def folders_of(ctx, work, wdir, entries):
    """{entry id: task folder} for the entries that have one: an idea's tasks/<T-id>/, a task's folder."""
    tasks = hr.tasks_by_work(ctx).get(work, [])
    out = {}
    for e in entries:
        m = hr.entry_task(e, tasks)
        if m:
            out[e["id"]] = m[0]
        elif os.path.isdir(os.path.join(wdir, "tasks", e["id"])):
            out[e["id"]] = os.path.join(wdir, "tasks", e["id"])
    return out


def unfinished(ctx, work, entries):
    """Ids of the entries that aren't ideas, closed or dropped and whose task isn't done."""
    tasks = hr.tasks_by_work(ctx).get(work, [])
    out = []
    for e in entries:
        if hr.is_idea(e) or (e["fields"].get("status") or "").lower() in (*hr.CLOSED, *hr.DROPPED):
            continue
        m = hr.entry_task(e, tasks)
        if not (m and m[1]["status"] == "done"):
            out.append(e["id"])
    return out


def move_folder(src, dst):
    """Moves a folder to dst, creating its parent. Refuses when dst exists."""
    if os.path.exists(dst):
        raise Refused(f"{dst} already exists")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.rename(src, dst)


def retag(folder, work, roadmap=False, rid=None):
    """task.json under a moved folder: `work` follows it; the folder's own task gets `roadmap` rid."""
    for d in tasks_in(folder):
        with h0_tbase.editing(d) as it:
            it["work"] = work
            if roadmap and d == folder:
                it["roadmap"] = rid


def move(ctx, work, rid, to=None, parent=None, alone=False):
    """Plans moving an entry and its subtree to another work's roadmap (new T-ids) or, alone, to its own work folder;
    (lines, do). Refuses while a task would move running or queued, or the target is bad."""
    if bool(to) == bool(alone):
        raise Refused("say where: --to <work> or --alone")
    wdir, path, entries = load(ctx, work)
    parts = subtree(entries, rid)
    folders = folders_of(ctx, work, wdir, parts)
    check_idle(ctx, folders.values())
    src_text = read(path)
    if alone:
        return move_alone(ctx, work, wdir, path, src_text, parts, folders)
    if to == work:
        raise Refused("that is the same roadmap; change `parent:` in it instead")
    ddir, dpath, dentries = load(ctx, to)
    if parent and not hr.find(dentries, parent):
        raise Refused(f"no entry {parent} in work/{to}/roadmap.md")
    first = int(hr.next_id(dpath)[2:])
    new = {e["id"]: f"T-{first + i:02d}" for i, e in enumerate(parts)}
    dest_text, lines, dropped = read(dpath), [], []
    for e in parts:
        part, title, more = moved_part(src_text, e, new, parent if e["id"] == rid else None, to, work)
        dest_text = insert(dest_text, part)
        lines.append(f"{work}/{e['id']} → {to}/{new[e['id']]} ({title})")
        dropped += more
    moved = ", ".join(f"{e['id']} → {new[e['id']]}" for e in parts)
    dest_text = hr.add_change(dest_text, f"- {today()}: from {work}: {moved}; moved by h0 on the owner's word.")
    problems = [p for p in hr.shape_problems(hr.read_roadmap_text(dest_text)["entries"])
                if p.split(":")[0] in new.values()]
    if problems:
        raise Refused("; ".join(problems))
    src_new, unlinked = unlink_left(cut(src_text, [e["id"] for e in reversed(parts)]), entries, new, to)
    src_new = hr.add_change(src_new, f"- {today()}: moved to {to}: {moved}; on the owner's word.")
    lines += dropped + unlinked
    plan = []
    for e in parts:
        f = folders.get(e["id"])
        if f:
            name = new[e["id"]] if os.path.basename(f) == e["id"] else os.path.basename(f)
            plan.append((e["id"], f, os.path.join(ddir, "tasks", name)))
            lines.append(f"folder {os.path.relpath(f, ctx)} → {os.path.relpath(plan[-1][2], ctx)}")

    def do():
        """Moves the task folders, retags their tasks, rewrites paths, writes both roadmaps and redraws their maps."""
        for _, src, dst in plan:
            move_folder(src, dst)
        for eid, _, dst in plan:
            retag(dst, to, roadmap=True, rid=new[eid])
        for _, src, dst in plan:
            rewrite_paths(ctx, [*(d for _, _, d in plan), *owned_roots(ctx)], os.path.relpath(src, ctx), os.path.relpath(dst, ctx))
        hr.write_text(dpath, dest_text)
        hr.write_text(path, src_new)
        hr.log_write(ctx, f"roadmap: moved {work} {moved} to {to}")
        refresh(ctx, work, to)
    return lines, do


def move_alone(ctx, work, wdir, path, src_text, parts, folders):
    """Plans moving one task entry out to its own work folder named by its task id; (lines, do).
    Refuses an entry with parts or no task yet, or when that folder exists."""
    e = parts[0]
    if len(parts) > 1 or hr.is_idea(e):
        raise Refused(f"{e['id']} has parts: refine it as a new idea (/h0-refine) and move its parts there with --to")
    f = folders.get(e["id"])
    if not f:
        raise Refused(f"{e['id']} has no task yet: refine it first, or drop it")
    it = h0_tbase.load(f)
    new_work = it["id"]
    for base in ("work", os.path.join("archive", "work")):
        if os.path.exists(os.path.join(ctx, base, new_work)):
            raise Refused(f"{base}/{new_work} already exists")
    _, _, title = section(src_text, e["id"])
    ndir = os.path.join(ctx, "work", new_work)
    dst = os.path.join(ndir, "tasks", os.path.basename(f))
    lines = [f"{work}/{e['id']} → its own work folder work/{new_work} ({title})",
             f"folder {os.path.relpath(f, ctx)} → {os.path.relpath(dst, ctx)}"]
    src_new = hr.add_change(cut(src_text, [e["id"]]),
                            f"- {today()}: {e['id']} moved to its own work folder {new_work}; on the owner's word.")
    issue = f"issue: {it['issue']}\n" if it.get("issue") else ""
    feature = (f"---\nid: {new_work}\nkind: small\n{issue}change_id: {it['id']}\nstatus: in-progress\n"
               f"created: {today()}\nupdated: {today()}\ntracker:\n---\n\n# {title}\n\n"
               f"Was {work} {e['id']}, moved out on {today()} on the owner's word.\n")

    def do():
        """Moves the task folder, writes the new feature.md, retags it, rewrites paths and writes the old roadmap."""
        move_folder(f, dst)
        with open(os.path.join(ndir, "feature.md"), "w", encoding="utf-8") as fh:
            fh.write(feature)
        retag(dst, new_work, roadmap=True, rid=None)
        rewrite_paths(ctx, [dst, *owned_roots(ctx)], os.path.relpath(f, ctx), os.path.relpath(dst, ctx))
        hr.write_text(path, src_new)
        hr.log_write(ctx, f"roadmap: moved {work} {e['id']} to its own work folder {new_work}")
        refresh(ctx, work)
    return lines, do


def archive(ctx, work, rid=None):
    """Plans archiving a whole work folder, or one entry and its subtree; (lines, do). Refuses while a part is
    unfinished without an answer, a task would move running or queued, or one still holds resources."""
    wdir = os.path.join(ctx, "work", work)
    if not os.path.isdir(wdir):
        raise Refused(f"no work folder {work}")
    path = os.path.join(wdir, "roadmap.md")
    entries = hr.read_roadmap(path)["entries"] if os.path.isfile(path) else []
    if rid is None:
        return archive_all(ctx, work, wdir, entries)
    if not entries:
        raise Refused(f"work/{work} has no roadmap.md: archive the whole folder")
    parts = subtree(entries, rid)
    open_ = unfinished(ctx, work, parts)
    if open_:
        raise Refused(answer_first(open_))
    folders = folders_of(ctx, work, wdir, parts)
    check_idle(ctx, folders.values())
    check_released(ctx, folders.values())
    adir = os.path.join(ctx, "archive", "work", work, "tasks")
    plan = [(f, os.path.join(adir, os.path.basename(f))) for f in folders.values()]
    text = read(path)
    for e in parts:
        if (e["fields"].get("status") or "").lower() not in hr.DROPPED:
            text = hr.set_status(text, e["id"], hr.ARCHIVED)
    ids = ", ".join(e["id"] for e in parts)
    text = hr.add_change(text, f"- {today()}: archived {ids} on the owner's word; task folders in archive/work/{work}/tasks/.")
    lines = [f"{ids}: status archived"] + [f"folder {os.path.relpath(s, ctx)} → {os.path.relpath(d, ctx)}" for s, d in plan]

    def do():
        """Moves the task folders to the archive, rewrites paths and writes the roadmap with the parts archived."""
        for s, d in plan:
            move_folder(s, d)
        for s, d in plan:
            rewrite_paths(ctx, [*(x for _, x in plan), *owned_roots(ctx)], os.path.relpath(s, ctx), os.path.relpath(d, ctx))
        hr.write_text(path, text)
        hr.log_write(ctx, f"roadmap: archived {work} {ids}")
        refresh(ctx, work)
    return lines, do


def archive_all(ctx, work, wdir, entries):
    """Plans archiving the whole work folder to archive/work/<work>; (lines, do). Refuses as archive does."""
    if entries:
        open_ = unfinished(ctx, work, entries)
    else:
        open_ = [h0_tbase.load(d)["id"] for d in tasks_in(os.path.join(wdir, "tasks"))
                 if h0_tbase.load(d)["status"] != "done"]
    if open_:
        raise Refused(answer_first(open_))
    check_idle(ctx, [os.path.join(wdir, "tasks")])
    check_released(ctx, [os.path.join(wdir, "tasks")])
    dst = os.path.join(ctx, "archive", "work", work)
    lines = [f"work/{work} → archive/work/{work} (gone from today, the queue and `roadmap`)"]

    def do():
        """Moves the work folder to the archive, rewrites paths and redraws the maps."""
        move_folder(wdir, dst)
        rewrite_paths(ctx, [dst, *owned_roots(ctx)], f"work/{work}", f"archive/work/{work}")
        hr.log_write(ctx, f"roadmap: archived work/{work}")
        refresh(ctx)
    return lines, do


def answer_first(ids):
    """The refusal text for unfinished parts: each needs an answer first (move, drop or archive)."""
    return (f"not finished yet: {', '.join(ids)}. Answer each first: move it (--move <id> --to <work> | "
            "--alone), drop it (`status: dropped` with the why), or archive it with the rest "
            "(`status: archived`)")


def refresh(ctx, *works):
    """Redraws the roadmap maps of these works and the project's, when they exist; a failure is only printed."""
    try:
        import h0_roadmap_map
        for w in works:
            if os.path.isfile(os.path.join(ctx, "work", w, "roadmap.md")):
                h0_roadmap_map.write(ctx, w)
        if os.path.exists(os.path.join(ctx, "roadmap.html")):
            h0_roadmap_map.write(ctx, None)
    except Exception as e:  # noqa: BLE001
        print(f"roadmap map not rendered: {e}", file=sys.stderr)
