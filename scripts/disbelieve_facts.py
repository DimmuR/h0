"""The mechanical checks of a review, no model (h0-disbelieve, h0-review): facts once per review.

    python3 -I disbelieve_facts.py <plan.json>        → <out>/facts.md, <out>/facts.json, <out>/facts/*.log

The plan (written by the reviewer, from the profile's commands and gotchas):

    {"worktree": "<review worktree at head>", "head": "<sha>", "base": "<sha>", "out": "<dir>",
     "profile": "<profile.md, optional, for diff_guard>",
     "test_globs": ["*/tests/*", "*/test/*", "test_*.py", "*_test.py", "*.spec.*", "*.test.*"],
     "runs": [{"name": "...", "cmd": "...", "cwd": "<relative to the worktree>",
               "tree": "head" | "base", "parse": "pytest" | "vitest" | "jest" | "cargo" | "go" | "exunit" | "rc",
               "timeout": 1200}]}

- Built in: diff size by kind (prod / tests / other), new files, the changed test files,
  diff_guard on base..head (git objects only), and h0-check.py (the profile's boundary rules,
  new violations only, in its own scratch worktree `<worktree>-check`).
- `tree: head` runs on the worktree as it is. `tree: base` runs with every changed non-test
  file put back to base (files the change added are removed) while the change's tests stay:
  this is "the change's new tests on the base commit". All head runs go first, then one swap
  to base, the base runs, and a restore to head that is checked (git status of those paths). A file the
  worktree keeps untracked at a path the change deleted (an ignored .env it stopped tracking) is put back.
  A run stopped mid-way (SIGTERM, SIGHUP) still restores to head before it exits.
- Every run holds `<out>/.testlock` (flock), so lane workers that run tests with
  `flock <out>/.testlock …` never share the test database with it, and runs under
  `$H0/scripts/cap.sh` (memory cap, timeout, cap.log).
- A run's counts come from its output (the summary lines of pytest, with or without -q, vitest, jest, cargo test,
  go test -v, mix test). Zero tests collected,
  an unparsable summary, or a worktree not at `head` marks the fact BROKEN: the reviewer
  re-runs it by hand. facts.md holds counts and log paths, never a verdict.
"""

import contextlib
import fcntl
import fnmatch
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

H0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_GLOBS = ["*/tests/*", "*/test/*", "tests/*", "test/*", "test_*.py", "*/test_*.py", "*_test.py",
                 "*.spec.*", "*.test.*", "e2e-tests/*"]
PARSERS = ("pytest", "vitest", "jest", "cargo", "go", "exunit")
COLOUR = re.compile(r"\x1b\[[0-9;]*m")
STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


def git(wt, *args, check=True):
    """The stdout of a git command in the worktree; raises on failure unless check is False."""
    return subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, check=check).stdout


def is_test(path, globs):
    """Whether the path matches one of the test globs."""
    return any(fnmatch.fnmatch(path, g) for g in globs)


def changes(wt, base, head):
    """([(path, lines added, lines deleted)], {path: status letter}) for base..head, renames under the new path;
    a renamed file's old path is in the statuses too, as deleted."""
    rows = []
    fields = git(wt, "diff", "--numstat", "-z", "-M", f"{base}..{head}").split("\0")
    while len(fields) > 1:
        a, d, p = fields.pop(0).split("\t", 2)
        if not p:  # rename: the old path, then the new one
            p = fields[1]
            del fields[:2]
        rows.append((p, 0 if a == "-" else int(a), 0 if d == "-" else int(d)))
    status = {}
    fields = git(wt, "diff", "--name-status", "-z", "-M", f"{base}..{head}").split("\0")
    while len(fields) > 1:
        s = fields.pop(0)[0]
        if s in "RC":
            if s == "R":
                status[fields[0]] = "D"
            del fields[0]
        status[fields.pop(0)] = s
    return rows, status


