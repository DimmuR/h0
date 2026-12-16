"""Export a project's h0 context to a dated zip, and import one into another checkout (move, share, backup).

  h0-export.py export [--ctx CTX] --preset share|backup [--media yes|no] [--dry-run] [--out DIR]
                      [--accept-hits]
  h0-export.py import ZIP [--into REPO_OR_CTX] [--merge] [--trusted]

Presets:
  share   what someone else can use: the project's knowledge (project/, adr/) and work documents (work/,
          reviews/, inspections/, a11y/, proposals/, prototypes/, design/) without runs.
  backup  share plus what only this machine needs back: notes, handoff, mailbox, metrics, queue state, retro,
          bench, job tasks, errors, A/B runs, scans, shared pages, archive and media/.

Never exported: .env and *.env files, runs/, transcripts/, logs/, stacks/, tools/, cache/, cache-claims/, today/,
*.log, *.out, symlinks.
A top-level folder no group names is listed as left out, so new kinds of files show up.
A name an import would refuse (a backslash, a decomposed accent, two names that differ only by case) stops the
export, naming the files to rename.

Screenshots and videos are a choice per export: --media yes|no; without it, a terminal asks and otherwise
the export stops and says how much media there is. --dry-run shows every group's files and size and writes
nothing.

Every text file is scanned for secrets (tokens, private keys, passwords). A share export with hits stops
until they're looked at (--accept-hits); a backup only lists them.

Import unpacks into REPO/_h0_context, rewrites the old checkout's absolute paths to the new one, and refuses
a non-empty target unless --merge (then files already there are kept and listed); into a git checkout it adds
/_h0_context to .git/info/exclude when missing, so git never sees the context. A zip is untrusted: it is
refused when it holds folders its preset doesn't, never-exported files, odd names or more than 16 GB, and
without --trusted (your own backup) it is unpacked into ~/h0-exports/staged/<zip name>/, outside any repo,
which nothing in h0 reads: its scripts, profile, lessons and task files would steer h0 and its agents, so they are read first.
"""

import argparse
import collections
import datetime
import json
import os
import re
import sys
import tempfile
import unicodedata
import zipfile

SHARE = ["project", "adr", "work", "reviews", "inspections", "a11y", "proposals", "prototypes", "design",
         "artifacts.jsonl"]
BACKUP = SHARE + ["notes", "h0-notes", "handoff", "mailbox", "metrics", "queue", "retro", "bench", "tasks", "errors",
                  "ab", "share", "scans", "archive", "media"]
PRESETS = {"share": SHARE, "backup": BACKUP}
NEVER_DIRS = {"runs", "transcripts", "logs", "stacks", "tools", "cache-claims", "cache", ".cache", "__pycache__",
              "node_modules"}
NEVER_TOP = {"today"}
EXCLUDE_LINE = "/_h0_context"
MEDIA = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".mp4", ".webm", ".mov", ".mkv"}
SECRETS = [
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("API key", re.compile(r"\bsk-[A-Za-z0-9_-]{32,}")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}")),
    ("Google key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")),
    ("password", re.compile(r"(?i)(?<![a-z0-9])(?:[a-z0-9]+_)*(?:password|passwd|secret|api_?key|access_?key|token)"
                            r"(?:_[a-z0-9]+)*['\"]?\s*[:=]\s*(?:(['\"])[^'\"\s<{$]{8,}\1|[^'\"\s<{$,}()\[\]]{8,}(?=[\s,}\]]|$))")),
    ("password in a URL", re.compile(r"://[^/\s:@]+:[^/\s@<{$]{6,}@")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}")),
    ("token in a URL", re.compile(r"(?i)[?&](?:token|key|secret|signature)=[A-Za-z0-9_-]{20,}")),
]
IMPORT_MAX = 16 * 1024 ** 3
STAGING = os.path.join("~", "h0-exports", "staged")
MANIFEST = "h0-export.json"


class Refused(Exception):
    pass


