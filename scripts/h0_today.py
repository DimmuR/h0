"""What the user has to deal with today, across their h0 projects.

    python3 -I h0-today.py [--json | --page [--open] | --week [YYYY-MM-DD] [--json | --page [--open]]] [--all] [--config <h0>/_h0_context/machine/today.yaml] [--no-mark]

Run inside a project (a folder with `_h0_context`, or one of its worktrees) it covers that project
only: its tasks and notes, and only the PRs of its repo. Anywhere else, or with --all, every project.

Gathers; writes only its own state file and, on a full run first, h0 task states brought up to date
with GitHub (h0_sync: PRs the user opened for built tasks, reviews they posted):
- PRs where the user's review is requested (GitHub, `gh`), with age and which review of theirs it
  is (drafts left out: not ready for review) (asked again after a review of theirs is round 2, and so on);
- the user's own open PRs: where each stands (draft, in review, changes, approved), which round of
  review it is and since when, from its timeline; CI, mergeable, and comments since the last `today`;
- the reviews the user posted and their own PRs merged or closed since yesterday, so a row that
  left the day page can say what happened to it;
- per project (every `_h0_context` under the roots): tasks blocked on a question, tasks waiting
  for the user, pending approvals, the last queue run, "for later" notes due today or overdue,
  and how many undated notes there are;
- the user's own priorities text from the config, for the hub to rank by.
A missing piece (no `gh`, logged out, a project without a tracker) is one line under
`could not check`, never a failure.

Config (optional, YAML): roots (folders whose */_h0_context are projects; default
~/workspace), exclude (project names), repos (extra GitHub repos to watch), undated
("count" or "list"), priorities (free text: what matters most to the user).
State: ~/.local/state/h0/today.json (when each PR was last looked at), updated unless --no-mark.
--page merges the same into the day's file (<ctx>/today/<date>.json; ~/.local/share/h0/today/ for
every project) and writes the page that shows it (index.html, h0_today_page), and this week's log
next to it; prints the page's path; --open also opens it in the browser.
--week [YYYY-MM-DD]: what the user did in that week (this one by default), one line per PR (h0_week);
with --page its page (week-<monday>.html, linked from the day page).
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
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_machine
import h0_mailbox
import h0_prfeedback
import h0_qbase
import h0_qquestions
import h0_qview
import h0_roadmap_map
import h0_tbase
import h0_tlife
import h0_workflow

CONFIG = os.path.join(h0_machine.config_dir(), "today.yaml")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "h0", "today.json")
ACTIVE = ("ready", "queued", "running", "waiting:user")
STEP_GROUPS = ("test", "send", "pr-ready", "merge-ready", "pr-open", "replies", "your-ok")
REVIEW_PARTS = {"facts": "facts (tests on head and base)", "disbelieve": "blind review", "project-review": "project review",
                "dupes": "duplicate sweep", "worries": "worries check", "worries-2": "worries check",
                "disbelieve-ui": "UI pass", "media": "UI pass", "proof": "proof",
                "prompts": "starting reviewers"}
REVIEW_BOOKKEEPING = {"created.txt", "cap.log", "ids.json", "run-state.json"}
STALE_S = 30 * 60
QUEUE_ROW = ("id", "ref", "title", "pr", "state", "stage", "next", "why", "since", "again")
MY_REVIEWS = """query($q: String!, $me: String!) { search(query: $q, type: ISSUE, first: 50) { nodes {
  ... on PullRequest { number state repository { nameWithOwner }
    reviews(last: 1, author: $me, states: [APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED]) {
      nodes { submittedAt state } } } } } }"""
SEVERITY = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def load_config(path):
    """The today config (YAML), {} when missing, unreadable or yaml isn't installed."""
    try:
        import yaml
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except (OSError, ImportError):
        return {}


def read_json(path, default):
    """The JSON in path, or default when the file is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def pmap(fn, items, workers=8):
    """fn over items, at most `workers` at once, results in the items' order: GitHub calls wait on
    the network, so a day run makes them side by side."""
    items = list(items)
    if len(items) < 2:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(min(workers, len(items))) as ex:
        return list(ex.map(fn, items))


def gh(*args):
    """(parsed JSON, None) of a gh call, or (None, why) when gh fails or prints no JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], capture_output=True, text=True, timeout=60, check=False)
    except FileNotFoundError:
        return None, "is not installed"
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if r.returncode != 0:
        return None, ((r.stderr or r.stdout).strip().splitlines() or ["failed"])[-1]
    try:
        return json.loads(r.stdout or "null"), None
    except ValueError:
        return None, "gh returned no JSON"


