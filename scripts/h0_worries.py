"""h0 worry profile: what can go wrong in a project, from its own history (templates/worries.md).

    python3 -I h0_worries.py build [<_h0_context>] [--repo DIR] [--base REF] [--today YYYY-MM-DD]
                                   [--out FILE | --write] [--json]
                    the proposed worries.md from the project's signals: labelled maintainer
                    comments (bench/reviews/cases/*/case.json), fix and revert commits of the last
                    year (--repo, default the context's checkout; --base, default the profile's
                    default_base, else HEAD), the user's bug notes (work/**/notes.jsonl, bugs=N),
                    lessons.md, risk lines in roadmaps, ADRs and task.md files, and traced production
                    bugs (bench/bugs/traced.json: each bug with the PR that caused it, and the
                    project's bug classes, which become worries of their own). Recent signals
                    weigh more (half-life 180 days from --today). With fewer than 15 signals the
                    seed list (templates/worries.md) adds what the repository shows it has
                    (migrations, access code, outside calls, money fields). Entries of the current
                    worries.md marked `by: user` are kept as they are. Read-only unless --out or
                    --write (= --out <ctx>/project/worries.md); prints the proposal otherwise
    changes <old worries.md> <new worries.md>
                    what a refresh would change, one plain line each (new, dropped, undo, fix,
                    paths, words); nothing printed when nothing changes
    match [<_h0_context>] [--paths P,…] [--text T] [--json]
                    the worries a task touching those paths with that criteria text touches, each
                    with its undo and fix; the project's worries.md, else the seed list

A worry is touched by place when a path the task touches is under its `paths`, and by words
when its `words` appear in the task's criteria or in those paths. Matching rates nothing: the
plan's pre-mortem asks of each touched worry what users would see if it happened here and what
preventing it costs, and with the worry's undo and fix that gives prevent, watch or accept
(templates/worries.md).
Exit codes: 0 ok, 1 refused, 2 usage.
"""

import argparse
import collections
import datetime
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
SEED = os.path.join(H0, "templates", "worries.md")
SEED_MARK = "<!-- seed list"
HALF_LIFE = 180.0
WINDOW_DAYS = 365
THIN = 15
MAX_AREAS = 4
MAX_COMMIT_FILES = 40
KEEP_MIN = 1.5
SEV = {"S": 3.0, "m": 1.0}
KEYWORD_KINDS = ("question", "test")
HISTORY = ("review", "fix", "revert", "note", "bug")
BUG_SEV = {"high": 4.0, "medium": 3.0, "low": 2.0}
SKIP_KINDS = ("docs", "style")
FIX = re.compile(r"^(fix|hotfix|bugfix)\b|^revert\b|\bfix(es|ed)?\b|\bbug\b", re.I)
REVERT = re.compile(r"^revert\b", re.I)
H0_FIX = re.compile(r"(Round|Checkpoint) \d+ review fixes|Duplication sweep|Test audit trims|Restack on|"
                    r"Acceptance check fixes", re.I)
TESTS = re.compile(r"(^|/)(tests?|__tests__|spec|e2e[\w-]*)/|(^|/)test_[^/]*$|_test\.\w+$|\.(spec|test)\.\w+$")
NOISE = re.compile(r"(^|/)(changelog|locales?|i18n|__snapshots__|node_modules|vendor)/|"
                   r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|mix\.lock|"
                   r"Cargo\.lock|Gemfile\.lock|go\.sum)$|\.(po|pot|snap|svg|png|jpe?g|gif|ico|lock)$")
