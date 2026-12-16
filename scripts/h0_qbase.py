"""The queue's shared pieces: config (DEFAULT_CONFIG, stages.json), backlog and task files, the stage table, small formatters."""

import contextlib
import datetime
import fcntl
import json
import math
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import h0_machine
import h0_roadmap
import h0_tbase
import h0_tchecks
import h0_today_hook

DEFAULT_SKILL = "h0-build"


DEFAULT_CONFIG = {
    "schema": 1,
    "command": ["python3", "-I", "{h0}/scripts/token-cap.py", "--cap", "{cap}", "--log", "{run_dir}/cap.log", "--",
                "claude", "-p", "--name", "🤖 {task} {stage}", "--permission-mode", "auto",
                "--disallowedTools", "ScheduleWakeup", "--model", "{model}",
                "{prompt}"],
    "prompt": ("Read {skill_md} and follow it with the arguments: task={task} stage={stage} run={run} mode=auto "
               "deadline={deadline}\n\n"
               "h0 queue: run only stage {stage} of task {task} ({task_dir}) in auto mode, then stop. The h0 "
               "checkout is {h0}: read every h0 skill, this one and any it calls, by its path "
               "{h0}/skills/<skill>/SKILL.md, never through the Skill tool or a /h0-… command (those may point at "
               "another h0 checkout). Read the task's mailbox first. Write the stage's artifacts in the task folder "
               "and end by writing {run_dir}/result.json (outcome done|blocked|failed|stopped, reason, question, "
               "partial, notes). The queue runs h0-task.py start and end; don't. Notes for other tasks, lessons and "
               "profile fixes go to {run_dir}/outbox/ as JSON entries. Progress: append one line to {run_dir}/steps.txt "
               "when each unit of work starts and ends, and give every subagent the path as <STEPS> (h0-build's "
               "prompts.md COMMON, Progress)."),
    "job_prompt": ("Read {skill_md} and follow it, unattended, for: {job_args}\n\n"
                   "h0 queue: this is a one-off job ({task}, folder {task_dir}) that the user asked for and "
                   "already confirmed (in h0-desk or with h0-queue tell): do only that, and don't ask for their OK again, it is given. "
                   "Work in the project's main checkout {main}; nothing leaves the machine. The h0 checkout is "
                   "{h0}: read every h0 skill by its path {h0}/skills/<skill>/SKILL.md, never through the Skill "
                   "tool or a /h0-… command. End by writing {run_dir}/result.json: outcome done|blocked|failed, "
                   "notes (one or two plain sentences: what changed). When it needs a decision only the user can "
                   "make, end blocked with that question. Progress: one line to {run_dir}/steps.txt when each step starts and ends."),
    "errand_resume_prompt": ("Next one-off job, same rules as your last one: {job_args}\n\n"
                             "This job is {task} (folder {task_dir}). Steps go to {run_dir}/steps.txt; end by writing "
                             "{run_dir}/result.json (outcome, notes)."),
    "model": "opus",
    "slots": {"work": 1, "review": 1, "errand": 1},
    "errand_resume_s": 300,
    "errand_max_runs": 10,
    "provider": "claude",
    "usage_pause_min": 30,
    "tick_s": 15,
    "kill_grace_s": 30,
    "bg_wait_ms": 2700000,
    "tokens_per_pct": None,
    "min_samples": 3,
    "stage_ratio": 2.0,
    "stage_min_extra": 500_000,
    "stack_gb": 8,
    "stack_boot_min": 10,
    "stack_stages": ["self-check", "proof", "review"],
    "notify": "auto",
    "notify_quiet": "22:00-07:00",
    "skills": {
        # stage → skill table, the one place it lives: `kind:stage` → the skill whose SKILL.md the
        # session reads by path, and the stage's resource class (light = no stack,
        # no suites). stages.json may replace a row ({"skill": ..., "class": ...} or a skill name).
        "change:refine": {"skill": "h0-refine", "class": "light"},
        "change:plan": {"skill": "h0-plan", "class": "light"},
        "change:plan-check": {"skill": "h0-plan-review", "class": "light"},
        "change:implement": {"skill": "h0-implement", "class": "heavy"},
        "change:self-check": {"skill": "h0-review", "class": "heavy"},
        "change:dupe-sweep": {"skill": "h0-build", "class": "heavy"},
        "change:test-audit": {"skill": "h0-build", "class": "heavy"},
        "change:proof": {"skill": "h0-build", "class": "heavy"},
        "change:pr-draft": {"skill": "h0-build", "class": "light"},
        "change:handover": {"skill": "h0-handover", "class": "light"},
        "feedback:snapshot": {"skill": "h0-feedback", "class": "light"},
        "feedback:assess": {"skill": "h0-feedback", "class": "heavy"},
        "feedback:decide": {"skill": "h0-feedback", "class": "heavy"},
        "feedback:fix": {"skill": "h0-feedback", "class": "heavy"},
        "feedback:self-check": {"skill": "h0-feedback", "class": "heavy"},
        "feedback:replies": {"skill": "h0-feedback", "class": "light"},
        "restack:restack": {"skill": "h0-build", "class": "heavy"},
        "restack:self-check": {"skill": "h0-review", "class": "heavy"},
        "investigate:gather": {"skill": "h0-research", "class": "light"},
        "investigate:findings": {"skill": "h0-research", "class": "light"},
        "research:research": {"skill": "h0-research", "class": "light"},
        "review:review": {"skill": "h0-review", "class": "review"},
        "job:job": {"skill": "h0-hub", "class": "light"},
    },
    "default_stage": {"minutes": 30, "tokens": 1500000, "cap": 4000000},
    "stages": {
        "refine": {"minutes": 20, "tokens": 800000, "cap": 2500000},
        "plan": {"minutes": 40, "tokens": 2000000, "cap": 5000000},
        "plan-check": {"minutes": 20, "tokens": 800000, "cap": 2500000},
        "implement": {"minutes": 45, "tokens": 1500000, "cap": 4000000},
        "self-check": {"minutes": 50, "tokens": 2500000, "cap": 6000000},
        "review": {"minutes": 50, "tokens": 2500000, "cap": 6000000},
        "proof": {"minutes": 25, "tokens": 800000, "cap": 2500000},
        "pr-draft": {"minutes": 10, "tokens": 300000, "cap": 1000000},
        "handover": {"minutes": 25, "tokens": 800000, "cap": 2500000},
        "snapshot": {"minutes": 10, "tokens": 300000, "cap": 1000000},
        "assess": {"minutes": 30, "tokens": 1500000, "cap": 4000000},
        "decide": {"minutes": 40, "tokens": 2000000, "cap": 5000000},
        "fix": {"minutes": 40, "tokens": 1500000, "cap": 4000000},
        "replies": {"minutes": 15, "tokens": 500000, "cap": 1500000},
        "restack": {"minutes": 20, "tokens": 800000, "cap": 2500000},
        "gather": {"minutes": 20, "tokens": 800000, "cap": 2500000},
        "findings": {"minutes": 15, "tokens": 500000, "cap": 1500000},
        "research": {"minutes": 30, "tokens": 1500000, "cap": 4000000},
    },
}
CLASSES = ("light", "heavy", "review", "errand")
LANES = ("review", "work", "errand")
REPORT = "report.html"
HUMAN_FILES = ("handover.md", "pr-draft.md", "findings.md", "research.md", "replies.md", "feedback.md", "range-diff.md")


