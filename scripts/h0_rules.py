"""A project's review rules and lessons as a measured set: added from data, judged by data, removed by data.

    python3 -I h0-rules.py ids <ctx>
    python3 -I h0-rules.py add <ctx> --topic <file.md> --title T --text-file F --why W --source S
    python3 -I h0-rules.py add-lesson <ctx> --title T --text-file F --why W --source S
    python3 -I h0-rules.py record <ctx> <review out dir>
    python3 -I h0-rules.py miss <ctx> <RR-xxxx|LS-xxxx> --source S --why W
    python3 -I h0-rules.py rewrite <ctx> <RR-xxxx|LS-xxxx> --text-file F --why W --source S
    python3 -I h0-rules.py remove <ctx> <RR-xxxx|LS-xxxx> --why W
    python3 -I h0-rules.py report <ctx> [--json]
    python3 -I h0-rules.py recent <ctx> [--days 7]

<ctx> may also be given as --ctx <ctx>, or left out inside a project (found from the current folder).

Review rules are `## ` sections of `<ctx>/project/review-rules/<topic>.md` with a `**Trigger:**`
line, id `RR-xxxx` in the heading; lessons are the `## ` sections of `<ctx>/project/lessons.md`, id
`LS-xxxx`. An id is 4 random hex characters, given once and never reused, so runs adding at the same
time never collide and a rewrite keeps it. `ids` gives one to any entry without. `add` and `add-lesson` put a new one in on trial: no
approval, the data judges it (a run's outbox lesson comes in this way at delivery, or adds its
weight to a lesson it repeats). Data:

- reviews: `rules.json` in a review's out dir ({"checked": [ids whose trigger matched the diff],
  "rows": [{"rule": "RR-xxxx" or "LS-xxxx", "row": "B-2", "bucket": "patch|decision|follow-up|accept|dismissed"}]}),
  logged once per dir by `record`;
- stages: result.json `lessons_used` (ids), read for the report;
- misses: a maintainer comment a rule or lesson should have caught, or a problem a lesson says
  how to avoid happening anyway (`miss`).

After each record or miss the verdict removes, on its own, a noisy entry (3 or more rows
dismissed in triage, more than were kept) and one that missed twice since it was added or last
rewritten (after the first miss the caller rewrites it sharper). Removed entries move to
`<ctx>/project/removed.md` with the date and why. Events are in `<ctx>/project/rules-log.jsonl`.
A lesson still on trial that no stage listed in `lessons_used` within 14 days of being added is
removed the same way (checked at each record, miss and delivered lesson); a run that proposes it
again, before or after its removal, brings it back on a fresh 14-day trial. `report` also flags
older entries that never fired or were never used (retro material, never removed for that alone).
"""
import argparse
import contextlib
import datetime
import fcntl
import glob
import json
import os
import re
import secrets
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_tbase

HEAD = re.compile(r"^## (?:((?:RR|LS)-[0-9a-f]{4,}): )?(.+)$")
ID = re.compile(r"\b(?:RR|LS)-[0-9a-f]{4,}\b")
KEPT = {"patch", "decision", "follow-up", "accept"}
NOISE_MIN = 3
MISSES_MAX = 2
QUIET_CHECKS = 8
QUIET_DAYS = 60
TRIAL_DAYS = 14
NEEDS = {"RR": ("**Trigger:**", "**Failure:**", "**Verification:**"), "LS": ("**Rule**",)}
LABELS = re.compile(r"(?:^|(?<=[.;\n]))\s*\**(Context|Problem|Rule|Applies to|Source|Reference)\**:\**\s*")


class Refused(Exception):
    pass


def rules_dir(ctx):
    return os.path.join(ctx, "project", "review-rules")


def lessons_path(ctx):
    return os.path.join(ctx, "project", "lessons.md")


def log_path(ctx):
    return os.path.join(ctx, "project", "rules-log.jsonl")


def removed_path(ctx):
    return os.path.join(ctx, "project", "removed.md")


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def today():
    return datetime.date.today().isoformat()


