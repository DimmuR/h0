"""Putting work on the queue: resolving a ref to a task, add/remove/move/clear, a task's times and limit, one-off jobs."""

import datetime
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata

import h0_roadmap
import h0_tbase
import h0_tlife
from h0_qbase import (
    H0,
    HERE,
    Refused,
    all_tasks,
    backlog_edit,
    find_task,
    gh_json,
    load_backlog,
    load_config,
    load_task,
    profile_conf,
    qdir,
    rel,
    stage_class,
    task_pool,
    ts,
)

FOLD = str.maketrans({"ł": "l", "Ł": "L", "ß": "ss", "æ": "ae", "ø": "o", "đ": "d"})
ROADMAP_REF = re.compile(r"(?:work/([a-z0-9]+(?:-[a-z0-9]+)*)/)?([A-Z][A-Z0-9]*-[0-9][A-Za-z0-9]*)")
JOB_SKILL = re.compile(r"^h0-[a-z0-9-]+$")
ISSUE_URL = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)/?")


def slug(text, words=5):
    """Kebab id from the text's first `words` words, lowercase ascii letters and digits only."""
    parts = re.findall(r"[a-z0-9]+", (text or "").lower())
    return "-".join(parts[:words])


YAML_BLOCK, yaml_fields = h0_roadmap.YAML_BLOCK, h0_roadmap.yaml_fields


def roadmap_slug(text, limit=40):
    """Kebab id from an outcome: ascii-folded, cut at a word to at most `limit` characters."""
    folded = unicodedata.normalize("NFKD", (text or "").translate(FOLD)).encode("ascii", "ignore").decode()
    out = ""
    for w in re.findall(r"[a-z0-9]+", folded.lower()):
        nxt = f"{out}-{w}" if out else w
        if len(nxt) > limit:
            break
        out = nxt
    return out or re.sub(r"[^a-z0-9]", "", folded.lower())[:limit]


def write_change_id(path, rid, change_id):
    """Writes change_id into roadmap entry `rid`'s yaml block in the file, atomically.
    Refuses when the entry is no longer there."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for m in YAML_BLOCK.finditer(text):
        block = m.group(1)
        if yaml_fields(block).get("id") != rid:
            continue
        if re.search(r"^change_id:", block, re.M):
            new = re.sub(r"^change_id:[^\n]*", lambda _: f"change_id: {change_id}", block, count=1, flags=re.M)
        else:
            new = re.sub(r"^id:[^\n]*\n", lambda x: f"{x.group(0)}change_id: {change_id}\n", block, count=1,
                         flags=re.M)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text[:m.start(1)] + new + text[m.end(1):])
        os.replace(tmp, path)
        return
    raise Refused(f"roadmap entry {rid} vanished from {path}")


def log_write(ctx, text, out=None):
    """Appends a timestamped line to the queue's writes.log; also passes it to `out` when given."""
    os.makedirs(qdir(ctx), exist_ok=True)
    with open(qdir(ctx, "writes.log"), "a", encoding="utf-8") as f:
        f.write(f"{ts()} {text}\n")
    if out:
        out(text)


