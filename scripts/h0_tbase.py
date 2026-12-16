"""A task's files and ladder: constants, task.json load/write/lock, ids, fields, stage order and the next stage."""

import contextlib
import datetime
import fcntl
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import h0_today_hook
import h0_workflow

KINDS = ("investigate", "research", "change", "feedback", "restack", "review", "job")


LANES = ("lean", "full")


RISK_LEVELS = ("low", "medium", "high")


BLOCK_REASONS = ("question", "design", "conflict", "failed", "needs")


WAITING = ("user", "maintainer")


STATUSES = ("needs-triage", "ready", "running", "done") + tuple(f"blocked:{r}" for r in BLOCK_REASONS) \
    + tuple(f"waiting:{w}" for w in WAITING)


OUTCOMES = ("done", "blocked", "failed", "stopped", "rewound", "migrated")


GH_STAGES = ("pr-posted", "in-review", "merged")


NUMBERED = {"implement": "p", "self-check": "r"}


PROTECTED = {"schema", "id", "kind", "stage", "status", "history", "lock", "block", "redo", "created", "updated",
             "acceptance"}


CODE_STAGES = ("implement", "self-check", "fix", "restack")


SETTABLE = {"title", "source", "issue", "pr", "work", "target", "needs", "parent", "lane", "risk", "areas", "job", "when", "limit",
            "tested",
            "resource_class", "resources", "roadmap"}


LIST_FIELDS = {"needs", "areas", "risk.why"}


INT_FIELDS = {"issue", "pr"}


STRING_FIELDS = {"title", "work", "target", "lane", "risk.level", "risk.floor", "roadmap"}


KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


AC = re.compile(r"\bAC-\d+\b")


SHA = re.compile(r"\b[0-9a-f]{7,40}\b")


THREAD = re.compile(r"\bthread-\d+\b")


CODES = ("D", "Q", "B", "P")


ID_FILES = (".md", ".json", ".jsonl", ".txt")


OLD_LAYOUT = re.compile(r"^(#{3,4} (Success Criteria|Automated|Manual)|## AC (map|traceability))\b", re.M | re.I)


OLD_PLAN = "plan.md uses the old layout; re-plan it with /h0-plan"


ACCEPTANCE = os.path.join("checks", "acceptance")


CHECK_FILE = re.compile(r"\b(ac-\d+[\w-]*\.[A-Za-z]+)\b")


CHECK_EXT = (".sh", ".bash", ".py", ".js", ".mjs", ".cjs")
LADDERS = {
    "change": {"full": ("refine", "plan", "plan-check", "implement", "self-check", "proof", "pr-draft", "handover"),
               "lean": ("refine", "implement", "self-check", "handover")},
    "feedback": {"full": ("snapshot", "assess", "decide", "fix", "self-check", "replies"),
                 "lean": ("snapshot", "decide", "fix", "self-check", "replies")},
    "restack": {"full": ("restack", "self-check")},
    "investigate": {"full": ("gather", "findings")},
    "research": {"full": ("research",)},
    "review": {"full": ("review",)},
    "job": {"full": ("job",)},
}
DEFAULT_TARGET = {"change": "handover", "feedback": "assess", "restack": "self-check:r1",
                  "investigate": "findings", "research": "research", "review": "review",
                  "job": "job"}
LEAN_TARGET = {"feedback": "replies"}
TASK_GLOBS = ("work/*/tasks/{id}", "tasks/{id}",
              "work/*/tasks/*/feedback/{id}", "work/*/tasks/*/restack/{id}")


class Refused(Exception):
    """What a task command won't do; the message says why."""
    pass


class NotFound(Exception):
    pass


