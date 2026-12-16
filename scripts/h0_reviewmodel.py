"""The blind reviewers' model (disbelieve, hunter): a project's primary and secondary, and when to switch.

    queue/stages.json  "review_models": {"primary": "claude:fable", "secondary": "claude:opus",
                                         "switch_at_pct": 80}

A first pass (round 1, not a feedback round) runs on the primary while its usage is under switch_at_pct,
else on the secondary; later and feedback rounds run on the secondary. Usage is the model's own weekly
gauge when it has one (claude:fable), else its provider's weekly. A reading that fails counts as full.
Without review_models every reviewer runs on the session's model.
"""

import json
import subprocess
import sys
from pathlib import Path

from h0_qbase import Refused, qdir, read_json, write_json

HERE = Path(__file__).resolve().parent
MODELS = {
    "claude:fable": {"alias": "fable", "gauge": "Fable"},
    "claude:opus": {"alias": "opus", "gauge": None},
    "claude:sonnet": {"alias": "sonnet", "gauge": None},
}


def load(ctx):
    """The project's review_models setting from stages.json, or None when unset or naming an unknown model."""
    conf = (read_json(qdir(ctx, "stages.json"), {}) or {}).get("review_models")
    return conf if isinstance(conf, dict) and conf.get("primary") in MODELS and conf.get("secondary") in MODELS else None


def claude_usage():
    """The usage reading from h0-usage.py (at most 10 minutes old), or None when it can't be read."""
    try:
        r = subprocess.run([sys.executable, "-I", str(HERE / "h0-usage.py"), "--max-age", "600"],
                           capture_output=True, text=True, check=False, timeout=120)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, OSError, IndexError, ValueError):
        return None


def usage_pct(model, reading):
    """The model's used weekly percent from a usage reading: its own gauge if it has one, else the weekly one.
    None when the reading lacks it."""
    gauge = MODELS[model]["gauge"]
    try:
        return reading["models"][gauge]["percent"] if gauge else reading["weekly"]["percent"]
    except (KeyError, TypeError):
        return None


def pick(conf, round_, kind, reading_of=None):
    """(alias, why) for the blind reviewers, or (None, why) for the session's model. reading_of() runs only
    when a first pass needs the primary's usage."""
    if not conf:
        return None, "no review_models: the session's model"
    second = MODELS[conf["secondary"]]["alias"]
    if kind == "feedback":
        return second, "feedback round"
    if round_ != 1:
        return second, "later round"
    pct = usage_pct(conf["primary"], (reading_of or claude_usage)())
    limit = conf.get("switch_at_pct", 80)
    if pct is not None and pct < limit:
        return MODELS[conf["primary"]]["alias"], "first pass"
    return second, f"first pass, {conf['primary']} " + ("usage unknown" if pct is None else f"at {pct}% (switch at {limit}%)")


def set_models(ctx, primary=None, secondary=None, switch_at_pct=None, off=False):
    """Changes the project's review_models in stages.json and returns the new setting (None when turned off).
    Refuses an unknown model or a switch_at_pct outside 1-100; unset fields start from fable/opus/80."""
    path = qdir(ctx, "stages.json")
    cfg = read_json(path, {}) or {}
    if off:
        cfg.pop("review_models", None)
        write_json(path, cfg)
        return None
    conf = dict(cfg.get("review_models") or {"primary": "claude:fable", "secondary": "claude:opus", "switch_at_pct": 80})
    for key, value in (("primary", primary), ("secondary", secondary)):
        if value is not None:
            if value not in MODELS:
                raise Refused(f"{key} {value}: one of {', '.join(MODELS)}")
            conf[key] = value
    if switch_at_pct is not None:
        if not str(switch_at_pct).isdigit() or not 1 <= int(switch_at_pct) <= 100:
            raise Refused(f"switch_at_pct {switch_at_pct}: a whole number 1-100")
        conf["switch_at_pct"] = int(switch_at_pct)
    cfg["review_models"] = conf
    write_json(path, cfg)
    return conf


def summary(ctx):
    """For h0-desk: the project's setting (None: the session's model) and the models it can pick."""
    return {"current": load(ctx), "choices": list(MODELS)}