def roadmap_ref_task(ctx, ref, out=None):
    """Task id for a roadmap id (T-02 or work/<w>/T-02); creates the
    change task when missing and, when the roadmap entry has no change_id, writes the new one back into
    its yaml."""
    work, ref_id = ROADMAP_REF.fullmatch(ref).groups()
    hits = [(p, w, e["fields"]) for p, w, e in h0_roadmap.lookup(ctx, ref_id, work)]
    if not hits:
        raise Refused(f"no roadmap entry {ref_id} in {'work/' + work if work else 'work/*'}/roadmap.md")
    if len(hits) > 1:
        names = ", ".join(f"work/{w}/{f['id']}" for _, w, f in hits)
        raise Refused(f"roadmap entry {ref_id} is in several work folders: {names}; add one of those")
    path, work, f = hits[0]
    rid = f["id"]
    if f.get("kind") == h0_roadmap.IDEA:
        raise Refused(f"{rid} is still an idea: its acceptance criteria can't be written yet; /h0-refine {rid} first")
    issue = int(f["issue"].lstrip("#")) if f.get("issue", "").lstrip("#").isdigit() else None
    change_id = f.get("change_id") or roadmap_slug(f.get("outcome") or rid)
    created = False
    try:
        d, it = load_task(ctx, change_id)
        if not f.get("change_id") and (it.get("roadmap") != rid or it.get("work") != work):
            raise Refused(f"{rid} has no change_id and its outcome's id {change_id} is taken by another task "
                          f"({d}); write a change_id into {rel(ctx, path)}")
    except h0_tbase.NotFound:
        d = h0_tlife.create(ctx, change_id, "change", title=f.get("outcome") or rid, issue=issue, work=work)
        created = True
    if not h0_tbase.load(d).get("roadmap"):
        h0_tlife.set_field(d, "roadmap", rid)
    if not f.get("change_id"):
        write_change_id(path, rid, change_id)
        log_write(ctx, f"roadmap: {rel(ctx, path)} {rid} change_id set to {change_id}", out)
    return change_id, created


def issue_of_url(ctx, ref):
    """The issue number in a GitHub issue URL of the project's repo (the profile's tracker.repo); the ref
    itself when it is no such URL. Refused for another repo's issue."""
    m = ISSUE_URL.fullmatch(ref or "")
    if not m:
        return ref
    repo = str((profile_conf(ctx).get("tracker") or {}).get("repo") or "")
    if repo and repo.lower() != m.group(1).lower():
        raise Refused(f"{ref} is an issue of {m.group(1)}, not of this project's {repo}")
    return m.group(2)


def resolve(ctx, ref, pr=None, title=None, out=None, review=None):
    """Task id for a task id, issue number, roadmap id, change id or PR; creates the change or
    feedback task when missing. `review`: the review task of someone's PR."""
    if review:
        return review_task(ctx, int(review))
    m = re.fullmatch(r"(?i)(?:pr|pull)[#:-]?(\d+)", ref or "")
    if m:
        pr = int(m.group(1))
    if pr:
        return feedback_task(ctx, int(pr))
    ref = issue_of_url(ctx, ref)
    if ROADMAP_REF.fullmatch(ref or ""):
        return roadmap_ref_task(ctx, ref, out)
    num = (ref or "").lstrip("#")
    if num.isdigit():
        issue = int(num)
        hits = [it for _, it in all_tasks(ctx) if it.get("issue") == issue and it["kind"] == "change"
                and not it.get("superseded_by")]
        if len(hits) > 1:
            raise Refused(f"issue {issue} has several change tasks: {', '.join(h['id'] for h in hits)}; add one by id")
        if hits:
            return hits[0]["id"], False
        if not title:
            info = gh_json(["issue", "view", str(issue), "--json", "title"]) or {}
            title = info.get("title")
        road = roadmap_issue(ctx, issue)
        if road:
            d = h0_tlife.create(ctx, road["CHANGE_ID"], "change", title=title, issue=issue, work=road["WORK_ID"])
            return h0_tbase.load(d)["id"], True
        task_id = f"{issue}-{slug(title)}".rstrip("-") if title else str(issue)
        d = h0_tlife.create(ctx, task_id, "change", title=title, issue=issue)
        return h0_tbase.load(d)["id"], True
    load_task(ctx, ref)
    return ref, False


def roadmap_issue(ctx, issue):
    """The roadmap's change id and work folder for an issue (h0-ctx.sh --issue), so a queued ticket
    becomes that task instead of a second work folder for the same ticket."""
    r = subprocess.run([os.path.join(HERE, "h0-ctx.sh"), "--issue", str(issue)], cwd=os.path.dirname(ctx),
                       capture_output=True, text=True, check=False)
    if r.returncode:
        return None
    kv = dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)
    if not kv.get("CHANGE_ID") or not kv.get("WORK"):
        return None
    kv["WORK_ID"] = os.path.basename(kv["WORK"].rstrip("/"))
    return kv


