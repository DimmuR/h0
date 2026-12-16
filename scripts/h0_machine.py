"""This machine's h0 queue: the projects it serves, provider usage thresholds, pause, heartbeat.

One queue per machine (h0-queue.py serve, installed as a user service). Settings live with h0's own
notes, in <h0 checkout>/_h0_context/machine/queue.json (H0_MACHINE_DIR overrides); live state in
<state>/h0/queue/ (XDG_STATE_HOME, else ~/.local/state, on every platform). A machine file holds machine facts only (which
projects, thresholds, pause); everything about a project stays in its _h0_context.

    queue.json: {"projects": ["/path/to/main-checkout", ...],
                 "providers": {"claude": {"weekly_max_pct": 90, "models": {"Fable": 90}}},
                 "usage_max_age_s": 900, "stack_gb": 8}

stack_gb: the memory one dev stack needs (a project's queue/stages.json may still set its own).
Live state: heartbeat.json (each tick: pid, running, held, stacks), last-exit.json, paused.json, and
memory.jsonl ({at, available_gb, stacks} every 4th tick, the last 24 h).
"""

import contextlib
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time

import h0_platform

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"projects": [], "providers": {"claude": {"weekly_max_pct": 90, "models": {}}}, "usage_max_age_s": 900,
            "stack_gb": 8}
SETTABLE = {"weekly_max_pct": (1, 100), "stack_gb": (1, 256)}


def config_dir():
    """The folder of the machine's queue settings: H0_MACHINE_DIR, else h0's own _h0_context/machine."""
    return os.environ.get("H0_MACHINE_DIR") or os.path.join(os.path.dirname(HERE), "_h0_context", "machine")


def state_dir():
    """The folder of the queue's live state: <XDG_STATE_HOME>/h0/queue."""
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "h0", "queue")


def settings_path():
    return os.path.join(config_dir(), "queue.json")


def _read(path, default=None):
    """The JSON in path, or default when it is missing or unreadable."""
    with contextlib.suppress(OSError, json.JSONDecodeError):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def _write(path, data):
    """Writes data as JSON to path atomically (temp file, then rename), creating its folder."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def settings():
    """The machine's queue settings: queue.json over the defaults, provider entries merged one level down."""
    s = json.loads(json.dumps(DEFAULTS))
    own = _read(settings_path(), {}) or {}
    for k, v in own.items():
        if isinstance(v, dict) and isinstance(s.get(k), dict):
            for pk, pv in v.items():
                base = s[k].get(pk)
                s[k][pk] = {**base, **pv} if isinstance(base, dict) and isinstance(pv, dict) else pv
        else:
            s[k] = v
    return s


def save_settings(s):
    _write(settings_path(), s)


@contextlib.contextmanager
def editing_settings():
    """Yields the settings under an exclusive lock and writes them back after the block. Refuses, changing
    nothing, when queue.json is there but can't be read."""
    os.makedirs(config_dir(), exist_ok=True)
    with open(os.path.join(config_dir(), ".queue.lock"), "a", encoding="utf-8") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        path = settings_path()
        if os.path.exists(path) and not isinstance(_read(path), dict):
            raise Refused(f"{path} can't be read as JSON: repair it first, nothing was changed")
        s = settings()
        yield s
        save_settings(s)


def set_setting(key, value, provider="claude"):
    """weekly_max_pct (the provider's weekly threshold), <Model>_max_pct (one model's, e.g. Fable_max_pct) or
    stack_gb; refuses anything else or a value out of range. Returns the stored value."""
    model = key[:-len("_max_pct")] if key.endswith("_max_pct") and key != "weekly_max_pct" else None
    lo, hi = SETTABLE.get(key) or ((1, 100) if model else (None, None))
    if lo is None:
        raise Refused(f"{key}: not a setting (weekly_max_pct, <Model>_max_pct, stack_gb)")
    try:
        v = int(value)
    except (TypeError, ValueError):
        raise Refused(f"{key} must be a whole number from {lo} to {hi}") from None
    if not lo <= v <= hi:
        raise Refused(f"{key} must be from {lo} to {hi}")
    with editing_settings() as s:
        if key == "stack_gb":
            s["stack_gb"] = v
        else:
            prov = s.setdefault("providers", {}).setdefault(provider, {"weekly_max_pct": 90, "models": {}})
            if model:
                prov.setdefault("models", {})[model] = v
            else:
                prov["weekly_max_pct"] = v
    return v


class Refused(Exception):
    """What a machine queue setting won't take; the message says why."""
    pass


