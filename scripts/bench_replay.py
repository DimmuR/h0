"""Replay h0 reviewers on benchmark cases, each as its own capped `claude -p` session.

    python3 -I bench_replay.py <bench dir> <rows file> --main <main checkout> [--parallel 2]
                               [--effort high] [--h0 <h0 checkout>] [--budget <tokens>] [--until HH:MM] [--dry-run]

Rows file: one run per line, `<pr> <skill> <model> [<cap tokens>] [name=<version>]
[args=<skill arguments, comma-separated>] [h0=<git ref>]`, `#` comments allowed.
  skill: disbelieve | review (h0-review: facts, disbelieve and project-review, the UI pass
  on a frontend diff, one merged report);  model: opus | fable | sonnet | a full model id;
  a `gemini-*` id (see `agy models`) runs on Antigravity's `agy -p` instead, in its default
  mode (terminal sandbox, escapes reviewed by agy): no token cap, a timeout of 90 minutes
  (review: 3 hours; capped when hit), usage from agy's JSON reply. Before each such run it
  waits until Antigravity's 5-hour quota has --agy-min-5h percent left (default 50) and starts
  none once its weekly quota is under --agy-floor percent (default 15); stats.json gets the
  quota before and after (agy_quota_used, exact with --parallel 1).
  Default cap: 3M usage tokens, 5M for fable. args: e.g. `args=mutants=8`.
  h0: the h0 commit the run uses (default: the h0 checkout's HEAD); each ref is pinned.
Version name: `name=`, else `<dis|review>-<model>-<effort>`; output in
<bench>/cases/<pr>/runs/<version>/.
A run whose stats.json exists is skipped (never replay twice), and so is one another
invocation is running (running.pid names a live process). A run stopped by the
account's usage limit gets no stats.json: its folder is renamed `<version>.limit-<time>`
after cleanup, so the next invocation runs it again. Rows run in file order,
`--parallel` at a time. `--budget`: start no new run once the runs of this invocation have
used that many usage tokens (runs already going finish under their own caps). `--until
HH:MM`: start no new run after that time (the next such time from the start).

Before the first run each h0 ref the rows use (default HEAD) is pinned in a detached
worktree (<worktrees root>/h0-bench-<sha7>), so edits to h0 during the night don't change
the reviewers. Each run gets the pointer branch h0-bench/<pr>-<version> at the case's round-1
head, the prompt from skills/h0-calibrate/references/replay-prompt.md (review:
replay-prompt-review.md, which also names the run's stack and its machine-wide stack slot),
and token-cap.py. A row whose pinned h0 lacks skills/h0-<skill>/SKILL.md (or this checkout
the prompt) is refused before anything starts.
After it: stats.json (wall minutes, usage tokens, rc, capped), the branch deleted, the run's
stack slot released, and h0-cleanup.sh on its created.txt (worktrees, databases, stacks).
"""

import concurrent.futures
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_platform
from bench import read_json
from h0_roadmap_map import write_file

MODELS = {"opus": "claude-opus-5-5", "fable": "claude-fable-5-2", "sonnet": "claude-sonnet-5-5"}
SHORT = {"disbelieve": "dis", "review": "review"}
PROMPTS = {"review": "replay-prompt-review.md"}
AGY_TIMEOUT = {"disbelieve": 5400, "review": 10800}
AGY_GATE = {"floor": 15.0, "min5h": 50.0}
LIMIT = re.compile(r"usage limit|hit your (?:\w+ )?limit|limit reached|rate.?limit|exhausted your quota|quota", re.I)
SPENT = [0]
KINDS = {"database": "db", "redis": "cache", "redis_index": "cache", "directory": "dir", "folder": "dir",
         "stack_slot": "slot", "ui_stack": "stack"}


def prompt_path(skill):
    """The replay prompt template for the skill."""
    return os.path.join(HERE, "..", "skills", "h0-calibrate", "references", PROMPTS.get(skill, "replay-prompt.md"))


