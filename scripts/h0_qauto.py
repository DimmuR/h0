"""Level 2 automatic start (I-128 slice 4): what GitHub asks of the user is queued by itself, never sent.

    scan(ctx, out)   for a project whose queue config has `auto_github` on, queues
                     - a feedback round on each of the user's open PRs (drafts too) where someone asked
                       something since the user's last word (h0_prfeedback) that no finished round of the PR
                       already read, and no round is open; only
                       when every ask comes from the team or a trusted bot (h0_workflow; a round reads
                       every comment, so one outsider's ask leaves the PR to the user, logged); with
                       nothing asked, red CI on the head is the ask (ci_ask: at level send failed jobs
                       rerun once first; at prepare nothing is done on GitHub);
                     - review-<n> for each open PR from this repo by the team that asks
                       the user personally for a review (a team request does not count) when there is no
                       review task yet, or its head commit moved past both the user's last GitHub review and the
                       head the last auto start saw (forks and
                       outside authors are only logged: a review runs the PR's code).
                     Each start is marked in the backlog note ("auto: ...") and logged; returns the list of
                     (kind, pr, task id). Never raises: a PR that can't be read or queued is logged and skipped.

    summary(ctx)     for h0-desk (in `h0-queue.py list --json` as "auto"): whether it is on, the starts of the
                     last 7 days with their task's status and tokens, counts for today and the week, the
                     week's tokens and % of the weekly limit, and today's notes (what was left to the user)

Every start and note goes to queue/auto.jsonl.

Config (queue/stages.json): "auto_github": {"feedback": true, "reviews": true}; both off by default.
A line already logged today for a project (say a PR whose round can't start: no change task) is not logged again.
"""
import datetime
import json
import os
import re
import subprocess

import h0_prfeedback
import h0_qbacklog
import h0_qcost
import h0_qitem
import h0_tbase
import h0_workflow
from h0_qbase import Refused, all_tasks, backlog_edit, load_config, qdir, read_json, write_json

_SAID = {}
PR_LIMIT = 1000


