"""The tests of other code the change can break, beyond its own test files (the profile's `related_runs`).

    python3 -I related_checks.py --worktree <WT> --base <sha> --out <dir> [--record <file.json>] [--profile <profile.md>]

The change is base..HEAD of a clean worktree (commit first). Each `related_runs` entry takes the changed
non-test files its `match` fits and runs `cmd` once on them:

    related_runs:
      - {name: frontend-related, match: ["frontend/src/*"], select: files, paths: abs,
         cmd: "cd frontend && npx vitest related {files} --run", parse: vitest, timeout: 1800}
      - {name: backend-importers, match: ["backend/src/*.py"], select: importers, roots: ["backend/src/"],
         tests: ["backend/tests"], max_files: 150, rel: backend, cmd: "just b test -n {workers} {files}", parse: pytest}

- select files (default): {files} is the changed files the change keeps (the runner finds their tests, as
  `vitest related` or `jest --findRelatedTests` do); paths relative to `rel`, or absolute with `paths: abs`.
- select importers (Python): {files} is every test file under `tests` that imports a changed module, a
  deleted or renamed one by its old name too (module names from `roots`); more than `max_files` (default 150)
  is too broad: skipped, said so.
- A red run's failing test files run again at HEAD (each under its facts_runs entry): green now is
  flaky. Still red, they run with the change's files put back to base: red there too is pre-existing.
  The rest is new, and new is red.
Prints one line per run, writes --record (head, base, green, runs with failing / flaky / pre_existing /
new) and exits 0 when green, 1 when red or broken, 2 on bad input.
"""

import argparse
import datetime
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import disbelieve_facts as df
import review_prep as rp
import touched_checks as tc

FAILED = {
    "vitest": re.compile(r"^\s*(?:FAIL|❯|×)\s+(\S+\.(?:spec|test)\.[cm]?[jt]sx?)\b", re.MULTILINE),
    "jest": re.compile(r"^\s*FAIL\s+(\S+\.(?:spec|test)\.[cm]?[jt]sx?)\b", re.MULTILINE),
    "pytest": re.compile(r"^(?:FAILED|ERROR)\s+(\S+?\.py)(?:::|\s|$)", re.MULTILINE),
}


def module_of(path, roots):
    """The dotted Python module of a file under one of `roots`, or None when it is under none."""
    for root in roots:
        if path.startswith(root) and path.endswith(".py"):
            mod = path[len(root):-3].replace("/", ".")
            return mod.removesuffix(".__init__")
    return None


def importers(wt, mods, tests):
    """Test files under `tests` that import one of `mods` (`import m`, `from m import`, `from parent import leaf`)."""
    pats = []
    for m in mods:
        parent, _, leaf = m.rpartition(".")
        pats.append(rf"^\s*(from\s+{re.escape(m)}(\.\w+)*\s+import|import\s+{re.escape(m)}\b)")
        if parent:
            pats.append(rf"^\s*from\s+{re.escape(parent)}\s+import\s+(\(|.*\b{re.escape(leaf)}\b)")
    rx = re.compile("|".join(pats), re.MULTILINE)
    found = []
    for t in tests:
        for p in sorted(Path(wt, t).rglob("test_*.py")) if Path(wt, t).is_dir() else []:
            text = p.read_text(encoding="utf-8", errors="replace")
            m = rx.search(text)
            if m and (not m.group(0).rstrip().endswith("(") or any(
                    re.search(rf"\b{re.escape(x.rpartition('.')[2])}\b", text) for x in mods)):
                found.append(str(p.relative_to(wt)))
    return found


def plan_runs(wt, conf, files, workers):
    """(runs, notes): one run per entry with something to run."""
    runs, notes = [], []
    for i, e in enumerate(conf.get("related_runs") or []):
        name = e.get("name") or f"related{i}"
        rel = e.get("rel", ".")
        mine = [p for p in files if any(fnmatch.fnmatch(p, m) for m in e["match"])]
        if not mine:
            continue
        if e.get("select") == "importers":
            mods = sorted({m for p in mine if (m := module_of(p, e.get("roots") or []))})
            picked = importers(wt, mods, e.get("tests") or [])
            if len(picked) > int(e.get("max_files", 150)):
                notes.append(f"{name}: skipped, {len(picked)} test files import the changed modules (over "
                             f"{e.get('max_files', 150)}: too broad here, CI runs them)")
                continue
            if not picked:
                notes.append(f"{name}: no test file imports {', '.join(mods)}")
                continue
            mine = picked
        else:
            mine = [p for p in mine if os.path.exists(os.path.join(wt, p))]
            if not mine:
                continue
        args = [os.path.join(wt, p) if e.get("paths") == "abs" else os.path.relpath(p, rel) for p in mine]
        cmd = e["cmd"].replace("{files}", " ".join(shlex.quote(a) for a in args)).replace("{workers}", str(workers))
        runs.append({"name": name, "cmd": cmd, "cwd": ".", "parse": e.get("parse", "rc"),
                     "timeout": e.get("timeout", 1800), "queue": rel, "rel": rel, "files": len(mine)})
    return runs, notes


def failing_files(wt, run, res, out):
    """Repo-relative test files the run's log names as failing; None when the log names none."""
    rx = FAILED.get(run["parse"])
    if not rx:
        return None
    text = Path(out, res["log"]).read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    got, tracked = [], None
    for p in dict.fromkeys(rx.findall(text)):
        for cand in (p, os.path.join(run["rel"], p), os.path.relpath(p, wt) if os.path.isabs(p) else None):
            if cand and os.path.isfile(os.path.join(wt, cand)):
                got.append(os.path.normpath(cand))
                break
        else:
            if tracked is None:
                tracked = rp.git(wt, "ls-files").split()
            ends = [t for t in tracked if t.endswith("/" + p.lstrip("./"))]
            if len(ends) != 1:
                return None
            got.append(ends[0])
    return sorted(set(got)) or None


