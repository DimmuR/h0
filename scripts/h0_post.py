"""Post a finished change task: the bundle the handover prepares, what h0-desk shows of it, and the user's one go.

    prepare <id>                 run by the handover stage after it wrote post/: fills post.json from the
                                 profile, keeps h0's drafts for the edits log, records the branch head
    check <id>                   exit 0 when the bundle can be sent, else one problem a line
    show <id> [--json]           the bundle and its state (none, draft, ready, sent) for the desk
    current <change id>          show's JSON for what to act on now: the newest unsent feedback round's
                                 bundle (kind feedback, h0_post_fb), else the change's own
    send <id> --mode draft|ready the user's go: issue, commit (squashed per `pr_commits`, the
                                 changelog entries given the issue's number), push, PR, the
                                 after-comments, stage pr-posted; resumable, each step once (a commit
                                 not pushed yet is made again when the branch moved since)
    ready <repo> <number>        the user's go to take their draft PR out of draft (`gh pr ready`)
    review <pr> --mode draft|ready [--out DIR]
                                 the user's go on someone's PR they reviewed: the newest reviews/pr<N>/
                                 report's verdict, summary and inline comments (pr-comments.md) as a
                                 pending review they submit on GitHub (draft) or submitted (ready)
    log [--days N]               the edits log: what the user changed between prepare and send

The bundle, TASK_DIR/post/:
    post.json   {"schema": 1, "pr_branch", "commit_message", "issue": {"title", "labels"} | null,
                 "pr": {"title", "labels"}}; prepare adds repo, base, base_sha, branch, assignee,
                 after_comments, issue_wanted, prepared_head, prepared_at
    issue.md    the issue's body (when the project opens issues)
    pr.md       the PR's body; `{issue}` stands for the issue's number until send
    .draft/     h0's versions as prepared (edits log)
    sent.json   what send did, step by step (a second send resumes after the last done step)

Project settings (profile yaml `post:`): `issue` (default true: an issue first, the PR closes it),
`assignee` (default "@me"), `after_comments` (default []), `base` (default: `default_base` without
its remote), `changelog` ({"files": glob of a new entry, "issue_key": its issue field (default
issue_number), "prefix": file name prefix with {issue}, e.g. "{issue}_"}): the change must add an entry
(or post.json says why not in `no_changelog`), and an entry without an issue number gets the issue's
(the new one, else the task's) at send, renamed with the prefix. Commits: `pr_commits` squash makes one
commit from the branch's tree on its base, anything else pushes the branch as it is (plus a commit
for the changelog number when one was filled in). Nothing here runs inside a queue stage: send and ready
refuse when H0_RUN or H0_STAGE is set (GitHub writes are the user's, profile "Writes to GitHub").
"""

import argparse
import contextlib
import datetime
import difflib
import fcntl
import fnmatch
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_workflow
from h0_tbase import NotFound, Refused, find_ctx, git, load, open_questions, profile_conf, read, task_dir

SCHEMA = 1
PLAIN = "In plain words"
RISKS = "Biggest risks"
BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
STEPS = ("issue", "commit", "push", "pr", "after", "stage")
SEND_LOCK = ".send.lock"


def gh_bin():
    """The gh command to run: H0_GH when set, else gh."""
    return os.environ.get("H0_GH") or "gh"


def post_dir(d):
    return os.path.join(d, "post")


def read_json(path):
    """The JSON in path, or None when the file is missing or unreadable."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    """Writes data as JSON to path atomically (temp file, then rename), creating its folder."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def read_text(path):
    """The file's text, or None when it can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def write_text(path, text):
    """Writes text to path, creating its folder."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main_repo(d, task):
    """The project's main checkout: created.txt's `main:` line, else the folder above _h0_context."""
    for line in (read(d, "created.txt") or "").splitlines():
        if line.startswith("main:"):
            return line.split(":", 1)[1].strip()
    ctx = find_ctx(d)
    return os.path.dirname(ctx) if ctx else None


def settings(ctx):
    """The profile's post settings with defaults filled in: repo, remote, base branch without the remote, squash,
    issue wanted, assignee, after-comments, whether the project uses PRs, changelog rules (None when unset)."""
    conf = profile_conf(ctx)
    post = conf.get("post") or {}
    base = post.get("base") or str(conf.get("default_base") or "origin/main")
    remote = conf.get("pr_remote") or "origin"
    if base.startswith(remote + "/"):
        base = base[len(remote) + 1:]
    tracker = conf.get("tracker") or {}
    return {
        "repo": tracker.get("repo"),
        "remote": remote,
        "base": base,
        "squash": conf.get("pr_commits") == "squash",
        "issue_wanted": post.get("issue", True) is not False,
        "assignee": post.get("assignee", "@me"),
        "after_comments": list(post.get("after_comments") or []),
        "uses_prs": h0_workflow.prs(ctx),
        "changelog": post.get("changelog") if isinstance(post.get("changelog"), dict)
        and post["changelog"].get("files") else None,
    }