class BadHead(Refused):
    """--head is not the PR's head commit (h0-queue.py add exits 2)."""


def pr_head(pr, head):
    """The PR's full head commit (gh's headRefOid) when `head`, the commit the user read, is exactly it (the
    full id: a short prefix could match a commit pushed after the user read the PR); refuses otherwise, naming
    the PR's current head, so a queued review runs only that commit."""
    oid = str((gh_json(["pr", "view", str(pr), "--json", "headRefOid"]) or {}).get("headRefOid") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid):
        raise BadHead(f"PR {pr}: gh could not tell its head commit; nothing queued")
    h = str(head).strip().lower()
    if h != oid:
        raise BadHead(f"PR {pr}: --head {head} is not its full head commit, which is {oid} now; read that "
                      f"commit, then queue it with --head {oid}; nothing queued")
    return oid


def review_task(ctx, pr, again=False, head=None):
    """The task that reviews someone's PR: review-<pr>, created when missing; with `again`, one whose
    review ran (waiting for the user to read it, or done) is rewound so the queue runs it again (a
    re-review writes the next round folder). `head`: kept as its agreed_head (the commit the user read,
    a full commit id: see pr_head)."""
    tid = f"review-{pr}"
    try:
        d, it = load_task(ctx, tid)
    except h0_tbase.NotFound:
        info = gh_json(["pr", "view", str(pr), "--json", "title"]) or {}
        d = h0_tlife.create(ctx, tid, "review", title=info.get("title") or f"Review PR #{pr}", pr=pr)
        if head:
            with h0_tbase.editing(d) as task:
                task["agreed_head"] = head
        return tid, True
    if again and it["status"] in ("done", "waiting:user"):
        h0_tlife.rewind(d, "review", "review queued again")
    if head:
        with h0_tbase.editing(d) as task:
            task["agreed_head"] = head
    return tid, False


def feedback_task(ctx, pr):
    """(task id, created): the PR's open feedback task, else a new one for its change task.
    The change task has the PR or one of the issues it closes; refuses unless exactly one does."""
    tasks = all_tasks(ctx)
    open_fb = [it for _, it in tasks if it["kind"] == "feedback" and it.get("pr") == pr and it["status"] != "done"]
    if open_fb:
        return open_fb[-1]["id"], False
    changes = [it for _, it in tasks if it["kind"] == "change" and it.get("pr") == pr]
    if not changes:
        info = gh_json(["pr", "view", str(pr), "--json", "closingIssuesReferences"]) or {}
        issues = {ref.get("number") for ref in info.get("closingIssuesReferences") or []}
        changes = [it for _, it in tasks if it["kind"] == "change" and it.get("issue") in issues]
    if len(changes) != 1:
        found = ", ".join(c["id"] for c in changes) or "none"
        raise Refused(f"PR {pr}: need exactly one change task with that PR or its issue (found {found})")
    d = h0_tlife.create(ctx, None, "feedback", pr=pr, change=changes[0]["id"])
    return h0_tbase.load(d)["id"], True


def feedback_gate(ctx, pr, pending=None):
    """Why a new feedback round on PR `pr` would have nothing to do (merged, closed, no ask from anyone
    since the user's last word), else None. An open feedback task of the PR passes: it is queued as is."""
    if any(it["kind"] == "feedback" and it.get("pr") == pr and it["status"] != "done" for _, it in all_tasks(ctx)):
        return None
    import h0_prfeedback
    got = (pending or h0_prfeedback.pending_for(ctx))(pr, os.path.dirname(ctx))
    if got is None:
        return None
    if got["state"] != "OPEN":
        return f"PR {pr} is {got['state'].lower()}: no feedback round to run"
    if not got["asks"] and not h0_prfeedback.ci_red(got.get("ci")):
        return f"PR {pr} has nothing new to answer (it waits on its reviewers); queue it anyway with --force"
    return None


