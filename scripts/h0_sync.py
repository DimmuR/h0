"""Brings h0 tasks up to date with what GitHub already says (`h0-task.py sync-gh`).

- A change task built to its handover whose PR the user opened (the PR closes the task's issue or
  comes from the task's branch) gets that PR: stage `pr-posted`, status `waiting:maintainer`. A PR
  that merged is linked the same way; marking it merged stays the user's word ("3445 merged").
- A review task waiting for the user to read its report is done once GitHub shows the user's own
  review on that PR posted after the report.
- A change's feedback and restack rounds still open when its PR merged are done (nothing left to
  answer); the change task itself waits for the user's word as above.

Runs from the hub's status and from a full today run. Without GitHub (no tracker, `gh` missing or
logged out) it changes nothing and says why in `problems`.
"""

import datetime
import glob
import json
import os
import time

import h0_finished
import h0_tbase
import h0_tlife

PR_FIELDS = "number,state,headRefName,closingIssuesReferences,mergedAt,closedAt"
AFTER_BUILD = ("pr-draft", "handover")


def gh_epoch(text):
    """Seconds since the epoch of a GitHub UTC timestamp (2026-01-02T03:04:05Z)."""
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def local_epoch(text):
    """Seconds since the epoch of a local-time timestamp as task history writes it."""
    return time.mktime(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))


def repo_of(ctx):
    """The project's GitHub owner/name from its profile's tracker, or None when it tracks elsewhere."""
    import h0_today
    kind, repo = h0_today.profile_tracker(ctx)
    return repo if kind == "github" and repo and "/" in repo else None


def all_tasks(ctx):
    """(task folder, task.json) of every task in the project, top-level and under work items; unreadable ones
    skipped."""
    paths = glob.glob(os.path.join(ctx, "work", "*", "tasks", "*", "task.json")) \
        + glob.glob(os.path.join(ctx, "tasks", "*", "task.json"))
    out = []
    for p in sorted(paths):
        try:
            with open(p, encoding="utf-8") as f:
                out.append((os.path.dirname(p), json.load(f)))
        except (OSError, ValueError):
            continue
    return out


def unlinked(tasks):
    """The change tasks built to their handover or PR draft that have no PR yet and are still open."""
    return [(d, t) for d, t in tasks
            if t.get("kind") == "change" and not t.get("pr") and t.get("status") not in ("done", "running")
            and not t.get("superseded_by") and not t.get("dropped")
            and (t.get("stage") or "").split(":")[0] in AFTER_BUILD]


def pr_matches(pr, task):
    """Whether a PR belongs to a task: it closes the task's issue or comes from the task's branch."""
    branch = ((task.get("resources") or {}).get("branch") or "")
    closes = {i.get("number") for i in pr.get("closingIssuesReferences") or []}
    return (task.get("issue") and int(task["issue"]) in closes) or \
        (branch and pr.get("headRefName") in (branch, branch.removeprefix("h0/")))


def link_prs(ctx, repo, tasks, problems):
    """Links each unlinked change task to the one open or merged PR of the user's that matches it alone;
    a PR two tasks claim, or one another change task already has, is skipped. Writes the task's stage
    (pr-posted) and returns one line per link."""
    todo = unlinked(tasks)
    if not todo:
        return []
    prs, err = h0_finished.gh("pr", "list", "-R", repo, "--author", "@me", "--state", "all", "--limit", "100",
                              "--json", PR_FIELDS)
    if err:
        problems.append(f"sync-gh: your PRs: gh {err}")
        return []
    taken = {str(t["pr"]) for _, t in tasks if t.get("kind") == "change" and t.get("pr")}
    prs = [p for p in prs or [] if p.get("state") in ("OPEN", "MERGED") and str(p["number"]) not in taken]
    claims = {}
    for d, t in todo:
        for p in prs:
            if pr_matches(p, t):
                claims.setdefault(p["number"], []).append(d)
    lines = []
    for d, t in todo:
        mine = [p for p in prs if pr_matches(p, t) and claims[p["number"]] == [d]]
        if not mine:
            continue
        p = max(mine, key=lambda x: (x["state"] == "OPEN", x["number"]))
        try:
            h0_tlife.gh_stage(d, "pr-posted", pr=p["number"], how="linked from GitHub")
        except (h0_tbase.Refused, h0_tbase.NotFound) as e:
            problems.append(f"sync-gh: {t['id']}: {e}")
            continue
        lines.append(f"{t['id']}: PR #{p['number']} linked ({p['state'].lower()})")
    return lines


def report_end(task):
    """When the task's last finished review stage ended, or None."""
    return next((h.get("end") for h in reversed(task.get("history") or [])
                 if h.get("stage") == "review" and h.get("outcome") == "done" and h.get("end")), None)


