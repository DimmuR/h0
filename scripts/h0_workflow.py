"""A project's workflow: h0's default (templates/workflow.yaml) with the project's
_h0_context/project/workflow.yaml over it (mappings merge key by key, any other value the project
sets replaces the default's).

    load(ctx)          the merged settings
    team(ctx)          GitHub author associations that count as the team
    bots(ctx)          trusted review bots: [{"name", "logins", "counts_when"}]
    bot_of(bots, login)  the trusted bot behind a login, else None
    asks(bot, body)    whether a comment of that bot asks for something
    prs(ctx)           whether work ends in a pull request
    lane(ctx, kind, lane)  the stages a lane of that kind runs, or None when the workflow names none
    cap(ctx, name)     a round cap (self_check_rounds, auto_rounds)
    step(ctx, group)   how a step of a task waiting for the user reads: {"word", "turn", "cmd", "skip"}
"""
import os
import re

import h0_platform

yaml = h0_platform.yaml_or_exit()

H0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(H0, "templates", "workflow.yaml")


def _yaml(path):
    """The mapping in a YAML file; {} when the file is missing or empty. Raises ValueError when it is not a mapping."""
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        return {}
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a mapping")
    return data


def _merge(base, over):
    """base with over on top: nested mappings merge key by key, any other value in over replaces base's."""
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(ctx):
    """The project's workflow settings merged over h0's default; the default alone when ctx is empty."""
    conf = _yaml(DEFAULT)
    if ctx:
        conf = _merge(conf, _yaml(os.path.join(ctx, "project", "workflow.yaml")))
    return conf


def team(ctx):
    """The GitHub author associations that count as the team."""
    return tuple(load(ctx).get("team") or ())


def _bare(login):
    """A login lowercased, without its [bot] suffix."""
    return (login or "").lower().removesuffix("[bot]")


def bots(ctx):
    """The trusted review bots: [{"name", "logins", "counts_when"}]; a bot with no logins is left out."""
    out = []
    for b in load(ctx).get("bots") or []:
        logins = {_bare(x) for x in b.get("logins") or []}
        if logins:
            out.append({"name": b.get("name") or sorted(logins)[0], "logins": logins,
                        "counts_when": b.get("counts_when") or None})
    return out


def bot_of(bots_, login):
    bare = _bare(login)
    return next((b for b in bots_ or () if bare in b["logins"]), None)


def asks(bot, body):
    """Whether the bot's comment asks for something: always when the bot has no counts_when pattern."""
    return not bot["counts_when"] or bool(re.search(bot["counts_when"], body or ""))


def prs(ctx):
    """Whether work ends in a pull request: yes unless the workflow sets prs to false."""
    return load(ctx).get("prs") is not False


def lane(ctx, kind, lane_):
    """The stages a lane of that kind runs, or None when the workflow names none."""
    stages = ((load(ctx).get("lanes") or {}).get(kind) or {}).get(lane_)
    return tuple(stages) if stages else None


def cap(ctx, name):
    """A round cap from the workflow's caps (self_check_rounds, auto_rounds); KeyError when it names none."""
    return int((load(ctx).get("caps") or {})[name])


def step(ctx, group):
    """How a step of a task waiting for the user reads: {"word", "turn", "cmd", "skip"}."""
    s = (load(ctx).get("steps") or {}).get(group) or {}
    return {"word": s.get("word"), "turn": s.get("turn"), "cmd": s.get("cmd"), "skip": bool(s.get("skip"))}
