#!/usr/bin/env -S python3 -I
"""Installs this machine's h0 queue (h0-queue.py serve) as a user service that starts at login and
comes back after a crash, slower each time.

    h0-service.py install | uninstall | start | restart | status | print

Linux with systemd: a user unit h0-queue.service (Restart=on-failure, 30 s at first, growing to 30 min;
it never gives up, so after a full disk is freed the queue comes back by itself). macOS: a launchd agent
dev.h0.queue (KeepAlive on a failed exit, 30 s apart). Windows: not supported yet (the queue needs
POSIX file locks and signals); use WSL, where the Linux path applies. The service runs from this h0
checkout with the PATH of the shell that installed it (so it finds `claude`); on macOS it keeps the
machine awake while it runs (caffeinate). `print` shows the file it would write. `start` and `restart` start or restart the installed service
(exit 2 with the install line when it isn't installed).
Updating h0: `git pull` in this checkout, then `systemctl --user restart h0-queue` (macOS:
`launchctl kickstart -k gui/$UID/dev.h0.queue`).
"""

import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import h0_machine
import h0_platform

UNIT = "h0-queue.service"
LABEL = "dev.h0.queue"
ACTIONS = ("install", "uninstall", "start", "restart", "status", "print")


def command(keep_awake=False):
    """The command line the service runs: the queue's serve, behind the keep-awake prefix when asked."""
    prefix = h0_platform.keep_awake_prefix() if keep_awake else []
    return prefix + [sys.executable, "-I", os.path.join(HERE, "h0-queue.py"), "serve"]


def systemd_unit():
    """The text of the systemd user unit, logging to serve.log in the machine's state folder."""
    log = os.path.join(h0_machine.state_dir(), "serve.log")
    return f"""[Unit]
Description=h0 queue (serves this machine's h0 projects)
StartLimitIntervalSec=0

[Service]
ExecStart={shlex.join(command())}
WorkingDirectory={H0}
Environment=PATH={os.environ.get('PATH', '/usr/bin:/bin')}
Restart=on-failure
RestartSec=30
RestartSteps=8
RestartMaxDelaySec=1800
StandardOutput=append:{log}
StandardError=append:{log}

[Install]
WantedBy=default.target
"""


def launchd_plist():
    """The text of the launchd agent plist, logging to serve.log in the machine's state folder."""
    log = os.path.join(h0_machine.state_dir(), "serve.log")
    args = "\n".join(f"    <string>{a}</string>" for a in command(keep_awake=True))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
{args}
  </array>
  <key>WorkingDirectory</key><string>{H0}</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>{os.environ.get('PATH', '/usr/bin:/bin')}</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
"""


def target():
    """(kind, file path, file text) of the service for this platform; (None, None, None) without launchd or a
    systemd user session. On systemd it also drops repeated PATH entries from this process's PATH."""
    if h0_platform.MAC:
        return "launchd", os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist"), launchd_plist()
    if h0_platform.LINUX and h0_platform.systemd_user():
        os.environ["PATH"] = ":".join(dict.fromkeys(os.environ.get("PATH", "").split(":")))
        cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return "systemd", os.path.join(cfg, "systemd", "user", UNIT), systemd_unit()
    return None, None, None