class Refused(Exception):
    """A queue request that can't be done; the message says why."""
    pass


def ts(t=None):
    """A time (now by default) as local ISO seconds."""
    return datetime.datetime.fromtimestamp(t or time.time()).strftime("%Y-%m-%dT%H:%M:%S")


def hm(t):
    """A time as local HH:MM."""
    return datetime.datetime.fromtimestamp(t).strftime("%H:%M")


def qdir(ctx, *parts):
    """A path under the project's queue folder."""
    return os.path.join(ctx, "queue", *parts)


def write_json(path, data):
    """Writes JSON atomically, creating the folder."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path, default=None):
    """A JSON file's data, or `default` when it is missing or not valid JSON."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def load_config(ctx):
    """The queue config: DEFAULT_CONFIG with the project's stages.json merged in (dict values one level deep);
    stack_gb from the machine's settings unless stages.json sets it."""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    own = read_json(qdir(ctx, "stages.json"), {}) or {}
    for k, v in own.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            for rk, rv in v.items():
                base = cfg[k].get(rk)
                cfg[k][rk] = {**base, **rv} if isinstance(base, dict) and isinstance(rv, dict) else rv
        else:
            cfg[k] = v
    if "stack_gb" not in own:
        cfg["stack_gb"] = h0_machine.settings().get("stack_gb", cfg["stack_gb"])
    return cfg


@contextlib.contextmanager
def backlog_edit(ctx):
    """Yields the backlog under an exclusive lock and writes it back after the block; nudges the day page.
    Refuses, changing nothing, when backlog.json is there but can't be read."""
    os.makedirs(qdir(ctx), exist_ok=True)
    with open(qdir(ctx, ".backlog.lock"), "a", encoding="utf-8") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            path = qdir(ctx, "backlog.json")
            if os.path.exists(path) and not isinstance(read_json(path), dict):
                raise Refused(f"{path} can't be read as JSON: repair it first, nothing was changed")
            b = load_backlog(ctx)
            yield b
            write_json(qdir(ctx, "backlog.json"), b)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)
    h0_today_hook.nudge(qdir(ctx))


