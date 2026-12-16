"""h0 task resources: the worktree, branch, database and stack a task's heavy stages work in.

    python3 -I h0-resources.py [--ctx <_h0_context>] <command> ...

    ensure <id> [--base REF] [--env KEY=VALUE]... [--stack] [--slot-wait SEC] [--fresh] [--logs DIR]
                     make sure the task's resources exist and print KEY=value lines (WT, BRANCH,
                     DB, BASE_SHA, HEAD_SHA, STACK, FE, BE, ACTION). Names come from the task id:
                     worktree <worktrees.root>/h0-<id>, branch h0/<id>,
                     database from the profile's database.name_pattern (slug = id; a profile
                     without one: no database, and worktrees.setup runs only when it is set).
                     Reuses what task.json `resources` records and is still there; rebuilds
                     the worktree from the branch when only the branch is left; otherwise
                     creates the branch from --base, else the task's parent (a task id → its
                     branch head; a PR number → origin/<its head branch>; a SHA), else the
                     change task a feedback task belongs to, else the profile's default_base
                     (a PR head that can't be fetched: the last fetched origin/<branch>, said on
                     stderr). A worktree folder deleted by hand is rebuilt.
                     worktrees.root may hold <CTX> and <MAIN>. A recorded worktree still live on
                     the task's branch stays the task's worktree when worktrees.root moved; a
                     branch checked out in a worktree not recorded is refused, naming that folder.
                     A restack task uses its change task's resources. A feedback round works in
                     its change task's worktree when that is live, clean and no stage runs
                     there: its own branch h0/<id> from the base above, switched to in place,
                     with the change's database and setup (deps reinstalled with the profile's
                     commands.install when a lock or manifest file changed); no worktree,
                     database or setup of its own (resources.borrowed_from names the change).
                     A later ensure of the change or another round switches the worktree back
                     to its branch (clean, nobody running there), stopping the stack of whoever
                     had it. Otherwise the round gets its own worktree. Setup: the
                     profile's worktrees.setup <WT> <DB> h0-<id> [KEY=VALUE...], plus
                     no-push.sh, the commit hook and the _h0_context symlink. A failed setup
                     leaves resources.db empty, so the next ensure retries with a new
                     database. --stack also starts the profile's stack.script as h0-<id>
                     (taking a machine-wide stack slot). --fresh renames an old h0/<id> branch
                     to h0/<id>-old-<time> first (the worktree must be released). Everything
                     created goes into <task dir>/created.txt (h0-cleanup.sh's manifest format)
                     before or as it is created
    check <id>       what would stop `ensure` (profile, worktree root, database pattern and
                     setup), one line each, exit 1; nothing is created (the queue's add runs it)
    stack-stop <id>  stop the task's stack and free its slot
    watchdog         make sure a memory watchdog (scripts/watchdog.py) watches the profile's
                     worktrees.root, so test runners there are killed before the machine
                     freezes. Idempotent: an active systemd --user unit h0-watchdog-<project>
                     (or h0-watchdog-<project>-<root folder name> when that name watches
                     another root) whose H0_WATCHDOG_ROOT is this root is reused, else one is
                     started with the profile's resources.watchdog_pattern (and
                     watchdog_min_gb, default a quarter of the machine's memory, at most 10 GB)
                     and the log <ctx>/logs/watchdog.log. Refused when another project's watchdog unit
                     already watches this folder. Never stops a unit. Prints WATCHDOG=<unit> and
                     ACTION=running|started (a systemd --user unit on Linux, else a background process
                     with <ctx>/logs/<unit>.pid)
    release <id> [--dry-run] [--force]
                     the `done` transition: h0-cleanup.sh <task dir> removes what the manifest
                     lists (worktree, database and test copies, cache index, stack; the branch
                     is kept), then resources forgets them; a stack that did not stop keeps its
                     slot and stays recorded. Refused while it or a feedback round
                     in its worktree runs, and unless the task is done (--force: any status)
    slot acquire <holder> [--max N] [--wait SEC] [--pid N] [--ttl SEC]
    slot release <holder>
    slot list        machine-wide stack semaphore: a lock directory per slot under
                     $H0_STACK_SLOTS (default ~/.cache/h0/stack-slots), at most --max (default
                     2) held at once. A slot whose --pid is dead or whose --ttl (default 4 h)
                     ran out is taken over; acquiring a held slot again renews its ttl. acquire
                     prints SLOT=<path>; exit 3 when all are busy after --wait seconds (default 0)

Exit codes: 0 ok, 1 refused or a step failed, 2 usage, 3 busy (slots, stack memory), 4 no task.
"""

import argparse
import contextlib
import datetime
import fcntl
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import h0_platform
import h0_tbase
import h0_tlife
from h0_roadmap_map import write_file

Refused = h0_tbase.Refused
NotFound = h0_tbase.NotFound
FRESH = {"worktree": None, "branch": None, "db": None, "set_up": False, "stack": None, "base_sha": None,
         "start_sha": None, "head_sha": None}
SHA40 = re.compile(r"^[0-9a-f]{40}$")
DEP_FILES = {"uv.lock", "poetry.lock", "Pipfile.lock", "requirements.txt", "pyproject.toml", "setup.py",
             "package.json", "yarn.lock", "package-lock.json", "pnpm-lock.yaml", "mix.exs", "mix.lock",
             "Gemfile.lock", "go.mod", "go.sum", "Cargo.lock"}
STACK_RETRY_S = 30
PID_SLACK_S = 2


class Busy(Exception):
    """Something is taken for now (stack slots, stack memory): worth trying again later."""
    pass