def profile_tracker(ctx):
    """(tracker kind, repo) from the profile's `tracker:` block; None for what it doesn't name."""
    try:
        with open(os.path.join(ctx, "project", "profile.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None, None
    m = re.search(r"^tracker:\s*\n((?:[ \t]+.*\n)+)", text, re.M)
    if not m:
        return None, None
    kind = re.search(r"^\s+kind:\s*(\S+)", m.group(1), re.M)
    repo = re.search(r"^\s+repo:\s*\"?([^\s\"#]*)", m.group(1), re.M)
    return (kind.group(1) if kind else None), (repo.group(1) if repo and repo.group(1) else None)


def projects(cfg):
    """Every h0 project under the config's roots (default ~/workspace) not excluded: name, ctx, tracker, repo."""
    roots = cfg.get("roots") or ["~/workspace"]
    exclude = set(cfg.get("exclude") or [])
    out = []
    for root in roots:
        for ctx in sorted(glob.glob(os.path.join(os.path.expanduser(root), "*", "_h0_context"))):
            name = os.path.basename(os.path.dirname(ctx))
            if name in exclude or not os.path.isdir(os.path.join(ctx, "project")):
                continue
            kind, repo = profile_tracker(ctx)
            out.append({"name": name, "ctx": ctx, "tracker": kind, "repo": repo})
    return out


def _read(path):
    """The file's text, '' when it can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def handover_summary(text):
    """(the readiness line, how many steps are left before review) from a handover.md."""
    m = re.search(r"^## What's left before review\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    steps = len(re.findall(r"^\d+\. ", m.group(1), re.M)) if m else 0
    head = text.split("\n## ", 1)[0]
    ready = next((ln.strip() for ln in head.splitlines()[1:] if re.match(r"\s*(Ready|Not ready|Almost)", ln)), "")
    return ready, steps


def task_docs(d):
    """The task's documents that exist, in reading order: [{name, path, kind, words, group}] (h0_files' list),
    plus its newest review report, so a program shows them without knowing h0's file names."""
    import h0_files
    out = [{"name": name, "path": os.path.join(d, rel), "kind": kind, "words": words, "group": group}
           for rel, name, words, group, kind in h0_files.FILES if os.path.isfile(os.path.join(d, rel))]
    rounds = sorted(glob.glob(os.path.join(d, "self-check", "r*", "report.md")),
                    key=lambda p: int(re.sub(r"\D", "", os.path.basename(os.path.dirname(p))) or 0))
    if rounds:
        info = h0_files.describe(os.path.relpath(rounds[-1], d))
        out.append({"name": info["name"], "path": rounds[-1], "kind": "review", "words": info["words"],
                    "group": "checks"})
    return out


def task_group(t, prs=True, skip_test=False):
    """Where the task stands for the user. After the handover: "test" (try it; also after bugs were found, until
    it's tested again on a newer head; a workflow with steps.test.skip goes on unless bugs were found), then
    "pr-ready" (make the PR) or, in a project without pull requests, "merge-ready"."""
    st, stage = t.get("status") or "", t.get("stage")
    if st.startswith("blocked:"):
        return "blocked"
    if st == "waiting:user":
        if stage == "handover":
            tried = t.get("tested") or {}
            head = (t.get("resources") or {}).get("head_sha")
            if tried.get("result") == "bugs" or not skip_test and (
                    tried.get("result") != "works" or (tried.get("head") and head and tried["head"] != head)):
                return "test"
            return "pr-ready" if prs else "merge-ready"
        if stage == "replies":
            return "replies"
        return "your-ok"
    if st == "running":
        return "running"
    return "queued"


def _epoch(iso):
    """Seconds since the epoch of an ISO time, or None when it can't be read."""
    with contextlib.suppress(TypeError, ValueError):
        return datetime.datetime.fromisoformat(iso).timestamp()
    return None


def _last_change(d, skip=()):
    """Newest modification time of the task's own files (its runs included unless skipped), or None."""
    newest = None
    for root, dirs, files in os.walk(d):
        if root == d:
            dirs[:] = [x for x in dirs if x not in skip]
        for f in files:
            if root == d and (f.startswith("task.json") or f.startswith(".")):
                continue
            try:
                m = os.path.getmtime(os.path.join(root, f))
            except OSError:
                continue
            newest = m if newest is None or m > newest else newest
    return newest


def _run_state(d):
    """The newest run-state.json of a review folder (its own or a round's), or None."""
    states = [read_json(p, None) for p in [os.path.join(d, "run-state.json"),
                                            *glob.glob(os.path.join(d, "r[0-9]*", "run-state.json"))]]
    states = [s for s in states if isinstance(s, dict) and s.get("started")]
    return max(states, key=lambda s: s["started"], default=None)


def review_states(ctx, now=None):
    """{PR number: state} of the reviews h0 ran or runs on other people's PRs (<ctx>/reviews/pr<N>/):
    `running` while its files changed in the last 15 minutes (with the newest part), else `done` with
    the newest report's verdict (round folders r<N>/ have their own), head and time; cleanup and
    cap bookkeeping is not activity; `queued` while its review task (h0-queue add --review) waits
    for the queue, `running` ("starting") from the moment the queue starts it (status running, its
    lock's process alive) until the review folder has its own activity. Nothing for a PR with
    neither."""
    now = now or time.time()
    out = {}
    for d in glob.glob(os.path.join(ctx, "reviews", "*")):
        reports = [os.path.join(d, "report.md"), *glob.glob(os.path.join(d, "r[0-9]*", "report.md"))]
        report = max((r for r in reports if os.path.isfile(r)), key=os.path.getmtime, default=reports[0])
        m = re.fullmatch(r"(?:pr)?(\d+)(?:-.*)?", os.path.basename(d))
        if not m or not os.path.isdir(d):
            continue
        newest, part = None, None
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f in REVIEW_BOOKKEEPING or f.endswith(".lock"):
                    continue
                with contextlib.suppress(OSError):
                    t = os.path.getmtime(os.path.join(root, f))
                    if newest is None or t > newest:
                        rel = os.path.relpath(root, d)
                        newest, part = t, rel.split(os.sep) if rel != "." else []
        if newest is None:
            continue
        st = {"dir": d, "at": time.strftime("%H:%M", time.localtime(newest))}
        finished = os.path.isfile(report) and os.path.getmtime(report) >= newest - 120
        rs = _run_state(d)
        if rs and not rs.get("ended") and rs.get("pid") and not h0_tbase.pid_alive(rs["pid"]):
            st.update(state="stopped", part=(part[-1] if part else ""))
        elif rs and not rs.get("ended") and rs.get("pid") and not finished:
            st.update(state="running", part=REVIEW_PARTS.get(part[-1], part[-1]) if part else "")
        elif now - newest < 15 * 60 and not finished:
            name = lambda x: REVIEW_PARTS.get(x, x)  # noqa: E731
            rnd = re.fullmatch(r"r(\d+)", part[0]) if part else None
            st.update(state="running", part=(f"round {rnd.group(1)}" + (f": {name(part[1])}" if len(part) > 1 else ""))
                      if rnd else name(part[0]) if part else "")
        elif os.path.isfile(report):
            first = _read(report).split("\n", 1)[0]
            verdict = re.match(r'# Review of PR #\d+(?: \([^)]*\)| "[^"]*")?: (.+?)(?:\. | — |, |$)', first)
            head = re.search(r"Head ([0-9a-f]{7,40})", _read(report))
            st.update(state="done", verdict=verdict.group(1).strip() if verdict else "", lean=lean(_read(report)),
                      report=report,
                      head=head.group(1) if head else None, mtime=os.path.getmtime(report),
                      at=time.strftime("%H:%M", time.localtime(os.path.getmtime(report))))
        else:
            continue
        n = int(m.group(1))
        if n not in out or st["state"] == "running" or out[n]["state"] != "running":
            out[n] = st
    for path in glob.glob(os.path.join(ctx, "tasks", "review-*", "task.json")):
        with contextlib.suppress(OSError, ValueError):
            t = json.loads(_read(path))
            if t.get("kind") != "review" or not t.get("pr") or (out.get(t["pr"]) or {}).get("state") == "running":
                continue
            lock = t.get("lock") if isinstance(t.get("lock"), dict) else {}
            if t.get("status") in ("ready", "needs-triage"):
                out[t["pr"]] = {"dir": os.path.dirname(path), "state": "queued"}
            elif t.get("status") == "running" and lock.get("pid") and h0_tbase.pid_alive(lock["pid"]):
                since = str(lock.get("since") or "")
                out[t["pr"]] = {"dir": os.path.dirname(path), "state": "running", "part": "starting",
                                "at": since[11:16] if len(since) >= 16 else time.strftime("%H:%M")}
    return out


def retro_due(ctx):
    """Why a retro is due (h0_retro's rule: 3 finished tasks, or 7 days with one), or None."""
    try:
        import h0_retro
        line = h0_retro.due(ctx)
    except Exception:  # noqa: BLE001 - the day page never fails on it
        return None
    m = re.search(r"learn from (.+?);", line or "")
    return m.group(1) if m else (line or None)


def task_states(ctx, repo=None):
    """(blocked, waiting for the user, every active task with its group and details)."""
    blocked, yours, tasks = [], [], []
    prs, skip_test = h0_tbase.uses_prs(ctx), h0_workflow.step(ctx, "test")["skip"]
    for path in glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "task.json"), recursive=True):
        t = read_json(path, None)
        if not t or (t.get("ab") or {}).get("of") or t.get("superseded_by"):
            continue
        st = t.get("status", "")
        if not (st in ACTIVE or st.startswith("blocked:")):
            continue
        d = os.path.dirname(path)
        row = {"id": t.get("id"), "title": t.get("title"), "stage": t.get("stage"), "status": st, "pr": t.get("pr"),
               "kind": t.get("kind"), "issue": t.get("issue"), "work": t.get("work"), "group": task_group(t, prs, skip_test),
               "tested": t.get("tested"), "branch": (t.get("resources") or {}).get("branch"),
               "updated": t.get("updated"), "head_sha": (t.get("resources") or {}).get("head_sha"),
               "change": os.path.basename(os.path.dirname(os.path.dirname(d)))
               if t.get("kind") in ("feedback", "restack") else t.get("id")}
        if repo and t.get("issue"):
            row["issue_url"] = f"https://github.com/{repo}/issues/{t['issue']}"
        if repo and t.get("pr"):
            row["pr_url"] = f"https://github.com/{repo}/pull/{t['pr']}"
        report = os.path.join(d, "report.html")
        if os.path.exists(report):
            row["report"] = "file://" + report
        row["docs"] = task_docs(d)
        heading = re.match(r"# (.+)", _read(os.path.join(d, "task.md")))
        if heading and " " in heading.group(1).strip() and heading.group(1).strip() != row["title"]:
            row["summary"] = heading.group(1).strip()
        try:
            row["next"] = h0_tlife.next_stage(d, t)
        except Exception:
            row["next"] = None
        if t.get("source"):
            err = read_json(os.path.join(d, "input", "error.json"), {}) or {}
            row["source"] = {"name": t["source"].split(":", 1)[0], "id": err.get("short_id") or t["source"],
                             "type": err.get("type"), "project": err.get("project"), "where": err.get("where"),
                             "url": err.get("url"), "events": err.get("events"),
                             "last_seen": (err.get("last_seen") or "")[:10]}
        qs = h0_tbase.open_questions(_read(os.path.join(d, "questions.md")))
        row["questions"] = qs
        try:
            row["question_list"] = h0_qquestions.question_details(d)
        except Exception:
            row["question_list"] = []
        if row["group"] == "blocked" and not qs:
            row["block"] = (t.get("block") or {}).get("reason") if isinstance(t.get("block"), dict) else t.get("block")
            last = (t.get("history") or [{}])[-1]
            if st == "blocked:failed" and last.get("outcome") == "failed":
                notes = last.get("notes") or ""
                why = notes.rsplit("done check: ", 1)[1] if "done check: " in notes else notes
                if notes.startswith("no readable result.json: [Errno 2]"):
                    why = h0_tlife.NO_RESULT
                row["failed"] = {"stage": last.get("stage"), "why": why[:220]}
        last = (t.get("history") or [None])[-1] or {}
        row["last"] = {k: last.get(k) for k in ("stage", "outcome", "notes", "end")} if last else None
        active = _last_change(d, skip=("runs",) if st == "blocked:failed" else ())
        if active and time.time() - active < 15 * 60:
            row["active_at"] = time.strftime("%H:%M", time.localtime(active))
        lock = t.get("lock") or {}
        if st == "running" and lock:
            row["lock_stage"] = lock.get("stage")
            alive = h0_tlife.lock_alive(lock)
            since = _epoch(lock.get("since"))
            active = active or since
            quiet = bool(active) and time.time() - active > STALE_S
            at = time.strftime("%H:%M", time.localtime(active)) if active else None
            if alive is False or (alive is None and quiet):
                res = read_json(os.path.join(d, "runs", lock.get("run") or "", "result.json"), None)
                row["stopped"] = {"how": "gone" if alive is False else "quiet", "at": at, "mode": lock.get("mode"),
                                  "result": (res or {}).get("outcome") if isinstance(res, dict) else None}
            elif alive and quiet:
                row["quiet"] = {"at": at, "mode": lock.get("mode")}
        if row["group"] in ("test", "pr-ready", "replies") and os.path.isfile(os.path.join(d, "post", "post.json")):
            import h0_post
            with contextlib.suppress(Exception):
                if h0_post.state_of(ctx, d, t) == "ready":
                    row["group"] = "send"
        if row["group"] in ("test", "pr-ready", "merge-ready", "send"):
            row["ready"], row["steps"] = handover_summary(_read(os.path.join(d, "handover.md")))
        tasks.append(row)
        if st.startswith("blocked:"):
            blocked.append(row)
        elif st == "waiting:user":
            yours.append(row)
    return blocked, yours, tasks