def changelog_added(repo, conf, a, b):
    """New changelog entries between commits a and b (paths)."""
    r = git("diff", "--name-only", "-z", "--diff-filter=A", f"{a}..{b}", cwd=repo)
    return [f for f in r.stdout.split("\0") if f and fnmatch.fnmatch(f, conf["files"])]


def changelog_fixes(repo, conf, a, b, number):
    """[(old path, new path, new text)] for each new entry of a..b without an issue number."""
    key = conf.get("issue_key") or "issue_number"
    prefix = (conf.get("prefix") or "").replace("{issue}", str(number))
    out = []
    for f in changelog_added(repo, conf, a, b):
        try:
            data = json.loads(git("show", f"{b}:{f}", cwd=repo).stdout)
        except ValueError:
            continue
        if not isinstance(data, dict) or data.get(key):
            continue
        data[key] = number
        name = os.path.basename(f)
        new = f if not prefix or re.match(r"\d+_", name) else os.path.join(os.path.dirname(f), prefix + name)
        out.append((f, new, json.dumps(data, indent=4, ensure_ascii=False) + "\n"))
    return out


def tree_with(repo, head, fixes):
    """The tree of head with each fix applied (old path removed, new text at the new path)."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(tmp, "index"))

        def g(*args, text=None):
            """Runs git against the temporary index; its stripped output, raising when git fails."""
            return subprocess.run(["git", *args], cwd=repo, env=env, input=text, capture_output=True,
                                  text=True, check=True).stdout.strip()
        g("read-tree", head)
        for old, new, text in fixes:
            blob = g("hash-object", "-w", "--stdin", text=text)
            g("update-index", "--force-remove", old)
            g("update-index", "--add", "--cacheinfo", f"100644,{blob},{new}")
        return g("write-tree")


def changelog_problems(st, d, task, post):
    """What the changelog rules stop: no new entry without `no_changelog`, or entries left without an issue number
    when no issue will be opened; [] when all is fine or the branch or base can't be read."""
    conf = st["changelog"]
    repo = main_repo(d, task)
    branch = (task.get("resources") or {}).get("branch")
    base = post.get("base_sha") or (task.get("resources") or {}).get("base_sha")
    head = rev(repo, f"refs/heads/{branch}") if conf and repo and branch else None
    if not head or not base or not rev(repo, base):
        return []
    if post.get("no_changelog") or changelog_added(repo, conf, base, head):
        if post.get("issue_wanted", st["issue_wanted"]) or task.get("issue"):
            return []
        key = conf.get("issue_key") or "issue_number"
        return [f"changelog entry {old} has no {key} and no issue will be opened: fill it in"
                for old, _, _ in changelog_fixes(repo, conf, base, head, 0)]
    return [f"the change adds no changelog entry ({conf['files']}): add one, or say why not in post.json no_changelog"]


def section(md, title):
    """The text under `## <title>` up to the next `## ` heading, stripped; '' when missing."""
    m = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", md or "", re.M | re.S)
    return m.group(1).strip() if m else ""


def risks(md):
    """The handover's biggest risks, each its bold headline and its `Do:` line; [] when none."""
    out = []
    for m in re.finditer(r"^- \*\*(.+?)\*\*[ \t]*$(.*?)(?=^- \*\*|\Z)", section(md, RISKS), re.MULTILINE | re.DOTALL):
        do = re.search(r"^\s*Do:\s*(.+)$", m.group(2), re.MULTILINE)
        out.append({"risk": m.group(1).strip(), "do": do.group(1).strip() if do else None})
    return out


def rev(repo, ref):
    """The commit sha ref resolves to in repo, or None."""
    r = git("rev-parse", "--verify", "--quiet", ref + "^{commit}", cwd=repo)
    return r.stdout.strip() if r.returncode == 0 else None


def fork_point(repo, post, head):
    """The commit the PR grows from: the merge base with the remote's base branch when the branch was
    rebased onto a newer one (it descends from the recorded base), else the recorded base."""
    base_sha = post.get("base_sha")
    remote_base = f"refs/remotes/{post.get('remote') or 'origin'}/{post.get('base')}"
    mb = git("merge-base", head, remote_base, cwd=repo) if head and post.get("base") else None
    mb = mb.stdout.strip() if mb is not None and mb.returncode == 0 else None
    if mb and base_sha and git("merge-base", "--is-ancestor", base_sha, mb, cwd=repo).returncode == 0:
        return mb
    return base_sha


def on_base(repo, post, head):
    """True when the commit the PR grows from is on the remote's base branch, so the PR carries only the branch's
    own commits."""
    remote_base = rev(repo, f"refs/remotes/{post.get('remote') or 'origin'}/{post.get('base')}")
    below = fork_point(repo, post, head)
    return bool(remote_base and below) and git("merge-base", "--is-ancestor", below, remote_base,
                                               cwd=repo).returncode == 0


def worktree_of(task):
    """The task's worktree while it is on the task's branch (a feedback round may share its change's
    worktree, which another round can have switched to its own branch since)."""
    res = task.get("resources") or {}
    wt = res.get("worktree")
    if not wt or not os.path.isdir(wt):
        return None
    on = git("branch", "--show-current", cwd=wt)
    return wt if on.returncode or not res.get("branch") or on.stdout.strip() == res["branch"] else None


