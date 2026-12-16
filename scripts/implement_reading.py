"""The code a task names, gathered into one file before implement starts reading.

    python3 -I implement_reading.py --task-dir <TASK_DIR> --worktree <WT> [--out <RUN_DIR>/reading.md]

From the backticked names in task.md, decisions.md and plan.md (when there):
- files (`path/to/x.py`, a tail like `fields/receivers.py:63`, `a/.../b.py`): resolved in the
  worktree's tracked files (a bare name found in several places: the ones beside the other files); up to 250 lines whole, else an outline (classes and functions with line
  numbers) plus 30 lines around each line the task names;
- symbols (`archive_old_notes`, `isShareLinkExpired`): each definition's body (up to 80
  lines), the call sites outside tests and the tests that name it (up to 12 each); a name
  defined in more than 4 places is listed, not read.
Read-only, seconds. Implement reads this first and searches only for what it lacks.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from disbelieve_facts import DEFAULT_GLOBS, is_test

CODE = (".py", ".js", ".ts", ".vue", ".jsx", ".tsx", ".ex", ".exs", ".rs", ".go", ".rb", ".scss")
WHOLE, AROUND, BODY, SITES, MAX_DEFS = 250, 30, 80, 12, 4
TASK_FILES = ("sources/", "checks/", "proof/", "self-check/")
FILE = re.compile(r"^([\w./-]+?\.(?:{}))(?::(\d+))?".format("|".join(e[1:] for e in CODE)))
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{3,}$")
DEF = (r"^\s*(?:@\w+\s+)?(?:async\s+)?(?:def|class|function)\s+{s}\b"
       r"|^\s*(?:export\s+)?(?:const|let|var)\s+{s}\s*=|^\s+(?:async\s+)?{s}\s*\([^)]*\)\s*\{{")
OUTLINE = re.compile(r"^\s*(?:async\s+)?(?:def|class|function)\s+\w+|^\s*export\s+(?:default\s+)?\w+")


def git(wt, *args):
    """git's stdout in the worktree; empty when the command fails."""
    return subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, check=False).stdout


def names(task_dir):
    """({file name: line numbers named}, [symbol names]) from the backticked names in the task's files."""
    text = ""
    for f in ("task.md", "decisions.md", "plan.md"):
        p = Path(task_dir) / f
        if p.exists():
            text += p.read_text(encoding="utf-8") + "\n"
    files, symbols = {}, []
    for tok in re.findall(r"`([^`\n]{3,120})`", text):
        m = FILE.match(tok)
        if m:
            files.setdefault(m.group(1), set())
            if m.group(2):
                files[m.group(1)].add(int(m.group(2)))
            continue
        head = re.split(r"[(\s.=\[]", tok, maxsplit=1)[0]
        if IDENT.match(head) and ("_" in head or re.search(r"[a-z][A-Z]", head)) and head not in symbols:
            symbols.append(head)
    return files, symbols


def resolve(tracked, name, near=()):
    """A tracked path for a name: exact, a tail (`fields/receivers.py`), `a/.../b.py`; several: those
    in the folders of files already found."""
    name = name.lstrip("./")
    if name in tracked:
        return [name]
    rx = re.compile("(^|/)" + "/(?:.*/)?".join(re.escape(part) for part in name.split("/.../")) + "$")
    hits = sorted(p for p in tracked if rx.search(p))
    if len(hits) > 3:
        hits = [p for p in hits if os.path.dirname(p) in near]
    return hits if len(hits) <= 3 else []


def numbered(lines, start, end):
    """Lines start..end (0-based, clipped to the file) with their 1-based line numbers."""
    return "\n".join(f"{i + 1:5d}  {lines[i]}" for i in range(max(0, start), min(len(lines), end)))


def file_part(wt, path, wanted):
    """The markdown section for one file: whole when short, else its outline plus the lines around each named line."""
    lines = Path(wt, path).read_text(encoding="utf-8", errors="replace").splitlines()
    out = [f"### {path} ({len(lines)} lines)", "", "```"]
    if len(lines) <= WHOLE:
        out.append(numbered(lines, 0, len(lines)))
    else:
        out.append("\n".join(f"{i + 1:5d}  {line.strip()}" for i, line in enumerate(lines) if OUTLINE.match(line)))
        for n in sorted(wanted):
            out += ["```", "", f"Around line {n}:", "", "```", numbered(lines, n - 1 - AROUND, n + AROUND)]
    return out + ["```", ""]


