"""Kill h0's own test runners when free memory gets low, so the desktop never freezes.

Only processes whose working directory is inside H0_WATCHDOG_ROOT (the worktree root) are
touched: the developer's own tools (editors, MCP servers, test servers in the main checkout)
never are, even when their command line matches the pattern. A process inside a main checkout
(a folder with a .git directory, not a worktree's .git file) is left alone even when the root
holds it, as a root like ~/workspace holds every project's checkout.

    h0-resources.py watchdog      starts it for the profile's worktree root unless one runs:
                                  a systemd --user unit h0-watchdog-<project> on Linux, a
                                  background process with <ctx>/logs/<unit>.pid elsewhere

Env: H0_WATCHDOG_ROOT (required) only processes running inside it are killed;
H0_WATCHDOG_MIN_GB free memory below which they are killed (default: a quarter of the machine's
memory, at most 10 GB, so a small machine's tests aren't killed with most of it free);
H0_WATCHDOG_PATTERN ('pytest|vitest|jest') command lines to match;
H0_WATCHDOG_LOG (default: stdout). Exit 2 without a valid H0_WATCHDOG_ROOT.
"""

import os
import re
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_platform

DEFAULT_MIN_GB = 10
MACHINE_SHARE = 4


def default_floor():
    """The floor without H0_WATCHDOG_MIN_GB: a quarter of the machine's memory, at most DEFAULT_MIN_GB."""
    total = h0_platform.total_gb()
    return min(DEFAULT_MIN_GB, total / MACHINE_SHARE) if total else DEFAULT_MIN_GB


def in_main_checkout(cwd, root):
    """Whether cwd lies in a main checkout at or below root: the nearest .git up to root is a directory."""
    path = cwd
    while True:
        dot = os.path.join(path, ".git")
        if os.path.lexists(dot):
            return os.path.isdir(dot)
        if path == root or os.path.dirname(path) == path:
            return False
        path = os.path.dirname(path)


def ours(root, pattern, me):
    """[(pid, cwd, command)] of the matching processes running inside root."""
    out = []
    rx = re.compile(pattern)
    for pid, _, _, _, cmd in h0_platform.procs():
        if pid == me or not rx.search(cmd):
            continue
        cwd = h0_platform.proc_cwd(pid)
        if cwd and (cwd + "/").startswith(root + "/") and not in_main_checkout(cwd, root):
            out.append((pid, cwd, cmd))
    return out


def main():
    """Checks free memory every 3 seconds and SIGKILLs matching test runners inside the root when it is low.
    Runs until killed; returns 2 at once when H0_WATCHDOG_ROOT is missing, not a folder, / or home."""
    try:
        root = os.path.realpath(os.environ["H0_WATCHDOG_ROOT"])
    except KeyError:
        root = ""
    if not root or not os.path.isdir(root):
        print("H0_WATCHDOG_ROOT must name an existing folder (the worktree root)", file=sys.stderr)
        return 2
    if root in ("/", os.path.realpath(os.path.expanduser("~"))):
        print(f"H0_WATCHDOG_ROOT is too broad: {root}", file=sys.stderr)
        return 2
    low = float(os.environ.get("H0_WATCHDOG_MIN_GB") or default_floor())
    pattern = os.environ.get("H0_WATCHDOG_PATTERN", "pytest|vitest|jest")
    path = os.environ.get("H0_WATCHDOG_LOG")
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def log(line):
        text = f"{time.strftime('%H:%M:%S')} {line}\n"
        if path:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
            sys.stdout.flush()

    log(f"watching {root} for '{pattern}' below {low:g}G free")
    while True:
        time.sleep(3)
        avail = h0_platform.available_gb()
        if avail is None or avail >= low:
            continue
        found = ours(root, pattern, os.getpid())
        if not found:
            continue
        log(f"available={avail:.1f}G, killing test runners under {root}")
        for pid, cwd, cmd in found:
            log(f"  {pid} {cwd} {cmd[:200]}")
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(10)


if __name__ == "__main__":
    sys.exit(main())