def load_backlog(ctx):
    """The backlog with its keys filled in and retired settings dropped; empty when there is none."""
    b = read_json(qdir(ctx, "backlog.json")) or {}
    b.setdefault("schema", 1)
    b.setdefault("tasks", [])
    b.setdefault("defaults", {})
    for old in ("max_parallel", "max_stacks", "budget_pct"):
        b["defaults"].pop(old, None)
    for row in b["tasks"]:
        row.pop("priority", None)
    return b


def load_task(ctx, task_id):
    """(folder, task) for a task id; raises NotFound when there is no such task."""
    d = h0_tbase.task_dir(ctx, task_id)
    return d, h0_tbase.load(d)


def all_tasks(ctx):
    """[(folder, task)] for every task of the project; one that can't be read is skipped."""
    out = []
    for d in h0_tbase.all_task_dirs(ctx):
        try:
            out.append((d, h0_tbase.load(d)))
        except (OSError, json.JSONDecodeError):
            pass
    return out


def gh_json(args):
    """A gh call's parsed JSON output; None when gh fails, times out or prints no JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def base_of(stage):
    """A stage name without its `:` suffix."""
    return stage.partition(":")[0]


def last_result(d, task, stage):
    """The result.json of the stage's last finished run; {} when it never finished."""
    for h in reversed(task["history"]):
        if h["stage"] == stage and h["outcome"] == "done" and h.get("run"):
            return read_json(os.path.join(d, "runs", h["run"], "result.json"), {}) or {}
    return {}


def next_stage(d, task, cfg=None):
    """h0_tlife.next_stage (self-check rounds capped by the project's workflow); None when it can't tell."""
    import h0_tlife
    try:
        return h0_tlife.next_stage(d, task)
    except h0_tbase.Refused:
        return None


def stage_conf(cfg, kind, base):
    """A stage's minutes, tokens and cap: the defaults, overridden by the stage's row, then by its kind:stage row."""
    conf = dict(cfg["default_stage"])
    conf.update(cfg["stages"].get(base, {}))
    conf.update(cfg["stages"].get(f"{kind}:{base}", {}))
    return conf


def stage_row(cfg, kind, base):
    """The stage table's row for a stage: {"skill", "class", optional "model"}; a missing row runs DEFAULT_SKILL."""
    skills = cfg["skills"]
    row = skills.get(f"{kind}:{base}") or skills.get(base) or {}
    row = {"skill": row} if isinstance(row, str) else dict(row)
    row.setdefault("skill", DEFAULT_SKILL)
    return row


def model_of(cfg, kind, base):
    """The model a stage runs on: its row's model, else the config's."""
    return stage_row(cfg, kind, base).get("model") or cfg["model"]


def skill_md(cfg, kind, base, h0=None):
    """The path of the SKILL.md a stage's session reads."""
    return os.path.join(h0 or H0, "skills", stage_row(cfg, kind, base)["skill"], "SKILL.md")


def pool(cls):
    """The three queues the user sees: reviews of PRs, errands (one-off jobs: the user's messages, approvals)
    and work (every other stage). Each has its own slots, so an errand never waits for a review or a build."""
    return cls if cls in ("review", "errand") else "work"


def task_pool(task):
    """The queue a task waits in: review, errand (one-off jobs) or work."""
    kind = (task or {}).get("kind")
    return "review" if kind == "review" else "errand" if kind == "job" else "work"


def stage_class(task, base, cfg=None):
    """A stage's resource class (light, heavy, review, errand): the task's pool for reviews and jobs, else the
    task's own class, else the stage table's; refining a tracked issue counts as heavy."""
    if task["kind"] in ("review", "job"):
        return task_pool(task)
    if task.get("resource_class") in ("light", "heavy"):
        return task["resource_class"]
    if base == "refine" and task.get("source"):
        return "heavy"
    cls = stage_row(cfg, task["kind"], base).get("class") if cfg else None
    if cls in CLASSES:
        return cls
    return "heavy" if h0_tchecks.STAGES[task["kind"]][base]["class"] == "H" else "light"


def reads_skill(cfg):
    """Whether the configured command passes a prompt or SKILL.md path, so the stage's skill file must exist."""
    return any("{prompt}" in a or "{skill_md}" in a for a in cfg["command"])


