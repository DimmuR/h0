"""h0 session sweep: what h0 wrote to the user in live sessions on this machine.

Reads Claude Code transcripts (~/.claude/projects/*/*.jsonl) of sessions that ran an h0 skill,
since the last sweep. From the sessions the user ran (an /h0-* command) it gathers the lines
worth a look: h0's internal words or English inside a Polish text, bare ids, the user's
corrections and confusion; from those and unattended runs, tool failures.
Machine-local evidence for improving h0 itself; never an input a project's retro depends on.

  h0_sessions.py gather [--since YYYY-MM-DD] [--projects DIR] [--json] [--limit N]
  h0_sessions.py mark [--at ISO]
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

H0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.expanduser("~/.claude/projects")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "h0",
                     "sessions-last.json")
EXAMPLES = os.path.join(H0, "_h0_context", "machine", "user-writing-examples.md")

H0_SESSION = re.compile(r"<command-name>/h0-[a-z-]+|skills/h0-[a-z-]+/SKILL\.md")
POLISH = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")
INTERNAL = re.compile(r"\b(lane|slice\w*|stage\w*|items?|ledger|decider|mailbox|outbox|frontier|triage|"
                      r"provisional|worktree|blocks: ?(?:yes|no|provisional)|needs-user|run_dir|item_dir|task_dir)\b", re.I)
ENGLISH = re.compile(r"\b(the|and|of|is|are|with|for|when|this|that|which|will|should|you)\b", re.I)
BARE_ID = re.compile(r"\b(?:D|Q|AC|I|U|P|G)-\d+\b")
FRICTION = re.compile(r"nie rozumiem|co to (?:jest|znaczy)|dziwn|niejasn|\bczemu\b|dlaczego|weird|don't understand|"
                      r"what (?:is|does) |unclear|confus|no idea|\?\?|too technical|za technicz", re.I)


def last():
    """The last sweep's mark ({"at": ISO time}), or None when there is none."""
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def mark(at=None):
    """Records the time the sweep got to (now by default) and returns it."""
    at = at or datetime.datetime.now().isoformat(timespec="seconds")
    write_file(STATE, json.dumps({"at": at}))
    return at


def rated():
    """The lines the user already rated in the writing examples (their first table cell); none without the file."""
    try:
        with open(EXAMPLES, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return set()
    out = set()
    for ln in text.splitlines():
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) > 1:
            out.add(cells[0].strip("„”\" "))
    return out


def records(path):
    """Each JSON record of a transcript file; unparsable lines skipped."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            try:
                yield json.loads(ln)
            except ValueError:
                continue


def texts(content):
    """The text blocks of a message's content."""
    if isinstance(content, str):
        return [content]
    return [b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]


def human_text(rec):
    """What the user typed in a transcript record, tags removed; None for tool results, meta, side-chain
    and summary records."""
    if rec.get("type") != "user" or rec.get("isSidechain") or rec.get("isMeta") or rec.get("isCompactSummary"):
        return None
    c = rec.get("message", {}).get("content")
    if not isinstance(c, str) or c.startswith(("<", "This session is being continued")):
        return None
    return re.sub(r"<[a-z-]+>.*?</[a-z-]+>", "", c, flags=re.S).strip() or None


def prose_lines(text):
    """The prose lines of a text worth a look (25 to 300 characters), outside code fences, list marks
    and bold stripped."""
    fence = False
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("```"):
            fence = not fence
            continue
        if fence or not s or s.count("`") >= 4:
            continue
        s = re.sub(r"^(?:[-*>]|\d+\.)\s+", "", s)
        s = re.sub(r"\*\*|__", "", s).strip()
        if 25 <= len(s) <= 300:
            yield s


def flags(line, polish):
    """Why a line h0 wrote is worth a look: h0 words or English in a Polish text, ids with nothing after them."""
    out = []
    if polish:
        bare = re.sub(r"`[^`]*`", "", line)
        hits = sorted({m.group(0).lower() for m in INTERNAL.finditer(bare)})
        if hits:
            out.append("h0 word: " + ", ".join(hits))
        if len(ENGLISH.findall(bare)) >= 2:
            out.append("English in Polish")
    ids = BARE_ID.findall(re.sub(r"`[^`]*`", "", line))
    if ids and not re.search(r"\b(?:D|Q|AC|I|U|P|G)-\d+\b\s*[(:—–-]", line):
        out.append("bare id: " + ", ".join(sorted(set(ids))))
    return out


def project_of(rec, folder):
    """The project a record ran in: the last folder of its cwd, else the transcript's folder."""
    cwd = rec.get("cwd")
    return os.path.basename(cwd.rstrip("/")) if cwd else folder


def own_repo(rec):
    """Whether a record ran inside h0's own repo."""
    cwd = os.path.realpath(rec.get("cwd") or "")
    return cwd == H0 or cwd.startswith(H0 + os.sep)


