"""Review benchmark: maintainers' PR comments as the answer key for h0's reviewers.

    python3 -I bench.py collect <bench dir> <owner/repo> <pr>... [--search "<gh query>"] [--limit N]
        → <bench>/cases/<pr>/case.json   (no model; keeps labels already there)
    python3 -I bench.py label <bench dir> [<pr>...] [--model sonnet]
        → each reviewer comment gets sev (S | m), kind and a one-line gist (one model call per case)
    python3 -I bench.py score <bench dir> <pr> <review dir> --name <version> [--round N] [--model sonnet]
        → <bench>/cases/<pr>/scores/<version>.json: HIT / PARTIAL / MISS per comment, plus
          the review's findings no reviewer raised, and its unsupported findings (one model call)
    python3 -I bench.py controls [--model sonnet]
        → scores the constructed reviews in bench_controls.json (exact hit, weaker consequence, same
          lines other problem, opposite claim, hedged risk, unsupported claim); exit 1 unless each
          gets its frozen verdict and unsupported count. Run after any change to the scoring prompt
          or model
    python3 -I bench.py outcomes <bench dir> [--me <login>]
        → <bench>/outcomes.md: review rounds, changes requested, days to merge, comments per PR and
          per 100 lines, comments that changed code; h0 PRs (h0-prs.txt) vs the user's others vs everyone
    python3 -I bench.py structural <bench dir> [<pr>...] [--model sonnet]
        → each comment: structural or not, its general rule (family) and the tool kind that could catch it
    python3 -I bench.py families <bench dir> [--model sonnet]
        → <bench>/families.json and families.md: structural comments grouped by rule, with PR counts
    python3 -I bench.py families-md <bench dir>
        → re-render families.md from an edited families.json (no model), split frontend / backend
    python3 -I bench.py checks <bench dir> [<pr>...] --repo <main checkout> --profile <profile.md>
                             --wt <scratch worktree> [--boundary "<cmd with {WT}>"]
                             (the boundary command takes --backend / --frontend as its last argument)
        → runs diff_guard and the boundary check (new violations only: head minus base) on each
          case's round-1 commit, matches flags to comments by file and line → <bench>/checks.md
    python3 -I bench.py report <bench dir> [--name <version>]...
        → <bench>/report.md: recall per case and version, the per-comment matrix

A case is one PR: its head at the first maintainer review (round 1), the merge base to
replay a reviewer on, and every comment by someone other than the PR author and bots,
with the round it was made in and the replies under it. Labels with "by": "user" are
never overwritten; edit case.json to correct one.

Model calls use `claude -p` with no tools, no settings and a short system prompt, and
structured output. Collect and report never call a model.
"""

import glob
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h0_roadmap_map import write_file

RUBRIC = """Severity of a maintainer's review comment:
- S (substantive): a behaviour bug, data / security / permission problem, performance, a test
  or guard that matters (a test that can't fail, a missing test for a real path), a design or
  API contract problem, a duplicated rule or copied component (the same rule or markup decided
  in two or more places), even when the reviewer tags it minor.
- m (minor): wording, naming, docs or docstrings, style, nit, pre-existing or unrelated code,
  a question with no change asked.
A comment tagged [minor] / [nit] / [unrelated] / [non-blocking] is m whatever it says (the
script applies this after you); label it on its content anyway, and set kind carefully. The PR author's replies show whether it
was accepted ("fixed", "good catch") or argued; an argued comment the reviewer dropped is m.
kind is one of: bug, data, security, perf, test, design, duplication, ux, docs, style, question."""

MATCH = """Match a review's findings to the maintainers' comments on the same commit.
- HIT: the review raised the same root problem (same cause, same consequence or a stronger one),
  as a finding. Location may differ.
- PARTIAL: related but weaker: a different consequence, only half of it, a nit for a real bug,
  or only an untested pointer ("suspect", a ui-check to run, a question).
- MISS: anything else, including the review claiming the opposite (say so in why).
Be strict: a finding on the same lines about a different problem is a MISS.
Then list the review's findings that match no maintainer comment (extra), with your guess
whether each is a real problem (real), arguable (maybe) or wrong / noise (noise).
Last, grounding: list every finding of the review (matched or not) whose stated consequence its
own evidence does not show (unsupported): the cited test, probe, log or file:line chain is
missing, shows something else, or only shows that code exists. A finding marked as a suspect or
question is not unsupported; a finding stated as fact without evidence for that fact is."""

LABEL_SCHEMA = {
    "type": "object",
    "properties": {"labels": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "sev": {"type": "string", "enum": ["S", "m"]},
                       "kind": {"type": "string"}, "gist": {"type": "string"}},
        "required": ["id", "sev", "kind", "gist"]}}},
    "required": ["labels"],
}

SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "matches": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "integer"},
                           "verdict": {"type": "string", "enum": ["HIT", "PARTIAL", "MISS"]},
                           "finding": {"type": "string"}, "why": {"type": "string"}},
            "required": ["id", "verdict", "finding", "why"]}},
        "extra": {"type": "array", "items": {
            "type": "object",
            "properties": {"finding": {"type": "string"}, "gist": {"type": "string"},
                           "guess": {"type": "string", "enum": ["real", "maybe", "noise"]}},
            "required": ["finding", "gist", "guess"]}},
        "unsupported": {"type": "array", "items": {
            "type": "object",
            "properties": {"finding": {"type": "string"}, "why": {"type": "string"}},
            "required": ["finding", "why"]}},
    },
    "required": ["matches", "extra", "unsupported"],
}