def human(n):
    """A byte count for people: "512 B", "3.4 MB", up to GB."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def is_media(path):
    return os.path.splitext(path)[1].lower() in MEDIA


def is_text(path):
    """Whether the file looks like text: no NUL byte in its first 8 KB."""
    with open(path, "rb") as f:
        return b"\0" not in f.read(8192)


def never(rel):
    """Whether a path relative to the context is never exported, whatever the preset."""
    parts = rel.split("/")
    name = parts[-1]
    return (parts[0] in NEVER_TOP or any(p in NEVER_DIRS for p in parts[:-1]) or name.startswith(".env")
            or name.endswith((".log", ".out", ".tmp", ".pid", ".lock")))


def walk(ctx, top):
    """Every file under ctx/top (or the file itself), as paths relative to ctx; symlinks skipped."""
    root = os.path.join(ctx, top)
    if os.path.islink(root):
        return
    if os.path.isfile(root):
        yield top
        return
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in NEVER_DIRS and not os.path.islink(os.path.join(d, x)))
        for f in sorted(files):
            p = os.path.join(d, f)
            if not os.path.islink(p):
                yield os.path.relpath(p, ctx).replace(os.sep, "/")


def plan(ctx, preset):
    """{"groups": {top: [(rel, size, media?)]}, "left_out": [top]} for the preset."""
    tops = PRESETS[preset]
    groups = {}
    for top in tops:
        files = [(r, os.path.getsize(os.path.join(ctx, r)), is_media(r)) for r in walk(ctx, top)
                 if not never(r) and not r.endswith(".env")]
        if files:
            groups[top] = files
    named = set(BACKUP) | NEVER_DIRS | NEVER_TOP
    left = sorted(x for x in os.listdir(ctx) if x not in named and not x.startswith(".env"))
    left += sorted(x for x in BACKUP if x not in tops and os.path.exists(os.path.join(ctx, x)))
    return {"groups": groups, "left_out": sorted(left)}


def scan(ctx, rels):
    """[(rel, line number, what, matched text)] for every likely secret in the text files."""
    hits = []
    for rel in rels:
        p = os.path.join(ctx, rel)
        if not is_text(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                for what, rx in SECRETS:
                    m = rx.search(line)
                    if m:
                        hits.append((rel, i, what, m.group(0)))
                        break
    return hits


def mask(text):
    """The key kept, the value cut to its first 4 characters: enough to tell values apart, not to use one."""
    m = re.match(r"(.*?[:=]\s*['\"]?)(.*)", text)
    key, value = (m.group(1), m.group(2).rstrip("'\"")) if m else ("", text)
    return f"{key.strip()} {value[:4]}… ({len(value)} chars)".strip()


def hit_lines(hits):
    """One line per distinct match, masked, with where it is first and how many places hold it."""
    seen = {}
    for rel, n, what, text in hits:
        seen.setdefault((what, text), []).append(f"{rel}:{n}")
    rows = sorted(seen.items(), key=lambda kv: -len(kv[1]))
    lines = [f"  possible secrets: {len(hits)} lines, {len(rows)} distinct"]
    for (what, text), where in rows[:30]:
        lines.append(f"    {what}: {mask(text)} in {len(where)} place{'s' if len(where) > 1 else ''}, first {where[0]}")
    if len(rows) > 30:
        lines.append(f"    … {len(rows) - 30} more")
    return lines


def summary(p, media):
    """One line per group of the plan with its file count and size, plus the folders left out."""
    lines = []
    for top, files in p["groups"].items():
        kept = [f for f in files if media or not f[2]]
        m = [f for f in files if f[2]]
        extra = f" (+{len(m)} media, {human(sum(f[1] for f in m))})" if m and not media else ""
        lines.append(f"  {top:<16} {len(kept):>6} files {human(sum(f[1] for f in kept)):>10}{extra}")
    if p["left_out"]:
        lines.append("  left out: " + ", ".join(p["left_out"]))
    return lines


def media_size(p):
    """(count, bytes) of the screenshots and videos in the plan."""
    m = [f for files in p["groups"].values() for f in files if f[2]]
    return len(m), sum(f[1] for f in m)


def ask_media(p, answer, interactive):
    """Whether media goes in: False when there is none, else the --media answer or the terminal's.
    Refuses when neither is there."""
    n, size = media_size(p)
    if n == 0:
        return False
    if answer in ("yes", "no"):
        return answer == "yes"
    if interactive:
        got = input(f"Include {n} screenshots and videos ({human(size)})? [y/n] ").strip().lower()
        return got.startswith("y")
    raise Refused(f"{n} screenshots and videos ({human(size)}): say whether they go in with --media yes|no")


def main_dir(ctx):
    """The checkout that holds the context folder."""
    return os.path.dirname(os.path.abspath(ctx))


def export(ctx, preset, media=None, dry_run=False, out=None, accept_hits=False, interactive=False, now=None):
    """Writes the zip; returns {"zip", "files", "bytes", "hits", "lines"}. Dry run: writes nothing."""
    ctx = os.path.abspath(ctx)
    p = plan(ctx, preset)
    with_media = media == "yes" if dry_run else ask_media(p, media, interactive)
    files = [f for fs in p["groups"].values() for f in fs if with_media or not f[2]]
    rels = [f[0] for f in files]
    bad = [n for n in rels if unsafe_name(n)] + case_twins(rels)
    if bad:
        raise Refused("an import refuses these names (a backslash, a decomposed accent, or another name that differs "
                      "only by case): rename them\n" + "\n".join(f"  {n!r}" for n in bad))
    hits = scan(ctx, [f[0] for f in files])
    lines = [f"{preset} export of {ctx}" + (" (dry run)" if dry_run else ""), *summary(p, with_media)]
    lines.append(f"  total {len(files)} files {human(sum(f[1] for f in files))}")
    if hits:
        lines += hit_lines(hits)
    result = {"zip": None, "files": len(files), "bytes": sum(f[1] for f in files), "hits": hits, "lines": lines}
    if dry_run:
        return result
    if hits and preset == "share" and not accept_hits:
        raise Refused("\n".join([*lines, "possible secrets: look at them, remove or rewrite, or pass --accept-hits"]))
    now = now or datetime.datetime.now()
    name = f"{os.path.basename(main_dir(ctx))}-h0-{preset}-{now:%Y-%m-%d-%H%M}.zip"
    out = os.path.abspath(out or os.path.join(os.path.expanduser("~"), "h0-exports"))
    os.makedirs(out, exist_ok=True)
    target = os.path.join(out, name)
    manifest = {"schema": 1, "preset": preset, "media": with_media, "created": now.isoformat(timespec="seconds"),
                "from_ctx": ctx, "from_main": main_dir(ctx), "files": len(files)}
    fd, tmp = tempfile.mkstemp(dir=out, suffix=".part")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=1))
            for rel, _size, m in files:
                z.write(os.path.join(ctx, rel), rel, compress_type=zipfile.ZIP_STORED if m else zipfile.ZIP_DEFLATED)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    result["zip"] = target
    lines.append(f"wrote {target} ({human(os.path.getsize(target))})")
    return result


def unsafe_name(n):
    """Whether a zip name is absolute, has a parent, empty or dot part, a drive or a backslash, or is not NFC."""
    return (n.startswith("/") or "\\" in n or bool({"", ".", ".."} & set(n.split("/"))) or bool(re.match(r"^[A-Za-z]:", n))
            or unicodedata.normalize("NFC", n) != n)


def case_twins(names):
    """The names that differ from another one only by case."""
    seen = collections.Counter(n.casefold() for n in names)
    return [n for n in names if seen[n.casefold()] > 1]


def safe_names(z):
    """The zip's file names; refuses absolute, parent, drive or not-NFC paths and names that differ only by case."""
    names = [n for n in z.namelist() if not n.endswith("/")]
    for n in names:
        if unsafe_name(n):
            raise Refused(f"unsafe path in the zip: {n!r}")
    if case_twins(names):
        raise Refused("the zip holds names that differ only by case")
    return names