def agy_quota():
    """Antigravity's remaining quota in percent per bucket (gemini-weekly, gemini-5h, ...); {} when unreadable."""
    try:
        r = sh(["agy", "--output-format", "json", "-p", "/usage"], cwd="/tmp", timeout=90)
        groups = json.loads(r.stdout)["command"]["data"]["groups"]
        return {b["id"]: round(b["remaining_fraction"] * 100, 2) for g in groups for b in g["buckets"]}
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return {}


def agy_wait(until):
    """Block until the 5-hour bucket has AGY_GATE["min5h"]% left; returns (quota, refusal or None)."""
    while True:
        q = agy_quota()
        if q.get("gemini-weekly", 100) < AGY_GATE["floor"]:
            return q, f"Antigravity weekly quota {q['gemini-weekly']}% left, under the {AGY_GATE['floor']:g}% floor"
        if q.get("gemini-5h", 100) >= AGY_GATE["min5h"]:
            return q, None
        if until and time.time() >= until:
            return q, "past --until while waiting for the 5-hour quota"
        time.sleep(300)


def sh(cmd, check=False, **kw):
    """Runs cmd and returns the finished process with its output captured as text."""
    return subprocess.run(cmd, capture_output=True, text=True, check=check, **kw)


def opt(args, flag, default=None):
    """The value after flag in args, else default."""
    return args[args.index(flag) + 1] if flag in args else default


def profile_value(profile, key, default):
    """The first word after `key:` in the profile, else default."""
    with open(profile, encoding="utf-8") as f:
        m = re.search(rf"^\s*{key}:\s*(\S+)", f.read(), re.M)
    return m.group(1) if m else default


def pin_h0(h0, wt_root, ref="HEAD"):
    """(worktree path, sha) of ref checked out detached under wt_root as h0-bench-<sha7>; reused when there."""
    sha = sh(["git", "-C", h0, "rev-parse", ref]).stdout.strip()
    path = os.path.join(wt_root, f"h0-bench-{sha[:7]}")
    if not os.path.isdir(path):
        r = sh(["git", "-C", h0, "worktree", "add", "--detach", path, sha])
        if r.returncode and not os.path.isdir(path):
            raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return path, sha


def missing_inputs(h0, skill, ref=None):
    """Files a replay needs that are missing: the skill in the pinned h0 (at `ref` when the
    pin is not checked out, as in --dry-run) and the prompt template this script reads."""
    rel = f"skills/h0-{skill}/SKILL.md"
    if ref:
        has_skill = not sh(["git", "-C", h0, "cat-file", "-e", f"{ref}:{rel}"]).returncode
    else:
        has_skill = os.path.isfile(os.path.join(h0, rel))
    prompt = prompt_path(skill)
    return ([] if has_skill else [os.path.join(h0, rel)]) + ([] if os.path.isfile(prompt) else [prompt])


def rows_of(path):
    """[(pr, skill, model, cap, {name, args, h0})] from the rows file; exits on an unknown skill."""
    out = []
    with open(path, encoding="utf-8") as f:
        rows = f.read().splitlines()
    for line in rows:
        line = line.split("#", 1)[0].split()
        if not line:
            continue
        pr, skill, model = line[:3]
        if skill not in SHORT:
            sys.exit(f"unknown skill {skill}")
        opts = dict(x.split("=", 1) for x in line[3:] if "=" in x)
        nums = [x for x in line[3:] if "=" not in x]
        cap = int(nums[0]) if nums else (5_000_000 if model == "fable" else 3_000_000)
        out.append((int(pr), skill, model, cap, opts))
    return out


