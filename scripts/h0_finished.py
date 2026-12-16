"""What h0 left on disk for work that is finished: one rule, used by /h0-cleanup and the day page.

    python3 -I h0_finished.py [--ctx <_h0_context>] [--json]

Finished means: a task marked done or superseded, or whose PR (its own `pr`, or for a change task
the merged PR from its own branch) is merged or closed on GitHub, or a task with no PR whose
issue is closed on GitHub; a run inside a finished
task; a review of someone's PR that is merged, closed or approved. Only manifests (`created.txt`)
with open lines that still hold something real count: a kind h0-cleanup.sh removes (worktree, db,
stack, branch, dir, undo; older manifests' database) whose thing still exists (a database or
undo is taken as existing, but `undo kill <pid>` only while that process runs);
`product` lines are kept for good, notes in other words hold nothing. Each item says why it is finished
and the commands that clean it, in order:

- a change task whose PR merged but whose status isn't done yet: `h0-task.py gh <id> merged --pr N`
  first (the task is then done, as it would be by hand), then `h0-resources.py release <id>`;
- another task kind whose PR merged, or any task whose PR was closed without merging:
  `h0-resources.py release <id> --force`, and `ask` is set (the user says yes for that task);
- a task with no PR whose issue was closed: `h0-task.py drop <id>` first, then `h0-resources.py
  release <id>`, and `ask` is set;
- a run or a review: `h0-cleanup.sh <its folder>` (with `--with-undo` when an undo line is open:
  the desk shows the steps before the user sends them);
- a work folder whose tasks were all dropped (or have a closed issue and no PR) and that holds
  nothing in any manifest: the drops, then `h0-cleanup.sh --folder <folder>`, and `ask` is set.

Worktrees of the user's own (no h0 manifest) whose branch's PR is merged or closed are listed with
`git worktree remove` and `git branch -D`, `manifest` None: deleted only when the user names them,
and listed only when the branch holds no commit that PR's head lacks (without a head commit from
GitHub: no commit missing from every other branch and remote).
Read-only; prints the items (or JSON). GitHub is read with `gh` (the repo's last 200 PRs, then
one `gh pr view` per PR not among them); without it nothing counts as finished by its PR.
"""
import argparse
import contextlib
import datetime
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_tbase

DONE = ("done", "merged")
REAL = ("worktree", "db", "database", "stack", "branch", "dir", "undo")
PR_FIELDS = "number,state,headRefName,headRefOid,reviewDecision,mergedAt,closedAt,url"
PR_CACHE_DAYS = 1