def gate_feedback(ctx, ref, pr, force):
    """Refuses a feedback round with nothing to do; `force` passes one with nothing new, never a merged or
    closed PR."""
    m = re.fullmatch(r"(?i)(?:pr|pull)[#:-]?(\d+)", ref or "")
    fb_pr = int(pr) if pr else int(m.group(1)) if m else None
    why = feedback_gate(ctx, fb_pr) if fb_pr else None
    if why and (not force or "is merged" in why or "is closed" in why):
        raise Refused(why)


def gate_add(ctx, ref, pr, force, review, head):
    """The checks `add` makes before anything changes: a feedback round with something to do, a review's
    `head` that is the PR's head (returned as its full id, see pr_head)."""
    if not review:
        gate_feedback(ctx, ref, pr, force)
    elif head:
        return pr_head(int(review), head)
    return head


def checked_settings(ctx, it, needs, start, stop, limit):
    """(when, limit) `add` sets on task `it`, each None when not given; refuses a bad one or a missing need
    before anything changes."""
    for n in needs or []:
        load_task(ctx, n)
    when = new_when(it, start, stop) if start is not None or stop is not None else None
    return when, limit_of(ctx, limit) if limit is not None else None


def add(ctx, ref, pr=None, target=None, needs=None, title=None, note=None, out=None, review=None,
        start=None, stop=None, limit=None, force=False, head=None):
    """Queues the task `ref` resolves to (created when missing), setting target, needs, times, limit, note.
    `head` (with `review`): the PR head the user read and agreed to, kept as the task's agreed_head (the
    PR's full head commit; refused before anything changes when `head` is not it, a short prefix included).
    Refuses a feedback round with nothing to do; warns about what would stop its next stage. (id, created)."""
    head = gate_add(ctx, ref, pr, force, review, head)
    task_id, created = resolve(ctx, ref, pr, title, out, review)
    d, it = load_task(ctx, task_id)
    when, lim = checked_settings(ctx, it, needs, start, stop, limit)
    with backlog_edit(ctx) as b:
        row = next((r for r in b["tasks"] if r["id"] == task_id), None)
        if row is None:
            row = {"id": task_id, "added": ts(), "note": note}
            b["tasks"].append(row)
        elif note:
            row["note"] = note
        if review:
            review_task(ctx, int(review), again=True, head=head)
        if target:
            h0_tlife.set_field(d, "target", target, user=True)
        if needs:
            h0_tlife.set_field(d, "needs", needs, user=True)
        if when is not None:
            h0_tlife.set_field(d, "when", when, user=True)
        if limit is not None:
            h0_tlife.set_field(d, "limit", lim, user=True)
    for problem in startable(ctx, task_id):
        (out or print)(f"warning: {problem}")
    return task_id, created


def parse_time(text, start=None):
    """An ISO time for "HH:MM" (the next one) or "YYYY-MM-DD HH:MM"; "" or "none" clears it (None)."""
    if text is None or str(text).strip().lower() in ("", "none", "-"):
        return None
    start = start or time.time()
    text = str(text).strip()
    if re.fullmatch(r"\d{1,2}:\d{2}", text):
        hh, mm = map(int, text.split(":"))
        if hh > 23 or mm > 59:
            raise Refused(f"bad time {text!r}: HH:MM or 'YYYY-MM-DD HH:MM'")
        day = datetime.datetime.fromtimestamp(start)
        t = day.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        return ts(t + 86400 if t <= start else t)
    try:
        return ts(datetime.datetime.fromisoformat(text.replace(" ", "T")).timestamp())
    except ValueError:
        raise Refused(f"bad time {text!r}: HH:MM or 'YYYY-MM-DD HH:MM'") from None


def parse_tokens(text):
    """Tokens for "3M", "800K" or a plain number; refuses anything else."""
    t = str(text).strip().upper()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(M|K)?", t)
    if not m:
        raise Refused(f"bad limit {text!r}: tokens, e.g. 3M or 800K")
    return int(float(m.group(1)) * {"M": 1_000_000, "K": 1_000}.get(m.group(2), 1))