def cleanup(main, out):
    """h0-cleanup.sh on the run's manifest, after mapping kind names reviewers invent to its own."""
    p = os.path.join(out, "created.txt")
    if os.path.exists(p):
        lines = []
        with open(p, encoding="utf-8") as f:
            manifest = f.read().splitlines()
        for ln in manifest:
            kind, sep, rest = ln.partition("\t")
            kind = KINDS.get(kind.strip().lower(), kind) if sep else kind
            if sep and kind == "slot":
                sh(["python3", "-I", os.path.join(HERE, "h0-resources.py"), "slot", "release", rest.strip()])
                ln = f"# done {time.strftime('%Y-%m-%d %H:%M')} slot\t{rest}"
            lines.append(kind + sep + rest if sep and not ln.startswith("#") else ln)
        meta = os.path.join(out, "run.json")
        stack = read_json(meta).get("stack") if os.path.exists(meta) else None
        if stack and os.path.isdir(os.path.join(main, "_h0_context", "stacks", stack)) \
                and not any(ln.endswith(f"stack\t{stack}") for ln in lines):
            lines.append(f"stack\t{stack}")
        write_file(p, "\n".join(lines) + "\n")
    sh([os.path.join(HERE, "h0-cleanup.sh"), out], cwd=main)
    release_caches(main, out)


def release_caches(main, out):
    """Free the Redis indexes the run's worktrees claimed (the profile's setup script records
    claims in <ctx>/cache-claims/<index> as "<run id> <worktree>") once those worktrees are gone."""
    ctx = os.path.join(main, "_h0_context")
    setup = profile_value(os.path.join(ctx, "project", "profile.md"), "setup", "").replace("<CTX>", ctx)
    claims = os.path.join(ctx, "cache-claims")
    meta = os.path.join(out, "run.json")
    wt = read_json(meta)["wt"] if os.path.exists(meta) else ""
    if not (setup and wt and os.path.isdir(claims)):
        return
    for f in glob.glob(os.path.join(claims, "*")):
        with open(f, encoding="utf-8") as fh:
            parts = fh.read().split()
        if len(parts) > 1 and parts[1].startswith(wt) and not os.path.isdir(parts[1]):
            sh([setup, "--flush-cache", os.path.basename(f)])


