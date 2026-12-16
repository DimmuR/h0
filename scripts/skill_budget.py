"""Skill text budget: what each h0 skill makes a session read, how often each file is really read,
and which lines are candidates for a cut. No model; candidates only, never edits.

    python3 -I skill_budget.py [--days 30] [--json] [--transcripts <dir>]

- loaded: per skill, the characters a session reads before working: SKILL.md, the templates its
  `h0:load` block names, and the references it says to read "now".
- reads: how many sessions read each skill file and template (Read tool calls in Claude Code
  transcripts under ~/.claude/projects modified in the last --days days, any project; a session's
  subagents count with it, and reads through a bench pin h0-bench-<sha> count too); a reference no
  session read is a candidate to fold away or drop.
- incident lines: lines that cite one PR (`#1234`) or one date: a rule born of one case, worth
  checking whether it still changes anything.
- dead flags: a `--flag` given to an h0 script in skill text that no h0 script defines.
- sections: the largest sections of what skills load at start: where an eval pays most.
The cut itself is decided by an eval (with vs without the rule), not by these numbers.
"""
import datetime
import glob
import json
import os
import re
import sys
from itertools import pairwise

H0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOAD = re.compile(r"<!-- h0:load ([^>]*?) -->")
READ_NOW = re.compile(r"Read `((?:\$H0/)?[\w./-]+\.md)` now")
INCIDENT = re.compile(r"(?<![\w/])#\d{4}\b|\b20\d\d-\d\d-\d\d\b")
FLAG = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]{2,})\b")
H0_CALL = re.compile(r"(h0[-_][\w-]+\.(?:py|sh)|\$Q\b|\$TASK\b|\$MB\b|bench(?:_replay)?\.py|skill_budget\.py)")
PIN_FILE = re.compile(r"/h0-bench-[0-9a-f]{7,40}/((?:skills|templates)/.+)$")
SECTION = re.compile(r"^(#{2,3}|\*\*[^*\n]{3,60}\.\*\*)", re.M)


def skills():
    """Every h0 skill's SKILL.md path, sorted."""
    return sorted(glob.glob(os.path.join(H0, "skills", "*", "SKILL.md")))


def size(path):
    """A file's length in characters; 0 when it cannot be read."""
    try:
        with open(path, encoding="utf-8") as f:
            return len(f.read())
    except OSError:
        return 0


def loaded(skill_md):
    """(files, total characters) a session reads for a skill before working: SKILL.md, the templates its
    `h0:load` block names and the references it says to read now."""
    with open(skill_md, encoding="utf-8") as f:
        text = f.read()
    base = os.path.dirname(skill_md)
    files = [skill_md]
    m = LOAD.search(text)
    if m:
        files += [os.path.join(H0, "templates", f"{n}.md") for n in m.group(1).split()]
    for ref in READ_NOW.findall(text):
        path = os.path.join(H0, ref[4:]) if ref.startswith("$H0/") else os.path.join(base, ref)
        if path not in files and os.path.isfile(path):
            files.append(path)
    return files, sum(size(p) for p in files)


def h0_file(path):
    """The h0-relative path of a file a session read, or None."""
    real = os.path.realpath(os.path.expanduser(path))
    if real.startswith(H0 + os.sep):
        rel = os.path.relpath(real, H0)
        return rel if rel.startswith(("skills/", "templates/")) else None
    m = PIN_FILE.search(path)
    if m:
        return m.group(1)
    m = re.search(r"/\.claude/skills/(h0-[\w-]+)/(.+)$", path)
    return f"skills/{m.group(1)}/{m.group(2)}" if m else None


def transcripts(root, days):
    """Transcript files under root changed in the last days days."""
    cut = datetime.datetime.now().timestamp() - days * 86400
    for path in glob.glob(os.path.join(root, "*", "**", "*.jsonl"), recursive=True):
        if os.path.getmtime(path) >= cut:
            yield path


def session_of(root, path):
    """(project folder, session id) of a transcript; a subagent's transcript belongs to its parent session."""
    parts = os.path.relpath(path, root).split(os.sep)
    return parts[0], parts[1].removesuffix(".jsonl")


def reads(root, days):
    """({h0 file: sessions that read it}, sessions scanned); a session's subagents count with it."""
    by_session = {}
    for path in transcripts(root, days):
        got = by_session.setdefault(session_of(root, path), set())
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"Read"' not in line:
                    continue
                try:
                    msg = json.loads(line).get("message") or {}
                except ValueError:
                    continue
                for c in msg.get("content") if isinstance(msg.get("content"), list) else []:
                    if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Read":
                        rel = h0_file(str((c.get("input") or {}).get("file_path") or ""))
                        if rel:
                            got.add(rel)
    seen = {}
    for got in by_session.values():
        for rel in got:
            seen[rel] = seen.get(rel, 0) + 1
    return seen, len(by_session)


def text_files():
    """Every skill, reference and template markdown file of h0, sorted."""
    return sorted(glob.glob(os.path.join(H0, "skills", "*", "SKILL.md"))
                  + glob.glob(os.path.join(H0, "skills", "*", "references", "*.md"))
                  + glob.glob(os.path.join(H0, "templates", "*.md")))


