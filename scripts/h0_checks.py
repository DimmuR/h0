"""Run a task's acceptance checks (checks/acceptance/, written and locked at refine) against its app.

    python3 -I h0-checks.py [--ctx <_h0_context>] <command> ...

    run <id> [--url URL] [--api URL] [--label L] [--timeout SEC] [--base]
                     runs every check index.md names (ac-<n>.sh|.bash|.py|.js|.mjs|.cjs), one at a
                     time, each killed after --timeout seconds (default 120), with the contract
                     of templates/acceptance-checks.md in its environment: --url (default $FE),
                     --api (default $BE, else --url), the profile's accounts and browser, the
                     task's worktree. When the app does not answer at --url, no check runs and
                     each is an error. Writes checks/acceptance/results-<label>.md (AC → pass,
                     fail, error or manual → the output tail) and results-<label>.json, and each
                     check's log and files under results-<label>/. The label defaults to the
                     running stage (`proof`, `self-check-r2`; a feedback or restack task's id
                     first), else `manual-<time>`. A feedback or restack task runs its change
                     task's checks. --base (label `base`): the proof on base before any code; each
                     check must fail at its expectation (exit 1), a `holds today` one pass; any
                     other result marks the check broken, and the run exits 1
    lint <id>        index.md names a check or `manual: <why>` for every AC of task.md, every
                     check file parses (bash -n, node --check, Python compile), and no file
                     waits for `networkidle`

Exit codes: 0 every check passed (lint: nothing found), 1 a check failed or errored (lint:
problems), 2 usage, 4 no task.
"""

import argparse
import datetime
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_tbase
import h0_tchecks
from h0_roadmap_map import write_file

INTERPRETERS = {".sh": ["bash"], ".bash": ["bash"], ".py": ["python3"], ".js": ["node"], ".mjs": ["node"],
                ".cjs": ["node"]}
TAIL = 30
RUN_ID_LABEL_MAX = 40


def profile(ctx):
    """The project's profile settings; {} when the profile can't be read."""
    import h0_resources
    try:
        return h0_resources.load_profile(ctx)[0]
    except h0_tbase.Refused:
        return {}


def accounts_env(conf):
    """The profile's accounts as check environment: all as JSON, plus one admin's and one user's email and password."""
    accounts = [a for a in conf.get("accounts") or [] if isinstance(a, dict)]
    admin = next((a for a in accounts if str(a.get("role", "")).lower() == "admin"), {})
    user = next((a for a in accounts if str(a.get("role", "")).lower() != "admin"), accounts[0] if accounts else {})
    return {"H0_ACCOUNTS": json.dumps(accounts, ensure_ascii=False),
            "H0_USER_EMAIL": str(user.get("email") or ""), "H0_USER_PASSWORD": str(user.get("password") or ""),
            "H0_ADMIN_EMAIL": str(admin.get("email") or ""), "H0_ADMIN_PASSWORD": str(admin.get("password") or "")}


def default_label(task):
    """The results label: the running stage's, else manual-<time> (prefixed with the task id outside a change task)."""
    lock = task.get("lock")
    if lock:
        return h0_tchecks.results_label(task, lock["stage"])
    label = "manual-" + datetime.datetime.now().strftime("%Y%m%d-%H%M")
    return label if task["kind"] == "change" else f"{task['id']}-{label}"


def answers(url):
    """None when the app answers at url (any HTTP status), else why not."""
    try:
        with urllib.request.urlopen(url, timeout=5):
            return None
    except urllib.error.HTTPError as e:
        e.close()
        return None
    except (urllib.error.URLError, OSError, ValueError) as e:
        return str(getattr(e, "reason", e))


def tail(path, n=TAIL):
    """The last n lines of a log file."""
    with open(path, encoding="utf-8", errors="replace") as f:
        return "\n".join(f.read().rstrip("\n").splitlines()[-n:])


def run_one(cmd, cwd, env, log, timeout):
    """(result, exit code, note) of one check: exit 0 pass, 2 error (could not check), timeout error, else fail."""
    with open(log, "w", encoding="utf-8") as out:
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            out.write(f"could not start {cmd[0]}: {e}\n")
            return "error", None, f"could not start {cmd[0]}"
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            out.write(f"\nkilled after {timeout} s\n")
            return "error", None, f"timed out after {timeout} s"
    if rc == 0:
        return "pass", rc, None
    return ("error" if rc == 2 else "fail"), rc, None


def head_of(wt):
    """The worktree's HEAD sha, or None without a worktree."""
    if not wt or not os.path.isdir(wt):
        return None
    r = h0_tbase.git("rev-parse", "HEAD", cwd=wt)
    return r.stdout.strip() if r.returncode == 0 else None


