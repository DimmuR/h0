"""The done checks each stage must pass, the stage table (STAGES), and the acceptance-check hashes."""

import hashlib
import json
import os
import re

import h0_workflow
from h0_tbase import (
    AC,
    ACCEPTANCE,
    CHECK_EXT,
    CHECK_FILE,
    LANES,
    OLD_LAYOUT,
    OLD_PLAN,
    RISK_LEVELS,
    SHA,
    THREAD,
    bullets,
    frontend_globs,
    git,
    ladder,
    load,
    now,
    open_questions,
    order,
    parse_stage,
    profile_conf,
    progress_phases,
    read,
    section,
    stage_name,
    under,
)

MEDIA = (".mp4", ".webm", ".png", ".jpg", ".jpeg")
HANDOVER = {"in plain words": r"plain words", "left before review": r"left|before review", "biggest risks": r"risk",
            "manual test": r"manual test", "known limits": r"limit", "tour": r"tour|how it was built"}
ITEM_KEYS = {"why": r"why|dlaczego", "do": r"do|co zrobić", "rating": r"rating|ocena", "from": r"from|skąd",
             "change": r"change later|zmiana później", "tech": r"technical side|szczegóły techniczne"}
RATING_FIELDS = {"who": ("user", "admin", "internal", "none"), "often": ("often", "sometimes", "rare"),
                 "damage": ("critical", "major", "minor"), "undo": ("easy", "hard", "impossible")}
DO_WORDS = {"watch": r"watch|obserwuj", "review": r"review|look|przejrzyj|sprawdź w przeglądzie",
            "optional": r"optional|opcjonalnie", "nothing": r"nothing|none|nic|handled|załatwione"}
CHANGE_WORDS = {"easy": r"easy|łatw", "hard": r"hard|trudn", "one-way": r"one-way|jedną stronę|nieodwracaln"}
NOTHING = re.compile(r"^NOTHING TO ANSWER\b", re.M)
RESOLVED = re.compile(r"^## Resolved\b", re.M)
NOT_TRACKED = {"task.json", "decisions.jsonl", "notes.jsonl", "ids.json"}


def on_branch(c, sha):
    """Whether the commit is on the task's branch; True when there is no branch or repo to ask."""
    branch, main = (c.task.get("resources") or {}).get("branch"), os.path.dirname(c.ctx)
    if not branch or not os.path.isdir(os.path.join(main, ".git")):
        return True
    return git("merge-base", "--is-ancestor", sha, branch, cwd=main).returncode == 0


class Check:
    """What a stage's done check sees: context, task folder, task, round number and the run's result.json."""
    def __init__(self, ctx, d, task, n, result):
        self.ctx, self.dir, self.task, self.n, self.result = ctx, d, task, n, result

    def read(self, name):
        return read(self.dir, name)


def check_refine(c):
    """Refine's done check: task.md with ACs, constraints and sources that exist, a lane, an acceptance index,
    no open blocking question; from a bug signal also its reproduction. The fails."""
    s = c.read("task.md")
    if s is None:
        return ["task.md missing"]
    fails = [] if AC.search(s) else ["task.md has no AC-n"]
    for title in ("Approach constraints", "Sources"):
        if section(s, title) is None:
            fails.append(f"task.md has no ## {title}")
    roots = [c.dir, os.path.dirname(os.path.dirname(c.dir)), c.ctx, os.path.dirname(c.ctx)]
    for line in bullets(section(s, "Sources")):
        token = re.sub(r"^[`(\[]+|(?::\d+(?:-\d+)?)?[`:,;.)\]]*$", "", line.split()[0]) if line.split() else ""
        if "/" in token and "://" not in token and not any(os.path.exists(os.path.join(r, token)) for r in roots):
            fails.append(f"source not found: {token}")
    if c.task.get("lane") not in LANES:
        fails.append("lane not set")
    fails += index_fails(s, os.path.join(c.dir, ACCEPTANCE))
    fails += [f"open blocking question: {q}" for q in open_questions(c.read("questions.md"))]
    if c.task.get("source"):
        fails += reproduced_fails(c, s)
    return fails


