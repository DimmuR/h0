"""Run a Claude Code session and stop it when it has used a token budget.

    python3 -I token-cap.py --cap 500000 [--count-cache-reads] [--log <file>] [--resume <session id>] -- claude <args...>

Gives the session a fixed --session-id (or, with --resume, continues that session and counts only what
this run adds to its transcripts), then every 20 s sums the usage in its transcripts
(the session's .jsonl and every subagent's) under ~/.claude/projects. Counted by default:
input + cache writes + output tokens (each API response once). Cache reads are logged but not
counted unless --count-cache-reads (a long session reads its cached context on every turn, so
they run 100x larger). At the cap: SIGTERM to the session's process group, SIGKILL 30 s later.
Stopping token-cap itself (SIGTERM, SIGINT, SIGHUP) stops the session the same way, then exits 128 + signal.
Exit code: the session's own, or 99 when the cap stopped it. The log gets one line per check.
"""

import glob
import json
import os
import signal
import subprocess
import sys
import time
import uuid

STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
PROJECTS = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")), "projects")


def usage(sid):
    """(tokens by kind, transcript count) for a session: its transcript and its subagents', each response once."""
    seen, tot = set(), {"input": 0, "cache_write": 0, "output": 0, "cache_read": 0}
    files = glob.glob(f"{PROJECTS}/*/{sid}.jsonl") + glob.glob(f"{PROJECTS}/*/{sid}/subagents/*.jsonl")
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("message") or {}
            u = msg.get("usage") if isinstance(msg, dict) else None
            if not u:
                continue
            key = msg.get("id") or d.get("requestId") or d.get("uuid")
            if key in seen:  # one response is split over several transcript lines
                continue
            seen.add(key)
            tot["input"] += u.get("input_tokens", 0) or 0
            tot["cache_write"] += u.get("cache_creation_input_tokens", 0) or 0
            tot["output"] += u.get("output_tokens", 0) or 0
            tot["cache_read"] += u.get("cache_read_input_tokens", 0) or 0
    return tot, len(files)


def stop(p):
    """Stops the session: SIGTERM to its process group, SIGKILL 30 s later if it is still running."""
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(30):
        if p.poll() is not None:
            return
        time.sleep(1)
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGKILL)


def main(argv):
    """Runs the command with a session id, checks usage every 20 s and stops it at the cap.
    Exits with the session's code, or 99 when the cap stopped it."""
    if "--" not in argv:
        sys.exit(__doc__)
    opts, cmd = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    cap = int(opts[opts.index("--cap") + 1]) if "--cap" in opts else sys.exit("--cap <tokens> needed")
    with_reads = "--count-cache-reads" in opts
    log = opts[opts.index("--log") + 1] if "--log" in opts else None
    resume = opts[opts.index("--resume") + 1] if "--resume" in opts else None
    sid = resume or str(uuid.uuid4())
    cmd = cmd[:1] + ["--resume" if resume else "--session-id", sid] + cmd[1:]
    before = usage(sid)[0] if resume else dict.fromkeys(("input", "cache_write", "output", "cache_read"), 0)

    def added():
        """Usage this run added on top of what a resumed session had already used."""
        tot, n = usage(sid)
        return {k: tot[k] - before[k] for k in tot}, n
    p = subprocess.Popen(cmd, start_new_session=True)

    def note(text):
        """Prints a timestamped line to stderr and appends it to the log file when one was given."""
        line = f"{time.strftime('%H:%M:%S')} {text}"
        print(line, file=sys.stderr, flush=True)
        if log:
            with open(log, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def on_stop(signum, _frame):
        """Stops the session before token-cap itself ends, so it never runs on without a cap."""
        note(f"token-cap stopped by signal {signum}: stopping the session")
        stop(p)
        sys.exit(128 + signum)
    for sig in STOP_SIGNALS:
        signal.signal(sig, on_stop)

    note(f"session {sid}{' (resumed)' if resume else ''}, cap {cap} tokens ({'with' if with_reads else 'without'} cache reads)")
    stopped = False
    while p.poll() is None:
        time.sleep(20)
        tot, n = added()
        used = tot["input"] + tot["cache_write"] + tot["output"] + (tot["cache_read"] if with_reads else 0)
        note(f"used {used} of {cap} (in {tot['input']}, write {tot['cache_write']}, out {tot['output']},"
             f" cache reads {tot['cache_read']}; {n} transcripts)")
        if used >= cap and not stopped:
            note("cap reached: stopping the session")
            stopped = True
            stop(p)
    tot, _ = added()
    note(f"ended rc={p.returncode}; final in {tot['input']}, write {tot['cache_write']}, out {tot['output']},"
         f" cache reads {tot['cache_read']}")
    sys.exit(99 if stopped else p.returncode)


if __name__ == "__main__":
    main(sys.argv[1:])
