"""What on one of the user's PRs still waits for the user: the asks of others since the user's last word.

    pending(pr, cwd, bots, team)  {"state": OPEN|MERGED|CLOSED, "asks": [{"who", "kind", "at", "text"}], "ci": ci_of}
                      or None when GitHub can't be read

An ask is an unresolved review thread with a comment of someone else's since the user's last, or a review or PR comment by
someone else newer than the user's last comment, review or commit (one with another GitHub author is not
the user's answer), whatever the review's state. A thread's ask is its last comment that counts since the
user's last one, so a bot's reply that doesn't count leaves the person's ask above it.
An ask a finished round of the PR already read (`unread`) starts no other round and asks nothing more of the user.
Bots count only when the project's workflow trusts them (h0_workflow.bots) and their comment matches the
bot's `counts_when`; other bots never. An approving review is an ask only when it says something (its
body): "approved, but please …" still wants an answer or a fix. Each ask says whether its author is
`trusted` (the workflow's `team`, or a trusted bot): a round that starts by itself answers only those,
since a comment steers what the round does. A thread is trusted only when every comment in it since the
user's last one is.
"""
import datetime
import json
import os
import subprocess

import h0_workflow

QUERY = """query($o:String!,$r:String!,$n:Int!){viewer{login}repository(owner:$o,name:$r){pullRequest(number:$n){
state
reviewThreads(first:100){nodes{isResolved comments(last:100){nodes{author{__typename login} authorAssociation createdAt body}}}}
reviews(last:50){nodes{author{__typename login} authorAssociation state submittedAt body}}
comments(last:50){nodes{author{__typename login} authorAssociation createdAt body}}
own:commits(last:100){nodes{commit{committedDate author{user{login}}}}}
commits(last:1){nodes{commit{oid committedDate author{user{login}} statusCheckRollup{state contexts(first:100){nodes{__typename
... on CheckRun{name status conclusion detailsUrl} ... on StatusContext{context state targetUrl}}}}}}}}}}"""

RED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}


def _gh(args, cwd):
    """gh's JSON answer for the args run in cwd, or None when gh fails, times out or prints no JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], cwd=cwd, capture_output=True, text=True,
                           timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def _login(node):
    return ((node or {}).get("author") or {}).get("login") or ""


def _bot(node):
    """Whether the node's author is a bot: a GitHub Bot account, a [bot] login or a known CI account."""
    login = _login(node)
    return (((node or {}).get("author") or {}).get("__typename") == "Bot" or login.endswith("[bot]")
            or login.lower() in ("github-actions", "codecov", "dependabot"))


def _committer(commit, me):
    """Whether the commit is the user's: its author's GitHub login is me, or it has no GitHub login."""
    return (((commit.get("author") or {}).get("user") or {}).get("login") or me).lower() == me