def reproduced_fails(c, s):
    """A bug signal's refine: issue-style sections, and AC-1 failing on the base (or manual with evidence)."""
    fails = [f"task.md has no ## {t}" for t in ("Steps to reproduce", "Expected", "Actual") if section(s, t) is None]
    rows = {r["ac"]: r for r in parse_index(read(os.path.join(c.dir, ACCEPTANCE), "index.md") or "")}
    repro = os.path.join(c.dir, "repro")
    if (rows.get("AC-1") or {}).get("manual"):
        if not (os.path.isdir(repro) and os.listdir(repro)):
            fails.append("AC-1 is manual but repro/ has no screenshot or video")
        return fails
    try:
        with open(os.path.join(c.dir, ACCEPTANCE, "results-refine.json"), encoding="utf-8") as f:
            res = {r.get("ac"): r.get("result") for r in json.load(f).get("results") or []}
    except (OSError, ValueError):
        res = {}
    if res.get("AC-1") != "fail":
        fails.append(f"AC-1 must fail on the base before the fix (results-refine.json: {res.get('AC-1') or 'missing'})")
    return fails


def ac_key(ac):
    """AC-12's number, for sorting."""
    return int(ac[3:])


def parse_index(text):
    """One row per line of checks/acceptance/index.md that names an AC: its check file or its manual reason."""
    rows = []
    for line in (text or "").splitlines():
        m = AC.search(line)
        if not m:
            continue
        rest = line[m.end():]
        f = CHECK_FILE.search(rest)
        manual = re.search(r"\bmanual:\s*(\S.*)", rest, re.I)
        if f and manual and manual.start() < f.start():
            f = None
        elif f:
            manual = None
        rows.append({"ac": m.group(), "check": f.group(1) if f else None,
                     "manual": manual.group(1).strip() if manual else None,
                     "holds_today": bool(f) and bool(re.search(r"\bholds today\b", rest, re.I))})
    return rows


def index_fails(task_md, adir):
    """Where the acceptance index and task.md disagree: each AC once, with an existing check file or a manual why."""
    text = read(adir, "index.md")
    if text is None:
        return ["checks/acceptance/index.md missing (one line per AC: its check file, or manual: <why>)"]
    wanted, seen, fails = set(AC.findall(task_md or "")), set(), []
    for r in parse_index(text):
        ac = r["ac"]
        if ac in seen:
            fails.append(f"{ac} has two lines in checks/acceptance/index.md")
        seen.add(ac)
        if ac not in wanted:
            fails.append(f"{ac} in checks/acceptance/index.md is not an AC of task.md")
        elif r["check"]:
            if not r["check"].endswith(CHECK_EXT):
                fails.append(f"{ac}: {r['check']} is not a {'/'.join(CHECK_EXT)} file")
            elif not os.path.isfile(os.path.join(adir, r["check"])):
                fails.append(f"{ac}: checks/acceptance/{r['check']} missing")
        elif not r["manual"]:
            fails.append(f"{ac}: no check file and no 'manual: <why>' in checks/acceptance/index.md")
    fails += [f"{ac} has no line in checks/acceptance/index.md" for ac in sorted(wanted - seen, key=ac_key)]
    return fails


def screens_section(text):
    """The body of the ## Screens section, or None without one."""
    m = re.search(r"^## Screens\b[^\n]*\n(.*?)(?=^## |\Z)", text or "", re.M | re.S)
    return m.group(1) if m else None


def touches_ui(c, plan):
    """task.md has a ## Screens section, or a task area or a file a phase names is under paths.frontend."""
    screens = screens_section(c.read("task.md"))
    if screens is not None and not re.match(r"\s*(none\b|$)", screens, re.I):
        return True
    globs = frontend_globs(c.ctx)
    phases = "".join(m.group(0) for m in re.finditer(r"^## Phase \d+.*?(?=^## |\Z)", plan, re.M | re.S))
    paths = list(c.task.get("areas") or []) + re.findall(r"`([\w.-]+(?:/[\w.*-]+)+/?)(?::\d+)?`", phases)
    return any(under(p, g) for p in paths for g in globs)


def screens_fails(c, plan):
    """A UI change's plan needs ## Screens, with no screen given as a URL only unless marked deliberate."""
    if not touches_ui(c, plan):
        return []
    screens = screens_section(plan)
    if screens is None:
        return ["plan.md has no ## Screens (the change touches the UI)"]
    return [f"URL only, not marked deliberate: {ln.strip()[:80]}" for ln in screens.splitlines()
            if re.search(r"URL only", ln, re.I) and not re.search(r"deliberate", ln, re.I)]


def sources_section(text):
    """The body of the ## Sources section, or None without one."""
    m = re.search(r"^## Sources\s*\n(.*?)(?=^## |\Z)", text or "", re.M | re.S)
    return m.group(1) if m else None