def ctx_of(path):
    """The _h0_context of a project, given its main checkout or the context folder itself."""
    p = os.path.realpath(os.path.expanduser(path))
    if os.path.basename(p) == "_h0_context" and os.path.isdir(p):
        return p
    if os.path.isdir(os.path.join(p, "_h0_context")):
        return os.path.join(p, "_h0_context")
    raise Refused(f"no _h0_context in {p} (run /h0-init there first)")


def projects():
    """The contexts this machine's queue serves, in the order they were added; a folder that is gone is skipped."""
    out = []
    for p in settings()["projects"]:
        with contextlib.suppress(Refused):
            c = ctx_of(p)
            if c not in out:
                out.append(c)
    return out


def add_project(path):
    """Adds a project to the queue by its main checkout; (main checkout, False when it was already there).
    Refuses a folder without _h0_context."""
    ctx = ctx_of(path)
    main = os.path.dirname(ctx)
    with editing_settings() as s:
        if any(os.path.realpath(os.path.expanduser(p)) in (main, ctx) for p in s["projects"]):
            return main, False
        s["projects"].append(main)
    return main, True


def remove_project(path):
    """Removes a project given its main checkout or _h0_context; returns the path.
    Refuses one the queue does not serve."""
    p = os.path.realpath(os.path.expanduser(path))
    with editing_settings() as s:
        keep = [x for x in s["projects"] if os.path.realpath(os.path.expanduser(x)) not in (p, os.path.dirname(p))
                and os.path.join(os.path.realpath(os.path.expanduser(x)), "_h0_context") != p]
        if len(keep) == len(s["projects"]):
            raise Refused(f"{p} is not one of this machine's projects")
        s["projects"] = keep
    return p


def pause_path(ctx=None):
    """The pause file: the project's queue/paused.json with ctx, else the machine's."""
    return os.path.join(ctx, "queue", "paused.json") if ctx else os.path.join(state_dir(), "paused.json")


def paused(ctx=None):
    """{"since", "why"} when the machine (or, with ctx, that project) is paused, else None."""
    return _read(pause_path(ctx))


def pause(ctx=None, why=None):
    """Pauses the machine's queue (or, with ctx, that project's) and returns the {since, why} record."""
    rec = {"since": time.strftime("%Y-%m-%dT%H:%M:%S"), "why": why or "paused by you"}
    _write(pause_path(ctx), rec)
    return rec


def resume(ctx=None):
    """Lifts the machine's (or, with ctx, that project's) pause; False when it wasn't paused."""
    with contextlib.suppress(FileNotFoundError):
        os.remove(pause_path(ctx))
        return True
    return False


def heartbeat_path():
    return os.path.join(state_dir(), "heartbeat.json")


def memory_path():
    return os.path.join(state_dir(), "memory.jsonl")


def sample_memory(available, stacks, now=None, keep_s=86400):
    """Appends {at, available_gb, stacks}; drops samples older than keep_s once the oldest is an hour past it."""
    now = now or time.time()
    path = memory_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "epoch": round(now, 1),
           "available_gb": None if available is None else round(available, 1), "stacks": stacks}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    with contextlib.suppress(OSError, ValueError, json.JSONDecodeError):
        with open(path, encoding="utf-8") as f:
            first = json.loads(f.readline())
        if now - first.get("epoch", now) > keep_s + 3600:
            keep = [ln for ln in memory_rows() if now - ln.get("epoch", 0) <= keep_s]
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in keep)
            os.replace(tmp, path)


def memory_rows(since=0):
    """The memory samples taken at or after since (epoch seconds), oldest first; unreadable lines skipped."""
    out = []
    with contextlib.suppress(OSError):
        with open(memory_path(), encoding="utf-8") as f:
            for ln in f:
                with contextlib.suppress(json.JSONDecodeError):
                    r = json.loads(ln)
                    if r.get("epoch", 0) >= since:
                        out.append(r)
    return out


def hold(paused_rec=None, limit_until=0.0, reading=None, provider="claude", now=None, s=None):
    """Why the queue starts no new stage anywhere right now, else None: {"code": paused | usage_limit |
    weekly_usage, "text", "since"}. The dispatcher asks this same function each tick."""
    now = now or time.time()
    if paused_rec:
        return {"code": "paused", "text": f"queue paused: {paused_rec.get('why') or 'paused'}",
                "since": paused_rec.get("since")}
    if now < (limit_until or 0):
        until = time.strftime("%H:%M", time.localtime(limit_until))
        return {"code": "usage_limit", "text": f"account usage limit hit; no new stage until {until}", "since": None,
                "until": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(limit_until))}
    over = over_threshold(provider, None, reading, s)
    if over:
        return {"code": "weekly_usage", "text": over, "since": (reading or {}).get("at")}
    return None