def rerun(wt, conf, files, out, workers, label):
    """Failing test files among `files` after one more run of each under its facts_runs entry; None when one
    has no entry or a run is broken."""
    runs, unmatched = tc.test_runs(wt, conf, [], files, workers)
    if unmatched or not runs:
        return None
    for r in runs:
        r["name"] = f"{r['name']}-{label}"
    still = set()
    for r, res in zip(runs, tc.run_all(wt, out, runs, workers), strict=True):
        if res["broken"]:
            return None
        if res["rc"]:
            r["rel"] = r["queue"]
            got = failing_files(wt, r, res, out)
            if got is None:
                return None
            still.update(got)
    return sorted(still)


def at_base(wt, base, head, files, conf, out, workers):
    """Which of `files` also fail with the change's files put back to base; None when it can't tell."""
    _, status = df.changes(wt, base, head)
    paths = list(status)
    there = [f for f in files if subprocess.run(["git", "-C", wt, "cat-file", "-e", f"{base}:{f}"],
                                                capture_output=True, check=False).returncode == 0]
    if not there:
        return []
    kept = df.local_files(wt, paths, status)
    with df.unwind_on_stop():
        try:
            df.swap_to_base(wt, base, paths, status)
            got = rerun(wt, conf, there, out, workers, "base")
        except subprocess.CalledProcessError:
            got = None
        finally:
            left = df.restore(wt, head, paths, status, kept)
    if left:
        raise RuntimeError(f"worktree not back at head after the base run: {left}")
    return got


def check(wt, base, conf, out, workers):
    """Runs the related tests of the change base..HEAD and sorts each red run's failures into flaky,
    pre-existing and new. The record: head, base, notes, runs and green (no broken run, nothing new)."""
    head = rp.git(wt, "rev-parse", "HEAD").strip()
    files = [p for p, _ in rp.changed(wt, base, head) if not df.is_test(p, df.DEFAULT_GLOBS)]
    runs, notes = plan_runs(wt, conf, files, workers)
    rec = {"head": head, "base": base, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "notes": notes, "runs": []}
    for r, res in zip(runs, tc.run_all(wt, out, runs, workers) if runs else [], strict=True):
        row = {k: res[k] for k in ("name", "rc", "counts", "broken", "secs", "log")}
        row.update(files=r["files"], failing=[], flaky=[], pre_existing=[], new=[])
        if not res["broken"] and res["rc"]:
            failing = failing_files(wt, r, res, out)
            if failing is None:
                row["new"] = [f"{r['name']}: red, the log names no failing test file"]
            else:
                row["failing"] = failing
                still = rerun(wt, conf, failing, out, workers, "again")
                if still is None:
                    row["new"] = failing
                else:
                    row["flaky"] = [f for f in failing if f not in still]
                    base_red = at_base(wt, base, head, still, conf, out, workers) if still else []
                    if base_red is None:
                        row["new"] = still
                    else:
                        row["pre_existing"] = base_red
                        row["new"] = [f for f in still if f not in base_red]
        rec["runs"].append(row)
    rec["green"] = all(not x["broken"] and not x["new"] for x in rec["runs"])
    return rec


def line(x):
    """One printed line for a run of the record: name, file count, state, counts, seconds and log."""
    counts = ", ".join(f"{v} {k}" for k, v in (x["counts"] or {}).items() if v)
    if x["broken"]:
        state = f"BROKEN: {x['broken']}"
    elif not x["rc"]:
        state = "green"
    else:
        state = "red: " + "; ".join(f"{k.replace('_', '-')} {', '.join(x[k])}" for k in ("new", "pre_existing", "flaky")
                                    if x[k])
    return f"{x['name']} ({x['files']} files): {state}{'; ' + counts if counts else ''}; {x['secs']} s; {x['log']}"


def main(argv=None):
    """Checks a clean worktree's change and prints the result; 0 when green, 1 when red or broken, 2 on bad input."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--worktree", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--out")
    p.add_argument("--record")
    p.add_argument("--profile")
    a = p.parse_args(argv)
    wt = os.path.abspath(a.worktree)
    if rp.git(wt, "status", "--porcelain", "--untracked-files=no").strip():
        print("the worktree has uncommitted changes: commit first", file=sys.stderr)
        return 2
    common = rp.git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    profile = a.profile or os.path.join(os.path.dirname(common), "_h0_context", "project", "profile.md")
    conf = rp.load_profile(profile)
    if not conf.get("related_runs"):
        print(f"no related_runs in {profile}: nothing to run")
    out = a.out or tempfile.mkdtemp(prefix=f"related-{os.path.basename(wt)}-")
    os.makedirs(os.path.join(out, "facts"), exist_ok=True)
    rec = check(wt, a.base, conf, out, rp.workers())
    for n in rec["notes"]:
        print(n)
    for x in rec["runs"]:
        print(line(x))
    print(f"{'green' if rec['green'] else 'RED'} at {rec['head'][:10]}; logs in {out}")
    if a.record:
        os.makedirs(os.path.dirname(os.path.abspath(a.record)), exist_ok=True)
        df.write_file(a.record, json.dumps(rec, indent=1))
    return 0 if rec["green"] else 1


if __name__ == "__main__":
    sys.exit(main())