def check_plan(c):
    """Plan's done check: Progress, listed sources, each AC in the test map, a scope of diff, screens for UI."""
    plan = c.read("plan.md")
    if plan is None:
        return ["plan.md missing"]
    if OLD_LAYOUT.search(plan):
        return [OLD_PLAN]
    fails = [] if section(plan, "Progress") is not None else ["plan.md has no ## Progress"]
    sources = sources_section(plan)
    if sources is None:
        fails.append("plan.md has no ## Sources (each file, doc and ticket read, and what it gave)")
    elif not bullets(sources) and not re.search(r"^\|(?!\s*-)", sources, re.M):
        fails.append("plan.md ## Sources lists nothing")
    test_map = section(plan, "test map") or ""
    for ac in sorted(set(AC.findall(c.read("task.md") or "")), key=lambda a: int(a[3:])):
        if not re.search(rf"\b{ac}\b", test_map):
            fails.append(f"{ac} not in the risk and test map")
    if section(plan, r"scope of (the )?diff") is None:
        fails.append("plan.md has no scope-of-diff section")
    return fails + screens_fails(c, plan)


def check_plan_check(c):
    """Plan-check's done check: plan-review.md with a verdict, each critical or major row applied or rejected."""
    if OLD_LAYOUT.search(c.read("plan.md") or ""):
        return [OLD_PLAN]
    review = c.read("plan-review.md")
    if review is None:
        return ["plan-review.md missing"]
    fails = [] if re.search(r"verdict", review, re.I) else ["plan-review.md has no verdict"]
    for line in review.splitlines():
        if re.search(r"(?i)\b(critical|major)\b", line) and line.lstrip().startswith(("|", "-", "*")):
            if not re.search(r"\bapplied\b|\brejected:", line):
                fails.append(f"critical/major not applied or rejected: {line.strip()[:80]}")
    return fails


def last_sha(text):
    """The commit a row ends with: the last hex token, so a hash quoted earlier in the row
    (a lock hash, a file hash) is never taken for it."""
    found = list(SHA.finditer(text))
    return found[-1] if found else None


def progress_fails(c, phases):
    """Progress rows not ticked with a commit that is on the task's branch."""
    fails = []
    for row in phases:
        sha = last_sha(row)
        if not row.startswith(("- [x]", "- [X]")) or not sha:
            fails.append(f"Progress row not done with a sha: {row[:80]}")
        elif not on_branch(c, sha.group()):
            fails.append(f"{sha.group()} is not on {c.task['resources']['branch']}")
    return fails


def check_implement(c):
    """Implement's done check: the phase's Progress rows done with commits on the branch, no diff-guard block."""
    plan = c.read("plan.md")
    if OLD_LAYOUT.search(plan or ""):
        return [OLD_PLAN]
    rows = progress_phases(plan).get(c.n)
    if rows is None:
        return [f"plan.md Progress has no Phase {c.n}"]
    fails = progress_fails(c, rows)
    if c.result.get("guard_block"):
        fails.append(f"diff guard has {c.result['guard_block']} block rows")
    return fails


def check_self_check(c):
    """Self-check's done check for round n: report and comments written, reviewers launched, patch rows
    committed on the branch, suites green; the last round also related tests green and failing ACs
    named in its report."""
    d = os.path.join(c.dir, "self-check", f"r{c.n}")
    fails = [f"self-check/r{c.n}/{name} missing" for name in ("report.md", "pr-comments.md")
             if not os.path.isfile(os.path.join(d, name))]
    fails += reviewer_fails(c)
    for line in (section(read(d, "report.md"), "Patch") or "").splitlines():
        row = re.search(r"\bB-\d+\b", line)
        if not row:
            continue
        sha = last_sha(line[row.end():])
        if not sha:
            fails.append(f"patch row {row.group()} has no commit")
        elif not on_branch(c, sha.group()):
            fails.append(f"patch row {row.group()}: {sha.group()} is not on {c.task['resources']['branch']}")
    if c.result.get("suites_green") is False:
        fails.append("suites not green")
    if last_round(c.result, c.n, max_rounds(c.ctx, c.task)):
        fails += related_fails(c)
        report = read(d, "report.md") or ""
        for row in results_fails(c, f"self-check:r{c.n}"):
            if isinstance(row, str):
                fails.append(row)
            elif not re.search(rf"\b{row['ac']}\b", report):
                fails.append(f"{row['ac']} acceptance check: {row['result']}, and self-check/r{c.n}/report.md "
                             "has no row for it")
    return fails


def max_rounds(ctx, task):
    """The most self-check rounds the task runs: the `--rounds` its last start recorded, else the workflow's
    caps.self_check_rounds."""
    return task.get("rounds") or h0_workflow.cap(ctx, "self_check_rounds")


def last_round(result, n, rounds):
    """Whether self-check round n is the last: its result.json doesn't say `again`, or `rounds` rounds ran."""
    return not result.get("again") or n >= rounds


