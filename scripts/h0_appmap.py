"""The project's app model: the app map (which screens there are and how a person gets to each)
and the behaviour spec (how each area of the app behaves now). Agents change both only through
this script, so rows stay in one shape, two tasks never overwrite each other and the gaps are
computed, not hand-written.

    python3 -I h0-appmap.py [--ctx <_h0_context>] <command> ...

Files: <ctx>/project/app-map.yaml (header, screens, extra gaps) and
<ctx>/project/behaviour/<area>.yaml (rules). Format: <H0>/templates/app-map.md.

    show [--task T] [--area A] [--full] [--out F]
                        the readable view (markdown): header, the screens table (a task's: the
                        rows it adds or touches), gaps; --full adds each screen's details
    get <screen>        one screen as YAML
    set <screen> --by <task|base> --json '{field: value, ...}'
                        adds or updates a screen: a new row by a task is `since: <task>`, an
                        existing one records the task in `touched_by`; `states` and
                        `state_notes` merge per key, other fields replace
    remove <screen> --by <task|base>
                        removes a row the task added (or any row, by base)
    header [--base SHA] [--start T] [--navigation T] [--layouts T] [--notes T] --by <task|refresh>
    gap add <text> --by <task|base> | gap remove <n>
                        a gap the rows can't show (computed gaps need no entry)
    merged <task>       its rows become base, its touches are cleared (h0-task gh merged runs it)
    drop <task>         an abandoned task: its rows go, its touches are cleared and the fields it
                        changed on other rows get back what they had (`undo` keeps those values
                        until the task is merged or dropped; h0-task drop runs it)
    rule add <area> --now TEXT --task T [--ac AC-n] [--was TEXT] [--replaces ID] [--title TEXT]
                        one behaviour rule as it is now, from a merged task's criteria; with
                        --replaces the old rule goes and its text becomes `was`
    rule remove <id> --task T --why W
    rules [--area A] [--out F]
                        the behaviour spec, readable
    areas               one line per area: rules and screens
    check               validates both files; exit 1 with what is wrong
"""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import sys
import tempfile

import h0_platform

yaml = h0_platform.yaml_or_exit()

STATES = ("empty", "loading", "error", "phone")
MARKS = {"ok": "✓", "na": "–", "unknown": "?", "broken": "✗", "partial": "~"}
FIELDS = ("name", "route", "purpose", "reached_by", "who", "states", "state_notes", "source", "since",
          "touched_by", "area", "deliberate", "notes")
URL_ONLY = "URL only"
SPLIT = ("states", "state_notes")


class Refused(Exception):
    pass


def map_path(ctx):
    return os.path.join(ctx, "project", "app-map.yaml")


def area_path(ctx, area):
    """The area's behaviour file; refuses a name that isn't lowercase words with dashes."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", area or ""):
        raise Refused(f"bad area {area!r}: lowercase words with dashes")
    return os.path.join(ctx, "project", "behaviour", f"{area}.yaml")


def today():
    return datetime.date.today().isoformat()


def load(path, default):
    """The YAML file's data, or default when the file is missing or empty."""
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or default
    except FileNotFoundError:
        return default