def queued_ids(ctx):
    """Ids of the tasks in the project's queue backlog; empty when it can't be read."""
    try:
        return {r["id"] for r in h0_qbase.load_backlog(ctx)["tasks"]}
    except (OSError, ValueError, KeyError):
        return set()


def lean(report):
    """What the review recommends, from its title or a Verdict line near the top: `approve`, `changes`,
    else None."""
    lines = report.splitlines()[:40]
    after = {i + 1 for i, ln in enumerate(lines) if ln.strip().lower() == "## verdict"}
    head = "\n".join(ln for i, ln in enumerate(lines) if i == 0 or i in after or "verdict" in ln.lower()).lower()
    m = re.search(r"request(?:s|ed|ing)? changes|changes requested|\bapprov(?:e|es|ed|al)\b", head)
    if not m:
        return None
    return "approve" if m.group(0).startswith("approv") else "changes"


def queue_panel(ctx, problems=None):
    """The project's queue as it stands now, for the page's queue column: whether the queue serves it (how many
    at once) and the reviews and work still to run, in the order they start."""
    if not os.path.isdir(os.path.join(ctx, "queue")):
        return None
    try:
        st = h0_qview.queue_state(ctx)
    except (OSError, ValueError, KeyError, h0_qbase.Refused) as e:
        if problems is not None:
            problems.append(f"{ctx}: queue not readable: {e}")
        return None
    run = st.get("run")
    out = {"run": {"until": run.get("until"), "limits": run.get("limits")} if run else None, "idle": st.get("idle")}
    for key in ("review", "work", "errand"):
        out[key] = [{k: r.get(k) for k in QUEUE_ROW} for r in st.get(key) or [] if r.get("state") != "finished"]
    return out


def last_run(ctx):
    """The newest queue run's SUMMARY.md and when it was written, or None."""
    runs = sorted(glob.glob(os.path.join(ctx, "queue", "runs", "*", "SUMMARY.md")), key=os.path.getmtime)
    if not runs:
        return None
    p = runs[-1]
    return {"path": p, "when": datetime.datetime.fromtimestamp(os.path.getmtime(p)).isoformat(timespec="minutes")}


def closed_today(ctx, name, today):
    """{row key: {"how": done|dropped, "why", "at"}} for mailbox entries closed today and tasks done or
    dropped today (with the row's new `word`), so the day page can say what really happened to a row
    that left (a note dropped or moved is not "done", a dropped task was never built)."""
    out = {}
    for box, kinds in (("backlog", ("note", "lead", "h0fix")), ("project", ("approval",))):
        try:
            recs = h0_mailbox.records(h0_mailbox.mailbox_path(ctx, box))
        except Exception:
            continue
        for r in recs:
            if r.get("type") != "mark" or not (r.get("at") or "").startswith(today) or r.get("mark") == "carried":
                continue
            info = {"how": "done" if r["mark"] == "used" else "dropped", "why": r.get("why") or "",
                    "at": (r.get("at") or "")[:16]}
            for kind in kinds:
                out[f"{kind}:{name}:{r['entry']}"] = info
    for path in glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "task.json"), recursive=True):
        t = read_json(path, None) or {}
        last = (t.get("history") or [{}])[-1]
        if t.get("status") != "done" or not (last.get("end") or "").startswith(today):
            continue
        why = t.get("dropped") or (f"superseded by {t['superseded_by']}" if t.get("superseded_by") else "")
        word = "dropped" if why else "merged" if last.get("stage") == "merged" else "done"
        out[f"task:{name}:{t.get('id')}"] = {"how": "dropped" if why else "done",
                                             "why": why or ("PR merged" if word == "merged" else ""),
                                             "at": last["end"][:16], "word": word}
    return out


