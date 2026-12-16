"""Where a subagent's wall time went, from its transcript, as markdown.

    python3 -I agent_timing.py <agent-id | agent-*.jsonl>... > <run>/reviews/r<N>/timing.md

An agent id is looked up as
~/.claude/projects/<project>/<session-id>/subagents/agent-<agent-id>.jsonl.
Each interval between two transcript events is charged to the event that ends it:
an assistant message = model turn, a tool result = that tool (Bash split by command
kind), anything else (task notification, user text) = waiting on background work.
"""

import glob
import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime
from itertools import pairwise

BASH_KINDS = [
    (r"mutat|mutant|M\d\d_", "mutants"),
    (r"pytest|just b test|just backend test|mix (test|precommit)|cargo (test|nextest)|go test", "backend tests"),
    (r"vitest|yarn test|just f\w* test", "vitest"),
    (r"playwright", "playwright"),
    (r"worktree add|worktree-setup|uv sync|createdb|yarn install|deps\.get|cp .*\.env", "setup"),
    (r"\blint\b", "lint"),
    (r"\bgit ", "git"),
    (r"curl|psql|redis-cli|manage\.py|python", "probes"),
]


def ts(s):
    """Seconds since the epoch of a transcript timestamp."""
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def category(name, inp):
    """The bucket a tool call's time is charged to: the tool's name, or for Bash the kind of command it ran."""
    if name != "Bash":
        return name
    bg = " (bg)" if inp.get("run_in_background") else ""
    for pat, label in BASH_KINDS:
        if re.search(pat, inp.get("command", "")):
            return f"Bash: {label}{bg}"
    return f"Bash: other{bg}"


def breakdown(records):
    """Seconds and counts per category, sorted model-turn durations and wall seconds."""
    events, uses = [], {}
    for d in records:
        if d.get("type") not in ("user", "assistant") or not d.get("timestamp"):
            continue
        content = d.get("message", {}).get("content")
        blocks = content if isinstance(content, list) else []
        if d["type"] == "assistant":
            for b in blocks:
                if b.get("type") == "tool_use":
                    uses[b["id"]] = category(b["name"], b.get("input", {}))
            events.append((ts(d["timestamp"]), "model turns"))
            continue
        results = [b for b in blocks if b.get("type") == "tool_result"]
        key = uses.get(results[0]["tool_use_id"], "?") if results else "waiting on background"
        events.append((ts(d["timestamp"]), key))
    events.sort()
    total, count, turns = defaultdict(float), defaultdict(int), []
    for (t0, _), (t1, key) in pairwise(events):
        total[key] += t1 - t0
        count[key] += 1
        if key == "model turns":
            turns.append(t1 - t0)
    wall = events[-1][0] - events[0][0] if events else 0
    turns.sort()
    return total, count, turns, wall


def report(path):
    """Prints one transcript's wall time, model-turn spread and minutes per category as a markdown section."""
    with open(path, encoding="utf-8") as f:
        total, count, turns, wall = breakdown(json.loads(line) for line in f)
    print(f"## {path.rsplit('/', 1)[-1]}\n")
    print(f"Wall {wall / 60:.1f} min.", end=" ")
    if turns:
        n = len(turns)
        print(
            f"Model turns: {n}, median {turns[n // 2]:.1f}s, p90 {turns[int(n * 0.9)]:.1f}s,"
            f" max {turns[-1]:.0f}s, slowest 10 = {sum(turns[-10:]) / 60:.1f} min."
        )
    print("\n| Where | Minutes | Share | Count |\n| --- | --- | --- | --- |")
    for key, secs in sorted(total.items(), key=lambda kv: -kv[1]):
        if secs >= 3:
            print(f"| {key} | {secs / 60:.1f} | {100 * secs / wall:.0f}% | {count[key]} |")
    print()


def transcript(arg):
    """The transcript path for a file path or agent id; exits when the id matches no transcript or several."""
    if os.path.isfile(arg):
        return arg
    base = os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude"))
    agent = arg.removeprefix("agent-").removesuffix(".jsonl")
    hits = glob.glob(f"{base}/projects/*/*/subagents/agent-{agent}.jsonl")
    if len(hits) != 1:
        sys.exit(f"agent {arg}: {len(hits)} transcripts found")
    return hits[0]


if __name__ == "__main__":
    for p in sys.argv[1:]:
        report(transcript(p))