def stamp():
    """The current minute as YYYYMMDDHHMM."""
    return datetime.datetime.now().strftime("%Y%m%d%H%M")


def load_profile(ctx):
    """(settings from the profile's yaml blocks merged in order, profile path); raises Refused without a profile."""
    path = os.path.join(ctx, "project", "profile.md")
    if not os.path.isfile(path):
        raise Refused(f"no profile: {path}")
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    import yaml
    conf = {}
    for block in re.findall(r"```ya?ml\n(.*?)```", text, re.S):
        conf.update(yaml.safe_load(block) or {})
    return conf, path


def pget(conf, *keys, default=None):
    """A nested profile setting, or `default` when it is missing or empty."""
    v = conf
    for k in keys:
        v = v.get(k) if isinstance(v, dict) else None
    return default if v in (None, "") else v


def git(*args, cwd=None, check=True):
    """Runs git and returns the result; raises Refused when it fails, unless check is off."""
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if check and r.returncode:
        raise Refused(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()}")
    return r


def rev(main, ref):
    """The commit sha a ref names, or None."""
    r = git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", cwd=main, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def worktrees(main):
    """{real worktree path: branch or None when detached} of the main checkout."""
    out, cur = {}, None
    for line in git("worktree", "list", "--porcelain", cwd=main).stdout.splitlines():
        if line.startswith("worktree "):
            cur = os.path.realpath(line[9:])
            out[cur] = None
        elif line.startswith("branch ") and cur:
            out[cur] = line[7:].removeprefix("refs/heads/")
    return out


def worktree_root(ctx, conf):
    """The profile's worktrees.root with <CTX> and <MAIN> filled in; raises Refused when it has none."""
    root = pget(conf, "worktrees", "root")
    if not root:
        raise Refused("the profile has no worktrees.root")
    return str(root).replace("<CTX>", ctx).replace("<MAIN>", os.path.dirname(ctx))


def names(ctx, conf, task_id):
    """(worktree path, branch) of a task; raises Refused when the profile has no worktrees.root."""
    return os.path.join(worktree_root(ctx, conf), f"h0-{task_id}"), f"h0/{task_id}"


def kept_worktree(main, res, branch, live):
    """The task's recorded worktree as an absolute path when it is live on `branch` (a worktree made under an
    older worktrees.root), else None."""
    kept = res.get("worktree")
    if not kept:
        return None
    kept = os.path.join(main, kept)
    return kept if live.get(os.path.realpath(kept)) == branch else None


def db_name(conf, task_id, ts=None, taken=()):
    """A database name from the profile's pattern; the minute stamp moves on past names in `taken`."""
    t = datetime.datetime.now()
    for i in range(1000):
        name = _db_name(conf, task_id, ts or (t + datetime.timedelta(minutes=i)).strftime("%Y%m%d%H%M"))
        if name not in taken:
            return name
    raise Refused("no free database name")


def _db_name(conf, task_id, ts):
    """The database name for one minute stamp: the pattern with the task slug (shortened with a hash to fit);
    raises Refused when it breaks the profile's length, characters or forbidden names."""
    pattern = pget(conf, "database", "name_pattern")
    if not pattern:
        raise Refused("the profile has no database.name_pattern")
    limit = int(pget(conf, "database", "max_length", default=63))
    shell = pattern.replace("<TS>", ts)
    room = limit - len(shell.replace("<SLUG>", ""))
    full = re.sub(r"[^a-z0-9]+", "_", task_id.lower()).strip("_") or "task"
    slug = full if len(full) <= room else full[:max(room - 5, 1)].rstrip("_") + "_" + hashlib.sha1(full.encode()).hexdigest()[:4]
    name = shell.replace("<SLUG>", slug)
    if not re.fullmatch(r"[a-z0-9_]+", name) or len(name) > limit:
        raise Refused(f"database name {name} does not fit the profile ({limit} chars, [a-z0-9_])")
    forbidden = pget(conf, "database", "forbidden", default=[]) or []
    if name in forbidden:
        raise Refused(f"database name {name} is forbidden by the profile")
    return name


class Manifest:
    """<task dir>/created.txt in h0-cleanup.sh's format; a line is added once while it is open."""

    def __init__(self, d, main):
        self.path = os.path.join(d, "created.txt")
        if not os.path.exists(self.path):
            write_file(self.path,
                       f"main: {main}\n# task resources (h0-resources.py); h0-resources.py release runs the cleanup\n")

    def values(self, kind):
        """Values of `kind` lines, open or done (`# done <time> <line>`)."""
        out = set()
        with open(self.path, encoding="utf-8") as f:
            for ln in f.read().splitlines():
                ln = re.sub(r"^# done \S+ ", "", ln)
                if ln.startswith(kind + "\t"):
                    out.add(ln.split("\t", 1)[1].strip())
        return out

    def open_values(self, kind):
        """Values of `kind` lines not yet done."""
        with open(self.path, encoding="utf-8") as f:
            return {ln.split("\t", 1)[1].strip() for ln in f.read().splitlines() if ln.startswith(kind + "\t")}

    def add(self, kind, value):
        """Adds a `kind<TAB>value` line unless it is already there."""
        line = f"{kind}\t{value}"
        with open(self.path, encoding="utf-8") as f:
            if line in f.read().splitlines():
                return
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