def dirty(wt):
    """True when the worktree has uncommitted changes to tracked files; False without a worktree."""
    if not wt:
        return False
    r = git("status", "--porcelain", "--untracked-files=no", cwd=wt)
    return r.returncode == 0 and bool(r.stdout.strip())


def commits_between(repo, a, b):
    """[{sha, subject}] of the commits in a..b; [] when either is missing or they are the same."""
    if not (a and b) or a == b:
        return []
    r = git("log", "--format=%H%x09%s", f"{a}..{b}", cwd=repo)
    return [dict(zip(("sha", "subject"), ln.split("\t", 1), strict=True)) for ln in r.stdout.splitlines() if "\t" in ln]


def shortstat(repo, a, b):
    """git's one-line diff summary between a and b; '' when either is missing."""
    if not (a and b):
        return ""
    return git("diff", "--shortstat", a, b, cwd=repo).stdout.strip()


def proof_files(d):
    """The task's proof media plus up to 12 screenshots of its last self-check round, each {path, label}."""
    out = []
    for pattern in ("proof/*.mp4", "proof/*.webm", "proof/*.png", "proof/*.gif"):
        out += sorted(glob.glob(os.path.join(d, pattern)))
    rounds = sorted(glob.glob(os.path.join(d, "self-check", "r*", "screens")),
                    key=lambda p: int(re.sub(r"\D", "", os.path.basename(os.path.dirname(p))) or 0))
    if rounds:
        out += sorted(glob.glob(os.path.join(rounds[-1], "*.png")))[:12]
    return [{"path": p, "label": os.path.relpath(p, d)} for p in out]


def stale_commit(sent, head):
    """True when sent.json records a commit that was never pushed and the branch has moved on since (the user
    committed after a stopped send): the next send makes its commit again from the branch as it is."""
    return bool(sent.get("commit") and head) and "push" not in sent and sent["commit"] != head


def load_bundle(d):
    """(post.json, issue.md, pr.md, sent.json) of the task's bundle: None for a missing file, {} without sent.json."""
    pd = post_dir(d)
    return read_json(os.path.join(pd, "post.json")), read_text(os.path.join(pd, "issue.md")), \
        read_text(os.path.join(pd, "pr.md")), read_json(os.path.join(pd, "sent.json")) or {}


def branch_problems(post, st):
    """What is wrong with the bundle's pr_branch: not a usable name, or the base branch itself."""
    out = []
    pr_branch = post.get("pr_branch") or ""
    if not BRANCH_RE.match(pr_branch) or ".." in pr_branch or pr_branch.endswith((".lock", "/")):
        out.append(f"post.json pr_branch {pr_branch!r} is not a usable branch name")
    if pr_branch == post.get("base", st["base"]):
        out.append(f"post.json pr_branch {pr_branch!r} is the base branch: the PR needs a branch of its own")
    return out


def text_problems(post, issue_md, pr_md, sent, st):
    """What is wrong in the bundle's own files: schema, branch name, commit message, titles, bodies, `{issue}`."""
    out = []
    if post.get("schema") != SCHEMA:
        out.append(f"post.json schema is {post.get('schema')!r}, expected {SCHEMA}")
    out += branch_problems(post, st)
    if not (post.get("commit_message") or "").strip() and st["squash"]:
        out.append("post.json has no commit_message (the project squashes)")
    if not ((post.get("pr") or {}).get("title") or "").strip():
        out.append("post.json pr.title is empty")
    if not (pr_md or "").strip():
        out.append("pr.md is missing or empty")
    if post.get("issue_wanted", st["issue_wanted"]) and not sent.get("issue"):
        if not ((post.get("issue") or {}).get("title") or "").strip():
            out.append("post.json issue.title is empty (the project opens an issue first)")
        if not (issue_md or "").strip():
            out.append("issue.md is missing or empty")
        if "{issue}" not in (pr_md or ""):
            out.append("pr.md does not say which issue it closes: put `{issue}` where the number goes")
    return out


