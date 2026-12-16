"""The mechanical parts of an h0 review, so the session spends its turns on judgment.

    python3 -I review_prep.py bundle <repo> <base> <head> --out <RAW>/facts/context.md [--max-lines 3000]
    python3 -I review_prep.py facts-plan --worktree <-dis> --head <sha> --base <sha> --out <RAW>/facts
                                         [--profile <profile.md>]
    python3 -I review_prep.py plan <repo> <base> <head> [--profile <profile.md>]
    python3 -I review_prep.py prompts --raw <RAW> --roles disbelieve,project-review[,…] --head <sha> --base <sha>
                                      (--task <id> --run <run> --round <N> | --pr <n> --run <run> [--round <K>])
                                      [--set NAME=VALUE]... [--flag NAME]...
    python3 -I review_prep.py ui-stack --main <MAIN> --worktree <-ui> --head <sha> --db <name> --run <run>
                                       --name <stack name> --out <RAW>/ui-stack --man <created.txt> [--profile …]
    python3 -I review_prep.py skeleton <RAW> --out <OUT>/report-draft.md --head <sha> --base <sha>

bundle: what a reviewer reads first, in one file: the commits with their messages, the diff stat, the
diff of non-test files with each changed Python function whole (`git diff -W`), then the test files'
diff. Past --max-lines the rest is listed by path, to read with `git show <head>:<path>`.

facts-plan: disbelieve_facts.py's plan from the profile's `facts_runs` (first match wins per test file):
    facts_runs:
      - {match: ["backend/tests/*test_*.py"], cmd: "just b test -n 2 {files}", rel: backend, parse: pytest}
Each entry with matching test files that exist at head gives one head run and one base run. Test files
no entry matches are printed: add their runs by hand. No `facts_runs`: exit 3, write the plan by hand.

plan: one line per decision the review makes from the diff alone: `frontend: yes|no` (the profile's
paths.frontend), `hunter: yes|no` (non-test lines changed >= review.hunter_min_lines, default 400).

prompts: each role's prompt from h0-review's references/reviewer-prompts.md, after h0-build's COMMON block
and before its "Reviewer reports" block, written to <RAW>/prompts/<role>.md. Values come from the task
(task.json), the profile and the arguments; --set fills or overrides any placeholder, --flag turns on a
`{if X: …}` part (task / pr follow the mode). Exit 1 names a placeholder left unfilled.

ui-stack: for the UI pass, before it starts: the worktree at head (no-push), the profile's
worktrees.setup, then the profile's stack.script start. Writes <out>.env (FE=, BE=, SHA=, rc=, log=)
and then <out>.done; appends worktree, db and stack lines to --man as each is made.

skeleton: the merged report's frame from the reviewers' saved replies (<RAW>/<reviewer>/*report*.md):
every finding row in one table sorted by file and line, rows on the same file within 15 lines marked as
possible duplicates, and the report's sections empty for triage to fill.
"""

import argparse
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

H0 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(H0 / "scripts"))
from disbelieve_facts import DEFAULT_GLOBS, is_test

PROMPTS = H0 / "skills" / "h0-build" / "references" / "prompts.md"
REVIEWER_PROMPTS = H0 / "skills" / "h0-review" / "references" / "reviewer-prompts.md"
ROLES = ("disbelieve", "hunter", "disbelieve-ui", "project-review", "dupe-sweep", "worries", "worries-2")
CHILD = ("role", "kind", "TAB", "path", "name or path", "done marker", "file", "pattern", "reason", "unit k/n",
         "what, plain words, at most 80 chars", "cmd", "your worktree", "profile\ncommand", "profile command",
         "the diff's files", "sha", "id")
ROW = re.compile(r"^\|\s*(P-\d+)\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*(.*?)\s*\|?\s*$")


def git(repo, *args, check=True):
    """Stdout of a git command run in repo, file names unescaped; raises CalledProcessError on failure unless
    check is False."""
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True,
                          text=True, check=check).stdout


def load_profile(path):
    """Every yaml block of the profile merged into one dict; empty when there is no profile file."""
    if not path or not Path(path).is_file():
        return {}
    import yaml
    conf = {}
    for block in re.findall(r"```ya?ml\n(.*?)```", Path(path).read_text(encoding="utf-8", errors="replace"), re.S):
        conf.update(yaml.safe_load(block) or {})
    return conf