def p75(values):
    vals = sorted(values)
    return vals[max(0, math.ceil(0.75 * len(vals)) - 1)]


def jsonl(path):
    """The JSON object lines of a file; bad lines are skipped, a missing file gives []."""
    rows = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for ln in f:
                with contextlib.suppress(json.JSONDecodeError):
                    row = json.loads(ln)
                    if isinstance(row, dict):
                        rows.append(row)
    return rows


def samples(ctx):
    """The project's finished stage runs, the samples for estimates."""
    return [r for r in jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl")) if r.get("outcome") == "done"]


def overlap(a, b):
    """Whether two lists of code areas share a path, one area containing the other."""
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)


def depth(ctx, task, seen=None):
    """How many levels of `needs` and parent tasks a task waits behind; a cycle stops counting."""
    seen = seen or set()
    if task["id"] in seen:
        return 0
    seen.add(task["id"])
    best = 0
    for other in list(task.get("needs") or []) + [task.get("parent")]:
        if not other or not isinstance(other, str):
            continue
        try:
            _, it = load_task(ctx, other)
        except h0_tbase.NotFound:
            continue
        best = max(best, 1 + depth(ctx, it, seen))
    return best


def profile_conf(ctx):
    """The project profile's yaml settings, {} when it can't be read."""
    try:
        import h0_resources
        return h0_resources.load_profile(ctx)[0]
    except Exception:  # noqa: BLE001 - upkeep never stops the queue
        return {}


def short(task):
    """A task's short name: its issue number for a change task with one, else its id."""
    return str(task["issue"]) if task["kind"] == "change" and task.get("issue") else task["id"]


def label(task):
    """A task's short name with its title, unless the title only repeats it."""
    return short(task) if task["title"] in (task["id"], short(task)) else f"{short(task)} {task['title']}"


def first_line(text):
    """The first line of text that is not a heading, tag, table row, rule or code fence; None when there is none."""
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s and not s.startswith(("#", "<", "|", "---", "```")):
            return s
    return None


def rel(ctx, path):
    return os.path.relpath(path, ctx)


def queue_ref(task):
    """How the user names a queued task: PR #N for a review, #N for an issue, else its id."""
    if task["kind"] == "review" and task.get("pr"):
        return f"PR #{task['pr']}"
    if task["kind"] == "feedback" and task.get("pr"):
        return f"PR #{task['pr']} feedback"
    return f"#{task['issue']}" if task.get("issue") else task["id"]


def queue_title(task):
    """A task's title when it says more than its id, short name or the default review title; else None."""
    title = task.get("title") or ""
    return None if title in (task["id"], short(task), f"Review PR #{task.get('pr')}") else title


def when_text(iso, now_=None):
    """"18:47" today, "Thu 18:47" earlier."""
    if not iso:
        return ""
    day = datetime.date.fromisoformat(iso[:10])
    today = datetime.date.fromtimestamp(now_ or time.time())
    return iso[11:16] if day == today else f"{day.strftime('%a')} {iso[11:16]}"


def many(n, one, more):
    """A count with the singular or plural word."""
    return f"{n} {one if n == 1 else more}"


def retro_offer(ctx):
    """The status line offering a retro, or None when none is due."""
    import h0_retro
    return h0_retro.due(ctx)


def find_task(ctx, ref):
    """(dir, task) for a task id, an issue number of a change task, or a roadmap id."""
    with contextlib.suppress(h0_tbase.NotFound):
        return load_task(ctx, ref)
    num = ref.lstrip("#")
    rids = {ref} | {e["id"] for _, _, e in h0_roadmap.lookup(ctx, ref)}
    hits = [(d, it) for d, it in all_tasks(ctx)
            if (num.isdigit() and it["kind"] == "change" and it.get("issue") == int(num)) or it.get("roadmap") in rids]
    if len(hits) > 1:
        raise Refused(f"{ref} names several tasks: {', '.join(it['id'] for _, it in hits)}; use the id")
    if not hits:
        raise h0_tbase.NotFound(f"no task {ref} under {ctx}")
    return hits[0]


def fmt_tokens(t):
    """Tokens as "1.2M" or "800k"; "? tokens" when unknown."""
    if t is None:
        return "? tokens"
    return f"{t / 1e6:.1f}M" if t >= 1e6 else f"{t / 1e3:.0f}k"


def fmt_min(m):
    """Minutes as text, with one decimal under ten."""
    return f"{m:.0f} min" if m >= 10 else f"{m:.1f} min"


def span_min(a, b):
    """Minutes between two ISO times; 0.0 when either is missing or bad."""
    try:
        return (datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds() / 60
    except (TypeError, ValueError):
        return 0.0