def run_one(bench, main, pins, ctx, wt_root, caps, effort, budget, until, pr, skill, model, cap, opts, dry):
    """Runs one replay and returns a line saying how it went: run, skipped, refused or set aside at the usage limit.
    Writes stats.json, reply.md and report.md under the run's folder and cleans up what the run created."""
    case = read_json(os.path.join(bench, "cases", str(pr), "case.json"))
    head, base = case["rounds"][0], case["base"]
    h0, h0_sha = pins[opts.get("h0", "HEAD")]
    args = opts.get("args", "").replace(",", " ")
    version = opts.get("name") or f"{SHORT[skill]}-{model}-{effort}"
    out = os.path.abspath(os.path.join(bench, "cases", str(pr), "runs", version))
    if os.path.exists(os.path.join(out, "stats.json")):
        return f"#{pr} {version}: done before, skipped"
    gone = missing_inputs(h0, skill, h0_sha if dry else None)
    if gone:
        return (f"#{pr} {version}: refused, not started (h0 pin {h0_sha[:7]}): missing "
                + ", ".join(gone) + "; pin a ref that has the skill with h0=<ref>")
    slug = re.sub(r"[^a-z0-9]", "_", version)
    branch = f"h0-bench/{pr}-{version}"
    wt = os.path.join(wt_root, f"bench-{pr}-{version}")
    project = os.path.basename(os.path.dirname(ctx.rstrip("/"))).lower()
    db = re.sub(r"[^a-z0-9_]", "_", f"{project}_h0_b{pr}_{slug}")[:40]
    with open(prompt_path(skill), encoding="utf-8") as f:
        prompt = f.read()
    stack = "dui-b" + str(pr) + "-" + re.sub(r"[^a-z0-9]+", "-", version.lower()).strip("-")
    slot = f"bench-{pr}-{version}-ui"
    for k, v in {"STACK": stack, "SLOT": slot, "MAIN": main, "H0": h0, "SKILL": "h0-" + skill, "ARGS": args or "none", "BRANCH": branch, "HEAD10": head[:10],
                 "BASE10": base[:10], "PR": str(pr), "CTX": ctx, "OUT": out, "WT": wt, "DB": db,
                 "WT_ROOT": wt_root, "CAP_MEM": caps[0], "CAP_TIMEOUT": caps[1]}.items():
        prompt = prompt.replace("{" + k + "}", v)
    agy = model.startswith("gemini")
    if agy:
        cmd = ["timeout", "--kill-after=60", str(AGY_TIMEOUT[skill]), "agy", "--output-format", "json",
               "--model", model, "--add-dir", h0, "--add-dir", wt_root,
               "-p", prompt]
    else:
        cmd = ["python3", "-I", os.path.join(HERE, "token-cap.py"), "--cap", str(cap), "--log",
               os.path.join(out, "tokencap.log"), "--", "claude", "-p", "--name", f"🤖 bench #{pr} {version} {skill}",
               "--permission-mode", "auto", "--model", MODELS.get(model, model), "--effort", effort, prompt]
    if until and time.time() >= until:
        return f"#{pr} {version}: not started, past --until"
    if budget and SPENT[0] >= budget:
        return f"#{pr} {version}: not started, budget used ({SPENT[0] / 1e6:.1f}M of {budget / 1e6:.1f}M)"
    if dry:
        return f"#{pr} {version}: would run {MODELS.get(model, model)} cap {cap}, wt {wt}, db {db}"
    quota0 = {}
    if agy:
        quota0, refusal = agy_wait(until)
        if refusal:
            return f"#{pr} {version}: not started, {refusal}"
    os.makedirs(out, exist_ok=True)
    lock = os.path.join(out, "running.pid")
    if os.path.exists(lock):
        with open(lock, encoding="utf-8") as f:
            if h0_platform.alive(f.read().strip()):
                return f"#{pr} {version}: already running in another invocation, skipped"
    write_file(lock, str(os.getpid()))
    write_file(os.path.join(out, "run.json"),
               json.dumps({"wt": wt, "db": db, "branch": branch, "stack": stack, "slot": slot}))
    for x in (head, base):
        if sh(["git", "-C", main, "cat-file", "-e", x + "^{commit}"]).returncode:
            sh(["git", "-C", main, "fetch", "-q", "origin", x])
    sh(["git", "-C", main, "branch", "-f", branch, head], check=True)
    created = os.path.join(out, "created.txt")
    if not os.path.exists(created):
        write_file(created, f"main: {main}\nbranch\t{branch}\n")
    t0 = time.time()
    with open(os.path.join(out, "reply.md"), "w", encoding="utf-8") as reply:
        rc = subprocess.run(cmd, cwd=main, stdout=reply, stderr=subprocess.DEVNULL, check=False).returncode
    wall = (time.time() - t0) / 60
    sh(["python3", "-I", os.path.join(HERE, "h0-resources.py"), "slot", "release", slot])
    with open(os.path.join(out, "reply.md"), encoding="utf-8") as f:
        text = f.read()
    agy_usage, status = {}, "SUCCESS"
    if agy:
        try:
            res = json.loads(text)
            agy_usage, status = res.get("usage") or {}, res.get("status", "")
            text = res.get("response") or json.dumps(res)
            write_file(os.path.join(out, "reply.json"), json.dumps(res, indent=1))
            write_file(os.path.join(out, "reply.md"), text)
        except ValueError:
            pass
        if rc == 124:
            rc = 99
    if (rc not in (0, 99) or status != "SUCCESS") and LIMIT.search(text[-2000:]):
        cleanup(main, out)
        os.remove(lock)
        os.rename(out, f"{out}.limit-{time.strftime('%m%d-%H%M')}")
        return f"#{pr} {version}: usage limit hit after {wall:.0f} min; set aside, a later invocation reruns it"
    if not os.path.exists(os.path.join(out, "report.md")):
        part = text.split("=== report.md", 1)
        write_file(os.path.join(out, "report.md"), part[1] if len(part) > 1 else text)
    if agy:
        tok = {"input": agy_usage.get("input_tokens", 0), "cache_write": 0,
               "output": agy_usage.get("output_tokens", 0) + agy_usage.get("thinking_tokens", 0),
               "cache_read": agy_usage.get("cache_read_tokens", 0)}
    else:
        with open(os.path.join(out, "tokencap.log"), encoding="utf-8") as f:
            last = [ln for ln in f if "final in" in ln]
        nums = dict(re.findall(r"(in|write|out|reads) (\d+)", last[-1])) if last else {}
        tok = {k: int(nums.get(s, 0)) for k, s in
               (("input", "in"), ("cache_write", "write"), ("output", "out"), ("cache_read", "reads"))}
    stats = {"pr": pr, "version": version, "skill": skill, "args": args, "model": MODELS.get(model, model), "effort": effort,
             "h0": h0_sha, "start": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
             "wall_min": round(wall, 1), "rc": rc, "capped": rc == 99, "cap": cap,
             "usage_tokens": tok["input"] + tok["cache_write"] + tok["output"], **tok}
    if agy:
        quota1 = agy_quota()
        stats.update(agy_status=status, agy_quota_before=quota0, agy_quota_after=quota1,
                     agy_quota_used={k: round(quota0[k] - quota1[k], 2) for k in quota0 if k in quota1})
    write_file(os.path.join(out, "stats.json"), json.dumps(stats, indent=1))
    SPENT[0] += stats["usage_tokens"]
    cleanup(main, out)
    os.remove(lock)
    return (f"#{pr} {version}: rc {rc}{' CAPPED' if rc == 99 else ''}, {wall:.0f} min,"
            f" {stats['usage_tokens'] / 1e6:.2f}M usage tokens")