def notes(ctx, today, undated_mode):
    """The backlog's notes for the page: (due by today, how many undated, the undated ones in list mode,
    leads and h0 fixes with counts and lists, plus the notes due within a week and the undated ones)."""
    try:
        entries = h0_mailbox.read_mailbox(ctx, "backlog")
    except Exception:
        return [], 0, [], {"lead": 0, "h0": 0, "upcoming": [], "lists": {"lead": [], "h0": []}}
    due, undated, upcoming, types = [], [], [], {"lead": 0, "h0": 0, "lists": {"lead": [], "h0": []}}
    soon = (datetime.date.fromisoformat(today) + datetime.timedelta(days=7)).isoformat()
    for e in entries:
        ent = e["entry"]
        if e.get("note_type") in ("lead", "h0"):
            types[e["note_type"]] += 1
            src = (e.get("from") or {}).get("task") or ""
            m = re.match(r"(\d{3,6})-", src)
            refs = re.findall(r"#(\d{3,6})\b", f"{ent.get('title') or ''} {ent.get('body') or ''}")
            types["lists"][e["note_type"]].append({"id": e["id"], "title": ent.get("title"),
                                                   "why": first_sentence(ent.get("body")),
                                                   "level": e.get("level"), "rating": e.get("rating"),
                                                   "found_in": int(m.group(1)) if m else None, "from_task": src or None,
                                                   "refs": sorted({int(r) for r in refs})[:3]})
            continue
        d = ent.get("due")
        row = {"id": e["id"], "title": ent.get("title"), "due": d, "work": ent.get("work"), "by": ent.get("by")}
        if d and d <= today:
            due.append(row)
        elif d and d <= soon:
            upcoming.append(row)
        elif not d:
            undated.append(row)
    due.sort(key=lambda r: r["due"])
    upcoming.sort(key=lambda r: r["due"])
    types["upcoming"] = upcoming
    types["undated"] = undated
    return due, len(undated), (undated if undated_mode == "list" else []), types


def first_sentence(text, limit=180):
    """The text's first sentence, whitespace squeezed, cut at a word with … past limit characters."""
    text = re.sub(r"\s+", " ", text or "").strip()
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    out = m.group(1) if m else text
    return out if len(out) <= limit else out[:limit - 1].rsplit(" ", 1)[0] + "…"


def approvals(ctx):
    """Pending lessons and profile fixes: one row each, what it is and why it's proposed."""
    try:
        entries = h0_mailbox.read_mailbox(ctx, "project")
    except Exception:
        return []
    return [{"id": e["id"], "kind": e["entry"].get("kind"), "title": e["entry"].get("title") or e["id"],
             "why": first_sentence(e["entry"].get("body")), "task": (e.get("from") or {}).get("task"),
             "also": e.get("also") or 0} for e in entries]


def review_requests(repos, problems):
    """Open, non-draft PRs where the user's review is requested, oldest first, each marked if its repo is watched;
    None when the search fails."""
    data, err = gh("search", "prs", "--review-requested=@me", "--state=open", "--limit", "50",
                   "--json", "number,title,repository,createdAt,url,author,isDraft")
    if err:
        problems.append(f"PRs waiting for your review: gh {err}")
        return None
    out = []
    for p in data or []:
        if p.get("isDraft"):  # not ready for review yet: it shows once marked ready
            continue
        repo = p["repository"]["nameWithOwner"]
        out.append({"repo": repo, "number": p["number"], "title": p["title"], "url": p["url"],
                    "author": p["author"]["login"], "created": p["createdAt"], "watched": repo in repos})
    out.sort(key=lambda r: r["created"])
    return out


def my_login():
    """The user's GitHub login, or None when gh can't tell."""
    data, _ = gh("api", "user")
    return data.get("login") if isinstance(data, dict) else None


def review_round(events, me):
    """Which review of the user's a pending request is, from the PR's timeline: a request that comes
    after a review of theirs starts the next round. With the time of the review that closed the round
    before, when they were asked again, and what the author pushed since that review."""
    me = (me or "").lower()
    rnd, mine, prev, asked = 1, None, None, None
    for i, e in enumerate(events):
        ev = e.get("event")
        if ev == "reviewed" and ((e.get("user") or {}).get("login") or "").lower() == me and e.get("state") != "pending":
            mine = (e.get("submitted_at"), i)
        elif ev == "review_requested" and mine and (
                ((e.get("requested_reviewer") or {}).get("login") or "").lower() == me or e.get("requested_team")):
            rnd, prev, asked, mine = rnd + 1, mine, e.get("created_at"), None
    since = events[prev[1] + 1:] if prev else []
    return {"round": rnd, "reviewed_at": prev[0] if prev else None, "asked_at": asked,
            "new_commits": sum(e.get("event") == "committed" for e in since),
            "force_pushed": any(e.get("event") == "head_ref_force_pushed" for e in since)}


def review_rounds(requests, me, problems):
    """Adds `round` (and what goes with it) to each review request; a request it can't read stays round 1."""
    def timeline(r):
        return gh("api", f"repos/{r['repo']}/issues/{r['number']}/timeline?per_page=100", "--paginate")

    for r, (data, err) in zip(requests, pmap(timeline, requests), strict=True):
        if err:
            problems.append(f"review round of {r['repo']}#{r['number']}: gh {err}")
        events = [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []
        r.update(review_round(events, me))


def my_reviews(me, today, problems):
    """{"owner/repo#N": {"at", "state", "pr"} of the review the user last posted there (pr: the PR's own
    state, OPEN, MERGED or CLOSED)} for PRs touched since
    yesterday, or None when it can't be read: how the day page tells a review posted (and its verdict)
    from a request that just left."""
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=1)).isoformat()
    data, err = gh("api", "graphql", "-f", f"query={MY_REVIEWS}", "-f", f"q=is:pr reviewed-by:{me} updated:>={since}",
                   "-f", f"me={me}")
    nodes = ((data.get("data") or {}).get("search") or {}).get("nodes") if isinstance(data, dict) else None
    if err or nodes is None:
        problems.append(f"reviews you posted: gh {err or 'returned no search result'}")
        return None
    out = {}
    for n in nodes:
        last = ((n.get("reviews") or {}).get("nodes") or [{}])[-1]
        if last.get("submittedAt") and n.get("repository"):
            out[f"{n['repository']['nameWithOwner']}#{n['number']}"] = {"at": last["submittedAt"],
                                                                         "state": last.get("state") or "",
                                                                         "pr": n.get("state") or ""}
    return out


def my_closed(today, problems):
    """{"owner/repo#N": "merged" | "closed"} for the user's PRs that left since yesterday, or None when
    it can't be read."""
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=1)).isoformat()
    data, err = gh("search", "prs", "--author=@me", "--state=closed", "--updated", f">={since}", "--limit", "50",
                   "--json", "number,repository,state")
    if err or not isinstance(data, list):
        problems.append(f"your PRs merged or closed: gh {err or 'returned no list'}")
        return None
    return {f"{p['repository']['nameWithOwner']}#{p['number']}": p.get("state") or "closed" for p in data}


def _bot(user):
    """True for a GitHub bot account."""
    return (user or {}).get("type") == "Bot" or ((user or {}).get("login") or "").endswith("[bot]")


