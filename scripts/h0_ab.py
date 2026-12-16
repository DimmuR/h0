"""A/B of two h0 versions on the same refined tasks, judged blind.

    python3 -I h0-ab.py --ctx <_h0_context> split <name> <task>...
    python3 -I h0-ab.py --ctx <_h0_context> run <name> --a <ref> --b <ref>
    python3 -I h0-ab.py --ctx <_h0_context> report <name> [--reveal]

split: each refined task gets two copies, `<task>-x` and `<task>-y`, with the same task.md,
acceptance checks, sources and answers; their queue target is handover. Which label runs which
version is drawn at random and kept in `<ctx>/ab/<name>/key.json`, so the user compares X and Y
without knowing which is new.
run: pins both refs in detached worktrees (as bench_replay does) and starts one queue drain per
version from its own pinned checkout, each limited to its own copies (`--only`) and with its own
log folder, so each version's scripts and skills drive its tasks. A ref from before the always-on
queue has no `drain`: its `run --only --night` starts instead. Tasks get no own limit or stop.
report: per pair, from the tasks' own files: outcome, risk level, minutes and tokens per stage,
plan size, questions and blocks, review findings, acceptance checks, diff size. `--reveal` adds
which version each label was.
"""
import argparse
import glob
import json
import os
import random
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import h0_qbacklog
import h0_qbase
import h0_roadmap_map
import h0_tbase

LABELS = ("x", "y")
SKIP = {"runs", "logs", "self-check", "proof", "evidence", ".task.lock", ".resources.lock", ".send.lock", ".questions.lock", "created.txt"}


def ab_dir(ctx, name):
    return os.path.join(ctx, "ab", name)


def read_json(path, default=None):
    """The file's JSON, or `default` when it is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def copy_task(ctx, src_id, label):
    """Copies the task folder to `<task>-<label>` without its runs, logs and review output, ready to run again.
    Refuses when the copy exists. The new id."""
    src = h0_tbase.task_dir(ctx, src_id)
    new_id = f"{src_id}-{label}"
    dst = os.path.join(os.path.dirname(src), new_id)
    if os.path.exists(dst):
        raise h0_tbase.Refused(f"{new_id} already exists")
    shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n in SKIP and d == src])
    with h0_tbase.editing(dst) as task:
        task["id"] = new_id
        task["resources"] = {}
        task.pop("lock", None)
        task["status"] = "ready"
        task["ab"] = {"of": src_id, "label": label}
    return new_id


def check_splittable(ctx, t, tasks):
    """Refuses a task that is not refined yet, is named twice, or already has an A/B copy."""
    task = h0_tbase.load(h0_tbase.task_dir(ctx, t))
    if not any(h.get("stage") == "refine" and h.get("outcome") == "done" for h in task.get("history") or []):
        raise h0_tbase.Refused(f"{t} is not refined yet; refine it first")
    if tasks.count(t) > 1:
        raise h0_tbase.Refused(f"{t} is named twice")
    for label in LABELS:
        if os.path.exists(os.path.join(os.path.dirname(h0_tbase.task_dir(ctx, t)), f"{t}-{label}")):
            raise h0_tbase.Refused(f"{t}-{label} already exists")


def take_back_copies(ctx, ids):
    """Undoes half-made split copies: each id's queue row and folder go, so a refused split can be
    retried. A queue that can't be read is left alone; nothing was added to it either."""
    for i in ids:
        try:
            h0_qbacklog.remove(ctx, i)
        except Exception:
            pass
        shutil.rmtree(h0_tbase.task_dir(ctx, i), ignore_errors=True)