def related_fails(c):
    """The last round leaves related tests (the profile's `related_runs`) green on the branch head: tests of
    other code the change can break, which its own test files and the reviewers' facts never run."""
    if not profile_conf(c.ctx).get("related_runs"):
        return []
    name = f"self-check/r{c.n}/related.json"
    text = read(c.dir, name)
    rs = c.task.get("resources") or {}
    branch, base = rs.get("branch"), rs.get("base_sha") or "<BASE_SHA>"
    if text is None:
        return [(f"related tests not run: {name} missing (related_checks.py --worktree <WT> --base {base[:10]} "
                 f"--record {name})")]
    try:
        res = json.loads(text)
    except json.JSONDecodeError:
        return [f"{name} is not JSON"]
    main = os.path.dirname(c.ctx)
    if branch and os.path.isdir(os.path.join(main, ".git")):
        head = git("rev-parse", branch, cwd=main).stdout.strip()
        if head and head != res.get("head"):
            return [f"{name} ran on {(res.get('head') or '?')[:10]}; {branch} is at {head[:10]}: run it again"]
    if res.get("green"):
        return []
    red = [f for r in res.get("runs") or [] for f in r.get("new") or []]
    red += [f"{r.get('name')}: {r['broken']}" for r in res.get("runs") or [] if r.get("broken")]
    return [f"related tests red: {', '.join(red) or 'see ' + name}"]


def reviewer_fails(c):
    """Round 1 always launches the reviewers, whose prompts are saved first (h0-review §2)."""
    run = (c.task.get("lock") or {}).get("run")
    if c.n != 1 or not run:
        return []
    prompts = os.path.join(c.dir, "runs", run, "reviews-raw", "prompts")
    if os.path.isdir(prompts) and os.listdir(prompts):
        return []
    return [f"no reviewer prompts in runs/{run}/reviews-raw/prompts/ (round 1 launches disbelieve and project-review)"]


def results_label(task, stg):
    """The stage's label in results-<label>.json, prefixed with the task id outside change tasks."""
    label = stg.replace(":", "-")
    return label if task["kind"] == "change" else f"{task['id']}-{label}"


def results_fails(c, stg):
    """Problems with this stage's acceptance results (strings), then each locked check that did not pass (dicts)."""
    adir = acceptance_dir(c.dir, c.task)
    checks = [r for r in parse_index(read(adir, "index.md")) if r["check"]]
    if not checks:
        return []
    name = f"results-{results_label(c.task, stg)}.json"
    text = read(adir, name)
    if text is None:
        return [f"acceptance checks not run: checks/acceptance/{name} missing (h0-checks.py run {c.task['id']})"]
    try:
        res = json.loads(text)
    except json.JSONDecodeError:
        return [f"checks/acceptance/{name} is not JSON"]
    fails = []
    lock = locked_hash(c.dir, c.task)
    if lock and res.get("checks") != lock:
        fails.append(f"checks/acceptance/{name} ran other checks than the locked ones")
    branch = (c.task.get("resources") or {}).get("branch")
    main = os.path.dirname(c.ctx)
    if res.get("head") and branch and os.path.isdir(os.path.join(main, ".git")):
        head = git("rev-parse", branch, cwd=main).stdout.strip()
        if head and head != res["head"]:
            fails.append(f"checks/acceptance/{name} ran on {res['head'][:10]}; {branch} is at {head[:10]}")
    got = {r.get("ac"): r for r in res.get("results") or []}
    for r in checks:
        row = got.get(r["ac"]) or {"ac": r["ac"], "result": "not run"}
        if row.get("result") != "pass":
            fails.append({"ac": r["ac"], "result": row.get("result")})
    return fails


def check_proof(c):
    """Proof's done check: proof.md backs each AC with a file or an unproven line, its files exist, acceptance
    checks pass or are marked unproven, and media come from the h0 recorder."""
    proof = c.read("proof.md")
    if proof is None:
        return ["proof.md missing"]
    fails = index_fails(c.read("task.md"), acceptance_dir(c.dir, c.task))
    unproven = {a for line in proof.splitlines() if re.search(r"\bunproven\b", line) for a in AC.findall(line)}
    for row in results_fails(c, "proof"):
        if isinstance(row, str):
            fails.append(row)
        elif row["ac"] not in unproven:
            fails.append(f"{row['ac']} acceptance check: {row['result']}, and proof.md has no "
                         f"'{row['ac']} unproven: <why>' line")
    for path in re.findall(r"\]\(([^)\s]+)\)|`(proof/[^`\s]+)`", proof):
        p = path[0] or path[1]
        if "://" not in p and not os.path.exists(os.path.join(c.dir, p)):
            fails.append(f"proof file missing: {p}")
    for line in proof.splitlines():
        if (re.match(r"\s*(?:[-*]\s+|\|\s*)?\**AC-\d+", line) and not re.search(r"\bunproven\b", line)
                and not re.search(r"\]\(|proof/|checks/acceptance/results-|[\w-]+(?:_test|\.test|\.spec)\.\w+|test_\w+\.py", line)):
            fails.append(f"AC line with no file or unproven: {line.strip()[:80]}")
    return fails + recorder_fails(c.dir)