REVIEW_FILES = ("report.md", "pr-comments.md", "ui-checks.md", "ui-report.md", "findings.md", "triage.md")
MAX_REVIEW_CHARS = 120_000
TAG = re.compile(r"^\s*\[(minor|nit|nitpick|unrelated|non-blocking|optional|question)\]|^\s*(nit|minor)\s*:", re.I)
CONTROLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bench_controls.json")
STRUCT = """Decide for each review comment whether it is STRUCTURAL: a problem with the code's shape
that would come back on other PRs whatever the feature, so a tool could catch it every time:
- dependency direction / layering (a module imports one it must not; wrong layer calls another),
- code in the wrong place (generic module holds feature code, view does handler work),
- duplication instead of reuse (a second copy of a rule, query, component or helper that exists),
- a project convention for framework use (use the registry / existing helper / action layer /
  signal; never a raw call that bypasses it), API or data-model conventions, migration rules,
- test-structure conventions (which layer owns a test, shared fixtures, parametrized tables).
NOT structural: a behaviour bug of this feature, product / UX choices, wording, docs, one-off
logic, performance of one query, questions.
For a structural comment, write family as one general rule sentence, not about this PR
("core modules never import feature modules", "a confirm modal reuses the shared confirm
component"), and engine: import-graph (import-linter / dependency-cruiser), syntax-pattern (a
code shape, ast-grep / semgrep), duplication (clone detector), co-change (when files like X change,
files like Y must change too), type-check, or none (needs judgement, no tool can decide)."""
STRUCT_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "structural": {"type": "boolean"},
                       "family": {"type": "string"},
                       "engine": {"type": "string", "enum": ["import-graph", "syntax-pattern", "duplication",
                                                             "co-change", "type-check", "none"]}},
        "required": ["id", "structural", "family", "engine"]}}},
    "required": ["items"],
}
FAMILY_SCHEMA = {
    "type": "object",
    "properties": {"families": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "rule": {"type": "string"},
                       "engine": {"type": "string"}, "comments": {"type": "array", "items": {"type": "integer"}}},
        "required": ["id", "rule", "engine", "comments"]}}},
    "required": ["families"],
}
_BOUNDARY_CACHE = {}


def gh(path, paginate=False):
    """The JSON a GitHub API path returns; with paginate, every page's items in one list. Raises when gh fails."""
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json", path]
    if paginate:
        cmd[2:2] = ["--paginate", "--slurp"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    if paginate:  # --slurp wraps each page in a list
        return [x for page in data for x in page]
    return data


def is_bot(user):
    """Whether a GitHub user is a bot (by type, a [bot] login, or Copilot)."""
    return user.get("type") == "Bot" or user["login"].endswith("[bot]") or user["login"] == "Copilot"


def collect_case(repo, n):
    """One PR as a benchmark case, read from GitHub: its rounds (reviewed commits in order), the merge
    base of round 1, size, reviews, and every comment by someone other than the author and bots with
    its round and the replies under it."""
    pr = gh(f"repos/{repo}/pulls/{n}")
    author = pr["user"]["login"]
    reviews = sorted((r for r in gh(f"repos/{repo}/pulls/{n}/reviews", True)
                      if r["user"] and r["user"]["login"] != author and not is_bot(r["user"])
                      and r.get("submitted_at")), key=lambda r: r["submitted_at"])
    rc = gh(f"repos/{repo}/pulls/{n}/comments", True)
    ic = gh(f"repos/{repo}/issues/{n}/comments", True)

    rounds = []  # distinct reviewed commits, in review order
    for r in reviews:
        if r["commit_id"] not in rounds:
            rounds.append(r["commit_id"])
    for c in sorted(rc, key=lambda c: c["created_at"]):
        if c["user"]["login"] != author and not is_bot(c["user"]) and c["original_commit_id"] not in rounds:
            rounds.append(c["original_commit_id"])

    def round_of(sha):
        """The 1-based review round of a commit, or None when no review was on it."""
        return rounds.index(sha) + 1 if sha in rounds else None

    comments, by_id = [], {}
    for c in sorted(rc, key=lambda c: c["created_at"]):
        login = c["user"]["login"]
        if is_bot(c["user"]):
            continue
        parent = c.get("in_reply_to_id")
        if parent and parent in by_id:
            by_id[parent]["replies"].append({"user": login, "body": c["body"]})
            continue
        if login == author:
            continue
        row = {"id": c["id"], "reviewer": login, "path": c["path"],
               "line": c.get("original_line") or c.get("line"), "round": round_of(c["original_commit_id"]),
               "commit": c["original_commit_id"], "created_at": c["created_at"], "body": c["body"],
               "outdated": c.get("line") is None,  # GitHub: the commented lines changed later
               "replies": []}
        by_id[c["id"]] = row
        comments.append(row)
    for r in reviews:  # review bodies: no path; the round of the commit reviewed
        if len(r["body"] or "") >= 40:
            comments.append({"id": r["id"], "reviewer": r["user"]["login"], "path": None, "line": None,
                             "round": round_of(r["commit_id"]), "commit": r["commit_id"], "kind": "review-body",
                             "created_at": r["submitted_at"], "body": r["body"], "replies": []})
    for c in ic:  # PR conversation comments: no path, round by time
        login = c["user"]["login"]
        if login == author or is_bot(c["user"]) or len(c["body"]) < 40:
            continue
        prior = [r for r in reviews if r["submitted_at"] <= c["created_at"]]
        comments.append({"id": c["id"], "reviewer": login, "path": None, "line": None,
                         "round": round_of(prior[-1]["commit_id"]) if prior else None,
                         "commit": prior[-1]["commit_id"] if prior else None,
                         "created_at": c["created_at"], "body": c["body"], "replies": []})
    files = gh(f"repos/{repo}/pulls/{n}/files", True)
    new_add = sum(f["additions"] for f in files if f["status"] == "added")
    head1 = rounds[0] if rounds else pr["head"]["sha"]
    base = gh(f"repos/{repo}/compare/{pr['base']['ref']}...{head1}")["merge_base_commit"]["sha"]
    return {
        "repo": repo, "pr": n, "title": pr["title"], "author": author, "url": pr["html_url"],
        "state": "merged" if pr.get("merged_at") else pr["state"], "base_ref": pr["base"]["ref"],
        "base": base, "head": head1, "rounds": rounds, "head_final": pr["head"]["sha"],
        "created_at": pr["created_at"], "merged_at": pr.get("merged_at"),
        "additions": pr["additions"], "deletions": pr["deletions"], "changed_files": pr["changed_files"],
        "new_file_additions": new_add, "new_files": sum(f["status"] == "added" for f in files),
        "reviews": [{"reviewer": r["user"]["login"], "state": r["state"], "at": r["submitted_at"],
                     "round": round_of(r["commit_id"])} for r in reviews],
        "review_bodies": [{"reviewer": r["user"]["login"], "round": round_of(r["commit_id"]),
                           "state": r["state"], "body": r["body"]} for r in reviews if r["body"]],
        "comments": comments,
    }


def case_path(bench, n):
    """The case.json path of a PR in the bench."""
    return os.path.join(bench, "cases", str(n), "case.json")


def read_json(p):
    """The JSON in a file."""
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def load(bench, n):
    """The case of a PR."""
    return read_json(case_path(bench, n))


def save(bench, case):
    """Writes a case back to its case.json."""
    write_file(case_path(bench, case["pr"]), json.dumps(case, indent=1))


def cases(bench, prs=()):
    """The PR numbers with a case in the bench, sorted; only those in prs when given."""
    found = sorted(int(os.path.basename(os.path.dirname(p))) for p in glob.glob(f"{bench}/cases/*/case.json"))
    return [n for n in found if not prs or n in prs]


def collect(bench, repo, prs):
    """Collects each PR's case from GitHub and saves it, keeping the model labels and the checks of an
    earlier collect (checks only while round 1's head is the same)."""
    for n in prs:
        case = collect_case(repo, n)
        if os.path.exists(case_path(bench, n)):
            prev = load(bench, n)
            old = {c["id"]: c for c in prev["comments"]}
            for c in case["comments"]:
                for k in ("label", "structural"):  # model output survives a re-collect
                    if old.get(c["id"], {}).get(k):
                        c[k] = old[c["id"]][k]
            if prev.get("checks") and prev["head"] == case["head"]:
                case["checks"] = prev["checks"]
        save(bench, case)
        r1 = sum(c["round"] == 1 for c in case["comments"])
        print(f"#{n}: {len(case['comments'])} comments ({r1} in round 1), {len(case['rounds'])} rounds,"
              f" head {case['head'][:10]} base {case['base'][:10]}")


def model(prompt, system, schema, name):
    """One `claude -p` call with no tools or settings and a JSON schema; its structured output.
    Exits the script when the call fails."""
    cmd = ["claude", "-p", "--name", "🤖 bench label", "--model", name, "--tools", "", "--setting-sources", "",
           "--system-prompt", system, "--json-schema", json.dumps(schema), "--output-format", "json"]
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=900, check=False)
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        sys.exit(f"claude -p failed: {p.stderr[-2000:] or p.stdout[-2000:]}")
    if d.get("is_error") or not d.get("structured_output"):
        sys.exit(f"claude -p error: {str(d.get('result'))[:2000]}")
    return d["structured_output"]