def now():
    """The local time to the second, as task files stamp it."""
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def read(d, name):
    """The text of the file name in folder d, or None when it is missing."""
    path = os.path.join(d, name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.read()


def section(text, title):
    """The text under the first `## ` heading matching title (a regex, any case) up to the next; None when missing."""
    m = re.search(rf"^## [^\n]*(?:{title})[^\n]*\n(.*?)(?=^## |\Z)", text or "", re.M | re.S | re.I)
    return m.group(1) if m else None


def bullets(text):
    return [ln.strip()[2:].strip() for ln in (text or "").splitlines() if ln.strip().startswith(("- ", "* "))]


def progress_phases(plan):
    """{phase number: its checkbox lines} from the plan's Progress section; {} without one."""
    prog = section(plan, "Progress")
    if prog is None:
        return {}
    phases = {}
    for m in re.finditer(r"^### Phase (\d+)[^\n]*\n(.*?)(?=^### |\Z)", prog, re.M | re.S):
        phases[int(m.group(1))] = [ln.strip() for ln in m.group(2).splitlines() if re.match(r"\s*- \[[ xX]\]", ln)]
    return phases


def answered(body):
    """True when a question's body has a filled-in Answer line."""
    return re.search(r"^\s*(?:- )?\**Answer\**:[ \t*]*[^\s*]", body or "", re.M | re.I) is not None


def answered_by_user(body):
    """A provisional question is settled only by the user's answer: a run that fills its own Answer line
    would hide it from the confirm list."""
    m = re.search(r"^\s*(?:- )?\**Answer\**:[ \t*]*(.*)$", body or "", re.M | re.I)
    return bool(m and re.search(r"\buser\b", m.group(1), re.I))


def settled(body):
    """Whether a question is settled: by any answer, a provisional one only by the user's."""
    provisional = re.search(r"blocks:\s*provisional", body or "", re.I)
    return answered_by_user(body) if provisional else answered(body)


def open_questions(text):
    """Titles of the `blocks: yes` questions with no answer yet."""
    out = []
    for m in re.finditer(r"^#{2,3} ([^\n]*)\n(.*?)(?=^#{2,3} |\Z)", text or "", re.M | re.S):
        body = m.group(2)
        if re.search(r"blocks:\s*yes", body, re.I) and not answered(body):
            out.append(m.group(1).strip())
    return out


def provisional_questions(text):
    """(title, body) of each `blocks: provisional` section with no answer yet."""
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"^#{2,3} ([^\n]*)\n(.*?)(?=^#{2,3} |\Z)", text or "",
                                                                   re.M | re.S)
            if re.search(r"blocks:\s*provisional", m.group(2), re.I) and not answered_by_user(m.group(2))]


def pending_redo(task):
    """The task's redo entries not done yet."""
    return [r for r in task.get("redo") or [] if not r.get("done")]


def redo_stage(task):
    """The self-check round that applies a changed provisional answer, when the task is past implement."""
    if not pending_redo(task):
        return None
    kind = task["kind"]
    base, _ = parse_stage(kind, task["stage"])
    if base in GH_STAGES or base == "none" or "self-check" not in ladder(kind, task.get("lane")):
        return None
    if order_list(kind).index(base) < order_list(kind).index("self-check"):
        return None
    rounds = [parse_stage(kind, h["stage"])[1] for h in task["history"]
              if h["outcome"] == "done" and h["stage"].startswith("self-check:")]
    return stage_name("self-check", max(rounds, default=0) + 1)


def git(*args, cwd=None):
    """Runs git without raising; the finished process with its text output."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def profile_conf(ctx):
    """The profile's yaml blocks merged (as h0_resources.load_profile reads them), {} when unreadable."""
    text = read(os.path.join(ctx, "project"), "profile.md") or ""
    try:
        import yaml
        conf = {}
        for block in re.findall(r"```ya?ml\n(.*?)```", text, re.S):
            conf.update(yaml.safe_load(block) or {})
        return conf
    except Exception:
        return {}


def uses_prs(ctx):
    """Whether the project's work ends in pull requests (its workflow's `prs`, default yes)."""
    return h0_workflow.prs(ctx)