NOT_CODE = re.compile(r"(^|/)(docs?|examples?|fixtures?|\.github)/|\.(md|rst|txt|json|csv|tsv|html?|xml)$|"
                      r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$")
PRAISE = re.compile(r"(nice|great|thanks?|thank you|lgtm|looks good|awesome|cool|good catch|love)\b", re.I)
RISK_LINE = re.compile(r"\b(ryzyk\w*|risks?)\s*:\s*(\S.*)", re.I)
RISK_HEAD = re.compile(r"^#+ .*\b(ryzyk\w*|risks?)\b", re.I)
BACKTICK_PATH = re.compile(r"`([\w.@-]+(?:/[\w.*@-]+)+/?)(?::\d+)?`")
HEADING = re.compile(r"^## ([\w-]+): (.+?)\s*$")
FIELD = re.compile(r"^(\w+):\s*(.*)$")


class Refused(Exception):
    """A command that cannot run; its message is the reason shown to the user."""
    pass


def read(path):
    """A file's text; None when it cannot be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def write_atomic(path, text):
    from h0_roadmap_map import write_file
    return write_file(path, text)


def split_list(raw):
    """The items of a comma-separated field, backticks and blanks stripped."""
    return [x.strip().strip("`").strip() for x in raw.split(",") if x.strip().strip("`").strip()]


def parse(text, seed=False):
    """The entries of a worries file (or of the seed list after its marker), in file order."""
    text = text or ""
    if seed:
        text = text[text.find(SEED_MARK):] if SEED_MARK in text else ""
    out, cur, fence, in_evidence = [], None, False, False
    for line in text.splitlines():
        if line.startswith("```") or fence:
            fence = fence != line.startswith("```")
            if cur is not None:
                cur["lines"].append(line)
            continue
        m = HEADING.match(line)
        if m:
            cur = {"key": m.group(1), "title": m.group(2), "undo": "", "fix": "", "paths": [], "words": [],
                   "kinds": [], "seen": "", "by": "h0", "evidence": [], "detect": None, "for": [], "lines": [line]}
            out.append(cur)
            in_evidence = False
            continue
        if cur is None:
            continue
        if line.startswith("## ") or line.startswith("# "):
            cur = None
            continue
        cur["lines"].append(line)
        if in_evidence and line.startswith("- "):
            cur["evidence"].append(line[2:].strip())
            continue
        f = FIELD.match(line)
        if not f:
            continue
        key, val = f.group(1), f.group(2).strip()
        in_evidence = key == "evidence"
        if key in ("paths", "words", "kinds", "for"):
            cur[key] = split_list(val)
        elif key in ("undo", "fix"):
            cur[key] = val if re.match(r"(easy|hard)\b", val, re.I) else cur[key]
        elif key in ("seen", "by", "detect"):
            cur[key] = val
    return out


def load_seed():
    """The seed list's entries from templates/worries.md."""
    return parse(read(SEED), seed=True)


def load(ctx):
    """(worries, source): the project's worries.md, else h0's seed list; a missing undo or fix comes from the seed."""
    path = os.path.join(ctx, "project", "worries.md") if ctx else None
    text = read(path) if path else None
    if text is None:
        return load_seed(), SEED
    seeds = {w["key"]: w for w in load_seed()}
    out = parse(text)
    for w in out:
        for k in ("undo", "fix"):
            w[k] = w[k] or (seeds.get(w["key"]) or {}).get(k, "")
    return out, path


def word_rx(word):
    """A case-blind pattern for a worry word at a word start; words of three letters or fewer must end there too."""
    w = word.lower()
    tail = r"(?!\w)" if len(w) <= 3 else ""
    return re.compile(r"(?<!\w)" + re.escape(w) + tail, re.I)


def words_in(words, text):
    """The words that appear in the text."""
    return [w for w in words if word_rx(w).search(text or "")]


def found_words(words, text):
    """The words of `text` that `words` match, as written there (lower case), first seen first."""
    out = []
    for w in words:
        m = re.search(word_rx(w).pattern + r"\w*", text or "", re.I)
        if m and m.group(0).lower() not in out:
            out.append(m.group(0).lower())
    return out


def static_prefix(pattern):
    """The folders of a glob before its first wildcard."""
    parts = []
    for p in pattern.split("/"):
        if any(c in p for c in "*?["):
            break
        parts.append(p)
    return "/".join(parts)


def under(path, pattern):
    """True when the path falls under the glob, or is a folder at least two levels deep that holds the glob's
    fixed part."""
    path = path.removeprefix("./").rstrip("/")
    if fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path + "/x", pattern):
        return True
    if pattern.startswith("**/") and (fnmatch.fnmatch(path, pattern[3:]) or fnmatch.fnmatch(path + "/x", pattern[3:])):
        return True
    pre = static_prefix(pattern)
    return path.count("/") >= 2 and pre.startswith(path + "/")