def recorder_fails(d):
    """Proof media with no proof script that uses the h0 recorder."""
    proof = os.path.join(d, "proof")
    media = [f for _, _, fs in os.walk(proof) for f in fs if f.lower().endswith(MEDIA)]
    if not media:
        return []
    for root, _, fs in os.walk(os.path.join(proof, "scripts")):
        for f in fs:
            with open(os.path.join(root, f), encoding="utf-8", errors="replace") as fh:
                if "scripts/video/lib.js" in fh.read():
                    return []
    return [(f"{len(media)} proof media file(s) but no proof/scripts/ script uses the h0 recorder "
            "($H0/scripts/video/lib.js, skills/h0-video): record them again with it")]


def check_pr_draft(c):
    """PR-draft's done check: at most 900 words outside <details>, Closes #issue, no internal ids, videos exist."""
    draft = c.read("pr-draft.md")
    if draft is None:
        return ["pr-draft.md missing"]
    fails = []
    words = len(re.sub(r"<details>.*?</details>", "", draft, flags=re.S).split())
    if words > 900:
        fails.append(f"{words} words outside <details> (max 900)")
    issue = c.task.get("issue")
    if issue and not re.search(rf"^Closes #{issue}\b", draft, re.M | re.I):
        fails.append(f"no 'Closes #{issue}' line")
    ids = sorted(set(re.findall(r"\b[DR]-\d+\b", draft)))
    if ids:
        fails.append(f"internal ids in the draft: {', '.join(ids)}")
    for video in re.findall(r"[\w./-]+\.(?:mp4|webm|gif|mov)\b", draft):
        if "://" not in video and not os.path.exists(os.path.join(c.dir, video)):
            fails.append(f"video missing: {video}")
    return fails


def items(text):
    """Bullets with their indented continuation lines: [{"head": first line, "lines": [the rest]}]."""
    out = []
    for ln in (text or "").splitlines():
        if re.match(r"[-*] ", ln.lstrip()) and len(ln) - len(ln.lstrip()) < 2:
            out.append({"head": ln.strip()[2:].strip(), "lines": []})
        elif out and ln.strip() and ln[:1] in (" ", "\t"):
            out[-1]["lines"].append(ln.strip())
        elif not ln.strip():
            continue
        elif out:
            out.append(None)
    return [i for i in out if i]


def item_fields(item):
    """A handover risk or limit: its plain head, the keyed lines (why, do, rating, from, change, tech), the rest."""
    head = item["head"]
    m = re.match(r"\*\*(.+?)\*\*\s*(.*)", head, re.S)
    f = {"head": m.group(1).strip() if m else head, "rest": [m.group(2).strip()] if m and m.group(2).strip() else []}
    for ln in item["lines"]:
        k = next((k for k, rx in ITEM_KEYS.items() if re.match(rf"\**(?:{rx})\**\s*:", ln, re.I)), None)
        if k:
            f[k] = ln.split(":", 1)[1].strip().strip("*").strip()
        else:
            f["rest"].append(ln)
    f["rating"] = {k: v.lower() for k, v in re.findall(r"\b(who|often|damage|undo)\b\s*[:=]?\s*([\w-]+)", f.get("rating", ""), re.I)}
    word = (f.get("do") or "").lower()
    f["do_kind"] = next((k for k, rx in DO_WORDS.items() if re.match(rf"\W*(?:{rx})", word)), None)
    src = (f.get("from") or "").lower()
    f["from_kind"] = ("base" if re.match(r"\W*(base|baza|develop|main|master|already|już)", src)
                      else "change" if src else None)
    f["change_kind"] = next((k for k, rx in CHANGE_WORDS.items() if re.search(rx, (f.get("change") or "").lower())), None)
    return f