@contextlib.contextmanager
def locked(ctx):
    """Holds the project's knowledge lock (rules and lessons files) while the block runs."""
    path = os.path.join(ctx, "project", ".knowledge.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def write_atomic(path, text):
    """Writes text to path through a temp file and a rename, so readers never see half a file."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def read(path):
    """The file's text, or "" when it doesn't exist."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def events(ctx):
    """Every event in the rules log, oldest first."""
    return [json.loads(ln) for ln in read(log_path(ctx)).splitlines() if ln.strip()]


def log(ctx, **e):
    """Appends an event, stamped with the time, to the rules log and returns it."""
    e = {"at": now(), **e}
    with open(log_path(ctx), "a", encoding="utf-8") as f:
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return e


def topics(ctx):
    """The rule topic files (README.md left out), sorted; [] without a review-rules folder."""
    d = rules_dir(ctx)
    if not os.path.isdir(d):
        return []
    return sorted(n for n in os.listdir(d) if n.endswith(".md") and n != "README.md")


def files(ctx):
    """[(prefix, label, path)]: each topic file of the rules, then the lessons."""
    out = [("RR", t, os.path.join(rules_dir(ctx), t)) for t in topics(ctx)]
    if os.path.isfile(lessons_path(ctx)):
        out.append(("LS", "lessons.md", lessons_path(ctx)))
    return out


def sections(text):
    """[(start, end, id, title, body)] per `## ` section, and the lines."""
    lines = text.splitlines(keepends=True)
    starts = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
    out = []
    for n, i in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        m = HEAD.match(lines[i].rstrip("\n"))
        out.append((i, end, m.group(1), m.group(2), "".join(lines[i + 1:end])))
    return out, lines


def counts(prefix, body):
    """Whether a section is a rule or lesson: every lesson counts, a review rule only with a Trigger line."""
    return prefix == "LS" or "**Trigger:**" in body


def entries(ctx):
    """[{id, title, topic, body}] of every rule and lesson; id is None for one not given an id yet."""
    found = []
    for prefix, label, path in files(ctx):
        secs, _ = sections(read(path))
        found += [{"id": s[2], "title": s[3], "topic": label, "body": s[4]} for s in secs if counts(prefix, s[4])]
    return found


def taken(ctx):
    """Every id used anywhere: in the rule and lesson files, removed.md and the log."""
    return set(ID.findall("".join(read(p) for _, _, p in files(ctx)) + read(removed_path(ctx)) + read(log_path(ctx))))


def new_id(prefix, used):
    """A fresh random id with the prefix (never all digits), added to used."""
    while True:
        eid = f"{prefix}-{secrets.token_hex(2)}"
        if eid not in used and not eid[3:].isdigit():
            used.add(eid)
            return eid


def give_ids(ctx):
    """Gives an id to each rule and lesson without one, logging it as known; returns a line per id given."""
    given, used = [], taken(ctx)
    for prefix, label, path in files(ctx):
        secs, lines = sections(read(path))
        changed = False
        for start, _end, eid, title, body in secs:
            if eid or not counts(prefix, body):
                continue
            eid = new_id(prefix, used)
            lines[start] = f"## {eid}: {title}\n"
            log(ctx, type="known", rule=eid, topic=label, title=title)
            given.append(f"{eid} {label}: {title}")
            changed = True
        if changed:
            write_atomic(path, "".join(lines))
    return given


def find(ctx, eid):
    """(path, label, start, end, title, lines) of the entry with that id; refuses an unknown id."""
    for _prefix, label, path in files(ctx):
        secs, lines = sections(read(path))
        for start, end, sid, title, _body in secs:
            if sid == eid:
                return path, label, start, end, title, lines
    raise Refused(f"{eid}: no such rule or lesson in {os.path.join(ctx, 'project')}")


def checked_text(text, prefix, where):
    """The entry text stripped, its `## ` lines made `### ` so they stay inside the entry; refuses a rule or lesson
    that lacks its required bold lines."""
    text = re.sub(r"^## ", "### ", text.strip(), flags=re.M)
    missing = [k for k in NEEDS[prefix] if k not in text]
    if missing:
        raise Refused(f"{where}: {'a rule' if prefix == 'RR' else 'a lesson'} needs {', '.join(missing)} lines")
    return text


def add(ctx, topic, title, text, why, source):
    """Appends a new rule to a topic file (or a lesson to lessons.md) on trial, logs it and returns its id.
    Refuses an unknown topic or a text missing its required lines."""
    prefix = "LS" if topic == "lessons.md" else "RR"
    if prefix == "RR" and topic not in topics(ctx):
        raise Refused(f"{topic}: not a topic in {rules_dir(ctx)} (add new topics to its README.md router by hand)")
    text = checked_text(text, prefix, title)
    with locked(ctx):
        path = lessons_path(ctx) if prefix == "LS" else os.path.join(rules_dir(ctx), topic)
        eid = new_id(prefix, taken(ctx))
        tail = (f"- **Added**: {today()}, on trial: {why}\n- **Reference**: {source}\n" if prefix == "LS"
                else f"- **Added:** {today()}, on trial: {why} ({source})\n")
        old = read(path) or ("# Lessons\n" if prefix == "LS" else "")
        write_atomic(path, old.rstrip("\n") + f"\n\n## {eid}: {title}\n\n{text}\n{tail}")
        log(ctx, type="added", rule=eid, topic=topic, title=title, why=why, source=source)
    return eid


def support(ctx, eid, source):
    """Logs that a run proposed this lesson again."""
    log(ctx, type="support", rule=eid, source=source)


def rewrite(ctx, eid, text, why, source):
    """Replaces the entry's text under the same id and heading, with a Rewritten line; its miss count starts again."""
    text = checked_text(text, eid[:2], eid)
    with locked(ctx):
        path, _label, start, end, title, lines = find(ctx, eid)
        lines[start:end] = [f"## {eid}: {title}\n", "\n", text + "\n", f"- **Rewritten**: {today()}: {why} ({source})\n", "\n"]
        write_atomic(path, "".join(lines).rstrip("\n") + "\n")
        log(ctx, type="rewritten", rule=eid, why=why, source=source)


def remove(ctx, eid, why):
    """Moves the entry to removed.md with the date and why, logs it, and returns a line saying so."""
    with locked(ctx):
        path, label, start, end, title, lines = find(ctx, eid)
        body = "".join(lines[start + 1:end]).strip()
        old = read(removed_path(ctx)) or ("# Removed review rules and lessons\n\nTaken out by the data. Move one back by hand "
                                          "(and `h0-rules.py rewrite` it later) to try it again.\n")
        write_atomic(removed_path(ctx), old.rstrip("\n") + f"\n\n## {eid}: {title}\n\nRemoved {today()} from {label}: {why}\n\n{body}\n")
        del lines[start:end]
        write_atomic(path, "".join(lines).rstrip("\n") + "\n")
        log(ctx, type="removed", rule=eid, topic=label, title=title, why=why)
    return f"{eid} removed ({title}): {why}"


def used_days(ctx):
    """{LS-xxxx: last day a stage listed it in result.json lessons_used}."""
    last = {}
    for root in ("work", os.path.join("archive", "work")):
        for path in glob.glob(os.path.join(ctx, root, "*", "tasks", "**", "runs", "*", "result.json"), recursive=True):
            try:
                with open(path, encoding="utf-8") as f:
                    used = json.load(f).get("lessons_used") or []
            except (OSError, ValueError, AttributeError):
                continue
            day = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
            for u in used if isinstance(used, list) else []:
                m = re.match(r"LS-[0-9a-f]{4,}", str(u).strip())
                if m:
                    last[m.group(0)] = max(last.get(m.group(0), day), day)
    return last


def stats(ctx):
    """{id: counts from the log (checked, kept, dismissed, misses, support), trial, last fired and used, flag}.
    flag: noisy, missed, stale trial, never fired, unused or ""."""
    st = {e["id"]: {**e, "checked": 0, "kept": 0, "noise": 0, "misses": 0, "misses_since": 0, "support": 0, "since": None,
                    "trial_from": None, "trial": False, "last_fired": None, "last_used": None} for e in entries(ctx) if e["id"]}
    evs = events(ctx)
    tracked = min((e["at"][:10] for e in evs), default=datetime.date.today().isoformat())
    for e in evs:
        s = st.get(e.get("rule"))
        if not s:
            continue
        kind = e["type"]
        if kind in ("known", "added"):
            s["since"] = s["trial_from"] = e["at"][:10]
            s["trial"] = kind == "added"
        elif kind == "checked":
            s["checked"] += 1
        elif kind == "fired":
            s["last_fired"] = e["at"][:10]
            if e.get("bucket") == "dismissed":
                s["noise"] += 1
            elif e.get("bucket") in KEPT:
                s["kept"] += 1
        elif kind == "miss":
            s["misses"] += 1
            s["misses_since"] += 1
        elif kind == "rewritten":
            s["misses_since"] = 0
        elif kind == "support":
            s["support"] += 1
            s["trial_from"] = e["at"][:10]
    used = used_days(ctx)
    quiet = (datetime.date.today() - datetime.timedelta(days=QUIET_DAYS)).isoformat()
    stale = (datetime.date.today() - datetime.timedelta(days=TRIAL_DAYS)).isoformat()
    for eid, s in st.items():
        s.pop("body", None)
        trial_from = s.pop("trial_from")
        s["last_used"] = used.get(eid)
        s["trial"] = s["trial"] and s["kept"] < 2 and not s["last_used"]
        s["fired"] = s["kept"] + s["noise"]
        if eid.startswith("RR"):
            quiet_one = "never fired" if s["fired"] == 0 and s["checked"] >= QUIET_CHECKS else ""
        else:
            quiet_one = "unused" if not s["fired"] and (s["last_used"] or "") < quiet and (s["since"] or tracked) < quiet else ""
            if s["trial"] and not s["fired"] and (trial_from or today()) < stale:
                quiet_one = "stale trial"
        s["flag"] = ("noisy" if s["noise"] >= NOISE_MIN and s["noise"] > s["kept"]
                     else "missed" if s["misses_since"] >= MISSES_MAX else quiet_one)
    return st


def verdict(ctx):
    """Removes every entry flagged noisy, missed or stale trial; returns a line per removal."""
    done = []
    for eid, s in stats(ctx).items():
        if s["flag"] == "noisy":
            done.append(remove(ctx, eid, f"noisy: {s['noise']} of its rows dismissed in triage, {s['kept']} kept"))
        elif s["flag"] == "missed":
            done.append(remove(ctx, eid, f"missed {s['misses_since']} times what it should have caught"))
        elif s["flag"] == "stale trial":
            done.append(remove(ctx, eid, f"on trial since {s['since']}, no stage used it in {TRIAL_DAYS} days"))
    return done


def record(ctx, out):
    """Logs a review's rules.json (once per out dir) and runs the verdict; returns what changed.
    Refuses an out dir without rules.json; unknown ids are listed, not logged."""
    path = os.path.join(out, "rules.json")
    if not os.path.isfile(path):
        raise Refused(f"{path}: no rules.json")
    src = os.path.abspath(out)
    if any(e.get("source") == src and e["type"] in ("checked", "fired") for e in events(ctx)):
        return [f"{out}: already recorded"]
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    known = {e["id"] for e in entries(ctx)}
    ids = data.get("checked", []) + [x.get("rule") for x in data.get("rows", [])]
    unknown = sorted({r for r in ids if r and r not in known})
    for eid in sorted(set(data.get("checked", [])) & known):
        log(ctx, type="checked", rule=eid, source=src)
    for row in data.get("rows", []):
        if row.get("rule") in known:
            log(ctx, type="fired", rule=row["rule"], row=row.get("row"), bucket=row.get("bucket"), source=src)
    return verdict(ctx) + (["unknown ids, not recorded: " + ", ".join(unknown)] if unknown else [])


def miss(ctx, eid, why, source):
    """Logs a miss for the entry and runs the verdict; refuses an unknown id.
    When nothing was removed, returns a line asking for a sharper rewrite."""
    find(ctx, eid)
    log(ctx, type="miss", rule=eid, why=why, source=source)
    return verdict(ctx) or [f"{eid}: first miss since its last change; rewrite it so it would have caught this"]


def report(ctx):
    """One table line per rule and lesson with its counts and flag, after a header line."""
    st = stats(ctx)
    out = ["id | file | since | trial | checked | kept | dismissed | misses | support | last fired | last used | flag | title"]
    for eid, s in sorted(st.items(), key=lambda kv: (kv[0][:2], kv[1]["topic"], kv[1]["since"] or "", kv[0])):
        out.append(f"{eid} | {s['topic']} | {s['since'] or '-'} | {'yes' if s['trial'] else ''} | {s['checked']} | {s['kept']} | "
                   f"{s['noise']} | {s['misses']} | {s['support']} | {s['last_fired'] or '-'} | {s['last_used'] or '-'} | "
                   f"{s['flag']} | {s['title']}")
    return out


def recent(ctx, days):
    """A line per rule or lesson added, rewritten or removed in the last days."""
    since = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec="seconds")
    out = []
    for e in events(ctx):
        if e["at"] < since:
            continue
        if e["type"] == "added":
            out.append(f"{e['at'][:10]} added {e['rule']} ({e['topic']}): {e['title']}. Why: {e['why']}")
        elif e["type"] == "rewritten":
            out.append(f"{e['at'][:10]} rewritten {e['rule']}: {e['why']}")
        elif e["type"] == "removed":
            out.append(f"{e['at'][:10]} removed {e['rule']} ({e['title']}): {e['why']}")
    return out or [f"no rule or lesson changes in {days} days"]