@contextlib.contextmanager
def resource_lock(d):
    """Holds the task folder's resource lock (exclusive, blocking) for the block."""
    with open(os.path.join(d, ".resources.lock"), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def owner_change_dir(d):
    """Folder of the change task a feedback or restack task sits in (<change>/<kind>/<id>)."""
    up = os.path.dirname(os.path.dirname(d))
    return up if os.path.isfile(os.path.join(up, "task.json")) else None


def resolve_base(ctx, main, conf, d, task, base=None, gh=None):
    """(sha, ref it came from)."""
    if base:
        sha = rev(main, base)
        if not sha:
            raise Refused(f"base {base} is not a commit here")
        return sha, base
    parent = task.get("parent")
    if parent:
        parent = str(parent)
        if SHA40.match(parent):
            return parent, parent
        if parent.lstrip("#").isdigit():
            head = (gh or gh_pr)(main, int(parent.lstrip("#")))["headRefName"]
            git("fetch", "origin", head, cwd=main, check=False)
            sha = rev(main, f"origin/{head}")
            if not sha:
                raise Refused(f"parent PR #{parent}: origin/{head} not found")
            return sha, f"origin/{head}"
        pdir = h0_tbase.task_dir(ctx, parent)
        pbranch = (h0_tbase.load(pdir).get("resources") or {}).get("branch") or f"h0/{parent}"
        sha = rev(main, pbranch)
        if not sha:
            raise Refused(f"parent task {parent} has no branch {pbranch} yet")
        return sha, pbranch
    if task["kind"] == "feedback" and task.get("pr"):
        return pr_head(main, task["pr"], (gh or gh_pr)(main, task["pr"]))
    owner = owner_change_dir(d)
    if owner and task["kind"] == "feedback":
        res = h0_tbase.load(owner).get("resources") or {}
        if res.get("branch") and rev(main, res["branch"]):
            return rev(main, res["branch"]), res["branch"]
    ref = pget(conf, "default_base", default="origin/HEAD")
    if ref.startswith("origin/"):
        git("fetch", "origin", cwd=main, check=False)
    sha = rev(main, ref)
    if not sha:
        raise Refused(f"default base {ref} is not a commit here")
    return sha, ref


def review_base(main, conf, task, start_sha, gh=None):
    """Where the task's diff starts for facts, base worktrees and reviewers. A feedback task's
    branch starts at the PR head (what the reviewer saw), and its review range is the PR's whole
    change: the merge-base with the PR's own base branch (a stacked PR's parent stays out), or
    with the default base when there is no PR."""
    if task["kind"] != "feedback":
        return start_sha
    ref = pget(conf, "default_base", default="origin/HEAD")
    if task.get("pr"):
        base = (gh or gh_pr)(main, task["pr"]).get("baseRefName")
        if base:
            git("fetch", "origin", base, cwd=main, check=False)
            ref = f"origin/{base}" if rev(main, f"origin/{base}") else ref
    r = git("merge-base", ref, start_sha, cwd=main, check=False)
    return r.stdout.strip() or start_sha


def pr_head(main, pr, info):
    """(sha, where it came from) of the PR's head as GitHub has it, forks included."""
    ref = f"refs/remotes/origin/h0-pr-{pr}"
    if git("fetch", "origin", f"+pull/{pr}/head:{ref}", cwd=main, check=False).returncode == 0 and rev(main, ref):
        return rev(main, ref), f"PR #{pr} head"
    head = info.get("headRefName")
    fetched = git("fetch", "origin", head, cwd=main, check=False).returncode == 0
    sha = rev(main, f"origin/{head}") if head else None
    if sha and not fetched:
        print(f"PR #{pr}: its head could not be fetched; starting from origin/{head} as last fetched here "
              f"({sha[:12]}), which may be behind the PR", file=sys.stderr)
    if sha:
        return sha, f"origin/{head}"
    raise Refused(f"PR #{pr}: its head could not be fetched")


def gh_pr(main, pr):
    """{"headRefName", "baseRefName"} of a PR."""
    r = subprocess.run(["gh", "pr", "view", str(pr), "--json", "headRefName,baseRefName"],
                       cwd=main, capture_output=True, text=True, check=False)
    try:
        info = json.loads(r.stdout) if not r.returncode else None
    except ValueError:
        info = None
    if not info or not info.get("headRefName"):
        raise Refused(f"gh pr view {pr}: {(r.stderr or r.stdout).strip()}")
    return info


def check_exclude(main):
    """Raises Refused unless .git/info/exclude ignores /_h0_context, so the worktree's symlink can't be committed."""
    path = os.path.join(main, ".git", "info", "exclude")
    lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    if "/_h0_context" not in [ln.strip() for ln in lines]:
        raise Refused(f"{path} has no /_h0_context line: the worktree's symlink could be committed")


def run(cmd, env=None, cwd=None):
    """Runs a command without VIRTUAL_ENV, with extra env, capturing output; never raises on its exit code."""
    full = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=dict(full, **(env or {})), check=False)


def prepare_worktree(ctx, main, conf, profile, wt, base_sha, logs):
    """Installs no-push.sh and the commit hook in the worktree and links _h0_context into it; raises Refused when
    a step fails."""
    r = run([os.path.join(H0, "scripts", "no-push.sh"), wt])
    if r.returncode:
        raise Refused(f"no-push.sh {wt}: {r.stderr.strip()}")
    r = run([sys.executable, "-I", os.path.join(H0, "scripts", "install_hooks.py"), "install", wt, "--base", base_sha,
             "--profile", profile, "--log", os.path.join(logs, "hook.log")])
    if r.returncode:
        raise Refused(f"install_hooks.py: {(r.stderr or r.stdout).strip()}")
    link = os.path.join(wt, "_h0_context")
    if not os.path.lexists(link):
        os.symlink(ctx, link)


def has_db(conf):
    """Whether the project's tasks get their own database (the profile names a pattern); a project
    without one (a CLI, a desk app on files) needs neither a pattern nor a database step."""
    return bool(pget(conf, "database", "name_pattern"))


