"""Artifacts: what h0 made on request that isn't part of a task (inspections, calibration and measurement reports,
standalone videos, prototypes, retros, A/B reports, one-off pages), one list per project for h0-desk.

    python3 -I h0-artifacts.py [--ctx <_h0_context> | --machine] <command> ...

    add --kind K --title T --entry PATH|URL [--summary S] [--file F]... [--task ID] [--work W]
        [--status ok|partial|failed] [--skill S] [--id ID]
                    appends one record. --id defaults to <kind>:<the entry's folder, or its name without
                    the extension, relative to the project>, so a rerun that writes the same place
                    replaces the earlier line (the newest record of an id wins). Prints the id
    publish <id> --url URL
                    the artifact was published (claude.ai, on the user's word): a new record with the
                    same fields plus `published`; the local entry stays the source
    remove <id>     a "removed" record; the files stay
    list [--kind K] [--since YYYY-MM-DD] [--json]
                    newest first, one per id, removed ones left out; ok and partial ones only while
                    their entry exists (a URL always does); failed ones always, with their summary
    pack <id> [--json]
                    a zip to share, next to the entry (<name>.zip), path printed: the entry, its --file
                    files and the local files its pages link to (inside the entry's folder). Left out:
                    logs, run output, prompts, transcripts, .env and key files, links outside the
                    folder. The user's home folder in text becomes ~; a file of any type with a secret
                    in it (GitHub, Anthropic, Slack, AWS, Google key, private key, Sentry DSN) refuses
                    the pack and removes the zip an earlier pack left
    backfill [--apply]
                    the artifacts already on disk from before the list existed (inspections/, bench/,
                    retro/, metrics/, prototypes/, ab/, share/; --machine: ~/.local/share/h0/reports),
                    printed; written only with --apply, and never over an id already listed

Files: <ctx>/artifacts.jsonl, or with --machine (artifacts that belong to no one project, e.g. an
afterparty across several) <data>/h0/artifacts.jsonl (XDG_DATA_HOME, else ~/.local/share). Append-only:
records are never edited; nobody writes the file by hand. Not artifacts: reviews, handovers, task
reports, PR drafts, a task's proof video or research.md: they belong to their task or review.
"""

import argparse
import contextlib
import datetime
import fcntl
import glob
import json
import os
import re
import sys
import zipfile

KINDS = ("inspection", "afterparty", "calibration", "measurement", "video", "prototype", "research", "retro",
         "ab", "sweep", "page", "a11y")
STATUSES = ("ok", "partial", "failed")
PRIVATE_DIRS = {"logs", "runs", "transcripts", "prompts", ".img-cache", "node_modules", ".git", "__pycache__"}
PRIVATE_NAME = re.compile(r"(\.log|\.jsonl|\.pem|\.key|\.zip)$|^\.env|token|secret|credential|^stream.*\.json$|"
                          r"^usage\.json", re.I)
SECRETS = re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-ant-[A-Za-z0-9_-]{20,}|"
                     r"\bsk-[A-Za-z0-9]{32,}|xox[abprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|AIza[0-9A-Za-z_-]{35}|"
                     r"-----BEGIN [A-Z ]*PRIVATE KEY-----|https://[0-9a-f]{32}@")
TEXT = (".html", ".htm", ".md", ".txt", ".json", ".csv", ".svg", ".css", ".js", ".xml", ".yaml", ".yml")
SNIFF = 8192
DATA_URI = re.compile(r"\bdata:[\w.+-]+/[^\"')\s]+")
LINK = re.compile(r"""(?:src|href|poster)\s*=\s*["']([^"']+)["']|url\(\s*["']?([^"')]+)|\]\(([^)\s]+)""", re.I)


class Refused(Exception):
    pass


def data_dir():
    """The machine's h0 data folder: $XDG_DATA_HOME/h0, else ~/.local/share/h0."""
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "h0")


