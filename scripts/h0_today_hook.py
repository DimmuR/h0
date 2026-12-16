"""Refresh the day's h0 page after a change to h0 state, without waiting and without GitHub.

    nudge(path)    path: anything inside a project's _h0_context (a task dir, a mailbox file)

Does nothing unless today's day file exists (<ctx>/today/<date>.json: the user opened the page
today) or H0_TODAY_HOOK=0. Otherwise starts `h0-today.py --page --local --ctx <ctx>` detached, which
redraws the page with the new h0 state and what the last full run read from GitHub.
Never raises: a failed refresh must not fail the command that changed the state. A long-lived caller (the
queue) collects the refreshes that finished at its next nudge, so they don't pile up as zombies.
"""
import datetime
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_started = []


def ctx_of(path):
    """The _h0_context folder path sits in, or None."""
    p = os.path.realpath(path)
    while p and p != os.path.dirname(p):
        if os.path.basename(p) == "_h0_context":
            return p
        p = os.path.dirname(p)
    return None


def nudge(path):
    """Starts a detached local redraw of the day page when it was opened today; True when one started. Never raises."""
    try:
        if os.environ.get("H0_TODAY_HOOK") == "0":
            return False
        ctx = ctx_of(path)
        if not ctx or not os.path.exists(os.path.join(ctx, "today", f"{datetime.date.today().isoformat()}.json")):
            return False
        _started[:] = [p for p in _started if p.poll() is None]
        _started.append(subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "h0-today.py"), "--page", "--local",
                                          "--no-mark", "--ctx", ctx], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True))
        return True
    except Exception:  # noqa: BLE001 - never fail the caller
        return False


if __name__ == "__main__":
    nudge(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