def main(argv):
    """Pins the h0 refs, cleans up after finished runs and runs the rows --parallel at a time, printing each result."""
    if len(argv) < 2 or "--main" not in argv:
        sys.exit(__doc__)
    bench, rows_file = os.path.abspath(argv[0]), argv[1]
    main_co = os.path.abspath(opt(argv, "--main"))
    ctx = os.path.join(main_co, "_h0_context")
    profile = os.path.join(ctx, "project", "profile.md")
    wt_root = profile_value(profile, "root", os.path.expanduser("~/worktrees"))
    caps = (profile_value(profile, "heavy_mem", "8G"), profile_value(profile, "heavy_timeout", "1200"))
    effort = opt(argv, "--effort", "high")
    dry = "--dry-run" in argv
    h0_co = os.path.abspath(opt(argv, "--h0", os.path.join(HERE, "..")))
    rows = rows_of(rows_file)
    pins = {}
    for ref in sorted({r[4].get("h0", "HEAD") for r in rows}):
        pins[ref] = (h0_co, ref) if dry else pin_h0(h0_co, wt_root, ref)
    until = 0
    if opt(argv, "--until"):
        hh, mm = map(int, opt(argv, "--until").split(":"))
        t = time.localtime()
        until = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hh, mm, 0, 0, 0, -1))
        if until <= time.time():
            until += 86400
    if not dry:
        for st in glob.glob(os.path.join(bench, "cases", "*", "runs", "*", "stats.json")):
            cleanup(main_co, os.path.dirname(st))
    par = int(opt(argv, "--parallel", "2"))
    AGY_GATE["floor"] = float(opt(argv, "--agy-floor", AGY_GATE["floor"]))
    AGY_GATE["min5h"] = float(opt(argv, "--agy-min-5h", AGY_GATE["min5h"]))
    budget = int(opt(argv, "--budget", "0"))
    print(f"{len(rows)} runs, {par} at a time, effort {effort}, h0 pins "
          + ", ".join(f"{k}={v[0]}" for k, v in pins.items())
          + (f", until {time.strftime('%m-%d %H:%M', time.localtime(until))}" if until else ""), flush=True)
    with concurrent.futures.ThreadPoolExecutor(par) as ex:
        futs = [ex.submit(run_one, bench, main_co, pins, ctx, wt_root, caps, effort, budget, until, *r, dry)
                for r in rows]
        for f in futs:
            try:
                print(time.strftime("%H:%M"), f.result(), flush=True)
            except Exception as e:
                print(time.strftime("%H:%M"), "FAILED:", e, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
