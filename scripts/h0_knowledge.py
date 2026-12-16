"""Project knowledge that may have gone stale: candidates for the retro, never edits.

    python3 -I h0_knowledge.py stale <_h0_context> [--json]
    python3 -I h0_knowledge.py unused <_h0_context> [--days 60]
    python3 -I h0_knowledge.py checked <_h0_context>

Reads the markdown under <ctx>/project (lessons, glossary, patterns, review rules, worries) and
lists entries that
- name a repository file that no longer exists on the profile's default_base (`path`, `path:line`,
  a bare file name found nowhere),
- name a class (`CamelCase`, `Class.member`) that no longer appears in the code there,
- link to a file under _h0_context that is gone,
- say nearly the same as another entry of the same file (duplicate).
Each candidate is a lead for the user to decide (fix, drop, keep); nothing is changed here.

unused: lessons no stage applied for `days` days. Stages list the lessons that changed what they
did in result.json `lessons_used` (their LS-xxxx ids; older runs wrote titles); a lesson counts from its `Added` line or the date in
its heading; nothing is reported until stages have recorded use for `days` days.

checked: records the digest of the project notes after the retro read them for contradictions;
`contradictions_due` says whether they changed since (a model reads them; a script can't).
"""
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SKIP_FILES = {"profile.md", "app-map.yaml"}
PATH = re.compile(r"^(?:[\w.@-]+/)*[\w.@-]+\.(?:py|js|ts|vue|scss|json|ya?ml|md|html|sh|cjs|mjs|toml|ini|txt|po)$")
NAME = re.compile(r"^([A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+)(?:\.(\w+))?(?:\(\))?$")
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
TICK = re.compile(r"`([^`\n]+)`")
WORD = re.compile(r"[a-z][a-z0-9_]{3,}")
DUP = 0.5


def git(main, *args):
    """A git command's stdout in the main checkout, or None when it fails."""
    r = subprocess.run(["git", "-C", main, *args], capture_output=True, text=True, check=False)
    return r.stdout if r.returncode == 0 else None


def entries(path):
    """[(title, text)]: a file split at `##`/`###` headings and glossary `**Term**` lines."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    out, title, buf = [], os.path.basename(path), []
    for line in lines:
        m = re.match(r"^#{2,3} (.+)", line) or re.match(r"^\*\*([^*]+)\*\*", line)
        if m:
            if buf:
                out.append((title, "\n".join(buf)))
            title, buf = m.group(1).strip(), [line]
        else:
            buf.append(line)
    if buf:
        out.append((title, "\n".join(buf)))
    return out


def sources(ctx):
    """Yields the project's markdown notes under <ctx>/project, profile and app map aside."""
    root = os.path.join(ctx, "project")
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ("boundaries", "scripts", "map")]
        for f in sorted(files):
            if f.endswith(".md") and f not in SKIP_FILES:
                yield os.path.join(d, f)


def refs(text):
    """(file paths, class and member names) an entry names in backticks."""
    paths, names = set(), set()
    for tok in TICK.findall(text):
        tok = tok.strip()
        if "://" in tok or any(c in tok for c in "<>*{} $"):
            continue
        p = re.sub(r"^\./", "", re.sub(r":\d+(?:-\d+)?$", "", tok))
        if PATH.match(p):
            paths.add(p)
        m = NAME.match(tok)
        if m:
            names.add(m.group(1))
            if m.group(2) and not m.group(2)[0].isupper() and len(m.group(2)) > 3:
                names.add(m.group(2))
    return paths, names


def words(text):
    """The set of lowercase words of four or more characters, for telling near-duplicate entries."""
    return set(WORD.findall(text.lower()))


def known_here(ctx):
    """Basenames and relative paths of files under _h0_context and the h0 checkout: notes name them too."""
    names, rels = set(), set()
    for root in (ctx, os.path.dirname(HERE)):
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", "runs", "worktrees", "bench")]
            for f in files:
                names.add(f)
                rels.add(os.path.relpath(os.path.join(d, f), root))
    return names, rels