def save(path, data):
    """Writes data as YAML atomically: a temp file beside it, then a rename."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".appmap.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, width=110)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def locked(ctx):
    """Holds the project's app-map lock while the block runs."""
    os.makedirs(os.path.join(ctx, "project"), exist_ok=True)
    with open(os.path.join(ctx, "project", ".app-map.lock"), "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def empty_map():
    return {"project": "", "base": None, "updated": None, "start": None, "navigation": None, "layouts": None,
            "notes": None, "screens": {}, "gaps": []}


def read_map(ctx):
    """The app map, or an empty one when there is no file yet."""
    m = load(map_path(ctx), None)
    if m is None:
        return empty_map()
    m.setdefault("screens", {})
    m.setdefault("gaps", [])
    return m


def stamp(m, by):
    """Marks the map as updated today by `by`."""
    m["updated"] = f"{today()} by {by}"


def is_open_task(s):
    """Whether a task added or is changing the screen."""
    return s.get("since", "base") != "base" or bool(s.get("touched_by"))


def url_only(s):
    """Whether the screen can only be reached by typing its URL (no way in listed counts too)."""
    ways = s.get("reached_by") or []
    return not ways or all(w.strip().startswith(URL_ONLY) for w in ways)


def gaps(m):
    """Computed gaps first (no way in, broken states, unchecked states on a screen a task is
    changing, a screen two tasks change), then the hand-written ones."""
    out = []
    for sid, s in m["screens"].items():
        name = s.get("name") or sid
        if url_only(s) and not s.get("deliberate"):
            out.append(f"{name}: reachable only by typing its URL")
        notes = s.get("state_notes") or {}
        for k, v in (s.get("states") or {}).items():
            if v == "broken":
                out.append(f"{name}: {k} broken" + (f" ({notes[k]})" if notes.get(k) else ""))
            elif v == "unknown" and is_open_task(s):
                t = tasks_of(s)
                out.append(f"{name}: {k} not checked, and {', '.join(t)} {'is' if len(t) == 1 else 'are'} changing it")
        if len(tasks_of(s)) > 1:
            out.append(f"{name}: changed by {' and '.join(tasks_of(s))}")
    return out + [g["text"] + (f" (since {g['since']})" if g.get("since") and g["since"] != "base" else "")
                  for g in m["gaps"]]


def tasks_of(s):
    """The tasks that added or are changing the screen, the adding one first."""
    t = [s["since"]] if s.get("since", "base") != "base" else []
    return t + [x for x in s.get("touched_by") or [] if x not in t]


def states_line(s):
    """The screen's states as "empty ✓ · error ✗ (note)", or "–" when none are recorded."""
    notes = s.get("state_notes") or {}
    return " · ".join(f"{k} {MARKS.get(v, v)}" + (f" ({notes[k]})" if notes.get(k) else "")
                      for k, v in (s.get("states") or {}).items()) or "–"


def _cell(x):
    """A value as one markdown table cell: lists joined, pipes escaped, newlines flattened."""
    x = "; ".join(x) if isinstance(x, list) else str(x or "")
    return x.replace("|", "\\|").replace("\n", " ")


def render(m, task=None, area=None, full=False):
    """The app map as markdown: header, screens table and gaps, limited to a task's or an area's screens when given."""
    rows = {k: s for k, s in m["screens"].items()
            if (not task or task in tasks_of(s)) and (not area or s.get("area") == area)}
    out = [f"# App map: {m.get('project') or ''}".rstrip(), "",
           f"Base: {m.get('base') or '?'} · Updated: {m.get('updated') or '?'}"]
    for key, label in (("start", "Start screen"), ("navigation", "Navigation"), ("layouts", "Layouts"),
                       ("notes", "Notes")):
        if m.get(key):
            out.append(f"{label}: {' '.join(str(m[key]).split())}")
    out += ["", "| Screen | Route | Reached by | Who sees it | States | Since |", "| --- | --- | --- | --- | --- | --- |"]
    for sid, s in rows.items():
        ways = list(s.get("reached_by") or [])
        if url_only(s):
            ways = [f"URL only (deliberate: {s['deliberate']})" if s.get("deliberate") else "URL only ← flagged"]
        since = "; ".join([s.get("since", "base")] + [f"changed by {t}" for t in s.get("touched_by") or []])
        out.append("| " + " | ".join(_cell(x) for x in (f"{s.get('name') or sid} (`{sid}`)", s.get("route"), ways,
                                                          s.get("who"), states_line(s), since)) + " |")
    if not rows:
        out.append("| none | | | | | |")
    if full:
        out += ["", "## Screens"]
        for sid, s in rows.items():
            out += ["", f"### {s.get('name') or sid} (`{sid}`)"]
            for k in ("purpose", "source", "area", "notes"):
                if s.get(k):
                    out.append(f"- {k}: {_cell(s[k])}")
    g = gaps({**m, "screens": rows, "gaps": m["gaps"] if not (task or area) else
              [x for x in m["gaps"] if x.get("since") == task]})
    out += ["", "## Gaps", ""] + ([f"- {x}" for x in g] or ["none"])
    return "\n".join(out) + "\n"


def parse_fields(raw):
    """The --json fields for a screen, with reached_by and source made lists.
    Refuses non-JSON, a non-object, and unknown or script-owned fields (since, touched_by)."""
    try:
        f = json.loads(raw)
    except json.JSONDecodeError as e:
        raise Refused(f"--json is not JSON: {e}") from None
    if not isinstance(f, dict):
        raise Refused("--json must be an object")
    bad = [k for k in f if k not in FIELDS or k in ("since", "touched_by")]
    if bad:
        raise Refused(f"unknown or script-owned fields: {', '.join(bad)} (fields: {', '.join(FIELDS[:-4])}, area, "
                      "deliberate, notes)")
    for k in ("reached_by", "source"):
        if isinstance(f.get(k), str):
            f[k] = [f[k]]
    return f


def check_screen(sid, s):
    """What is wrong with one screen row: its id, missing name or route, unknown states, marks or fields."""
    errs = []
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", sid):
        errs.append(f"{sid}: id must be lowercase words with dashes")
    for k in ("name", "route"):
        if not s.get(k):
            errs.append(f"{sid}: {k} missing")
    for k, v in (s.get("states") or {}).items():
        if k not in STATES:
            errs.append(f"{sid}: unknown state {k!r} ({', '.join(STATES)})")
        if v not in MARKS:
            errs.append(f"{sid}: state {k} is {v!r}, not one of {', '.join(MARKS)}")
    for k in s.get("state_notes") or {}:
        if k not in STATES:
            errs.append(f"{sid}: note for unknown state {k!r}")
    for k in s:
        if k not in FIELDS:
            errs.append(f"{sid}: unknown field {k!r}")
    return errs


def _value(s, key):
    """The row's value at key ("route", or "states.error" for one state); (False, None) when unset."""
    k, _, sub = key.partition(".")
    holder = (s.get(k) or {}) if sub else s
    name = sub or k
    return (name in holder, holder.get(name))


def _put(s, key, entry):
    """Sets the row's key back to the undo entry's `was`, or removes it when the entry has none."""
    k, _, sub = key.partition(".")
    holder = s.setdefault(k, {}) if sub else s
    if "was" in entry:
        holder[sub or k] = entry["was"]
    else:
        holder.pop(sub or k, None)
    if sub and not holder:
        del s[k]


def remember(m, sid, s, by, fields):
    """Keeps in the map's `undo` what a task's set replaces on a row it didn't add, once per task and
    field, so a drop can put it back; a base set makes the field's current value the one to keep."""
    keys = [f"{k}.{sub}" if k in SPLIT else k for k, v in fields.items()
            for sub in ((v or {}) if k in SPLIT else [None])]
    undo = m.get("undo") or []
    if by == "base":
        undo = [u for u in undo if not (u["screen"] == sid and u["field"] in keys)]
    elif s.get("since") != by:
        for key in keys:
            if not any(u["task"] == by and u["screen"] == sid and u["field"] == key for u in undo):
                has, was = _value(s, key)
                undo.append({"task": by, "screen": sid, "field": key, **({"was": was} if has else {})})
    m["undo"] = undo


def settle_undo(m, task, merged):
    """Clears the task's undo entries. Dropped: each field it changed gets its earlier value back, or,
    when another task changed it later, that task's entry takes the earlier value. Merged: entries of
    other tasks that changed the field before it are cleared, the merged value is base now."""
    undo = m.get("undo") or []
    for u in [u for u in undo if u["task"] == task]:
        same = [x for x in undo if (x["screen"], x["field"]) == (u["screen"], u["field"])]
        later = same[same.index(u) + 1:]
        if merged:
            undo = [x for x in undo if x not in same[:same.index(u)]]
        elif later:
            later[0].pop("was", None)
            later[0].update({"was": u["was"]} if "was" in u else {})
        elif u["screen"] in m["screens"]:
            _put(m["screens"][u["screen"]], u["field"], u)
    m["undo"] = [x for x in undo if x["task"] != task]
    if not m["undo"]:
        del m["undo"]


def set_screen(ctx, sid, by, fields):
    """Adds or updates a screen for a task or base and returns the saved row; states and state_notes merge per key.
    A None value removes the field; refuses a row that fails check_screen."""
    with locked(ctx):
        m = read_map(ctx)
        s = m["screens"].get(sid)
        if s is None:
            s = {"since": by}
            m["screens"][sid] = s
        remember(m, sid, s, by, fields)
        if by != "base" and by != s.get("since") and by not in (s.get("touched_by") or []):
            s["touched_by"] = list(s.get("touched_by") or []) + [by]
        for k, v in fields.items():
            if k in SPLIT:
                s[k] = {**(s.get(k) or {}), **(v or {})}
            elif v is None:
                s.pop(k, None)
            else:
                s[k] = v
        errs = check_screen(sid, s)
        if errs:
            raise Refused("; ".join(errs))
        m["screens"][sid] = {k: s[k] for k in FIELDS if k in s}
        if not m["undo"]:
            del m["undo"]
        stamp(m, by)
        save(map_path(ctx), m)
    return m["screens"][sid]


def remove_screen(ctx, sid, by):
    """Removes a screen; a task may only remove a row it added, base any."""
    with locked(ctx):
        m = read_map(ctx)
        s = m["screens"].get(sid)
        if s is None:
            raise Refused(f"no screen {sid}")
        if by != "base" and s.get("since") != by:
            raise Refused(f"{sid} was not added by {by} (since {s.get('since')}); only base removes it")
        del m["screens"][sid]
        m["undo"] = [u for u in m.get("undo") or [] if u["screen"] != sid]
        if not m["undo"]:
            del m["undo"]
        stamp(m, by)
        save(map_path(ctx), m)


def settle(ctx, task, merged):
    """merged: the task's rows become base; dropped: they go and the fields it changed on other rows
    get their earlier values back (settle_undo). Its touches are cleared either way."""
    if not os.path.exists(map_path(ctx)):
        return []
    with locked(ctx):
        m = read_map(ctx)
        changed = sorted({u["screen"] for u in m.get("undo") or [] if u["task"] == task})
        settle_undo(m, task, merged)
        for sid in list(m["screens"]):
            s = m["screens"][sid]
            if s.get("since") == task:
                changed.append(sid)
                if merged:
                    s["since"] = "base"
                else:
                    del m["screens"][sid]
                    continue
            if task in (s.get("touched_by") or []):
                changed.append(sid)
                s["touched_by"] = [t for t in s["touched_by"] if t != task]
                if not s["touched_by"]:
                    del s["touched_by"]
        m["gaps"] = [g for g in m["gaps"] if merged or g.get("since") != task]
        for g in m["gaps"]:
            if g.get("since") == task:
                g["since"] = "base"
        if changed:
            stamp(m, f"{'merged' if merged else 'dropped'} {task}")
            save(map_path(ctx), m)
        return sorted(set(changed))


def read_area(ctx, area):
    """The area's behaviour rules, or an empty area when it has no file yet."""
    return load(area_path(ctx, area), {"area": area, "title": area, "rules": []})


def add_rule(ctx, area, now, task, ac=None, was=None, replaces=None, title=None):
    """Adds a behaviour rule from a task (replacing an older one when asked) and returns it.
    Refuses an empty --now or an unknown rule to replace."""
    if not now.strip():
        raise Refused("--now is empty")
    with locked(ctx):
        a = read_area(ctx, area)
        a.setdefault("rules", [])
        if title:
            a["title"] = title
        if replaces:
            old = next((r for r in a["rules"] if r["id"] == replaces), None)
            if old is None:
                raise Refused(f"no rule {replaces} in {area}")
            was = was or old["now"]
            a["rules"].remove(old)
        n = max([int(r["id"].rsplit("-", 1)[1]) for r in a["rules"]] + [a.get("last", 0)]) + 1
        a["last"] = n
        rule = {"id": f"{area}-{n}", "now": now.strip()}
        if was:
            rule["was"] = was.strip()
        rule["since"] = f"{task} ({today()})"
        if ac:
            rule["ac"] = f"{task}/{ac}"
        a["rules"].append(rule)
        save(area_path(ctx, area), {"area": area, "title": a.get("title") or area, "last": n, "rules": a["rules"]})
    return rule


def remove_rule(ctx, rid, task, why):
    """Removes a behaviour rule and returns a line with what it said; refuses an unknown id."""
    area = rid.rsplit("-", 1)[0]
    with locked(ctx):
        a = read_area(ctx, area)
        old = next((r for r in a.get("rules") or [] if r["id"] == rid), None)
        if old is None:
            raise Refused(f"no rule {rid}")
        a["rules"].remove(old)
        save(area_path(ctx, area), a)
    return f"removed {rid} ({task}: {why}); it said: {old['now']}"


def areas(ctx):
    """The areas with a behaviour file, then any other area a screen names."""
    d = os.path.join(ctx, "project", "behaviour")
    names = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".yaml")) if os.path.isdir(d) else []
    m = read_map(ctx)
    for s in m["screens"].values():
        if s.get("area") and s["area"] not in names:
            names.append(s["area"])
    return names


