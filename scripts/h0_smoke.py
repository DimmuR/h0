"""h0 smoke run: one made-up task through the lean flow on a tiny project, to see that every stage,
script, state file, the queue and cleanup still work after a round of h0 changes. Never a quality number.

    python3 -I h0-smoke.py [--root <smoke repo>] reset|run|status|check|stop

The smoke repo (default ~/workspace/h0-smoke) is a git repo with the tag `smoke-base`, an h0 profile in
its _h0_context, and `smoke/fixture/` (the pristine work folder and queue config). Everything this
script deletes lies inside that repo or its worktrees folder (<repo>-worktrees); any other path is refused.

    reset    the task's queue entry, worktrees, branches, tags and task folder go; main back to smoke-base;
             the fixture's work folder and queue/stages.json restored. Refused while its run is going
    run      reset, then `h0-queue.py add T-01 --target handover --limit 1M`; when the machine's queue
             service is not serving the project, a background `drain --only <task>` runs it
             (log: <ctx>/logs/smoke-drain.log)
    status   where the run is: each lean stage's state, minutes and tokens, the running stage, the drain
    check    one PASS/FAIL line per check (stages done, files written, branch tests pass, budgets kept,
             nothing left running, main untouched); exit 1 on any FAIL
    stop     stops the drain this script started (SIGTERM: the running stage stops, the task stays ready)
"""

import argparse
import contextlib
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import h0_platform
import h0_qbase

DEFAULT_ROOT = Path.home() / "workspace" / "h0-smoke"
FIXTURE = Path("smoke") / "fixture"
BASE_TAG = "smoke-base"
ROADMAP_ID = "T-01"
TARGET = "handover"
LIMIT = "1M"
LEAN = ("refine", "implement", "self-check", "handover")
TEST_CMD = ["python3", "-m", "pytest", "-p", "no:cacheprovider"]
QUEUE = [sys.executable, "-I", str(SCRIPTS / "h0-queue.py")]
TASK_CLI = [sys.executable, "-I", str(SCRIPTS / "h0-task.py")]
STATE = Path("logs") / "smoke-run.json"
DRAIN_LOG = Path("logs") / "smoke-drain.log"


class Refused(Exception):
    """A smoke command that can't run now, or would touch a path outside the smoke repo."""


class Smoke:
    """The smoke repo: its context, its worktrees folder and the fixture's work folder and task."""
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.ctx = self.root / "_h0_context"
        self.wt_root = self.root.parent / f"{self.root.name}-worktrees"
        self._verify()
        self.work, self.task = fixture_ids(self.root / FIXTURE)

    def _verify(self):
        """Refuses a root that isn't the smoke repo: a main checkout with the fixture, a profile and tag smoke-base."""
        if not (self.root / ".git").is_dir():
            raise Refused(f"{self.root} is not a git repository's main checkout")
        if not (self.root / FIXTURE / "work").is_dir() or not (self.ctx / "project" / "profile.md").is_file():
            raise Refused(f"{self.root} is not the smoke repo (needs {FIXTURE}/work and _h0_context/project/profile.md)")
        if self.git("rev-parse", "-q", "--verify", f"refs/tags/{BASE_TAG}", check=False).returncode:
            raise Refused(f"{self.root} has no tag {BASE_TAG}")

    def inside(self, path):
        """Whether the path lies in the smoke repo or its worktrees folder."""
        p = Path(path).resolve()
        return any(p == top or top in p.parents for top in (self.root, self.wt_root))

    def guard(self, path):
        """The path, refused when it lies outside the smoke repo and its worktrees folder."""
        if not self.inside(path):
            raise Refused(f"refusing to touch {path}: outside {self.root} and {self.wt_root}")
        return Path(path)

    def git(self, *args, check=True):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=check)

    def queue(self, *args):
        """The finished h0-queue.py run on the smoke context; never raises on its exit code."""
        return subprocess.run([*QUEUE, "--ctx", str(self.ctx), *args], capture_output=True, text=True, check=False)

    def task_info(self):
        """The smoke task as `h0-task.py show --json` prints it, or None when there is none."""
        r = subprocess.run([*TASK_CLI, "--ctx", str(self.ctx), "show", self.task, "--json"],
                           capture_output=True, text=True, check=False)
        if r.returncode:
            return None
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            return None

    def state(self):
        """The run state this script saved (start time, drain pid); {} without one."""
        return h0_qbase.read_json(str(self.ctx / STATE), {}) or {}


def fixture_ids(fixture):
    """(work folder, task id) of the fixture roadmap's T-01 entry; refuses a fixture without one."""
    roadmaps = sorted((fixture / "work").glob("*/roadmap.md"))
    if not roadmaps:
        raise Refused(f"no roadmap under {fixture / 'work'}")
    text = roadmaps[0].read_text(encoding="utf-8")
    m = re.search(rf"^id: {re.escape(ROADMAP_ID)}\n(?:.*\n)*?change_id: (\S+)", text, re.M)
    if not m:
        raise Refused(f"{roadmaps[0]} has no {ROADMAP_ID} with a change_id")
    return roadmaps[0].parent.name, m.group(1)