def _gh(args, cwd):
    """A gh call's parsed JSON output; None when gh fails, times out or prints no JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], cwd=cwd, capture_output=True, text=True,
                           timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def settings(ctx):
    """{feedback, reviews}: which automatic starts the project's queue config turns on (both off by default)."""
    auto = load_config(ctx).get("auto_github") or {}
    return {"feedback": bool(auto.get("feedback")), "reviews": bool(auto.get("reviews"))}


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def record(ctx, entry):
    """Appends an entry to queue/auto.jsonl, stamped with the time unless it has one."""
    with open(qdir(ctx, "auto.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(entry, at=entry.get("at") or _now()), ensure_ascii=False) + "\n")


def _mark(ctx, task_id, why):
    """Notes in the backlog row of a task that it started by itself, and when."""
    with backlog_edit(ctx) as b:
        for r in b["tasks"]:
            if r["id"] == task_id:
                r["note"] = f"auto: {why}"
                r["auto"] = _now()


def _allowed(ctx, n, kind, project_on, out):
    """Whether the PR's item may start by itself now (h0_qitem.may_start); a reason it may not is logged."""
    ok, why = h0_qitem.may_start(ctx, n, kind, project_on)
    if why:
        out("auto", why)
    return ok


def _run(args, cwd):
    """A gh call whose output is not JSON: True when it worked."""
    try:
        return subprocess.run([os.environ.get("H0_GH", "gh"), *args], cwd=cwd, capture_output=True, text=True,
                              timeout=60, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _ci_round(ctx, n, head, tid):
    """A round started while CI on `head` was known: no CI round for that head after it."""
    if not head:
        return
    path = qdir(ctx, "ci-watch.json")
    seen = read_json(path, {}) or {}
    entry = seen.get(str(n)) or {}
    seen[str(n)] = dict(entry if entry.get("head") == head else {"head": head}, round=tid)
    write_json(path, seen)


def ci_ask(ctx, n, ci, main, out, run=_run):
    """Red CI on the PR's head (nothing running, something failed) as an ask for a feedback round, or None.
    With a run (the PR may send), the first time a head is red its failed GitHub Actions jobs run once more
    (a flaky test gets one more chance; logged); red again after that starts a round, which tells the
    change's own breakage from a flaky or pre-existing test. With run None nothing is done on GitHub and the
    first red starts the round. One round per head: a round that fixed nothing doesn't start again."""
    if not h0_prfeedback.ci_red(ci):
        return None
    head, failed = ci["head"], ci["failed"]
    path = qdir(ctx, "ci-watch.json")
    seen = read_json(path, {}) or {}
    entry = seen.get(str(n)) or {}
    if entry.get("head") != head:
        entry = {"head": head}
    if entry.get("round"):
        return None
    names = sorted({f["name"] for f in failed if f.get("name")})
    runs = sorted({m.group(1) for f in failed if (m := re.search(r"/actions/runs/(\d+)", f.get("url") or ""))})
    if runs and run and not entry.get("reran"):
        ok = [r for r in runs if run(["run", "rerun", r, "--failed"], main)]
        entry["reran"] = _now()
        seen[str(n)] = entry
        write_json(path, seen)
        out("auto", f"PR #{n}: CI red on {head[:10]} ({', '.join(names)}): "
                    + (f"ran the failed jobs once more (run {', '.join(ok)}), in case a test is flaky" if ok
                       else "could not run the failed jobs again; a round starts once CI is read again"))
        record(ctx, {"kind": "ci", "pr": n, "head": head, "text": f"CI red ({', '.join(names)}), rerun: {ok or 'failed'}"})
        return None
    return {"who": "CI", "kind": "ci", "at": _now(), "text": f"CI failed on {head[:10]}: {', '.join(names)}",
            "trusted": True}


def _with_ci(ctx, n, got, main, out, run):
    """An open PR's asks, red CI as the ask when nobody asked anything; None when there is nothing to start.
    Failed jobs are rerun on GitHub only where the PR may send (level send, or its own mode on)."""
    if not got or got["state"] != "OPEN":
        return None
    if got["asks"]:
        return got
    sends = bool((load_config(ctx).get("auto_push") or {}).get(h0_qitem.SEND["feedback"]))
    ci = ci_ask(ctx, n, got.get("ci") or {}, main, out, run=run if h0_qitem.may_send(ctx, n, sends) else None)
    return dict(got, asks=[ci]) if ci else None


def _unread(ctx, n, got):
    """The PR's pending answer less the asks a finished feedback round of it already read (h0_prfeedback.unread)."""
    if not got:
        return got
    return dict(got, asks=h0_prfeedback.unread(got["asks"], h0_tbase.round_read(ctx, n)))


def feedback_starts(ctx, main, out, pending=None, gh=_gh, project_on=True, run=_run):
    """Queues a feedback round on each of the user's open PRs with a team or trusted ask (or red CI) and no
    round open; returns [("feedback", pr, task id)]. Ends the own auto of PRs no longer open; an outsider's
    ask is only logged."""
    pending = pending or h0_prfeedback.pending_for(ctx)
    mine = gh(["pr", "list", "--author", "@me", "--state", "open", "--limit", str(PR_LIMIT), "--json", "number,title"],
              main)
    if mine is None:
        out("auto", "your open PRs: gh failed")
        return []
    open_ = {p["number"] for p in mine}
    for n in h0_qitem.on_items(ctx, "feedback", ("on", "off")):
        if n not in open_ and len(mine) < PR_LIMIT:
            h0_qitem.forget(ctx, n)
            out("auto", f"PR #{n}: merged or closed: its own auto ends")
    started = []
    for p in mine:
        n = p["number"]
        if not _allowed(ctx, n, "feedback", project_on, out):
            continue
        if any(it["kind"] == "feedback" and it.get("pr") == n and it["status"] != "done" for _, it in all_tasks(ctx)):
            continue
        got = _with_ci(ctx, n, _unread(ctx, n, pending(n, main)), main, out, run)
        if not got:
            continue
        outside = sorted({a["who"] for a in got["asks"] if not a.get("trusted", True)})
        if outside:
            out("auto", f"PR #{n}: not started by itself: {', '.join(outside)} (no access to the repo) asked "
                        f"something, and a round reads every comment; queue it by hand: h0-queue.py add --pr {n}")
            continue
        asks = got["asks"]
        who = sorted({a["who"] for a in asks})
        try:
            tid, _ = h0_qbacklog.add(ctx, None, pr=n)
        except (Refused, h0_tbase.Refused) as e:
            out("auto", f"PR #{n}: feedback from {', '.join(who)} not queued: {e}")
            continue
        why = f"feedback round on PR #{n} ({len(asks)} ask(s) from {', '.join(who)})"
        h0_qitem.started(ctx, n)
        _ci_round(ctx, n, (got.get("ci") or {}).get("head"), tid)
        _mark(ctx, tid, why)
        record(ctx, {"kind": "feedback", "pr": n, "task": tid, "why": why})
        out("auto", f"PR #{n}: queued feedback round {tid} ({', '.join(who)})")
        started.append(("feedback", n, tid))
    return started


def _last_review_commit(gh, main, n, me):
    """The commit the user's last submitted review on PR n was on, or None."""
    pages = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}/reviews?per_page=100", "--paginate", "--slurp"], main)
    mine = [r for page in pages or [] for r in page
            if (r.get("user") or {}).get("login", "").lower() == me and r.get("state") != "PENDING"]
    return mine[-1].get("commit_id") if mine else None


def _asks_me(v, n, me, out, asked=True, team=()):
    """The PR when it asks the user personally for a review (or the user put it on auto: `asked` False) and may
    run here by itself, else None (logged)."""
    if not v:
        out("auto", f"PR #{n}: {'asks you for a review' if asked else 'on auto'}, but gh could not read it")
        return None
    if v.get("draft") or asked and not any((r.get("login") or "").lower() == me for r in v.get("requested_reviewers") or []):
        return None
    head_repo = ((v.get("head") or {}).get("repo") or {}).get("full_name")
    if head_repo != ((v.get("base") or {}).get("repo") or {}).get("full_name") or v.get("author_association") not in team:
        out("auto", f"PR #{n}: asks you for a review, not started by itself (from a fork or an outside "
                    f"author: its code would run here); queue it by hand: h0-queue.py add --review {n}")
        return None
    return v


def _pr(ctx, gh, main, n, out, asked, project_on, me):
    """The PR when a review of it may start by itself now, else None (an item whose PR closed ends here)."""
    v = None
    if not asked:
        v = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}"], main)
        if v and v.get("state", "open") != "open":
            h0_qitem.forget(ctx, n)
            out("auto", f"PR #{n}: {'merged' if v.get('merged') else 'closed'}: its own auto ends")
            return None
    if not _allowed(ctx, n, "review", project_on and asked, out):
        return None
    if v is None:
        v = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}"], main)
    return _asks_me(v, n, me, out, asked=asked, team=h0_workflow.team(ctx))