def author_flow(events, me, decision="", pending=(), draft=False, created=None):
    """Where one of the user's own PRs stands, from its timeline (bots and the user's own replies
    don't count): `draft`; `changes` while a person's newest review is not an approval and the user
    hasn't asked them (or a team) to review again; `approved`; else `in review`. With the round (a
    request to someone who already reviewed starts the next one), since when it stands there, who it
    waits for or who reviewed, and how many pushes came after the newest review."""
    me = (me or "").lower()
    rnd, reviewed, open_, ok, asked, drafted, ready, pushed = 1, set(), {}, {}, None, None, None, 0
    for e in events:
        ev = e.get("event")
        if ev == "reviewed":
            who, state = (e.get("user") or {}).get("login") or "", (e.get("state") or "").lower()
            if not who or who.lower() == me or _bot(e.get("user")) or state in ("pending", "dismissed"):
                continue
            reviewed.add(who)
            gone, here = (open_, ok) if state == "approved" else (ok, open_)
            gone.pop(who, None)
            here[who] = e.get("submitted_at")
            pushed = 0
        elif ev == "review_requested":
            who = (e.get("requested_reviewer") or {}).get("login")
            if (who in reviewed) if who else bool(e.get("requested_team") and reviewed):
                rnd, reviewed = rnd + 1, set()
            for d in (open_, ok):
                if who:
                    d.pop(who, None)
                else:
                    d.clear()
            asked = e.get("created_at")
        elif ev in ("committed", "head_ref_force_pushed"):
            pushed += 1
        elif ev == "convert_to_draft":
            drafted = e.get("created_at")
        elif ev == "ready_for_review":
            ready = e.get("created_at")
    if draft:
        state, since, who = "draft", drafted or created, []
    elif open_:
        state, since, who = "changes", min(open_.values()), sorted(open_)
    elif ok and (decision == "APPROVED" or (not decision and not pending)):
        state, since, who = "approved", max(ok.values()), sorted(ok)
    else:
        state, since, who = "in review", max(filter(None, (asked, ready, created)), default=None), list(pending)
    return {"state": state, "round": rnd, "since": since, "who": who, "pushed": pushed if state == "changes" else 0}


def asks_of(events, inline, me, bots=()):
    """What still needs addressing on one of the user's PRs (the rule of h0_prfeedback, from the REST timeline):
    someone else's comment, inline comment or review (changes asked, or one that says something) newer than
    the user's last comment, review or any pushed commit, whatever the review's state. A bot counts only when
    the project's workflow trusts it and its comment matches the bot's `counts_when`; a pushed commit is
    the answer to it. [{"who", "bot", "at"}], bots by their workflow name."""
    me = (me or "").lower()

    def at(e):
        """When the event happened: submitted, created or commit date; '' when none."""
        return e.get("submitted_at") or e.get("created_at") or (e.get("committer") or {}).get("date") or ""

    def user(e):
        """Who made the event."""
        return e.get("user") or e.get("actor") or {}

    talk = [e for e in events if e.get("event") in ("commented", "reviewed")] + [dict(c, event="line-commented") for c in inline]
    mine = [at(e) for e in events if e.get("event") == "committed"]
    mine += [at(e) for e in talk if (user(e).get("login") or "").lower() == me]
    last = max(filter(None, mine), default="")
    out = []
    for e in talk:
        login, when = user(e).get("login") or "", at(e)
        if not login or login.lower() == me or when <= last:
            continue
        if e["event"] == "reviewed" and (e.get("state") or "").lower() != "changes_requested" \
                and not (e.get("body") or "").strip():
            continue
        if user(e).get("type") == "Bot" or login.endswith("[bot]"):
            bot = h0_workflow.bot_of(bots, login)
            if bot and h0_workflow.asks(bot, e.get("body")):
                out.append({"who": bot["name"], "bot": True, "at": when})
        else:
            out.append({"who": login, "bot": False, "at": when})
    return out


def unread_asks(prs, projs):
    """Leaves out of each PR's asks those a finished feedback round of its project already read
    (h0_prfeedback.unread): an approval whose round found nothing to answer leaves the PR approved, nothing to address."""
    ctxs = {p["repo"]: p["ctx"] for p in projs if p.get("repo") and p.get("ctx")}
    for pr in prs:
        if pr.get("asks") and pr.get("repo") in ctxs:
            pr["asks"] = h0_prfeedback.unread(pr["asks"], h0_tbase.round_read(ctxs[pr["repo"]], pr["number"]))


def my_prs(repos, seen, problems, me=None, bots=None):
    """The user's open PRs in the watched repos (all when none are given), each read in full by my_pr;
    None when the search fails."""
    data, err = gh("search", "prs", "--author=@me", "--state=open", "--limit", "50",
                   "--json", "number,title,repository,url,isDraft,updatedAt,createdAt")
    if err:
        problems.append(f"your open PRs: gh {err}")
        return None
    mine = [p for p in data or [] if not repos or p["repository"]["nameWithOwner"] in repos]
    return pmap(lambda p: my_pr(p, seen, problems, me, (bots or {}).get(p["repository"]["nameWithOwner"], ())), mine)


def my_pr(p, seen, problems, me, bots=()):
    """Where one of the user's PRs stands: review decision, CI, mergeable, new comments since last looked at,
    its review flow and what still needs addressing; only an error field when the PR can't be read."""
    repo = p["repository"]["nameWithOwner"]
    key = f"{repo}#{p['number']}"
    (view, verr), (inline, _), (events, terr) = pmap(lambda args: gh(*args), [
        ("pr", "view", str(p["number"]), "-R", repo, "--json",
         "reviewDecision,mergeable,statusCheckRollup,comments,updatedAt,headRefName,headRefOid,reviewRequests"),
        ("api", f"repos/{repo}/pulls/{p['number']}/comments", "--paginate"),
        ("api", f"repos/{repo}/issues/{p['number']}/timeline?per_page=100", "--paginate")])
    row = {"repo": repo, "number": p["number"], "title": p["title"], "url": p["url"], "draft": p["isDraft"]}
    if verr:
        row["error"] = str(verr)
        return row
    checks = view.get("statusCheckRollup") or []
    bad = [c.get("name") for c in checks if (c.get("conclusion") or "").upper() in ("FAILURE", "TIMED_OUT", "CANCELLED")]
    running = [c.get("name") for c in checks if (c.get("status") or "").upper() in ("IN_PROGRESS", "QUEUED", "PENDING")]
    since = seen.get(key)
    talk = [c.get("createdAt") for c in view.get("comments") or []]
    talk += [c.get("created_at") for c in inline or []]
    row.update({
        "branch": view.get("headRefName"), "head": view.get("headRefOid"),
        "review": view.get("reviewDecision") or "NONE",
        "mergeable": view.get("mergeable"),
        "ci_failed": bad, "ci_running": len(running),
        "new_comments": sum(1 for t in talk if t and (not since or t > since)),
        "first_look": since is None,
    })
    if terr:
        problems.append(f"review state of {key}: gh {terr}")
    flow = author_flow([e for e in events if isinstance(e, dict)] if isinstance(events, list) else [], me,
                       view.get("reviewDecision") or "",
                       [q.get("login") or q.get("slug") or q.get("name") for q in view.get("reviewRequests") or []],
                       p["isDraft"], p.get("createdAt"))
    if terr and row["review"] == "CHANGES_REQUESTED" and flow["state"] == "in review":
        flow["state"] = "changes"
    row.update(flow)
    row["asks"] = asks_of([e for e in events if isinstance(e, dict)] if isinstance(events, list) else [],
                          [c for c in inline or [] if isinstance(c, dict)], me, bots)
    return row


