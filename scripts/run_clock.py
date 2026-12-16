"""Hooks for queue runs: the stage sees its time against its usual, and doesn't end on a report.

The queue starts every run with these hooks (h0_qrun.GUARD_SETTINGS) and sets H0_RUN_DIR, H0_RUN_START
(epoch seconds), H0_USUAL_MIN and H0_DEADLINE. Tokens are not shown: a token budget in the prompt raised
cost on Fable 5.2 (measured 2026-11-29).

  run_clock.py tick   PostToolUse: on the first tool call, then every EVERY_MIN minutes, one line
                      "N min into this stage; it usually takes about M min", past usual with a finish line.
  run_clock.py stop   Stop: no result.json yet and no background subagent still running → the turn continues
                      with a finish line, at most NUDGES times.

State and counts live in RUN_DIR/clock.json; the queue copies them into the stage's sample row.
"""

import glob
import json
import os
import sys
import tempfile
import time

EVERY_MIN = 10
NUDGES = 2


def state_path(run_dir):
    return os.path.join(run_dir, "clock.json")


def load(run_dir):
    """The run's clock state; a fresh one when clock.json is missing or unreadable."""
    try:
        with open(state_path(run_dir), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"shown": [], "nudges": 0}


def save(run_dir, state):
    """Writes clock.json atomically."""
    fd, tmp = tempfile.mkstemp(dir=run_dir, prefix=".clock.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, state_path(run_dir))


def tick_line(elapsed_min, usual_min, deadline):
    """The line the stage sees: minutes so far, its usual time, the queue's stop time, past usual a nudge to finish."""
    line = f"h0 clock: {elapsed_min} min into this stage"
    if usual_min:
        line += f"; it usually takes about {usual_min} min"
    line += "."
    if deadline and deadline != "none":
        line += f" The queue stops it at {deadline}."
    if usual_min and elapsed_min >= usual_min:
        line += (" Past usual: finish what is in hand and end the stage (stage protocol, End); "
                 "start no new side work. If it can't be finished, end with what is done and `partial`.")
    return line


def tick(env, now):
    """The PostToolUse hook output with the clock line, or None outside a queue run or before EVERY_MIN have passed.
    Records each shown minute in clock.json."""
    run_dir, start = env.get("H0_RUN_DIR"), env.get("H0_RUN_START")
    if not run_dir or not start:
        return None
    elapsed = int((now - float(start)) // 60)
    usual = round(float(env.get("H0_USUAL_MIN") or 0))
    state = load(run_dir)
    last = state["shown"][-1] if state["shown"] else None
    if last is not None and elapsed - last < EVERY_MIN:
        return None
    state["shown"].append(elapsed)
    save(run_dir, state)
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                   "additionalContext": tick_line(elapsed, usual, env.get("H0_DEADLINE"))}}


def agents_running(transcript_path):
    """True while a background subagent of this session hasn't finished: the runner waits for it on its own."""
    if not transcript_path:
        return False
    sub = os.path.join(os.path.splitext(transcript_path)[0], "subagents")
    for meta in glob.glob(os.path.join(sub, "*.meta.json")):
        try:
            with open(meta, encoding="utf-8") as f:
                if not json.load(f).get("finished"):
                    return True
        except (OSError, ValueError):
            continue
    return False


def stop(env, hook=None):
    """The Stop hook's block decision sending the stage back to finish, or None when it may stop.
    It may stop without result.json while a background subagent runs or once NUDGES were used; counts each nudge."""
    run_dir = env.get("H0_RUN_DIR")
    if not run_dir or os.path.exists(os.path.join(run_dir, "result.json")):
        return None
    if agents_running((hook or {}).get("transcript_path")):
        return None
    state = load(run_dir)
    if state["nudges"] >= NUDGES:
        return None
    state["nudges"] += 1
    save(run_dir, state)
    return {"decision": "block",
            "reason": (f"The stage isn't finished: {run_dir}/result.json is missing, and a reply in text is a "
                       "report, not an end. Finish the work, then end as the stage protocol's End says. If it "
                       "can't be finished, write result.json with outcome blocked or stopped and `partial` saying "
                       "where it is.")}


def main(argv, env=os.environ, now=None):
    """Reads the hook's JSON from stdin, runs tick or stop by argv[1] and prints its output, if any."""
    mode = argv[1] if len(argv) > 1 else ""
    try:
        hook = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        hook = {}
    out = tick(env, time.time() if now is None else now) if mode == "tick" else stop(env, hook) if mode == "stop" else None
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
