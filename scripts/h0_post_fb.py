"""The feedback round's bundle: reply drafts, the round's fix commits on top of the PR, and the user's go
(h0_post's kind feedback).

The replies stage writes TASK_DIR/post/post.json:
    {"schema": 1, "kind": "feedback",
     "summary": "<the review's body: what this round changed>",
     "replies": [{"thread": "thread-3", "body": "<reply>"}],
     "skips": [{"thread": "thread-4", "why": "<why no reply>"}],
     "pr_body": false}
and, with "pr_body": true, post/pr.md (the PR's new body). `{commit}` in any text becomes the pushed head's
short sha. prepare adds repo, pr, remote, pr_branch,
pr_head (the head the round started from), branch, prepared_head, prepared_at, feedback_commits ("keep",
for h0-desk), and each reply's GitHub thread (`node`, `reviewer`, `where`, `ask`, `bot`) from
snapshot/threads.md.

send --mode draft: push, then a pending review (summary as its body, each reply in its thread) that the
user submits on GitHub. --mode ready: the same review submitted as a comment. The push is a plain push
on the PR head the round started from; a PR that moved since refuses. The round's commits are pushed as they
are, each named for what it fixes: a bot's comment gets no reply, the commit is its answer.
"""

import datetime
import json
import os
import re

import h0_post as hp
import h0_workflow
from h0_tbase import Refused, editing, git, now, read

STEPS = ("commit", "push", "review", "replies", "submit", "pr_body", "stage")
THREAD_LINE = re.compile(r"^- (thread-\d+) · (\S+)(?: \(comment (\d+)\))? · ([^·]+) · ([^·]+) · (.+)$")


def threads(d):
    """{thread-n: {node, comment, reviewer, where, ask}} from the snapshot's open threads."""
    out = {}
    text = read(os.path.join(d, "snapshot"), "threads.md") or ""
    text = text.split("\n## Resolved", 1)[0]
    for ln in text.splitlines():
        m = THREAD_LINE.match(ln.strip())
        if m:
            out[m.group(1)] = {"node": m.group(2) if m.group(2).startswith("PRRT_") else None,
                               "comment": m.group(3), "reviewer": m.group(4).strip(),
                               "where": m.group(5).strip(), "ask": m.group(6).strip()}
    return out


def feedback_threads(d):
    """The thread-n ids feedback.md names, in thread order."""
    return sorted(set(re.findall(r"\bthread-\d+\b", read(d, "feedback.md") or "")),
                  key=lambda t: int(t.split("-")[1]))


def is_bot(login, bots=()):
    """True for a GitHub `[bot]` login or one the workflow lists as a bot."""
    return (login or "").endswith("[bot]") or h0_workflow.bot_of(bots, login) is not None