def ctx_of_dir(d):
    """The _h0_context folder d sits in, or None."""
    p = os.path.realpath(d)
    while p != os.path.dirname(p):
        if os.path.basename(p) == "_h0_context":
            return p
        p = os.path.dirname(p)
    return None


def task_ladder(task, d):
    """The task's ladder in its project: its workflow's lane when it names one (a subset of h0's stages
    in h0's order), else h0's; a project without pull requests has no pr-draft stage."""
    kind, ctx = task["kind"], ctx_of_dir(d)
    rungs = ladder(kind, task.get("lane"))
    own = h0_workflow.lane(ctx, kind, norm_lane(kind, task.get("lane"))) if ctx else None
    if own:
        known = order_list(kind)
        if any(r not in known for r in own) or [known.index(r) for r in own] != sorted(known.index(r) for r in own):
            raise Refused(f"workflow.yaml lanes.{kind}: {', '.join(own)} is not a subset of h0's stages in "
                          f"h0's order ({', '.join(LADDERS[kind]['full'])})")
        rungs = own
    if "pr-draft" in rungs and ctx and not uses_prs(ctx):
        rungs = tuple(r for r in rungs if r != "pr-draft")
    return rungs


def frontend_globs(ctx):
    """The profile's paths.frontend."""
    conf = profile_conf(ctx)
    if not conf:
        return []
    globs = (conf.get("paths") or {}).get("frontend") if isinstance(conf.get("paths"), dict) else None
    return [globs] if isinstance(globs, str) else [g for g in globs or [] if isinstance(g, str)]


def under(path, pattern):
    """True when path, or anything inside it, matches the glob pattern."""
    path = path.removeprefix("./")
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(path.rstrip("/") + "/x", pattern)


def default_target(kind, lane):
    """Where a new task stops unless told otherwise. A lean feedback task runs its whole round (level 2): the
    queue's decide settles the threads under the decider's stop rules and the round ends as a bundle to send."""
    return LEAN_TARGET.get(kind, DEFAULT_TARGET[kind]) if norm_lane(kind, lane) == "lean" else DEFAULT_TARGET[kind]


def ladder(kind, lane):
    """The stages of a kind's lane: the named lane, else lean, else full."""
    lanes = LADDERS[kind]
    return lanes.get(lane) or lanes.get("lean") or lanes["full"]


def norm_lane(kind, lane):
    """The lane a run of this kind counts as: a lane its kind has, else lean when it has one (a missing lane,
    or an old one such as fast, runs the lean ladder), else None."""
    lanes = LADDERS.get(kind) or {}
    if lane in lanes:
        return lane
    return "lean" if "lean" in lanes else None


def lane_of(task):
    """The lane a task runs: lean for a change unless set to full."""
    return norm_lane(task["kind"], task.get("lane"))


def order_list(kind):
    """Every stage of a kind in order: its full ladder, plus the GitHub stages for a change."""
    return LADDERS[kind]["full"] + (GH_STAGES if kind == "change" else ())


def parse_stage(kind, s):
    """(base stage, phase or round number) of a stage name such as implement:p2; ('none', 0) for none.
    Refuses a stage the kind doesn't have, or a missing or stray number."""
    if s == "none":
        return "none", 0
    base, _, num = s.partition(":")
    if base not in order_list(kind):
        raise Refused(f"{s}: not a {kind} stage")
    if base in NUMBERED:
        m = re.fullmatch(rf"{NUMBERED[base]}(\d+)", num)
        if not m or int(m.group(1)) < 1:
            raise Refused(f"{s}: write {base}:{NUMBERED[base]}<N>")
        return base, int(m.group(1))
    if num:
        raise Refused(f"{s}: {base} takes no number")
    return base, 0


def order(kind, s):
    """A sort key for a stage on its kind's ladder; none comes first."""
    base, n = parse_stage(kind, s)
    return (-1, 0) if base == "none" else (order_list(kind).index(base), n)