def cleanup(ctx, repo, problems, prs=None):
    """What finished work still holds on disk (h0_finished, the rule /h0-cleanup uses), each with the
    command that cleans it: `/h0-cleanup finished` for what h0 made, the git commands for a worktree
    of the user's own. `name` is h0_finished's own (unique: a review's rounds share one worktree, so
    its folder name would repeat; the desk cleans an item by it), `title` how the day page says it."""
    import h0_finished
    out = []
    for it in h0_finished.finished(ctx, repo, problems, prs):
        out.append({"name": it["name"], "title": _clean_title(it), "why": it["why"],
                    "kind": it["kind"],
                    "holds": _held(it), "pr": it.get("pr"), "url": it.get("url"), "db": it.get("db"),
                    "ctx": ctx, "manifest": it.get("manifest"),
                    "path": it.get("folder") or (it.get("worktree") if not it.get("manifest") else None),
                    "how": f"/h0-cleanup {it['task']}" if it.get("task") and it["ask"]
                    else "/h0-cleanup finished" if it.get("manifest") else " && ".join(it["steps"])})
    return out


def _clean_title(it):
    """A review's folder (pr3921, pr3921/r2) as "PR #3921 review" / "PR #3921 review, round 2"."""
    m = re.match(r"pr(\d+)(?:/r(\d+))?$", it["name"]) if it.get("kind") == "review" else None
    if not m:
        return it["name"]
    return f"PR #{m[1]} review" + (f", round {m[2]}" if m[2] else "")


def _held(it):
    """What a cleanup item still holds, in words ('' when nothing)."""
    return ", ".join(x for x in (it.get("worktree") and "a worktree", it.get("db") and f"database {it['db']}",
                                 it.get("stack") and "a dev stack",
                                 it.get("branches") and _branches(it["branches"]),
                                 it.get("other") and (f"{it['other']} other leftovers" if it["other"] > 1
                                                      else "1 other leftover"),
                                 it.get("folder") and f"its task folder ({it['folder']})") if x)


def recheck_cleanup(rows):
    """The cleanup rows a full run found, checked again on disk (no GitHub): a row whose manifest
    holds nothing real any more, or whose worktree or folder is gone, drops out; the rest say what
    they still hold."""
    import h0_finished
    out = []
    for r in rows or []:
        if r.get("manifest") and r.get("ctx"):
            lines = h0_finished.held_lines(r["ctx"], os.path.join(r["manifest"], "created.txt"))
            if not lines:
                continue
            r = dict(r, holds=_held(h0_finished.holds(lines)))
        elif r.get("path") and not os.path.exists(r["path"]):
            continue
        out.append(r)
    return out


def closed_issues(repo, tasks, problems):
    """Marks each task with no PR whose issue is closed on GitHub (`issue_closed`: when, why), and
    each task whose PR merged or closed (`pr_end`: merged or closed, when), the finished rule
    /h0-cleanup uses, so the day page offers to drop or close it instead of building it."""
    import h0_finished
    states = h0_finished.issue_states(repo, [t.get("pr") or t.get("issue") for t in tasks], problems)
    for t in tasks:
        iss = h0_finished.issue_closed(t, states)
        if iss:
            t["issue_closed"] = {"at": (iss.get("closedAt") or "")[:10], "reason": (iss.get("stateReason") or "").lower()}
        pr = states.get(int(t["pr"])) if str(t.get("pr") or "").isdigit() else None
        if pr and pr.get("state") in ("MERGED", "CLOSED"):
            t["pr_end"] = {"state": pr["state"].lower(), "at": (pr.get("closedAt") or "")[:10]}


def _branches(n):
    return "1 branch" if n == 1 else f"{n} branches"


def _version(v):
    """The first four numbers of a version string, for comparing."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def security(repo, today, problems, days=7):
    """Open Dependabot alerts grouped by the upgrade that fixes them (a package family and its
    highest patched version, per manifest)."""
    data, err = gh("api", f"repos/{repo}/dependabot/alerts?state=open&per_page=100", "--paginate")
    if err:
        problems.append(f"security alerts: gh {err}")
        return None
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=days)).isoformat()
    groups = {}
    for a in data if isinstance(data, list) else []:
        dep = a.get("dependency") or {}
        name = (dep.get("package") or {}).get("name")
        if not name:
            continue
        family = name.lstrip("@").split("/")[0]
        fix = ((a.get("security_vulnerability") or {}).get("first_patched_version") or {}).get("identifier")
        key = (dep.get("manifest_path"), family)
        g = groups.setdefault(key, {"package": family, "fix": None, "manifest": key[0], "alerts": [], "new": 0})
        if fix and (g["fix"] is None or _version(fix) > _version(g["fix"])):
            g["fix"] = fix
        adv = a.get("security_advisory") or {}
        g["alerts"].append({"number": a.get("number"), "severity": adv.get("severity") or "low",
                            "summary": adv.get("summary") or ""})
        g["new"] += (a.get("created_at") or "")[:10] >= since
    rows = []
    for g in groups.values():
        sev = sorted((x["severity"] for x in g["alerts"]), key=lambda v: SEVERITY.get(v, 9))
        g["worst"] = sev[0]
        g["counts"] = {v: sev.count(v) for v in SEVERITY if v in sev}
        g["url"] = f"https://github.com/{repo}/security/dependabot?q=is%3Aopen+package%3A{g['package']}"
        rows.append(g)
    rows.sort(key=lambda g: (SEVERITY.get(g["worst"], 9), -g["new"], -len(g["alerts"])))
    return {"upgrades": rows,
            "total": sum(len(g["alerts"]) for g in rows), "new": sum(g["new"] for g in rows)}


def assigned_without_task(repo, ctx, problems):
    """Open issues assigned to the user in the project's repo that no h0 task covers."""
    data, err = gh("issue", "list", "-R", repo, "--assignee", "@me", "--state", "open", "--limit", "100",
                   "--json", "number,title,updatedAt,url")
    if err:
        problems.append(f"issues assigned to you: gh {err}")
        return []
    have = set()
    for path in glob.glob(os.path.join(ctx, "work", "*", "tasks", "**", "task.json"), recursive=True):
        t = read_json(path, None) or {}
        if t.get("issue"):
            have.add(t["issue"])
    rows = [{"number": i["number"], "title": i["title"], "updated": i["updatedAt"][:10], "url": i["url"]}
            for i in data or [] if i["number"] not in have]
    return sorted(rows, key=lambda r: r["updated"], reverse=True)


def link_open_prs(g):
    """A task still at handover whose issue already has an open PR of the user's (its branch names the
    issue) is no longer "ready to become a PR": it moves to `pr-open` with that PR."""
    for proj in g["projects"]:
        for t in proj.get("tasks") or []:
            if t["group"] not in ("test", "pr-ready", "send") or t.get("pr") or not t.get("issue"):
                continue
            hit = next((p for p in g.get("my_prs") or [] if p.get("branch") and p["repo"] == proj.get("repo")
                        and re.search(rf"(^|\D){t['issue']}(\D|$)", p["branch"])), None)
            if hit:
                t.update(group="pr-open", pr=hit["number"], pr_url=hit["url"])


def gather(cfg, today=None, mark=True, only=None, local=False):
    """Everything the day page shows for the projects in scope (one with only, else all), GitHub left out when local.
    With mark, records when each of the user's open PRs was last looked at."""
    today = today or datetime.date.today().isoformat()
    problems = []
    projs = projects(cfg)
    if only:
        here = [p for p in projs if os.path.realpath(p["ctx"]) == os.path.realpath(only)]
        if here:
            projs = here
        else:
            kind, repo = profile_tracker(only)
            projs = [{"name": os.path.basename(os.path.dirname(only)), "ctx": only, "tracker": kind, "repo": repo}]
        cfg = dict(cfg, repos=[])
    repos = {p["repo"] for p in projs if p["tracker"] == "github" and p["repo"]} | set(cfg.get("repos") or [])
    out_scope = projs[0]["name"] if only else "all"
    seen = read_json(STATE, {})
    gh_wanted = (bool(repos) or not only) and not local
    on_gh = [gh_wanted and p["tracker"] == "github" and bool(p["repo"]) for p in projs]
    me = my_login() if gh_wanted or (not local and any(on_gh)) else None
    pool = ThreadPoolExecutor(8)
    try:
        return _gather(cfg, today, mark, only, local, projs, repos, out_scope, seen, problems, gh_wanted, on_gh, me, pool)
    finally:
        pool.shutdown(wait=True)


