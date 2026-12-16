# Platforms

Where h0 runs, what differs between platforms, how it keeps test runs from taking the machine
down, and how to keep the queue running. Read this before installing on anything other than
a Linux desktop with systemd, or when the queue service won't install.

## Platform support

| Platform | State |
| --- | --- |
| Linux with systemd | tested daily; hard memory caps for test runs, the queue as a user service |
| Linux without systemd (containers, WSL without systemd) | tested on a clean container; soft memory caps, the queue runs in a terminal or tmux (`h0-service.py install` lists the options) |
| macOS | built with macOS in mind (launchd agent, soft memory caps), but not tested: [macOS checklist](macos-checklist.md) |
| Windows | through WSL; the queue needs POSIX file locks and signals, so native Windows is not supported |

Requirements on every platform: [Claude Code](https://docs.claude.com/en/docs/claude-code)
(logged in), `git`, Python 3.11+ with `pyyaml`. For projects on GitHub: `gh`
(`gh auth login`). For apps with a UI or a dev stack: `docker`, `ffmpeg`, Node.js (for
`npx playwright`), Chrome or Chromium.

`/h0-init` records the platform in the profile (`platform.os`, `platform.shell`,
`platform.docker`, `platform.systemd_user`) and writes the project's scripts for it. The
profile describes one machine: run `/h0-init` on each machine you use.

## Memory caps

h0 runs tests, installs, migrations and browsers in parallel with your own work. Every such
command goes through `scripts/cap.sh`, so one runaway test run is killed instead of freezing
the machine.

```bash
H0_CAP_MEM=8G H0_CAP_TIMEOUT=1200 scripts/cap.sh -C <worktree> <command>
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `H0_CAP_MEM` | `8G` | memory cap; no swap |
| `H0_CAP_CPU` | `400%` | CPU quota (hard cap only) |
| `H0_CAP_TIMEOUT` | `1200` | seconds before the command is killed |
| `H0_CAP_LOG` | `_h0_context/logs/cap.log` | one line per run: time, wall time, peak memory, exit code, command |
| `H0_CAP_ROOT` | unset | when set, refuse to run anywhere but inside a worktree under it |

Skills fill these from the profile's `resources` block (`heavy_mem`, `heavy_timeout`), so you
set them once in `/h0-init`. A run killed at its cap is rerun narrower, never with higher
limits.

### Hard and soft caps

| | Hard cap | Soft cap |
| --- | --- | --- |
| Where | Linux with systemd user scopes (`systemd-run --user --scope` works) | macOS, WSL without systemd, containers, or `H0_CAP_SOFT=1` |
| How | its own systemd scope with `MemoryMax`, `MemorySwapMax=0`, `CPUQuota` | `cap_soft.py`: the command's process group is measured every second and killed over the cap |
| Stops a fast spike | yes | no: a spike between two checks is not stopped |
| Blocks swap | yes | no |
| CPU quota | yes | no |
| Counts a process that leaves the group | yes | no |
| Log line | normal | marked `[soft cap]` |

`cap.sh` picks the soft cap by itself when systemd user scopes are missing. On macOS, Docker
stacks are capped by Docker Desktop's VM size, not by h0.

### The memory watchdog

A second guard for test runners: before a task's first heavy stage, h0 makes sure a watchdog
watches the profile's worktree folder (`python3 -I scripts/h0-resources.py watchdog`; it
never starts a second one). When free memory drops below `resources.watchdog_min_gb`
(default: a quarter of the machine's memory, at most 10 GB), it kills matching test runners (`resources.watchdog_pattern`, default
`pytest|vitest|jest`) whose working folder is inside that worktree folder. Your own editors,
servers and tests in a main checkout are never touched, even when the worktree folder holds it
(a folder like `~/workspace` that holds every project).

- Linux with systemd: a user unit `h0-watchdog-<project>`.
- Elsewhere: a background process, its pid in `_h0_context/logs/<unit>.pid`; a process that took
  that pid later (after a reboot) is not taken for the watchdog, so a new one is started.
- Each project needs its own worktree folder; a second project's watchdog on the same folder
  is refused.

### Dev stacks

A review's browser pass or a build that shows the app starts its own dev stack on spare ports,
so your own stack keeps running. Before it starts:

- the profile's `resources.stack_min_free_gb` must be free (else it waits or says "could not
  run: memory");
- the stack runs under `resources.stack_mem`;
- a machine-wide stack slot must be free, so only a few stacks run at once;
- in the queue, a stage that starts a stack waits until the machine has `stack_gb` (default
  8 GB) free, counting stacks still booting.

## The queue service

The queue (`h0-queue.py serve`) is one loop per machine that serves every project in its
list. It should run all the time; nothing starts work unless something is queued.

```bash
python3 -I scripts/h0-service.py install     # set it up once
python3 -I scripts/h0-service.py status      # running? which projects?
python3 -I scripts/h0-service.py restart     # after git pull in the h0 clone
```

| Platform | What `install` sets up | Stop it now |
| --- | --- | --- |
| Linux with systemd | user unit `h0-queue.service`: starts at login, restarts after a crash (30 s at first, growing to 30 min, never gives up) | `systemctl --user stop h0-queue` |
| macOS | launchd agent `dev.h0.queue` in `~/Library/LaunchAgents/`: starts at login, restarts after a failed exit, keeps the machine awake while it runs | `launchctl unload ~/Library/LaunchAgents/dev.h0.queue.plist` |
| No user service manager | nothing; prints the options below | stop the process you started |

The service runs from your h0 clone with the `PATH` of the shell that installed it, so it
finds `claude`. Install it from a shell where `claude` works. When the queue's `PATH` has no
`claude`, it starts nothing and the summary names the `PATH` it searched; queued work waits. Its log is `serve.log` under
`~/.local/state/h0/queue/`. To hold new work without stopping the service, use
`/h0-hub pause` (running stages finish).

### Without a user service manager

When there is neither a systemd user session nor launchd, `h0-service.py install` prints
these, most durable first:

- **WSL:** turn systemd on (`[boot]` / `systemd=true` in `/etc/wsl.conf`, then
  `wsl --shutdown` from Windows) and run `install` again.
- **systemd runs but your user session doesn't** (SSH or headless login):
  `sudo loginctl enable-linger <user>`, log in again, run `install` again.
- **tmux or screen:** a loop that restarts `h0-queue.py serve` after a crash; it does not
  survive a reboot. `tmux attach -t h0` to watch it.
- **cron:** an `@reboot` line; starts at boot, not after a crash, and cron's `PATH` must find
  `claude`.
- **A terminal that stays open:** `python3 -I scripts/h0-queue.py serve`.
- **Inside a container:** make the queue the container's main process, or run it under
  supervisord.

The exact commands for your machine are in `install`'s output.

### What the queue checks before starting a stage

- the machine and the project are not paused;
- the provider's weekly usage is below the threshold (`h0-queue.py machine set
  weekly_max_pct 85`; stored in the h0 clone's `_h0_context/machine/queue.json`);
- the project has a free slot of that kind (by default one work, one review and one errand at
  once; a project's `queue/stages.json` may set `slots`);
- enough free memory for a stage that starts a dev stack.

A task held back by its own model's threshold, by memory, or by a worktree that could not be set up
doesn't take the slot: the next task in the queue may start. A failed setup is tried again after 10
minutes, and you are told the first time.

`h0-queue.py machine` shows the service state and, when nothing starts, why.

## macOS

h0 is built with macOS in mind (a launchd agent, soft memory caps, BSD tools), but not tested:
neither h0 nor its tests have run on a Mac yet, and CI runs on Linux only. If you try it, the [macOS checklist](macos-checklist.md) lists what to run and what
"works" looks like for each step.