def stale(ctx, base=None):
    """([candidate], problem or None): note entries naming a file or class gone at `base`, linking to a missing
    file, or nearly repeating another entry of the same file; lessons first."""
    main = os.path.dirname(os.path.abspath(ctx))
    here_names, here_rels = known_here(ctx)
    base = base or "HEAD"
    listing = git(main, "ls-tree", "-r", "--name-only", base)
    if listing is None:
        return [], f"no file list at {base}"
    files = listing.splitlines()
    names_of = {os.path.basename(f) for f in files}
    found = []
    per_file, all_names = [], set()
    for src in sources(ctx):
        rel = os.path.relpath(src, ctx)
        ents = entries(src)
        per_file.append((src, rel, ents))
        for _, text in ents:
            all_names |= refs(text)[1]
    present = set()
    if all_names:
        r = subprocess.run(["git", "-C", main, "grep", "-o", "-h", "-w", "-I", "-F", *sum((["-e", n] for n in sorted(all_names)), []), base],
                           capture_output=True, text=True, check=False)
        present = {line.split(":", 2)[-1] for line in r.stdout.splitlines()} if r.returncode in (0, 1) else None
    for src, rel, ents in per_file:
        for title, text in ents:
            paths, names = refs(text)
            for p in sorted(paths):
                if "/" in p:
                    ok = any(f == p or f.endswith("/" + p) for f in files) \
                        or any(r == p or r.endswith("/" + p) for r in here_rels)
                else:
                    ok = p in names_of or p in here_names
                local = os.path.normpath(os.path.join(os.path.dirname(src), p))
                inctx = os.path.join(ctx, p.split("_h0_context/", 1)[1]) if "_h0_context/" in p else None
                if not ok and not os.path.exists(local) and not (inctx and os.path.exists(inctx)):
                    found.append({"file": rel, "entry": title, "kind": "missing file", "what": p})
            for n in sorted(names - present) if present is not None else []:
                found.append({"file": rel, "entry": title, "kind": "missing name", "what": n})
            for link in LINK.findall(text):
                if "://" in link or link.startswith("mailto:"):
                    continue
                if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(src), link))):
                    found.append({"file": rel, "entry": title, "kind": "broken link", "what": link})
        ws = [(t, words(x)) for t, x in ents]
        for i, (ta, a) in enumerate(ws):
            for tb, b in ws[i + 1:]:
                if len(a) >= 15 and len(b) >= 15 and len(a & b) / len(a | b) >= DUP:
                    found.append({"file": rel, "entry": ta, "kind": "duplicate", "what": tb})
    kinds = ["missing file", "broken link", "missing name", "duplicate"]
    found.sort(key=lambda c: (not c["file"].endswith("lessons.md"), kinds.index(c["kind"])))
    return found, None


def lessons(ctx):
    """[(title, added date or None)] from <ctx>/project/lessons.md `## ` headings."""
    path = os.path.join(ctx, "project", "lessons.md")
    if not os.path.isfile(path):
        return []
    out = []
    for title, body in entries(path):
        if not body.startswith("## "):
            continue
        m = re.search(r"\*\*Added\*\*:?\s*(\d{4}-\d{2}-\d{2})", body) or re.match(r"(\d{4}-\d{2}-\d{2})", title)
        out.append((title, m and m.group(1)))
    return out


def norm(title):
    """A lesson title without its LS id and date prefix, casefolded with whitespace collapsed."""
    t = re.sub(r"^LS-[0-9a-f]{4,}:\s*", "", title)
    return " ".join(re.sub(r"^\d{4}-\d{2}(?:-\d{2})?\s*[—–:-]*\s*", "", t).casefold().split())