def parse(kind, text):
    """Counts from a test runner's summary; None when nothing can be read."""
    tail = COLOUR.sub("", text[-6000:])
    if kind == "pytest":
        m = re.findall(r"^(?:=+ )?((?:\d+ \w+|no tests ran).*?) in [\d.]+s", tail, re.M)
        if not m:
            return None
        c = {k: 0 for k in ("passed", "failed", "error", "skipped")}
        for n, k in re.findall(r"(\d+) (passed|failed|errors?|skipped)", m[-1]):
            c["error" if k.startswith("error") else k] += int(n)
        return c
    if kind == "vitest":
        plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
        found = re.findall(r"^\s*Tests\s+(.*?)\((\d+)\)\s*$", plain, re.M)
        if not found:
            return None
        c = {k: 0 for k in ("passed", "failed", "error", "skipped")}
        for n, k in re.findall(r"(\d+) (passed|failed|skipped)", found[-1][0]):
            c[k] += int(n)
        e = (re.findall(r"^\s*Errors\s+(\d+)", plain, re.M) or [None])[-1]
        c["error"] = int(e) if e else 0
        return c
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    c = {k: 0 for k in ("passed", "failed", "error", "skipped")}
    if kind == "cargo":
        found = re.findall(r"^test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", plain, re.M)
        if not found:
            return None
        for p_, f_, i_ in found:
            c["passed"] += int(p_)
            c["failed"] += int(f_)
            c["skipped"] += int(i_)
        return c
    if kind == "go":
        for k, mark in (("passed", "PASS"), ("failed", "FAIL"), ("skipped", "SKIP")):
            c[k] = len(re.findall(rf"^\s*--- {mark}: ", plain, re.M))
        if not sum(c.values()) and not re.search(r"^(ok|FAIL|\?)\s", plain, re.M):
            return None
        return c
    if kind == "exunit":
        found = re.findall(r"^(?:\d+ doctests?, )?(\d+) tests?, (\d+) failures?(?:, (\d+) (?:skipped|excluded))?",
                           plain, re.M)
        if not found:
            return None
        n, f_, sk = found[-1]
        c["failed"], c["skipped"] = int(f_), int(sk or 0)
        c["passed"] = int(n) - c["failed"] - c["skipped"]
        return c
    if kind == "jest":
        found = re.findall(r"^Tests:\s+(.*?)\d+ total", plain, re.M)
        if not found:
            return None
        for n, k in re.findall(r"(\d+) (passed|failed|skipped|todo)", found[-1]):
            c["skipped" if k == "todo" else k] += int(n)
        return c
    return {}


def log_path(out, r):
    """A base run's log never shares the head run's file, even when both have the same name."""
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", r["name"]).strip("-")
    return os.path.join(out, "facts", f"{name}.log" if r.get("tree", "head") == "head" else f"{name}.base.log")