def setup(ctx, conf, wt, db, task_id, envs, logs, manifest):
    """Runs the profile's worktrees.setup for the worktree and database, logging to setup.out and recording the
    database and cache indexes; nothing without a setup and database, Refused when it is missing or fails."""
    raw = pget(conf, "worktrees", "setup")
    if not raw:
        if not db:
            return
        raise Refused("the profile has no worktrees.setup; set the worktree up by hand (env file, database, install, migrate)")
    cmd = shlex.split(raw.replace("<CTX>", ctx)) + [wt, db, f"h0-{task_id}", *envs]
    if db:
        manifest.add("db", db)
    r = run(cmd, env={"H0": H0, "H0_SETUP_LOGS": os.path.join(logs, "setup")})
    with open(os.path.join(logs, "setup.out"), "a", encoding="utf-8") as f:
        f.write(f"$ {shlex.join(cmd)}\n{r.stdout}{r.stderr}rc={r.returncode}\n")
    for idx in re.findall(r"^CACHE_INDEX=(\d+)\s*$", r.stdout, re.M):
        manifest.add("cache", idx)
    if r.returncode:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:])
        raise Refused(f"worktree setup failed (rc {r.returncode}); log {logs}/setup.out\n{tail}")


def migrate_if_needed(conf, wt, res, logs):
    """A reused task database gets the migrations its branch added since it was last migrated, before a
    stack starts on it (3242: a phase added a migration and the stack ran on the old schema)."""
    cmd = pget(conf, "commands", "migrate")
    head = rev(wt, "HEAD")
    if not cmd or not res.get("db") or not head or res.get("migrated_sha") == head:
        return None
    since = res.get("migrated_sha")
    globs = [f":(glob){g}" for g in pget(conf, "paths", "migrations", default=[]) or []]
    if since and globs and rev(wt, since):
        if not git("diff", "--name-only", f"{since}..{head}", "--", *globs, cwd=wt).stdout.strip():
            res["migrated_sha"] = head
            return None
    r = run(["bash", "-c", cmd], cwd=wt, env={"H0": H0})
    with open(os.path.join(logs, "migrate.out"), "a", encoding="utf-8") as f:
        f.write(f"$ {cmd}\n{r.stdout}{r.stderr}rc={r.returncode}\n")
    if r.returncode:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:])
        raise Refused(f"migrate failed (rc {r.returncode}); log {logs}/migrate.out\n{tail}")
    res["migrated_sha"] = head
    return "migrated"


def start_stack(ctx, conf, d, task_id, wt, manifest, slot_wait):
    """Starts the task's stack under a stack slot and returns {STACK, FE, BE}; retries while memory is short
    until the slot wait runs out, then raises Busy (Refused for another failure). No stack script: empty values."""
    script = pget(conf, "stack", "script")
    if not script:
        return {"STACK": "", "FE": "", "BE": "", "STACK_NOTE": "no stack script in the profile"}
    name = f"h0-{task_id}"
    env = {"H0": H0}
    for key, var in (("stack_min_free_gb", "H0_STACK_MIN_FREE_GB"), ("stack_mem", "H0_STACK_MEM")):
        if pget(conf, "resources", key) is not None:
            env[var] = str(pget(conf, "resources", key))
    deadline = time.monotonic() + slot_wait
    while True:
        slot_acquire(f"task:{task_id}", wait=max(0, int(deadline - time.monotonic())), pid=None)
        manifest.add("stack", name)
        r = run([script.replace("<CTX>", ctx), "start", wt, name], env=env)
        if not r.returncode:
            break
        slot_release(f"task:{task_id}")
        if r.returncode == 3 and time.monotonic() + STACK_RETRY_S < deadline:
            time.sleep(STACK_RETRY_S)
            continue
        if r.returncode in (3, 4):
            raise Busy(f"stack {name} did not start (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-400:]}")
        raise Refused(f"stack {name}: {(r.stderr or r.stdout).strip()[-400:]}")
    kv = dict(re.findall(r"^([A-Z]+)=(\S*)\s*$", r.stdout, re.M))
    return {"STACK": name, "FE": kv.get("FE", ""), "BE": kv.get("BE", "")}


def check(ctx, task_id):
    """What would stop `ensure` from setting up this task's worktree, without touching anything: the
    profile, the worktree root and, when the project has a database, its name and setup step."""
    problems = []
    try:
        conf, _ = load_profile(ctx)
    except Refused as e:
        return [str(e)]
    try:
        names(ctx, conf, task_id)
    except Refused as e:
        problems.append(str(e))
    if has_db(conf):
        try:
            _db_name(conf, task_id, "202601010000")
        except Refused as e:
            problems.append(str(e))
        if not pget(conf, "worktrees", "setup"):
            problems.append("the profile has a database.name_pattern but no worktrees.setup to create it")
    return problems


def sharers(owner):
    """{branch: (task dir, task)} of the change task in `owner` and the feedback rounds that borrowed
    its worktree (released ones too: their branch may still be checked out there)."""
    out = {}
    otask = h0_tbase.load(owner)
    ores = otask.get("resources") or {}
    if ores.get("branch"):
        out[ores["branch"]] = (owner, otask)
    for p in sorted(glob.glob(os.path.join(owner, "feedback", "*", "task.json"))):
        t = h0_tbase.load(os.path.dirname(p))
        res = t.get("resources") or {}
        if res.get("borrowed_from") == otask["id"] and res.get("branch"):
            out[res["branch"]] = (os.path.dirname(p), t)
    return out