def prepare(ctx, d, task, post):
    """Fills post.json's GitHub fields: each reply's thread and bot flag, repo, PR, branches, the head the
    round started from and the prepared head; asks GitHub for the PR's branch when post.json has none."""
    st = hp.settings(ctx)
    res = task.get("resources") or {}
    known, bots = threads(d), h0_workflow.bots(ctx)
    for r in post.get("replies") or []:
        r.update({k: v for k, v in (known.get(r.get("thread")) or {}).items() if k not in r})
        r["bot"] = is_bot(r.get("reviewer"), bots)
    branch = res.get("branch")
    repo = hp.main_repo(d, task)
    pr_branch = post.get("pr_branch")
    if not pr_branch and st["repo"] and task.get("pr"):
        with __import__("contextlib").suppress(Refused):
            pr_branch = hp.gh("pr", "view", str(task["pr"]), "-R", st["repo"], "--json", "headRefName",
                              "-q", ".headRefName", cwd=repo)
    post.update({
        "kind": "feedback", "schema": post.get("schema", hp.SCHEMA), "repo": st["repo"], "pr": task.get("pr"),
        "remote": st["remote"], "pr_branch": pr_branch, "pr_head": res.get("start_sha") or res.get("head_sha"),
        "branch": branch,
        "feedback_commits": "keep",
        "prepared_head": hp.rev(repo, f"refs/heads/{branch}") if repo and branch else None,
        "prepared_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    return post


def reply_problems(d, post):
    """What is wrong with the replies: a thread in feedback.md with no reply or skip, an empty reply, or a
    reply with no GitHub thread to sit in."""
    out = []
    answered = {r.get("thread") for r in post.get("replies") or []} | {s.get("thread") for s in post.get("skips") or []}
    missing = [t for t in feedback_threads(d) if t not in answered]
    if missing:
        out.append("no reply or skip for " + ", ".join(missing))
    for r in post.get("replies") or []:
        if not (r.get("body") or "").strip():
            out.append(f"{r.get('thread')}: empty reply")
        elif not (r.get("node") or "").startswith("PRRT_"):
            out.append(f"{r.get('thread')}: no GitHub thread to reply in (answer it in the summary, or skip it)")
    return out


def problems(ctx, d, task, post, sent, in_stage=False):
    """Why the feedback bundle cannot be sent yet; empty when it can."""
    out = []
    if not task.get("pr"):
        out.append("the round has no PR (task.json pr)")
    if not post.get("prepared_head"):
        out.append("the bundle was never prepared (h0-post.py prepare)")
    if not post.get("pr_branch"):
        out.append("the PR's branch is unknown (post.json pr_branch)")
    if not post.get("pr_head"):
        out.append("the head the round started from is unknown (resources.head_sha)")
    out += reply_problems(d, post)
    if not (post.get("replies") or (post.get("summary") or "").strip()):
        out.append("nothing to post: no replies and no summary")
    if post.get("pr_body") and not (hp.read_text(os.path.join(hp.post_dir(d), "pr.md")) or "").strip():
        out.append("pr_body is set but post/pr.md is empty")
    if not in_stage and hp.dirty(hp.worktree_of(task)):
        out.append("the worktree has uncommitted changes: commit them (they are posted) or discard them")
    if not in_stage and task.get("status") in ("running", "done") and not sent.get("stage"):
        out.append(f"the round is {task['status']}")
    return out


def show_extra(d, post, sent, repo=None, head=None):
    """The feedback-specific part of the bundle for a page: summary, replies and skips with their threads,
    PR body flag and what this round committed on top of the PR."""
    known = threads(d)
    replies = [{**known.get(r.get("thread"), {}), **r} for r in post.get("replies") or []]
    skips = [{**known.get(s.get("thread"), {}), **s} for s in post.get("skips") or []]
    return {"kind": "feedback", "pr_number": post.get("pr"), "summary": post.get("summary") or "",
            "replies": replies, "skips": skips, "pr_body": bool(post.get("pr_body")),
            "feedback_commits": post.get("feedback_commits"), "pr_head": post.get("pr_head"),
            "round_diffstat": hp.shortstat(repo, post.get("pr_head"), head) if repo and head else "",
            "round_commits": hp.commits_between(repo, post.get("pr_head"), head) if repo and head else [],
            "review_url": (sent.get("review") or {}).get("url") if isinstance(sent.get("review"), dict) else None}


def fill(text, sha):
    """The text with `{commit}` replaced by the pushed head's short sha."""
    return (text or "").replace("{commit}", sha[:10]) if sha else (text or "")


class FeedbackSending:
    """Sends a feedback round step by step (push, review, replies, submit, PR body, stage), saving each step to
    sent.json so a rerun picks up where it stopped."""
    def __init__(self, ctx, d, task, mode, out):
        """Loads the bundle and what was already sent; the send mode is fixed once a review exists."""
        self.ctx, self.d, self.task, self.out = ctx, d, task, out
        self.post, _, _, self.sent = hp.load_bundle(d)
        if not self.sent.get("submit") and not self.sent.get("review"):
            self.sent["mode"] = mode
        self.path = os.path.join(hp.post_dir(d), "sent.json")
        self.repo = hp.main_repo(d, task)
        self.head = hp.rev(self.repo, f"refs/heads/{self.post['branch']}")

    def done(self, step, value):
        """Records a finished step in sent.json and prints it."""
        self.sent[step] = value
        hp.write_json(self.path, self.sent)
        self.out(f"{step}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}")

    def gql(self, query, **variables):
        """Data of a GitHub GraphQL call; refuses when GitHub returns errors."""
        args = ["api", "graphql", "-f", f"query={query}"]
        for k, v in variables.items():
            args += ["-f", f"{k}={v}"]
        data = json.loads(hp.gh(*args, cwd=self.repo))
        if data.get("errors"):
            raise Refused("GitHub: " + "; ".join(e.get("message", "?") for e in data["errors"]))
        return data["data"]

    def commit(self):
        """The round's head: the branch as it is, no new commit."""
        return self.head

    def push(self):
        """Pushes the round's head to the PR branch; refuses when the PR moved since the round started."""
        p, head = self.post, self.sent["commit"]
        remote = git("ls-remote", p["remote"], f"refs/heads/{p['pr_branch']}", cwd=self.repo).stdout.split()
        now_head = remote[0] if remote else None
        if now_head == head:
            return f"nothing to push: {p['remote']}/{p['pr_branch']} is already at {head[:10]}"
        if now_head != p["pr_head"]:
            raise Refused(f"the PR moved since this round started ({(now_head or 'gone')[:10]}, not "
                          f"{p['pr_head'][:10]}): run the round again on the new head")
        hp.run(["git", "push", p["remote"], f"{head}:refs/heads/{p['pr_branch']}"], cwd=self.repo)
        return f"{p['remote']}/{p['pr_branch']}"

    def preflight(self):
        """The PR's node id; refuses while the user has a pending review there (GitHub allows one)."""
        owner, name = self.post["repo"].split("/", 1)
        q = ("query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p){id "
             "reviews(states:PENDING,first:5){nodes{id author{login} viewerDidAuthor}}}}}")
        args = ["api", "graphql", "-f", f"query={q}", "-f", f"o={owner}", "-f", f"n={name}", "-F", f"p={self.post['pr']}"]
        data = json.loads(hp.gh(*args, cwd=self.repo))["data"]["repository"]["pullRequest"]
        if any(n.get("viewerDidAuthor") for n in data["reviews"]["nodes"]):
            raise Refused("you already have a pending review on this PR: submit or delete it on GitHub first")
        return data["id"]

    def review(self):
        """Opens a pending review on the pushed head with the summary as its body."""
        m = ("mutation($pr:ID!,$c:GitObjectID!,$b:String!){addPullRequestReview(input:{pullRequestId:$pr,"
             "commitOID:$c,body:$b}){pullRequestReview{id url}}}")
        r = self.gql(m, pr=self.pr_id, c=self.sent["commit"], b=fill(self.post.get("summary"), self.sent["commit"]))
        return r["addPullRequestReview"]["pullRequestReview"]

    def replies(self):
        """Replies in each thread inside the pending review, saving each reply as it goes; returns the threads
        replied to."""
        done = dict(self.sent.get("replies_done") or {})
        m = ("mutation($r:ID!,$t:ID!,$b:String!){addPullRequestReviewThreadReply(input:{pullRequestReviewId:$r,"
             "pullRequestReviewThreadId:$t,body:$b}){comment{id}}}")
        for r in self.post.get("replies") or []:
            if r["thread"] in done:
                continue
            c = self.gql(m, r=self.sent["review"]["id"], t=r["node"], b=fill(r["body"], self.sent["commit"]))
            done[r["thread"]] = c["addPullRequestReviewThreadReply"]["comment"]["id"]
            self.sent["replies_done"] = done
            hp.write_json(self.path, self.sent)
        return sorted(done)

    def submit(self):
        """Submits the review as a comment; in draft mode leaves it pending for the user."""
        if self.sent["mode"] == "draft":
            return "left pending: submit it on GitHub"
        m = ("mutation($r:ID!){submitPullRequestReview(input:{pullRequestReviewId:$r,event:COMMENT})"
             "{pullRequestReview{url}}}")
        return self.gql(m, r=self.sent["review"]["id"])["submitPullRequestReview"]["pullRequestReview"]["url"]

    def pr_body(self):
        """Replaces the PR description with post/pr.md when the bundle asks for it."""
        if not self.post.get("pr_body"):
            return "unchanged"
        path = os.path.join(hp.post_dir(self.d), "pr.md")
        hp.gh("pr", "edit", str(self.post["pr"]), "-R", self.post["repo"], "--body-file", path, cwd=self.repo)
        return "updated"

    def stage(self):
        """Marks the task done with a `sent` history entry."""
        with editing(self.d) as task:
            t = now()
            task["history"].append({"stage": "sent", "mode": "interactive", "run": None, "start": t, "end": t,
                                    "outcome": "done", "notes": f"replies sent from the bundle ({self.sent['mode']})",
                                    "h0": None, "artifacts": {}})
            task["status"] = "done"
            task["block"] = None
        self.sent["sent_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        return "done"

    def run(self):
        """Runs every step not yet in sent.json, then logs the send once; returns sent.json's content."""
        if not self.sent.get("started_at"):
            self.sent["started_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            self.sent["edits"] = edits(self.d, self.post, self.repo, self.head)
            hp.write_json(self.path, self.sent)
        if hp.stale_commit(self.sent, self.head):
            del self.sent["commit"]
        if "review" not in self.sent:
            self.pr_id = self.preflight()
        for step in STEPS:
            if step not in self.sent:
                self.done(step, getattr(self, step)())
        if not self.sent.get("logged"):
            hp.log_send(self.ctx, self.task, self.sent, kind="feedback")
            self.sent["logged"] = True
            hp.write_json(self.path, self.sent)
        return self.sent


def edits(d, post, repo, head):
    """What the user changed after prepare: replies and summary (lines), skips, commits added."""
    draft = hp.read_json(os.path.join(hp.post_dir(d), ".draft", "post.json")) or {}
    before = {r.get("thread"): r.get("body") for r in draft.get("replies") or []}
    out = {"summary": hp.lines_changed(draft.get("summary"), post.get("summary"))}
    for r in post.get("replies") or []:
        n = hp.lines_changed(before.get(r.get("thread")), r.get("body"))
        if n:
            out[r["thread"]] = n
    out["skips"] = sorted(s.get("thread") for s in draft.get("skips") or []) != \
        sorted(s.get("thread") for s in post.get("skips") or [])
    added = hp.commits_between(repo, post.get("prepared_head"), head)
    out["commits_added"] = len(added)
    out["code_shortstat"] = hp.shortstat(repo, post.get("prepared_head"), head) if added else ""
    return out
