"""What the queue sends by itself when a run finishes: only with the project's auto_push switch on, or the
PR on auto by itself (h0_qitem: an item's own on or off beats the project's switch).

    queue/stages.json  "auto_push": {"reviews": false, "code": false}   (both off by default)

reviews on:  a finished review task (kind review) is posted on the PR as a submitted review: the
             verdict from report.md (approve, request changes, comment), the summary and inline comments
             from pr-comments.md. An inline comment on a line outside the PR's diff goes into the body.
             Not posted when the PR moved past the reviewed head, is closed, is the user's own, comes
             from a fork or from someone without access to the repo, or the user has a pending review.
reviews off: the review stays local (report.md, pr-comments.md), nothing is posted, not even pending.
code on:     a finished feedback round on the user's PR is pushed and its replies posted as a submitted
             review (h0-post.py send --mode ready), only when every open ask comes from someone with
             access to the repo. New changes (kind change) are never sent by the queue.
code off:    the round still fixes and drafts replies; nothing is pushed, not even pending.

Queue agents never reach GitHub themselves (queue_guard.py); this module, run by the queue process after a
run, is the only place the queue sends from. Every send or refusal goes to queue/auto.jsonl; what was
posted is kept in queue/auto-sent.json (task@head, and pr<N>@head for review by hand), so the queue never
posts the same review twice, and neither does the user's `review` command.
"""

import datetime
import glob
import json
import os
import re
import subprocess

import h0_post
import h0_prfeedback
import h0_qitem
import h0_tbase
import h0_workflow
from h0_qbase import load_config, qdir, read_json, write_json

KEYS = ("reviews", "code")
EVENTS = {"approve": "APPROVE", "request changes": "REQUEST_CHANGES", "comment": "COMMENT"}
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


class NotSent(Exception):
    pass


def settings(ctx):
    """Which kinds the project's auto_push sends by itself: {"reviews": bool, "code": bool}."""
    on = load_config(ctx).get("auto_push") or {}
    return {k: bool(on.get(k)) for k in KEYS}



