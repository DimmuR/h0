"""Call sites outside the diff of every Python function a change edits, for reviewers to check one by one.

    python3 -I callers.py <repo> <base> <head> [--out FILE] [--list 10] [--common 25]

The functions: every def in a changed non-test, non-migration .py file at <head> whose lines overlap the
change. The call sites: one ast-grep pass (calls `name(...)` and `x.name(...)`) over the Python files of
<head>, exported with git archive, leaving out tests, migrations and the change's own changed lines. Matched
by name, so a call of another function with the same name shows up too; a name with more than --common
call sites is counted, not listed. Writes markdown (stdout without --out). Needs ast-grep on PATH; without
it, or with no changed functions, says so and exits 0.
"""

import argparse
import ast
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

SKIP = re.compile(r"(^|/)tests?/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)migrations/|conftest\.py$")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False).stdout


def changed_lines(repo, base, head):
    """{path: set of new-side line numbers} for changed .py files outside tests and migrations."""
    out, path = {}, None
    for line in git(repo, "-c", "core.quotePath=false", "diff", "-U0", f"{base}...{head}", "--", "*.py").splitlines():
        if line.startswith("+++ "):
            name = line[6:].rstrip("\t")
            path = name if line.startswith("+++ b/") and not SKIP.search(name) else None
        elif line.startswith("@@") and path:
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))?", line)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(path, set()).update(range(start, start + max(count, 1)))
    return out


def edited_functions(repo, head, changed):
    """[(path, qualname, name, first, last)] of defs whose lines overlap the change."""
    found = []
    for path, lines in changed.items():
        try:
            tree = ast.parse(git(repo, "show", f"{head}:{path}"))
        except SyntaxError:
            continue
        found += defs(tree, path, lines, "")
    return found


def defs(node, path, lines, prefix):
    """[(path, qualname, name, first, last)] of defs under the node, nested too, that overlap the changed lines.
    Dunder methods are left out."""
    out = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            out += defs(child, path, lines, f"{prefix}{child.name}.")
        elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            span = set(range(child.lineno, (child.end_lineno or child.lineno) + 1))
            if span & lines and not (child.name.startswith("__") and child.name.endswith("__")):
                out.append((path, prefix + child.name, child.name, child.lineno, child.end_lineno))
            out += defs(child, path, lines, f"{prefix}{child.name}.")
    return out


def rule(names):
    """The inline ast-grep rule matching calls of any of the names, plain `name(...)` or `x.name(...)`."""
    alt = "^(" + "|".join(re.escape(n) for n in sorted(names)) + ")$"
    return json.dumps({"id": "callers", "language": "python", "rule": {"kind": "call", "has": {
        "field": "function", "any": [{"kind": "identifier", "regex": alt},
                                     {"kind": "attribute", "has": {"field": "attribute", "regex": alt}}]}}})


def wanted(name, path, text, homes, methods):
    """A private name (`_x`) counts only in the files that define it; a method name only as `x.name(...)`."""
    if name.startswith("_") and path not in homes[name]:
        return False
    return name not in methods or bool(re.search(rf"\.\s*{re.escape(name)}\s*\(", text))


def call_sites(repo, head, changed, homes, methods):
    """{name: [(path, line, text)]} outside tests, migrations and the changed lines."""
    names = set(homes)
    tops = sorted({p.split("/")[0] for p in git(repo, "ls-tree", "-r", "--name-only", head).splitlines()
                   if p.endswith(".py") and not p.startswith("-")})
    sites = {n: [] for n in names}
    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "-C", str(repo), "archive", head, "--", *tops], capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True)
        res = subprocess.run(["ast-grep", "scan", "--inline-rules", rule(names), "--json=stream", tmp],
                             capture_output=True, text=True, check=False)
        for raw in res.stdout.splitlines():
            m = json.loads(raw)
            path = str(pathlib.Path(m["file"]).relative_to(tmp))
            line = m["range"]["start"]["line"] + 1
            if SKIP.search(path) or line in changed.get(path, ()):
                continue
            name = re.match(r"[\w.\s()\[\]'\"]*?(\w+)\s*\(", m["text"])
            if not name or name.group(1) not in sites or not wanted(name.group(1), path, m["text"], homes, methods):
                continue
            sites[name.group(1)].append((path, line, " ".join(m["lines"].split())[:140]))
    return sites


def markdown(funcs, sites, head, keep, common):
    """The report: per edited name its call sites, cut at `keep`, only counted past `common`; names without one last."""
    intro = (f"Call sites of the functions this change edits (ast-grep at {head[:10]}), outside its changed lines; "
             "tests and migrations left out. Matched by name: a same-named function's calls show up too. For each, "
             "check the change still holds there: arguments, return value, raised errors, None, new kinds.")
    lines = ["# Callers outside the diff", "", intro, ""]
    alone = []
    for name in sorted({f[2] for f in funcs}):
        where = ", ".join(f"`{f[0]}:{f[3]}` {f[1]}" for f in funcs if f[2] == name)
        found = sites.get(name, [])
        if not found:
            alone.append(f"`{name}`")
            continue
        if len(found) > common:
            lines += [f"- `{name}` ({where}): {len(found)} call sites, a common name: not listed", ""]
            continue
        lines.append(f"## `{name}`: {where}")
        lines += [f"- `{p}:{n}` `{t}`" for p, n, t in found[:keep]]
        if len(found) > keep:
            lines.append(f"- … {len(found) - keep} more")
        lines.append("")
    if alone:
        lines.append("No call site outside the diff: " + ", ".join(alone))
    return "\n".join(lines) + "\n"


def main(argv):
    """Writes the report to --out or stdout; a one-line note instead without ast-grep or edited functions."""
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--out")
    ap.add_argument("--list", type=int, default=10)
    ap.add_argument("--common", type=int, default=25)
    a = ap.parse_args(argv)
    if a.base.startswith("-") or a.head.startswith("-"):
        sys.exit("base and head must be refs, not options")
    head = git(a.repo, "rev-parse", "--verify", "--end-of-options", a.head).strip()
    changed = changed_lines(a.repo, a.base, head)
    funcs = edited_functions(a.repo, head, changed)
    if not shutil.which("ast-grep"):
        text = "# Callers outside the diff\n\nNot built: ast-grep is not on PATH.\n"
    elif not funcs:
        text = "# Callers outside the diff\n\nThe change edits no Python function outside tests and migrations.\n"
    else:
        homes = {}
        for f in funcs:
            homes.setdefault(f[2], set()).add(f[0])
        methods = {f[2] for f in funcs if "." in f[1]} - {f[2] for f in funcs if "." not in f[1]}
        text = markdown(funcs, call_sites(a.repo, head, changed, homes, methods), head, a.list, a.common)
    if a.out:
        pathlib.Path(a.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
