"""What differs between Linux and macOS, in one place: processes, memory, systemd, opening a file.

Linux reads /proc; macOS (and Linux without /proc access) asks ps, lsof and vm_stat. Every
function answers on both and never raises for a process that is gone.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"
PID_SLACK_S = 2
YAML_INSTALL = {"linux": "sudo apt install python3-yaml (Debian, Ubuntu) or sudo dnf install python3-pyyaml (Fedora)",
                "darwin": "brew install pyyaml"}
NO_YAML = ("pyyaml is missing for {python}: install it with {system}, or {python} -m pip install pyyaml "
           "(not pip install --user: h0 runs python3 -I, which skips user packages)")


def _out(cmd):
    """The command's stdout; empty when it can't run or times out."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def yaml_or_exit():
    """The yaml module; without pyyaml, exits with a line that says how to install it for this python."""
    try:
        import yaml
    except ModuleNotFoundError:
        system = YAML_INSTALL["darwin" if MAC else "linux"]
        sys.exit(NO_YAML.format(python=sys.executable, system=system))
    return yaml


def procs():
    """[(pid, ppid, pgid, rss in KB, command line)] of every process."""
    rows = []
    for line in _out(["ps", "-A", "-ww", "-o", "pid=,ppid=,pgid=,rss=,command="]).splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4 or not all(p.isdigit() for p in parts[:4]):
            continue
        rows.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), parts[4] if len(parts) > 4 else ""))
    return rows


def proc_cwd(pid):
    """The process's working directory, or None."""
    if os.path.isdir("/proc/self"):
        try:
            return os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            return None
    for line in _out(["lsof", "-a", "-d", "cwd", "-p", str(pid), "-Fn"]).splitlines():
        if line.startswith("n"):
            return line[1:]
    return None


def alive(pid):
    """Whether the process exists; one owned by another user counts as alive."""
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (ValueError, OSError):
        return False
    return True


def started(pid):
    """When the process started, in epoch seconds to about a second; None when it is gone or ps can't say."""
    try:
        text = _out(["ps", "-o", "etime=", "-p", str(int(pid))]).strip()
    except (TypeError, ValueError):
        return None
    m = re.fullmatch(r"(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)", text)
    if not m:
        return None
    days, hours, mins, secs = (int(x or 0) for x in m.groups())
    return time.time() - (((days * 24 + hours) * 60 + mins) * 60 + secs)



def start_mark(pid):
    """What tells this process apart from a later one with the same pid, unchanged when the wall clock
    steps: its start in ticks since boot (Linux /proc), or the start ps keeps (macOS); None when unknown."""
    try:
        with open(f"/proc/{int(pid)}/stat", encoding="utf-8") as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, ValueError, TypeError, IndexError):
        pass
    if not MAC:
        return None
    try:
        return _out(["ps", "-o", "lstart=", "-p", str(int(pid))]).strip() or None
    except (TypeError, ValueError):
        return None


def same_process(pid, mark, then):
    """Whether the live process with this pid is the one recorded: the same start mark when both are known,
    else it already ran at `then` (epoch seconds; None: alive is enough)."""
    now_mark = start_mark(pid) if mark else None
    if now_mark:
        return now_mark == mark
    began = started(pid)
    return then is None or began is None or began <= then + PID_SLACK_S

def available_gb():
    """Memory a new process could get without swapping, in GB (MemAvailable; on macOS free +
    inactive + speculative + purgeable pages)."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            m = re.search(r"MemAvailable:\s+(\d+) kB", f.read())
        if m:
            return int(m.group(1)) / 1048576
    except OSError:
        pass
    text = _out(["vm_stat"])
    page = re.search(r"page size of (\d+) bytes", text)
    if not page:
        return None
    size = int(page.group(1))
    pages = sum(int(n) for n in re.findall(r"Pages (?:free|inactive|speculative|purgeable):\s+(\d+)", text))
    return pages * size / 1024 ** 3


def total_gb():
    """The machine's memory in GB (MemTotal; on macOS hw.memsize), else None."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            m = re.search(r"MemTotal:\s+(\d+) kB", f.read())
        if m:
            return int(m.group(1)) / 1048576
    except OSError:
        pass
    out = _out(["sysctl", "-n", "hw.memsize"]).strip()
    return int(out) / 1024 ** 3 if out.isdigit() else None