def short(c, limit=1500):
    """A comment as the model reads it: id, reviewer, where, round, the body cut to limit and its replies."""
    body = c["body"] if len(c["body"]) <= limit else c["body"][:limit] + " …"
    replies = "\n".join(f"    reply by {r['user']}: {r['body'][:400]}" for r in c["replies"])
    where = f"{c['path']}:{c['line']}" if c["path"] else "(conversation)"
    return f"[{c['id']}] {c['reviewer']} on {where}, round {c['round']}\n{body}\n{replies}".rstrip()


def apply_tags(c):
    """The reviewer's own tag decides the severity: a tagged comment is m, except a
    duplicated rule or copied component, which stays S whatever the tag (the hand benchmark's
    convention). Model labels only; a user's label is never changed."""
    lab = c.get("label")
    if not lab or lab.get("by") == "user":
        return False
    lab.setdefault("model_sev", lab["sev"])
    sev = "m" if TAG.search(c["body"]) and lab["kind"] != "duplication" else lab["model_sev"]
    changed = sev != lab["sev"]
    lab["sev"] = sev
    return changed


def label(bench, prs, name):
    """Labels each case's unlabelled comments with one model call per case (sev, kind, gist), then applies the
    reviewers' own tags; saves the case."""
    for n in cases(bench, prs):
        case = load(bench, n)
        todo = [c for c in case["comments"] if not c.get("label")]
        if not todo:
            k = sum(apply_tags(c) for c in case["comments"])
            if k:
                save(bench, case)
            print(f"#{n}: all labelled" + (f", {k} re-tagged" if k else ""))
            continue
        prompt = (f"PR #{n}: {case['title']}\n\nLabel every comment below (one label per id).\n\n"
                  + "\n\n".join(short(c) for c in todo))
        out = model(prompt, RUBRIC, LABEL_SCHEMA, name)
        got = {x["id"]: x for x in out["labels"]}
        for c in todo:
            x = got.get(c["id"])
            if x:
                c["label"] = {"sev": x["sev"], "kind": x["kind"], "gist": x["gist"], "by": name}
        for c in case["comments"]:
            apply_tags(c)
        save(bench, case)
        s = sum(1 for c in case["comments"] if (c.get("label") or {}).get("sev") == "S")
        print(f"#{n}: labelled {len(got)}/{len(todo)}, {s} S of {len(case['comments'])}")


def review_text(review_dir):
    """The review's files under a folder joined into one text, capped; exits when there are none."""
    parts = []
    for f in REVIEW_FILES:
        for p in sorted(glob.glob(os.path.join(review_dir, "**", f), recursive=True)):
            with open(p, encoding="utf-8", errors="replace") as fh:
                parts.append(f"===== {os.path.relpath(p, review_dir)} =====\n{fh.read()}")
    text = "\n\n".join(parts)
    if not text:
        sys.exit(f"no review files ({', '.join(REVIEW_FILES)}) under {review_dir}")
    return text[:MAX_REVIEW_CHARS]


def score_text(case, rnd, text, name):
    """The model's match of a review's text against the labelled comments of one round.
    Exits when the round has no comments or one is unlabelled."""
    keys = [c for c in case["comments"] if c["round"] == rnd]
    if not keys:
        sys.exit(f"#{case['pr']}: no comments in round {rnd}")
    if any(not c.get("label") for c in keys):
        sys.exit(f"#{case['pr']}: unlabelled comments; run label first")
    prompt = (f"PR #{case['pr']}: {case['title']}, commit {case['rounds'][rnd - 1][:10]}.\n\n"
              "## Maintainers' comments (the answer key)\n\n"
              + "\n\n".join(f"{short(c, 800)}\n    gist: {c['label']['gist']}" for c in keys)
              + "\n\n## The review under test\n\n" + text)
    return model(prompt, MATCH, SCORE_SCHEMA, name)