def match(worries, paths=(), text=""):
    """{worries: [{key, title, undo, fix, place, words}], why} for a task touching `paths` with criteria `text`."""
    paths = sorted({p for p in paths if p})
    hay = (text or "") + "\n" + "\n".join(paths)
    hit = []
    for w in worries:
        place = [p for p in paths if any(under(p, g) for g in w["paths"])]
        said = found_words(w["words"], hay)
        if place or said:
            hit.append({"key": w["key"], "title": w["title"], "undo": w["undo"], "fix": w["fix"],
                        "place": place[:3], "words": said[:4]})
    hit.sort(key=lambda h: (-bool(h["words"]), -bool(h["place"]), h["key"]))
    return {"worries": hit, "why": why_line(hit)}


def why_line(hit):
    """One plain line naming the first three touched worries and what touched each."""
    if not hit:
        return "touches no worry"
    parts = []
    for h in hit[:3]:
        bits = []
        if h["words"]:
            bits.append("says " + ", ".join(h["words"][:3]))
        if h["place"]:
            bits.append("in " + ", ".join(h["place"][:2]))
        parts.append(f"{h['key']} ({'; '.join(bits)})")
    more = f" and {len(hit) - 3} more" if len(hit) > 3 else ""
    return "touches " + ", ".join(parts) + more


def load_profile(ctx):
    """The profile's yaml blocks merged into one dict; empty when there is none or it does not parse."""
    text = read(os.path.join(ctx, "project", "profile.md")) or ""
    conf = {}
    try:
        import yaml
        for block in re.findall(r"```ya?ml\n(.*?)```", text, re.S):
            conf.update(yaml.safe_load(block) or {})
    except Exception:
        return {}
    return conf if isinstance(conf, dict) else {}


def pget(conf, *keys):
    """The value at a key path in nested dicts, or None."""
    v = conf
    for k in keys:
        v = v.get(k) if isinstance(v, dict) else None
    return v


def as_list(v):
    """A string or list setting as a list of strings."""
    if isinstance(v, str):
        return [v]
    return [x for x in v or [] if isinstance(x, str)]


def parse_day(s):
    """The date at the start of a value; None when it holds none."""
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def recency(day, today):
    """A signal's weight factor: halves every HALF_LIFE days; 1 for a signal without a date."""
    if not day:
        return 1.0
    age = max((today - day).days, 0)
    return 0.5 ** (age / HALF_LIFE)


def classify(themes, text, least=1):
    """The theme whose words the text uses most (distinct words, at least `least`), ties in seed-list order, or None."""
    best, best_n = None, least - 1
    for t in themes:
        n = len(words_in(t["words"], text))
        if n > best_n:
            best, best_n = t, n
    return best


def first_sentence(text, limit=160):
    """The first sentence that says something (not thanks or praise), cut to `limit`."""
    t = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    t = re.sub(r"^\s*#+\s+", "", t, flags=re.M)
    t = re.sub(r"[`*>]", "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = " ".join(t.split())
    parts = [x for x in re.split(r"(?<=[.?!])\s+", t) if x]
    said = [x for x in parts if len(x) >= 20 and not PRAISE.match(x)]
    t = said[0] if said else t
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def git(repo, *args):
    """Stdout of a git command run in repo; None when it fails."""
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=False)
    return r.stdout if r.returncode == 0 else None


def useful(path):
    """True for a path that is not a lock file, translation, snapshot, vendored or media file."""
    return bool(path) and not NOISE.search(path)


def signal(kind, theme, weight, day, text, source, paths=()):
    """One signal for a theme; test and noise paths dropped."""
    return {"kind": kind, "theme": theme, "weight": weight, "day": day, "text": text, "source": source,
            "paths": [p for p in paths if useful(p) and not TESTS.search(p)]}