def check_handover(c):
    """Handover's done check: every section; each risk and limit with a test or path:line, why and do, plus a
    rating (risks) or where it comes from and how hard to change (limits); the post bundle prepared."""
    text = c.read("handover.md")
    if text is None:
        return ["handover.md missing"]
    fails = [f"handover.md has no '{name}' section" for name, rx in HANDOVER.items() if section(text, rx) is None]
    for kind in ("biggest risks", "known limits"):
        for it in items(section(text, HANDOVER[kind])):
            f = item_fields(it)
            whole = " ".join([it["head"], *it["lines"]])
            name = f["head"][:60]
            if not re.search(r"[\w./-]+:\d+|\btest|\bprobe", whole, re.I):
                fails.append(f"no test, probe or path:line: {name}")
            missing = [k for k in ("why", "do") if not f.get(k)]
            if f.get("do") and not f["do_kind"]:
                missing.append("do (watch, review, optional or nothing)")
            if kind == "biggest risks":
                bad = [k for k, ok in RATING_FIELDS.items() if f["rating"].get(k) not in ok]
                if bad:
                    missing.append("rating (" + ", ".join(bad) + ")")
            else:
                if not f["from_kind"]:
                    missing.append("from (this change or base)")
                if not f["change_kind"]:
                    missing.append("change later (easy, hard or one-way door)")
            if missing:
                fails.append(f"{kind[:-1] if kind.endswith('s') else kind} '{name}' lacks: {', '.join(missing)}")
    return fails + post_bundle_fails(c)


def post_bundle_fails(c, kind="change"):
    """A change headed for a new GitHub PR, or a feedback round on one, leaves its bundle prepared
    (h0-post.py prepare ran)."""
    conf = profile_conf(c.ctx)
    if (kind == "change" and c.task.get("pr")) or (kind == "feedback" and not c.task.get("pr")) \
            or not h0_workflow.prs(c.ctx) or (conf.get("tracker") or {}).get("kind") != "github":
        return []
    try:
        with open(os.path.join(c.dir, "post", "post.json"), encoding="utf-8") as f:
            post = json.load(f)
    except (OSError, ValueError):
        ref = "h0-feedback references/replies.md" if kind == "feedback" else "h0-handover references/post.md"
        return [f"no post/post.json: write the bundle ({ref}), then h0-post.py prepare"]
    return [] if post.get("prepared_head") else ["the post bundle is not prepared: run h0-post.py prepare <id>"]


def nonempty_dir(name):
    """A done check that the task folder's `name`/ exists and isn't empty."""
    def check(c):
        d = os.path.join(c.dir, name)
        return [] if os.path.isdir(d) and os.listdir(d) else [f"{name}/ missing or empty"]
    return check


def check_assess(c):
    """Assess's done check: feedback.md with thread rows."""
    fb = c.read("feedback.md")
    if fb is None:
        return ["feedback.md missing"]
    return [] if THREAD.search(fb) else ["feedback.md has no thread rows (thread-n)"]


def threads_in(c, name, verbs=None):
    """Threads of feedback.md that `name` doesn't settle: no line names them, or none with one of `verbs`."""
    target = c.read(name)
    if target is None:
        return [f"{name} missing"]
    fails = []
    for t in sorted(set(THREAD.findall(c.read("feedback.md") or ""))):
        lines = [ln for ln in target.splitlines() if re.search(rf"\b{t}\b", ln)]
        if not lines or (verbs and not any(re.search(verbs, ln) for ln in lines)):
            fails.append(f"{t} not settled in {name}")
    return fails


def nothing_to_answer(c):
    """Whether decide found nothing to answer: decisions.md has a NOTHING TO ANSWER line, and neither feedback.md
    nor the snapshot's open threads (snapshot/threads.md above its ## Resolved) name a thread."""
    snap = RESOLVED.split(c.read("snapshot/threads.md") or "", 1)[0]
    return bool(NOTHING.search(c.read("decisions.md") or "")) and not THREAD.search(c.read("feedback.md") or "") \
        and not THREAD.search(snap)


def check_decide(c):
    """Lean: decide also checks the threads, so feedback.md is its own output; full: assess wrote it. A round
    with nothing to answer needs no feedback.md, only the NOTHING TO ANSWER line."""
    if nothing_to_answer(c):
        return []
    return check_assess(c) or threads_in(c, "decisions.md", r"\b(FIX|FIX-OTHER|ARGUE|ASK|DEFER|ACCEPT)\b")


def check_fix(c):
    """Fix's done check: every Progress row of plan.md done with a commit on the branch."""
    plan = c.read("plan.md")
    if OLD_LAYOUT.search(plan or ""):
        return [OLD_PLAN]
    phases = progress_phases(plan)
    if not phases:
        return ["plan.md has no Progress phases"]
    return progress_fails(c, [r for rows in phases.values() for r in rows])