def run_one(plan, r, lock):
    """Runs one fact under cap.sh while holding the lock, writes its log, and returns the result: rc,
    seconds, counts and broken (no summary line or no tests collected) when the run has a parser."""
    wt, out = plan["worktree"], plan["out"]
    log = log_path(out, r)
    cwd = os.path.join(wt, r.get("cwd", "") or "")
    env = dict(os.environ, H0_CAP_LOG=os.path.join(out, "cap.log"),
               H0_CAP_TIMEOUT=str(r.get("timeout", 1200)))
    cmd = [os.path.join(H0, "scripts", "cap.sh"), "-C", cwd, "bash", "-c", r["cmd"]]
    t0 = time.time()
    with open(lock, "w", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    secs = round(time.time() - t0)
    text = p.stdout + ("\n--- stderr ---\n" + p.stderr if p.stderr else "")
    with open(log, "w", encoding="utf-8") as f:
        f.write(f"$ (cd {cwd} && {r['cmd']})\n# tree: {r.get('tree', 'head')}, rc={p.returncode}, {secs}s\n\n{text}")
    kind = r.get("parse", "rc")
    counts = parse(kind, text)
    broken = None
    if kind in PARSERS:
        if counts is None:
            broken = "no summary line in the output"
        elif sum(counts.values()) == 0:
            broken = "no tests collected"
    return {"name": r["name"], "tree": r.get("tree", "head"), "cmd": r["cmd"], "cwd": r.get("cwd", ""),
            "rc": p.returncode, "secs": secs, "counts": counts, "broken": broken,
            "log": os.path.relpath(log, out)}


def local_files(wt, paths, status):
    """{path: (bytes, mode)} of the files the worktree holds untracked at paths the change deleted (an ignored
    .env it stopped tracking): the swap to base writes over them and the restore removes them, so they are put
    back after it."""
    kept = {}
    for p in paths:
        full = os.path.join(wt, p)
        if status.get(p) == "D" and os.path.isfile(full) and not os.path.islink(full):
            with open(full, "rb") as f:
                kept[p] = (f.read(), os.stat(full).st_mode)
    return kept


def swap_to_base(wt, base, paths, status):
    """Puts the paths back to base in the worktree: a file the change added (or renamed to) is removed."""
    for p in paths:
        if status.get(p) in ("A", "R", "C"):
            full = os.path.join(wt, p)
            if os.path.exists(full):
                os.remove(full)
        else:
            git(wt, "checkout", base, "--", p)


def restore(wt, head, paths, status, kept=None):
    """Checks the paths out at head again (a file the change deleted is removed again, and the worktree's own
    file there from `kept` is written back); returns their git status, empty when the restore is clean."""
    kept = kept or {}
    gone = [p for p in paths if status.get(p) == "D"]
    if gone:
        git(wt, "rm", "-q", "-f", "--ignore-unmatch", "--", *gone)
    for p, (data, mode) in kept.items():
        os.makedirs(os.path.dirname(os.path.join(wt, p)), exist_ok=True)
        with open(os.path.join(wt, p), "wb") as f:
            f.write(data)
        os.chmod(os.path.join(wt, p), mode)
    there = [p for p in paths if p not in gone]
    if there:
        git(wt, "checkout", head, "--", *there)
    check = [p for p in paths if p not in kept]
    return git(wt, "status", "--porcelain", "--", *check).strip() if check else ""


@contextlib.contextmanager
def unwind_on_stop():
    """SIGTERM and SIGHUP raise SystemExit(128 + the signal) while it runs (main thread only, one
    signal: the next one kills), so a base window stopped mid-way unwinds through its restore
    instead of dying with the worktree left at base."""
    def stop(signum, _frame):
        signal.signal(signum, signal.SIG_DFL)
        raise SystemExit(128 + signum)

    if threading.current_thread() is not threading.main_thread():
        yield
        return
    old = {sg: signal.signal(sg, stop) for sg in STOP_SIGNALS}
    try:
        yield
    finally:
        for sg, h in old.items():
            signal.signal(sg, h)


def main(plan_path):
    """Runs the plan's facts and writes facts.json and facts.md under its out folder, then prints facts.md's path.
    Runs nothing when the worktree is not at head or has uncommitted changes, and says so."""
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    wt, out, head, base = plan["worktree"], plan["out"], plan["head"], plan["base"]
    os.makedirs(os.path.join(out, "facts"), exist_ok=True)
    lock = os.path.join(out, ".testlock")
    globs = plan.get("test_globs") or DEFAULT_GLOBS
    facts = {"head": head, "base": base, "worktree": wt, "started": time.strftime("%Y-%m-%d %H:%M:%S")}

    at = git(wt, "rev-parse", "HEAD").strip()
    facts["worktree_at_head"] = at.startswith(head) or head.startswith(at)
    dirty = git(wt, "status", "--porcelain", "--untracked-files=no").strip()
    rows, status = changes(wt, base, head)
    tests = [p for p, _, _ in rows if is_test(p, globs)]
    prod = [p for p, _, _ in rows if not is_test(p, globs)]
    swapped = [p for p in status if not is_test(p, globs)]
    facts["diff"] = {
        "files": len(rows),
        "added": sum(a for _, a, _ in rows), "deleted": sum(d for _, _, d in rows),
        "test_lines_added": sum(a for p, a, _ in rows if p in tests),
        "prod_lines_added": sum(a for p, a, _ in rows if p not in tests),
        "new_files": sorted(p for p, s in status.items() if s == "A"),
        "test_files": tests, "prod_files": prod,
    }

    guard = subprocess.run([sys.executable, "-I", os.path.join(H0, "scripts", "diff_guard.py"), wt, base,
                            "--head", head] + (["--profile", plan["profile"]] if plan.get("profile") else [])
                           + ["--json", os.path.join(out, "facts", "diff_guard.json")],
                           capture_output=True, text=True, check=False)
    write_file(os.path.join(out, "facts", "diff_guard.md"), guard.stdout + guard.stderr)
    facts["diff_guard"] = {"rc": guard.returncode, "log": "facts/diff_guard.md"}

    # h0-check: boundary rules (new violations only) in its own scratch worktree, never the review one
    common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    main_repo = os.path.dirname(common)
    chk = subprocess.run([sys.executable, "-I", os.path.join(H0, "scripts", "h0-check.py"), head, "--base", base,
                          "--repo", main_repo, "--wt", wt.rstrip("/") + "-check"], capture_output=True, text=True, check=False)
    write_file(os.path.join(out, "facts", "h0-check.md"), chk.stdout + chk.stderr)
    facts["h0_check"] = {"rc": chk.returncode, "log": "facts/h0-check.md",
                         "breaks": [l for l in chk.stdout.splitlines() if l.startswith(("BREAKS", "ERROR"))]}

    results = []
    if not facts["worktree_at_head"] or dirty:
        facts["refused"] = (f"worktree at {at[:10]}, not head {head[:10]}" if not facts["worktree_at_head"]
                            else "worktree has uncommitted changes")
    else:
        runs = plan.get("runs", [])
        for r in [r for r in runs if r.get("tree", "head") == "head"]:
            results.append(run_one(plan, r, lock))
        base_runs = [r for r in runs if r.get("tree") == "base"]
        if base_runs:
            with unwind_on_stop():
                try:
                    with open(lock, "w", encoding="utf-8") as lf:  # nobody tests while the tree is at base
                        fcntl.flock(lf, fcntl.LOCK_EX)
                        kept = local_files(wt, swapped, status)
                        swap_to_base(wt, base, swapped, status)
                    for r in base_runs:
                        results.append(run_one(plan, r, lock))
                finally:
                    with open(lock, "w", encoding="utf-8") as lf:
                        fcntl.flock(lf, fcntl.LOCK_EX)
                        left = restore(wt, head, swapped, status, kept)
            facts["restored"] = not left
            if left:
                facts["restore_left"] = left
    facts["runs"] = results
    facts["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_file(os.path.join(out, "facts.json"), json.dumps(facts, indent=1))
    write_md(facts, out)
    print(os.path.join(out, "facts.md"))


def write_md(f, out):
    """Writes facts.md: the diff, diff_guard and h0-check pointers and one table row per run; no verdicts."""
    d = f["diff"]
    lines = ["# Facts (phase 0, no model)", "",
             (f"Head `{f['head'][:10]}`, base `{f['base'][:10]}`, worktree `{f['worktree']}`;"
             f" {f['started']} → {f['finished']}. Counts and logs only: no verdicts. BROKEN = re-run it yourself."), ""]
    if f.get("refused"):
        lines += [f"**Not run:** {f['refused']}. Every run below is missing; do them the normal way.", ""]
    lines += ["## Diff", "",
              (f"{d['files']} files, +{d['added']} −{d['deleted']}; production +{d['prod_lines_added']},"
              f" tests +{d['test_lines_added']}; {len(d['new_files'])} new files."), "",
              "Test files changed: " + (", ".join(f"`{p}`" for p in d["test_files"]) or "none"), "",
              f"diff_guard: `{f['diff_guard']['log']}` (candidates for triage, not findings).", "",
              "Boundary rules (h0-check, violations the change adds): "
              + ("; ".join(f"`{b}`" for b in f["h0_check"]["breaks"]) or "none")
              + f" (`{f['h0_check']['log']}`).", "",
              "## Runs", "", "| run | tree | rc | passed | failed | error | skipped | secs | state | log |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in f["runs"]:
        c = r["counts"] or {}
        state = f"BROKEN: {r['broken']}" if r["broken"] else "ok"
        lines.append(f"| {r['name']} | {r['tree']} | {r['rc']} | {c.get('passed', '-')} | {c.get('failed', '-')}"
                     f" | {c.get('error', '-')} | {c.get('skipped', '-')} | {r['secs']} | {state} | `{r['log']}` |")
    if any(r["tree"] == "base" for r in f["runs"]):
        lines += ["", "Base runs: changed production files at base, the change's tests at head. A test that"
                  " **passes** there proves nothing; one that errors on import (a module the change adds) is"
                  " expected. Restore to head: " + ("checked clean." if f.get("restored") else
                                                     f"**NOT clean**: {f.get('restore_left')}")]
    write_file(os.path.join(out, "facts.md"), "\n".join(lines) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