def score(bench, n, review_dir, version, rnd, name):
    """Scores a review folder against a case's round and writes scores/<version>.json; prints the tally."""
    case = load(bench, n)
    out = score_text(case, rnd, review_text(review_dir), name)
    res = {"version": version, "review_dir": os.path.abspath(review_dir), "round": rnd, "model": name,
           "matches": out["matches"], "extra": out["extra"], "unsupported": out.get("unsupported", [])}
    write_file(os.path.join(bench, "cases", str(n), "scores", f"{version}.json"), json.dumps(res, indent=1))
    t = tally(case, res)
    print(f"#{n} {version}: S {t['S_hit']}+{t['S_part']}/2 of {t['S']}, m {t['m_hit']}+{t['m_part']}/2 of {t['m']},"
          f" extra {len(res['extra'])} ({sum(e['guess'] == 'real' for e in res['extra'])} real),"
          f" unsupported {len(res['unsupported'])}")


def controls(name, path=CONTROLS):
    """Score the constructed reviews in bench_controls.json; each must get its frozen verdict and
    unsupported count. Rerun whenever MATCH, SCORE_SCHEMA or the scoring model changes."""
    spec = read_json(path)
    case = spec["case"]
    fails = []
    for r in spec["reviews"]:
        out = score_text(case, 1, r["text"], name)
        got = {m["id"]: m["verdict"] for m in out["matches"]}
        for cid, want in r["expect"].items():
            if got.get(int(cid)) != want:
                fails.append(f"{r['name']}: comment {cid} {got.get(int(cid))}, expected {want}")
        n = len(out.get("unsupported", []))
        lo, hi = r["unsupported"]
        if not lo <= n <= hi:
            fails.append(f"{r['name']}: unsupported {n}, expected {lo}..{hi}")
        print(f"{r['name']}: {got} unsupported {n}")
    for f in fails:
        print("FAIL " + f)
    print(f"{len(spec['reviews']) - len({f.split(':')[0] for f in fails})} of {len(spec['reviews'])} controls hold")
    return 1 if fails else 0


def checked(case, rnd):
    """The ids of a round's comments that a flag-level deterministic check flagged nearby."""
    return {i for f in case.get("checks", {}).get("flags", [])
            if f.get("round") == rnd and f.get("level") == "flag" for i in f["matches"]}


def tally(case, res):
    """Counts of a score: S and m comments with their hits and partials, and U, the S comments no check
    flagged nearby."""
    sev = {c["id"]: c["label"]["sev"] for c in case["comments"] if c.get("label")}
    skip = checked(case, res["round"])
    t = {"S": 0, "S_hit": 0, "S_part": 0, "m": 0, "m_hit": 0, "m_part": 0, "U": 0, "U_hit": 0, "U_part": 0}
    for m in res["matches"]:
        s = sev.get(m["id"])
        if not s:
            continue
        t[s] += 1
        t[f"{s}_hit"] += m["verdict"] == "HIT"
        t[f"{s}_part"] += m["verdict"] == "PARTIAL"
        if s == "S" and m["id"] not in skip:
            t["U"] += 1
            t["U_hit"] += m["verdict"] == "HIT"
            t["U_part"] += m["verdict"] == "PARTIAL"
    return t


def run_stats(res):
    """The stats.json of the scored review run, or {} without one."""
    p = os.path.join(res.get("review_dir", ""), "stats.json")
    return read_json(p) if os.path.exists(p) else {}


def recall(hit, part, total):
    """Recall as a percentage, a partial counting half; "-" when there is nothing to find."""
    return f"{(hit + part / 2) / total:.0%}" if total else "-"


def tokens(st):
    """Usage tokens in millions, or "-"."""
    return f"{st['usage_tokens'] / 1e6:.2f}M" if st.get("usage_tokens") else "-"


