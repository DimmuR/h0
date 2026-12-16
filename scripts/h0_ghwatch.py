"""Notice new GitHub activity for the user without webhooks (they need repo admin and a public address).

    poll(now=None)   the repos with new notifications since the last poll: set() when nothing is new,
                     None when it did not ask (too soon, gh failed) or on the first poll (baseline)
    refresh(ctx)     starts a full `h0-today.py --page --no-mark --ctx <ctx>` detached, when the day page is open
                     (it leaves PRs unseen: only a run the user starts resets their new-comment counts)

Asks GitHub's notifications endpoint with the ETag of the last answer: "nothing new" (HTTP 304) does not
count against the rate limit, and the answer says how often to ask (X-Poll-Interval, 60 s). Notifications
cover review requests, mentions, comments and CI on the user's PRs; activity on a PR that involves the user
in no way is not one, so the day page's own periodic full run still catches the rest.
State: <XDG_STATE_HOME>/h0/gh-notifications.json. H0_GH: the gh binary. H0_GH_WATCH=0: off.
"""
import datetime
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_started = {}


def state_path():
    """Where the poll state lives: <XDG_STATE_HOME>/h0/gh-notifications.json."""
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "h0",
                        "gh-notifications.json")


def _read():
    """The saved poll state; {} when missing or unreadable."""
    try:
        with open(state_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write(st):
    """Saves the poll state atomically."""
    import h0_roadmap_map
    h0_roadmap_map.write_file(state_path(), json.dumps(st) + "\n")


def parse(raw):
    """(status, {header: value}, body) of `gh api -i` output."""
    head, _, body = raw.replace("\r\n", "\n").partition("\n\n")
    lines = head.split("\n")
    status = int(lines[0].split()[1]) if lines and len(lines[0].split()) > 1 and lines[0].split()[1].isdigit() else 0
    headers = {}
    for ln in lines[1:]:
        k, sep, v = ln.partition(":")
        if sep:
            headers[k.strip().lower()] = v.strip()
    return status, headers, body


def poll(now=None):
    """The repos with notifications newer than the last poll; set() when nothing is new, None when it did not ask
    (switched off, too soon, gh failed) or on the first poll. Saves the ETag, newest time and next allowed ask."""
    if os.environ.get("H0_GH_WATCH") == "0":
        return None
    now = time.time() if now is None else now
    st = _read()
    if now < st.get("next", 0):
        return None
    args = [os.environ.get("H0_GH", "gh"), "api", "-i", "notifications?per_page=50"]
    if st.get("etag"):
        args[2:2] = ["-H", f"If-None-Match: {st['etag']}"]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        st["next"] = now + 300
        _write(st)
        return None
    status, headers, body = parse(r.stdout)
    wait = headers.get("x-poll-interval", "")
    st["next"] = now + max(int(wait) if wait.isdigit() else 60, 60)
    if status == 304:
        _write(st)
        return set()
    try:
        items = json.loads(body) if status == 200 else None
    except ValueError:
        items = None
    if not isinstance(items, list):
        st["next"] = now + 300
        _write(st)
        return None
    first = "seen" not in st
    seen = st.get("seen") or ""
    changed = {(i.get("repository") or {}).get("full_name") for i in items
               if (i.get("updated_at") or "") > seen and (i.get("repository") or {}).get("full_name")}
    st["seen"] = max([seen, *((i.get("updated_at") or "") for i in items)])
    st["etag"] = headers.get("etag") or ""
    _write(st)
    return None if first else changed


def refresh(ctx):
    """Starts a full day run for ctx unless one it started is still going or the page is not open today."""
    if not os.path.exists(os.path.join(ctx, "today", f"{datetime.date.today().isoformat()}.json")):
        return False
    proc = _started.get(ctx)
    if proc is not None and proc.poll() is None:
        return False
    _started[ctx] = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "h0-today.py"), "--page", "--no-mark",
                                      "--ctx", ctx],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True, close_fds=True)
    return True
