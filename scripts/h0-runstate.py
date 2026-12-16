#!/usr/bin/env -S python3 -I
"""Liveness of a run with no task (a review of someone's PR): `<dir>/run-state.json`.

    python3 -I h0-runstate.py start <dir>      records the Claude session it runs in and the time
    python3 -I h0-runstate.py end <dir> [--outcome done|stopped]

The day page reads it: started and not ended, with the session gone, is a review that stopped.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_tlife

NAME = "run-state.json"


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def write(d, data):
    """Writes run-state.json into the folder atomically, creating the folder when missing."""
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, os.path.join(d, NAME))


def main(argv):
    """start records this session and the time; end stamps the end time and outcome onto what start wrote."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start").add_argument("dir")
    e = sub.add_parser("end")
    e.add_argument("dir")
    e.add_argument("--outcome", default="done", choices=("done", "stopped"))
    a = ap.parse_args(argv)
    if a.cmd == "start":
        write(a.dir, {"pid": h0_tlife.session_pid(), "started": now(), "ended": None, "outcome": None})
    else:
        path = os.path.join(a.dir, NAME)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {"pid": None, "started": None}
        write(a.dir, dict(data, ended=now(), outcome=a.outcome))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