def no_service_help(wsl=None, systemd_booted=None, user=None):
    """What to do on a Linux without a usable user service manager, most durable option first."""
    wsl = ("microsoft" in os.uname().release.lower()) if wsl is None else wsl
    systemd_booted = os.path.isdir("/run/systemd/system") if systemd_booted is None else systemd_booted
    user = user or os.environ.get("USER") or "$USER"
    serve = f"python3 -I {shlex.quote(os.path.join(HERE, 'h0-queue.py'))} serve"
    loop = f"while true; do {serve}; sleep 30; done"
    lines = ["No user service manager here (systemd user session or launchd), so h0-service can't install the queue.",
             "Options, most durable first:"]
    if wsl and not systemd_booted:
        lines.append("- WSL: turn systemd on (add `[boot]` / `systemd=true` to /etc/wsl.conf, then `wsl --shutdown` "
                     "from Windows), then run `h0-service.py install` again.")
    elif systemd_booted:
        lines.append(f"- systemd runs but your user session doesn't (SSH or headless login): `sudo loginctl enable-linger {user}`, "
                     "log in again, then run `h0-service.py install` again.")
    lines += [(f"- tmux (or screen): `tmux new -d -s h0 '{loop}'`; comes back after a crash, not after a reboot. "
               "`tmux attach -t h0` to watch it."),
              (f"- cron: `@reboot mkdir -p ~/.cache/h0 && {serve} >> ~/.cache/h0/queue.log 2>&1` in `crontab -e`; starts at boot, not after a "
               "crash, and cron's PATH must find `claude` (add a `PATH=` line)."),
              f"- a terminal that stays open: `{serve}`.",
              "Inside a container: make the queue the container's main process, or run it under supervisord.",
              "Windows: use WSL."]
    return "\n".join(lines)


def run(cmd):
    """Runs a command and returns its exit code; prints the command and its output to stderr when it fails."""
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode:
        print(f"{shlex.join(cmd)}: {(r.stderr or r.stdout).strip()}", file=sys.stderr)
    return r.returncode


def main(argv):
    """Runs one action (default status) and returns the exit code: 1 when this platform has no service manager,
    2 for an unknown action or a start before install."""
    action = argv[0] if argv else "status"
    if action in ("-h", "--help"):
        print(__doc__)
        return 0
    if action not in ACTIONS:
        print(f"unknown command: {action}\nusage: h0-service.py {' | '.join(ACTIONS)}", file=sys.stderr)
        return 2
    kind, path, text = target()
    if action == "status":
        st = h0_machine.service_state()
        print(f"queue: {st['text']}" + (f" (pid {st['pid']})" if st.get("pid") else ""))
        print(f"service: {kind or 'none on this platform'}" + (f", {path}" + ("" if os.path.exists(path) else " (not installed)")
                                                                 if path else ""))
        print(f"projects: {len(h0_machine.projects())}" + "".join(f"\n  {os.path.dirname(c)}" for c in h0_machine.projects()))
        mp = h0_machine.paused()
        if mp:
            print(f"paused since {mp['since']}: {mp['why']}")
        return 0
    if kind is None:
        print(no_service_help(), file=sys.stderr)
        return 1
    if action == "print":
        print(f"# {path}\n{text}")
        return 0
    if action in ("start", "restart"):
        if not os.path.exists(path):
            print(f"the queue service is not installed; install it with: python3 -I {os.path.join(HERE, 'h0-service.py')} "
                  "install", file=sys.stderr)
            return 2
        if kind == "systemd":
            rc = run(["systemctl", "--user", action, UNIT])
        else:
            uid = os.getuid()
            rc = run(["launchctl", "kickstart"] + (["-k"] if action == "restart" else []) + [f"gui/{uid}/{LABEL}"])
        print(f"{action}ed the queue" if rc == 0 else f"could not {action} the queue (see above)")
        return rc
    if action == "install":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.makedirs(h0_machine.state_dir(), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if kind == "systemd":
            rc = (run(["systemctl", "--user", "daemon-reload"]) or run(["systemctl", "--user", "enable", UNIT])
                  or run(["systemctl", "--user", "restart", UNIT]))
        else:
            run(["launchctl", "unload", path])
            rc = run(["launchctl", "load", "-w", path])
        print(f"installed {path}" + ("" if rc == 0 else " (could not start it, see above)"))
        return rc
    if action == "uninstall":
        if kind == "systemd":
            run(["systemctl", "--user", "disable", "--now", UNIT])
        else:
            run(["launchctl", "unload", "-w", path])
        if os.path.exists(path):
            os.remove(path)
        if kind == "systemd":
            run(["systemctl", "--user", "daemon-reload"])
        print(f"removed {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