def stage_name(base, n):
    """The full stage name: p<n> or r<n> added for implement and self-check."""
    return f"{base}:{NUMBERED[base]}{n}" if base in NUMBERED else base


def phase_count(d):
    """How many phases plan.md's Progress section lists, None when it lists none."""
    return len(progress_phases(read(d, "plan.md"))) or None


def next_stages(task, d):
    """The stages the task can run next, the default first: a redo round, another phase or self-check round, else the
    next rung (a feedback fix that made no commits skips its self-check); [] once the task is on GitHub."""
    kind, cur = task["kind"], task["stage"]
    rungs = task_ladder(task, d)
    base, n = parse_stage(kind, cur)
    if base == "none":
        return [stage_name(rungs[0], 1)]
    if base in GH_STAGES:
        return []
    redo = redo_stage(task)
    if redo:
        return [redo]
    after = [r for r in rungs if order_list(kind).index(r) > order_list(kind).index(base)]
    following = [stage_name(after[0], 1)] if after else []
    if base == "implement":
        phases = 1 if lane_of(task) == "lean" else phase_count(d)
        if phases is None:
            return [stage_name(base, n + 1)] + following
        return [stage_name(base, n + 1)] if n < phases else following
    if base == "self-check":
        return [stage_name(base, n + 1)] + following
    if kind == "feedback" and base == "fix" and following and after[0] == "self-check" and round_commits(task) == 0:
        return [stage_name(after[1], 1)] if len(after) > 1 else []
    return following


def round_commits(task):
    """Commits a feedback round made on its branch since it started (resources.start_sha), None when
    that can't be told (no worktree, branch or start recorded)."""
    res = task.get("resources") or {}
    wt, branch, start = res.get("worktree"), res.get("branch"), res.get("start_sha")
    if not (wt and branch and start and os.path.isdir(wt)):
        return None
    r = git("rev-list", "--count", f"{start}..{branch}", cwd=wt)
    return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None


def h0_commit():
    """h0's own short HEAD sha, or None."""
    r = git("rev-parse", "--short", "HEAD", cwd=H0)
    return r.stdout.strip() if r.returncode == 0 else None


def find_ctx(start=None):
    """The _h0_context in start (default: the current folder) or a folder above, else beside the main checkout of
    its git repo; None when there is none."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isdir(os.path.join(d, "_h0_context")):
            return os.path.realpath(os.path.join(d, "_h0_context"))
        if d == os.path.dirname(d):
            break
        d = os.path.dirname(d)
    r = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=start)
    if r.returncode == 0:
        cand = os.path.join(os.path.dirname(r.stdout.strip()), "_h0_context")
        if os.path.isdir(cand):
            return os.path.realpath(cand)
    return None


def all_task_dirs(ctx):
    """Every task folder in the project, feedback and restack rounds included, sorted."""
    found = []
    for pattern in TASK_GLOBS:
        found += [os.path.dirname(p) for p in glob.glob(os.path.join(ctx, pattern.format(id="*"), "task.json"))]
    return sorted(set(found))


def round_read(ctx, pr):
    """When the newest finished feedback round of PR `pr` read it on GitHub (its snapshot's start, local time as
    task files stamp it), or None when no finished round read it. A dropped or superseded round answered nothing,
    so it doesn't count."""
    seen = []
    for d in all_task_dirs(ctx):
        with contextlib.suppress(OSError, ValueError):
            t = load(d)
            if t.get("kind") == "feedback" and t.get("pr") == pr and t.get("status") == "done" \
                    and not t.get("dropped") and not t.get("superseded_by"):
                seen += [h["start"] for h in t.get("history") or []
                         if h.get("stage") == "snapshot" and h.get("outcome") == "done" and h.get("start")]
    return max(seen, default=None)


def task_dir(ctx, task_id):
    """The folder of the task with this id; NotFound when there is none or more than one."""
    hits = sorted({os.path.dirname(p) for pattern in TASK_GLOBS
                   for p in glob.glob(os.path.join(ctx, pattern.format(id=glob.escape(task_id)), "task.json"))})
    if not hits:
        raise NotFound(f"no task {task_id} under {ctx}")
    if len(hits) > 1:
        raise NotFound(f"task {task_id} is ambiguous: {' '.join(hits)}")
    return hits[0]