def registry(ctx=None):
    """The artifacts.jsonl of the project, or of the machine when ctx is None."""
    return os.path.join(ctx, "artifacts.jsonl") if ctx else os.path.join(data_dir(), "artifacts.jsonl")


def now():
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def is_url(entry):
    return bool(re.match(r"https?://", entry or ""))


def records(ctx=None):
    """Every record in the list, oldest first; unreadable lines and lines without an id are skipped."""
    out = []
    with contextlib.suppress(OSError):
        with open(registry(ctx), encoding="utf-8") as f:
            for ln in f:
                with contextlib.suppress(json.JSONDecodeError):
                    row = json.loads(ln)
                    if isinstance(row, dict) and row.get("id"):
                        out.append(row)
    return out


def append(ctx, row):
    """Appends one record to the list under a file lock."""
    path = registry(ctx)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def latest(ctx=None):
    """{id: the newest record of it}, in the order each id was last written."""
    out = {}
    for row in records(ctx):
        out.pop(row["id"], None)
        out[row["id"]] = row
    return out


def default_id(ctx, kind, entry):
    """<kind>:<the entry's folder, or its path without the extension> relative to the project; a URL's tail."""
    if is_url(entry):
        base = re.sub(r"[^a-z0-9]+", "-", entry.lower().split("://", 1)[1]).strip("-")[-48:]
        return f"{kind}:{base}"
    p = os.path.realpath(entry)
    root = os.path.realpath(ctx) if ctx else data_dir()
    rel = os.path.relpath(p, root) if p.startswith(root + os.sep) else p.lstrip(os.sep)
    parts = rel.split(os.sep)
    stem = os.path.splitext(parts[-1])[0]
    key = os.path.join(*parts[:-1]) if len(parts) > 1 and stem in ("index", "report", "README", "summary") else \
        os.path.join(*parts[:-1], stem) if len(parts) > 1 else stem
    return f"{kind}:{re.sub(r'[^A-Za-z0-9._/-]+', '-', key)}"


def add(ctx, kind, title, entry, summary=None, files=(), task=None, work=None, status="ok", skill=None, aid=None):
    """Appends an artifact record and returns its id; keeps the earlier record's published URL for the same entry.
    Refuses an unknown kind or status, a missing title or entry, or an entry file that isn't there (unless failed)."""
    if kind not in KINDS:
        raise Refused(f"kind must be one of {', '.join(KINDS)}")
    if status not in STATUSES:
        raise Refused(f"status must be one of {', '.join(STATUSES)}")
    if not title or not entry:
        raise Refused("an artifact needs a title and an entry (its main file or URL)")
    entry = entry if is_url(entry) else os.path.realpath(os.path.expanduser(entry))
    if status != "failed" and not is_url(entry) and not os.path.exists(entry):
        raise Refused(f"no entry at {entry} (a failed one may be added without it)")
    aid = aid or default_id(ctx, kind, entry)
    old = latest(ctx).get(aid) or {}
    row = {"id": aid, "at": now(), "skill": skill, "kind": kind, "title": title, "summary": summary,
           "entry": entry, "files": [os.path.realpath(os.path.expanduser(f)) for f in files],
           "task": task, "work": work, "status": status}
    if old.get("published") and old.get("entry") == entry:
        row["published"] = old["published"]
    append(ctx, row)
    return aid


def publish(ctx, aid, url):
    """Appends a copy of the artifact's newest record with its published URL; refuses an unknown id or a non-URL."""
    old = latest(ctx).get(aid)
    if not old or old.get("removed"):
        raise Refused(f"no artifact {aid}")
    if not is_url(url):
        raise Refused(f"not a URL: {url}")
    append(ctx, {**old, "at": now(), "published": url})
    return aid


def remove(ctx, aid):
    """Appends a removed record for the artifact (its files stay); refuses an unknown id."""
    old = latest(ctx).get(aid)
    if not old or old.get("removed"):
        raise Refused(f"no artifact {aid}")
    append(ctx, {"id": aid, "at": now(), "removed": True})
    return aid