def in_use(ctx, wt, holders, task_id):
    """Why `wt` can't change hands now (a stage of another task runs there, uncommitted changes),
    else None; the other holders' stacks are stopped first."""
    for _, t in holders:
        if t["id"] != task_id and t.get("status") == "running":
            return f"{t['id']} is running a stage in {wt}"
    if git("status", "--porcelain", cwd=wt).stdout.strip():
        return f"{wt} has uncommitted changes"
    for _, t in holders:
        if t["id"] != task_id and (t.get("resources") or {}).get("stack"):
            stack_stop(ctx, t["id"])
    return None


def switch_to(ctx, conf, wt, branch, start_sha, logs):
    """Check `branch` out in `wt` (created at start_sha when new); deps reinstalled when a lock or
    manifest file differs between the two heads. Returns the action words."""
    old = rev(wt, "HEAD")
    if rev(wt, branch):
        git("switch", "-q", branch, cwd=wt)
    else:
        git("switch", "-q", "-c", branch, start_sha, cwd=wt)
    new = rev(wt, "HEAD")
    changed = git("diff", "--name-only", f"{old}..{new}", cwd=wt).stdout.split() if old and old != new else []
    cmd = pget(conf, "commands", "install")
    if not cmd or not any(os.path.basename(f) in DEP_FILES for f in changed):
        return f"switched to {branch}"
    r = run(["bash", "-c", cmd], cwd=wt, env={"H0": H0})
    with open(os.path.join(logs, "install.out"), "a", encoding="utf-8") as f:
        f.write(f"$ {cmd}\n{r.stdout}{r.stderr}rc={r.returncode}\n")
    if r.returncode:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:])
        raise Refused(f"install failed (rc {r.returncode}); log {logs}/install.out\n{tail}")
    return f"switched to {branch}; deps reinstalled"


def take_back(ctx, conf, d, task, wt, branch, logs):
    """The change's worktree `wt` is on another sharer's branch: switch it back to this task's."""
    owner = d if task["kind"] == "change" else owner_change_dir(d)
    holders = sharers(owner) if owner else {}
    now = worktrees(os.path.dirname(ctx)).get(os.path.realpath(wt))
    if now not in holders:
        raise Refused(f"{wt} is a worktree on {now or 'a detached head'}, not {branch}")
    why = in_use(ctx, wt, holders.values(), task["id"])
    if why:
        raise Refused(f"{why}: {branch} can't take it back now")
    return switch_to(ctx, conf, wt, branch, None, logs)


def lend(ctx, main, conf, profile, d, task, branch, res, live, base, gh, logs, manifest):
    """A feedback round's resources in its change task's worktree (see the module doc): (worktree,
    action), or None when it gets its own. Updates res."""
    owner = owner_change_dir(d)
    if res.get("borrowed_from") and res.get("worktree") and os.path.realpath(res["worktree"]) in live:
        wt = res["worktree"]
        if live[os.path.realpath(wt)] == branch:
            return wt, "reused (the change's worktree)"
        return wt, take_back(ctx, conf, d, task, wt, branch, logs) + " (the change's worktree)"
    own = names(ctx, conf, task["id"])[0]
    if not owner or os.path.realpath(own) in live or res.get("worktree") == own:
        return None
    otask = h0_tbase.load(owner)
    ores = otask.get("resources") or {}
    wt = ores.get("worktree")
    if not wt or os.path.realpath(wt) not in live:
        return None
    holders = sharers(owner)
    if in_use(ctx, wt, holders.values(), task["id"]):
        return None
    start_sha = None if rev(main, branch) else resolve_base(ctx, main, conf, d, task, base, gh)[0]
    if start_sha:
        manifest.add("product", branch)
    action = switch_to(ctx, conf, wt, branch, start_sha, logs)
    now = holders.get(live[os.path.realpath(wt)], (owner, otask))[1].get("resources") or {}
    base_sha = review_base(main, conf, task, start_sha or rev(main, branch), gh)
    prepare_worktree(ctx, main, conf, profile, wt, base_sha, logs)
    res.update(worktree=wt, branch=branch, base_sha=base_sha, db=ores.get("db"), set_up=bool(ores.get("set_up")),
               migrated_sha=now.get("migrated_sha") or ores.get("migrated_sha"), stack=None,
               borrowed_from=otask["id"])
    if start_sha:
        res["start_sha"] = start_sha
    return wt, f"{action} in the change's worktree ({otask['id']})"


