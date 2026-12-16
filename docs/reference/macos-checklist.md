# macOS check (to run on a Mac)

**Status:** built with macOS in mind, but not tested: neither h0 nor its tests have run on a Mac
yet, and CI runs on Linux only. Run this once and note what fails; each step says what "works" looks
like. What differs on macOS is in [platforms](platforms.md).

Before: Homebrew `python@3.12` (with `pip install pyyaml`), `gh` (logged in), Docker Desktop,
Node.js, ffmpeg, Chrome. Install h0 as [getting started](../getting-started.md) says. Below,
`<h0>` is your h0 clone and `<ctx>` a project's `_h0_context`.

1. **Tests:** in `<h0>`, `python3 -m pytest -q scripts/tests` → all pass (the soft-cap tests
   run for real).
2. **Shell scripts on bash 3.2:** `bash <h0>/scripts/h0-ctx.sh` in a project → `H0=`,
   `MAIN=`, `CTX=` lines, no "mapfile" or "readlink" errors.
3. **Soft cap:** `H0_CAP_MEM=100M H0_CAP_LOG=./cap-test.log <h0>/scripts/cap.sh python3 -c "x=bytearray(300*1024*1024); import time; time.sleep(5)"`
   → exit 137 and "killed: over the soft memory cap"; `cap-test.log` has a `[soft cap]` line.
4. **Set up a small project:** `/h0-init` in a small repo → profile with `os: macos`,
   `systemd_user: false`, scripts written for macOS (no `mapfile`, `lsof` for ports).
5. **Watchdog:** `python3 -I <h0>/scripts/h0-resources.py --ctx <ctx> watchdog` →
   `ACTION=started (background process, no systemd)`; again → `ACTION=running`;
   `<ctx>/logs/watchdog.log` says what it watches.
6. **Queue service:** `python3 -I <h0>/scripts/h0-service.py install` → a launchd agent
   `dev.h0.queue`; `h0-service.py status` → `queue: running` and the project in its list.
   Then add one task: `python3 -I <h0>/scripts/h0-queue.py --ctx <ctx> add <task>` prints no
   warning about setting up its worktree, and `h0-queue.py --ctx <ctx> list` shows the queue
   serving the project.
7. **Today page:** `python3 -I <h0>/scripts/h0-today.py --page --open` in the project → the
   page opens in the browser.
8. **Cleanup of a run's process** (no `/proc` here): in `<ctx>/reviews/mac-check/`, start
   `sleep 600 &`, write `created.txt` with `main: <project>` and `undo<TAB>kill <its pid>`, run
   `bash <h0>/scripts/h0-cleanup.sh <ctx>/reviews/mac-check` → `needs --with-undo: kill <pid>`,
   not `gone:`.
9. **One small task end to end** (refine → handover) with a Docker stack if the project has
   one: memory caps are soft here, so watch Activity Monitor during tests.

Known limits on macOS: memory caps are soft (a fast spike between two checks is not
stopped, swap is not blocked, the CPU quota is not applied); Docker stacks are capped by
Docker Desktop's VM size, not by h0.