def bench_signals(ctx, themes):
    """Signals from labelled maintainer review comments in the bench cases, each matched to a theme by its
    label or its words; docs and style comments skipped."""
    by_kind = {k: t for t in themes for k in t["kinds"]}
    fallback = next((t for t in themes if "bug" in t["kinds"]), None)
    out = []
    for path in sorted(glob.glob(os.path.join(ctx, "bench", "reviews", "cases", "*", "case.json"))):
        try:
            case = json.loads(read(path) or "")
        except json.JSONDecodeError:
            continue
        for c in case.get("comments") or []:
            label = c.get("label") or {}
            kind = label.get("kind")
            body = c.get("body") or ""
            if kind in SKIP_KINDS:
                continue
            if kind in by_kind and kind != "bug":
                theme = by_kind[kind]
            else:
                theme = classify(themes, body + " " + (label.get("gist") or ""))
                if theme is None and kind == "bug":
                    theme = fallback
            if theme is None or (kind in KEYWORD_KINDS and theme is fallback):
                continue
            weight = SEV.get(label.get("sev"), 1.0) if label else 1.0
            day = parse_day(c.get("created_at"))
            where = f"{c['path']}:{c['line']}" if c.get("path") and c.get("line") else c.get("path") or ""
            src = ", ".join(x for x in (f"review #{case.get('pr')}", c.get("reviewer"), str(day or ""), where) if x)
            out.append(signal("review", theme["key"], weight, day, first_sentence(body), src, [c.get("path") or ""]))
    return out


def commit_signals(repo, base, today, themes):
    """Signals from the fix and revert commits of the last year on base; h0's own review-fix commits and
    commits touching too many files skipped."""
    fallback = next((t for t in themes if "bug" in t["kinds"]), None)
    since = (today - datetime.timedelta(days=WINDOW_DAYS)).isoformat()
    log = git(repo, "log", f"--since={since}", f"--until={today.isoformat()}T23:59:59", "--no-merges", "--name-only",
              "--format=%x00%H%x1f%aI%x1f%s%x1f%b%x1e", base)
    out = []
    for block in (log or "").split("\x00")[1:]:
        head, _, files = block.partition("\x1e")
        sha, date, subject, body = (head.split("\x1f") + ["", "", "", ""])[:4]
        if not FIX.search(subject) or H0_FIX.search(subject):
            continue
        names = [f for f in files.split("\n") if f.strip()]
        if len(names) > MAX_COMMIT_FILES:
            continue
        theme = classify(themes, subject + " " + body[:500]) or fallback
        if theme is None:
            continue
        revert = bool(REVERT.search(subject))
        day = parse_day(date)
        out.append(signal("revert" if revert else "fix", theme["key"], 2.0 if revert else 1.0, day,
                          first_sentence(subject), f"commit {sha[:7]}, {day}", names))
    return out


def task_areas(d):
    """The areas a task folder's task.json names; empty when it has none."""
    try:
        task = json.loads(read(os.path.join(d, "task.json")) or "")
    except json.JSONDecodeError:
        return []
    return [a for a in task.get("areas") or [] if isinstance(a, str)]


def note_signals(ctx, themes):
    """Signals from the user's bug notes (notes.jsonl lines with bugs > 0), weighed by the bug count."""
    fallback = next((t for t in themes if "bug" in t["kinds"]), None)
    out = []
    for path in sorted(glob.glob(os.path.join(ctx, "work", "**", "notes.jsonl"), recursive=True)):
        if f"{os.sep}runs{os.sep}" in path:
            continue
        d = os.path.dirname(path)
        for line in (read(path) or "").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            bugs = rec.get("bugs")
            if not isinstance(bugs, (int, float)) or bugs <= 0:
                continue
            text = rec.get("text") or ""
            theme = classify(themes, text) or fallback
            if theme is None:
                continue
            day = parse_day(rec.get("at"))
            out.append(signal("note", theme["key"], 3.0 * min(bugs, 3), day, first_sentence(text) or f"{bugs:g} bugs",
                              f"bug note, {os.path.basename(d)}, {day}", task_areas(d)))
    return out