def new_when(it, start=None, stop=None):
    """The task's `when` after setting `start` and `stop` ("none" clears one; a missing one stays). A stop
    given as HH:MM is the first one after the start (22:00 to 05:00 is one night); a stop not after the
    start is refused."""
    when = dict(it.get("when") or {})
    if start is not None:
        when["start"] = parse_time(start)
    if stop is not None:
        after = when.get("start") and max(time.time(), datetime.datetime.fromisoformat(when["start"]).timestamp())
        when["stop"] = parse_time(stop, after)
    when = {k: v for k, v in when.items() if v}
    if when.get("start") and when.get("stop") and when["stop"] <= when["start"]:
        raise Refused(f"the stop {when['stop']} is not after the start {when['start']}")
    return when


def set_when(ctx, ref, start=None, stop=None):
    """The task's own times: it starts no earlier than `start`, and no stage of it starts after `stop`
    (a running one finishes). "none" clears one; a missing one stays (new_when)."""
    d, it = find_task(ctx, ref)
    when = new_when(it, start, stop)
    h0_tlife.set_field(d, "when", when, user=True)
    return it["id"], when


def parse_limit(ctx, text):
    """Tokens for "3M", "800K", "5%" or both ("3M 5%": whichever is hit first). A % of the week becomes tokens
    with this project's measured `tokens_per_pct` (stages.json); without a measurement it's refused, since tokens
    per 1% depend on the model and the plan."""
    parts = str(text).replace(",", " ").split()
    if not parts:
        raise Refused("a limit needs tokens (3M) or a % of the week (5%)")
    got = []
    for part in parts:
        if part.endswith("%"):
            tpp = load_config(ctx).get("tokens_per_pct")
            if not tpp:
                raise Refused(f"{part}: no measured tokens_per_pct in queue/stages.json for this project; give tokens (3M)")
            try:
                got.append(int(float(part[:-1]) * tpp))
            except ValueError:
                raise Refused(f"bad limit {part!r}") from None
        else:
            got.append(parse_tokens(part))
    return min(got)


def limit_of(ctx, tokens):
    """The `limit` field for what the user said ("3M", "5%", "3M 5%"); None for "none"."""
    said = " ".join(tokens) if isinstance(tokens, (list, tuple)) else str(tokens)
    return None if said.strip().lower() in ("none", "-", "") else {"tokens": parse_limit(ctx, said), "said": said}


def set_limit(ctx, ref, tokens):
    """The task's usage limit ("3M", "5%", "3M 5%"; "none": back to the default, from what its stages usually cost)."""
    d, it = find_task(ctx, ref)
    lim = limit_of(ctx, tokens)
    h0_tlife.set_field(d, "limit", lim, user=True)
    return it["id"], lim


def startable(ctx, task_id):
    """What would stop this task's next heavy stage from setting up its worktree, checked when it is
    added (the profile fields resources need), so a refusal shows now, not hours later in the run."""
    try:
        d, task = load_task(ctx, task_id)
    except h0_tbase.NotFound:
        return []
    cfg = load_config(ctx)
    rungs = [r for r in h0_tbase.task_ladder(task, d) if stage_class(task, r, cfg) == "heavy"]
    if not rungs or not cfg.get("ensure_resources", True):
        return []
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "h0-resources.py"), "--ctx", ctx, "check", task_id],
                       cwd=os.path.dirname(ctx), capture_output=True, text=True, check=False)
    if r.returncode in (0, 2):
        return []
    return [(f"{task_id}: its {rungs[0]} stage could not set up its worktree: "
            f"{(r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr).strip() else 'see h0-resources.py check'}")]