def thread_reply(review):
    """Whether a posted review is only the user's answer in existing threads: GitHub files each such reply
    as a commented review with no body whose comments all reply to another."""
    comments = (review.get("comments") or {}).get("nodes") or []
    return review.get("state") == "COMMENTED" and not (review.get("body") or "").strip() \
        and bool(comments) and all(c.get("replyTo") for c in comments)


def posted_reviews(repo, numbers, me, problems):
    """{pr number: (submittedAt, state)} of the user's newest posted review on each PR."""
    owner, name = repo.split("/", 1)
    fields = " ".join(f'p{n}: pullRequest(number: {n}) {{ reviews(last: 20, author: "{me}") '
                      f'{{ nodes {{ submittedAt state body comments(first: 20) {{ nodes {{ replyTo {{ id }} }} }} }} }} }}'
                      for n in numbers)
    data, err = h0_finished.gh("api", "graphql", "-f",
                               f'query=query {{ repository(owner: "{owner}", name: "{name}") {{ {fields} }} }}')
    if err:
        problems.append(f"sync-gh: your reviews: gh {err}")
        return {}
    out = {}
    for n in numbers:
        nodes = ((((data or {}).get("data") or {}).get("repository") or {}).get(f"p{n}") or {})
        nodes = [x for x in (nodes.get("reviews") or {}).get("nodes") or []
                 if x.get("submittedAt") and not thread_reply(x)]
        if nodes:
            last = max(nodes, key=lambda x: x["submittedAt"])
            out[n] = (last["submittedAt"], last.get("state") or "")
    return out


def close_posted_reviews(ctx, repo, tasks, me, problems):
    """Marks done each review task waiting for the user whose PR got the user's own review after the
    report was written. Asks GitHub; returns one line per task closed."""
    todo = [(d, t) for d, t in tasks if t.get("kind") == "review" and t.get("status") == "waiting:user"
            and str(t.get("pr") or "").isdigit() and report_end(t)]
    if not todo or not me:
        return []
    posted = posted_reviews(repo, sorted({int(t["pr"]) for _, t in todo}), me, problems)
    lines = []
    for d, t in todo:
        got = posted.get(int(t["pr"]))
        if not got or gh_epoch(got[0]) <= local_epoch(report_end(t)):
            continue
        at = datetime.datetime.fromtimestamp(gh_epoch(got[0])).strftime("%Y-%m-%d %H:%M")
        try:
            h0_tlife.review_posted(d, f"your review was posted on GitHub {at} ({got[1].lower().replace('_', ' ')})")
        except (h0_tbase.Refused, h0_tbase.NotFound) as e:
            problems.append(f"sync-gh: {t['id']}: {e}")
            continue
        lines.append(f"{t['id']}: your review is posted ({at}), done")
    return lines


def open_rounds(d):
    """Whether a change task has a feedback or restack round that is neither done nor running."""
    for sub in glob.glob(os.path.join(d, "feedback", "*", "task.json")) + glob.glob(os.path.join(d, "restack", "*", "task.json")):
        try:
            with open(sub, encoding="utf-8") as f:
                if json.load(f).get("status") not in ("done", "running"):
                    return True
        except (OSError, ValueError):
            continue
    return False


def close_merged_rounds(repo, tasks, problems):
    """Open feedback and restack rounds of a change whose PR merged: done (h0_tlife.close_rounds)."""
    owners = [(d, t) for d, t in tasks if t.get("kind") == "change" and str(t.get("pr") or "").isdigit()
              and open_rounds(d)]
    if not owners:
        return []
    prs, err = h0_finished.gh("pr", "list", "-R", repo, "--author", "@me", "--state", "merged", "--limit", "100",
                              "--json", "number,mergedAt")
    if err:
        problems.append(f"sync-gh: your merged PRs: gh {err}")
        return []
    merged = {p["number"]: (p.get("mergedAt") or "")[:10] for p in prs or []}
    lines = []
    for d, t in owners:
        n = int(t["pr"])
        if n in merged:
            for rid in h0_tlife.close_rounds(d, f"PR #{n} merged {merged[n]}: nothing left to answer"):
                lines.append(f"{rid}: PR #{n} merged, round closed")
    return lines


def sync(ctx, repo=None, problems=None, me=None):
    """Lines saying what changed; problems go to `problems`."""
    problems = [] if problems is None else problems
    repo = repo or repo_of(ctx)
    if not repo:
        return []
    tasks = all_tasks(ctx)
    lines = link_prs(ctx, repo, tasks, problems)
    lines += close_merged_rounds(repo, tasks, problems)
    if any(t.get("kind") == "review" and t.get("status") == "waiting:user" for _, t in tasks):
        if me is None:
            data, err = h0_finished.gh("api", "user")
            me = data.get("login") if isinstance(data, dict) and not err else None
            if not me:
                problems.append(f"sync-gh: your GitHub login: gh {err or 'no login'}")
        lines += close_posted_reviews(ctx, repo, tasks, me, problems)
    return lines