def pget(conf, *keys, default=None):
    """The value at a key path in nested dicts; default when it is missing or empty."""
    v = conf
    for k in keys:
        v = v.get(k) if isinstance(v, dict) else None
    return default if v in (None, "") else v


def default_profile(ctx=None):
    """(_h0_context, its project/profile.md) found from the working folder; (None, None) when there is none."""
    from h0_tbase import find_ctx
    ctx = ctx or find_ctx()
    return (ctx, os.path.join(ctx, "project", "profile.md")) if ctx else (None, None)


def changed(repo, base, head):
    """(path, lines added plus deleted) of each file changed in base..head; 0 for a binary file."""
    rows = []
    for line in git(repo, "diff", "--numstat", "-z", "--no-renames", f"{base}..{head}").split("\0"):
        if not line:
            continue
        a, d, p = line.split("\t", 2)
        rows.append((p, 0 if a == "-" else int(a) + int(d)))
    return rows


def bundle(repo, base, head, max_lines):
    """The bundle text: commits, diff stat, the non-test diff then the test diff; files past max_lines are
    listed by path with how to read them."""
    files = [p for p, _ in changed(repo, base, head)]
    tests = [p for p in files if is_test(p, DEFAULT_GLOBS)]
    prod = [p for p in files if p not in tests]
    out = [f"# Change {head[:10]} on base {base[:10]}", "", "## Commits", "",
           git(repo, "log", "--reverse", "--format=### %h %s%n%n%b", f"{base}..{head}").strip(), "",
           "## Files", "", "```", git(repo, "diff", "--stat=120", f"{base}..{head}").rstrip(), "```", ""]
    left = []

    def add(title, paths, diff):
        """Appends a titled diff section file by file; a file that would pass max_lines goes to the left-out list."""
        out.extend([f"## {title}", ""])
        for p in paths:
            text = diff(p)
            if len(out) + text.count("\n") > max_lines:
                left.append(p)
            else:
                out.extend(["```diff", text.rstrip(), "```", ""])

    def prod_diff(p):
        """A non-test file's diff: for Python each changed function whole, unless that is far longer than the
        short diff."""
        short = git(repo, "diff", "-U8", f"{base}..{head}", "--", p)
        if not p.endswith(".py"):
            return short
        whole = python_diff(repo, base, head, p)
        return whole if whole.count("\n") <= max(200, 4 * short.count("\n")) else short

    add("Diff, non-test files (each changed Python function whole, unless that is far longer)", prod, prod_diff)
    add("Diff, test files", tests, lambda p: git(repo, "diff", "-U3", f"{base}..{head}", "--", p))
    if left:
        out.extend(["## Not included (over the size limit)", "",
                    *[f"- `{p}`: `git show {head[:12]}:{p}`, diff `git diff {base[:12]}..{head[:12]} -- {p}`"
                      for p in left], ""])
    return "\n".join(out) + "\n"


def python_diff(repo, base, head, path):
    """The file's diff with each changed Python function whole (`git diff --function-context`)."""
    with tempfile.NamedTemporaryFile("w", suffix=".attributes", encoding="utf-8") as attrs:
        attrs.write("*.py diff=python\n")
        attrs.flush()
        return git(repo, "-c", f"core.attributesFile={attrs.name}", "diff", "--function-context",
                   f"{base}..{head}", "--", path)