def split(ctx, name, tasks, seed=None):
    """Two queued copies of each refined task, versions drawn at random to the labels and saved in key.json.
    Refuses an A/B name already split, and checks every task before copying any; a copy or queue step
    that fails takes the copies back, so the refusal leaves nothing to repair. The pairs."""
    d = ab_dir(ctx, name)
    if os.path.exists(os.path.join(d, "key.json")):
        raise h0_tbase.Refused(f"A/B {name} already exists")
    for t in tasks:
        check_splittable(ctx, t, tasks)
    rng = random.Random(seed)
    pairs, made = [], []
    try:
        for t in tasks:
            ids = {}
            for label in LABELS:
                ids[label] = copy_task(ctx, t, label)
                made.append(ids[label])
            for i in ids.values():
                h0_qbacklog.add(ctx, i, target="handover", out=lambda *_: None)
            a_label = rng.choice(LABELS)
            pairs.append({"task": t, "ids": ids, "a": a_label, "b": "y" if a_label == "x" else "x"})
    except h0_qbase.Refused as e:
        take_back_copies(ctx, made)
        raise h0_tbase.Refused(str(e)) from e
    except Exception:
        take_back_copies(ctx, made)
        raise
    os.makedirs(d, exist_ok=True)
    h0_roadmap_map.write_file(os.path.join(d, "key.json"), json.dumps({"pairs": pairs}, indent=1) + "\n")
    return pairs


