"""A change's touched tests and lint, side by side (h0-implement's checks, the fixer's runs).

    python3 -I touched_checks.py --worktree <WT> --base <sha> [--add <test path>]... [--no-lint] [--out <dir>]

- Tests: the change's test files (base to the working tree, untracked ones too) and every --add
  path (a test file or a folder of them), each under the first facts_runs entry of the profile
  whose match fits it (the table the review facts use), one run per entry.
- Lint: commands.lint_backend on the touched files outside paths.frontend, commands.lint_frontend
  on those inside; repo-root paths; a list left empty runs nothing.
- Runs on different `rel` folders go side by side; runs on the same one wait for each other
  (they would share its test database). Lint runs never wait.
- {workers} in a facts_runs cmd becomes half the idle cores, 2 to 8 (load average, free memory);
  each run's CPU cap follows it. Every run goes through cap.sh, logs into --out.
Prints one line per run (rc, counts, seconds, log) and exits 0 when all are green, 1 when one is
red or broken, 2 on bad input.
"""

import argparse
import fnmatch
import os
import re
import shlex
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import disbelieve_facts as df
import review_prep as rp

PROBES = ("test_h0.py", "h0.spec.js", "h0.spec.ts")


def touched(wt, base):
    """The files the change touches from base to the working tree, untracked ones included, deleted ones left out."""
    tracked = rp.git(wt, "diff", "--name-only", "-z", "--no-renames", base).split("\0")
    new = rp.git(wt, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    return sorted({p for p in tracked + new if p and os.path.exists(os.path.join(wt, p))})


def entry_for(path, entries, folder):
    """The index of the first facts_runs entry whose match fits the path (or a test file in that folder), or None."""
    tries = [path] + ([path.rstrip("/") + "/" + p for p in PROBES] if folder else [])
    for i, e in enumerate(entries):
        if any(fnmatch.fnmatch(t, m) for t in tries for m in e["match"]):
            return i
    return None


def test_runs(wt, conf, files, adds, workers):
    """(runs, unmatched): one run per facts_runs entry over the changed test files and the added paths;
    the paths no entry matches are unmatched."""
    entries = conf.get("facts_runs") or []
    groups, unmatched = {}, []
    items = [(p, False) for p in files if df.is_test(p, df.DEFAULT_GLOBS)]
    items += [(p.rstrip("/"), os.path.isdir(os.path.join(wt, p))) for p in adds]
    for p, folder in items:
        i = entry_for(p, entries, folder)
        if i is None:
            unmatched.append(p)
            continue
        rel = os.path.relpath(p, entries[i].get("rel", "."))
        groups.setdefault(i, [])
        if rel not in groups[i]:
            groups[i].append(rel)
    runs = []
    for i, paths in sorted(groups.items()):
        e = entries[i]
        name = e.get("name") or f"run{i}"
        cmd = e["cmd"].replace("{files}", " ".join(shlex.quote(p) for p in paths)).replace("{workers}", str(workers))
        runs.append({"name": name, "cmd": cmd, "cwd": ".", "parse": e.get("parse", "rc"),
                     "timeout": e.get("timeout", 1200), "queue": e.get("rel", ".")})
    return runs, unmatched


def lint_runs(conf, files):
    """The lint runs for the touched files: backend lint on Python files outside paths.frontend, frontend
    lint on those inside; none for a command the profile leaves empty."""
    fe = rp.pget(conf, "paths", "frontend", default=[]) or []
    front = [p for p in files if any(fnmatch.fnmatch(p, g) for g in fe)]
    back = [p for p in files if p not in front and p.endswith(".py")]
    runs = []
    for name, paths in (("lint_backend", back), ("lint_frontend", front)):
        cmd = rp.pget(conf, "commands", name)
        if cmd and paths:
            listed = " ".join(shlex.quote(p) for p in paths)
            full = cmd.replace("{files}", listed) if "{files}" in cmd else f"{cmd} {listed}"
            runs.append({"name": name, "cmd": full, "cwd": ".", "parse": "rc",
                         "timeout": 900, "queue": None})
    return runs


def run_all(wt, out, runs, workers):
    """Runs side by side and returns their results in order; runs on the same `rel` folder wait for each other.
    Sets H0_CAP_CPU for the runs' CPU cap."""
    plan = {"worktree": wt, "out": out}
    locks = {q: threading.Lock() for q in {r["queue"] for r in runs}}
    os.environ["H0_CAP_CPU"] = f"{max(4, workers) * 100}%"

    def one(r):
        """Runs one run, holding its folder's lock (lint runs hold none)."""
        lock = os.path.join(out, f".testlock-{re.sub(r'[^A-Za-z0-9]+', '-', str(r['queue']))}")
        if r["queue"] is None:
            return df.run_one(plan, r, lock)
        with locks[r["queue"]]:
            return df.run_one(plan, r, lock)

    with ThreadPoolExecutor(max(1, len(runs))) as ex:
        return list(ex.map(one, runs))


def line(res):
    """One printed line for a run's result: state, counts, seconds and log."""
    counts = ", ".join(f"{v} {k}" for k, v in (res["counts"] or {}).items() if v)
    state = "BROKEN: " + res["broken"] if res["broken"] else ("green" if res["rc"] == 0 else f"red (rc {res['rc']})")
    return f"{res['name']}: {state}{'; ' + counts if counts else ''}; {res['secs']} s; {res['log']}"


def main(argv=None):
    """Runs the change's touched tests and lint; 0 when all green, 1 when one is red or broken or a test
    file has no run, 2 on bad input."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--worktree", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--add", action="append", default=[])
    p.add_argument("--no-lint", action="store_true")
    p.add_argument("--out")
    p.add_argument("--profile")
    a = p.parse_args(argv)
    wt = os.path.abspath(a.worktree)
    common = rp.git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    profile = a.profile or os.path.join(os.path.dirname(common), "_h0_context", "project", "profile.md")
    if not profile or not os.path.exists(profile):
        print("no profile: give --profile", file=sys.stderr)
        return 2
    conf = rp.load_profile(profile)
    out = a.out or tempfile.mkdtemp(prefix=f"checks-{os.path.basename(wt)}-")
    os.makedirs(os.path.join(out, "facts"), exist_ok=True)
    files = touched(wt, a.base)
    workers = rp.workers()
    runs, unmatched = test_runs(wt, conf, files, a.add, workers)
    if not a.no_lint:
        runs += lint_runs(conf, files)
    for u in unmatched:
        print(f"no facts_runs entry for {u}: run it by hand")
    if not runs:
        print("nothing to run")
        return 1 if unmatched else 0
    t0 = time.time()
    results = run_all(wt, out, runs, workers)
    for r in results:
        print(line(r))
    print(f"{len(results)} runs side by side, {workers} test workers, {time.time() - t0:.0f} s; logs in {out}")
    return 0 if all(r["rc"] == 0 and not r["broken"] for r in results) and not unmatched else 1


if __name__ == "__main__":
    sys.exit(main())