def load_traced(ctx):
    """The project's traced production bugs and bug classes (bench/bugs/traced.json), or empty."""
    try:
        data = json.loads(read(os.path.join(ctx, "bench", "bugs", "traced.json")) or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def class_themes(traced):
    """The project's bug classes as themes in the seed format: worries of their own beside the seed list, fed by
    traced bugs only (review comments and fix commits keep to the seed themes)."""
    out = []
    for c in traced.get("classes") or []:
        if not (c.get("key") and c.get("title")):
            continue
        out.append({"key": c["key"], "title": c["title"], "undo": c.get("undo") or "", "fix": c.get("fix") or "",
                    "paths": list(c.get("paths") or []), "words": list(c.get("words") or []), "kinds": [],
                    "seen": "", "by": "h0", "evidence": [], "detect": None})
    return out


def bug_signals(traced, themes):
    """One signal per traced production bug: its class when the project has it, else the seed theme its words fit."""
    keys = {t["key"]: t for t in themes}
    fallback = next((t for t in themes if "bug" in t["kinds"]), None)
    out = []
    for b in traced.get("bugs") or []:
        text = b.get("what") or ""
        theme = keys.get(b.get("class")) or classify(themes, text + " " + (b.get("why") or "")) or fallback
        if theme is None:
            continue
        day = parse_day(b.get("day"))
        src = ", ".join(x for x in ("production bug", b.get("introduced_by") and f"from {b['introduced_by']}",
                                    b.get("fixed_by") and f"fixed in {b['fixed_by']}", str(day or "")) if x)
        out.append(signal("bug", theme["key"], BUG_SEV.get(b.get("severity"), 2.0), day, first_sentence(text), src,
                          b.get("paths") or []))
    return out


def lesson_signals(ctx, themes):
    """Signals from the project's lessons.md, one per lesson whose words fit a theme."""
    text = read(os.path.join(ctx, "project", "lessons.md")) or ""
    out = []
    for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        title, body = m.group(1).strip(), m.group(2)
        problem = re.search(r"\*\*Problem\*\*:?(.*?)(?=^- \*\*|\Z)", body, re.M | re.S)
        theme = classify(themes, title + "\n" + (problem.group(1) if problem else body), least=2)
        if theme is None:
            continue
        dm = re.search(r"\d{4}-\d{2}(-\d{2})?", title)
        day = parse_day(dm.group(0) + ("" if dm.group(1) else "-15")) if dm else None
        out.append(signal("lesson", theme["key"], 2.0, day, first_sentence(title), "lessons.md",
                          BACKTICK_PATH.findall(body)))
    return out


def risk_files(ctx):
    """The roadmap, feature, task.md and ADR files of the context that can hold risk lines."""
    pats = ("work/*/roadmap.md", "work/*/feature.md", "work/*/tasks/*/task.md", "adr/*.md")
    return sorted({p for pat in pats for p in glob.glob(os.path.join(ctx, pat))})


def risk_lines(text):
    """The risk statements of a file: what follows `Risk:` / `Ryzyko:`, and the bullets under a risk heading."""
    out, under_head = [], False
    for line in (text or "").splitlines():
        if line.startswith("#"):
            under_head = bool(RISK_HEAD.match(line))
            continue
        m = RISK_LINE.search(line)
        if m:
            out.append(m.group(2))
        elif under_head and line.lstrip().startswith(("- ", "* ")):
            out.append(line.strip()[2:])
    return out


def risk_signals(ctx, themes):
    """Signals from the risk lines of roadmaps, features, tasks and ADRs."""
    out = []
    for path in risk_files(ctx):
        rel = os.path.relpath(path, ctx)
        for line in risk_lines(read(path)):
            theme = classify(themes, line)
            if theme is None:
                continue
            out.append(signal("risk", theme["key"], 2.0, None, first_sentence(line.strip(" -#|*")), f"risk line, {rel}"))
    return out


def tracked(repo, base):
    """The files tracked at base (the checkout's files when there is no base), sorted."""
    names = git(repo, "ls-tree", "-r", "--name-only", base) if base else None
    if names is None:
        names = git(repo, "ls-files")
    return sorted(n for n in (names or "").splitlines() if n)


def area_fn(files, signal_paths):
    """An Areas function over the repo's code files; over the signals' paths when the repo gives none."""
    from repo_map import Areas
    pool = [f for f in files if useful(f) and not TESTS.search(f)]
    if pool:
        return Areas(pool, depth=2, max_files=max(15, len(pool) // 60))
    return Areas(sorted(set(signal_paths)), depth=2, max_files=20)


def in_repo(path, files, dirs):
    """True when the path is a tracked file or folder, or when the tracked files are unknown."""
    p = path.rstrip("/")
    return not files or p in files or p in dirs


def detect(repo, base, files, seeds, conf, contents=True):
    """{theme key: (globs that exist in the repo, evidence line or None, files that showed it)} for the seed themes
    the repository shows; `contents` also greps tracked files for each theme's `detect` pattern."""
    extra = {"migrations": as_list(pget(conf, "paths", "migrations")),
             "screens": as_list(pget(conf, "paths", "frontend")),
             "access": as_list(pget(conf, "guards", "hot_paths"))}
    code = [f for f in files if useful(f) and not TESTS.search(f) and not NOT_CODE.search(f)]
    known = set(code)
    out = {}
    for t in seeds:
        globs = sorted({g for g in t["paths"] + extra.get(t["key"], []) if any(under(f, g) for f in code)})
        found, shown = None, []
        if globs:
            inside = [f for f in code if any(under(f, g) for g in globs)]
            first = next((f for f in inside if not os.path.basename(f).startswith(".")), inside[0])
            found = f"detected: {first}"
        elif t["detect"] and repo and base:
            rx = re.compile(t["detect"])
            hit = next((f for f in code if rx.search(f)), None)
            if hit is None and contents:
                grep = git(repo, "grep", "-c", "-I", "-P", t["detect"], base, "--") or ""
                counts = [(int(n.rsplit(":", 1)[1]), n.split(":", 1)[1].rsplit(":", 1)[0]) for n in grep.splitlines()
                          if n.count(":") >= 2 and n.rsplit(":", 1)[1].isdigit()]
                ranked = sorted((-c, f) for c, f in counts if f in known)
                hit = ranked[0][1] if ranked else None
                shown = [f for _, f in ranked[:3]]
            if hit:
                found = f"detected: {hit}"
                shown = shown or [hit]
        out[t["key"]] = (globs, found, shown)
    return out


def pick_evidence(sigs):
    """Up to two quoted evidence lines: the strongest signal and the strongest of another kind."""
    ranked = sorted(sigs, key=lambda s: (-s["score"], -(s["day"] or datetime.date.min).toordinal(), s["source"]))
    if not ranked:
        return []
    first = ranked[0]
    other = next((s for s in ranked[1:] if s["kind"] != first["kind"]), None) or (ranked[1] if len(ranked) > 1 else None)
    return [f"\"{s['text']}\" ({s['source']})" for s in (first, other) if s]


def seen_line(sigs, today):
    """How often a worry was seen, by signal kind, in words."""
    c = collections.Counter(s["kind"] for s in sigs)
    recent = sum(1 for s in sigs if s["kind"] == "review" and s["day"] and (today - s["day"]).days <= 90)
    names = (("bug", "traced production bug", "traced production bugs"),
             ("review", "review comment", "review comments"), ("fix", "fix commit", "fix commits"),
             ("revert", "revert", "reverts"), ("note", "bug note", "bug notes"), ("lesson", "lesson", "lessons"),
             ("risk", "risk line", "risk lines"))
    parts = []
    for k, one, many in names:
        if c[k]:
            part = f"{c[k]} {one if c[k] == 1 else many}"
            if k == "review" and recent:
                part += f" ({recent} in the last 90 days)"
            parts.append(part)
    return ", ".join(parts)


def build(ctx, repo=None, base=None, today=None):
    """(entries, meta): the proposed worries for the project, deterministic for the same inputs and --today."""
    today = today or datetime.date.today()
    seeds = load_seed()
    if not seeds:
        raise Refused(f"no seed list in {SEED}")
    conf = load_profile(ctx)
    repo = repo or os.path.dirname(os.path.abspath(ctx))
    if not os.path.isdir(os.path.join(repo, ".git")) and git(repo, "rev-parse", "--git-dir") is None:
        repo = None
    if repo:
        for ref in (base, pget(conf, "default_base"), "HEAD"):
            if ref and git(repo, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}"):
                base = ref
                break
        else:
            base = None
    ships = set(as_list(pget(conf, "ships"))) or {"app"}
    traced = load_traced(ctx)
    classes = [t for t in class_themes(traced) if t["key"] not in {s["key"] for s in seeds}]
    sigs = bench_signals(ctx, seeds) + note_signals(ctx, seeds) + lesson_signals(ctx, seeds) + risk_signals(ctx, seeds)
    if repo and base:
        sigs += commit_signals(repo, base, today, seeds)
    seeds = seeds + classes
    sigs += bug_signals(traced, seeds)
    for s in sigs:
        s["score"] = s["weight"] * recency(s["day"], today)
    files = tracked(repo, base) if repo else []
    known = set(files)
    dirs = {f.rsplit("/", i)[0] for f in files for i in range(1, f.count("/") + 1)}
    for s in sigs:
        s["paths"] = [p.rstrip("/") for p in s["paths"] if in_repo(p, known, dirs)]
    areas = area_fn(files, [p for s in sigs for p in s["paths"]])
    thin = sum(1 for s in sigs if s["kind"] in HISTORY) < THIN
    found = detect(repo, base, files, seeds, conf, contents=thin) if repo else {}
    by_theme = collections.defaultdict(list)
    for s in sigs:
        by_theme[s["theme"]].append(s)
    scores = {k: sum(s["score"] for s in v) for k, v in by_theme.items()}
    entries = []
    for t in seeds:
        own = by_theme.get(t["key"], [])
        score = scores.get(t["key"], 0.0)
        globs, seen_in_repo, shown = found.get(t["key"], ([], None, []))
        wants = t.get("for") or []
        fits = not wants or bool(ships & set(wants))
        if fits and wants and not t.get("detect") and seen_in_repo is None:
            seen_in_repo = f"profile: ships {', '.join(sorted(ships & set(wants)))}"
        seeded = thin and fits and seen_in_repo is not None
        if score < KEEP_MIN and not seeded:
            continue
        area_w = collections.Counter()
        for s in own:
            hit = sorted({p if p in dirs else areas(p) for p in s["paths"]} - {"."})
            for a in hit:
                area_w[a] += s["score"] / len(hit)
        ranked = sorted(area_w.items(), key=lambda x: (-x[1], x[0]))
        place = [f"{a}/**" for a, w in ranked[:MAX_AREAS] if w >= 0.25 * ranked[0][1]]
        if seeded and not globs:
            place += [g for g in dict.fromkeys(f"{areas(f)}/**" for f in shown) if g not in place]
        place += [g for g in t["paths"] if t in classes and g not in place]
        evidence = pick_evidence(own)
        seen = seen_line(own, today)
        if seen_in_repo and (seeded or not seen):
            evidence = (evidence + [seen_in_repo])[:2]
            seen = ", ".join(x for x in (seen, "h0's seed list" if seeded else "") if x)
        entries.append({"key": t["key"], "title": t["title"], "undo": t["undo"], "fix": t["fix"],
                        "paths": place + [g for g in globs if g not in place],
                        "words": t["words"], "kinds": [], "seen": seen, "by": "h0", "evidence": evidence,
                        "detect": None, "score": round(score, 2)})
    meta = {"project": pget(conf, "project") or os.path.basename(os.path.dirname(os.path.abspath(ctx))),
            "today": today.isoformat(), "base": base, "thin": thin,
            "counts": dict(collections.Counter(s["kind"] for s in sigs)),
            "prs": len({s["source"].split(",")[0] for s in sigs if s["kind"] == "review"})}
    return entries, meta


def merge(built, current):
    """The user's own entries (`by: user`) stay as they are and win over a built entry with the same key."""
    mine = [w for w in current if w.get("by") == "user"]
    keys = {w["key"] for w in mine}
    out = mine + [w for w in built if w["key"] not in keys]
    out.sort(key=lambda w: (w.get("by") != "user", -w.get("score", 0), w["key"]))
    return out


def sources_line(meta):
    """What the build drew on, in words."""
    c = meta["counts"]
    parts = []
    if c.get("bug"):
        parts.append(f"{c['bug']} traced production bugs")
    if c.get("review"):
        parts.append(f"{c['review']} review comments ({meta['prs']} PRs)")
    fixes = c.get("fix", 0) + c.get("revert", 0)
    if fixes:
        parts.append(f"{fixes} fix and revert commits of the last year")
    for k, name in (("note", "bug notes"), ("lesson", "lessons"), ("risk", "risk lines")):
        if c.get(k):
            parts.append(f"{c[k]} {name}")
    if meta["thin"]:
        parts.append("h0's seed list (little history yet)")
    return ", ".join(parts) or "h0's seed list only"


def render(entries, meta):
    """The worries.md text for the entries."""
    out = [f"# Worries: {meta['project']}", "",
           (f"<!-- built by h0_worries.py on {meta['today']} from {sources_line(meta)}; format and seed list: h0's "
           "templates/worries.md. An entry you add or change says `by: user` and refreshes keep it. -->"), "",
           "What can go wrong in this project, from its own history, and how hard it is to undo and to fix. The",
           "planner's pre-mortem asks of each worry a task touches what users would see if it happened there and",
           "what preventing it costs, then prevents it, watches for it in review, or accepts it.", ""]
    for w in entries:
        if w.get("by") == "user" and w.get("lines"):
            out += "\n".join(w["lines"]).rstrip("\n").split("\n") + [""]
            continue
        out.append(f"## {w['key']}: {w['title']}")
        if w.get("undo"):
            out.append(f"undo: {w['undo']}")
        if w.get("fix"):
            out.append(f"fix: {w['fix']}")
        if w["paths"]:
            out.append("paths: " + ", ".join(f"`{p}`" for p in w["paths"]))
        out.append("words: " + ", ".join(w["words"]))
        if w.get("seen"):
            out.append(f"seen: {w['seen']}")
        out.append(f"by: {w.get('by') or 'h0'}")
        if w["evidence"]:
            out.append("evidence:")
            out += [f"- {e}" for e in w["evidence"]]
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def changes(old, new):
    """Plain lines for what replacing `old` entries with `new` would change."""
    o, n = {w["key"]: w for w in old}, {w["key"]: w for w in new}
    out = []
    for k in n:
        if k not in o:
            out.append(f"new: {k}: {n[k]['title']}")
            continue
        a, b = o[k], n[k]
        for f in ("undo", "fix"):
            if a[f] != b[f]:
                out.append(f"{f}: {k} {a[f] or '-'} → {b[f] or '-'}")
        add, drop = [p for p in b["paths"] if p not in a["paths"]], [p for p in a["paths"] if p not in b["paths"]]
        if add or drop:
            out.append(f"paths: {k}" + "".join(f" +{p}" for p in add) + "".join(f" -{p}" for p in drop))
        add, drop = [p for p in b["words"] if p not in a["words"]], [p for p in a["words"] if p not in b["words"]]
        if add or drop:
            out.append(f"words: {k}" + "".join(f" +{p}" for p in add) + "".join(f" -{p}" for p in drop))
        if a["title"] != b["title"]:
            out.append(f"title: {k}: {b['title']}")
    out += [f"dropped: {k}: {o[k]['title']}" for k in o if k not in n]
    return out


def find_ctx(start=None):
    """The nearest _h0_context from the working folder up; None when there is none."""
    d = os.path.realpath(start or os.getcwd())
    while True:
        if os.path.isdir(os.path.join(d, "_h0_context")):
            return os.path.join(d, "_h0_context")
        if os.path.basename(d) == "_h0_context":
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def main(argv):
    """Runs build, changes or match; returns the exit code (1 refused, 2 usage or no _h0_context)."""
    p = argparse.ArgumentParser(prog="h0_worries.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("ctx", nargs="?")
    b.add_argument("--repo")
    b.add_argument("--base")
    b.add_argument("--today")
    b.add_argument("--out")
    b.add_argument("--write", action="store_true")
    b.add_argument("--json", action="store_true")
    c = sub.add_parser("changes")
    c.add_argument("old")
    c.add_argument("new")
    m = sub.add_parser("match")
    m.add_argument("ctx", nargs="?")
    m.add_argument("--paths", default="")
    m.add_argument("--text", default="")
    m.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "changes":
        lines = changes(parse(read(a.old)), parse(read(a.new)))
        if lines:
            print("\n".join(lines))
        return 0
    ctx = os.path.realpath(a.ctx) if a.ctx else find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass it)", file=sys.stderr)
        return 2
    try:
        if a.cmd == "build":
            today = None
            if a.today:
                today = parse_day(a.today)
                if today is None:
                    print(f"bad --today {a.today!r}: YYYY-MM-DD", file=sys.stderr)
                    return 2
            built, meta = build(ctx, a.repo, a.base, today)
            current, _ = load(ctx)
            entries = merge(built, current if os.path.isfile(os.path.join(ctx, "project", "worries.md")) else [])
            if a.json:
                print(json.dumps({"meta": meta, "worries": entries}, indent=1, ensure_ascii=False, default=str))
                return 0
            text = render(entries, meta)
            out = os.path.join(ctx, "project", "worries.md") if a.write else a.out
            if out:
                write_atomic(out, text)
                print(f"wrote {out}")
            else:
                sys.stdout.write(text)
            return 0
        res = match(load(ctx)[0], split_list(a.paths), a.text)
        print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else res["why"])
        return 0
    except Refused as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