def check_zip(z, names, manifest):
    """Refuses what an h0 export never holds: another preset's folders, never-exported files, too much data."""
    tops = PRESETS.get(manifest.get("preset"))
    if tops is None:
        raise Refused(f"unknown preset in the zip: {manifest.get('preset')!r}")
    for n in names:
        if n != MANIFEST and (n.split("/")[0] not in tops or never(n)):
            raise Refused(f"{n} is not part of a {manifest['preset']} export")
    total = sum(i.file_size for i in z.infolist())
    if total > IMPORT_MAX:
        raise Refused(f"the zip unpacks to {human(total)}, more than {human(IMPORT_MAX)}")


def target_ctx(into):
    """The _h0_context folder for a repo, or the folder itself when it already is one."""
    into = os.path.abspath(into)
    return into if os.path.basename(into) == "_h0_context" else os.path.join(into, "_h0_context")


def rewrite(data, old_main, new_main):
    """The bytes with the old checkout's absolute paths turned into the new one's; non-UTF-8 data unchanged."""
    if not old_main or old_main == new_main:
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    new = new_main.rstrip("/")
    return re.sub(re.escape(old_main.rstrip("/")) + r"(?![\w.-])", lambda _m: new, text).encode("utf-8")


def unpack(z, names, ctx, old_main, new_main):
    """Writes the zip's files under ctx, executable where they were: ([written], [kept, already there])."""
    written, kept = [], []
    for n in names:
        if n == MANIFEST:
            continue
        dest = os.path.join(ctx, *n.split("/"))
        if os.path.lexists(dest):
            kept.append(n)
            continue
        data = z.read(n)
        if not is_media(n) and b"\0" not in data[:8192]:
            data = rewrite(data, old_main, new_main)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(data)
        if z.getinfo(n).external_attr >> 16 & 0o111:
            mode = os.stat(dest).st_mode
            os.chmod(dest, mode | (mode & 0o444) >> 2)
        written.append(n)
    return written, kept