def usage(ctx):
    """(first day a stage recorded lessons_used or None, {normalized title: last day used})."""
    first, last = None, {}
    for root in ("work", os.path.join("archive", "work")):
        for path in glob.glob(os.path.join(ctx, root, "*", "tasks", "**", "runs", "*", "result.json"), recursive=True):
            try:
                with open(path, encoding="utf-8") as f:
                    used = json.load(f).get("lessons_used")
            except (OSError, ValueError, AttributeError):
                continue
            if used is None:
                continue
            day = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
            first = min(first or day, day)
            for t in used if isinstance(used, list) else []:
                k = norm(str(t))
                last[k] = max(last.get(k, day), day)
    return first, last


def unused(ctx, now=None, days=60):
    """[{lesson, added, last_used}] for lessons neither used nor added in the last `days` days; [] until stages
    have recorded use for that long."""
    today = (now or datetime.date.today())
    cut = (today - datetime.timedelta(days=days)).isoformat()
    first, last = usage(ctx)
    if not first or first > cut:
        return []
    def used(t):
        m = re.match(r"LS-[0-9a-f]{4,}", t)
        return max(last.get(norm(t)) or "", last.get(m.group(0).casefold()) or "" if m else "") or None
    return [{"lesson": t, "added": a, "last_used": used(t)} for t, a in lessons(ctx)
            if (used(t) or "") < cut and (a or "") <= cut]


def digest(ctx):
    """A hash of the project notes' paths and contents, to tell whether they changed."""
    h = hashlib.sha256()
    for src in sorted(sources(ctx)):
        h.update(os.path.relpath(src, ctx).encode())
        with open(src, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def check_path(ctx):
    """Where the digest of the last contradictions read is recorded."""
    return os.path.join(ctx, "retro", "knowledge-check.json")


def contradictions_due(ctx):
    """Whether the notes changed since the retro last read them for contradictions (always, when never read
    and notes exist)."""
    try:
        with open(check_path(ctx), encoding="utf-8") as f:
            return json.load(f).get("digest") != digest(ctx)
    except (OSError, ValueError):
        return any(True for _ in sources(ctx))


def mark_checked(ctx, now=None):
    """Records the notes' current digest and time as read for contradictions (written atomically)."""
    os.makedirs(os.path.dirname(check_path(ctx)), exist_ok=True)
    tmp = check_path(ctx) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"digest": digest(ctx), "at": now or datetime.datetime.now().isoformat(timespec="seconds")}, f)
    os.replace(tmp, check_path(ctx))


def text(found, problem=None):
    """The stale candidates, or the problem that stopped the check, as plain text lines."""
    if problem:
        return f"knowledge check: {problem}\n"
    if not found:
        return "knowledge: nothing stale found\n"
    out = [f"knowledge: {len(found)} candidates"]
    out += [f"  {c['file']} \"{c['entry'][:60]}\": {c['kind']} {c['what']}" for c in found]
    return "\n".join(out) + "\n"


def default_base(ctx):
    """The profile's default_base, or None when the profile can't be read."""
    try:
        import h0_resources
        return h0_resources.load_profile(ctx)[0].get("default_base")
    except Exception:
        return None


def main(argv):
    """Runs stale, unused or checked and prints the result; 2 with usage for anything else."""
    if len(argv) < 2 or argv[0] not in ("stale", "unused", "checked"):
        print(__doc__, file=sys.stderr)
        return 2
    ctx = argv[1]
    if argv[0] == "checked":
        mark_checked(ctx)
        print("project notes read for contradictions: recorded")
        return 0
    if argv[0] == "unused":
        days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 60
        rows = unused(ctx, days=days)
        print("\n".join(f"{r['lesson']}: last used {r['last_used'] or 'never'}" for r in rows)
              or f"no lesson unused for {days} days (or use not recorded that long yet)")
        return 0
    found, problem = stale(ctx, default_base(ctx))
    if "--json" in argv:
        print(json.dumps({"candidates": found, "problem": problem}, indent=1, ensure_ascii=False))
    else:
        print(text(found, problem), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
