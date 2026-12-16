"""Find code a change adds that repeats code the repository already has (or repeats itself).

Read-only, from git objects (no checkout needed):

  dup_scan.py <repo> <base> <head> [--out FILE] [--min-lines 5] [--json]

Two kinds of candidates, both leads for the duplication sweep, not verdicts:
- blocks: at least --min-lines consecutive added lines (normalised: whitespace collapsed,
  string and number literals blanked, imports, comments and trivial lines skipped) that also
  occur elsewhere at head, in another file or elsewhere in the same file;
- similar files: a file the change adds that is mostly like an existing file in the same or a
  sibling folder (a copied component, modal or module).
Tests, migrations, lock files and generated code are skipped.
"""
import argparse
import difflib
import json
import os
import re
import subprocess
import sys

EXTS = {".py", ".js", ".ts", ".vue", ".scss", ".ex", ".exs", ".heex", ".go", ".rb", ".java", ".kt"}
SKIP_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|migrations|node_modules|vendor|dist|build|locales?)(/|$)"
                       r"|(^|/)test_[^/]*$|_test\.[a-z]+$|\.(spec|test)\.[jt]s$|\.min\.js$")
TRIVIAL = re.compile(r"^(import |from \S+ import|#|//|/\*|\*|\}|\{|\)|\]|<\/|else|end|pass$|return$|break$|continue$)")
STR = re.compile(r"('([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"|`[^`]*`)")
NUM = re.compile(r"\b\d+(\.\d+)?\b")


def git(repo, *args, data=None):
    """A git command's raw stdout bytes; raises when it fails."""
    return subprocess.run(["git", "-C", repo, *args], input=data, capture_output=True, check=True).stdout


def norm(line):
    """The line normalised for comparing (literals blanked, whitespace collapsed); None for a short, trivial
    or nearly letterless line."""
    s = line.strip()
    if len(s) < 8 or TRIVIAL.match(s):
        return None
    s = NUM.sub("0", STR.sub("S", s))
    s = re.sub(r"\s+", " ", s)
    return s if len(re.sub(r"[^A-Za-z]", "", s)) >= 4 else None


def wanted(path):
    """Whether a path is source code worth scanning: a known extension, not a test, migration or build output."""
    return os.path.splitext(path)[1] in EXTS and not SKIP_PATH.search(path)


def blobs(repo, head, paths):
    """{path: text} at head, read in one git cat-file --batch call."""
    if not paths:
        return {}
    data = "".join(f"{head}:{p}\n" for p in paths).encode()
    raw = git(repo, "cat-file", "--batch", data=data)
    out, i = {}, 0
    for p in paths:
        nl = raw.index(b"\n", i)
        header = raw[i:nl].split()
        if len(header) < 3 or header[1] != b"blob":
            i = nl + 1
            continue
        size = int(header[2])
        body = raw[nl + 1:nl + 1 + size]
        i = nl + 1 + size + 1
        if size <= 400_000 and b"\0" not in body[:2000]:
            out[p] = body.decode("utf-8", "replace")
    return out


def added_lines(repo, base, head):
    """{path: set of added line numbers at head} and the set of files the change adds."""
    diff = git(repo, "-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--diff-filter=AMRC",
               f"{base}..{head}").decode("utf-8", "replace")
    added, path = {}, None
    for ln in diff.splitlines():
        if ln.startswith("+++ "):
            path = ln[6:].rstrip("\t") if ln.startswith("+++ b/") else None
        elif ln.startswith("@@") and path:
            m = re.search(r"\+(\d+)(?:,(\d+))?", ln)
            start, n = int(m.group(1)), int(m.group(2) or 1)
            added.setdefault(path, set()).update(range(start, start + n))
    new = set(git(repo, "diff", "--name-only", "-z", "--diff-filter=A", f"{base}..{head}").decode().split("\0"))
    return {p: s for p, s in added.items() if wanted(p)}, {p for p in new if wanted(p)}


def seq(text):
    """[(line number, normalised line)] of the lines worth comparing."""
    return [(i, n) for i, ln in enumerate(text.splitlines(), 1) if (n := norm(ln))]


def scan(repo, base, head, k=5):
    """{blocks, similar, files} for the change: runs of at least k added lines that repeat code elsewhere at head
    (longest first, at most 60), and up to 3 existing files per added file that it mostly resembles."""
    added, new = added_lines(repo, base, head)
    if not added:
        return {"blocks": [], "similar": [], "files": 0}
    tracked = [p for p in git(repo, "ls-tree", "-r", "-z", "--name-only", head).decode().split("\0") if wanted(p)]
    exts = {os.path.splitext(p)[1] for p in added}
    texts = blobs(repo, head, [p for p in tracked if os.path.splitext(p)[1] in exts])
    seqs = {p: seq(t) for p, t in texts.items()}
    index = {}
    for p, s in seqs.items():
        for j in range(len(s) - k + 1):
            index.setdefault(tuple(n for _, n in s[j:j + k]), []).append((p, j))
    blocks = []
    for p, lines in added.items():
        s = seqs.get(p) or []
        hits = {}
        for j in range(len(s) - k + 1):
            if not all(s[j + x][0] in lines for x in range(k)):
                continue
            for q, jj in index.get(tuple(n for _, n in s[j:j + k]), []):
                if q == p and abs(jj - j) < k:
                    continue
                hits.setdefault((q, jj - j), []).append(j)
        for (q, off), starts in hits.items():
            starts.sort()
            run = [starts[0]]
            for st in starts[1:] + [None]:
                if st is not None and st == run[-1] + 1:
                    run.append(st)
                    continue
                a0, a1 = s[run[0]][0], s[run[-1] + k - 1][0]
                qs = seqs[q]
                b0, b1 = qs[run[0] + off][0], qs[run[-1] + off + k - 1][0]
                blocks.append({"a": p, "a_lines": [a0, a1], "b": q, "b_lines": [b0, b1],
                               "lines": run[-1] - run[0] + k, "b_added": q in added and b0 in added[q]})
                if st is not None:
                    run = [st]
    blocks = merge_mirror(blocks)
    blocks.sort(key=lambda b: -b["lines"])
    similar = []
    for p in sorted(new):
        mine = [n for _, n in seqs.get(p, [])]
        if len(mine) < 15:
            continue
        d = os.path.dirname(p)
        near = [q for q in seqs if q != p and q not in new and os.path.splitext(q)[1] == os.path.splitext(p)[1]
                and (os.path.dirname(q) == d or os.path.dirname(os.path.dirname(q)) == os.path.dirname(d))]
        best = []
        for q in near:
            theirs = [n for _, n in seqs[q]]
            sm = difflib.SequenceMatcher(None, mine, theirs, autojunk=False)
            if sm.real_quick_ratio() < 0.4 or sm.quick_ratio() < 0.4:
                continue
            shared = sum(b.size for b in sm.get_matching_blocks())
            if shared / len(mine) >= 0.35:
                best.append({"new": p, "existing": q, "shared": round(shared / len(mine), 2), "lines": len(mine)})
        similar += sorted(best, key=lambda x: -x["shared"])[:3]
    return {"blocks": blocks[:60], "similar": similar, "files": len(added)}


def merge_mirror(blocks):
    """A pair found from both sides (two added places repeating each other) is kept once."""
    seen, out = set(), []
    for b in blocks:
        key = tuple(sorted([(b["a"], b["a_lines"][0]), (b["b"], b["b_lines"][0])]))
        if key in seen:
            continue
        seen.add(key)
        out.append(b)
    return out


def text(res):
    """The scan result as a markdown report with a table of repeated blocks and one of similar new files."""
    out = [f"# Duplicate candidates ({res['files']} changed files scanned)", "",
           "Leads for the duplication sweep, not findings: read both sides before calling one.", ""]
    out.append("## Added code that repeats code elsewhere")
    if res["blocks"]:
        out += ["", "| added | repeats | lines | other side |", "| --- | --- | --- | --- |"]
        for b in res["blocks"]:
            out.append(f"| {b['a']}:{b['a_lines'][0]}-{b['a_lines'][1]} | {b['b']}:{b['b_lines'][0]}-{b['b_lines'][1]} "
                       f"| {b['lines']} | {'also added by this change' if b['b_added'] else 'existing'} |")
    else:
        out.append("\nnone")
    out += ["", "## New files like an existing one"]
    if res["similar"]:
        out += ["", "| new file | like | share of its lines |", "| --- | --- | --- |"]
        for s in res["similar"]:
            out.append(f"| {s['new']} | {s['existing']} | {int(s['shared'] * 100)}% of {s['lines']} |")
    else:
        out.append("\nnone")
    return "\n".join(out) + "\n"


def main(argv=None):
    """Scans and prints the result as markdown or JSON, or writes it to --out with a one-line count."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("repo")
    p.add_argument("base")
    p.add_argument("head")
    p.add_argument("--out")
    p.add_argument("--min-lines", type=int, default=5)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    res = scan(a.repo, a.base, a.head, a.min_lines)
    body = json.dumps(res, indent=1) if a.json else text(res)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(body)
        print(f"{len(res['blocks'])} repeated blocks, {len(res['similar'])} similar new files → {a.out}")
    else:
        sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