def ensure(ctx, task_id, base=None, envs=(), stack=False, slot_wait=0, fresh=False, logs=None, gh=None):
    """Makes sure the task's worktree, branch, database and (with `stack`) stack exist, as the module doc says,
    and records them in task.json; returns the KEY=value map ensure prints."""
    d = h0_tbase.task_dir(ctx, task_id)
    task = h0_tbase.load(d)
    if task["kind"] == "restack":
        owner = owner_change_dir(d)
        if not owner:
            raise Refused("a restack task must sit in its change task's restack/ folder")
        out = ensure(ctx, h0_tbase.load(owner)["id"], base, envs, stack, slot_wait, False, logs, gh)
        res = h0_tbase.load(owner)["resources"]
        h0_tlife.set_field(d, "resources", dict(res))
        return dict(out, ACTION=f"{out['ACTION']} (change task {h0_tbase.load(owner)['id']})")
    conf, profile = load_profile(ctx)
    main = os.path.dirname(ctx)
    wt, branch = names(ctx, conf, task_id)
    logs = logs or os.path.join(d, "logs")
    os.makedirs(logs, exist_ok=True)
    with resource_lock(d):
        task = h0_tbase.load(d)
        res = dict(FRESH, **(task.get("resources") or {}))
        manifest = Manifest(d, main)
        git("worktree", "prune", cwd=main, check=False)
        live = worktrees(main)
        lent = lend(ctx, main, conf, profile, d, task, branch, res, live, base, gh, logs, manifest) \
            if task["kind"] == "feedback" and not fresh else None
        kept = None if lent else kept_worktree(main, res, branch, live)
        moved = kept and os.path.realpath(kept) != os.path.realpath(wt)
        if moved:
            manifest.add("worktree", kept)
            res["worktree"] = wt = kept
        wt = lent[0] if lent else wt
        real_wt = os.path.realpath(wt)
        action = lent[1] if lent else f"reused (at {wt}, made under an older worktrees.root)" if moved else "reused"
        if real_wt in live and live[real_wt] != branch and not lent:
            action = take_back(ctx, conf, d, task, wt, branch, logs)
        if real_wt not in live and os.path.exists(wt):
            raise Refused(f"{wt} exists and is not a worktree of {main}")
        if fresh and rev(main, branch):
            if real_wt in live:
                raise Refused(f"--fresh: {wt} still holds {branch}; release the task first")
            old = f"{branch}-old-{stamp()}"
            git("branch", "-m", branch, old, cwd=main)
            res.update(FRESH)
            action = f"renamed {branch} to {old}; "
        if lent:
            pass
        elif real_wt not in live:
            check_exclude(main)
            res["db"] = None
            res["set_up"] = False
            if rev(main, branch):
                if branch in live.values():
                    held = next(p for p, b in live.items() if b == branch)
                    raise Refused(f"{branch} is checked out in {held}, not at {wt}; move or remove that worktree")
                manifest.add("worktree", wt)
                git("worktree", "add", wt, branch, cwd=main)
                action = action.replace("reused", "") + "rebuilt from the branch"
                base_sha = res.get("base_sha") or review_base(main, conf, task, rev(main, branch), gh)
            else:
                start_sha, _ = resolve_base(ctx, main, conf, d, task, base, gh)
                manifest.add("product", branch)
                manifest.add("worktree", wt)
                git("worktree", "add", "-b", branch, wt, start_sha, cwd=main)
                action = action.replace("reused", "") + "created"
                base_sha = review_base(main, conf, task, start_sha, gh)
                res["start_sha"] = start_sha
            res.update(worktree=wt, branch=branch, base_sha=base_sha)
            prepare_worktree(ctx, main, conf, profile, wt, base_sha, logs)
            h0_tlife.set_field(d, "resources", dict(res, head_sha=rev(main, branch)))
        elif res.get("worktree") != wt:
            res["base_sha"] = res.get("base_sha") or resolve_base(ctx, main, conf, d, task, base, gh)[0]
            res.update(worktree=wt, branch=branch, db=None, set_up=False)
            prepare_worktree(ctx, main, conf, profile, wt, res["base_sha"], logs)
            action = "adopted (worktree on disk, not recorded)"
        if not res.get("db") and not res.get("set_up"):
            db = db_name(conf, task_id, taken=manifest.values("db")) if has_db(conf) else ""
            setup(ctx, conf, wt, db, task_id, list(envs), logs, manifest)
            res["db"] = db or None
            res["set_up"] = True
            res["migrated_sha"] = rev(wt, "HEAD")
            if action == "reused":
                action = "set up again (the last setup did not finish)"
        res.update(worktree=wt, branch=branch, head_sha=rev(main, branch))
        out = {"WT": wt, "BRANCH": branch, "DB": res["db"], "BASE_SHA": res.get("base_sha") or "",
               "HEAD_SHA": res["head_sha"] or "", "STACK": res.get("stack") or "", "FE": "", "BE": "",
               "ACTION": action}
        if stack:
            if migrate_if_needed(conf, wt, res, logs):
                out["ACTION"] += "; migrated"
            got = start_stack(ctx, conf, d, task_id, wt, manifest, slot_wait)
            res["stack"] = got["STACK"] or None
            out.update(got)
        h0_tlife.set_field(d, "resources", res)
        return out


def stack_stop(ctx, task_id):
    """Stops the task's stack, frees its slot and clears it from task.json; returns the stack's name or None."""
    d = h0_tbase.task_dir(ctx, task_id)
    conf, _ = load_profile(ctx)
    task = h0_tbase.load(d)
    name = (task.get("resources") or {}).get("stack")
    if name and pget(conf, "stack", "script"):
        r = run([pget(conf, "stack", "script").replace("<CTX>", ctx), "stop", name], env={"H0": H0})
        if r.returncode:
            raise Refused(f"stack stop {name}: {(r.stderr or r.stdout).strip()}")
    slot_release(f"task:{task_id}")
    with resource_lock(d):
        res = dict(FRESH, **(h0_tbase.load(d).get("resources") or {}))
        res["stack"] = None
        h0_tlife.set_field(d, "resources", res)
    return name


def unit_state(unit):
    """(active?, H0_WATCHDOG_ROOT) of a systemd --user unit."""
    r = run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "Environment"])
    kv = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    env = dict(e.split("=", 1) for e in shlex.split(kv.get("Environment", "")) if "=" in e)
    return kv.get("ActiveState") == "active", env.get("H0_WATCHDOG_ROOT")


def other_watchdogs(real, mine):
    """Active h0 watchdog units, other than this project's own names, that watch the folder real."""
    r = run(["systemctl", "--user", "list-units", "h0-watchdog-*", "--plain", "--no-legend", "--state=active"])
    names = [line.split()[0].removesuffix(".service") for line in r.stdout.splitlines() if line.strip()]
    return [u for u in names if u not in mine and (w := unit_state(u)[1]) and os.path.realpath(w) == real]