def listing(ctx=None, kind=None, since=None):
    """The newest record per id, newest first: removed ones left out, ok and partial ones only while the entry exists.
    A download that is gone is dropped from its record."""
    out = []
    for row in latest(ctx).values():
        if row.get("removed") or (kind and row.get("kind") != kind) or (since and (row.get("at") or "") < since):
            continue
        entry = row.get("entry") or ""
        if row.get("status") != "failed" and not is_url(entry) and not os.path.exists(entry):
            continue
        if row.get("download") and not os.path.isfile(row["download"]):
            row = {k: v for k, v in row.items() if k not in ("download", "download_at")}
        out.append(row)
    out.sort(key=lambda r: r.get("at") or "", reverse=True)
    return out


def private(rel):
    """Whether a path inside the artifact's folder must not go in a pack: logs, run output, prompts, keys."""
    parts = rel.split(os.sep)
    return bool(PRIVATE_DIRS & set(parts[:-1])) or bool(PRIVATE_NAME.search(parts[-1]))


def local_links(path, text):
    """The local files a page's src, href, poster, url() and markdown links point to, as absolute paths."""
    out = []
    for m in LINK.finditer(text):
        ref = next(g for g in m.groups() if g).strip()
        if re.match(r"(data|https?|mailto|javascript|tel):|#", ref, re.I):
            continue
        ref = re.split(r"[?#]", ref.removeprefix("file://"), maxsplit=1)[0]
        if ref:
            out.append(os.path.realpath(ref if os.path.isabs(ref) else os.path.join(os.path.dirname(path), ref)))
    return out


def pack(ctx, aid):
    """Writes <entry folder>/<name>.zip with what the artifact shows, minus what mustn't leave the machine.
    Returns {"path", "size", "files", "skipped": [{"path", "why"}], "scrubbed"}."""
    row = latest(ctx).get(aid)
    if not row or row.get("removed"):
        raise Refused(f"no artifact {aid}")
    entry = row.get("entry") or ""
    if is_url(entry):
        raise Refused(f"{aid} lives at {entry}; nothing local to pack")
    if not os.path.isfile(entry):
        raise Refused(f"no entry file at {entry}")
    root = os.path.dirname(entry)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", aid.split(":", 1)[1].rstrip("/").split("/")[-1]) or "artifact"
    home = os.path.expanduser("~")
    files, skipped, todo, seen = [], [], [entry] + list(row.get("files") or []), set()
    while todo:
        p = todo.pop(0)
        if p in seen:
            continue
        seen.add(p)
        rel = os.path.relpath(p, root)
        if rel.startswith(".." + os.sep) or os.path.isabs(rel):
            skipped.append({"path": p, "why": "outside the artifact's folder (its link won't work in the download)"})
            continue
        if not os.path.isfile(p):
            if not os.path.isdir(p):
                skipped.append({"path": p, "why": "missing"})
            continue
        if p != entry and private(rel):
            skipped.append({"path": p, "why": "private (logs, run output, prompts, keys)"})
            continue
        files.append(p)
        if p.lower().endswith(TEXT):
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if p.lower().endswith((".html", ".htm", ".md", ".css", ".svg")):
                todo += local_links(p, DATA_URI.sub("", text))
    scrubbed, out = 0, os.path.join(root, f"{name}.zip")
    tmp = out + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                arc = os.path.join(name, os.path.relpath(p, root))
                if not p.lower().endswith(TEXT):
                    if _sniffs_text(p):
                        with open(p, encoding="utf-8", errors="replace") as f:
                            _refuse_secret(p, f.read(), out)
                    z.write(p, arc)
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                _refuse_secret(p, text, out)
                rel_root = os.path.relpath(root, os.path.dirname(p))
                new = text.replace("file://" + root + "/", rel_root + "/").replace(root + "/", rel_root + "/")
                new = new.replace(home + "/", "~/").replace(home, "~")
                scrubbed += new != text
                z.writestr(arc, new)
        os.replace(tmp, out)
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp)
    append(ctx, {**row, "download": out, "download_at": now()})
    return {"path": out, "size": os.path.getsize(out), "files": [os.path.relpath(p, root) for p in files],
            "skipped": skipped, "scrubbed": scrubbed}