def sweep(path, folder, seen_rated):
    """What one transcript holds for the sweep: skills run, lines h0 wrote, user corrections and tool errors;
    None when it ran no h0 skill or ran in h0's own repo."""
    with open(path, encoding="utf-8", errors="replace") as f:
        if not H0_SESSION.search(f.read()):
            return None
    first = next((r for r in records(path) if r.get("cwd")), {})
    if own_repo(first):
        return None
    sess = {"file": path, "project": folder, "skills": collections.Counter(), "lines": [], "friction": [],
            "tool_errors": collections.Counter(), "error_samples": {}, "start": None}
    names = {}
    prev = ""
    for rec in records(path):
        t = rec.get("timestamp")
        if t and not sess["start"]:
            sess["start"] = t
        if rec.get("cwd") and sess["project"] == folder:
            sess["project"] = project_of(rec, folder)
        msg = rec.get("message") or {}
        content = msg.get("content")
        if rec.get("type") == "user" and isinstance(content, str):
            for m in re.finditer(r"<command-name>/(h0-[a-z-]+)", content):
                sess["skills"][m.group(1)] += 1
        if rec.get("isSidechain"):
            continue
        if rec.get("type") == "assistant":
            for b in content or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    names[b.get("id")] = b.get("name")
            body = "\n".join(texts(content))
            if body.strip():
                prev = body
                lines = list(prose_lines(body))
                polish = sum(1 for s in lines if POLISH.search(s)) * 2 >= len(lines) > 0
                for s in lines:
                    if s.strip("„”\" ") in seen_rated:
                        continue
                    fl = flags(s, polish)
                    sess["lines"].append({"line": s, "flags": fl, "polish": polish, "at": t})
        elif rec.get("type") == "user":
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    tool = names.get(b.get("tool_use_id"), "?")
                    sess["tool_errors"][tool] += 1
                    txt = "\n".join(texts(b.get("content"))) if not isinstance(b.get("content"), str) else b["content"]
                    sess["error_samples"].setdefault(tool, (txt or "").strip().splitlines()[:1])
            said = human_text(rec)
            if said and FRICTION.search(said):
                before = [s for s in prose_lines(prev)][-2:]
                sess["friction"].append({"said": said[:400], "after": before, "at": t})
    return sess


def gather(since=None, projects=PROJECTS, limit=10):
    """The sweep over transcripts changed since `since` (default: the last mark): sessions, flagged lines,
    corrections and tool errors. Only sessions the user ran an h0 command in count for lines."""
    mk = last()
    since = since or (mk or {}).get("at")
    cut = None
    if since:
        cut = datetime.datetime.fromisoformat(since[:19] if "T" in since else since + "T00:00:00").timestamp()
    seen_rated = rated()
    sessions = []
    for path in sorted(glob.glob(os.path.join(projects, "*", "*.jsonl"))):
        if cut and os.path.getmtime(path) < cut:
            continue
        s = sweep(path, os.path.basename(os.path.dirname(path)), seen_rated)
        if s:
            sessions.append(s)
    flagged, plain = [], []
    for s in sessions:
        if not s["skills"]:
            continue
        for ln in s["lines"]:
            row = dict(ln, project=s["project"], file=s["file"])
            (flagged if ln["flags"] else plain).append(row)
    flagged.sort(key=lambda r: (-len(r["flags"]), r["at"] or ""))
    seen, pick = set(), []
    for r in flagged:
        if r["line"] not in seen:
            seen.add(r["line"])
            pick.append(r)
    errors = collections.Counter()
    samples = {}
    for s in sessions:
        errors.update(s["tool_errors"])
        for k, v in s["error_samples"].items():
            samples.setdefault(k, v)
    return {
        "since": since,
        "sessions": [{"file": s["file"], "project": s["project"], "start": s["start"],
                      "skills": dict(s["skills"]), "lines": len(s["lines"]),
                      "flagged": sum(1 for x in s["lines"] if x["flags"])} for s in sessions if s["skills"]],
        "unattended": dict(collections.Counter(s["project"] for s in sessions if not s["skills"])),
        "flagged": pick[:limit * 3],
        "flagged_total": len(pick),
        "lines_total": len(flagged) + len(plain),
        "friction": [dict(f, project=s["project"], file=s["file"]) for s in sessions for f in s["friction"]],
        "tool_errors": [{"tool": k, "count": n, "sample": samples.get(k)} for k, n in errors.most_common()],
    }


def text(g):
    """The gathered sweep as plain text for the terminal."""
    un = ", ".join(f"{k} {v}" for k, v in g["unattended"].items()) or "none"
    out = [(f"since: {g['since'] or 'all'} · sessions with you: {len(g['sessions'])} · lines h0 wrote you:"
           f" {g['lines_total']} · flagged: {g['flagged_total']} · unattended runs (tool errors only): {un}")]
    for s in g["sessions"]:
        sk = ", ".join(f"{k}×{v}" if v > 1 else k for k, v in s["skills"].items()) or "-"
        out.append(f"  {s['project']} {(s['start'] or '')[:16]} [{sk}] lines {s['lines']}, flagged {s['flagged']}")
    if g["flagged"]:
        out.append("flagged lines:")
        for r in g["flagged"]:
            out.append(f"  [{'; '.join(r['flags'])}] {r['line']}")
    if g["friction"]:
        out.append("user corrections / confusion:")
        for f in g["friction"]:
            out.append(f"  {f['project']}: \"{f['said'][:160]}\"" + (f" after: {f['after'][-1][:120]}" if f["after"] else ""))
    if g["tool_errors"]:
        out.append("tool errors: " + ", ".join(f"{e['tool']} {e['count']}" for e in g["tool_errors"]))
    return "\n".join(out)


def main(argv=None):
    """Runs gather or mark from the command line."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gather")
    g.add_argument("--since")
    g.add_argument("--projects", default=PROJECTS)
    g.add_argument("--json", action="store_true")
    g.add_argument("--limit", type=int, default=10)
    m = sub.add_parser("mark")
    m.add_argument("--at")
    a = p.parse_args(argv)
    if a.cmd == "mark":
        print(f"marked {mark(a.at)} in {STATE}")
        return 0
    if not os.path.isdir(a.projects):
        print(f"no session folder at {a.projects}: nothing to sweep on this machine")
        return 0
    res = gather(a.since, a.projects, a.limit)
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