def git_dir(main):
    """The checkout's git dir: .git itself, the one its .git file names (a linked worktree, a submodule),
    and the one a worktree's commondir file names, so every linked worktree shares the main .git's
    info/exclude; None when main is not a checkout."""
    d = os.path.join(main, ".git")
    if os.path.isfile(d):
        with open(d, encoding="utf-8") as f:
            first = f.readline().strip()
        d = os.path.normpath(os.path.join(main, first[len("gitdir:"):].strip())) if first.startswith("gitdir:") \
            else None
    if not d or not os.path.isdir(d):
        return None
    common = os.path.join(d, "commondir")
    if os.path.isfile(common):
        with open(common, encoding="utf-8") as f:
            d = os.path.normpath(os.path.join(d, f.readline().strip()))
    return d


def exclude_context(main):
    """Adds /_h0_context to the checkout's .git/info/exclude when missing, so git never sees the imported
    context; returns the line to print, or None."""
    git = git_dir(main)
    if not git:
        return None
    info = os.path.join(git, "info")
    path = os.path.join(info, "exclude")
    text = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    if EXCLUDE_LINE in [ln.strip() for ln in text.splitlines()]:
        return None
    os.makedirs(info, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(("" if not text or text.endswith("\n") else "\n") + EXCLUDE_LINE + "\n")
    return f"  added {EXCLUDE_LINE} to {path}, so git never sees the context"


def import_zip(path, into, merge=False, trusted=False):
    """Trusted (your own backup): unpacks into into/_h0_context. Otherwise into a staging folder nothing in h0
    reads, ~/h0-exports/staged/<zip name>/ (outside any repo), to be read first. Returns {"ctx", "written", "kept", "lines"}."""
    ctx = target_ctx(into)
    new_main = os.path.dirname(ctx)
    if not trusted:
        ctx = os.path.join(os.path.expanduser(STAGING), os.path.splitext(os.path.basename(path))[0])
    if os.path.isdir(ctx) and os.listdir(ctx) and not merge:
        raise Refused(f"{ctx} is not empty: pass --merge to add what isn't there yet (nothing is overwritten)")
    with zipfile.ZipFile(path) as z:
        names = safe_names(z)
        if MANIFEST not in names:
            raise Refused(f"{path} is not an h0 export (no {MANIFEST})")
        manifest = json.loads(z.read(MANIFEST))
        check_zip(z, names, manifest)
        old_main = manifest.get("from_main")
        written, kept = unpack(z, names, ctx, old_main, new_main)
    lines = [(f"imported {len(written)} files into {ctx} ({manifest.get('preset')} export from "
              f"{manifest.get('created')})")]
    if old_main and old_main != new_main:
        lines.append(f"  paths {old_main}/ → {new_main}/")
    if kept:
        lines.append(f"  kept {len(kept)} files already there: " + ", ".join(kept[:10]) + (" …" if len(kept) > 10 else ""))
    excluded = exclude_context(new_main) if trusted else None
    if excluded:
        lines.append(excluded)
    if not trusted:
        lines.append(f"  staged: nothing in h0 reads {ctx}. Its scripts, profile, lessons and task files would steer "
                     "h0 and its agents: read them, then import again with --trusted (add --merge into an existing "
                     "context)")
    return {"ctx": ctx, "written": written, "kept": kept, "lines": lines}


def find_ctx(start):
    """The nearest _h0_context at or above start; refuses when there is none."""
    d = os.path.abspath(start)
    while True:
        if os.path.isdir(os.path.join(d, "_h0_context")):
            return os.path.join(d, "_h0_context")
        if os.path.dirname(d) == d:
            raise Refused(f"no _h0_context in {start} or above: pass --ctx")
        d = os.path.dirname(d)


def main(argv=None):
    """The command line: export or import, printing what was done; exit 2 when refused."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--ctx")
    e.add_argument("--preset", choices=sorted(PRESETS), required=True)
    e.add_argument("--media", choices=["yes", "no"])
    e.add_argument("--dry-run", action="store_true")
    e.add_argument("--out")
    e.add_argument("--accept-hits", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("zip")
    i.add_argument("--into", default=".")
    i.add_argument("--merge", action="store_true")
    i.add_argument("--trusted", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "export":
            r = export(a.ctx or find_ctx(os.getcwd()), a.preset, a.media, a.dry_run, a.out, a.accept_hits,
                       interactive=sys.stdin.isatty())
        else:
            r = import_zip(a.zip, a.into, a.merge, a.trusted)
    except Refused as err:
        print(err, file=sys.stderr)
        return 2
    print("\n".join(r["lines"]))
    return 0