def asks_of(pr, me, bots=(), team=()):
    """The asks in one PR's GraphQL answer (`pr` is repository.pullRequest)."""
    me = me.lower()
    mine = [c.get("createdAt") for c in (pr.get("comments") or {}).get("nodes") or [] if _login(c).lower() == me]
    mine += [r.get("submittedAt") for r in (pr.get("reviews") or {}).get("nodes") or [] if _login(r).lower() == me]
    commits = ((pr.get("own") or {}).get("nodes") or []) + ((pr.get("commits") or {}).get("nodes") or [])
    mine += [c["commit"].get("committedDate") for c in commits if c.get("commit") and _committer(c["commit"], me)]
    last = max(filter(None, mine), default="")
    out = []

    def ask(node):
        """(counts, trusted) for a comment, review or thread comment of someone else."""
        login = _login(node)
        if not login or login.lower() == me:
            return False, False
        if _bot(node):
            bot = h0_workflow.bot_of(bots, login)
            return bool(bot and h0_workflow.asks(bot, node.get("body"))), True
        return True, node.get("authorAssociation") in team

    for t in (pr.get("reviewThreads") or {}).get("nodes") or []:
        nodes = (t.get("comments") or {}).get("nodes") or []
        since = max((i + 1 for i, x in enumerate(nodes) if _login(x).lower() == me), default=0)
        new = [(x, *ask(x)) for x in nodes[since:]] if not t.get("isResolved") else []
        c = next((x for x, n, _ in reversed(new) if n), None)
        trusted = all(ok for _, n, ok in new if n)
        if c:
            out.append({"who": _login(c), "kind": "thread", "at": c.get("createdAt"), "text": (c.get("body") or "")[:200],
                        "trusted": trusted})
    for r in (pr.get("reviews") or {}).get("nodes") or []:
        who, at = _login(r), r.get("submittedAt") or ""
        counts, trusted = ask(r)
        if counts and at > last and (r.get("state") == "CHANGES_REQUESTED" or (r.get("body") or "").strip()):
            out.append({"who": who, "kind": f"review {r.get('state', '').lower()}", "at": at,
                        "text": (r.get("body") or "")[:200], "trusted": trusted})
    for c in (pr.get("comments") or {}).get("nodes") or []:
        who, at = _login(c), c.get("createdAt") or ""
        counts, trusted = ask(c)
        if counts and at > last:
            out.append({"who": who, "kind": "comment", "at": at, "text": (c.get("body") or "")[:200],
                        "trusted": trusted})
    return out


def unread(asks, since):
    """The asks newer than `since`, the local time a finished feedback round read the PR at (h0_tbase.round_read);
    all of them when since is None. An ask with no time stays."""
    if not since:
        return list(asks)
    seen = datetime.datetime.fromisoformat(since).astimezone()
    return [a for a in asks if not a.get("at")
            or datetime.datetime.fromisoformat(a["at"].replace("Z", "+00:00")).astimezone() > seen]


def ci_of(pr):
    """CI on the PR's head commit: {"head", "running": n, "failed": [{"name", "url"}]}; red once nothing runs and
    something failed."""
    commit = (((pr.get("commits") or {}).get("nodes") or [{}])[-1] or {}).get("commit") or {}
    nodes = ((commit.get("statusCheckRollup") or {}).get("contexts") or {}).get("nodes") or []
    running, failed = 0, []
    for n in nodes:
        if n.get("__typename") == "StatusContext":
            state, name, url = n.get("state"), n.get("context"), n.get("targetUrl")
            running += state in ("PENDING", "EXPECTED")
        else:
            state, name, url = n.get("conclusion"), n.get("name"), n.get("detailsUrl")
            running += n.get("status") != "COMPLETED"
        if state in RED:
            failed.append({"name": name, "url": url})
    return {"head": commit.get("oid"), "running": running, "failed": failed}


def ci_red(ci):
    """CI on the head finished and something failed."""
    return bool(ci and ci.get("head") and not ci.get("running") and ci.get("failed"))


def pending(pr, cwd, bots=(), team=()):
    """What on PR pr still waits for the user, read from GitHub in cwd (see the module docstring).
    None when the repo or the PR can't be read."""
    repo = _gh(["repo", "view", "--json", "nameWithOwner"], cwd)
    if not repo:
        return None
    owner, name = repo["nameWithOwner"].split("/", 1)
    data = _gh(["api", "graphql", "-f", f"query={QUERY}", "-F", f"o={owner}", "-F", f"r={name}", "-F", f"n={pr}"], cwd)
    p = (((data or {}).get("data") or {}).get("repository") or {}).get("pullRequest")
    if not p:
        return None
    return {"state": p.get("state"), "asks": asks_of(p, data["data"]["viewer"]["login"], bots, team), "ci": ci_of(p)}


def pending_for(ctx):
    """pending(pr, cwd) with the project's trusted bots and team."""
    bots, team = h0_workflow.bots(ctx), h0_workflow.team(ctx)
    return lambda pr, cwd: pending(pr, cwd, bots, team)