def check_replies(c):
    """Replies' done check: every thread answered in replies.md, and the post bundle prepared."""
    return threads_in(c, "replies.md") + post_bundle_fails(c, kind="feedback")


def check_restack(c):
    """Restack's done check: range-diff.md written and the parent's head on the branch."""
    fails = [] if c.read("range-diff.md") is not None else ["range-diff.md missing"]
    head = c.result.get("parent_head")
    if head and not on_branch(c, head):
        fails.append(f"parent head {head} not on the branch")
    return fails


def check_findings(c):
    """Findings' done check: findings.md cites a gather/ file."""
    text = c.read("findings.md")
    if text is None:
        return ["findings.md missing"]
    return [] if "gather/" in text else ["findings.md cites no gather/ file"]


def check_research(c):
    """Research's done check: research.md cites a path:line or a link."""
    text = c.read("research.md")
    if text is None:
        return ["research.md missing"]
    return [] if re.search(r"[\w./-]+:\d+|https?://", text) else ["research.md cites no path:line or source"]


def check_review(c):
    """Review's done check: result.json names a folder under reviews/ holding report.md and pr-comments.md."""
    out = c.result.get("out")
    if not out:
        return ["result.json names no out (the review folder)"]
    path = os.path.realpath(os.path.join(c.ctx, out))
    if not path.startswith(os.path.realpath(os.path.join(c.ctx, "reviews")) + os.sep):
        return [f"out {out} is not under reviews/"]
    return [f"{f} missing in {out}" for f in ("report.md", "pr-comments.md") if not os.path.isfile(os.path.join(path, f))]


def check_job(c):
    """A one-off job (h0-desk's "runs in the queue"): done when it says what it did."""
    return [] if (c.result.get("notes") or "").strip() else ["result.json has no notes (what the job did)"]


def stage(cls, reads, writes, check):
    """A stage table row: resource class, files it reads, files it writes, its done check."""
    return {"class": cls, "reads": reads, "writes": writes, "check": check}


SELF_CHECK = stage("H", ("task.md", "plan.md", "decisions.md", "checks/", "ledger.md", "frame.md", "feedback.md"),
                   ("self-check/", "ledger.md", "ac-matrix.md"), check_self_check)


STAGES = {
    "change": {
        "refine": stage("L", (), ("task.md", "questions.md", "checks/"), check_refine),
        "plan": stage("L", ("task.md", "research.md", "decisions.md", "checks/"),
                      ("research.md", "decisions.md", "plan.md", "plan-brief.md"), check_plan),
        "plan-check": stage("L", ("plan.md", "task.md", "checks/"), ("plan-review.md", "decisions.md"), check_plan_check),
        "implement": stage("H", ("plan.md", "phase-notes.md"), ("plan.md", "phase-notes.md", "self-check/"), check_implement),
        "self-check": SELF_CHECK,
        "proof": stage("H", ("task.md", "checks/"), ("proof/", "proof.md"), check_proof),
        "pr-draft": stage("L", ("task.md", "plan.md", "decisions.md", "ac-matrix.md", "proof.md"), ("pr-draft.md",),
                          check_pr_draft),
        "handover": stage("L", ("task.md", "plan.md", "decisions.md", "ac-matrix.md", "proof.md", "pr-draft.md"),
                          ("handover.md",), check_handover),
    },
    "feedback": {
        "snapshot": stage("L", ("input/",), ("snapshot/",), nonempty_dir("snapshot")),
        "assess": stage("H", ("snapshot/",), ("feedback.md",), check_assess),
        "decide": stage("H", ("snapshot/",), ("feedback.md", "decisions.md", "frame.md", "questions.md"), check_decide),
        "fix": stage("H", ("frame.md", "decisions.md"), ("plan.md",), check_fix),
        "self-check": SELF_CHECK,
        "replies": stage("L", ("feedback.md", "decisions.md", "frame.md"), ("replies.md",), check_replies),
    },
    "restack": {
        "restack": stage("H", (), ("range-diff.md",), check_restack),
        "self-check": SELF_CHECK,
    },
    "investigate": {
        "gather": stage("L", ("input/",), ("gather/",), nonempty_dir("gather")),
        "findings": stage("L", ("gather/",), ("findings.md",), check_findings),
    },
    "research": {
        "research": stage("L", (), ("research.md",), check_research),
    },
    "review": {
        "review": stage("R", (), (), check_review),
    },
    "job": {
        "job": stage("L", (), (), check_job),
    },
}


def stage_spec(kind, s):
    """The stage table row of a stage name, numbered rounds included."""
    return STAGES[kind][parse_stage(kind, s)[0]]