def _round_due(it, head, seen, reviewed):
    """A review task exists: a new round when it is finished and the head moved past what was reviewed."""
    if it["status"] not in ("done", "waiting:user"):
        return False
    if not head or head in (seen.get(it["id"]), reviewed):
        return False
    if reviewed is None and seen.get(it["id"]) is None:
        seen[it["id"]] = head
        return False
    return True


def review_starts(ctx, main, out, gh=_gh, project_on=True):
    """A review runs the PR's code (tests, probes): only PRs from a branch of this repo by someone with
    access to it start by themselves; a fork or an outside author is logged for the user to queue by hand.
    A new round starts when the PR's head commit differs both from the commit of the user's last review
    on GitHub and from the head the last auto start saw (commit dates are the author's to set, so they
    don't count). A PR the user put on auto (h0_qitem) runs whether or not it still asks them: a review
    request goes away once they reviewed; one off by the user never starts by itself."""
    me = (gh(["api", "user"], main) or {}).get("login", "").lower()
    asked = gh(["pr", "list", "--search", "review-requested:@me", "--state", "open", "--json", "number"], main)
    if not me or asked is None:
        out("auto", "review requests: gh failed")
        return []
    tasks = {it["id"]: it for _, it in all_tasks(ctx)}
    seen_path = qdir(ctx, "auto-heads.json")
    seen = read_json(seen_path, {}) or {}
    started = []
    asked_n = [p["number"] for p in asked]
    for n in asked_n + [x for x in h0_qitem.on_items(ctx, "review", ("on", "off")) if x not in asked_n]:
        v = _pr(ctx, gh, main, n, out, asked=n in asked_n, project_on=project_on, me=me)
        if not v:
            continue
        tid, head = f"review-{n}", (v.get("head") or {}).get("sha")
        it = tasks.get(tid)
        if it and not _round_due(it, head, seen, _last_review_commit(gh, main, n, me) if it["status"] in (
                "done", "waiting:user") else head):
            continue
        try:
            tid, _ = h0_qbacklog.add(ctx, None, review=n)
        except (Refused, h0_tbase.Refused) as e:
            out("auto", f"PR #{n}: review not queued: {e}")
            continue
        seen[tid] = head
        h0_qitem.started(ctx, n)
        why = f"review of PR #{n} ({'asked of you' if n in asked_n else 'on auto'}{', new commits since the last round' if it else ''})"
        _mark(ctx, tid, why)
        record(ctx, {"kind": "review", "pr": n, "task": tid, "why": why})
        out("auto", f"PR #{n}: queued {tid}")
        started.append(("review", n, tid))
    write_json(seen_path, seen)
    return started