def _gather(cfg, today, mark, only, local, projs, repos, out_scope, seen, problems, gh_wanted, on_gh, me, pool):
    """gather's body: every GitHub read starts at once in `pool` (side by side, they take as long as the
    slowest), each project's sync first among its own, since the task states it writes are read next."""
    out = {"date": today, "scope": out_scope, "priorities": (cfg.get("priorities") or "").strip(), "projects": [],
           "problems": problems}

    import h0_finished
    import h0_sync

    def synced(p, prs):
        """Syncs the project's task states with GitHub, then reads its cleanup rows; (sync lines, cleanup rows)."""
        lines = h0_sync.sync(p["ctx"], p["repo"], problems, me=me or None)
        return lines, cleanup(p["ctx"], p["repo"], problems, prs.result()) if prs else []

    # the PR lists go in first: a sync waits on its own, so it must not queue behind the syncs
    prlists = [pool.submit(h0_finished.PRs, p["repo"], problems) if g else None for p, g in zip(projs, on_gh, strict=True)]
    syncs = [pool.submit(synced, p, prs) if not local and p["tracker"] == "github" and p["repo"] else None
             for p, prs in zip(projs, prlists, strict=True)]
    f_req = pool.submit(review_requests, repos, problems) if gh_wanted else None
    bots = {p["repo"]: h0_workflow.bots(p["ctx"]) for p in projs if p["repo"]}
    f_prs = pool.submit(my_prs, repos, seen, problems, me, bots) if gh_wanted else None
    f_closed = pool.submit(my_closed, today, problems) if gh_wanted else None
    f_mine = pool.submit(my_reviews, me, today, problems) if me else None
    f_assigned = [pool.submit(assigned_without_task, p["repo"], p["ctx"], problems) if g else None
                  for p, g in zip(projs, on_gh, strict=True)]
    f_security = [pool.submit(security, p["repo"], today, problems) if g else None
                  for p, g in zip(projs, on_gh, strict=True)]
    cleanups = []
    for p, f in zip(projs, syncs, strict=True):
        lines, rows = f.result() if f else ([], [])
        cleanups.append(rows)
        for line in lines:
            print(f"{p['name']}: {line}", file=sys.stderr)
        blocked, yours, tasks = task_states(p["ctx"], p["repo"] if p["tracker"] == "github" else None)
        queued = queued_ids(p["ctx"])
        qp = queue_panel(p["ctx"]) or {}
        qwhy = {r.get("id"): r.get("why") for r in (qp.get("work") or []) + (qp.get("review") or [])}
        for t in tasks:
            t["in_queue"] = t.get("id") in queued
            if t["in_queue"] and t.get("group") == "your-ok" and t.get("next"):
                t["group"] = "queued"
            if t["in_queue"] and qwhy.get(t.get("id")):
                t["queue_why"] = qwhy[t["id"]]
        appr = approvals(p["ctx"])
        due, undated, undated_list, types = notes(p["ctx"], today, cfg.get("undated") or "count")
        out["projects"].append({"name": p["name"], "tracker": p["tracker"], "repo": p["repo"],
                                "blocked": blocked, "waiting_for_you": yours, "tasks": tasks,
                                "approvals": len(appr), "approval_list": appr,
                                "last_run": last_run(p["ctx"]), "due_notes": due, "undated_notes": undated,
                                "undated_list": undated_list, "leads": types["lead"],
                                "closed": closed_today(p["ctx"], p["name"], today),
                                "h0_fixes": types["h0"], "upcoming_notes": types["upcoming"],
                                "reminders_undated": types["undated"], "lead_list": types["lists"]["lead"],
                                "h0_fix_list": types["lists"]["h0"], "reviews": review_states(p["ctx"]),
                                "retro": retro_due(p["ctx"]), "queue": queue_panel(p["ctx"], problems),
                                "steps": {g: h0_workflow.step(p["ctx"], g) for g in STEP_GROUPS}})
        if p["tracker"] not in ("github", None, "none"):
            problems.append(f"{p['name']}: tracker kind {p['tracker']} has no reader yet")
    out["github"] = gh_wanted
    out["local"] = local
    f_issues = [pool.submit(closed_issues, p["repo"], proj["tasks"], problems) if g else None
                for proj, p, g in zip(out["projects"], projs, on_gh, strict=True)]
    out["review_requests"] = f_req.result() if f_req else []
    out["my_prs"] = f_prs.result() if f_prs else []
    out["unread"] = [k for k in ("review_requests", "my_prs") if out[k] is None]
    for k in out["unread"]:
        out[k] = []
    unread_asks(out["my_prs"], projs)
    if only:
        out["review_requests"] = [r for r in out["review_requests"] if r["watched"]]
    f_rounds = pool.submit(review_rounds, out["review_requests"], me, problems) if me else None
    for proj, fa, fs, fi, rows in zip(out["projects"], f_assigned, f_security, f_issues, cleanups, strict=True):
        proj["assigned"] = fa.result() if fa else []
        proj["cleanup"] = rows
        if fi:
            fi.result()
        proj["security"] = fs.result() if fs else None
    out["my_closed"] = f_closed.result() if f_closed else None
    out["my_reviews"] = f_mine.result() if f_mine else None
    if f_rounds:
        f_rounds.result()
    link_open_prs(out)
    if mark and out["my_prs"]:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for pr in out["my_prs"]:
            seen[f"{pr['repo']}#{pr['number']}"] = now
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        h0_roadmap_map.write_file(STATE, json.dumps(seen, indent=1) + "\n")
    return out