def task_problems(d, task, post, sent, for_send, in_stage=False):
    """What in the task and its repo stops the send: branch or base unknown, history rewritten, never prepared,
    a PR already there, open blocking questions, and outside a stage its status or a dirty worktree."""
    out = []
    repo = main_repo(d, task)
    res = task.get("resources") or {}
    branch = res.get("branch")
    if not branch or not repo or not rev(repo, f"refs/heads/{branch}"):
        out.append(f"the task's branch {branch!r} is not in the main checkout")
    base_sha = post.get("base_sha") or res.get("base_sha")
    if not base_sha or not repo or not rev(repo, base_sha):
        out.append("the branch's base commit is unknown (resources.base_sha)")
    elif branch and rev(repo, f"refs/heads/{branch}") and git("merge-base", "--is-ancestor", base_sha,
                                                              f"refs/heads/{branch}", cwd=repo).returncode != 0:
        out.append("the branch no longer grows from its recorded base: its history was rewritten")
    elif task.get("parent") and not sent.get("push") and not on_base(repo, post, rev(repo, f"refs/heads/{branch}")):
        out.append(f"the change is stacked on {task['parent']}, whose commits are not on {post.get('remote')}/"
                   f"{post.get('base')} yet and would go into this PR: send that one first, and once it is merged "
                   "rebase this one onto the base branch")
    if not post.get("prepared_head"):
        out.append("the bundle was never prepared (h0-post.py prepare)")
    if task.get("pr") and not sent.get("pr"):
        out.append(f"the task already has PR #{task['pr']}")
    blocking = open_questions(read(d, "questions.md") or "")
    if blocking:
        out.append(f"{len(blocking)} blocking question(s) still open in questions.md")
    if not in_stage and (str(task.get("status", "")).startswith("blocked") or task.get("status") == "running"):
        out.append(f"the task is {task['status']}")
    if not in_stage and dirty(worktree_of(task)):
        out.append("the worktree has uncommitted changes: commit them (they are posted) or discard them")
    return out


def problems_of(ctx, d, task, for_send=False, in_stage=False):
    """What stops the bundle from being sent, plain lines; [] when it can go."""
    st = settings(ctx)
    if task["kind"] not in ("change", "feedback"):
        return ["only a change task or a feedback round is posted this way"]
    if not st["uses_prs"]:
        return ["this project has no pull requests (workflow prs: false)"]
    if st["remote"] == "none":
        return ["this checkout makes no PRs (pr_remote: none): bring the branch in by hand"]
    post, issue_md, pr_md, sent = load_bundle(d)
    out = [] if st["repo"] else ["the profile names no tracker repo (tracker.repo)"]
    if not in_stage and not shutil.which(gh_bin()):
        out.append(f"gh is not installed ({gh_bin()} not found): install it and run `gh auth login`")
    if post is None:
        return out + [f"no bundle yet: the {'replies' if task['kind'] == 'feedback' else 'handover'} stage writes post/"]
    if task["kind"] == "feedback":
        import h0_post_fb
        return out + h0_post_fb.problems(ctx, d, task, post, sent, in_stage)
    return out + text_problems(post, issue_md, pr_md, sent, st) + task_problems(d, task, post, sent, for_send, in_stage) \
        + ([] if sent.get("commit") and not stale_commit(sent, branch_head(d, task)) else
           changelog_problems(st, d, task, post))


def branch_head(d, task):
    """The sha the task's branch points at in the main checkout, or None."""
    repo, branch = main_repo(d, task), (task.get("resources") or {}).get("branch")
    return rev(repo, f"refs/heads/{branch}") if repo and branch else None


def state_of(ctx, d, task):
    """The bundle's state for the desk: sent, none, ready or draft."""
    post, _, _, sent = load_bundle(d)
    if sent.get("stage"):
        return "sent"
    if post is None:
        return "none"
    return "ready" if not problems_of(ctx, d, task) else "draft"