def strip_preamble(text):
    """The text with its `h0:load` block blanked out, line numbers kept."""
    return re.sub(r"<!-- h0:load .*?<!-- /h0:load -->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def incident_lines():
    """Lines of skill text that cite one PR or one date: {file, line, text}."""
    out = []
    for path in text_files():
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(strip_preamble(f.read()).splitlines(), 1):
                if INCIDENT.search(line):
                    out.append({"file": os.path.relpath(path, H0), "line": n, "text": line.strip()[:140]})
    return out


def dead_flags():
    """`--flag`s given to an h0 script in skill text that no h0 script defines: {file, line, flag}."""
    code = ""
    for p in glob.glob(os.path.join(H0, "scripts", "*.py")) + glob.glob(os.path.join(H0, "scripts", "*.sh")):
        with open(p, encoding="utf-8", errors="replace") as f:
            code += f.read()
    out = []
    for path in text_files():
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(strip_preamble(f.read()).splitlines(), 1):
                m = H0_CALL.search(line)
                for flag in FLAG.findall(line[m.start():] if m else ""):
                    if f'"{flag}"' not in code and f"'{flag}'" not in code and f"{flag})" not in code \
                            and f"{flag}=" not in code and f"{flag} " not in code:
                        out.append({"file": os.path.relpath(path, H0), "line": n, "flag": flag})
    return out


def sections(paths):
    """Sections of the given files, largest first: {file, section, chars}."""
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            text = strip_preamble(f.read())
        starts = [m.start() for m in SECTION.finditer(text)] + [len(text)]
        for a, b in pairwise(starts):
            title = text[a:b].splitlines()[0].strip("#* ").strip()[:70]
            out.append({"file": os.path.relpath(path, H0), "section": title, "chars": b - a})
    return sorted(out, key=lambda x: -x["chars"])


def report(days=30, root=None):
    """The whole budget as data: what each skill loads, reads per file, unread and least read references,
    largest sections, incident lines and dead flags."""
    root = root or os.path.expanduser("~/.claude/projects")
    seen, sessions = reads(root, days)
    rows = []
    for s in skills():
        files, total = loaded(s)
        rows.append({"skill": os.path.basename(os.path.dirname(s)), "skill_md": size(s), "loaded": total,
                     "files": [os.path.relpath(p, H0) for p in files]})
    rows.sort(key=lambda r: -r["loaded"])
    always = {f for r in rows for f in r["files"]}
    refs = [os.path.relpath(p, H0) for p in glob.glob(os.path.join(H0, "skills", "*", "references", "*.md"))]
    unread = sorted((r for r in refs if r not in always and not seen.get(r)), key=lambda r: -size(os.path.join(H0, r)))
    return {"days": days, "sessions": sessions, "skills": rows,
            "reads": dict(sorted(seen.items(), key=lambda x: -x[1])),
            "unread": [{"file": r, "chars": size(os.path.join(H0, r))} for r in unread],
            "least_read": sorted(({"file": r, "sessions": seen.get(r, 0), "chars": size(os.path.join(H0, r))}
                                  for r in refs if r not in always), key=lambda x: (x["sessions"], -x["chars"]))[:10],
            "sections": sections(sorted({os.path.join(H0, f) for f in always}))[:15],
            "incidents": incident_lines(), "dead_flags": dead_flags()}


def text(r):
    """The budget report as plain text."""
    out = [f"loaded at start (chars), {r['sessions']} sessions read in the last {r['days']} days:"]
    out += [f"  {x['skill']:<20} {x['loaded']:>7}  (SKILL.md {x['skill_md']}, {len(x['files'])} files)" for x in r["skills"]]
    out.append(f"references no session read ({len(r['unread'])}):")
    out += [f"  {u['file']} ({u['chars']} chars)" for u in r["unread"]] or ["  none"]
    out.append("least read references (sessions, chars):")
    out += [f"  {x['file']}: {x['sessions']} sessions, {x['chars']} chars" for x in r["least_read"]]
    out.append("largest sections loaded at start:")
    out += [f"  {x['chars']:>6}  {x['file']}: {x['section']}" for x in r["sections"]]
    out.append(f"lines citing one PR or date ({len(r['incidents'])}):")
    out += [f"  {i['file']}:{i['line']}  {i['text']}" for i in r["incidents"][:40]]
    if len(r["incidents"]) > 40:
        out.append(f"  … {len(r['incidents']) - 40} more (--json)")
    out.append(f"flags no script defines ({len(r['dead_flags'])}):")
    out += [f"  {d['file']}:{d['line']}  {d['flag']}" for d in r["dead_flags"]] or ["  none"]
    return "\n".join(out) + "\n"


def main(argv):
    """Prints the report as text, or as JSON with --json."""
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 30
    root = argv[argv.index("--transcripts") + 1] if "--transcripts" in argv else None
    r = report(days, root)
    print(json.dumps(r, indent=1, ensure_ascii=False) if "--json" in argv else text(r), end="" if "--json" not in argv else "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