def risk_floor_ok(level, floor):
    """Whether the risk level is at or above the floor."""
    return RISK_LEVELS.index(level) >= RISK_LEVELS.index(floor)


def generated(root, name):
    """Run output inside the acceptance checks (results-*), never part of what a hash covers."""
    return name == "__pycache__" or (os.path.basename(root) == "acceptance" and name.startswith("results-"))


def file_digests(path):
    """{relative path: sha256} of every file under the folder, results-* and __pycache__ left out."""
    out = {}
    for root, dirs, files in os.walk(path):
        dirs[:] = sorted(x for x in dirs if not generated(root, x))
        for name in sorted(files):
            if not generated(root, name):
                p = os.path.join(root, name)
                with open(p, "rb") as f:
                    out[os.path.relpath(p, path)] = hashlib.sha256(f.read()).digest()
    return out


def short_hash(path):
    """An 8-character hash of a file, or of a folder's file names and contents."""
    h = hashlib.sha256()
    if os.path.isdir(path):
        for rel, digest in file_digests(path).items():
            h.update(rel.encode() + b"\0")
            h.update(digest)
    else:
        with open(path, "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:8]


def acceptance_dir(d, task):
    """checks/acceptance/ of the task, or of the change task a feedback or restack task belongs to."""
    owner = os.path.dirname(os.path.dirname(d)) if task["kind"] in ("feedback", "restack") else d
    return os.path.join(owner, ACCEPTANCE)


def acceptance_files(adir):
    """{file: short digest} of the acceptance checks folder."""
    return {rel: digest.hex()[:12] for rel, digest in file_digests(adir).items()}


def acceptance_hash(files):
    """One 12-character hash over the files and their digests."""
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(f"{name}\0{files[name]}\n".encode())
    return h.hexdigest()[:12]


def acceptance_lock(d, task):
    """The acceptance lock of the task, or of its change task for feedback and restack; None without one."""
    if task["kind"] in ("feedback", "restack"):
        owner = os.path.dirname(os.path.dirname(d))
        try:
            task = load(owner)
        except (OSError, json.JSONDecodeError):
            return None
    return task.get("acceptance")


def locked_hash(d, task):
    return (acceptance_lock(d, task) or {}).get("hash")


def changed_checks(d, task):
    """Files of checks/acceptance/ that differ from the lock (none without a lock)."""
    lock = acceptance_lock(d, task)
    if not lock:
        return []
    files = acceptance_files(acceptance_dir(d, task))
    if acceptance_hash(files) == lock["hash"]:
        return []
    old = lock.get("files") or {}
    return sorted(n for n in set(old) | set(files) if old.get(n) != files.get(n))


def checks_changed(d, task):
    """Why this stage may not end: the acceptance checks differ from what refine (or the user) locked."""
    changed = changed_checks(d, task)
    if not changed:
        return None
    owner = task["id"] if task["kind"] == "change" else "<change task>"
    return (f"the acceptance checks changed after refine ({', '.join(changed)}); only refine or the user may change "
            f"them: restore them, or relock with `h0-task.py relock-checks {owner} --why … --proof <check-repair.md>` "
            f"as templates/acceptance-checks.md \"A wrong check\" says, then `unblock`")


def lock_acceptance(d, task, by, run=None, why=None, proof=None):
    """Locks the acceptance checks as they are now on the task record; the previous lock goes to its history."""
    files = acceptance_files(os.path.join(d, ACCEPTANCE))
    old = task.get("acceptance")
    history = list((old or {}).get("history") or [])
    if old:
        history.append({k: old.get(k) for k in ("hash", "at", "by", "run", "why", "proof")})
    task["acceptance"] = {"hash": acceptance_hash(files), "files": files, "at": now(), "by": by, "run": run,
                          "why": why, "proof": proof, "history": history}


def hashes(d, names):
    """{name: short hash} of the named files that exist, untracked ones left out."""
    return {n: short_hash(os.path.join(d, n.rstrip("/"))) for n in names
            if n.rstrip("/") not in NOT_TRACKED and os.path.exists(os.path.join(d, n.rstrip("/")))}


def resource_class(task):
    """light, heavy or review: what the task's runs need; its own setting, else heavy if a stage up to its target is."""
    if task.get("resource_class"):
        return task["resource_class"]
    kind = task["kind"]
    if kind == "review":
        return "review"
    rungs = [r for r in ladder(kind, task.get("lane")) if order(kind, stage_name(r, 1)) <= order(kind, task["target"])]
    return "heavy" if any(STAGES[kind][r]["class"] == "H" for r in rungs) else "light"