def gh(*args):
    """(parsed JSON, None) of a gh call, or (None, the error's last line) when gh fails or prints no JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], capture_output=True, text=True, timeout=60, check=False)
    except FileNotFoundError:
        return None, "is not installed"
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if r.returncode:
        return None, ((r.stderr or r.stdout).strip().splitlines() or ["gh failed"])[-1]
    try:
        return json.loads(r.stdout or "null"), None
    except ValueError:
        return None, "gh returned no JSON"


def read_json(path):
    """The JSON in path, or None when the file is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def open_lines(manifest):
    """The manifest's lines still to clean: `kind<TAB>value`, not `# done …`, not `product`."""
    try:
        with open(manifest, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return [ln for ln in lines if "\t" in ln and not ln.lstrip().startswith("#") and not ln.startswith("product\t")]


def manifest_main(manifest):
    """The main checkout a manifest names on its `main:` line, or None."""
    with contextlib.suppress(OSError):
        with open(manifest, encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("main:"):
                    return ln.split(":", 1)[1].strip()
    return None


def still_there(ctx, main, kind, val):
    """Whether what a manifest line names still exists: worktrees and folders on disk, a stack's state
    folder, a branch in the main checkout. A database or an undo command can't be checked here: kept."""
    if kind in ("worktree", "dir"):
        return os.path.exists(val)
    m = re.fullmatch(r"kill (\d+)", val) if kind == "undo" else None
    if m:
        return os.path.isdir(f"/proc/{m.group(1)}") if os.path.isdir("/proc") else True
    if kind == "stack":
        return os.path.isdir(os.path.join(ctx, "stacks", val))
    if kind == "branch":
        return subprocess.run(["git", "-C", main or os.path.dirname(ctx), "rev-parse", "--verify", "--quiet",
                               f"refs/heads/{val}"], capture_output=True, check=False).returncode == 0
    return True


def held_lines(ctx, manifest):
    """The open lines that still hold something real: a kind h0-cleanup.sh removes, still there. Notes
    in other words (test users, seeded data, files in the run folder) don't hold anything."""
    main = manifest_main(manifest)
    out = []
    for ln in open_lines(manifest):
        kind, _, val = ln.partition("\t")
        if kind in REAL and still_there(ctx, main, kind, val.strip()):
            out.append(ln)
    return out


def holds(lines):
    """{"worktree": path, "db": name, "stack": id, "branches": n, "other": n} of open manifest lines."""
    out = {"branches": 0, "other": 0}
    for ln in lines:
        kind, _, val = ln.partition("\t")
        if kind in ("worktree", "db", "stack") and kind not in out:
            out[kind] = val.strip()
        elif kind == "branch":
            out["branches"] += 1
        else:
            out["other"] += 1
    return out


def pr_cache(repo):
    """Where a repo's PR list is cached: <XDG_STATE_HOME>/h0/prs/<owner>__<repo>.json."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(state, "h0", "prs", repo.replace("/", "__") + ".json")


class PRs:
    """PR states of one repo: the last 200 at once, any other on demand. The list is kept in the state
    folder: a run within a day of the last full read asks only for the PRs updated since (overlapping
    by 10 minutes: GitHub's search lags), a fraction of a second instead of seconds."""

    def __init__(self, repo, problems):
        """Reads the repo's PRs (only those updated since the last read when the cache is fresh) and saves the cache.
        A gh failure is added to problems and leaves no repo: then no PR counts."""
        self.repo, self.problems, self.num, self.head = repo, problems, {}, {}
        if not repo:
            return
        now = datetime.datetime.now(datetime.timezone.utc)
        cache = read_json(pr_cache(repo)) or {}
        full = cache.get("full_at") or ""
        fresh = full and now - datetime.datetime.fromisoformat(full) < datetime.timedelta(days=PR_CACHE_DAYS)
        args = ["pr", "list", "-R", repo, "--state", "all", "--limit", "200", "--json", PR_FIELDS]
        if fresh:
            since = datetime.datetime.fromisoformat(cache["read_at"]) - datetime.timedelta(minutes=10)
            args += ["--search", f"updated:>={since.strftime('%Y-%m-%dT%H:%M:%SZ')}"]
        data, err = gh(*args)
        if err:
            problems.append(f"PR states for cleanup: gh {err}")
            self.repo = None
            return
        known = {int(n): p for n, p in (cache.get("prs") or {}).items()} if fresh else {}
        known.update({p["number"]: p for p in data or []})
        for n in sorted(known, reverse=True):
            self.num[n] = known[n]
            self.head.setdefault(known[n]["headRefName"], known[n])
        stamp = now.isoformat(timespec="seconds")
        with contextlib.suppress(OSError):
            os.makedirs(os.path.dirname(pr_cache(repo)), exist_ok=True)
            import h0_roadmap_map
            h0_roadmap_map.write_file(pr_cache(repo), json.dumps(
                {"full_at": full if fresh else stamp, "read_at": stamp, "prs": {str(n): p for n, p in self.num.items()}}))

    def get(self, number):
        """The PR with this number, asked of GitHub when it isn't known yet; None when there is none or gh fails."""
        if not number or not self.repo:
            return None
        if number not in self.num:
            data, err = gh("pr", "view", str(number), "-R", self.repo, "--json", PR_FIELDS)
            self.num[number] = data if isinstance(data, dict) and not err else None
        return self.num[number]

    def merged_from(self, branch):
        """The merged PR whose head is this branch, or the branch without its `h0/` prefix; None when there is none."""
        p = branch and (self.head.get(branch) or self.head.get(branch.removeprefix("h0/")))
        return p if p and p["state"] == "MERGED" else None


def issue_states(repo, numbers, problems):
    """{issue number: {"state", "closedAt", "stateReason"}} read in one GraphQL call per 100 numbers."""
    nums = sorted({int(str(n).lstrip("#")) for n in numbers if n and str(n).lstrip("#").isdigit()})
    if not repo or "/" not in repo or not nums:
        return {}
    owner, name = repo.split("/", 1)
    out = {}
    for i in range(0, len(nums), 100):
        fields = " ".join(f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ state closedAt stateReason }} "
                          f"... on PullRequest {{ state closedAt }} }}" for n in nums[i:i + 100])
        data, err = gh("api", "graphql", "-f", f'query=query {{ repository(owner: "{owner}", name: "{name}") {{ {fields} }} }}')
        if err:
            problems.append(f"issue states: gh {err}")
            continue
        found = ((data or {}).get("data") or {}).get("repository") if isinstance(data, dict) else None
        out.update({n: found[f"i{n}"] for n in nums[i:i + 100] if (found or {}).get(f"i{n}")})
    return out


def issue_closed(t, issues):
    """The task's issue as GitHub has it when the task has no PR and the issue is closed, else None."""
    n = str(t.get("issue") or "").lstrip("#")
    if t.get("pr") or not n.isdigit():
        return None
    iss = (issues or {}).get(int(n))
    return iss if iss and iss.get("state") == "CLOSED" else None


def when(p):
    """The day a PR merged or closed, as YYYY-MM-DD."""
    return (p.get("mergedAt") or p.get("closedAt") or "")[:10]


def task_state(t, prs, issues=None):
    """(finished, why, pr, steps, ask) for a task."""
    tid = t.get("id")
    if t.get("superseded_by") or t.get("status") in DONE:
        why = f"task {tid} is {'superseded' if t.get('superseded_by') else 'done'}"
        return True, why, None, [f"h0-resources.py release {tid}"], False
    own = (t.get("resources") or {}).get("branch") if t.get("kind", "change") == "change" else None
    pr = prs.get(t.get("pr")) or prs.merged_from(own)
    iss = None if pr else issue_closed(t, issues)
    if iss:
        return (True, f"its issue #{t['issue']} was closed {(iss.get('closedAt') or '')[:10]}".rstrip(), None,
                [f"h0-task.py drop {tid} --why \"issue #{t['issue']} closed on GitHub\"", f"h0-resources.py release {tid}"],
                True)
    if not pr or pr["state"] not in ("MERGED", "CLOSED"):
        return False, "", pr, [], False
    if pr["state"] == "CLOSED":
        return (True, f"its PR #{pr['number']} was closed without merging {when(pr)}", pr,
                [f"h0-resources.py release {tid} --force"], True)
    why = f"its PR #{pr['number']} merged {when(pr)}"
    if (t.get("kind") or "change") == "change":
        return True, why, pr, [f"h0-task.py gh {tid} merged --pr {pr['number']}", f"h0-resources.py release {tid}"], False
    return True, why, pr, [f"h0-resources.py release {tid} --force"], False


def item(kind, name, manifest, why, pr, steps, lines, ask=False, task=None):
    """One cleanup item: what it is, why it's finished, the steps, the PR and what its open lines hold."""
    return {"kind": kind, "name": name, "manifest": manifest, "task": task, "why": why, "steps": steps, "ask": ask,
            "pr": pr["number"] if pr else None, "url": pr.get("url") if pr else None, "open": len(lines), **holds(lines)}


def finished(ctx, repo, problems, prs=None):
    """Everything finished that still holds something, tasks first, then their runs, reviews, own worktrees.
    `prs`: the repo's PRs read already (a PRs), else read here."""
    prs, out, states = prs or PRs(repo, problems), [], {}
    tasks = [(os.path.dirname(p), read_json(p) or {})
             for p in sorted(glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "task.json"), recursive=True))]
    tasks = [(d, t) for d, t in tasks if t.get("id") and not (t.get("ab") or {}).get("of")]
    issues = issue_states(repo, [t.get("issue") for _, t in tasks if not t.get("pr") and not t.get("superseded_by")
                                 and t.get("status") not in DONE], problems)
    for d, t in tasks:
        states[d] = task_state(t, prs, issues)
        done, why, pr, steps, ask = states[d]
        lines = held_lines(ctx, os.path.join(d, "created.txt")) if done else []
        if lines:
            out.append(item("task", t["id"], d, why, pr, steps, lines, ask, t["id"]))
    out += dropped_folders(ctx, tasks, states)
    for manifest in sorted(glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "runs", "*", "created.txt"),
                                     recursive=True)):
        run = os.path.dirname(manifest)
        owner = os.path.dirname(os.path.dirname(run))
        done, why, pr, _, _ = states.get(owner, (False, "", None, [], False))
        lines = held_lines(ctx, manifest) if done else []
        if lines:
            out.append(item("run", f"{os.path.basename(owner)} run {os.path.basename(run)}", run, why, pr,
                            [cleanup_step(run, lines)], lines, task=os.path.basename(owner)))
    busy = busy_reviews(ctx)
    for manifest in sorted(glob.glob(os.path.join(ctx, "reviews", "*", "created.txt"))
                           + glob.glob(os.path.join(ctx, "reviews", "*", "r[0-9]*", "created.txt"))):
        d = os.path.dirname(manifest)
        top = d if os.path.dirname(d) == os.path.join(ctx, "reviews") else os.path.dirname(d)
        m = re.fullmatch(r"(?:pr)?(\d+)(?:-.*)?", os.path.basename(top))
        lines = held_lines(ctx, manifest) if m and int(m.group(1)) not in busy else []
        pr = prs.get(int(m.group(1))) if m and lines else None
        if not pr:
            continue
        why = (f"reviewed PR #{pr['number']} {pr['state'].lower()} {when(pr)}" if pr["state"] in ("MERGED", "CLOSED")
               else f"reviewed PR #{pr['number']} is approved" if pr.get("reviewDecision") == "APPROVED" else None)
        if why:
            out.append(item("review", os.path.relpath(d, os.path.join(ctx, "reviews")), d, why, pr,
                            [cleanup_step(d, lines)], lines))
    out += own_worktrees(ctx, prs, {o.get("worktree") for o in out}, states)
    return out


