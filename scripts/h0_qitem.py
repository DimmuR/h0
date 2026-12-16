"""Auto per item: a PR follows its project's auto switches, or is on or off by itself.

    queue/auto-items.json  {"<pr>": {"mode": "on" | "off", "kind": "review" | "feedback",
                                     "set_at": iso, "rounds": k}}

Project (queue/stages.json), per kind, three levels the user sets (h0-queue.py auto reviews|feedback ...):
    off      nothing starts by itself
    prepare  rounds start by themselves (auto_github), nothing is sent
    send     rounds start by themselves and what they leave is sent (auto_github + auto_push)
Item (h0-queue.py auto <pr> on|off|project --kind review|feedback):
    on       rounds on this PR start by themselves and what they leave is sent, whatever the project says
    off      nothing on this PR starts or goes out by itself, whatever the project says
    project  back to the project's levels
rounds: rounds started by themselves on the PR since the user's last word on it (a switch set, a round queued
by hand, a send from the desk); at the workflow's caps.auto_rounds the queue starts no more and waits for the user. An item's own mode
ends when its PR is merged or closed. New changes (kind change) are never sent by the queue, whatever this says.
"""

import contextlib
import datetime
import fcntl
import os

import h0_workflow
from h0_qbase import Refused, load_config, qdir, read_json, write_json

KINDS = ("review", "feedback")
START = {"review": "reviews", "feedback": "feedback"}
SEND = {"review": "reviews", "feedback": "code"}
LEVELS = ("off", "prepare", "send")


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _path(ctx):
    return qdir(ctx, "auto-items.json")


def load(ctx):
    """The PRs' entries from auto-items.json; {} when the file is missing or not an object."""
    got = read_json(_path(ctx), {}) or {}
    return got if isinstance(got, dict) else {}


@contextlib.contextmanager
def _edit(ctx):
    """The items under an exclusive lock, written back on exit without entries that have neither mode nor rounds."""
    os.makedirs(qdir(ctx), exist_ok=True)
    with open(qdir(ctx, ".auto-items.lock"), "a", encoding="utf-8") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            items = load(ctx)
            yield items
            write_json(_path(ctx), {k: v for k, v in items.items() if v.get("mode") or v.get("rounds")})
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def mode(ctx, pr, items=None):
    """The PR's own mode, "on" or "off", or None when it follows the project."""
    got = (load(ctx) if items is None else items).get(str(pr)) or {}
    return got.get("mode") if got.get("mode") in ("on", "off") else None


def modes(ctx):
    """{pr: "on" | "off"} of the PRs with their own mode."""
    return {k: v["mode"] for k, v in load(ctx).items() if v.get("mode") in ("on", "off")}


def set_mode(ctx, pr, new, kind=None):
    """The user's word on one PR: on, off or back to the project; its round count starts again."""
    if new not in ("on", "off", "project"):
        raise Refused("say on, off or project: h0-queue.py auto 4150 on --kind review")
    if new != "project" and kind not in KINDS:
        raise Refused("say which kind: --kind review (someone's PR you review) or --kind feedback (your own PR)")
    with _edit(ctx) as items:
        if new == "project":
            items.pop(str(pr), None)
        else:
            items[str(pr)] = {"mode": new, "kind": kind, "set_at": _now(), "rounds": 0}


def user_word(ctx, pr):
    """The user acted on the PR themselves: rounds started by themselves count from 0 again."""
    with _edit(ctx) as items:
        if str(pr) in items:
            items[str(pr)]["rounds"] = 0


def started(ctx, pr):
    """Counts one more round that started by itself on the PR."""
    with _edit(ctx) as items:
        it = items.setdefault(str(pr), {})
        it["rounds"] = int(it.get("rounds") or 0) + 1


def forget(ctx, pr):
    """Its PR was merged or closed: the item's own mode ends."""
    with _edit(ctx) as items:
        items.pop(str(pr), None)


def on_items(ctx, kind, modes=("on",)):
    """The PR numbers of the given kind whose own mode is one of modes, sorted."""
    return sorted(int(k) for k, v in load(ctx).items() if v.get("mode") in modes and v.get("kind") == kind)


def may_start(ctx, pr, kind, project_on):
    """(start?, why not): the item's mode first, then the project's; never past the workflow's caps.auto_rounds
    rounds without the user."""
    items = load(ctx)
    m = mode(ctx, pr, items)
    if m == "off" or (m is None and not project_on):
        return False, None
    rounds = int((items.get(str(pr)) or {}).get("rounds") or 0)
    if rounds >= h0_workflow.cap(ctx, "auto_rounds"):
        return False, (f"PR #{pr}: {rounds} rounds started by themselves since your last word on it; "
                       f"no more until you act on it (h0-queue.py auto {pr} on --kind {kind} counts as one)")
    return True, None


def may_send(ctx, pr, project_on, at_start=None):
    """Send after a run: the item's mode now and when the run started (a run can't turn itself on), else
    the project's switch (already checked at start by the caller)."""
    now = mode(ctx, pr)
    then = (at_start or {}).get(str(pr)) if at_start is not None else now
    if "off" in (now, then):
        return False
    if now == "on" and then == "on":
        return True
    return project_on


def level(ctx, kind):
    """The project's level for the kind (off, prepare, send) from its auto switches.
    "sends what you queue" when only sending is on."""
    cfg = load_config(ctx)
    start = bool((cfg.get("auto_github") or {}).get(START[kind]))
    send = bool((cfg.get("auto_push") or {}).get(SEND[kind]))
    return "send" if start and send else "prepare" if start else "sends what you queue" if send else "off"


def set_level(ctx, kind, new):
    """Sets the kind's auto switches in stages.json to the level and returns the level now in force.
    Refuses an unknown kind or level, and a stages.json that is there but can't be read, changing nothing."""
    if kind not in KINDS or new not in LEVELS:
        raise Refused("say a kind and a level: h0-queue.py auto reviews off|prepare|send")
    path = qdir(ctx, "stages.json")
    cfg = read_json(path) if os.path.exists(path) else {}
    if not isinstance(cfg, dict):
        raise Refused(f"{path} can't be read as JSON: repair it first, nothing was changed")
    gh = dict(cfg.get("auto_github") or {})
    push = dict(cfg.get("auto_push") or {})
    gh[START[kind]] = new != "off"
    push[SEND[kind]] = new == "send"
    cfg["auto_github"], cfg["auto_push"] = gh, push
    write_json(path, cfg)
    return level(ctx, kind)


def summary(ctx):
    """For h0-desk: each kind's project level and the items with their own mode."""
    return {"levels": {k: level(ctx, k) for k in KINDS}, "cap": h0_workflow.cap(ctx, "auto_rounds"),
            "items": [{"pr": int(k), "mode": v["mode"], "kind": v.get("kind"), "set_at": v.get("set_at"),
                       "rounds": int(v.get("rounds") or 0)}
                      for k, v in sorted(load(ctx).items(), key=lambda kv: int(kv[0]))
                      if v.get("mode") in ("on", "off")]}