def systemd_user():
    """True when `systemd-run --user` can start scopes and units here."""
    if not LINUX or not shutil.which("systemd-run") or not os.path.isdir("/run/systemd/system"):
        return False
    return subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, check=False).returncode == 0


def open_path(path):
    """Open a file or URL in the user's default app, detached."""
    cmd = ["open", path] if MAC else ["xdg-open", path]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def notify_command(title, body, urgent=False):
    """The command that shows a desktop notification, or None when this machine has no way to."""
    if MAC and shutil.which("osascript"):
        return ["osascript", "-e", f"display notification {json.dumps(body)} with title {json.dumps(title)}"]
    if shutil.which("notify-send"):
        return ["notify-send", "-a", "h0", "-u", "critical" if urgent else "normal", title, body]
    return None


def keep_awake_prefix():
    """A command prefix that keeps the machine from sleeping while the command runs, or []."""
    if MAC and shutil.which("caffeinate"):
        return ["caffeinate", "-i"]
    if shutil.which("systemd-inhibit"):
        return ["systemd-inhibit", "--what=sleep:idle", "--who=h0", "--why=h0 run"]
    return []


def parse_size(text):
    """'8G', '512M', '2048K', '1073741824' → bytes."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([KMGT]?)i?B?\s*", str(text), re.I)
    if not m:
        raise ValueError(f"bad size {text!r}")
    return int(float(m.group(1)) * 1024 ** "BKMGT".index((m.group(2) or "B").upper()))


def kill_runners(roots, pattern, me=None):
    """Kill (TERM) this user's processes matching pattern whose folder is inside one of roots;
    [(pid, cwd)] of those killed."""
    rx = re.compile(pattern)
    roots = [os.path.realpath(r) for r in roots]
    killed = []
    for pid, _, _, _, cmd in procs():
        if pid in (os.getpid(), me) or not rx.search(cmd):
            continue
        cwd = proc_cwd(pid)
        if cwd and any((cwd + "/").startswith(r + "/") for r in roots):
            try:
                os.kill(pid, 15)
                killed.append((pid, cwd))
            except OSError:
                pass
    return killed


def epoch_of(text, now=None):
    """'HH:MM' (today, or tomorrow when already past), 'YYYY-MM-DD HH:MM[:SS]' or an ISO
    date-time → seconds since the epoch."""
    import datetime
    import time
    now = now or time.time()
    text = text.strip()
    m = re.fullmatch(r"(\d{1,2}):(\d\d)", text)
    if m:
        d = datetime.datetime.fromtimestamp(now).replace(hour=int(m.group(1)), minute=int(m.group(2)),
                                                          second=0, microsecond=0)
        t = d.timestamp()
        return int(t if t > now else t + 86400)
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return int(datetime.datetime.strptime(text, fmt).timestamp())
        except ValueError:
            pass
    raise ValueError(f"bad time {text!r}: HH:MM or YYYY-MM-DD HH:MM")


def run_with_timeout(secs, kill_after, cmd):
    """Run cmd in the foreground; TERM after secs, KILL kill_after later. Exit code 124 on a
    timeout, as coreutils `timeout`."""
    import signal
    p = subprocess.Popen(cmd)
    try:
        return p.wait(timeout=secs)
    except subprocess.TimeoutExpired:
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(timeout=kill_after)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        return 124
    except KeyboardInterrupt:
        p.send_signal(signal.SIGINT)
        return p.wait()


def main(argv=None):
    """Small portable commands for h0's shell scripts:
    realpath <path> | epoch <time> | date <epoch> | kill-runners <pattern> <root>... |
    timeout <secs> <kill after> <cmd...>"""
    import time
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(main.__doc__, file=sys.stderr)
        return 2
    cmd, rest = a[0], a[1:]
    if cmd == "realpath":
        print(os.path.realpath(rest[0]))
    elif cmd == "epoch":
        try:
            print(epoch_of(" ".join(rest)))
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
    elif cmd == "date":
        print(time.strftime("%Y-%m-%d %H:%M", time.localtime(int(rest[0]))))
    elif cmd == "kill-runners":
        for pid, cwd in kill_runners(rest[1:], rest[0]):
            print(f"killing test runner {pid} in {cwd}")
    elif cmd == "timeout":
        return run_with_timeout(int(rest[0]), int(rest[1]), rest[2:])
    else:
        print(main.__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