def busy_reviews(ctx):
    """PR numbers with a review running now: a run-state with no end whose process is alive (the PR's
    folder or one of its rounds), or a review task the queue is running (its lock's process alive).
    A PR's rounds share its worktrees and databases, so none of its review folders is finished."""
    out = set()
    for path in (glob.glob(os.path.join(ctx, "reviews", "*", "run-state.json"))
                 + glob.glob(os.path.join(ctx, "reviews", "*", "r[0-9]*", "run-state.json"))):
        with contextlib.suppress(OSError, ValueError):
            with open(path, encoding="utf-8") as f:
                st = json.load(f)
            top = os.path.dirname(path)
            top = top if os.path.dirname(top) == os.path.join(ctx, "reviews") else os.path.dirname(top)
            m = re.fullmatch(r"(?:pr)?(\d+)(?:-.*)?", os.path.basename(top))
            if m and isinstance(st, dict) and not st.get("ended") and st.get("pid") and h0_tbase.pid_alive(st["pid"]):
                out.add(int(m.group(1)))
    for path in glob.glob(os.path.join(ctx, "tasks", "review-*", "task.json")):
        with contextlib.suppress(OSError, ValueError):
            with open(path, encoding="utf-8") as f:
                t = json.load(f)
            lock = t.get("lock") if isinstance(t.get("lock"), dict) else {}
            if t.get("kind") == "review" and t.get("status") == "running" and str(t.get("pr") or "").isdigit() \
                    and lock.get("pid") and h0_tbase.pid_alive(lock["pid"]):
                out.add(int(t["pr"]))
    return out