def report(bench, names):
    """Writes report.md: recall per version and case, comments per case and the per-comment matrix, and
    prints one line per version. No model."""
    rows, matrix, totals = [], [], {}
    for n in cases(bench):
        case = load(bench, n)
        scores = {os.path.basename(p)[:-5]: read_json(p)
                  for p in sorted(glob.glob(f"{bench}/cases/{n}/scores/*.json"))}
        if names:
            scores = {k: v for k, v in scores.items() if k in names}
        if not scores:
            continue
        vers = list(scores)
        for v, res in scores.items():
            t = tally(case, res)
            real = sum(e["guess"] == "real" for e in res["extra"])
            uns = len(res.get("unsupported", [])) if "unsupported" in res else None
            st = run_stats(res)
            rows.append(f"| #{n} | {v} | {t['S_hit']} / {t['S_part']} / {t['S']} | {recall(t['S_hit'], t['S_part'], t['S'])}"
                        f" | {recall(t['U_hit'], t['U_part'], t['U'])} | {recall(t['m_hit'], t['m_part'], t['m'])}"
                        f" | {len(res['extra'])} ({real}) | {'-' if uns is None else uns} | {st.get('wall_min', '-')} | {tokens(st)} |")
            tot = totals.setdefault(v, {k: 0 for k in t} | {"extra": 0, "real": 0, "unsupported": 0, "graded": 0,
                                                          "wall_min": 0, "usage_tokens": 0, "runs": 0})
            for k in t:
                tot[k] += t[k]
            tot["extra"] += len(res["extra"])
            tot["real"] += real
            if uns is not None:
                tot["unsupported"] += uns
                tot["graded"] += 1
            if st:
                tot["runs"] += 1
                tot["wall_min"] += st["wall_min"]
                tot["usage_tokens"] += st["usage_tokens"]
        by = {v: {m["id"]: m["verdict"] for m in scores[v]["matches"]} for v in vers}
        matrix += ["", f"### #{n} {case['title']}", "",
                   "| id | where | gist | sev | " + " | ".join(vers) + " |",
                   "| --- | --- | --- | --- | " + " | ".join("---" for _ in vers) + " |"]
        rnd = scores[vers[0]]["round"]
        for c in case["comments"]:
            if c["round"] != rnd or not c.get("label"):
                continue
            where = f"{os.path.basename(c['path'])}:{c['line']}" if c["path"] else "-"
            matrix.append(f"| {c['id']} | {where} | {c['label']['gist'].replace('|', '/')} | {c['label']['sev']} | "
                          + " | ".join(by[v].get(c["id"], "?") for v in vers) + " |")
    esc = ["", "## Comments per case (round 1)", "", "| case | author | S | m | title |", "| --- | --- | --- | --- | --- |"]
    for n in cases(bench):
        case = load(bench, n)
        r1 = [c for c in case["comments"] if c["round"] == 1 and c.get("label")]
        esc.append(f"| #{n} | {case['author']} | {sum(c['label']['sev'] == 'S' for c in r1)}"
                   f" | {sum(c['label']['sev'] == 'm' for c in r1)} | {case['title'].replace('|', '/')} |")
    lines = ["# Review benchmark", "",
             "Recall counts a PARTIAL as half. Extra = findings no maintainer raised (scorer's guess of real ones).",
             "S recall w/o checks = S comments no flag-level deterministic check flagged nearby (bench.py checks): the reviewer's own share.",
             "Minutes and tokens (input + cache writes + output) come from the run's stats.json (bench_replay.py).", "",
             ("Unsupported = findings stated as fact that the review's own evidence doesn't show (the false-positive"
             " count; '-' for scores made before 2026-11-21). Scorer checked by `bench.py controls`."), "",
             "## Totals", "", ("| version | S hit / partial / total | S recall | S recall w/o checks | m recall | extra (real)"
             " | unsupported | runs | minutes | usage tokens |"),
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for v, t in totals.items():
        lines.append(f"| {v} | {t['S_hit']} / {t['S_part']} / {t['S']} | {recall(t['S_hit'], t['S_part'], t['S'])}"
                     f" | {recall(t['U_hit'], t['U_part'], t['U'])} | {recall(t['m_hit'], t['m_part'], t['m'])}"
                     f" | {t['extra']} ({t['real']}) | {t['unsupported'] if t['graded'] else '-'} | {t['runs']}"
                     f" | {round(t['wall_min'])} | {tokens(t)} |")
    lines += ["", "## Per case", "", ("| case | version | S hit / partial / total | S recall | S recall w/o checks | m recall"
              " | extra (real) | unsupported | minutes | usage tokens |"),
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"] + rows + esc + ["", "## Per comment"] + matrix
    p = os.path.join(bench, "report.md")
    write_file(p, "\n".join(lines) + "\n")
    print(p)
    for v, t in totals.items():
        print(f"{v}: S recall {recall(t['S_hit'], t['S_part'], t['S'])} ({t['S']} S comments),"
              f" w/o checks {recall(t['U_hit'], t['U_part'], t['U'])}, extra {t['extra']},"
              f" {round(t['wall_min'])} min, {tokens(t)} over {t['runs']} runs")


def structural(bench, prs, name):
    """Classifies each case's unclassified comments as structural or not with their rule and tool kind
    (one model call per case); saves the case."""
    for n in cases(bench, prs):
        case = load(bench, n)
        todo = [c for c in case["comments"] if "structural" not in c]
        if not todo:
            continue
        prompt = (f"PR #{n}: {case['title']}\n\nClassify every comment below (one item per id).\n\n"
                  + "\n\n".join(short(c, 1200) for c in todo))
        got = {x["id"]: x for x in model(prompt, STRUCT, STRUCT_SCHEMA, name)["items"]}
        for c in todo:
            x = got.get(c["id"])
            if x:
                c["structural"] = {"is": x["structural"], "family": x["family"], "engine": x["engine"], "by": name}
        save(bench, case)
        k = sum(1 for c in case["comments"] if (c.get("structural") or {}).get("is"))
        print(f"#{n}: {k} structural of {len(case['comments'])}")


def families(bench, name):
    """Groups every structural comment into rule families with one model call, writes families.json and
    renders families.md."""
    rows = []
    for n in cases(bench):
        for c in load(bench, n)["comments"]:
            st = c.get("structural") or {}
            if st.get("is"):
                rows.append(f"[{c['id']}] #{n} {c['path'] or '-'} | {st['engine']} | {st['family']}")
    prompt = ("Group these structural review comments into families: one family per general rule; merge\n"
              "rules that say the same thing in other words; keep different directions or targets apart.\n"
              "id = short kebab-case slug. rule = one sentence. engine = the best tool kind from the\n"
              "items. comments = every id in the family. Every id goes in exactly one family.\n\n"
              + "\n".join(rows))
    out = model(prompt, "You group code review comments by the rule they ask for.", FAMILY_SCHEMA, name)
    fams = sorted(out["families"], key=lambda f: -len(f["comments"]))
    prs = {}
    for n in cases(bench):
        for c in load(bench, n)["comments"]:
            prs[c["id"]] = n
    for f in fams:
        f["prs"] = sorted({prs[i] for i in f["comments"] if i in prs})
    write_file(f"{bench}/families.json", json.dumps(fams, indent=1))
    render_families(bench)


def area_of(path):
    """Frontend or backend by a commented path's folder, else other; None without a path."""
    if not path:
        return None
    if "frontend/" in path:
        return "frontend"
    if "backend/" in path:
        return "backend"
    return "other"


def render_families(bench):
    """families.md from families.json (no model): sections per area (frontend, backend, both),
    from the paths of each family's comments."""
    fams = read_json(f"{bench}/families.json")
    by_id, repo = {}, None
    for n in cases(bench):
        case = load(bench, n)
        repo = case["repo"]
        for c in case["comments"]:
            by_id[c["id"]] = (n, c)
    sections = {"frontend": [], "backend": [], "frontend + backend": [], "other": []}
    for f in fams:
        areas = {area_of(by_id[i][1]["path"]) for i in f["comments"] if i in by_id} - {None}
        key = (areas.pop() if len(areas) == 1 else "frontend + backend" if {"frontend", "backend"} <= areas
               else "other") if areas else "other"
        sections[key].append(f)
    total = sum(len(f["comments"]) for f in fams)
    lines = ["# Structural families", "",
             (f"{total} structural comments in {len(fams)} families, from {len(cases(bench))} PRs. Model "
             "proposal: check every row; edit families.json, then `bench.py families-md` to re-render."),
             ("Area comes from the commented files. A family on 2+ PRs is a candidate check; the rest go "
             "to review rules."), ""]
    for name, fs in sections.items():
        if not fs:
            continue
        fs.sort(key=lambda f: (-len(f["prs"]), -len(f["comments"])))
        lines += [f"## {name.capitalize()} ({len(fs)} families, {sum(len(f['comments']) for f in fs)} comments)", "",
                  "| family | PRs | comments | engine | rule | examples |", "| --- | --- | --- | --- | --- | --- |"]
        for f in fs:
            ex = ", ".join(f"[#{by_id[i][0]}](https://github.com/{repo}/pull/{by_id[i][0]}#discussion_r{i})"
                           for i in f["comments"][:3] if i in by_id and by_id[i][1]["path"])
            lines.append(f"| {f['id']} | {len(f['prs'])} | {len(f['comments'])} | {f['engine']} |"
                         f" {f['rule'].replace('|', '/')} | {ex or '-'} |")
        lines.append("")
    write_file(f"{bench}/families.md", "\n".join(lines))
    print(f"{bench}/families.md")


def _parse_boundaries(text):
    """import-linter '-   a.b -> c.d (l.36)' and dependency-cruiser 'error <rule>: a → b' lines."""
    out = []
    for m in re.finditer(r"^-\s+([\w.]+) -> ([\w.]+) \(l\.(\d+)", text, re.M):
        out.append({"kind": "import-linter", "from": m.group(1), "to": m.group(2), "line": int(m.group(3))})
    for m in re.finditer(r"^ast-grep (?!ERROR)(\S+): (\S+):(\d+) (.*)$", text, re.M):
        out.append({"kind": "ast-grep", "rule": m.group(1), "from": m.group(2), "to": f"{m.group(1)}: {m.group(4)}",
                    "line": int(m.group(3))})
    for m in re.finditer(r"^ast-grep ERROR.*$", text, re.M):
        out.append({"kind": "error", "from": "--backend", "to": m.group(0), "line": None})
    for m in re.finditer(r"^\s*(?:error|warn)\s+(\S+?):\s+(\S+)\s+(?:→|->)\s+(\S+)", text, re.M):
        out.append({"kind": "depcruise", "rule": m.group(1), "from": m.group(2), "to": m.group(3), "line": None})
    return out


def _module_path(wt, mod):
    """The file of a dotted Python module in the worktree; a path is returned as it is, an unknown
    module as its guessed .py path."""
    if "/" in mod:
        return mod
    rel = mod.replace(".", "/")
    roots = ["backend/src"] + sorted(os.path.relpath(d, wt) for d in glob.glob(os.path.join(wt, "*", "backend", "src")))
    for root in roots:
        for cand in (f"{root}/{rel}.py", f"{root}/{rel}/__init__.py"):
            if os.path.exists(os.path.join(wt, cand)):
                return cand
    return rel + ".py"


def _boundary_run(wt, cmd, sha, sides=("--backend", "--frontend")):
    """Violations at sha, per side (backend / frontend), cached by (sha, side): a base shared by
    several rounds or PRs is checked once. Sides are passed to the command as its last argument."""
    out, todo = [], []
    for side in sides:
        if (sha, side) in _BOUNDARY_CACHE:
            out += _BOUNDARY_CACHE[(sha, side)]
        else:
            todo.append(side)
    if todo:
        subprocess.run(["git", "-C", wt, "checkout", "-q", "--detach", "-f", sha], check=True)
        for side in todo:
            p = subprocess.run(["bash", "-c", cmd.replace("{WT}", wt) + " " + side], capture_output=True, text=True, check=False)
            text = p.stdout + p.stderr
            found = _parse_boundaries(text)
            ran = "Contracts:" in text if side == "--backend" else ("dependencies cruised" in text or "error " in text)
            if not ran:  # the tool stopped before checking: never read that as "no violations"
                found.append({"kind": "error", "from": side, "to": text.strip().splitlines()[-1][:150] if text.strip() else "no output",
                              "line": None})
            _BOUNDARY_CACHE[(sha, side)] = found
            out += _BOUNDARY_CACHE[(sha, side)]
    return out


def _sides(repo_dir, base, sha):
    """Which boundary sides the diff touches: no frontend file changed → no dependency-cruiser run."""
    names = subprocess.run(["git", "-C", repo_dir, "diff", "--name-only", f"{base}..{sha}"],
                           capture_output=True, text=True, check=True).stdout.split()
    sides = []
    if any(n.endswith(".py") for n in names):
        sides.append("--backend")
    if any(n.endswith((".js", ".ts", ".vue", ".mjs", ".cjs")) for n in names):
        sides.append("--frontend")
    return tuple(sides)


def _flags_at(repo_dir, wt, profile, boundary, base, sha, jf):
    """The flags of the deterministic checks on base..sha: diff_guard items, and the boundary violations
    the commit adds over base (or a boundary check that did not run)."""
    subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "diff_guard.py"),
                    repo_dir, base, "--head", sha, "--profile", profile, "--json", jf],
                   capture_output=True, text=True, check=False)
    flags = []
    if os.path.exists(jf):
        for it in read_json(jf).get("items", []):
            path, _, line = it["where"].partition(":")
            flags.append({"tool": f"diff_guard:{it['guard']}", "level": it["severity"], "path": path,
                          "line": int(line) if line.isdigit() else None, "what": it["what"][:200]})
    sides = _sides(repo_dir, base, sha) if boundary else ()
    if sides:
        seen_base = {(v["from"], v["to"]) for v in _boundary_run(wt, boundary, base, sides)}
        for v in _boundary_run(wt, boundary, sha, sides):
            if v["kind"] == "error":
                flags.append({"tool": "boundary:error", "level": "error", "path": "", "line": None,
                              "what": f"{v['from']} check did not run: {v['to']}"})
            elif (v["from"], v["to"]) not in seen_base:
                flags.append({"tool": f"boundary:{v['kind']}", "level": "flag", "path": _module_path(wt, v["from"]),
                              "line": v["line"], "what": f"{v['from']} -> {v['to']}", "modules": [v["from"], v["to"]]})
    return flags


