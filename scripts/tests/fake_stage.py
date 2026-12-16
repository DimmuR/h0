"""Fake queue stage for tests: python3 fake_stage.py <plan.json> <run dir> <task dir> <task> <stage>

plan.json maps a task id to a list of steps, one used per call; a step joins actions with
`+`: done, fail, blocked, limit, capped:<n>, sleep:<s>, tokens:<n>, outbox:<task>, again, rewind:<stage>,
artifacts:<text> (result.json's artifacts as that bare string). Each call
appends {task, stage, t0, t1} to trace.jsonl next to plan.json.
"""

import fcntl
import json
import os
import signal
import sys
import time
from pathlib import Path

plan_path, run_dir, task_dir, task, stage = sys.argv[1:6]
base = os.path.dirname(plan_path)
with open(os.path.join(base, "counter.lock"), "a", encoding="utf-8") as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    counts_path = os.path.join(base, "counts.json")
    counts = json.loads(Path(counts_path).read_text(encoding="utf-8")) if os.path.exists(counts_path) else {}
    n = counts.get(task, 0)
    counts[task] = n + 1
    Path(counts_path).write_text(json.dumps(counts), encoding="utf-8")
steps = json.loads(Path(plan_path).read_text(encoding="utf-8")).get(task, ["done"])
step = steps[min(n, len(steps) - 1)]
t0 = time.time()
outcome, result, rc = "done", {}, 0
for action in step.split("+"):
    name, _, arg = action.partition(":")
    if name == "sleep":
        time.sleep(float(arg))
    elif name == "tokens":
        with open(os.path.join(run_dir, "cap.log"), "a", encoding="utf-8") as f:
            f.write(f"00:00:00 ended rc=0; final in {arg}, write 0, out 0, cache reads 0\n")
    elif name == "outbox":
        os.makedirs(os.path.join(run_dir, "outbox"), exist_ok=True)
        with open(os.path.join(run_dir, "outbox", "notes.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "inbox", "task": arg, "title": f"note from {task}"}) + "\n")
    elif name == "capped":
        with open(os.path.join(run_dir, "cap.log"), "a", encoding="utf-8") as f:
            f.write(f"00:00:20 used {arg} of {arg}; stopping\n")
        outcome = "capped"
    elif name == "again":
        result["again"] = True
    elif name == "rewind":
        result["rewind"] = arg
    elif name == "artifacts":
        result["artifacts"] = arg
    else:
        outcome = name
with open(os.path.join(base, "trace.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"task": task, "stage": stage, "t0": t0, "t1": time.time(), "step": step, "extra": sys.argv[6:],
                        "bg_wait": os.environ.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS")}) + "\n")
if outcome == "fail":
    sys.exit(3)
if outcome == "capped":
    sys.exit(99)
if outcome == "sigterm":
    os.kill(os.getpid(), signal.SIGTERM)
if outcome == "limit":
    print("Claude AI usage limit reached|1763180000")
    sys.exit(1)
b = stage.partition(":")[0]
if outcome == "done":
    if b == "research":
        Path(task_dir, "research.md").write_text("# Research\n\nSee scripts/a.py:1\n", encoding="utf-8")
    elif b == "gather":
        os.makedirs(os.path.join(task_dir, "gather"), exist_ok=True)
        Path(task_dir, "gather", "log.txt").write_text("repro\n", encoding="utf-8")
    elif b == "findings":
        Path(task_dir, "findings.md").write_text("Export hangs. See gather/log.txt\n", encoding="utf-8")
    elif b == "review":
        out = os.path.join("reviews", f"pr{task.rsplit('-', 1)[1]}")
        os.makedirs(os.path.join(os.environ["H0_CTX"], out), exist_ok=True)
        for f in ("report.md", "pr-comments.md"):
            Path(os.environ["H0_CTX"], out, f).write_text("ok\n", encoding="utf-8")
        result["out"] = out
    elif b == "job":
        result["notes"] = f"did {task}"
if outcome == "blocked":
    Path(task_dir, "questions.md").write_text(
        "## Q-1 Unblocking makes old content public\n\nblocks: yes\nrecommended: B\n\n"
        "A. Unblock restores everything.\nB. Unblock keeps it private.\nAnswer:\n", encoding="utf-8")
    result.update({"reason": "question", "question": "questions.md#Q-1"})
result["outcome"] = outcome
Path(run_dir, "result.json").write_text(json.dumps(result), encoding="utf-8")