def run_id(label, now=None):
    """Unique per run, with the time spelled in letters (some apps refuse names with long numbers), and
    short: a long feedback label made it pass 64 characters, which apps refuse as a name."""
    stamp = (now or datetime.datetime.now()).strftime("%H%M%S")
    return f"{label[:RUN_ID_LABEL_MAX].rstrip('-')}-{stamp.translate(str.maketrans('0123456789', 'abcdefghij'))}"


def on_base(row, holds_today):
    """None when a check behaves on base as a sound check must, else why it is broken."""
    want = "pass" if holds_today else "fail"
    if row["result"] == want:
        return None
    if row["result"] == "error":
        return "errors on base: it could not check (setup, a selector, a control or a timeout)"
    if want == "fail":
        return "passes on base: it doesn't see the behaviour the criterion asks for"
    return "fails on base though the criterion holds today"


def run(ctx, task_id, url=None, api=None, label=None, timeout=120, base=False):
    """Runs each check index.md names, one at a time, against the app; writes results-<label>.md and .json.
    Returns (summary, path of the .md). Refuses when index.md names no check; with base, marks broken checks."""
    d = h0_tbase.task_dir(ctx, task_id)
    task = h0_tbase.load(d)
    adir = h0_tchecks.acceptance_dir(d, task)
    rows = h0_tchecks.parse_index(h0_tbase.read(adir, "index.md"))
    if not rows:
        raise h0_tbase.Refused(f"no acceptance checks: {adir}/index.md is missing or names no AC")
    owner = os.path.dirname(os.path.dirname(adir))
    conf = profile(ctx)
    label = label or ("base" if base else default_label(task))
    if task["kind"] != "change" and not label.startswith(task["id"]):
        label = f"{task['id']}-{label}"
    out_dir = os.path.join(adir, f"results-{label}")
    os.makedirs(out_dir, exist_ok=True)
    url = url or os.environ.get("FE") or ""
    api = api or os.environ.get("BE") or url
    wt = ((task.get("resources") or {}).get("worktree")
          or (h0_tbase.load(owner).get("resources") or {}).get("worktree") or "")
    browser = conf.get("browser") if isinstance(conf.get("browser"), dict) else {}
    env = dict(os.environ, H0_BASE_URL=url, H0_API_URL=api, H0_WT=wt, H0_TASK=task["id"],
               H0_RUN_ID=run_id(label),
               H0_BROWSER=str(browser.get("executable") or ""), H0_CHECK_TIMEOUT=str(timeout), **accounts_env(conf))
    if browser.get("node_path"):
        env["NODE_PATH"] = os.pathsep.join(filter(None, [str(browser["node_path"]), os.environ.get("NODE_PATH")]))
    down = answers(url) if url else None
    results = []
    for r in rows:
        row = {"ac": r["ac"], "check": r["check"], "result": "manual", "exit": None, "seconds": 0,
               "tail": r["manual"] or ""}
        if r["check"]:
            path = os.path.join(adir, r["check"])
            interp = INTERPRETERS.get(os.path.splitext(path)[1])
            work = os.path.join(out_dir, r["ac"].lower())
            os.makedirs(work, exist_ok=True)
            log = os.path.join(out_dir, f"{r['ac'].lower()}.log")
            started = time.monotonic()
            if down:
                row.update(result="error", tail=f"the app does not answer at {url}: {down}")
            elif not os.path.isfile(path) or not interp:
                row.update(result="error", tail=f"no runnable check at checks/acceptance/{r['check']}")
            else:
                result, rc, note = run_one(interp + [path], work, dict(env, H0_CHECK_OUT=work), log, timeout)
                row.update(result=result, exit=rc, tail="\n".join(filter(None, [note, tail(log)])))
            row["seconds"] = round(time.monotonic() - started, 1)
            if base:
                row["broken"] = on_base(row, r["holds_today"])
        results.append(row)
    counts = {k: sum(1 for x in results if x["result"] == k) for k in ("pass", "fail", "error", "manual")}
    summary = {"label": label, "task": task["id"], "at": h0_tbase.now(), "head": head_of(wt), "url": url, "api": api,
               "lock": h0_tchecks.locked_hash(d, task),
               "checks": h0_tchecks.acceptance_hash(h0_tchecks.acceptance_files(adir)), "counts": counts,
               "results": results}
    if base:
        summary["broken"] = sum(1 for x in results if x.get("broken"))
    base = os.path.join(adir, f"results-{label}")
    write_file(base + ".json", json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    write_file(base + ".md", report(summary))
    return summary, base + ".md"


def exit_note(code):
    """" (exit N)" for a nonzero exit code, else ''."""
    return "" if code in (None, 0) else f" (exit {code})"


def report(s):
    """results-<label>.md: counts, a table per AC, then the output of each failed, errored, broken or manual one."""
    c = s["counts"]
    lines = [f"# Acceptance checks: {s['label']}", "",
             *([f"Proof on base: {s['broken']} broken" if s["broken"] else "Proof on base: every check sound", ""]
               if "broken" in s else []),
             (f"Task {s['task']} · head {(s['head'] or '-')[:10]} · app {s['url'] or '-'} · api {s['api'] or '-'} · "
             f"{s['at']} · locked {s['lock'] or 'not locked'}"),
             f"{c['pass']} pass · {c['fail']} fail · {c['error']} error · {c['manual']} manual", "",
             "| AC | check | result | seconds |", "| --- | --- | --- | --- |"]
    lines += [f"| {r['ac']} | {r['check'] or '-'} | {r['result']}{exit_note(r['exit'])} | {r['seconds']} |"
              for r in s["results"]]
    for r in s["results"]:
        if r.get("broken"):
            lines += ["", f"## {r['ac']} broken ({r['check']}): {r['broken']}", "", "```", r["tail"] or "(no output)",
                      "```"]
        elif r["result"] in ("fail", "error") and "broken" not in s:
            lines += ["", f"## {r['ac']} {r['result']} ({r['check']})", "", "```", r["tail"] or "(no output)", "```"]
        elif r["result"] == "manual":
            lines += ["", f"## {r['ac']} manual", "", r["tail"]]
    return "\n".join(lines) + "\n"


def lint(ctx, task_id):
    """What is wrong with the task's checks: ACs index.md misses, files that don't parse, waits for networkidle."""
    d = h0_tbase.task_dir(ctx, task_id)
    task = h0_tbase.load(d)
    adir = h0_tchecks.acceptance_dir(d, task)
    owner = os.path.dirname(os.path.dirname(adir))
    problems = h0_tchecks.index_fails(h0_tbase.read(owner, "task.md"), adir)
    for rel in sorted(h0_tchecks.acceptance_files(adir)):
        if os.path.splitext(rel)[1] not in INTERPRETERS:
            continue
        with open(os.path.join(adir, rel), encoding="utf-8", errors="replace") as f:
            if "networkidle" in f.read():
                problems.append(f"{rel}: waits for networkidle, which can come before the content loads; wait for "
                                "the element or response the expectation reads")
    for r in h0_tchecks.parse_index(h0_tbase.read(adir, "index.md")):
        path = os.path.join(adir, r["check"] or "")
        if not r["check"] or not os.path.isfile(path):
            continue
        ext = os.path.splitext(path)[1]
        if ext == ".py":
            with open(path, encoding="utf-8") as f:
                try:
                    compile(f.read(), path, "exec")
                except SyntaxError as e:
                    problems.append(f"{r['ac']}: {r['check']} line {e.lineno}: {e.msg}")
            continue
        cmd = ["bash", "-n", path] if ext in (".sh", ".bash") else ["node", "--check", path]
        if not shutil.which(cmd[0]):
            problems.append(f"{r['ac']}: {r['check']} not parsed: {cmd[0]} is not on PATH")
            continue
        p = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if p.returncode:
            last = (p.stderr or p.stdout).strip().splitlines()
            problems.append(f"{r['ac']}: {r['check']}: {last[-1] if last else 'does not parse'}")
    return problems


def main(argv):
    """Command line entry: run or lint; 0 all passed or nothing found, 1 a failure or problem, 2 usage, 4 no task."""
    p = argparse.ArgumentParser(prog="h0-checks.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("id")
    r.add_argument("--url")
    r.add_argument("--api")
    r.add_argument("--label")
    r.add_argument("--timeout", type=int, default=120)
    r.add_argument("--base", action="store_true")
    sub.add_parser("lint").add_argument("id")
    a = p.parse_args(argv)
    ctx = a.ctx and os.path.realpath(a.ctx) or h0_tbase.find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context found (run /h0-init or pass --ctx)", file=sys.stderr)
        return 2
    try:
        if a.cmd == "lint":
            problems = lint(ctx, a.id)
            for line in problems:
                print(line)
            return 1 if problems else 0
        summary, path = run(ctx, a.id, a.url, a.api, a.label, a.timeout, a.base)
    except h0_tbase.NotFound as e:
        print(e, file=sys.stderr)
        return 4
    except h0_tbase.Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    c = summary["counts"]
    print(f"{c['pass']} pass, {c['fail']} fail, {c['error']} error, {c['manual']} manual: {path}")
    for row in summary["results"]:
        if a.base and row.get("broken"):
            print(f"{row['ac']} broken: {row['broken']}")
        elif not a.base and row["result"] in ("fail", "error"):
            last = (row["tail"] or "").strip().splitlines()
            print(f"{row['ac']} {row['result']}: {last[-1] if last else '(no output)'}")
    if a.base:
        return 1 if summary["broken"] else 0
    return 1 if c["fail"] or c["error"] else 0
