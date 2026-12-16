"""cap.sh's fallback where systemd user scopes are missing (macOS, WSL without systemd, a
container): a soft memory cap and a timeout for one command and everything it starts.

    python3 -I cap_soft.py <cmd...>       (cap.sh calls it; env as cap.sh documents)

The command runs in its own process group. Every second the group's resident memory is added
up (ps); over H0_CAP_MEM the whole group is killed (exit 137). Past H0_CAP_TIMEOUT it gets
TERM, then KILL 30 s later (exit 124, as `timeout`). When the cap itself gets TERM, INT or HUP
(a tool timeout, Ctrl-C), the group gets TERM, then KILL 5 s later, and the cap exits
128+signal. It is softer than the systemd cap: a spike between two checks is not stopped, swap
is not blocked, a process that leaves the group is not counted, and the CPU quota is not
applied. The log line marks the run `[soft cap]`.
"""

import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_platform

POLL = 1.0
TIMEOUT_GRACE = 30
STOP_GRACE = 5
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)


def group_rss_kb(pgid):
    return sum(rss for _, _, g, rss, _ in h0_platform.procs() if g == pgid)


def kill_group(pgid, sig):
    """Sends a signal to a process group; a group already gone or not ours is ignored."""
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def stop_group(p, grace):
    """TERM to the command's group, KILL if it is still there after grace seconds."""
    kill_group(p.pid, signal.SIGTERM)
    try:
        p.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        kill_group(p.pid, signal.SIGKILL)
        p.wait()


def stop_with_cap(p):
    """When the cap itself gets TERM, INT or HUP, the command's group is stopped too and the cap exits 128+signal."""
    def stop(sig, _):
        stop_group(p, STOP_GRACE)
        sys.exit(128 + sig)
    for sig in STOP_SIGNALS:
        signal.signal(sig, stop)


def run(cmd, cap_bytes, timeout):
    """Runs the command in its own group under the memory cap and timeout: (exit code, peak bytes, seconds,
    why it was killed or None)."""
    start = time.time()
    p = subprocess.Popen(cmd, start_new_session=True)
    stop_with_cap(p)
    peak, why, deadline = 0, None, start + timeout
    while True:
        try:
            rc = p.wait(timeout=POLL)
            break
        except subprocess.TimeoutExpired:
            pass
        rss = group_rss_kb(p.pid) * 1024
        peak = max(peak, rss)
        if rss > cap_bytes:
            why = f"killed: over the soft memory cap ({rss // 1048576}MB)"
            kill_group(p.pid, signal.SIGKILL)
            p.wait()
            rc = 137
            break
        if time.time() > deadline:
            why = f"killed: timeout {timeout}s"
            stop_group(p, TIMEOUT_GRACE)
            rc = 124
            break
    if rc < 0:
        rc = 128 - rc
    return rc, peak, round(time.time() - start), why


def main(argv=None):
    """Runs the command from argv under the env's cap, prints why it was killed, appends a `[soft cap]` line
    to H0_CAP_LOG and calls H0_CAP_HOOK; returns the command's exit code."""
    cmd = list(sys.argv[1:] if argv is None else argv)
    if not cmd:
        print("usage: cap_soft.py <cmd...>", file=sys.stderr)
        return 2
    cap = h0_platform.parse_size(os.environ.get("H0_CAP_MEM", "8G"))
    timeout = int(os.environ.get("H0_CAP_TIMEOUT", "1200"))
    rc, peak, secs, why = run(cmd, cap, timeout)
    if why:
        print(f"cap.sh: {why}", file=sys.stderr)
    log = os.environ.get("H0_CAP_LOG", "/dev/null")
    if log != "/dev/null":
        line = f"[soft cap] {' '.join(cmd)}"[:300]
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\t{secs}s\t{peak // 1048576}MB\trc={rc}\t{os.getcwd()}\t{line}\n")
    hook = os.environ.get("H0_CAP_HOOK")
    if hook:
        subprocess.run([sys.executable, "-I", hook, log], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return rc


if __name__ == "__main__":
    sys.exit(main())