def once_a_day(ctx, out):
    """Wraps `out` so a line is said once per project and day; a line that is not a gh failure or a start is
    also recorded as a note."""
    def say(event, text):
        key = (ctx, text)
        today = datetime.date.today().isoformat()
        if _SAID.get(key) != today:
            _SAID[key] = today
            out(event, text)
            if not text.endswith(": gh failed") and ": queued " not in text:
                record(ctx, {"kind": "note", "text": text})
    return say


def scan(ctx, out):
    """Queues the feedback rounds and reviews the project or its items turned on; returns [(kind, pr, task id)].
    Never raises: a failure is logged."""
    out = once_a_day(ctx, out)
    s = settings(ctx)
    main = os.path.dirname(ctx)
    started = []
    try:
        if s["feedback"] or h0_qitem.on_items(ctx, "feedback"):
            started += feedback_starts(ctx, main, out, project_on=s["feedback"])
        if s["reviews"] or h0_qitem.on_items(ctx, "review"):
            started += review_starts(ctx, main, out, project_on=s["reviews"])
    except Exception as e:  # noqa: BLE001 - the queue keeps running whatever GitHub does
        out("auto", f"scan failed: {e}")
    return started


def summary(ctx, now=None):
    """The auto block h0-desk shows: settings, per-item states, the week's starts with their status and tokens,
    the last sends, counts for today and the week, the week's tokens and % of the limit, and today's notes."""
    now = now or datetime.datetime.now().astimezone()
    cfg = load_config(ctx)
    week_ago, today = (now - datetime.timedelta(days=7)).isoformat(), now.date().isoformat()
    entries = []
    path = qdir(ctx, "auto.jsonl")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for ln in f:
                try:
                    e = json.loads(ln)
                except ValueError:
                    continue
                if (e.get("at") or "") >= week_ago:
                    entries.append(e)
    rows = h0_qcost.jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    tasks = {it["id"]: it for _, it in all_tasks(ctx)}
    starts = []
    for e in entries:
        if e.get("kind") not in ("feedback", "review"):
            continue
        it = tasks.get(e.get("task")) or {}
        since = datetime.datetime.fromisoformat(e["at"]).astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
        starts.append({**e, "status": it.get("status"), "stage": it.get("stage"),
                       "tokens": h0_qcost.task_spent(ctx, e.get("task"), rows, since=since)})
    tokens = sum(x["tokens"] for x in starts)
    tpp = cfg.get("tokens_per_pct")
    import h0_qsend
    sent = [{"at": e["at"], "task": e.get("task"), "pr": e.get("pr"), "text": e.get("text")}
            for e in entries if e.get("kind") == "sent"]
    return {"on": settings(ctx), "push": h0_qsend.settings(ctx), "per_item": h0_qitem.summary(ctx), "sent": list(reversed(sent))[:20], "today": sum(1 for x in starts if x["at"][:10] == today), "week": len(starts),
            "tokens_week": tokens, "pct_week": round(tokens / tpp, 1) if tpp else None,
            "starts": list(reversed(starts))[:20],
            "notes": [e["text"] for e in entries if e.get("kind") == "note" and e["at"][:10] == today]}