def add_job(ctx, skill, args, title=None):
    """A one-off job for the queue: one stage that follows an h0 skill on `args`, unattended (h0-desk's
    "runs in the queue": an approval OK, rating leads, checking a lead). Returns the job's task id."""
    if not JOB_SKILL.match(skill or "") or not os.path.isfile(os.path.join(H0, "skills", skill, "SKILL.md")):
        raise Refused(f"no h0 skill {skill!r}")
    args = (args or "").strip()
    if not args or "\n" in args:
        raise Refused("a job needs its arguments on one line")
    slug = re.sub(r"[^a-z0-9]+", "-", f"{skill[3:]} {args}".lower()).strip("-")[:40].strip("-") or "job"
    base = f"job-{slug}-{time.strftime('%m%d%H%M')}"
    tid, n = base, 1
    while os.path.isdir(os.path.join(ctx, "tasks", tid)):
        n += 1
        tid = f"{base}-{n}"
    h0_tlife.create(ctx, tid, "job", title=title or f"{skill} {args}")
    h0_tlife.set_field(h0_tbase.task_dir(ctx, tid), "job", {"skill": skill, "args": args}, user=True)
    with backlog_edit(ctx) as b:
        b["tasks"].append({"id": tid, "added": ts(), "note": None})
    return tid


def queued_task(ctx, iid):
    """The task of a queue entry, or None when the task is gone."""
    try:
        return load_task(ctx, iid)[1]
    except h0_tbase.NotFound:
        return None


def match_queued(ctx, ref):
    """The backlog id `ref` names: the id itself, `review-<ref>`, a change task's issue, a task's PR,
    or the only id that starts with `ref-`. Several or none: Refused, naming them."""
    ref = str(ref).strip().lstrip("#")
    ids = [r["id"] for r in load_backlog(ctx)["tasks"]]
    if ref in ids and not ref.isdigit():
        return ref
    hits = []
    for iid in ids:
        it = queued_task(ctx, iid) or {}
        if iid == ref or iid == f"review-{ref}" or iid.startswith(f"{ref}-") or str(it.get("issue") or "") == ref \
                or str(it.get("pr") or "") == ref:
            hits.append((iid, it))
    if len(hits) == 1:
        return hits[0][0]
    if not hits:
        raise Refused(f"{ref} is not in the queue")
    names = [f"{iid} ({'review of PR #' + str(it.get('pr')) if it.get('kind') == 'review' else it.get('title') or iid})"
             for iid, it in hits]
    raise Refused(f"{ref} matches {', '.join(names)}: say which")


def remove(ctx, ref):
    """Takes the entry `ref` names out of the queue; (task id, whether that task is running now)."""
    task_id = match_queued(ctx, ref)
    with backlog_edit(ctx) as b:
        b["tasks"] = [r for r in b["tasks"] if r["id"] != task_id]
    it = queued_task(ctx, task_id)
    return task_id, bool(it and it["status"] == "running")


def clear(ctx, which=None):
    """Takes every entry (or every review / work entry) out of the queue; tasks and their files stay."""
    gone = []
    with backlog_edit(ctx) as b:
        keep = []
        for r in b["tasks"]:
            if which is None or task_pool(queued_task(ctx, r["id"])) == which:
                gone.append(r["id"])
            else:
                keep.append(r)
        b["tasks"] = keep
    return gone


def move(ctx, ref, where, other=None):
    """Moves an entry to the top or bottom of its queue (reviews or work), or before / after another."""
    task_id = match_queued(ctx, ref)
    other_id = match_queued(ctx, other) if where in ("before", "after") else None
    if other_id == task_id:
        raise Refused(f"{task_id} can't move {where} itself")
    if other_id and task_pool(queued_task(ctx, other_id)) != task_pool(queued_task(ctx, task_id)):
        raise Refused(f"{task_id} and {other_id} are in different queues (reviews, work), which run side by side")
    with backlog_edit(ctx) as b:
        row = next(r for r in b["tasks"] if r["id"] == task_id)
        rest = [r for r in b["tasks"] if r["id"] != task_id]
        mine = task_pool(queued_task(ctx, task_id))
        same = [i for i, r in enumerate(rest) if task_pool(queued_task(ctx, r["id"])) == mine]
        if where == "top":
            at = same[0] if same else 0
        elif where == "bottom":
            at = same[-1] + 1 if same else len(rest)
        else:
            at = next(i for i, r in enumerate(rest) if r["id"] == other_id) + (where == "after")
        rest.insert(at, row)
        b["tasks"] = rest
        order = [r["id"] for r in rest if task_pool(queued_task(ctx, r["id"])) == mine]
    return task_id, order.index(task_id) + 1, len(order)