def _sniffs_text(path):
    """True when the file's first bytes hold no NUL, so a secret in it would be readable."""
    with open(path, "rb") as f:
        return b"\0" not in f.read(SNIFF)


def _refuse_secret(path, text, stale_zip):
    """Raises Refused naming the line when text holds a secret, removing the zip an earlier pack left."""
    hit = SECRETS.search(DATA_URI.sub("", text))
    if not hit:
        return
    with contextlib.suppress(OSError):
        os.remove(stale_zip)
    line = text[:text.find(hit.group(0))].count("\n") + 1
    raise Refused(f"{path}:{line} looks like a secret ({hit.group(0)[:8]}…); remove it, then pack again")


def _title(path, fallback):
    """The page's <title> or first `# ` heading, else fallback."""
    with contextlib.suppress(OSError):
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(20000)
        m = re.search(r"<title>(.*?)</title>", head, re.S | re.I) or re.search(r"^# (.+)$", head, re.M)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()[:120]
    return fallback


def _pick(folder, names=("index.html", "report.html", "report.md", "summary.md", "README.md")):
    """The folder's main page: the first of names that exists, else its first .html or .md file; None when none."""
    for n in names:
        p = os.path.join(folder, n)
        if os.path.isfile(p):
            return p
    pages = sorted(glob.glob(os.path.join(folder, "*.html"))) or sorted(glob.glob(os.path.join(folder, "*.md")))
    return pages[0] if pages else None


def candidates(ctx=None):
    """What backfill would add: [(kind, title, entry, skill)] from today's folders."""
    found = []
    if ctx is None:
        for p in sorted(glob.glob(os.path.join(data_dir(), "reports", "*.html"))):
            found.append(("page", _title(p, os.path.basename(p)), p, None))
        return found
    for d in sorted(glob.glob(os.path.join(ctx, "inspections", "*", ""))):
        e = _pick(d)
        if e:
            found.append(("inspection", _title(e, os.path.basename(d.rstrip("/"))), e, "h0-inspect"))
    for d in sorted(glob.glob(os.path.join(ctx, "bench", "*", ""))):
        kind = "calibration" if os.path.basename(d.rstrip("/")) == "reviews" else "measurement"
        for e in sorted(glob.glob(os.path.join(d, "*"))):
            name = os.path.basename(e)
            if os.path.isfile(e) and (name.endswith(".html") or re.search(r"(summary|SUMMARY|report|inventory)[^/]*\.md$", name)):
                found.append((kind, _title(e, name), e, "h0-calibrate" if kind == "calibration" else None))
    for p in sorted(glob.glob(os.path.join(ctx, "retro", "*.md"))):
        found.append(("retro", f"Retro {os.path.splitext(os.path.basename(p))[0]}", p, "h0-retro"))
    for d in sorted(glob.glob(os.path.join(ctx, "retro", "*", ""))):
        e = _pick(d)
        if e:
            found.append(("retro", _title(e, os.path.basename(d.rstrip("/"))), e, "h0-retro"))
    rep = os.path.join(ctx, "metrics", "report.html")
    if os.path.isfile(rep):
        found.append(("measurement", "Where the time went", rep, "h0-queue"))
    for d in sorted(glob.glob(os.path.join(ctx, "prototypes", "*", ""))):
        e = _pick(d)
        if e:
            found.append(("prototype", _title(e, os.path.basename(d.rstrip("/"))), e, "h0-prototype"))
    for d in sorted(glob.glob(os.path.join(ctx, "ab", "*", ""))):
        e = _pick(d, ("report-revealed.md", "report.md", "index.html"))
        if e:
            found.append(("ab", f"A/B {os.path.basename(d.rstrip('/'))}", e, "h0-ab"))
    for p in sorted(glob.glob(os.path.join(ctx, "share", "*.html"))):
        found.append(("page", _title(p, os.path.basename(p)), p, None))
    return found