def body(wt, path, line_no):
    """The definition starting at line_no, up to its end (where the indent falls back) or BODY lines."""
    lines = Path(wt, path).read_text(encoding="utf-8", errors="replace").splitlines()
    i = line_no - 1
    indent = len(lines[i]) - len(lines[i].lstrip())
    end = i + 1
    while end < len(lines) and end - i < BODY:
        line = lines[end]
        if line.strip() and len(line) - len(line.lstrip()) <= indent and not line.lstrip().startswith((")", "]")):
            if line.lstrip().startswith("}"):
                end += 1
            break
        end += 1
    return numbered(lines, i, end)


def symbol_part(wt, sym):
    """The markdown section for one symbol: its definitions, call sites and tests; [] when nothing defines it."""
    hits = git(wt, "grep", "-n", "-I", "-P", DEF.format(s=re.escape(sym))).splitlines()
    hits = [h.split(":", 2) for h in hits if h.count(":") >= 2]
    hits = [(p, int(n)) for p, n, _ in hits if p.endswith(CODE)]
    if not hits:
        return []
    out = [f"### `{sym}`", ""]
    if len(hits) > MAX_DEFS:
        return out + [f"Defined in {len(hits)} places (not read): " + ", ".join(f"{p}:{n}" for p, n in hits[:8]), ""]
    for p, n in hits:
        out += [f"Defined at {p}:{n}:", "", "```", body(wt, p, n), "```", ""]
    defs = {(p, n) for p, n in hits}
    uses = [u.split(":", 2) for u in git(wt, "grep", "-n", "-I", "-w", sym).splitlines() if u.count(":") >= 2]
    uses = [(p, int(n)) for p, n, _ in uses if p.endswith(CODE) and (p, int(n)) not in defs]
    calls = [f"{p}:{n}" for p, n in uses if not is_test(p, DEFAULT_GLOBS)]
    tests = sorted({p for p, _ in uses if is_test(p, DEFAULT_GLOBS)})
    if calls:
        out.append(f"Used at ({len(calls)}): " + ", ".join(calls[:SITES]) + (" …" if len(calls) > SITES else ""))
    if tests:
        out.append(f"Tests that name it ({len(tests)}): " + ", ".join(tests[:SITES]) + (" …" if len(tests) > SITES else ""))
    return out + [""]


def find_files(files, tracked):
    """{path: lines named} and the names not found; a second pass places bare names beside the first finds."""
    found, left = {}, {}
    for near in (None, "near"):
        todo = left if near else {n: w for n, w in files.items() if not n.startswith(TASK_FILES)}
        dirs = {os.path.dirname(p) for p in found}
        left = {}
        for name, wanted in todo.items():
            hits = resolve(tracked, name, dirs)
            for p in hits:
                found.setdefault(p, set()).update(wanted)
            if not hits:
                left[name] = wanted
    return found, list(left)


def reading(task_dir, wt):
    """reading.md's text: the files and symbols the task's files name, read from the worktree."""
    files, symbols = names(task_dir)
    tracked = set(git(wt, "ls-files").splitlines())
    head = git(wt, "rev-parse", "--short", "HEAD").strip()
    out = [f"# Reading for {os.path.basename(os.path.normpath(task_dir))} at {head}", "",
           ("The code task.md, decisions.md and plan.md name, gathered by implement_reading.py. Search only "
            "for what is missing here."), "", "## Files", ""]
    found, unresolved = find_files(files, tracked)
    for p, wanted in found.items():
        out += file_part(wt, p, wanted)
    if unresolved:
        out += ["Not found in the tracked files: " + ", ".join(f"`{u}`" for u in unresolved), ""]
    out += ["## Symbols", ""]
    for s in symbols:
        out += symbol_part(wt, s)
    return "\n".join(out) + "\n"


def main(argv=None):
    """Writes the reading to --out (printing its line count) or to stdout."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--task-dir", required=True)
    p.add_argument("--worktree", required=True)
    p.add_argument("--out")
    a = p.parse_args(argv)
    text = reading(a.task_dir, a.worktree)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"{a.out}: {text.count(chr(10))} lines")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