def _matches(flag, c, window):
    """Inline comment: same file, within window lines (a boundary flag: anywhere in the importing
    file). A comment without a path (review body, conversation): it names the flagged file or one
    of the flagged modules."""
    if c["path"]:
        return c["path"] == flag["path"] and (flag["tool"].startswith("boundary") or (
            flag["line"] and c["line"] and abs(c["line"] - flag["line"]) <= window))
    names = {os.path.basename(flag["path"])}
    for m in flag.get("modules", []):
        names.add(".".join(m.split(".")[-2:]))
    return any(n and n in c["body"] for n in names)


def checks(bench, repo_dir, profile, wt, boundary, prs, window=15):
    """Run the deterministic checks on every reviewed commit of each case (one per review round)
    and match each round's flags to that round's comments. No model."""
    if not os.path.isdir(wt):
        subprocess.run(["git", "-C", repo_dir, "worktree", "add", "-q", "--detach", wt, "HEAD"], check=True)
    for n in cases(bench, prs):
        case = load(bench, n)
        if not case.get("reviews"):
            continue
        rounds = sorted({c["round"] for c in case["comments"] if c["round"]})
        flags = []
        for r in rounds:
            sha = case["rounds"][r - 1]
            for x in (case["base"], sha):
                if subprocess.run(["git", "-C", repo_dir, "cat-file", "-e", x + "^{commit}"], check=False).returncode:
                    subprocess.run(["git", "-C", repo_dir, "fetch", "-q", "origin", x], check=False)
            jf = os.path.join(bench, "cases", str(n), f"checks-r{r}-diff_guard.json")
            for f in _flags_at(repo_dir, wt, profile, boundary, case["base"], sha, jf):
                f["round"] = r
                f["matches"] = [c["id"] for c in case["comments"] if c["round"] == r and _matches(f, c, window)]
                flags.append(f)
        case["checks"] = {"flags": flags, "window": window, "rounds": rounds}
        save(bench, case)
        hit = {i for f in flags for i in f["matches"]}
        st = [c for c in case["comments"] if (c.get("structural") or {}).get("is")]
        print(f"#{n}: rounds {rounds}, {len(flags)} flags ({sum(f['level'] == 'flag' for f in flags)} flag-level),"
              f" {sum(c['id'] in hit for c in st)}/{len(st)} structural comments matched, {len(hit)} comments matched",
              flush=True)
    checks_report(bench)