def backfill(ctx=None, apply=False):
    """[(id, kind, title, entry, skill)] of the artifacts on disk not listed yet; added to the list only with apply."""
    have = set(latest(ctx))
    plan = []
    for kind, title, entry, skill in candidates(ctx):
        aid = default_id(ctx, kind, entry)
        if aid in have or any(aid == x[0] for x in plan):
            continue
        plan.append((aid, kind, title, entry, skill))
    if apply:
        for aid, kind, title, entry, skill in plan:
            add(ctx, kind, title, entry, summary=None, skill=skill, aid=aid)
    return plan


def find_ctx():
    """The nearest _h0_context from the current folder up, or None."""
    d = os.getcwd()
    while d != os.path.dirname(d):
        if os.path.isdir(os.path.join(d, "_h0_context")):
            return os.path.join(d, "_h0_context")
        if os.path.basename(d) == "_h0_context":
            return d
        d = os.path.dirname(d)
    return None


def main(argv=None):
    """The command line (see the module docstring); exit 1 when refused, 2 without a context."""
    p = argparse.ArgumentParser(prog="h0-artifacts.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    p.add_argument("--machine", action="store_true", help="the list of artifacts that belong to no one project")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--kind", required=True, choices=KINDS)
    a.add_argument("--title", required=True)
    a.add_argument("--entry", required=True)
    a.add_argument("--summary")
    a.add_argument("--file", action="append", default=[])
    a.add_argument("--task")
    a.add_argument("--work")
    a.add_argument("--status", default="ok", choices=STATUSES)
    a.add_argument("--skill")
    a.add_argument("--id")
    pb = sub.add_parser("publish")
    pb.add_argument("id")
    pb.add_argument("--url", required=True)
    sub.add_parser("remove").add_argument("id")
    ls = sub.add_parser("list")
    ls.add_argument("--kind", choices=KINDS)
    ls.add_argument("--since")
    ls.add_argument("--json", action="store_true")
    pk = sub.add_parser("pack")
    pk.add_argument("id")
    pk.add_argument("--json", action="store_true")
    bf = sub.add_parser("backfill")
    bf.add_argument("--apply", action="store_true")
    args = p.parse_args(argv)
    ctx = None
    if not args.machine:
        ctx = os.path.realpath(args.ctx) if args.ctx else find_ctx()
        if not ctx or not os.path.isdir(ctx):
            print("no _h0_context found (pass --ctx, or --machine for the machine's list)", file=sys.stderr)
            return 2
    try:
        if args.cmd == "add":
            print(add(ctx, args.kind, args.title, args.entry, args.summary, args.file, args.task, args.work,
                      args.status, args.skill, args.id))
        elif args.cmd == "publish":
            print(publish(ctx, args.id, args.url))
        elif args.cmd == "remove":
            print(f"removed {remove(ctx, args.id)} (its files stay)")
        elif args.cmd == "list":
            rows = listing(ctx, args.kind, args.since)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False))
            else:
                for r in rows:
                    print(f"{(r.get('at') or '')[:16]}\t{r['kind']}\t{r.get('status')}\t{r['title']}\t{r.get('entry')}"
                          + (f"\tpublished {r['published']}" if r.get("published") else ""))
        elif args.cmd == "pack":
            res = pack(ctx, args.id)
            if args.json:
                print(json.dumps(res, ensure_ascii=False))
            else:
                print(res["path"])
                for x in res["skipped"]:
                    print(f"left out: {x['path']} ({x['why']})", file=sys.stderr)
        elif args.cmd == "backfill":
            plan = backfill(ctx, args.apply)
            for aid, _kind, title, entry, _skill in plan:
                print(f"{aid}\t{title}\t{entry}")
            print(f"{len(plan)} {'written' if args.apply else 'to add; --apply writes them'}")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return 0