def cleanup_step(run, lines):
    """`h0-cleanup.sh <run>`, with `--with-undo` when an undo line is still open (a process of the run's
    still runs, a container): the user sees the step before it runs."""
    undo = any(ln.startswith("undo\t") for ln in lines)
    return f"h0-cleanup.sh {run}" + (" --with-undo" if undo else "")


def dropped_folders(ctx, tasks, states):
    """A work folder whose every task was dropped (or has a closed issue and no PR), nothing built and
    nothing left in any manifest: the folder itself, removed with `h0-cleanup.sh --folder` after the
    user's yes."""
    by_work = {}
    for d, t in tasks:
        wd = d.split(os.sep + "tasks" + os.sep, 1)[0]
        by_work.setdefault(wd, []).append((d, t))
    out = []
    for wd, group in sorted(by_work.items()):
        if any(open_lines(m) for m in glob.glob(os.path.join(wd, "**", "created.txt"), recursive=True)):
            continue
        whys, steps = [], []
        for d, t in group:
            done, why, _, st, _ = states[d]
            if t.get("dropped"):
                whys.append(t["dropped"])
            elif done and why.startswith("its issue"):
                whys.append(why[4:])
                steps.append(st[0])
            else:
                break
        else:
            out.append({"kind": "folder", "name": os.path.basename(wd), "manifest": None, "task": group[0][1]["id"],
                        "why": "; ".join(whys), "ask": True, "steps": steps + [f"h0-cleanup.sh --folder {wd}"],
                        "pr": None, "url": None, "open": 0, "folder": wd, "branches": 0, "other": 0})
    return out