def watchdog(ctx):
    """Makes sure a memory watchdog watches the profile's worktrees.root, as the module doc says:
    {WATCHDOG: unit, ACTION: running|started}. Raises Refused when another project's watchdog watches it."""
    conf, _ = load_profile(ctx)
    root = worktree_root(ctx, conf)
    os.makedirs(root, exist_ok=True)
    real = os.path.realpath(root)
    base = "h0-watchdog-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", str(pget(conf, "project", default="h0")))
    log = os.path.join(ctx, "logs", "watchdog.log")
    pattern = str(pget(conf, "resources", "watchdog_pattern", default="pytest|vitest|jest"))
    env = {"H0_WATCHDOG_ROOT": real, "H0_WATCHDOG_PATTERN": pattern, "H0_WATCHDOG_LOG": log}
    floor = pget(conf, "resources", "watchdog_min_gb")
    if floor is not None:
        env["H0_WATCHDOG_MIN_GB"] = str(floor)
    script = os.path.join(H0, "scripts", "watchdog.py")
    systemd = h0_platform.systemd_user()
    names = (base, f"{base}-{os.path.basename(real)}")
    others = other_watchdogs(real, names) if systemd else []
    if others:
        raise Refused(f"{real} is already watched by {', '.join(others)}, another project's watchdog: each project "
                      "needs its own worktrees folder (each watchdog kills only its own project's test runs, and "
                      "cleanup can't tell whose worktree is whose)")
    for unit in names:
        active, watched = unit_state(unit) if systemd else pid_state(ctx, unit)
        if active and watched and os.path.realpath(watched) == real:
            return {"WATCHDOG": unit, "ACTION": "running"}
        if active:
            continue
        if not systemd:
            return {"WATCHDOG": unit, "ACTION": start_background(ctx, unit, script, env)}
        run(["systemctl", "--user", "reset-failed", unit])
        r = run(["systemd-run", "--user", f"--unit={unit}"] + [x for k, v in env.items() for x in ("-E", f"{k}={v}")]
                + [sys.executable, "-I", script])
        if r.returncode:
            active, watched = unit_state(unit)
            if active and watched and os.path.realpath(watched) == real:
                return {"WATCHDOG": unit, "ACTION": "running"}
            raise Refused(f"systemd-run {unit}: {(r.stderr or r.stdout).strip()}")
        return {"WATCHDOG": unit, "ACTION": "started"}
    raise Refused(f"{base} and {base}-{os.path.basename(real)} both watch other folders; start one for {real} by hand")


def pid_state(ctx, unit):
    """(alive?, H0_WATCHDOG_ROOT) of a watchdog started without systemd (<ctx>/logs/<unit>.pid). A process
    that started after the file was written (one that took the number after a reboot) is not the watchdog."""
    path = os.path.join(ctx, "logs", f"{unit}.pid")
    try:
        with open(path, encoding="utf-8") as f:
            pid, watched = f.read().split("\n", 1)
        written = os.path.getmtime(path)
    except (OSError, ValueError):
        return False, None
    if not h0_platform.alive(pid):
        return False, watched.strip() or None
    began = h0_platform.started(pid)
    return began is None or began <= written + PID_SLACK_S, watched.strip() or None