def text(g):
    """The day as plain text: review requests, the user's PRs, then per project its notes, leads and tasks."""
    lines = [f"today: {g['date']} ({'all projects' if g.get('scope') == 'all' else g.get('scope')})"]
    if g["priorities"]:
        lines.append(f"your priorities: {g['priorities']}")
    if not g.get("github", True):
        lines.append("no GitHub tracker for this project: PRs not checked")
    lines.append(f"review requested from you ({len(g['review_requests'])}):") if g.get("github", True) else None
    for r in g["review_requests"]:
        lines.append(f"  {r['repo']}#{r['number']} {r['title']} — {r['author']}, since {r['created'][:10]}"
                     + ("" if r["watched"] else " (repo without an h0 project)")
                     + (f" (asked again: review round {r['round']})" if r.get("round", 1) > 1 else ""))
    lines.append(f"your open PRs ({len(g['my_prs'])}):") if g.get("github", True) else None
    for p in g["my_prs"]:
        if p.get("error"):
            lines.append(f"  {p['repo']}#{p['number']} {p['title']} — could not read: {p['error']}")
            continue
        bits = [p["state"] + (f" (round {p['round']})" if p["round"] > 1 else "")]
        if p["ci_failed"]:
            bits.append(f"CI failed: {', '.join(p['ci_failed'][:3])}")
        elif p["ci_running"]:
            bits.append("CI running")
        if p["mergeable"] == "CONFLICTING":
            bits.append("merge conflict")
        if p["new_comments"]:
            n = p["new_comments"]
            bits.append(f"{n} {'' if p['first_look'] else 'new '}comment{'' if n == 1 else 's'}")
        lines.append(f"  {p['repo']}#{p['number']} {p['title']} — {', '.join(bits)}" + (" (draft)" if p["draft"] else ""))
    for pr in g["projects"]:
        head = [f"project {pr['name']}"]
        if pr["approvals"]:
            head.append(f"{pr['approvals']} approvals waiting")
        if pr["last_run"]:
            head.append(f"last queue run {pr['last_run']['when']}")
        lines.append(": ".join([head[0], ", ".join(head[1:])]) if len(head) > 1 else head[0])
        if pr["due_notes"] or pr["undated_notes"] or pr.get("upcoming_notes"):
            more = f" (+{pr['undated_notes']} for later)" if pr["undated_notes"] and not pr["undated_list"] else ""
            lines.append(f"  your reminders{more}:")
        for n in pr["due_notes"]:
            lines.append(f"    due {n['due']}: {n['title']} ({n['id']})")
        for n in pr.get("upcoming_notes") or []:
            lines.append(f"    coming {n['due']}: {n['title']} ({n['id']})")
        for n in pr["undated_list"]:
            lines.append(f"    for later: {n['title']} ({n['id']})")
        if pr.get("leads"):
            ll = pr.get("lead_list") or []
            high = [n for n in ll if n.get("level") == "high"]
            stored = sum(1 for n in ll if n.get("level") == "stored")
            unrated = sum(1 for n in ll if n.get("level") == "unrated")
            lines.append(f"  leads from runs: {len(high)} high to check (ticket, task, bug or drop)"
                         + (f", {stored} more: '/h0-hub all leads'" if stored else "")
                         + (f", {unrated} not rated yet: '/h0-hub rate leads'" if unrated else ""))
            for n in high:
                lines.append(f"    L-{n['id'][:4]} {n['title']}: {n['rating']['effect']}")
        if pr.get("h0_fixes"):
            lines.append(f"  h0 fixes: {pr['h0_fixes']} waiting for an h0 session")
        for t in pr["blocked"]:
            lines.append(f"  blocked: {t['id']} ({t['status']})")
        for t in pr["waiting_for_you"]:
            lines.append(f"  waits for you: {t['id']} at {t['stage']}")
    for p in g["problems"]:
        lines.append(f"could not check: {p}")
    return "\n".join(lines)


def brief(cfg, today=None, only=None):
    """Today's day file per project as the page has it (sections, rows with parts, history, status),
    read from the files already written, no gathering: for the Claude Code mod (status line, popups,
    pane). `open` counts the rows not completed or dropped."""
    date = today or time.strftime("%Y-%m-%d")
    out = []
    # --ctx: that one project, also outside the configured roots
    for p in (_scope(cfg, only)[0] if only else projects(cfg)):
        doc = read_json(os.path.join(p["ctx"], "today", f"{date}.json"), None)
        if not doc:
            continue
        rows = doc.get("rows") or {}
        sections = [dict(s, keys=[k for k in s.get("keys") or [] if k in rows]) for s in doc.get("sections") or []]
        shown = {k: rows[k] for s in sections for k in s["keys"]}
        out.append({"name": p["name"], "ctx": os.path.realpath(p["ctx"]),
                    "page": os.path.join(p["ctx"], "today", "index.html"),
                    "updated": doc.get("updated"), "github_updated": doc.get("github_updated"),
                    "priorities": doc.get("priorities"), "problems": doc.get("problems") or [],
                    "sections": sections, "rows": shown,
                    "open": sum(r.get("status") not in ("completed", "dropped") for r in shown.values())})
    import h0_today_page
    return {"date": date, "categories": [list(c) for c in h0_today_page.CATEGORIES], "projects": out}


def _scope(cfg, only):
    """(projects, their repos or None for all, scope name) for one project's context or every project."""
    projs = projects(cfg)
    if only:
        projs = [p for p in projs if os.path.realpath(p["ctx"]) == os.path.realpath(only)] or [
            {"name": os.path.basename(os.path.dirname(only)), "ctx": only, "repo": profile_tracker(only)[1]}]
        return projs, {p["repo"] for p in projs if p.get("repo")}, projs[0]["name"]
    return projs, None, "all"


def week_log(cfg, only, day, folder=None):
    """The week's log (h0_week); with `folder`, also its page there."""
    import h0_week
    projs, repos, scope = _scope(cfg, only)
    me = my_login()
    log = h0_week.gather(me, day, repos, projs, scope) if me else {"problems": ["your GitHub login: gh api user failed"]}
    return log, h0_week.write(log, folder) if folder and me else None


def week(cfg, only, day, page, opened, as_json=False):
    """Prints the week's log, its JSON, or its page's path (opening it when asked); 1 when it couldn't be gathered."""
    import h0_today_page
    import h0_week
    folder = h0_today_page.folder_for({"scope": "all" if not only else "one"}, only) if page else None
    log, path = week_log(cfg, only, day, folder)
    if "monday" not in log:
        print("\n".join(f"could not check: {p}" for p in log["problems"]))
        return 1
    if as_json:
        print(json.dumps(h0_week.as_json(log), ensure_ascii=False))
        return 0
    print(path if path else h0_week.text(log))
    if path and opened:
        import h0_platform
        h0_platform.open_path(path)
    return 0


def main(argv=None):
    """Command line entry: the day's overview as text, JSON or the page; also --brief and --week."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--no-mark", action="store_true")
    ap.add_argument("--all", action="store_true", help="every project, also when run inside one")
    ap.add_argument("--page", action="store_true", help="write the local page with checkboxes, print its path")
    ap.add_argument("--open", action="store_true", help="with --page: open it in the browser")
    ap.add_argument("--local", action="store_true",
                    help="h0 state only, no GitHub: with --page, updates the h0 rows and keeps the GitHub rows")
    ap.add_argument("--brief", action="store_true", help="today's open rows from the day files already written, as JSON")
    ap.add_argument("--ctx", help="the project's _h0_context (default: found from the current folder)")
    ap.add_argument("--week", nargs="?", const="", metavar="YYYY-MM-DD",
                    help="the log of the week holding that day (default this week), from GitHub; with --page its page, "
                         "with --json the log as JSON (its summary lines and each step's weekday included)")
    a = ap.parse_args(argv)
    if a.brief:
        print(json.dumps(brief(load_config(a.config), only=os.path.realpath(a.ctx) if a.ctx else None),
                         ensure_ascii=False))
        return 0
    only = os.path.realpath(a.ctx) if a.ctx else None
    if not a.all and not only:
        with contextlib.suppress(Exception):
            only = h0_tbase.find_ctx()
    if a.week is not None:
        return week(load_config(a.config), only, a.week or None, a.page, a.open, a.json)
    g = gather(load_config(a.config), mark=not a.no_mark and not a.local, only=only, local=a.local)
    if a.page:
        import h0_today_page
        folder = h0_today_page.folder_for(g, only)
        path = h0_today_page.write(g, folder)
        if g["github"] and not g["local"]:
            with contextlib.suppress(Exception):
                week_log(load_config(a.config), only, None, folder)
        print(path)
        if a.open:
            import h0_platform
            h0_platform.open_path(path)
        return 0
    print(json.dumps(g, indent=1, ensure_ascii=False) if a.json else text(g))
    return 0


if __name__ == "__main__":
    sys.exit(main())