def run(ctx, name, ref_a, ref_b, wt_root=None):
    """Pins both refs in worktrees and starts one detached queue runner per version on its own copies.
    Refuses before split. [(version, pid, log path)]."""
    import bench_replay
    key = read_json(os.path.join(ab_dir(ctx, name), "key.json"))
    if not key:
        raise h0_tbase.Refused(f"no A/B {name}; split first")
    wt_root = wt_root or os.path.expanduser("~/worktrees")
    pins = {"a": bench_replay.pin_h0(H0, wt_root, ref_a), "b": bench_replay.pin_h0(H0, wt_root, ref_b)}
    key["refs"] = {v: {"ref": r, "sha": pins[v][1], "path": pins[v][0]} for v, r in (("a", ref_a), ("b", ref_b))}
    h0_roadmap_map.write_file(os.path.join(ab_dir(ctx, name), "key.json"), json.dumps(key, indent=1) + "\n")
    started = []
    for version in ("a", "b"):
        only = ",".join(p["ids"][p[version]] for p in key["pairs"])
        qpy = os.path.join(pins[version][0], "scripts", "h0_queue.py")
        with open(qpy, encoding="utf-8") as f:
            verb = "drain" if '"drain"' in f.read() else "run"
        cmd = [sys.executable, "-I", os.path.join(pins[version][0], "scripts", "h0-queue.py"), "--ctx", ctx, verb,
               "--only", only, "--night", f"ab-{name}-{version}"]
        log_path = os.path.join(ab_dir(ctx, name), f"run-{version}.log")
        with open(log_path, "a", encoding="utf-8") as log:
            import h0_platform
            p = subprocess.Popen([*h0_platform.keep_awake_prefix(), *cmd], stdout=log, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
        started.append((version, p.pid, log_path))
    return started


def metrics(ctx):
    """The context's stage-run rows grouped by task."""
    rows = {}
    path = os.path.join(ctx, "metrics", "stage-runs.jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    r = json.loads(ln)
                    rows.setdefault(r.get("task") or r.get("item"), []).append(r)
    return rows


def count(path, pattern):
    """How many times the pattern matches lines of the file; None when the file can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            return len(re.findall(pattern, f.read(), re.M))
    except OSError:
        return None


def checks(d):
    """The task's acceptance results as "n/m pass (others)", from the proof run or the latest one; "-" without."""
    base = os.path.join(d, "checks", "acceptance")
    proof = os.path.join(base, "results-proof.json")
    results = [proof] if os.path.exists(proof) else sorted(
        glob.glob(os.path.join(base, "results-*.json")), key=os.path.getmtime)[-1:]
    data = read_json(results[0]) if results else None
    if not data:
        return "-"
    rows = data.get("results") or []
    tally = {}
    for r in rows:
        tally[r.get("result")] = tally.get(r.get("result"), 0) + 1
    detail = ", ".join(f"{n} {k}" for k, n in sorted(tally.items()) if k != "pass")
    return f"{tally.get('pass', 0)}/{len(rows)} pass" + (f" ({detail})" if detail else "")


def diff_size(ctx, task):
    """The task branch's "+added/-deleted" lines against its base, or "-" before it has a branch."""
    res = task.get("resources") or {}
    base, branch = res.get("base_sha"), res.get("branch")
    if not base or not branch:
        return "-"
    main = os.path.dirname(os.path.abspath(ctx))
    r = subprocess.run(["git", "-C", main, "diff", "--shortstat", f"{base}..{branch}"], capture_output=True, text=True, check=True)
    m = re.search(r"(\d+) insertion", r.stdout)
    n = re.search(r"(\d+) deletion", r.stdout)
    return f"+{m.group(1) if m else 0}/-{n.group(1) if n else 0}"


def facts(ctx, task_id, rows):
    """One task's row of the comparison: outcome, minutes, tokens, plan, questions, review and checks, diff."""
    d = h0_tbase.task_dir(ctx, task_id)
    task = h0_tbase.load(d)
    mine = rows.get(task_id, [])
    rounds = sorted(glob.glob(os.path.join(d, "self-check", "r*", "report.md")))
    return {
        "outcome": f"{task.get('stage')}, {task.get('status')}",
        "minutes": round(sum(r.get("minutes") or 0 for r in mine)),
        "tokens": f"{sum(r.get('tokens') or 0 for r in mine) / 1e6:.2f}M",
        "plan lines": count(os.path.join(d, "plan.md"), r"^.*$") or "-",
        "questions": count(os.path.join(d, "questions.md"), r"^## Q-\d+") or 0,
        "blocks": count(os.path.join(d, "questions.md"), r"^blocks: yes") or 0,
        "review rounds": len(rounds),
        "bugs found": sum(count(p, r"^\| *B-\d+") or 0 for p in rounds),
        "checks": checks(d),
        "diff": diff_size(ctx, task),
    }


def report(ctx, name, reveal=False):
    """The markdown comparison of X and Y per pair; with reveal also risk levels and which version each label was.
    Refuses an unknown A/B name."""
    key = read_json(os.path.join(ab_dir(ctx, name), "key.json"))
    if not key:
        raise h0_tbase.Refused(f"no A/B {name}")
    rows = metrics(ctx)
    out = [f"# A/B {name}", ""]
    for p in key["pairs"]:
        out += [f"## {p['task']}", "", "| | X | Y |", "| --- | --- | --- |"]
        fx, fy = facts(ctx, p["ids"]["x"], rows), facts(ctx, p["ids"]["y"], rows)
        out += [f"| {k} | {fx[k]} | {fy[k]} |" for k in fx]
        if reveal:
            rx = h0_tbase.load(h0_tbase.task_dir(ctx, p["ids"]["x"])).get("risk") or {}
            ry = h0_tbase.load(h0_tbase.task_dir(ctx, p["ids"]["y"])).get("risk") or {}
            out.append(f"| risk level | {rx.get('level') or '-'} | {ry.get('level') or '-'} |")
            refs = key.get("refs") or {}
            out.append(f"| version | {p_version(p, 'x', refs)} | {p_version(p, 'y', refs)} |")
        out.append("")
    return "\n".join(out)


def p_version(pair, label, refs):
    """Which version, a or b with its ref, ran under the label."""
    v = "a" if pair["a"] == label else "b"
    return f"{v} ({(refs.get(v) or {}).get('ref', '?')})"


def main(argv=None):
    """Runs split, run or report and prints the result; 1 when refused."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ctx", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split")
    s.add_argument("name")
    s.add_argument("tasks", nargs="+")
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("--a", required=True)
    r.add_argument("--b", required=True)
    p = sub.add_parser("report")
    p.add_argument("name")
    p.add_argument("--reveal", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "split":
            for pair in split(a.ctx, a.name, a.tasks):
                print(f"{pair['task']}: {pair['ids']['x']}, {pair['ids']['y']}")
        elif a.cmd == "run":
            for version, pid, log in run(a.ctx, a.name, a.a, a.b):
                print(f"version {version}: runner pid {pid}, log {log}")
        else:
            print(report(a.ctx, a.name, a.reveal))
    except h0_tbase.Refused as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