def workers():
    """Test workers for one run: half the idle cores, 2 to 8, at most one per free GB."""
    idle = (os.cpu_count() or 2) - os.getloadavg()[0]
    free_gb = 8
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            free_gb = next(int(x.split()[1]) for x in f if x.startswith("MemAvailable")) // 1048576
    except (OSError, StopIteration):
        pass
    return max(2, min(8, int(idle) // 2, free_gb))


def facts_plan(wt, head, base, out, profile_path):
    """(facts plan, test files no facts_runs entry matched); (None, []) when the profile has no facts_runs."""
    conf = load_profile(profile_path)
    entries = conf.get("facts_runs") or []
    if not entries:
        return None, []
    tests = [p for p, _ in changed(wt, base, head) if is_test(p, DEFAULT_GLOBS)]
    at_head = set(git(wt, "ls-tree", "-r", "-z", "--name-only", head, "--", *tests).split("\0")) if tests else set()
    groups, unmatched = {}, []
    for p in tests:
        if p not in at_head:
            continue
        for i, e in enumerate(entries):
            if any(fnmatch.fnmatch(p, m) for m in e["match"]):
                groups.setdefault(i, []).append(shlex.quote(os.path.relpath(p, e.get("rel", "."))))
                break
        else:
            unmatched.append(p)
    runs = []
    for i, files in sorted(groups.items()):
        e = entries[i]
        name = e.get("name") or re.sub(r"[^a-z0-9]+", "-", e["match"][0].split("*")[0].lower()).strip("-") or f"run{i}"
        cmd = e["cmd"].replace("{files}", " ".join(files)).replace("{workers}", str(workers()))
        for tree in ("head", "base"):
            runs.append({"name": f"{name}-{tree}", "cmd": cmd, "cwd": ".", "tree": tree,
                         "parse": e.get("parse", "rc"), "timeout": e.get("timeout", 1200)})
    plan = {"worktree": str(wt), "head": head, "base": base, "out": str(out), "runs": runs}
    if profile_path:
        plan["profile"] = str(profile_path)
    return plan, unmatched


def review_plan(repo, base, head, conf):
    """The `frontend:` and `hunter:` lines: whether the diff touches frontend paths and is big enough, with
    room for another reviewer, for a hunter."""
    files = changed(repo, base, head)
    prod_lines = sum(n for p, n in files if not is_test(p, DEFAULT_GLOBS))
    fe = pget(conf, "paths", "frontend", default=[]) or []
    frontend = any(fnmatch.fnmatch(p, g) for p, _ in files for g in fe)
    floor = int(pget(conf, "review", "hunter_min_lines", default=400))
    room = int(pget(conf, "resources", "max_subagents", default=2) or 2) >= 3
    why = f"non-test lines changed {prod_lines}, from {floor}"
    if prod_lines >= floor and not room:
        why += "; resources.max_subagents under 3 leaves it no room beside disbelieve and project-review"
    return [f"frontend: {'yes' if frontend else 'no'}",
            f"hunter: {'yes' if prod_lines >= floor and room else 'no'} ({why})"]


def blocks(path):
    """{section heading: its first code block} of a markdown file."""
    text = Path(path).read_text(encoding="utf-8")
    found = {}
    for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", text, re.S | re.M):
        code = re.search(r"```\n(.*?)```", m.group(2), re.S)
        if code:
            found[m.group(1).strip()] = code.group(1)
    return found


def resolve(text, flags):
    """The text with each `{if NAME: ...}` part kept when NAME is among the flags and dropped otherwise, nested
    parts included."""
    out, i = [], 0
    while i < len(text):
        j = text.find("{if ", i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        colon = text.index(":", j)
        name = text[j + 4:colon].strip()
        depth, k = 1, colon + 1
        while depth:
            if text.startswith("{if ", k):
                depth += 1
            elif text[k] == "}":
                depth -= 1
            k += 1
        if name in flags:
            out.append(resolve(text[colon + 1:k - 1].lstrip(" "), flags))
        i = k
    return re.sub(r"\n{3,}", "\n\n", "".join(out))


def fill(text, values):
    """The text with each `<NAME>` placeholder found in values replaced; unknown ones left as they are."""
    def sub(m):
        key = m.group(1)
        return str(values[key]) if key in values else m.group(0)
    return re.sub(r"<([^<>\n]{1,60})>", sub, text)


def leftovers(text):
    """Placeholders still unfilled in a prompt, placeholders meant for the reviewer's own children left out."""
    names = set(re.findall(r"<([A-Za-z_][A-Za-z0-9_ ./-]{0,40})>", text))
    return sorted(n for n in names if n not in CHILD and (n.isupper() or n in ("stage", "forbidden DBs",
                                                                               "heavy_mem", "heavy_timeout")))


def prompt_values(a, ctx, profile_path, conf):
    """Placeholder values for the reviewer prompts from the profile, the task (task mode) or the PR (PR mode),
    with --set values on top."""
    root = pget(conf, "worktrees", "root", default=os.path.expanduser("~/worktrees"))
    main = os.path.dirname(ctx) if ctx else ""
    raw = str(Path(a.raw).resolve())
    caps = conf.get("resources") or {}
    v = {"H0": str(H0), "B": str(H0 / "skills" / "h0-build"), "RUN": a.run, "HEAD": a.head, "BASE_SHA": a.base,
         "OUT": raw, "FACTS": f"{raw}/facts", "MAIN": main, "CTX": ctx or "", "PROFILE": profile_path or "",
         "heavy_mem": caps.get("heavy_mem", "8G"), "heavy_timeout": caps.get("heavy_timeout", 1200),
         "forbidden DBs": ", ".join(str(x) for x in pget(conf, "database", "forbidden", default=[]) or []) or "none",
         "MAP": f"{ctx}/project/map/" if ctx else "", "UI_STACK": f"{raw}/ui-stack",
         "DESIGN": "none", "APP_MAP": "none: report the ways in you find", "GLOSSARIES": "none"}
    v["CAP"] = (f"env H0_CAP_MEM={v['heavy_mem']} H0_CAP_TIMEOUT={v['heavy_timeout']} "
                f"H0_CAP_LOG={raw}/cap.log {H0}/scripts/cap.sh")
    if a.task:
        from h0_tbase import load, task_dir
        d = task_dir(ctx, a.task)
        task = load(d)
        res = task.get("resources") or {}
        n = a.round
        v.update({"stage": f"self-check:r{n}", "TARGET": f"task `{a.task}`", "ID": a.task, "IDS": a.task,
                  "TASK_DIR": d, "WT": res.get("worktree", ""), "BRANCH": res.get("branch", ""),
                  "DB": res.get("db", ""), "PARENT": task.get("parent") or "none",
                  "POINTER": f"h0-{a.task}-{a.run}-r{n}", "MAN": f"{Path(raw).parent}/created.txt",
                  "STEPS": f"{Path(raw).parent}/steps.txt",
                  "DIS_WT": f"{root}/h0-{a.task}-r{n}-dis", "RPR_WT": f"{root}/h0-{a.task}-r{n}-rpr",
                  "UI_WT": f"{root}/h0-{a.task}-r{n}-ui"})
        glos = [g for g in (f"{ctx}/project/glossary.md", str(Path(d).parent.parent / "glossary.md")) if os.path.isfile(g)]
        if glos:
            v["GLOSSARIES"] = ", ".join(glos)
    else:
        rk = f"-r{a.round}" if a.round >= 2 else ""
        v.update({"stage": "review", "TARGET": f"PR #{a.pr}", "ID": f"pr{a.pr}", "IDS": raw, "PR": a.pr,
                  "POINTER": f"pr{a.pr}", "MAN": f"{raw}/created.txt", "STEPS": f"{raw}/steps.txt",
                  "DIS_WT": f"{root}/review-{a.pr}{rk}-dis", "RPR_WT": f"{root}/review-{a.pr}{rk}-rpr",
                  "UI_WT": f"{root}/review-{a.pr}{rk}-ui"})
    for kv in a.set:
        key, _, value = kv.partition("=")
        v[key] = value
    return v


def prompts(a):
    """Writes each role's prompt to <RAW>/prompts/<role>.md; returns 1 when a role is unknown or a placeholder is
    left unfilled."""
    ctx, default = default_profile(a.ctx)
    profile_path = a.profile or default
    conf = load_profile(profile_path)
    v = prompt_values(a, ctx, profile_path, conf)
    flags = set(a.flag) | {"task" if a.task else "pr"} | ({"r2"} if a.task and a.round >= 2 else set())
    shared, roles = blocks(PROMPTS), blocks(REVIEWER_PROMPTS)
    out = Path(a.raw) / "prompts"
    out.mkdir(parents=True, exist_ok=True)
    problems = []
    for role in a.roles.split(","):
        block = "worries" if role == "worries-2" else role
        if block not in roles:
            problems.append(f"{role}: no such role ({', '.join(ROLES)})")
            continue
        head = [] if block == "worries" else [shared["COMMON"]]
        parts = head + [roles[block]] + ([] if role == "dupe-sweep" else [shared["Reviewer reports"]])
        text = fill(resolve("\n\n".join(p.rstrip() for p in parts), flags), {**v, "ROLE": role}).rstrip() + "\n"
        left = leftovers(text)
        if left:
            problems.append(f"{role}: unfilled {', '.join('<' + n + '>' for n in left)} (--set NAME=VALUE)")
        (out / f"{role}.md").write_text(text, encoding="utf-8")
        print(out / f"{role}.md")
    for p in problems:
        print(p, file=sys.stderr)
    return 1 if problems else 0


def keyed(text, keys):
    """{KEY: value} of the `KEY=value` lines of a script's output, for the keys asked."""
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in keys:
            out[key] = value.strip()
    return out


def ui_stack(a):
    """Makes the UI pass's worktree, runs the profile's setup and starts its stack, recording each made thing in
    --man; always writes <out>.env and <out>.done, even when a step fails. Returns 1 on failure."""
    conf = load_profile(a.profile or os.path.join(a.main, "_h0_context", "project", "profile.md"))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    log = out.parent / "logs"
    log.mkdir(exist_ok=True)
    env = {"rc": 0, "log": str(log / "ui-stack.log")}

    def note(kind, value):
        """Appends a made thing (worktree, db, cache, stack) to the --man file."""
        with open(a.man, "a", encoding="utf-8") as f:
            f.write(f"{kind}\t{value}\n")

    def step(cmd):
        """Runs a command with its stderr and stdout going to the ui-stack log; returns the completed process."""
        with open(env["log"], "a", encoding="utf-8") as f:
            f.write(f"$ {' '.join(cmd)}\n")
            f.flush()
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=f, text=True, check=False)
            f.write(r.stdout)
        return r

    try:
        if Path(a.worktree).exists():
            env["rc"] = "worktree exists (an earlier round's? each round names its own)"
            return 1
        if step(["git", "-C", a.main, "worktree", "add", "--detach", a.worktree, a.head]).returncode:
            env["rc"] = "worktree"
            return 1
        note("worktree", a.worktree)
        step([str(H0 / "scripts" / "no-push.sh"), a.worktree])
        setup = pget(conf, "worktrees", "setup")
        ctx = os.path.join(a.main, "_h0_context")
        if setup:
            r = step([setup.replace("<CTX>", ctx), a.worktree, a.db, os.path.basename(a.run.rstrip("/"))])
            note("db", a.db)
            for idx in keyed(r.stdout, ("CACHE_INDEX",)).values():
                note("cache", idx)
            if r.returncode:
                env["rc"] = f"setup {r.returncode}"
                return 1
        script = pget(conf, "stack", "script")
        if not script:
            env["rc"] = "no stack.script in the profile"
            return 1
        r = step([script.replace("<CTX>", ctx), "start", a.worktree, a.name])
        note("stack", a.name)
        env.update(keyed(r.stdout, ("FE", "BE", "SHA", "MODE")))
        env["rc"] = r.returncode
        return 0 if r.returncode == 0 else 1
    finally:
        Path(f"{out}.env").write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
        Path(f"{out}.done").write_text("", encoding="utf-8")


def where(loc):
    """(file, line) from a finding's location text; line 0 when it names none."""
    m = re.search(r"`?([\w./-]+\.\w+)(?::(\d+))?", loc)
    return (m.group(1), int(m.group(2) or 0)) if m else (loc.strip(), 0)


def skeleton(raw, head, base):
    """(report draft text, finding row count): every reviewer's finding rows in one table by file and line,
    neighbours within 15 lines marked, and the report's sections left empty."""
    rows = []
    for rep in sorted(Path(raw).glob("*/*report*.md")):
        for line in rep.read_text(encoding="utf-8").splitlines():
            m = ROW.match(line)
            if m:
                f, n = where(m.group(3))
                rows.append({"id": m.group(1), "source": rep.parent.name, "severity": m.group(2).strip(),
                             "location": m.group(3).strip(), "line": m.group(4).strip(), "file": f, "n": n})
    rows.sort(key=lambda r: (r["file"], r["n"], r["id"]))
    for r in rows:
        near = [o["id"] for o in rows if o is not r and o["file"] == r["file"] and abs(o["n"] - r["n"]) <= 15]
        r["near"] = ", ".join(near)
    facts = Path(raw) / "facts" / "facts.json"
    counts = ""
    if facts.is_file():
        data = json.loads(facts.read_text(encoding="utf-8"))
        counts = "; ".join(f"{r['name']} rc {r.get('rc')} {r.get('counts') or ''}" for r in data.get("runs", []))
    out = ["# Review of <target>: <one line verdict>", "",
           f"Head {head[:10]} on base {base[:10]} · reviewers: {', '.join(sorted({r['source'] for r in rows})) or 'none saved'}",
           f"Facts: {counts or 'no facts.json'} (RAW/facts/facts.md)", "",
           "## Rows to triage (delete this section once every row is in a bucket)", "",
           "| id | source | severity | location | one line | same place as |", "| --- | --- | --- | --- | --- | --- |",
           *[f"| {r['id']} | {r['source']} | {r['severity']} | {r['location']} | {r['line']} | {r['near']} |" for r in rows],
           "", "## Verdict", "", "## Review summary comment", "", "## Comments to post", "",
           "## Patch", "| id | severity | whose | from | location | what goes wrong, for whom | sources | evidence | commit |",
           "", "## Decision needed",
           "| id | severity | whose | from | location | what goes wrong | options, the recommended one first | question |",
           "", "## Follow-ups", "| id | severity | from | location | what goes wrong | evidence the base has it | impact | where it went |",
           "", "## Accept (edge case, risk accepted)", "| id | location | trigger | what the user sees | what a fix would need |",
           "", "## Dismissed", "| id | location | claim | why dismissed |", "", "## Not checked", ""]
    return "\n".join(out) + "\n", len(rows)


def parser():
    """The command-line parser: one subcommand per command in the module docstring."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bundle")
    b.add_argument("repo")
    b.add_argument("base")
    b.add_argument("head")
    b.add_argument("--out", required=True)
    b.add_argument("--max-lines", type=int, default=3000)
    f = sub.add_parser("facts-plan")
    for k in ("--worktree", "--head", "--base", "--out"):
        f.add_argument(k, required=True)
    f.add_argument("--profile")
    pl = sub.add_parser("plan")
    pl.add_argument("repo")
    pl.add_argument("base")
    pl.add_argument("head")
    pl.add_argument("--profile")
    pr = sub.add_parser("prompts")
    pr.add_argument("--raw", required=True)
    pr.add_argument("--roles", required=True)
    pr.add_argument("--head", required=True)
    pr.add_argument("--base", required=True)
    pr.add_argument("--run", required=True)
    pr.add_argument("--task")
    pr.add_argument("--round", type=int, default=1)
    pr.add_argument("--pr")
    pr.add_argument("--profile")
    pr.add_argument("--ctx")
    pr.add_argument("--set", action="append", default=[])
    pr.add_argument("--flag", action="append", default=[])
    u = sub.add_parser("ui-stack")
    for k in ("--main", "--worktree", "--head", "--db", "--run", "--name", "--out", "--man"):
        u.add_argument(k, required=True)
    u.add_argument("--profile")
    s = sub.add_parser("skeleton")
    s.add_argument("raw")
    s.add_argument("--out", required=True)
    s.add_argument("--head", required=True)
    s.add_argument("--base", required=True)
    return p


def run_bundle(a):
    """Writes the bundle to --out."""
    text = bundle(a.repo, a.base, a.head, a.max_lines)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"{a.out}: {text.count(chr(10))} lines")
    return 0


def run_facts_plan(a):
    """Writes facts-plan.json to --out and prints the test files no run covers; returns 3 when the profile has
    no facts_runs."""
    plan, unmatched = facts_plan(a.worktree, a.head, a.base, a.out, a.profile or default_profile()[1])
    if plan is None:
        print("no facts_runs in the profile: write the facts plan by hand", file=sys.stderr)
        return 3
    Path(a.out).mkdir(parents=True, exist_ok=True)
    target = Path(a.out) / "facts-plan.json"
    target.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"{target}: {len(plan['runs'])} runs")
    for u in unmatched:
        print(f"no run for: {u} (add one by hand)")
    return 0


def run_plan(a):
    print("\n".join(review_plan(a.repo, a.base, a.head, load_profile(a.profile or default_profile()[1]))))
    return 0


def run_prompts(a):
    """Writes the prompts; returns 2 unless exactly one of --task and --pr is given."""
    if bool(a.task) == bool(a.pr):
        print("give --task or --pr", file=sys.stderr)
        return 2
    return prompts(a)


def run_skeleton(a):
    """Writes the report draft to --out."""
    text, n = skeleton(a.raw, a.head, a.base)
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"{a.out}: {n} rows to triage")
    return 0


def main(argv=None):
    """Runs one command; returns its exit code."""
    a = parser().parse_args(argv)
    return {"bundle": run_bundle, "facts-plan": run_facts_plan, "plan": run_plan, "prompts": run_prompts,
            "ui-stack": ui_stack, "skeleton": run_skeleton}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