def lesson_title(title):
    """A lesson heading without its id and date, to compare lessons by what they say."""
    return re.sub(r"^\d{4}-\d{2}(?:-\d{2})?\s*[—–:-]*\s*", "", re.sub(r"^LS-[0-9a-f]{4,}:\s*", "", title or "")).strip()


def take_lesson(ctx, title, body, source, similar, ratio):
    """A lesson a run proposed, in on trial at once: (id, True) when added, (id, False) when it repeats
    one already there (`similar(a, b)` >= ratio), which then gets its weight as support."""
    best, best_r = None, 0.0
    for e in entries(ctx):
        if e["id"] and e["id"].startswith("LS"):
            r = similar(lesson_title(title), lesson_title(e["title"]))
            if r >= ratio and r > best_r:
                best, best_r = e["id"], r
    if best:
        support(ctx, best, source)
        verdict(ctx)
        return best, False
    lid = add(ctx, "lessons.md", title, shape_lesson((body or "").strip() or title), "proposed by a run", source)
    verdict(ctx)
    return lid, True


def shape_lesson(text):
    """Lesson text in the file's shape: `- **Context**: …` bullets, from a body that names its parts inline
    ("Context: … Problem: … Rule: …"); text with no parts becomes the Rule."""
    if "**Rule**" in text:
        return text
    parts = LABELS.split(text)
    if len(parts) < 3:
        return f"- **Rule**: {text}"
    lead = parts[0].strip()
    out = [f"- **{k}**: {v.strip()}" for k, v in zip(parts[1::2], parts[2::2], strict=False)]
    return "\n".join(([f"- **Context**: {lead}"] if lead else []) + out)