def nothing_lost(main, branch, oid):
    """Whether deleting the branch loses no commit: its tip is in the PR's head commit `oid`, or without
    one, every commit on it is on another branch or a remote."""
    ref = f"refs/heads/{branch}"
    if oid:
        return subprocess.run(["git", "-C", main, "merge-base", "--is-ancestor", ref, oid], capture_output=True,
                              check=False).returncode == 0
    r = subprocess.run(["git", "-C", main, "rev-list", "-n1", ref, "--not", f"--exclude={branch}", "--branches",
                        "--remotes"], capture_output=True, text=True, check=False)
    return not r.returncode and not r.stdout.strip()


def own_worktrees(ctx, prs, listed, states):
    """Worktrees no manifest lists whose branch's PR is merged or closed and whose branch holds nothing
    that PR lacks, each an item the user must name to delete."""
    main = os.path.dirname(os.path.realpath(ctx))
    r = subprocess.run(["git", "-C", main, "worktree", "list", "--porcelain"], capture_output=True, text=True, check=False)
    if r.returncode:
        return []
    known = {os.path.realpath(p) for p in listed if p}
    for path in glob.glob(os.path.join(ctx, "**", "created.txt"), recursive=True):
        try:
            with open(path, encoding="utf-8") as f:
                known |= {os.path.realpath(m.group(1)) for m in (re.match(r"(?:# done \S+ )?worktree\t(.+)", ln.strip())
                                                                for ln in f) if m}
        except OSError:
            continue
    out = []
    for block in r.stdout.strip().split("\n\n"):
        wt = re.search(r"^worktree (.+)$", block, re.M).group(1)
        branch = (re.search(r"^branch refs/heads/(.+)$", block, re.M) or [None, None])[1]
        if os.path.realpath(wt) in known or os.path.realpath(wt) == main or not branch:
            continue
        pr = prs.head.get(branch)
        if pr and pr["state"] in ("MERGED", "CLOSED") and nothing_lost(main, branch, pr.get("headRefOid")):
            out.append({"kind": "worktree", "name": os.path.basename(wt), "manifest": None, "task": None,
                        "why": f"its PR #{pr['number']} {pr['state'].lower()} {when(pr)}", "ask": True,
                        "steps": [f"git worktree remove {wt}", f"git branch -D {branch}"],
                        "pr": pr["number"], "url": pr.get("url"), "open": 0, "worktree": wt, "branches": 1})
    return out


def text(items):
    """The items as plain lines: what each is, why it's finished, what it holds, then its cleanup steps."""
    if not items:
        return "nothing finished holds anything"
    lines = []
    for it in items:
        held = ", ".join(x for x in (it.get("worktree") and "a worktree", it.get("db") and f"database {it['db']}",
                                     it.get("stack") and "a stack",
                                     it.get("branches") and f"{it['branches']} branch(es)",
                                     it.get("other") and f"{it['other']} other item(s)",
                                     it.get("folder") and "its task folder") if x) or "nothing"
        lines.append(f"{it['kind']} {it['name']}: {it['why']}; holds {held}" + (" (ask first)" if it["ask"] else ""))
        lines += [f"  {s}" for s in it["steps"]]
    return "\n".join(lines)


def main(argv=None):
    """Command line entry: prints the finished items (or JSON with --json); what couldn't be checked goes to stderr."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ctx")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ctx = os.path.realpath(a.ctx) if a.ctx else h0_tbase.find_ctx()
    import h0_today
    problems = []
    items = finished(ctx, h0_today.profile_tracker(ctx)[1], problems)
    print(json.dumps({"items": items, "problems": problems}, indent=1) if a.json else text(items))
    for p in problems:
        print(f"could not check: {p}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