def checks_report(bench):
    """Writes checks.md: each rule against the comment it came from, then the structural comments
    checks flagged, by family and by check. No model."""
    fams = read_json(f"{bench}/families.json") if os.path.exists(f"{bench}/families.json") else []
    fam_of = {i: f["id"] for f in fams for i in f["comments"]}
    by_tool = defaultdict(lambda: {"flags": 0, "matched": 0, "s_matched": 0})
    fam = defaultdict(lambda: {"total": 0, "caught": 0, "by": Counter(), "prs": set()})
    caught_rows, total_s = [], 0
    for n in cases(bench):
        case = load(bench, n)
        if "checks" not in case:
            continue
        by_c = defaultdict(set)
        for f in case["checks"]["flags"]:
            t = f"{f['tool']} ({f['level']})"
            by_tool[t]["flags"] += 1
            by_tool[t]["matched"] += bool(f["matches"])
            for i in f["matches"]:
                by_c[i].add(f["tool"])
        for c in case["comments"]:
            if not (c.get("structural") or {}).get("is"):
                continue
            total_s += 1
            fid = fam_of.get(c["id"], "(no family)")
            g = fam[fid]
            g["total"] += 1
            g["prs"].add(n)
            if by_c.get(c["id"]):
                g["caught"] += 1
                g["by"].update(by_c[c["id"]])
                caught_rows.append(f"| #{n} | {fid} | {c['path']}:{c['line']} | {', '.join(sorted(by_c[c['id']]))} |"
                                   f" {c['structural']['family'][:90].replace('|', '/')} |")
            for t in by_c.get(c["id"], ()):
                for k, v in by_tool.items():
                    if k.startswith(t + " "):
                        v["s_matched"] += 1
    caught = sum(g["caught"] for g in fam.values())
    src_lines = []
    if os.path.exists(f"{bench}/rule-sources.json"):
        src_lines = ["## Each rule against the comment it was written from", "",
                     "Must all pass: the rule exists because of that comment, on that commit.", "",
                     "| rule | PR | round | comment | result | flag |", "| --- | --- | --- | --- | --- | --- |"]
        for r in read_json(f"{bench}/rule-sources.json"):
            if not os.path.exists(case_path(bench, r["pr"])):
                src_lines.append(f"| {r['rule']} | #{r['pr']} | {r['round']} | {r['comment']} | NOT IN BENCH | - |")
                continue
            case = load(bench, r["pr"])
            if "checks" not in case or r["round"] not in case["checks"].get("rounds", []):
                src_lines.append(f"| {r['rule']} | #{r['pr']} | {r['round']} | {r['comment']} | NOT RUN | - |")
                continue
            com = next((c for c in case["comments"] if c["id"] == r["comment"]), {})
            hits = [f for f in case["checks"]["flags"] if f["round"] == r["round"]
                    and (r["expect"] in f["tool"] or r["expect"] in f["what"])
                    and (not r.get("expect2") or r["expect2"] in f["what"])
                    and (r["scope"] == "anywhere" or f["path"] == com.get("path"))]
            res = "PASS" if hits else ("BASELINED (selftest)" if r.get("baselined") else "**FAIL**")
            ex = (hits[0]["path"] + ":" + str(hits[0]["line"]) + " " + hits[0]["what"][:70]).replace("|", "/") if hits else "-"
            src_lines.append(f"| {r['rule']} | #{r['pr']} | {r['round']} | {r['comment']} | {res} | {ex} |")
        src_lines.append("")
    lines = ["# Deterministic checks against maintainers' comments", "", *src_lines,
             (f"Structural comments a check flagged near the commented line (same file, ±window lines; a boundary"
             f" flag counts for the whole importing file): **{caught} of {total_s}**. Near is not the same as"
             " the same problem: read the rows below. Checks written after these reviews (the boundary rules"
             " came from #3549 and others) are in-sample on those PRs."), "",
             "## By family", "", "| family | PRs | structural comments | flagged | by |", "| --- | --- | --- | --- | --- |"]
    for fid, g in sorted(fam.items(), key=lambda x: (-len(x[1]["prs"]), -x[1]["total"])):
        lines.append(f"| {fid} | {len(g['prs'])} | {g['total']} | {g['caught']} | "
                     f"{', '.join(f'{k} {v}' for k, v in g['by'].most_common()) or '-'} |")
    lines += ["", "## By check", "", "| check (level) | flags | near any comment | share | near a structural comment |",
              "| --- | --- | --- | --- | --- |"]
    for t, v in sorted(by_tool.items(), key=lambda x: -x[1]["flags"]):
        lines.append(f"| {t} | {v['flags']} | {v['matched']} | {v['matched'] / max(v['flags'], 1):.0%} | {v['s_matched']} |")
    lines += ["", "## Flagged structural comments", "", "| PR | family | where | checks | rule |",
              "| --- | --- | --- | --- | --- |"] + caught_rows
    write_file(f"{bench}/checks.md", "\n".join(lines) + "\n")
    print("\n".join(lines[2:3]))
    print(f"{bench}/checks.md")