def read_usage_cache():
    """The newest usage reading on disk (h0-usage.py's cache), without running anything; None when there is none."""
    path = os.path.join(os.path.expanduser("~"), ".cache", "h0", "usage.json")
    return _read(path)


def beat(pid, started, running, tick_s, extra=None):
    """Writes the queue's heartbeat for this tick: pid, start, time, tick length, running stages and extras."""
    _write(heartbeat_path(), {"pid": pid, "pid_start": h0_platform.start_mark(pid), "started": started,
                              "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                              "epoch": time.time(), "tick_s": tick_s, "running": running, **(extra or {})})


def ended(pid, why, rc=0):
    """Records why and how the queue process exited (last-exit.json), so a stop is not taken for a crash."""
    _write(os.path.join(state_dir(), "last-exit.json"),
           {"pid": pid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "why": why, "rc": rc})


def pid_alive(pid):
    """True when a process with this pid exists, even one owned by another user."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def queue_alive(hb):
    """Whether the heartbeat's process still runs and is the queue that wrote it: a later process that took
    the number of a stopped queue started after the queue did. Without a start time, alive is enough."""
    pid = hb.get("pid") or -1
    if not pid_alive(pid):
        return False
    try:
        then = time.mktime(time.strptime(hb.get("started"), "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        then = None
    return h0_platform.same_process(pid, hb.get("pid_start"), then)


def service_state(now=None):
    """How the machine's queue is: {"state": running|stopped|crashed|never, "pid", "since", "text"}.
    Running: its process is alive and beat within 3 ticks. Crashed: it beat, then went quiet without a
    clean exit record after that beat."""
    now = now or time.time()
    hb = _read(heartbeat_path())
    if not hb:
        return {"state": "never", "pid": None, "since": None, "text": "the queue has never run on this machine"}
    alive = queue_alive(hb)
    fresh = now - (hb.get("epoch") or 0) < 3 * (hb.get("tick_s") or 15) + 60
    if alive and fresh:
        return {"state": "running", "pid": hb["pid"], "since": hb.get("started"), "text": "running",
                "running": hb.get("running") or []}
    if alive:
        return {"state": "stuck", "pid": hb["pid"], "since": hb.get("started"),
                "text": f"its process runs but last beat at {hb.get('at', '?')[11:16]}", "running": hb.get("running") or []}
    ex = _read(os.path.join(state_dir(), "last-exit.json")) or {}
    if ex.get("pid") == hb.get("pid") and ex.get("rc", 0) == 0:
        return {"state": "stopped", "pid": None, "since": ex.get("at"), "text": f"stopped at {ex.get('at', '?')[11:16]}"
                + (f" ({ex['why']})" if ex.get("why") else "")}
    return {"state": "crashed", "pid": None, "since": hb.get("at"),
            "text": f"stopped unexpectedly after {hb.get('at', '?')[11:16]}"
            + (f": {ex['why']}" if ex.get("pid") == hb.get("pid") and ex.get("why") else "")}


def usage(h0, max_age):
    """The Claude plan's usage reading (h0-usage.py, cached max_age seconds), else None (unknown)."""
    with contextlib.suppress(OSError, subprocess.SubprocessError, json.JSONDecodeError):
        r = subprocess.run([sys.executable, "-I", os.path.join(h0, "scripts", "h0-usage.py"), "--max-age", str(max_age)],
                           capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL, check=False)
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout.strip().splitlines()[-1])
    return None


def over_threshold(provider, model, reading, s=None):
    """Why a new task must not start on this provider now (its weekly usage is at or past the threshold
    in settings), else None. An unknown reading never blocks."""
    s = s or settings()
    conf = (s.get("providers") or {}).get(provider) or {}
    if not reading:
        return None
    weekly = (reading.get("weekly") or {}).get("percent")
    cap = conf.get("weekly_max_pct")
    if cap is not None and weekly is not None and weekly >= cap:
        return f"weekly usage {weekly}% ≥ {cap}% (settings: providers.{provider}.weekly_max_pct)"
    for name, mcap in (conf.get("models") or {}).items():
        if model and name.lower() in model.lower():
            pct = ((reading.get("models") or {}).get(name) or {}).get("percent")
            if pct is not None and pct >= mcap:
                return f"{name} weekly usage {pct}% ≥ {mcap}% (settings: providers.{provider}.models.{name})"
    return None