def drain_alive(state):
    """Whether the drain this script started still runs; a reused pid that isn't a drain doesn't count."""
    pid = state.get("drain_pid")
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        cmdline = next((cmd for p, _, _, _, cmd in h0_platform.procs() if p == pid), "")
    return "drain" in cmdline


def owned(name, task):
    """Whether a branch, tag or folder name belongs to the task's h0 run."""
    return name == f"h0/{task}" or name.startswith((f"h0/{task}-", f"h0/{task}/", f"h0-{task}"))


def remove_worktrees(s):
    """Removes the task's worktrees, never the main checkout; what it removed."""
    done = []
    blocks = s.git("worktree", "list", "--porcelain").stdout.strip().split("\n\n")
    for block in blocks:
        fields = dict(ln.split(" ", 1) for ln in block.splitlines() if " " in ln)
        path = Path(fields.get("worktree", ""))
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        if path.resolve() == s.root or not (owned(branch, s.task) or owned(path.name, s.task)):
            continue
        s.guard(path)
        s.git("worktree", "remove", "--force", str(path), check=False)
        if path.exists():
            shutil.rmtree(s.guard(path))
        done.append(f"worktree {path}")
    s.git("worktree", "prune")
    return done


def remove_refs(s):
    """Deletes the task's branches and tags; what it deleted."""
    done = []
    for kind, flag in (("heads", "-D"), ("tags", "-d")):
        names = s.git("for-each-ref", "--format=%(refname:short)", f"refs/{kind}").stdout.split()
        for name in names:
            if owned(name, s.task):
                s.git("tag" if kind == "tags" else "branch", flag, name)
                done.append(f"{'tag' if kind == 'tags' else 'branch'} {name}")
    return done


def restore_ctx(s):
    """Deletes the task folder, restores the work folder and queue/stages.json from the fixture and drops
    the run state; what it did."""
    done = []
    for d in sorted(set(s.ctx.glob(f"work/*/tasks/{s.task}")) | set(s.ctx.glob(f"tasks/{s.task}"))):
        shutil.rmtree(s.guard(d))
        done.append(f"task folder {d}")
    work = s.guard(s.ctx / "work" / s.work)
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(s.root / FIXTURE / "work" / s.work, work)
    done.append(f"work folder {work} from the fixture")
    stages = s.root / FIXTURE / "queue" / "stages.json"
    if stages.is_file():
        (s.ctx / "queue").mkdir(exist_ok=True)
        shutil.copyfile(stages, s.guard(s.ctx / "queue" / "stages.json"))
        done.append("queue/stages.json from the fixture")
    state = s.guard(s.ctx / STATE)
    if state.exists():
        state.unlink()
    return done


def reset(s, out=print):
    """Back to the fixture: queue entry, worktrees, branches, tags, task folder gone; main reset to smoke-base.
    Refuses while the run is going."""
    info = s.task_info()
    if drain_alive(s.state()) or (info and info.get("status") == "running"):
        raise Refused("the smoke run is going (a stage runs or its drain is alive): `h0-smoke.py stop` first")
    done = []
    r = s.queue("remove", s.task)
    if not r.returncode:
        done.append("queue entry")
    s.git("checkout", "-q", "-f", "main")
    done += remove_worktrees(s)
    done += remove_refs(s)
    s.git("reset", "-q", "--hard", BASE_TAG)
    s.git("clean", "-q", "-fd")
    done += restore_ctx(s)
    for line in done:
        out(f"reset: {line}")
    out(f"reset: main at {BASE_TAG}, task {s.task} gone")


def served(s):
    """Whether the machine's queue service is running and serves the smoke project."""
    r = s.queue("machine", "--json")
    try:
        m = json.loads(r.stdout)
    except json.JSONDecodeError:
        return False
    mine = any(Path(p.get("ctx", "")).resolve() == s.ctx and p.get("served") for p in m.get("projects", []))
    return (m.get("service") or {}).get("state") == "running" and mine