def start_background(ctx, unit, script, env):
    """Starts the watchdog as a detached process and records its pid and root in <ctx>/logs/<unit>.pid."""
    os.makedirs(os.path.join(ctx, "logs"), exist_ok=True)
    p = subprocess.Popen([sys.executable, "-I", script], env=dict(os.environ, **env), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmp = os.path.join(ctx, "logs", f".{unit}.pid.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{p.pid}\n{env['H0_WATCHDOG_ROOT']}\n")
    os.replace(tmp, os.path.join(ctx, "logs", f"{unit}.pid"))
    return "started (background process, no systemd)"


def release(ctx, task_id, dry_run=False, force=False):
    """Runs h0-cleanup.sh on the task's manifest and, when it worked (or the worktree is gone), clears the
    recorded resources: (exit code, output). Refused while the task or a feedback round in its worktree runs,
    or unless done without `force`."""
    d = h0_tbase.task_dir(ctx, task_id)
    task = h0_tbase.load(d)
    if task["status"] == "running":
        raise Refused("task is running a stage")
    for _, t in sharers(d).values() if task["kind"] == "change" else ():
        if t["id"] != task["id"] and t.get("status") == "running":
            raise Refused(f"{t['id']} is running a stage in this task's worktree")
    if task["status"] != "done" and not force:
        raise Refused(f"task is {task['status']}, not done (--force releases anyway)")
    if not os.path.isfile(os.path.join(d, "created.txt")):
        return 0, "nothing to release: no created.txt"
    cmd = ["bash", os.path.join(H0, "scripts", "h0-cleanup.sh"), d] + (["--dry-run"] if dry_run else [])
    r = run(cmd)
    if not dry_run:
        running = Manifest(d, None).open_values("stack")
        if not running:
            slot_release(f"task:{task_id}")
        with resource_lock(d):
            res = dict(FRESH, **(h0_tbase.load(d).get("resources") or {}))
            wt = res.get("worktree")
            if r.returncode == 0 or not (wt and os.path.exists(wt)):
                res.update(worktree=None, db=None, set_up=False, stack=res.get("stack") if running else None)
                h0_tlife.set_field(d, "resources", res)
    return r.returncode, (r.stdout + r.stderr).strip()


def slots_dir():
    """The machine-wide folder holding the stack slots."""
    return os.environ.get("H0_STACK_SLOTS") or os.path.join(os.path.expanduser("~"), ".cache", "h0", "stack-slots")


def slot_owner(path):
    """A slot's owner.json, or None when it can't be read."""
    try:
        with open(os.path.join(path, "owner.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def slot_stale(path):
    """Whether a slot may be taken over: its owner's pid is dead or its ttl ran out (no owner: older than a minute)."""
    owner = slot_owner(path)
    if owner is None:
        with contextlib.suppress(OSError):
            return time.time() - os.path.getmtime(path) > 60
        return True
    if owner.get("pid") and not h0_tbase.pid_alive(owner["pid"]):
        return True
    return time.time() > owner.get("since", 0) + owner.get("ttl", 4 * 3600)


def slot_list(max_slots=None):
    """[(path, owner, stale?)] of every slot folder."""
    base = slots_dir()
    out = []
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            if re.fullmatch(r"slot-\d+", name):
                p = os.path.join(base, name)
                out.append((p, slot_owner(p), slot_stale(p)))
    return out


def slot_acquire(holder, max_slots=2, wait=0, pid=None, ttl=4 * 3600):
    """Takes a free or stale slot for the holder (or returns the one it holds) and returns its path; raises Busy
    when all max_slots are held after `wait` seconds."""
    base = slots_dir()
    os.makedirs(base, exist_ok=True)
    deadline = time.time() + wait
    while True:
        for p, owner, _ in slot_list():
            if owner and owner.get("holder") == holder:
                write_file(os.path.join(p, "owner.json"), json.dumps(dict(owner, since=time.time(), ttl=ttl)))
                return p
        for n in range(1, max_slots + 1):
            p = os.path.join(base, f"slot-{n}")
            if os.path.isdir(p) and slot_stale(p):
                gone = f"{p}.stale-{os.getpid()}-{time.time_ns()}"
                with contextlib.suppress(OSError):
                    os.rename(p, gone)
                    shutil.rmtree(gone, ignore_errors=True)
            try:
                os.mkdir(p)
            except FileExistsError:
                continue
            tmp = os.path.join(p, ".owner.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"holder": holder, "pid": pid, "since": time.time(), "ttl": ttl,
                           "at": datetime.datetime.now().isoformat(timespec="seconds")}, f)
            os.replace(tmp, os.path.join(p, "owner.json"))
            return p
        if time.time() >= deadline:
            held = ", ".join(f"{os.path.basename(p)} {(o or {}).get('holder', '?')}" for p, o, _ in slot_list())
            raise Busy(f"all {max_slots} stack slots are busy: {held}")
        time.sleep(min(10, max(0.1, deadline - time.time())))


def slot_release(holder):
    """Frees every slot the holder holds; returns their paths."""
    freed = []
    for p, owner, _ in slot_list():
        if owner and owner.get("holder") == holder:
            shutil.rmtree(p, ignore_errors=True)
            freed.append(p)
    return freed


def main(argv):
    """Runs one command and returns the exit code from the module doc."""
    p = argparse.ArgumentParser(prog="h0-resources.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("ensure")
    e.add_argument("id")
    e.add_argument("--base")
    e.add_argument("--env", action="append", default=[])
    e.add_argument("--stack", action="store_true")
    e.add_argument("--slot-wait", type=int, default=0)
    e.add_argument("--fresh", action="store_true")
    e.add_argument("--logs")
    sub.add_parser("check").add_argument("id")
    sub.add_parser("stack-stop").add_argument("id")
    sub.add_parser("watchdog")
    r = sub.add_parser("release")
    r.add_argument("id")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--force", action="store_true")
    s = sub.add_parser("slot")
    s.add_argument("action", choices=("acquire", "release", "list"))
    s.add_argument("holder", nargs="?")
    s.add_argument("--max", type=int, default=2)
    s.add_argument("--wait", type=int, default=0)
    s.add_argument("--pid", type=int)
    s.add_argument("--ttl", type=int, default=4 * 3600)
    a = p.parse_args(argv)

    try:
        if a.cmd == "slot":
            if a.action == "list":
                for path, owner, stale in slot_list():
                    o = owner or {}
                    print(f"{os.path.basename(path)}\t{o.get('holder', '?')}\tpid {o.get('pid')}\tsince {o.get('at')}"
                          + ("\tstale" if stale else ""))
                return 0
            if not a.holder:
                p.error(f"slot {a.action} needs a holder")
            if a.action == "acquire":
                print(f"SLOT={slot_acquire(a.holder, a.max, a.wait, a.pid, a.ttl)}")
            else:
                for path in slot_release(a.holder):
                    print(f"released {path}")
            return 0
        ctx = a.ctx and os.path.realpath(a.ctx) or h0_tbase.find_ctx()
        if not ctx or not os.path.isdir(ctx):
            print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
            return 2
        if a.cmd == "ensure":
            for kv in a.env:
                if "=" not in kv:
                    p.error(f"--env takes KEY=VALUE, not {kv}")
            out = ensure(ctx, a.id, a.base, a.env, a.stack, a.slot_wait, a.fresh, a.logs)
            for k, v in out.items():
                print(f"{k}={v}")
        elif a.cmd == "check":
            problems = check(ctx, a.id)
            for x in problems:
                print(x)
            return 1 if problems else 0
        elif a.cmd == "watchdog":
            for k, v in watchdog(ctx).items():
                print(f"{k}={v}")
        elif a.cmd == "stack-stop":
            name = stack_stop(ctx, a.id)
            print(f"stopped {name}" if name else "no stack recorded")
        elif a.cmd == "release":
            rc, text = release(ctx, a.id, a.dry_run, a.force)
            print(text)
            return 0 if rc == 0 else 1
    except NotFound as e:
        print(e, file=sys.stderr)
        return 4
    except Busy as e:
        print(f"busy: {e}", file=sys.stderr)
        return 3
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