def median(xs):
    """The median of the values that are not None, or None when there are none."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def days(a, b):
    """Days between two GitHub timestamps, or None when one is missing."""
    from datetime import datetime
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%SZ"
    return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds() / 86400


def outcomes(bench, me=None):
    """Outcome metrics per group (h0 PRs, the user's other PRs, everyone else), no model.
    h0 PRs are listed in <bench>/h0-prs.txt (one number per line)."""
    h0 = set()
    if os.path.exists(f"{bench}/h0-prs.txt"):
        with open(f"{bench}/h0-prs.txt", encoding="utf-8") as f:
            h0 = {int(x) for x in f.read().split() if x.isdigit()}
    groups = {}
    for n in cases(bench):
        c = load(bench, n)
        if not c.get("reviews") or "additions" not in c:
            continue
        g = "h0" if n in h0 else (f"{c['author']} (not h0)" if c["author"] == me else "others")
        share = c.get("new_file_additions", 0) / max(c["additions"], 1)
        size0 = c["additions"] + c["deletions"]
        g += " · small (<500)" if size0 < 500 else (" · big, mostly new files" if share >= 0.5 else " · big, mostly existing files")
        size = c["additions"] + c["deletions"]
        r1 = [x for x in c["comments"] if x["round"] == 1]
        later = [x for x in c["comments"] if (x["round"] or 0) > 1]
        groups.setdefault(g, []).append({
            "pr": n, "size": size, "rounds": len(c["rounds"]),
            "cr": any(r["state"] == "CHANGES_REQUESTED" for r in c["reviews"]),
            "days": days(c["created_at"], c.get("merged_at")),
            "r1": len(r1), "r1_per100": 100 * len(r1) / max(size, 1),
            "r1_changed": sum(x.get("outdated", False) for x in r1), "later": len(later), "new": share})
    lines = [("| group | PRs | size (median lines) | review rounds (median) | changes requested |"
             " days to merge (median) | 1st-round comments / PR | per 100 lines | 1st-round comments that changed code |"
             " later-round comments / PR |"), "|" + " --- |" * 10]
    for g, rows in sorted(groups.items()):
        k = len(rows)
        r1 = sum(r["r1"] for r in rows)
        d = median([r["days"] for r in rows])
        lines.append(f"| {g} | {k} | {median([r['size'] for r in rows]):.0f} | {median([r['rounds'] for r in rows]):.0f}"
                     f" | {sum(r['cr'] for r in rows) / k:.0%} | {'-' if d is None else f'{d:.1f}'}"
                     f" | {r1 / k:.1f} | {median([r['r1_per100'] for r in rows]):.2f}"
                     f" | {sum(r['r1_changed'] for r in rows) / max(r1, 1):.0%} | {sum(r['later'] for r in rows) / k:.1f} |")
    lines += ["", "Per PR:", "", "| group | PR | size | new-file share | rounds | CR | days | 1st-round | changed | later |",
              "|" + " --- |" * 10]
    for g, rows in sorted(groups.items()):
        for r in sorted(rows, key=lambda r: r["pr"]):
            dd = "-" if r["days"] is None else f"{r['days']:.1f}"
            lines.append(f"| {g} | #{r['pr']} | {r['size']} | {r['new']:.0%} | {r['rounds']} | {'yes' if r['cr'] else ''}"
                         f" | {dd} | {r['r1']} | {r['r1_changed']} | {r['later']} |")
    p = os.path.join(bench, "outcomes.md")
    write_file(p, "# Review outcomes\n\nNo model. Changed code: GitHub marks the comment outdated "
               "(its lines changed later). Groups: small = under 500 changed lines; big PRs split by "
               "whether half or more of the added lines are in new files. Stacked PRs count their "
               "parents' lines (GitHub's size). Bots and PRs without reviews are left out.\n\n"
               + "\n".join(lines) + "\n")
    print("\n".join(lines[:2 + len(groups)]))
    print(p)


def opt(args, flag, default=None, many=False):
    """The value after flag in the arguments (the last one; with many, all of them), else default."""
    vals = [args[i + 1] for i, a in enumerate(args) if a == flag and i + 1 < len(args)]
    return vals if many else (vals[-1] if vals else default)


def positional(args, flags):
    """The arguments that are neither one of the flags nor a flag's value."""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in flags:
            skip = True
        else:
            out.append(a)
    return out


def main(argv):
    """The command line: runs one of the subcommands; the usage when the command is unknown."""
    if not argv or argv[0] not in ("collect", "label", "score", "report", "outcomes", "structural", "families", "families-md",
                                   "checks", "controls"):
        sys.exit(__doc__)
    cmd, rest = argv[0], argv[1:]
    flags = ("--search", "--limit", "--model", "--name", "--round", "--me", "--repo", "--profile", "--wt", "--boundary")
    pos = positional(rest, flags)
    name = opt(rest, "--model", "sonnet")
    if cmd == "collect":
        bench, repo, prs = pos[0], pos[1], [int(x) for x in pos[2:]]
        q = opt(rest, "--search")
        if q:
            out = subprocess.run(["gh", "pr", "list", "-R", repo, "--state", "all", "--search", q,
                                  "--limit", opt(rest, "--limit", "30"), "--json", "number"],
                                 capture_output=True, text=True, check=True).stdout
            prs += [x["number"] for x in json.loads(out)]
        collect(bench, repo, prs)
    elif cmd == "label":
        label(pos[0], [int(x) for x in pos[1:]], name)
    elif cmd == "score":
        version = opt(rest, "--name") or sys.exit("score needs --name <version>")
        score(pos[0], int(pos[1]), pos[2], version, int(opt(rest, "--round", "1")), name)
    elif cmd == "controls":
        return controls(name)
    elif cmd == "structural":
        structural(pos[0], [int(x) for x in pos[1:]], name)
    elif cmd == "families":
        families(pos[0], name)
    elif cmd == "checks":
        checks(pos[0], opt(rest, "--repo"), opt(rest, "--profile"), opt(rest, "--wt"), opt(rest, "--boundary"),
               [int(x) for x in pos[1:]])
    elif cmd == "families-md":
        render_families(pos[0])
    elif cmd == "outcomes":
        outcomes(pos[0], opt(rest, "--me"))
    else:
        report(pos[0], opt(rest, "--name", many=True))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