def start_drain(s):
    """Starts a detached drain of the smoke task alone, logging to smoke-drain.log; its pid."""
    log_path = s.ctx / DRAIN_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [*QUEUE, "--ctx", str(s.ctx), "drain", "--only", s.task]
    with log_path.open("a", encoding="utf-8") as log:
        p = subprocess.Popen([*h0_platform.keep_awake_prefix(), *cmd], cwd=str(s.root), stdout=log,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return p.pid


def run(s, out=print, drain=None):
    """Resets, queues the task up to handover with its limit, and starts a drain unless the machine's queue
    serves the project. Saves the run state; refuses when the add fails."""
    reset(s, out)
    r = s.queue("add", ROADMAP_ID, "--target", TARGET, "--limit", LIMIT)
    out(r.stdout.rstrip())
    if r.returncode:
        raise Refused(f"h0-queue.py add failed: {r.stderr.strip() or r.stdout.strip()}")
    state = {"started": h0_qbase.ts(), "task": s.task, "drain_pid": None}
    if drain is None:
        drain = not served(s)
    if drain:
        state["drain_pid"] = start_drain(s)
        out(f"run: drain started (pid {state['drain_pid']}, log {s.ctx / DRAIN_LOG})")
    else:
        out("run: the machine's queue serves the project; it picks the task up on its next tick")
    h0_qbase.write_json(str(s.ctx / STATE), state)


def stop(s, out=print):
    """Sends SIGTERM to the drain's process group, when this script's drain is running."""
    state = s.state()
    if not drain_alive(state):
        out("stop: no drain of this script is running")
        return
    os.killpg(state["drain_pid"], signal.SIGTERM)
    out(f"stop: SIGTERM to drain {state['drain_pid']} (the running stage stops, the task stays ready)")


def stage_models(s, since):
    """{stage: models} the task's stage runs since `since` used, from metrics/stage-runs.jsonl."""
    models = {}
    path = s.ctx / "metrics" / "stage-runs.jsonl"
    if not path.is_file():
        return models
    with path.open(encoding="utf-8") as f:
        for ln in f:
            with contextlib.suppress(json.JSONDecodeError):
                row = json.loads(ln)
                if row.get("task") == s.task and (row.get("start") or "") >= (since or ""):
                    base = h0_qbase.base_of(row.get("stage") or "")
                    models.setdefault(base, set()).add(row.get("model") or "?")
    return {k: ",".join(sorted(v)) for k, v in models.items()}


def fmt_tokens(n):
    """Tokens as 1.23M from 100k on, else as 80k; "-" for None."""
    return "-" if n is None else f"{n / 1e6:.2f}M" if n >= 1e5 else f"{n / 1e3:.0f}k"


def stage_line(row, models):
    """One stage's status line: state, runs, minutes, tokens and model."""
    mins = sum(r.get("minutes") or 0 for r in row["runs"])
    return (f"{row['stage']:<11} {row['state']:<8} runs {len(row['runs'])}  {mins:5.1f} min  "
            f"{fmt_tokens(row.get('spent') or row.get('tokens')):>6}  model {models.get(row['stage'], '-')}")


def status(s, out=print):
    """Prints where the run is: each stage, the running one, totals, the drain and any block."""
    info = s.task_info()
    state = s.state()
    if not info:
        out(f"status: no task {s.task} (not run since the last reset)")
        return
    out(f"task {s.task}: stage {info['stage']}, status {info['status']}, target {info['target']}")
    models = stage_models(s, state.get("started"))
    for row in info["ladder"]:
        out("  " + stage_line(row, models))
    lock = info.get("lock") or {}
    if lock:
        out(f"  running: {lock.get('stage')} since {lock.get('since') or lock.get('at')}")
    totals = info.get("totals") or {}
    out(f"  total: {fmt_tokens(totals.get('tokens'))} tokens, {totals.get('minutes') or 0:.1f} min of stages"
        f"{', started ' + state['started'] if state.get('started') else ''}")
    if state.get("drain_pid"):
        out(f"  drain {state['drain_pid']}: {'running' if drain_alive(state) else 'ended'} ({s.ctx / DRAIN_LOG})")
    if info.get("block"):
        out(f"  blocked: {json.dumps(info['block'], ensure_ascii=False)[:300]}")


def check_stages(info, models):
    """(ok, name, detail) per lean stage being done, then for the task at its target and waiting for the user."""
    by = {row["stage"]: row for row in info["ladder"]}
    for stage in LEAN:
        row = by.get(stage)
        if not row:
            yield False, f"stage {stage}", "not on the task's ladder"
            continue
        yield row["state"] == "done", f"stage {stage}", stage_line(row, models).split(None, 1)[1]
    ok = info["stage"] == TARGET and info["status"] == "waiting:user" and not info.get("block")
    yield ok, "target reached", f"stage {info['stage']}, status {info['status']}"


def check_files(d):
    """(ok, name, detail) per file the run should leave, non-empty, in the task folder."""
    wanted = ["task.md", "self-check/r*/report.md", "handover.md", "report.html"]
    for pattern in wanted:
        hits = [p for p in d.glob(pattern) if p.is_file() and p.stat().st_size]
        yield bool(hits), f"file {pattern}", ", ".join(str(p.relative_to(d)) for p in hits) or "missing or empty"


def branch_tests(s, branch):
    """(passed, last output line) of the test command run on an exported copy of the branch."""
    with tempfile.TemporaryDirectory(prefix="h0-smoke-check-") as tmp:
        tar = Path(tmp) / "src.tar"
        s.git("archive", "--format=tar", "-o", str(tar), branch)
        dest = Path(tmp) / "src"
        with tarfile.open(tar) as t:
            t.extractall(dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        r = subprocess.run(TEST_CMD, cwd=str(dest), capture_output=True, text=True, timeout=600, check=False)
    last = (r.stdout.strip().splitlines() or ["no output"])[-1]
    return r.returncode == 0, last


def check_branch(s, info):
    """(ok, name, detail) for the branch having commits, its tests passing and main still at smoke-base."""
    branch = info.get("branch") or f"h0/{s.task}"
    if s.git("rev-parse", "-q", "--verify", f"refs/heads/{branch}", check=False).returncode:
        yield False, "branch", f"{branch} does not exist"
        return
    ahead = s.git("rev-list", "--count", f"{BASE_TAG}..{branch}").stdout.strip()
    yield ahead != "0", "branch commits", f"{branch}: {ahead} commit(s) on top of {BASE_TAG}"
    ok, last = branch_tests(s, branch)
    yield ok, "branch tests", last
    main = s.git("rev-parse", "main").stdout.strip()
    base = s.git("rev-parse", f"{BASE_TAG}^{{commit}}").stdout.strip()
    yield main == base, "main untouched", "main is still smoke-base" if main == base else f"main moved to {main[:10]}"


def check_budgets(s, info):
    """(ok, name, detail) per stage keeping its budget or per-run cap, then for the task's limit."""
    cfg = h0_qbase.load_config(str(s.ctx))
    for row in info["ladder"]:
        if not row["runs"]:
            continue
        if row.get("budget"):
            yield row["spent"] <= row["budget"], f"budget {row['stage']}", \
                f"{fmt_tokens(row['spent'])} of {fmt_tokens(row['budget'])}"
            continue
        cap = h0_qbase.stage_conf(cfg, info["kind"], row["stage"])["cap"]
        worst = max((r.get("tokens") or 0) for r in row["runs"])
        yield worst <= cap, f"budget {row['stage']}", f"largest run {fmt_tokens(worst)}, per-run cap {fmt_tokens(cap)}"
    limit = (info.get("limit") or {}).get("tokens")
    total = (info.get("totals") or {}).get("tokens") or 0
    if limit:
        yield total <= limit, "task limit", f"{fmt_tokens(total)} of {fmt_tokens(limit)}"


def check_cleanup(s, info):
    """(ok, name, detail) for no process left in the worktree, the drain ended and the lock released."""
    r = subprocess.run([*TASK_CLI, "--ctx", str(s.ctx), "leftovers", s.task], capture_output=True, text=True, check=False)
    left = r.stdout.strip()
    yield r.returncode == 0 and not left, "no leftovers", left[:200] or "no process left in the task's worktree"
    state = s.state()
    alive = drain_alive(state)
    yield not alive, "drain ended", f"drain {state.get('drain_pid')} still running" if alive else "nothing left running"
    yield not info.get("lock"), "lock released", json.dumps(info.get("lock")) if info.get("lock") else "no lock"


def checks(s):
    """Every check's (ok, name, detail); a single failing row when the task doesn't exist."""
    info = s.task_info()
    if not info:
        yield False, "task", f"no task {s.task}"
        return
    models = stage_models(s, s.state().get("started"))
    yield from check_stages(info, models)
    yield from check_files(Path(info["dir"]))
    yield from check_branch(s, info)
    yield from check_budgets(s, info)
    yield from check_cleanup(s, info)


def check(s, out=print):
    """Prints one PASS/FAIL line per check and a summary line; 1 when any failed."""
    failed = 0
    for ok, name, detail in checks(s):
        failed += not ok
        out(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
    out(f"smoke check {datetime.date.today().isoformat()}: {'FAIL' if failed else 'PASS'} ({failed} failed)")
    return 1 if failed else 0


def main(argv=None):
    """Runs one smoke command; 1 when refused."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--root", default=str(DEFAULT_ROOT), help="the smoke repo's main checkout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reset")
    runp = sub.add_parser("run")
    runp.add_argument("--drain", action=argparse.BooleanOptionalAction, default=None,
                      help="start a drain for the task (default: only when the machine's queue doesn't serve the project)")
    for name in ("status", "check", "stop"):
        sub.add_parser(name)
    args = ap.parse_args(argv)
    try:
        s = Smoke(args.root)
        if args.cmd == "run":
            run(s, drain=args.drain)
            return 0
        return {"reset": reset, "status": status, "check": check, "stop": stop}[args.cmd](s) or 0
    except Refused as e:
        print(f"h0-smoke: {e}", file=sys.stderr)
        return 1