def render_rules(ctx, area=None):
    """The behaviour spec as markdown: per area its screens and rules."""
    out = ["# How the app behaves now", ""]
    for name in [area] if area else areas(ctx):
        a = read_area(ctx, name)
        screens = [s.get("name") or k for k, s in read_map(ctx)["screens"].items() if s.get("area") == name]
        out += [f"## {a.get('title') or name} (`{name}`)", ""]
        if screens:
            out += [f"Screens: {', '.join(screens)}", ""]
        for r in a.get("rules") or []:
            out.append(f"- **{r['id']}** {r['now']}" + (f" (was: {r['was']})" if r.get("was") else "")
                       + f" · since {r['since']}" + (f" · {r['ac']}" if r.get("ac") else ""))
        if not a.get("rules"):
            out.append("- no rules yet")
        out.append("")
    return "\n".join(out)


def check(ctx):
    """What is wrong in the app map and the behaviour files; [] when all is well."""
    errs = []
    m = read_map(ctx)
    for sid, s in m["screens"].items():
        errs += check_screen(sid, s)
    for name in areas(ctx):
        try:
            a = read_area(ctx, name)
        except Refused as e:
            errs.append(str(e))
            continue
        ids = [r.get("id") for r in a.get("rules") or []]
        if len(ids) != len(set(ids)):
            errs.append(f"{name}: duplicate rule ids")
        errs += [f"{name}: rule without `now`" for r in a.get("rules") or [] if not r.get("now")]
    return errs


