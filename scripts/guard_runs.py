"""Guard removals run in parallel: each guard removed in its own test process, the files on disk untouched.

    python3 -I guard_runs.py <worktree> <guards.json> --out DIR --cmd "<targeted test command>"
        [--env "KEY=VALUE with {db} {slot}"]... [--db NAME] [--jobs 2] [--no-confirm] [--no-cap] [--timeout 900]

guards.json: [{"id": "G1", "file": "<path in the worktree>", "old": "<exact text, once in the file>",
               "new": "<replacement, often empty>", "tests": ["<test ids for --cmd>"], "why": "..."}]
Python files only. A pytest plugin (guard_switch/h0_guard_switch.py) swaps `old` for `new` in memory
when the module is imported, so nothing is written to the worktree and nothing can reach a commit.
Each process gets its own slot (--env templates, e.g. a database name ending in {slot}, so parallel
runs never share a test database). A baseline run of all the tests without any guard removed runs
alongside. Survivors are rerun one at a time before they count.

Result per guard: killed (a test failed: the guard is tested), survived (every test passed with the
guard gone), not reached (the tests never imported its module), unclear (baseline red, a survivor
the rerun killed, a pass while a test ran the guarded module in a Python subprocess, which the
in-memory removal can't reach, or a run error), invalid (bad spec). Writes <out>/results.json
and results.md, prints results.md. Exit 0 when it ran, 2 on usage errors.
"""

import argparse
import concurrent.futures
import json
import os
import pathlib
import queue
import shlex
import subprocess
import sys
import time

H0 = pathlib.Path(__file__).resolve().parent
SWITCH = H0 / "guard_switch"
CAP = H0 / "cap.sh"
SUBPROCESS = ("a test ran the guarded module in a Python subprocess, which sees the file as it is"
              " on disk: remove the guard by hand in a copy to tell")


def problems(guard, wt, seen):
    """Why a guard spec can't run (id, file, tests, old text not found exactly once), else None."""
    if not guard.get("id") or guard["id"] in seen:
        return "missing or repeated id"
    path = wt / guard.get("file", "")
    if not guard.get("file") or not path.is_file() or path.suffix != ".py":
        return "file missing or not Python"
    if not guard.get("tests"):
        return "no tests"
    count = path.read_text(encoding="utf-8").count(guard.get("old") or "\0")
    return None if count == 1 else f"old text found {count} times"


def line_of(guard, wt):
    """The line in its file where the guard's old text starts."""
    text = (wt / guard["file"]).read_text(encoding="utf-8")
    return text[: text.index(guard["old"])].count("\n") + 1


def slot_env(templates, db, slot):
    """The environment for one slot: each KEY=VALUE template with {db} and {slot} filled in."""
    env = {}
    for t in templates:
        key, _, value = t.partition("=")
        env[key] = value.format(db=db or "", slot=slot)
    return env


class Runner:
    """Runs test commands in parallel, each in its own slot, logging each run to <out>/<name>.log."""
    def __init__(self, args, wt, out):
        self.args, self.wt, self.out = args, wt, out
        self.slots = queue.Queue()
        for s in range(1, args.jobs + 1):
            self.slots.put(s)

    def command(self, tests):
        """The test command for these tests, under cap.sh unless --no-cap or it is missing."""
        cmd = shlex.split(self.args.cmd) + list(tests)
        if CAP.exists() and not self.args.no_cap:
            cmd = [str(CAP), *cmd]
        return cmd

    def env(self, gid, slot):
        """The run's environment: the slot's values, the guard switch on the path, and for a guard its id and spec."""
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        env.update(slot_env(self.args.env, self.args.db, slot))
        env["PYTHONPATH"] = os.pathsep.join(p for p in (str(SWITCH), env.get("PYTHONPATH", "")) if p)
        if gid:
            env.update(H0_GUARD=gid, H0_GUARD_SPEC=str(self.out / "guards-spec.json"), H0_GUARD_OUT=str(self.out))
            env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + " -p h0_guard_switch").strip()
        return env

    def run(self, gid, tests, name):
        """Runs the tests in a free slot, guard gid removed when given; {rc (or "timeout"), seconds, log}."""
        slot = self.slots.get()
        try:
            start = time.monotonic()
            with open(self.out / f"{name}.log", "w", encoding="utf-8") as log:
                try:
                    r = subprocess.run(self.command(tests), cwd=self.wt, env=self.env(gid, slot), stdout=log,
                                       stderr=subprocess.STDOUT, timeout=self.args.timeout, check=False)
                    rc = r.returncode
                except subprocess.TimeoutExpired:
                    rc = "timeout"
            return {"rc": rc, "seconds": round(time.monotonic() - start), "log": f"{name}.log"}
        finally:
            self.slots.put(slot)