def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _record(ctx, entry):
    """Appends the entry, stamped with the time, to the queue's auto.jsonl."""
    with open(qdir(ctx, "auto.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(entry, at=_now()), ensure_ascii=False) + "\n")


def gh(args, cwd, stdin=None):
    """gh's JSON answer for the args run in cwd (None for empty output).
    Raises NotSent when gh fails, times out or prints something that is not JSON."""
    try:
        r = subprocess.run([os.environ.get("H0_GH", "gh"), *args], cwd=cwd, input=stdin, capture_output=True,
                           text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NotSent(f"gh failed: {e}") from e
    if r.returncode:
        raise NotSent(f"gh {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    try:
        return json.loads(r.stdout) if r.stdout.strip() else None
    except json.JSONDecodeError as e:
        raise NotSent(f"gh {' '.join(args[:2])}: not JSON") from e


def review_out(ctx, d, n):
    """The folder the task's last finished review run wrote its report to: under reviews/pr<n>, nowhere else."""
    root = os.path.realpath(os.path.join(ctx, "reviews", f"pr{n}"))
    for res in sorted(glob.glob(os.path.join(d, "runs", "*", "result.json")), reverse=True):
        r = read_json(res) or {}
        if r.get("outcome") == "done" and r.get("out"):
            out = os.path.realpath(os.path.join(ctx, r["out"]))
            if out != root and not out.startswith(root + os.sep):
                raise NotSent(f"the review's out folder {r['out']} is not under reviews/pr{n}")
            return out
    raise NotSent("no finished review run with an out folder")


def trusted_pr(pr, n, team):
    """Refuses a PR from a fork or from someone without access to the repo: its text could steer what is sent."""
    head_repo = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
    if head_repo != ((pr.get("base") or {}).get("repo") or {}).get("full_name"):
        raise NotSent(f"PR #{n} comes from a fork: left for you")
    if pr.get("author_association") not in team:
        raise NotSent(f"PR #{n} is by someone without access to the repo: left for you")


def sent_before(ctx, key):
    """Whether a review under this key (a task id or pr<N>, @ reviewed head) was already posted."""
    return key in (read_json(qdir(ctx, "auto-sent.json"), {}) or {})


def review_sent(ctx, n, reviewed):
    """Whether the review of PR n at the reviewed head was already posted, by the queue (review-<N>) or by hand."""
    return sent_before(ctx, f"review-{n}@{reviewed}") or sent_before(ctx, f"pr{n}@{reviewed}")


def mark_sent(ctx, key, sent):
    """Records in auto-sent.json what was posted under the key, so it is never posted twice."""
    path = qdir(ctx, "auto-sent.json")
    done = read_json(path, {}) or {}
    done[key] = sent
    write_json(path, done)


def _fence(ln, fence):
    """The fence open after line ln, given the one open before it (None outside fenced code)."""
    m = FENCE.match(ln)
    if not m:
        return fence
    if fence is None:
        return m.group(1)
    mark = m.group(1)
    return None if mark[0] == fence[0] and len(mark) >= len(fence) and not ln[m.end():].strip() else fence


def blocks(md, mark, fences=True):
    """[(heading, text)] for each line starting with mark outside fenced code; its text runs to the next such line,
    so a heading in a fenced example ends nothing. A fence that never closes makes every fence count as text, so it
    can't fold the headings after it into one block."""
    out, cur, fence = [], None, None
    for ln in md.splitlines():
        if fence is None and ln.startswith(mark):
            cur = [ln[len(mark):], []]
            out.append(cur)
            continue
        fence = _fence(ln, fence) if fences else None
        if cur:
            cur[1].append(ln)
    if fence is not None:
        return blocks(md, mark, fences=False)
    return [(h, "\n".join(text).strip()) for h, text in out]


def section(md, title):
    """The text under a markdown `## title` heading, up to the next one; "" when there is none."""
    return next((text for h, text in blocks(md, "## ") if h.strip() == title), "")


def parse(out):
    """(reviewed head prefix, event, body, [{path, line, end, body}]) from a review's report and comments."""
    try:
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            report = f.read()
        with open(os.path.join(out, "pr-comments.md"), encoding="utf-8") as f:
            comments = f.read()
    except OSError as e:
        raise NotSent(f"review files missing: {e}") from e
    head = re.search(r"^Head ([0-9a-f]{7,40})\b", report, re.MULTILINE)
    verdict = re.search(r"^## Verdict\s*\n\*\*([^*]+)\*\*", report, re.MULTILINE)
    if not head or not verdict or verdict.group(1).strip().lower() not in EVENTS:
        raise NotSent("report.md has no Head line or no Approve / Request changes / Comment verdict")
    body = section(comments, "Review summary comment")
    inline = []
    for heading, text in blocks(section(comments, "Inline comments"), "### "):
        at = re.match(r"(?:\d+\.\s+|[A-Z]+-\d+\s+)?`?([^\s`]+)`?\s+L(\d+)(?:-(\d+))?\b", heading)
        if not at:
            raise NotSent(f"pr-comments.md heading without <path> L<line>: {heading[:80]!r}: left for you")
        if text:
            inline.append({"path": at.group(1), "line": int(at.group(2)),
                           "end": int(at.group(3)) if at.group(3) else None, "body": text})
    return head.group(1), EVENTS[verdict.group(1).strip().lower()], body, inline


def right_lines(patch):
    """The new-side line numbers a review comment can sit on in one file's patch."""
    lines, n = set(), None
    for ln in (patch or "").splitlines():
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", ln)
        if m:
            n = int(m.group(1))
        elif n is not None and ln[:1] in (" ", "+"):
            lines.add(n)
            n += 1
    return lines


def payload(head_sha, event, body, inline, files):
    """(GitHub review payload, count of comments moved into the body) for the PR's changed files.
    An inline comment outside the diff goes into the body; a range that crosses two of the file's
    hunks goes on its end line (GitHub refuses a range over a hunk boundary); refuses a non-approval
    with nothing to say."""
    ok = {f["filename"]: right_lines(f.get("patch")) for f in files}
    comments, rest = [], []
    for c in inline:
        on = ok.get(c["path"], set())
        start, end = c["line"], c["end"] or c["line"]
        if start < end and all(l in on for l in range(start, end + 1)):
            comments.append({"path": c["path"], "start_line": start, "start_side": "RIGHT", "line": end,
                             "side": "RIGHT", "body": c["body"]})
        elif end in on or start in on:
            comments.append({"path": c["path"], "line": end if end in on else start, "side": "RIGHT",
                             "body": c["body"]})
        else:
            rest.append(c)
    if rest:
        body = (body + "\n\n" if body else "") + "\n\n".join(
            f"`{c['path']}` L{c['line']}{'-' + str(c['end']) if c['end'] else ''}:\n\n{c['body']}" for c in rest)
    if event != "APPROVE" and not body.strip() and not comments:
        raise NotSent("nothing to post: no summary and no comments")
    return {"commit_id": head_sha, "event": event, "body": body, "comments": comments}, len(rest)


def _checked_pr(n, reviewed, main, gh, own_ok=False, team=None):
    """(PR head, my login) once the PR is open, at the reviewed head and has no pending review of mine."""
    me = (gh(["api", "user"], main) or {}).get("login", "").lower()
    pr = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}"], main) or {}
    head = (pr.get("head") or {}).get("sha") or ""
    if pr.get("state") != "open":
        raise NotSent(f"PR #{n} is {pr.get('state')}")
    if not own_ok and (pr.get("user") or {}).get("login", "").lower() == me:
        raise NotSent(f"PR #{n} is your own")
    if team is not None:
        trusted_pr(pr, n, team)
    if not head.startswith(reviewed):
        raise NotSent(f"PR #{n} moved to {head[:10]} after the review of {reviewed[:10]}: the next round reviews it")
    pages = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}/reviews?per_page=100", "--paginate", "--slurp"], main)
    if any((r.get("user") or {}).get("login", "").lower() == me and r.get("state") == "PENDING"
           for page in pages or [] for r in page):
        raise NotSent(f"you have a pending review on PR #{n}: submit or delete it first")
    return head


def _post(n, head, event, body, inline, main, gh, pending=False):
    """Posts the review to PR n on GitHub (as a pending one when asked) and returns what was sent."""
    files = gh(["api", f"repos/{{owner}}/{{repo}}/pulls/{n}/files?per_page=100", "--paginate", "--slurp"], main)
    data, moved = payload(head, event, body, inline, [f for page in files or [] for f in page])
    if pending:
        del data["event"]
    got = gh(["api", "-X", "POST", f"repos/{{owner}}/{{repo}}/pulls/{n}/reviews", "--input", "-"], main,
             stdin=json.dumps(data)) or {}
    return {"sent_at": _now(), "event": "PENDING" if pending else event, "review_id": got.get("id"),
            "url": got.get("html_url"), "head": head, "inline": len(data["comments"]), "in_body": moved,
            "pr": {"number": n}}


def _said(n, sent):
    """The one-line message for the user about a posted review."""
    moved = sent["in_body"]
    what = "pending review (submit it on GitHub)" if sent["event"] == "PENDING" else \
        f"review: {sent['event'].lower().replace('_', ' ')}"
    return f"posted {what} on PR #{n}, {sent['inline']} inline" + (
        f", {moved} in the body (lines outside the diff)" if moved else "") + (f": {sent['url']}" if sent["url"] else "")


def post_review(ctx, task, main, gh=gh):
    """Posts the task's last finished review to its PR on GitHub and returns a line saying what went out.
    Raises NotSent when it was posted before, the PR moved or isn't open or trusted, or the report is unusable."""
    n = task.get("pr")
    if not n:
        raise NotSent("review task without a PR")
    out = review_out(ctx, h0_tbase.task_dir(ctx, task["id"]), n)
    reviewed, event, body, inline = parse(out)
    key = f"{task['id']}@{reviewed}"
    if sent_before(ctx, key) or review_sent(ctx, n, reviewed):
        raise NotSent(f"already posted the review of {reviewed[:10]}")
    head = _checked_pr(n, reviewed, main, gh, team=h0_workflow.team(ctx))
    sent = dict(_post(n, head, event, body, inline, main, gh), mode="auto")
    mark_sent(ctx, key, sent)
    h0_post.log_send(ctx, task, sent, kind="review")
    return _said(n, sent)


def newest_review(ctx, n):
    """The newest review folder of PR n: reviews/pr<n>/r<K> with the highest K, else reviews/pr<n>."""
    root = os.path.join(ctx, "reviews", f"pr{n}")
    rounds = sorted((int(m.group(1)), p) for p in glob.glob(os.path.join(root, "r*"))
                    if (m := re.fullmatch(r"r(\d+)", os.path.basename(p))) and os.path.isfile(os.path.join(p, "report.md")))
    if rounds:
        return rounds[-1][1]
    if os.path.isfile(os.path.join(root, "report.md")):
        return root
    raise NotSent(f"no review of PR #{n} under {root}")


def post_by_hand(ctx, n, mode, out=None, gh=gh):
    """The user's go on a review they walked: report.md's verdict and pr-comments.md posted on PR n, as a pending
    review they submit on GitHub (draft) or submitted (ready), the submitted one only once. Never inside a
    queue stage."""
    if os.environ.get("H0_RUN") or os.environ.get("H0_STAGE") or os.environ.get("H0_QUEUE") == "1":
        raise NotSent("posting a review is the user's go: it never runs inside a queue stage")
    if mode not in ("draft", "ready"):
        raise NotSent("mode is draft or ready")
    out = out or newest_review(ctx, n)
    reviewed, event, body, inline = parse(out)
    key = f"pr{n}@{reviewed}"
    if mode == "ready" and review_sent(ctx, n, reviewed):
        raise NotSent(f"already posted the review of {reviewed[:10]}")
    main = os.path.dirname(os.path.abspath(ctx))
    head = _checked_pr(n, reviewed, main, gh, own_ok=True)
    sent = dict(_post(n, head, event, body, inline, main, gh, pending=mode == "draft"), mode=mode)
    if mode == "ready":
        mark_sent(ctx, key, sent)
    h0_post.log_send(ctx, {"id": f"pr{n}", "pr": n}, sent, kind="review")
    return _said(n, sent)


def send_feedback(ctx, task, pending=None):
    """Only when every open ask on the PR comes from the team or a trusted bot (the project's workflow)."""
    got = (pending or h0_prfeedback.pending_for(ctx))(task.get("pr"), os.path.dirname(ctx))
    if not got:
        raise NotSent(f"PR #{task.get('pr')}: could not read who asked what")
    if got.get("state") != "OPEN":
        raise NotSent(f"PR #{task.get('pr')} is {str(got.get('state')).lower()}: nothing pushed or posted")
    outside = sorted({a["who"] for a in got.get("asks") or [] if a.get("trusted") is not True})
    if outside:
        raise NotSent(f"PR #{task.get('pr')}: {', '.join(outside)} (no access to the repo) asked something: left for you")
    lines = []
    h0_post.send(ctx, task["id"], "ready", out=lines.append)
    return f"pushed and posted replies on PR #{task.get('pr')}" + (f" ({lines[-1]})" if lines else "")


def after_run(ctx, task, log, gh=gh, at_start=None):
    """Send what a finished run left, when the project's switch for it is on, now and when the run started
    (a run can't turn a switch on for itself). Never raises."""
    if task.get("stage") != task.get("target"):
        return None
    now = settings(ctx)
    on = {k: now[k] and (at_start or {}).get(k, False) for k in KEYS} if at_start is not None else now
    what = task.get("kind")
    if what not in ("review", "feedback"):
        return None
    items_then = (at_start or {}).get("items") or {} if at_start is not None else None
    if not h0_qitem.may_send(ctx, task.get("pr"), on[h0_qitem.SEND[what]], items_then):
        return None
    try:
        text = post_review(ctx, task, os.path.dirname(ctx), gh=gh) if what == "review" else send_feedback(ctx, task)
        _record(ctx, {"kind": "sent", "task": task["id"], "pr": task.get("pr"), "text": text})
        log("auto-send", f"{task['id']}: {text}")
        return text
    except (NotSent, h0_post.Refused) as e:
        text = f"not sent: {e}"
    except Exception as e:  # noqa: BLE001 - a send problem never stops the queue
        text = f"not sent ({type(e).__name__}): {e}"
    _record(ctx, {"kind": "note", "task": task["id"], "text": f"PR #{task.get('pr')} {text}"})
    log("auto-send", f"{task['id']}: {text}")
    return None