def write_out(text, out):
    """Writes the text to out (printing the path), or to stdout when there is no out."""
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(out)
    else:
        sys.stdout.write(text)


def main(argv=None):
    """The command line (see the module docstring); exit 1 when check finds problems, 2 when refused."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ctx")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("show")
    p.add_argument("--task")
    p.add_argument("--area")
    p.add_argument("--full", action="store_true")
    p.add_argument("--out")
    sub.add_parser("get").add_argument("screen")
    p = sub.add_parser("set")
    p.add_argument("screen")
    p.add_argument("--by", required=True)
    p.add_argument("--json", required=True)
    p = sub.add_parser("remove")
    p.add_argument("screen")
    p.add_argument("--by", required=True)
    p = sub.add_parser("header")
    for k in ("base", "start", "navigation", "layouts", "notes", "project"):
        p.add_argument(f"--{k}")
    p.add_argument("--by", required=True)
    p = sub.add_parser("gap")
    p.add_argument("action", choices=("add", "remove"))
    p.add_argument("text")
    p.add_argument("--by", default="base")
    sub.add_parser("merged").add_argument("task")
    sub.add_parser("drop").add_argument("task")
    p = sub.add_parser("rule")
    p.add_argument("action", choices=("add", "remove"))
    p.add_argument("target", help="area for add, rule id for remove")
    p.add_argument("--now")
    p.add_argument("--task", required=True)
    p.add_argument("--ac")
    p.add_argument("--was")
    p.add_argument("--replaces")
    p.add_argument("--title")
    p.add_argument("--why")
    p = sub.add_parser("rules")
    p.add_argument("--area")
    p.add_argument("--out")
    sub.add_parser("areas")
    sub.add_parser("check")
    a = ap.parse_args(argv)
    ctx = a.ctx
    if not ctx:
        import h0_tbase
        ctx = h0_tbase.find_ctx()
    try:
        if a.cmd == "show":
            write_out(render(read_map(ctx), a.task, a.area, a.full), a.out)
        elif a.cmd == "get":
            s = read_map(ctx)["screens"].get(a.screen)
            if s is None:
                raise Refused(f"no screen {a.screen}")
            sys.stdout.write(yaml.safe_dump({a.screen: s}, allow_unicode=True, sort_keys=False))
        elif a.cmd == "set":
            set_screen(ctx, a.screen, a.by, parse_fields(a.json))
            print(f"set {a.screen}")
        elif a.cmd == "remove":
            remove_screen(ctx, a.screen, a.by)
            print(f"removed {a.screen}")
        elif a.cmd == "header":
            with locked(ctx):
                m = read_map(ctx)
                for k in ("base", "start", "navigation", "layouts", "notes", "project"):
                    if getattr(a, k) is not None:
                        m[k] = getattr(a, k) or None
                stamp(m, a.by)
                save(map_path(ctx), m)
            print("header set")
        elif a.cmd == "gap":
            with locked(ctx):
                m = read_map(ctx)
                if a.action == "add":
                    m["gaps"].append({"text": a.text, "since": a.by})
                else:
                    i = int(a.text) - 1
                    if not 0 <= i < len(m["gaps"]):
                        raise Refused(f"no hand-written gap {a.text} (1..{len(m['gaps'])})")
                    m["gaps"].pop(i)
                stamp(m, a.by)
                save(map_path(ctx), m)
            print(f"gap {a.action}ed")
        elif a.cmd in ("merged", "drop"):
            rows = settle(ctx, a.task, a.cmd == "merged")
            print(f"{a.cmd} {a.task}: " + (", ".join(rows) if rows else "no app map rows"))
        elif a.cmd == "rule":
            if a.action == "add":
                r = add_rule(ctx, a.target, a.now or "", a.task, a.ac, a.was, a.replaces, a.title)
                print(f"added {r['id']}")
            else:
                if not a.why:
                    raise Refused("rule remove needs --why")
                print(remove_rule(ctx, a.target, a.task, a.why))
        elif a.cmd == "rules":
            write_out(render_rules(ctx, a.area), a.out)
        elif a.cmd == "areas":
            for name in areas(ctx):
                n = len(read_area(ctx, name).get("rules") or [])
                s = sum(1 for x in read_map(ctx)["screens"].values() if x.get("area") == name)
                print(f"{name}: {n} rules, {s} screens")
        elif a.cmd == "check":
            errs = check(ctx)
            for e in errs:
                print(e)
            if errs:
                return 1
            print("ok")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    return 0