def verdict(run, applied):
    """What a run says about its guard: killed, survived, not reached or unclear (applied: the removal took effect)."""
    if run["rc"] == 1 and applied:
        return "killed"
    if run["rc"] == 0:
        return "survived" if applied else "not reached"
    if run["rc"] in (1, 5) and not applied:
        return "not reached"
    return "unclear"


def run_all(runner, guards):
    """Runs the baseline and every guard in parallel; (baseline run, {guard id: run})."""
    all_tests = sorted({t for g in guards for t in g["tests"]})
    with concurrent.futures.ThreadPoolExecutor(max_workers=runner.args.jobs) as pool:
        base = pool.submit(runner.run, None, all_tests, "baseline")
        futures = {g["id"]: pool.submit(runner.run, g["id"], g["tests"], g["id"]) for g in guards}
        runs = {gid: f.result() for gid, f in futures.items()}
        return base.result(), runs


def confirm(runner, guards, rows):
    """Reruns each survivor alone; one the rerun kills becomes unclear."""
    for g in guards:
        row = rows[g["id"]]
        if row["result"] != "survived":
            continue
        (runner.out / f"{g['id']}.applied").unlink(missing_ok=True)
        again = runner.run(g["id"], g["tests"], f"{g['id']}-rerun")
        row["rerun"] = again
        if verdict(again, (runner.out / f"{g['id']}.applied").exists()) != "survived":
            row["result"], row["note"] = "unclear", "survived in parallel, not when rerun alone"


def results(runner, guards):
    """Runs everything and gives each guard its result; (baseline run, result rows)."""
    for g in guards:
        (runner.out / f"{g['id']}.applied").unlink(missing_ok=True)
        (runner.out / f"{g['id']}.subprocess").unlink(missing_ok=True)
    base, runs = run_all(runner, guards)
    rows = {}
    for g in guards:
        run = runs[g["id"]]
        row = {"id": g["id"], "file": g["file"], "line": line_of(g, runner.wt), "why": g.get("why", ""),
               "tests": g["tests"], **run, "result": verdict(run, (runner.out / f"{g['id']}.applied").exists())}
        if base["rc"] != 0 and row["result"] == "killed":
            row["result"], row["note"] = "unclear", "baseline red: a test fails with no guard removed"
        if row["result"] == "survived" and (runner.out / f"{g['id']}.subprocess").exists():
            row["result"], row["note"] = "unclear", SUBPROCESS
        rows[g["id"]] = row
    if not runner.args.no_confirm:
        confirm(runner, guards, rows)
    return base, list(rows.values())


def markdown(base, rows):
    """results.md: the baseline line and one table row per guard."""
    lines = [f"Baseline (no guard removed): rc {base['rc']}, {base['seconds']} s ({base['log']})", "",
             "| id | where | result | tests | seconds | log | note |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        where = f"`{r['file']}:{r['line']}`" if r.get("file") else ""
        lines.append(f"| {r['id']} | {where} | **{r['result']}** | {len(r.get('tests', []))} | {r.get('seconds', '')} "
                     f"| {r.get('log', '')} | {r.get('note') or r.get('why', '')} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    """Command line entry: checks the specs, runs the guards, writes results.json and results.md, prints the latter."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("worktree")
    p.add_argument("guards")
    p.add_argument("--out", required=True)
    p.add_argument("--cmd", required=True)
    p.add_argument("--env", action="append", default=[])
    p.add_argument("--db")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--no-confirm", action="store_true")
    p.add_argument("--no-cap", action="store_true")
    args = p.parse_args(argv)
    wt, out = pathlib.Path(args.worktree).resolve(), pathlib.Path(args.out).resolve()
    with open(args.guards, encoding="utf-8") as f:
        spec = json.load(f)
    out.mkdir(parents=True, exist_ok=True)
    invalid, guards, seen = {}, [], set()
    for g in spec:
        why = problems(g, wt, seen)
        seen.add(g.get("id"))
        if why:
            invalid[g.get("id") or "?"] = why
        else:
            guards.append(g)
    switch = {g["id"]: {"file": str(wt / g["file"]), "old": g["old"], "new": g.get("new", "")} for g in guards}
    (out / "guards-spec.json").write_text(json.dumps(switch, indent=1), encoding="utf-8")
    base, rows = results(Runner(args, wt, out), guards) if guards else ({"rc": None, "seconds": 0, "log": "-"}, [])
    rows += [{"id": gid, "result": "invalid", "note": why} for gid, why in invalid.items()]
    (out / "results.json").write_text(json.dumps({"baseline": base, "guards": rows}, indent=1), encoding="utf-8")
    md = markdown(base, rows)
    (out / "results.md").write_text(md, encoding="utf-8")
    sys.stdout.write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