def prepare(ctx, task_id):
    """Fills post.json from the profile and the branch head, keeps h0's versions in post/.draft for the edits log,
    and returns what still stops the send. Refuses when the handover wrote no post.json."""
    d = task_dir(ctx, task_id)
    task = load(d)
    st = settings(ctx)
    pd = post_dir(d)
    post = read_json(os.path.join(pd, "post.json"))
    if post is None:
        raise Refused("no post/post.json: the handover writes it first")
    repo = main_repo(d, task)
    branch = (task.get("resources") or {}).get("branch")
    head = rev(repo, f"refs/heads/{branch}") if repo and branch else None
    post.update({
        "schema": post.get("schema", SCHEMA),
        "repo": st["repo"], "remote": st["remote"], "base": st["base"], "squash": st["squash"],
        "base_sha": (task.get("resources") or {}).get("base_sha"),
        "branch": branch, "assignee": st["assignee"], "after_comments": st["after_comments"],
        "issue_wanted": st["issue_wanted"] and not task.get("issue"), "prepared_head": head,
        "prepared_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    if task["kind"] == "feedback":
        import h0_post_fb
        post = h0_post_fb.prepare(ctx, d, task, post)
    elif not post["issue_wanted"]:
        post["issue"] = None
    write_json(os.path.join(pd, "post.json"), post)
    drafts = os.path.join(pd, ".draft")
    os.makedirs(drafts, exist_ok=True)
    for name in ("issue.md", "pr.md", "post.json"):
        text = read_text(os.path.join(pd, name))
        if text is not None:
            write_text(os.path.join(drafts, name), text)
    return problems_of(ctx, d, task, in_stage=True)


def show(ctx, task_id):
    """Everything the desk shows of a task's bundle: state, problems, warnings, texts, risks, proof, diffstat,
    file paths and how far a send got."""
    d = task_dir(ctx, task_id)
    task = load(d)
    post, issue_md, pr_md, sent = load_bundle(d)
    post = post or {}
    repo = main_repo(d, task)
    branch = (task.get("resources") or {}).get("branch")
    head = rev(repo, f"refs/heads/{branch}") if repo and branch else None
    base_sha = post.get("base_sha") or (task.get("resources") or {}).get("base_sha")
    wt = worktree_of(task)
    warnings = []
    after = commits_between(repo, post.get("prepared_head"), head) if post.get("prepared_head") else []
    if after and not sent.get("commit"):
        warnings.append(f"{len(after)} commit(s) after h0's checks: posted as they are, not re-tested by h0")
    if stale_commit(sent, head):
        warnings.append(f"{len(commits_between(repo, sent['commit'], head))} commit(s) after the stopped send: "
                        "the next send posts them too, not re-tested by h0")
    if not wt:
        warnings.append("the task's worktree is gone or now on another round's branch: Open in VS Code has nothing to open")
    issue = post.get("issue")
    pr = post.get("pr") if isinstance(post.get("pr"), dict) else {}
    handover = read(d, "handover.md") or ""
    extra = {"kind": task["kind"]}
    if task["kind"] == "feedback":
        import h0_post_fb
        extra = h0_post_fb.show_extra(d, post, sent, repo, head)
        handover = read(os.path.dirname(os.path.dirname(d)), "handover.md") or ""
    steps = __import__("h0_post_fb").STEPS if task["kind"] == "feedback" else STEPS
    return {**extra,
        "schema": SCHEMA,
        "task": task["id"],
        "title": task.get("title"),
        "state": state_of(ctx, d, task),
        "problems": problems_of(ctx, d, task),
        "warnings": warnings,
        "repo": post.get("repo"),
        "branch": branch,
        "pr_branch": post.get("pr_branch"),
        "base": post.get("base"),
        "worktree": wt,
        "head": head,
        "prepared_head": post.get("prepared_head"),
        "prepared_at": post.get("prepared_at"),
        "user_commits": after,
        "dirty": bool(wt and dirty(wt)),
        "squash": bool(post.get("squash")),
        "commit_message": post.get("commit_message"),
        "issue": None if not issue else {"title": issue.get("title"), "body": issue_md or "",
                                         "labels": issue.get("labels") or [],
                                         "assignees": [post.get("assignee")] if post.get("assignee") else []},
        "pr": {"title": pr.get("title"), "body": pr_md or "", "labels": pr.get("labels") or [],
               "assignees": [post.get("assignee")] if post.get("assignee") else []},
        "after_comments": post.get("after_comments") or [],
        "plain": section(handover, PLAIN),
        "risks": [] if task["kind"] == "feedback" else risks(handover),
        "proof": proof_files(d),
        "diffstat": shortstat(repo, fork_point(repo, {**post, "base_sha": base_sha}, head) if head else base_sha, head),
        "files": {"handover": os.path.join(d, "handover.md"), "post": os.path.join(post_dir(d), "post.json"),
                  "issue": os.path.join(post_dir(d), "issue.md"), "pr": os.path.join(post_dir(d), "pr.md")},
        "sent": sent or None,
        "mode": sent.get("mode"),
        "steps_done": [k for k in steps if k in sent],
    }


def current(ctx, task_id):
    """The bundle the user acts on now for a change: its newest feedback round that has a bundle not yet
    sent, else the change's own."""
    d = task_dir(ctx, task_id)
    task = load(d)
    if task["kind"] == "change":
        rounds = []
        for sub in glob.glob(os.path.join(d, "feedback", "*", "task.json")):
            fd = os.path.dirname(sub)
            if os.path.isfile(os.path.join(post_dir(fd), "post.json")) and \
                    not (read_json(os.path.join(post_dir(fd), "sent.json")) or {}).get("stage"):
                rounds.append((os.path.getmtime(os.path.join(post_dir(fd), "post.json")), load(fd)["id"]))
        if rounds:
            return show(ctx, max(rounds)[1])
    return show(ctx, task_id)


def run(cmd, cwd=None):
    """Runs cmd and returns its stripped output; raises Refused with the error output when it fails."""
    name = "gh" if cmd[0] == gh_bin() else os.path.basename(cmd[0])
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    except OSError as e:
        raise Refused(f"{' '.join([name, *cmd[1:3]])} failed: {e.strerror}: {cmd[0]}") from None
    if r.returncode != 0:
        raise Refused(f"{' '.join([name, *cmd[1:3]])} failed: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout.strip()


def gh(*args, cwd=None):
    return run([gh_bin(), *args], cwd=cwd)


def number_of(url):
    """The number at the end of a GitHub issue or PR URL, or None."""
    m = re.search(r"/(\d+)\s*$", url or "")
    return int(m.group(1)) if m else None


def lines_changed(a, b):
    """How many lines were added or removed between texts a and b."""
    a, b = (a or "").splitlines(), (b or "").splitlines()
    return sum(1 for ln in difflib.unified_diff(a, b, lineterm="", n=0)
               if ln[:1] in "+-" and not ln.startswith(("+++", "---")))


def edits(d, post, repo, head):
    """What the user changed after prepare: text lines per file, titles and labels, commits added."""
    pd = post_dir(d)
    drafts = os.path.join(pd, ".draft")
    out = {}
    for name in ("issue.md", "pr.md"):
        out[name] = lines_changed(read_text(os.path.join(drafts, name)), read_text(os.path.join(pd, name)))
    draft = read_json(os.path.join(drafts, "post.json")) or {}
    for part in ("issue", "pr"):
        a, b = draft.get(part) or {}, post.get(part) or {}
        out[f"{part}.title"] = (a.get("title") or "") != (b.get("title") or "")
        out[f"{part}.labels"] = sorted(a.get("labels") or []) != sorted(b.get("labels") or [])
    out["commit_message"] = (draft.get("commit_message") or "") != (post.get("commit_message") or "")
    added = commits_between(repo, post.get("prepared_head"), head)
    out["commits_added"] = len(added)
    out["code_shortstat"] = shortstat(repo, post.get("prepared_head"), head) if added else ""
    return out


class Sending:
    """One send: the bundle, what is done so far (sent.json), and each step that is not."""

    def __init__(self, ctx, d, task, mode, out):
        self.ctx, self.d, self.task, self.out = ctx, d, task, out
        self.post, self.issue_md, self.pr_md, self.sent = load_bundle(d)
        if not self.sent.get("pr"):
            self.sent["mode"] = mode
        self.path = os.path.join(post_dir(d), "sent.json")
        self.repo = main_repo(d, task)
        self.branch = self.post.get("branch") or task["resources"]["branch"]
        self.head = rev(self.repo, f"refs/heads/{self.branch}")
        self.wt = worktree_of(task)

    def done(self, step, value):
        """Records a finished step in sent.json and prints it."""
        self.sent[step] = value
        write_json(self.path, self.sent)
        self.out(f"{step}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}")

    def start(self):
        """Marks the send started once, recording what the user changed since prepare."""
        if not self.sent.get("started_at"):
            self.sent["started_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            self.sent["edits"] = edits(self.d, self.post, self.repo, self.head)
            write_json(self.path, self.sent)

    def commit(self):
        """The commit to push: the branch squashed onto its fork point, or the head plus a commit filling in changelog
        issue numbers, else the head itself. A new commit replaces the branch; the head before the first
        send stays at refs/h0/pre-post/<id>."""
        parent = fork_point(self.repo, self.post, self.head)
        conf = settings(self.ctx)["changelog"]
        number = (self.sent.get("issue") or {}).get("number") or self.task.get("issue")
        fixes = changelog_fixes(self.repo, conf, parent, self.head, number) if conf and number else []
        tree = tree_with(self.repo, self.head, fixes) if fixes else f"{self.head}^{{tree}}"
        if self.post.get("squash"):
            msg = self.post["commit_message"].strip() + "\n"
            sha = run(["git", "commit-tree", tree, "-p", parent, "-m", msg], cwd=self.repo)
        elif fixes:
            sha = run(["git", "commit-tree", tree, "-p", self.head, "-m", f"Changelog: issue #{number}\n"],
                      cwd=self.repo)
        else:
            return self.head
        if not rev(self.repo, f"refs/h0/pre-post/{self.task['id']}"):
            run(["git", "update-ref", f"refs/h0/pre-post/{self.task['id']}", self.head], cwd=self.repo)
        if self.wt:
            run(["git", "reset", "--keep", sha], cwd=self.wt)
        else:
            run(["git", "branch", "-f", self.branch, sha], cwd=self.repo)
        return sha

    def push(self):
        """Pushes the commit to the PR branch on the remote; returns <remote>/<branch>."""
        p = self.post
        run(["git", "push", p["remote"], f"{self.sent['commit']}:refs/heads/{p['pr_branch']}"], cwd=self.repo)
        return f"{p['remote']}/{p['pr_branch']}"

    def create(self, what, title, body, labels, extra=()):
        """Opens an issue or PR on GitHub with the bundle's assignee and the labels; returns {number, url}."""
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(body)
        args = [what, "create", "-R", self.post["repo"], *extra, "--title", title, "--body-file", f.name]
        if self.post.get("assignee"):
            args += ["--assignee", self.post["assignee"]]
        for label in labels or []:
            args += ["--label", label]
        try:
            url = gh(*args, cwd=self.repo).splitlines()[-1]
        finally:
            os.unlink(f.name)
        return {"number": number_of(url), "url": url}

    def issue(self):
        """Opens the bundle's issue; None when the project or the bundle wants none."""
        if not (self.post.get("issue_wanted") and self.post.get("issue")):
            return None
        i = self.post["issue"]
        return self.create("issue", i["title"], self.issue_md, i.get("labels"))

    def pr(self):
        """Opens the PR with the issue's number in place of `{issue}`, as a draft in draft mode."""
        issue_no = (self.sent.get("issue") or {}).get("number") or self.task.get("issue")
        body = self.pr_md.replace("#{issue}", f"#{issue_no}").replace("{issue}", f"#{issue_no}") if issue_no \
            else self.pr_md
        extra = ["--base", self.post["base"], "--head", self.post["pr_branch"]]
        if self.sent["mode"] == "draft":
            extra.append("--draft")
        return self.create("pr", self.post["pr"]["title"], body, self.post["pr"].get("labels"), extra)

    def after(self):
        """Posts the project's after-comments on the new PR, each once (sent.json after_posted counts the ones
        already on it, so a retry skips them); returns them."""
        for i, body in enumerate(self.post.get("after_comments") or []):
            if i < self.sent.get("after_posted", 0):
                continue
            gh("pr", "comment", str(self.sent["pr"]["number"]), "-R", self.post["repo"], "--body", body, cwd=self.repo)
            self.sent["after_posted"] = i + 1
            write_json(self.path, self.sent)
        return self.post.get("after_comments") or []

    def stage(self):
        """Moves the task to pr-posted with the new PR's number and stamps sent_at."""
        import h0_tlife
        h0_tlife.gh_stage(self.d, "pr-posted", pr=self.sent["pr"]["number"],
                          how=f"sent from the bundle ({self.sent['mode']})")
        self.sent["sent_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        return "pr-posted"

    def run(self):
        """Does each step not done yet, in order, then logs the send once; returns sent.json's content."""
        self.start()
        if stale_commit(self.sent, self.head):
            del self.sent["commit"]
        for step in STEPS:
            if step not in self.sent:
                self.done(step, getattr(self, step)())
        if not self.sent.get("logged"):
            log_send(self.ctx, self.task, self.sent)
            self.sent["logged"] = True
            write_json(self.path, self.sent)
        return self.sent


def send(ctx, task_id, mode, out=print):
    """The user's go: sends the bundle step by step, resuming after the last done step; returns what was sent.
    Refuses inside a queue stage, for an unknown mode, or while anything stops the bundle."""
    if os.environ.get("H0_RUN") or os.environ.get("H0_STAGE"):
        raise Refused("send is the user's go: it never runs inside a queue stage")
    if mode not in ("draft", "ready"):
        raise Refused("mode is draft or ready")
    d = task_dir(ctx, task_id)
    with sending_lock(d):
        task = load(d)
        probs = problems_of(ctx, d, task, for_send=True)
        if probs:
            raise Refused("not ready to send:\n- " + "\n- ".join(probs))
        if task["kind"] == "feedback":
            import h0_post_fb
            return h0_post_fb.FeedbackSending(ctx, d, task, mode, out).run()
        return Sending(ctx, d, task, mode, out).run()


@contextlib.contextmanager
def sending_lock(d):
    """Holds the task's send lock (TASK_DIR/.send.lock) for the block; refuses when another send of it holds it."""
    with open(os.path.join(d, SEND_LOCK), "a", encoding="utf-8") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another send of this task is running: wait for it, then look at what it did") from None
        try:
            yield
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def mark_ready(repo, number, out=print):
    """The user's go to take their draft PR out of draft (`gh pr ready`)."""
    if os.environ.get("H0_RUN") or os.environ.get("H0_STAGE"):
        raise Refused("marking a PR ready is the user's go: it never runs inside a queue stage")
    if not json.loads(gh("pr", "view", str(number), "-R", repo, "--json", "isDraft") or "{}").get("isDraft"):
        out(f"PR #{number} is already ready for review")
        return False
    gh("pr", "ready", str(number), "-R", repo)
    out(f"PR #{number} is ready for review")
    return True


def log_path(ctx):
    return os.path.join(ctx, "metrics", "sends.jsonl")


def log_send(ctx, task, sent, kind="new-pr"):
    """Appends one row about a finished send (PR, issue, mode, the user's edits) to metrics/sends.jsonl."""
    pr = sent.get("pr") if isinstance(sent.get("pr"), dict) else {"number": task.get("pr")}
    row = {"at": sent.get("sent_at"), "task": task["id"], "kind": kind, "mode": sent.get("mode"),
           "pr": pr.get("number"), "issue": (sent.get("issue") or {}).get("number"),
           "edits": sent.get("edits") or {}}
    os.makedirs(os.path.dirname(log_path(ctx)), exist_ok=True)
    with open(log_path(ctx), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def edited(row):
    """Which parts of the bundle the user changed before sending, from a sends log row."""
    e = row.get("edits") or {}
    return [k for k, v in e.items() if v and k != "code_shortstat"]


def log(ctx, days=30, out=print):
    """Prints the last days of sends, each as prepared or with what the user changed, then a total; returns the rows."""
    cut = (datetime.datetime.now().astimezone() - datetime.timedelta(days=days)).isoformat()
    rows = []
    for ln in (read_text(log_path(ctx)) or "").splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if (r.get("at") or "") >= cut:
            rows.append(r)
    for r in rows:
        ch = edited(r)
        out(f"{(r.get('at') or '')[:16]}  {r['task']}  PR #{r.get('pr')}  "
            f"{'sent as prepared' if not ch else 'changed: ' + ', '.join(ch)}")
    untouched = sum(1 for r in rows if not edited(r))
    out(f"{len(rows)} sent, {untouched} as prepared (project {os.path.basename(os.path.dirname(os.path.abspath(ctx)))})")
    return rows


def cmd_prepare(ctx, a):
    """Prepares the bundle and prints what is left; exit 1 while something stops the send."""
    probs = prepare(ctx, a.id)
    for line in probs:
        print(line)
    print("ready to send" if not probs else f"{len(probs)} problem(s) left")
    return 0 if not probs else 1


def cmd_check(ctx, a):
    """Prints what stops the send; exit 0 when nothing does."""
    d = task_dir(ctx, a.id)
    probs = problems_of(ctx, d, load(d))
    for line in probs:
        print(line)
    return 0 if not probs else 1


def cmd_show(ctx, a):
    """Prints the bundle's state, problems, warnings and PR line, or all of it as JSON with --json."""
    data = show(ctx, a.id)
    if a.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
        return 0
    print(f"{data['task']}: {data['state']}")
    for line in data["problems"]:
        print(f"  problem: {line}")
    for line in data["warnings"]:
        print(f"  warning: {line}")
    print(f"  PR: {data['pr']['title']} ({data['pr_branch']} → {data['base']}), {data['diffstat']}")
    return 0


def cmd_current(ctx, a):
    print(json.dumps(current(ctx, a.id), indent=1, ensure_ascii=False))
    return 0


def cmd_send(ctx, a):
    """Sends the bundle, first resetting the PR's round count unless a queue run calls; --json prints one JSON reply."""
    steps = []
    with contextlib.suppress(NotFound, OSError):
        if os.environ.get("H0_QUEUE") == "1":
            raise NotFound("a queue run is not the user")
        import h0_qitem
        pr = load(task_dir(ctx, a.id)).get("pr")
        if pr:
            h0_qitem.user_word(ctx, pr)
    sent = send(ctx, a.id, a.mode, out=steps.append if a.json else print)
    if a.json:
        print(json.dumps({"ok": True, "steps": steps, "sent": sent}, ensure_ascii=False))
    return 0


def cmd_ready(ctx, a):
    mark_ready(a.repo, a.number)
    return 0


def cmd_review(ctx, a):
    """Posts the user's review of someone's PR from its newest review report, pending or submitted."""
    import h0_qsend
    try:
        print(h0_qsend.post_by_hand(ctx, a.pr, a.mode, a.out))
    except h0_qsend.NotSent as e:
        raise Refused(str(e)) from e
    return 0


def cmd_log(ctx, a):
    log(ctx, a.days)
    return 0


def main(argv=None):
    """Command line entry: runs one subcommand on the project's _h0_context; 1 on a refusal, 2 without a context."""
    p = argparse.ArgumentParser(description="post a finished change task (the bundle and the user's go)")
    p.add_argument("--ctx")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare", help="fill post.json from the profile (the handover stage runs it)").add_argument("id")
    sub.add_parser("check", help="exit 0 when the bundle can be sent, else one problem a line").add_argument("id")
    s = sub.add_parser("show", help="the bundle and its state (none, draft, ready, sent)")
    s.add_argument("id")
    s.add_argument("--json", action="store_true")
    sub.add_parser("current", help="show's JSON for the newest unsent feedback round, else the change's own"
                   ).add_argument("id")
    s = sub.add_parser("send", help="the user's go: opens the issue, pushes the branch, opens the PR",
                       description="the user's go: opens the issue (when the project opens issues), makes the "
                       "commit, pushes the branch, opens the PR (draft or ready) and posts the after-comments; "
                       "resumable, each step once")
    s.add_argument("id")
    s.add_argument("--mode", choices=("draft", "ready"), required=True)
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("ready", help="take a draft PR out of draft")
    s.add_argument("repo")
    s.add_argument("number", type=int)
    s = sub.add_parser("review", help="post your review of someone's PR (pending or submitted)")
    s.add_argument("pr", type=int)
    s.add_argument("--mode", choices=("draft", "ready"), required=True)
    s.add_argument("--out", help="the review folder (default: the newest under reviews/pr<N>/)")
    sub.add_parser("log", help="the edits log: what the user changed between prepare and send").add_argument(
        "--days", type=int, default=30)
    a = p.parse_args(argv)
    ctx = a.ctx or find_ctx()
    if not ctx:
        print("no _h0_context found (pass --ctx)", file=sys.stderr)
        return 2
    handler = {"prepare": cmd_prepare, "check": cmd_check, "show": cmd_show, "current": cmd_current, "send": cmd_send,
               "ready": cmd_ready, "review": cmd_review, "log": cmd_log}[a.cmd]
    try:
        return handler(ctx, a)
    except (Refused, NotFound) as e:
        if a.cmd == "send" and a.json:
            sent, steps = None, STEPS
            with contextlib.suppress(NotFound, OSError):
                d = task_dir(ctx, a.id)
                sent = read_json(os.path.join(post_dir(d), "sent.json"))
                if load(d).get("kind") == "feedback":
                    import h0_post_fb
                    steps = h0_post_fb.STEPS
            print(json.dumps({"ok": False, "error": str(e), "sent": sent,
                              "steps_done": [k for k in steps if k in (sent or {})]}, ensure_ascii=False))
        else:
            print(str(e), file=sys.stderr)
        return 1
