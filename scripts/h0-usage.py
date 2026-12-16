#!/usr/bin/env -S python3 -I
"""Plan usage as /usage shows it (weekly %, per-model weekly %, reset times), for scripts.

    h0-usage.py [--max-age SECONDS] [--log]

Runs `claude -p /usage` headless (a local command: no model request, no tokens) and reads the
structured `usage_report` the Agent SDK attaches to its message (experimental, documented in
the Agent SDK reference as SDKUsageReport). Prints one JSON object:

    {"at": "...", "weekly": {"percent": 71, "resets_at": "..."},
     "models": {"Fable": {"percent": 37, "resets_at": "...", "active": false}},
     "five_hour": {"percent": .., "resets_at": ..} | null}

--max-age reuses the last reading when it is younger than SECONDS (cache:
~/.cache/h0/usage.json). --log appends the reading to ~/.cache/h0/usage-log.jsonl.
Exit 0 with a reading, 3 when Claude Code gave no usage report (not a subscription login, a
missing scope, or the experimental schema changed): callers must treat that as "unknown",
never as 0%.
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

CACHE_DIR = Path.home() / ".cache" / "h0"
CACHE = CACHE_DIR / "usage.json"
LOG = CACHE_DIR / "usage-log.jsonl"
CMD = ["claude", "-p", "/usage", "--output-format", "stream-json", "--verbose",
       "--settings", '{"disableAllHooks": true}', "--no-session-persistence"]


def probe():
    """The usage_report from a headless `claude -p /usage` run, or None when it gave none."""
    out = subprocess.run(CMD, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, check=False)
    for line in out.stdout.splitlines():
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        report = msg.get("usage_report") if isinstance(msg, dict) else None
        if report:
            return report
    return None


def reading(report):
    """The reading h0 prints (weekly, per-model weekly, five-hour, each percent and reset time) from a usage report;
    None when it has no weekly figure."""
    limits = ((report or {}).get("rate_limits") or {}).get("limits") or []
    out = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "weekly": None, "models": {}, "five_hour": None}
    for row in limits:
        entry = {"percent": row.get("percent"), "resets_at": row.get("resets_at")}
        model = ((row.get("scope") or {}).get("model") or {}).get("display_name")
        if row.get("group") == "weekly" and model:
            out["models"][model] = dict(entry, active=bool(row.get("is_active")))
        elif row.get("group") == "weekly":
            out["weekly"] = entry
        elif row.get("group") in ("five_hour", "session"):
            out["five_hour"] = entry
    return out if out["weekly"] or out["models"] else None


def write_atomic(path, text):
    """Writes text to path atomically (temp file, then rename), creating its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def cached(max_age):
    """The cached reading when it is at most max_age seconds old, else None."""
    if max_age is None or not CACHE.exists():
        return None
    data = json.loads(CACHE.read_text())
    age = (datetime.now(UTC) - datetime.fromisoformat(data["at"])).total_seconds()
    return data if age <= max_age else None


def main(argv):
    """Command line entry: prints the cached or a fresh reading as JSON, logged with --log; 3 when there is none."""
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    max_age = None
    log = "--log" in argv
    if "--max-age" in argv:
        max_age = float(argv[argv.index("--max-age") + 1])
    data = cached(max_age)
    if data is None:
        data = reading(probe())
        if data is None:
            print("no usage report from Claude Code (not a subscription login, missing scope, or schema changed)", file=sys.stderr)
            return 3
        write_atomic(CACHE, json.dumps(data) + "\n")
        if log:
            with LOG.open("a") as f:
                f.write(json.dumps(data) + "\n")
    print(json.dumps(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