def load(d):
    """The task.json in folder d."""
    with open(os.path.join(d, "task.json"), encoding="utf-8") as f:
        return json.load(f)


def write_atomic(d, task):
    """Writes task.json atomically and fsynced, then nudges the day page to redraw.
    Refuses a bad status, stage or history outcome before writing."""
    if task["status"] not in STATUSES:
        raise Refused(f"bad status {task['status']}")
    parse_stage(task["kind"], task["stage"])
    if any(h["outcome"] not in OUTCOMES for h in task["history"]):
        raise Refused("bad history outcome")
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".task.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(task, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(d, "task.json"))
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    h0_today_hook.nudge(d)


@contextlib.contextmanager
def locked(d):
    """Holds the task folder's exclusive lock (.task.lock) for the block."""
    with open(os.path.join(d, ".task.lock"), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


@contextlib.contextmanager
def editing(d):
    """Yields the task under its lock and writes it back, stamped updated, when the block ends."""
    with locked(d):
        task = load(d)
        yield task
        task["updated"] = now()
        write_atomic(d, task)


def next_id(d, code):
    """The next id for code (D-n, Q-n, ...) in the task, a round counting in its change: above ids.json's counter
    and every id already written in its files; records it in ids.json. Refuses an unknown code."""
    if code not in CODES:
        raise Refused(f"code must be one of {', '.join(CODES)}")
    rx = re.compile(rf"\b{code}-(\d+)\b")
    if os.path.isfile(os.path.join(d, "task.json")) and load(d).get("kind") in ("feedback", "restack"):
        d = os.path.dirname(os.path.dirname(d))
    with open(os.path.join(d, ".ids.lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = os.path.join(d, "ids.json")
        counters = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                counters = json.load(f)
        top = counters.get(code, 0)
        for root, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if x != "runs"]
            for name in files:
                if name.endswith(ID_FILES) and name != "ids.json":
                    with open(os.path.join(root, name), encoding="utf-8", errors="replace") as f:
                        top = max([top, *(int(n) for n in rx.findall(f.read()))])
        counters[code] = top + 1
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".ids.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(counters, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    return f"{code}-{top + 1}"


def get_path(task, field):
    """The value at a dotted field path in the task; Refused when any part is missing."""
    v = task
    for k in field.split("."):
        if not isinstance(v, dict) or k not in v:
            raise Refused(f"no field {field}")
        v = v[k]
    return v


def pid_alive(pid):
    """True when a process with this pid exists, even one owned by another user; False for a bad pid."""
    try:
        os.kill(int(pid), 0)
    except (ProcessLookupError, ValueError, TypeError):
        return False
    except PermissionError:
        return True
    return True


def needs_unmet(ctx, task):
    """The task's `needs` not met yet, each with why: no such task, or not done and short of its target. A
    superseded need is met by the task that replaced it (followed down the chain)."""
    unmet = []
    for nid in task.get("needs") or []:
        why = need_unmet(ctx, nid)
        if why:
            unmet.append(f"{nid} ({why})")
    return unmet


def need_unmet(ctx, nid):
    """Why the needed task `nid` is not met yet, or None when it is; a superseded one stands for its replacement."""
    seen, via = set(), ""
    while True:
        try:
            other = load(task_dir(ctx, nid))
        except NotFound:
            return f"{via}no such task"
        if other.get("superseded_by") and other["superseded_by"] not in seen:
            seen.add(nid)
            nid = other["superseded_by"]
            via = f"superseded by {nid}, "
            continue
        if other["status"] != "done" and order(other["kind"], other["stage"]) < order(other["kind"], other["target"]):
            return f"{via}at {other['stage']}, needs {other['target']}"
        return None