def text_file(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def add_ctx(s):
    """Gives a subcommand the context folder as --ctx or as its first positional (both optional: found from the
    current folder when absent)."""
    s.add_argument("ctx", nargs="?")
    s.add_argument("--ctx", dest="ctx_opt")


def main(argv=None):
    """The command line (see the module docstring); exits with the message when refused."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    add_ctx(sub.add_parser("ids"))
    s = sub.add_parser("add")
    add_ctx(s)
    for k in ("--topic", "--title", "--text-file", "--why", "--source"):
        s.add_argument(k, required=True)
    s = sub.add_parser("add-lesson")
    add_ctx(s)
    for k in ("--title", "--text-file", "--why", "--source"):
        s.add_argument(k, required=True)
    s = sub.add_parser("record")
    add_ctx(s)
    s.add_argument("out")
    s = sub.add_parser("miss")
    add_ctx(s)
    s.add_argument("rule")
    s.add_argument("--source", required=True)
    s.add_argument("--why", required=True)
    s = sub.add_parser("rewrite")
    add_ctx(s)
    s.add_argument("rule")
    for k in ("--text-file", "--why", "--source"):
        s.add_argument(k, required=True)
    s = sub.add_parser("remove")
    add_ctx(s)
    s.add_argument("rule")
    s.add_argument("--why", required=True)
    s = sub.add_parser("report")
    add_ctx(s)
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("recent")
    add_ctx(s)
    s.add_argument("--days", type=int, default=7)
    a = p.parse_args(argv)
    a.ctx = a.ctx_opt or a.ctx or h0_tbase.find_ctx()
    if not a.ctx or not os.path.isdir(a.ctx):
        print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
        return 2
    try:
        out = run(a)
    except Refused as e:
        sys.exit(str(e))
    if out:
        print("\n".join(out))
    return 0


def run(a):
    """Runs the parsed command and returns the lines to print."""
    ctx = os.path.abspath(a.ctx)
    if a.cmd == "ids":
        with locked(ctx):
            out = give_ids(ctx) or ["every rule and lesson has an id"]
    elif a.cmd in ("add", "add-lesson"):
        topic = "lessons.md" if a.cmd == "add-lesson" else a.topic
        eid = add(ctx, topic, a.title, text_file(a.text_file), a.why, a.source)
        out = [f"{eid} added to {topic}: {a.title}"]
    elif a.cmd == "record":
        out = record(ctx, a.out)
    elif a.cmd == "miss":
        out = miss(ctx, a.rule, a.why, a.source)
    elif a.cmd == "rewrite":
        rewrite(ctx, a.rule, text_file(a.text_file), a.why, a.source)
        out = [f"{a.rule} rewritten"]
    elif a.cmd == "remove":
        out = [remove(ctx, a.rule, a.why)]
    elif a.cmd == "report":
        out = [json.dumps(list(stats(ctx).values()), ensure_ascii=False, indent=1)] if a.json else report(ctx)
    else:
        out = recent(ctx, a.days)
    return out
