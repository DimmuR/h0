"""Metrics of an h0 run (time, tokens, tests, reviews, decisions), for dashboards and analytics.

    python3 -I run_stats.py collect <run folder> [--session <id>]...  → <run>/metrics.json
    python3 -I run_stats.py index <_h0_context>       → <ctx>/metrics/runs.jsonl (one row per run)
    python3 -I run_stats.py archive <run folder> [--session <id>]...  → <ctx>/transcripts/, <run>/transcripts.md
    python3 -I run_stats.py yield <_h0_context> [--mode build|respond|all]  → <ctx>/metrics/stage-yield.md
    python3 -I run_stats.py archive-all <_h0_context>   (backfill every run that still has transcripts)

collect reads the run folder (state.md, run-log.md, cap.log, decisions.md, unknowns.md,
ledger.md, reviews/**/triage.md, ac-matrix.md), the worktree's git history, and the Claude
Code transcripts of the run: the sessions listed as `SESSION:` lines in state.md, or the one a
queue stage's session.log names (or given with --session), else the sessions under ~/.claude/projects that wrote the run's state.md
or run-log.md or launched subagents on its prompts/. Only transcript entries between the first and last mention of the run id
count, plus every subagent started in that window. Nothing is estimated by a model.

index rebuilds runs.jsonl from every run's metrics.json, so it is safe to re-run.
The page for one task is h0-report.py (task.json and metrics/stage-runs.jsonl), not this script.
"""

import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent_timing import BASH_KINDS, breakdown, ts
from h0_roadmap_map import write_file

SCHEMA = 1
SESSION_ROW = re.compile(r"^\| ([0-9a-f-]{36}) \|.*$", re.M)

# Subagent description → stage group, first match wins.
STAGES = [
    (r"^(h0 )?plan\b(?!.?review)", "plan"),
    (r"\bfix", "fixes"),
    (r"conformance|checkpoint|\bcp\d", "checkpoint"),  # conformance: runs before the merge
    (r"test.?audit|dupe|dup.?sweep", "review"),  # before "audit" below, which is plan-review's
    (r"plan.?review|decider|audit", "plan-review"),
    (r"intake|brief|assess|snapshot", "intake"),
    (r"disbelieve|project.?review|review", "review"),
    (r"implement|phase", "implement"),
    (r"\bplan", "plan"),
    (r"grill", "grill"),
    (r"research|scan|verify|investigat", "research"),
    (r"proof|video|screenshot|pr.?draft|show.?me|wrap", "wrap-up"),
]

TEST_CMD = re.compile(r"pytest|vitest|jest|(yarn|npm|pnpm)( run)? test|playwright test|just [bf]\w* test|mix (test|precommit)"
                      r"|cargo (test|nextest)|go test")
CAP_LINE = re.compile(r"^(\S+)\t(\d+)s\t(\d+)MB\trc=(\d+)\t(\S*)\t(.*)$")
FINDING_KIND = [
    ("plan/docs", re.compile(r"\bplan\b|\bD-\d|recorded decision|docstring|\bcomment|wording|copy\b|naming|\bdocs?\b", re.I)),
    ("tests", re.compile(r"\btests?\b|\bspec\b|untested|assert|mock|fixture|coverage|\bcells?\b|mutant", re.I)),
]


def iso(t):
    """Epoch seconds as a UTC ISO time; None for none."""
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else None


def read(path):
    """A file's text, or "" when it can't be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def records(path):
    """Yields the JSON lines of a transcript; lines that don't parse are skipped."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                pass


def text_of(content):
    """The text of a message's content, whether a string or a list of blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(b.get("text") or b.get("content")) for b in content if isinstance(b, dict))
    return ""


def stage_of(description):
    """The stage group a subagent's description belongs to (first STAGES match), else "other"."""
    d = (description or "").lower()
    for pat, label in STAGES:
        if re.search(pat, d):
            return label
    return "other"


def bash_kind(cmd):
    """The kind of a shell command by BASH_KINDS (first match), else "other"."""
    for pat, label in BASH_KINDS:
        if re.search(pat, cmd):
            return label
    return "other"


# ---------------------------------------------------------------- run folder files


def state_of(out):
    """The run's state.md fields (first value wins), its SESSIONS (from state.md, else session.log) and its mode
    (respond or build)."""
    s = {}
    for line in read(f"{out}/state.md").splitlines():
        m = re.match(r"^-?\s*([A-Za-z_]+):\s*(.*)$", line)
        if m and m.group(1) not in s:
            s[m.group(1)] = m.group(2).strip()
    s["SESSIONS"] = (re.findall(r"^SESSION:\s*(\S+)", read(f"{out}/state.md"), re.M)
                     or re.findall(r"^\S+ session ([0-9a-f-]{36})\b", read(f"{out}/session.log"), re.M)[:1])
    head = read(f"{out}/state.md")[:200].lower()
    s["mode"] = s.get("mode") or ("respond" if "respond" in head else "build")
    return s


def cap_runs(out):
    """The capped commands of the run from cap.log: start, seconds, peak MB, exit code, kind and command."""
    rows = []
    for line in read(f"{out}/cap.log").splitlines():
        m = CAP_LINE.match(line)
        if not m:
            continue
        when, secs, mb, rc, cwd, cmd = m.groups()
        t = datetime.fromisoformat(when).astimezone().timestamp()
        rows.append({"start": iso(t - int(secs)), "secs": int(secs), "peak_mb": int(mb),
                     "rc": int(rc), "kind": bash_kind(cmd), "cmd": cmd[:200]})
    return rows


def blocks(text, prefix):
    """### <prefix>-NNN — title blocks → (id, title, body)."""
    parts = re.split(rf"^###\s+({prefix}-\d+)\s*[—–-]?\s*(.*)$", text, flags=re.M)
    return [(parts[i], parts[i + 1].strip(), parts[i + 2]) for i in range(1, len(parts) - 2, 3)]


def field(body, name):
    """The value after `name:` in a block, up to a middle dot or line end; "" when missing."""
    m = re.search(rf"{name}:\s*([^·\n]+)", body, re.I)
    return m.group(1).strip() if m else ""


def decisions_of(out):
    """The run's decisions.md counted by who decided, confidence and how many need the user, with the rows."""
    rows = []
    for did, title, body in blocks(read(f"{out}/decisions.md"), "D"):
        needs = field(body, "Needs user").lower()
        rows.append({"id": did, "title": title[:120], "stage": field(body, "Stage"),
                     "by": field(body, "By").split(" ")[0].strip(",;").lower(),
                     "confidence": field(body, "Confidence").split(" ")[0].capitalize(),
                     "needs_user": needs.startswith("y") or "needs-user" in needs})
    return {"total": len(rows), "by": dict(Counter(r["by"] or "?" for r in rows)),
            "confidence": dict(Counter(r["confidence"] or "?" for r in rows)),
            "needs_user": sum(r["needs_user"] for r in rows), "rows": rows}


def unknowns_of(out):
    """The run's unknowns.md counted by severity, need of the user and answered, with the rows."""
    rows = []
    for uid, title, body in blocks(read(f"{out}/unknowns.md"), "U"):
        answer = re.search(r"^-?\s*Answer:(.*)$", body, re.M)
        rows.append({"id": uid, "title": title[:120], "severity": field(body, "Severity").lower(),
                     "needs_user": "NEEDS-USER" in body,
                     "answered": bool(answer and answer.group(1).strip())})
    return {"total": len(rows), "needs_user": sum(r["needs_user"] for r in rows),
            "answered": sum(r["answered"] for r in rows),
            "severity": dict(Counter(r["severity"] or "?" for r in rows)), "rows": rows}


def md_tables(text):
    """Every markdown table as a list of {lowercased header: cell} dicts."""
    tables, cur, head = [], None, None
    for line in text.splitlines() + [""]:
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if head is None:
                head = [c.lower() for c in cells]
                cur = []
            elif all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                continue
            else:
                cur.append(dict(zip(head, cells, strict=False)))
        elif head is not None:
            tables.append(cur)
            head = None
    return tables


def pick(row, *names):
    """The first non-empty cell among the given column names, else ""."""
    for n in names:
        if row.get(n):
            return row[n]
    return ""


def norm_severity(s):
    """A severity cell as one known word (critical … pre-existing), else the cell lowercased, "?" when empty."""
    s = s.lower()
    for word in ("critical", "major", "high", "medium", "minor", "low", "nit", "theoretical", "pre-existing"):
        if word in s or (word == "medium" and s.startswith("med")):
            return word
    return s or "?"


def norm_decision(s):
    """A decision cell as its leading uppercase word (FIX, REJECT, …), else its first word uppercased."""
    m = re.match(r"[A-Z][A-Z-]+", s.strip())
    return m.group(0).rstrip("-") if m else (s.split(" ")[0].upper() if s else "?")


def findings_of(out):
    """The review findings of the run from ledger.md and every triage.md, each id once, counted by severity and
    decision."""
    rows, seen = [], set()
    sources = [(f"{out}/ledger.md", None)] + [
        (p, os.path.relpath(os.path.dirname(p), f"{out}/reviews"))
        for p in sorted(glob.glob(f"{out}/reviews/**/triage.md", recursive=True))]
    for path, folder in sources:
        for table in md_tables(read(path)):
            for r in table:
                fid = pick(r, "id")
                decision = pick(r, "decision", "verdict")
                sev = pick(r, "severity", "sev")
                if not fid or not decision or not sev or fid in seen or decision in ("—", "-"):
                    continue
                seen.add(fid)
                rows.append({"id": fid, "stage": pick(r, "stage") or folder or "?",
                             "source": pick(r, "source", "reviewer"),
                             "severity": norm_severity(sev), "decision": norm_decision(decision),
                             "text": pick(r, "one line", "reason", "finding", "what")[:160]})
    return {"total": len(rows), "severity": dict(Counter(r["severity"] for r in rows)),
            "decision": dict(Counter(r["decision"] for r in rows)),
            "fixed": sum(r["decision"] == "FIX" for r in rows), "rows": rows}


def acs_of(out):
    """The acceptance criteria of ac-matrix.md with their status, counted by status."""
    rows = []
    for table in md_tables(read(f"{out}/ac-matrix.md")):
        for r in table:
            ac, status = pick(r, "ac", "id"), pick(r, "status")
            if ac and status:
                rows.append({"id": ac, "text": pick(r, "text (short)", "text")[:100],
                             "status": status.split(" ")[0].strip("*").lower()})
    return {"total": len(rows), "status": dict(Counter(r["status"] for r in rows)), "rows": rows}


def runlog_of(out, run_id):
    """The timestamped lines of run-log.md as [{t, text}]; a bare HH:MM is on the run's start day."""
    day = run_id[:10]
    rows = []
    for line in read(f"{out}/run-log.md").splitlines():
        line = line.lstrip("- ").strip()
        m = re.match(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?)\s+(.*)", line) or \
            re.match(r"^(\d\d:\d\d)\s+(.*)", line)
        if not m:
            continue
        stamp = m.group(1) if "T" in m.group(1) else f"{day}T{m.group(1)}"
        t = datetime.fromisoformat(stamp).astimezone().timestamp()
        rows.append({"t": iso(t), "text": m.group(2)[:240]})
    return rows


def git_of(state, out):
    # A respond run starts on the PR head (HEAD_SHA); its own work is what came after it.
    """The run's commits and lines added and removed in code and in tests, from the worktree's git (a respond run
    counts from the PR head), else from commits.txt and branch.patch in the run folder."""
    wt, head = state.get("WT", ""), state.get("BRANCH") or "HEAD"
    base = state.get("HEAD_SHA") if state["mode"] == "respond" else state.get("BASE_SHA", "")
    base = base or state.get("BASE_SHA", "")
    g = {"base": base[:10], "branch": state.get("BRANCH", "")}
    if os.path.isdir(wt) and base:
        def git(*a):
            return subprocess.run(["git", "-C", wt, *a], capture_output=True, text=True, check=False).stdout
        g["head"] = git("rev-parse", "--short=10", head).strip()
        g["commits"] = len(git("rev-list", f"{base}..{head}").split())
        numstat = git("diff", "--numstat", f"{base}...{head}")
    else:
        g["commits"] = len(read(f"{out}/commits.txt").splitlines()) or None
        numstat = ""
        patch = read(f"{out}/branch.patch")
        if patch:
            numstat = numstat_of_patch(patch)
    files = {"test": [0, 0, 0], "code": [0, 0, 0]}
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        kind = "test" if re.search(r"(^|/)tests?/|test_|\.spec\.|_test\.", parts[2]) else "code"
        files[kind][0] += 1
        files[kind][1] += int(parts[0])
        files[kind][2] += int(parts[1])
    for kind, (n, add, rem) in files.items():
        g[kind] = {"files": n, "added": add, "removed": rem}
    return g


def numstat_of_patch(patch):
    """`git diff --numstat` lines computed from a patch's text."""
    out, name, add, rem = [], None, 0, 0
    for line in patch.splitlines() + ["diff --git end"]:
        if line.startswith("diff --git"):
            if name:
                out.append(f"{add}\t{rem}\t{name}")
            name, add, rem = line.split(" b/", 1)[-1], 0, 0
        elif line.startswith("+") and not line.startswith("+++"):
            add += 1
        elif line.startswith("-") and not line.startswith("---"):
            rem += 1
    return "\n".join(out)


# ---------------------------------------------------------------- transcripts


def projects_dir():
    """Where Claude Code keeps its per-project transcripts."""
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")), "projects")


def slug(path):
    """A path as Claude Code names its project folder: each character other than a letter or digit as a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def find_sessions(state, out, given):
    """The transcript files of the run: the given or recorded session ids, else the sessions in the main
    checkout's or worktree's project folder that orchestrated this run."""
    ids = given or state["SESSIONS"]
    if ids:
        return [p for i in ids for p in glob.glob(f"{projects_dir()}/*/{i}.jsonl")]
    roots = {slug(state.get("MAIN", "")), slug(state.get("WT", ""))} - {""}
    found = []
    for d in glob.glob(f"{projects_dir()}/*"):
        if os.path.basename(d) not in roots:
            continue
        for path in glob.glob(f"{d}/*.jsonl"):
            if writes_run(path, out, state.get("RUN_ID", "")):
                found.append(path)
    return found


def writes_run(path, out, run_id):
    """True when the session is the run's orchestrator: it wrote the run's state.md or
    run-log.md, or launched a subagent on one of the run's prompt files."""
    with open(path, "rb") as f:
        if run_id.encode() not in f.read():
            return False
    for d in records(path):
        if d.get("type") != "assistant":
            continue
        for b in d.get("message", {}).get("content") or []:
            if not isinstance(b, dict) or b.get("type") != "tool_use":
                continue
            inp = b.get("input", {})
            fp = inp.get("file_path", "")
            if b["name"] in ("Agent", "Task") and f"{out}/prompts/" in inp.get("prompt", ""):
                return True
            if b["name"] in ("Write", "Edit") and fp.startswith(out) and fp.endswith(("state.md", "run-log.md")):
                return True
            for target in re.findall(r">>?\s*\"?(\S*(?:run-log|state)\.md)", inp.get("command", "")):
                if b["name"] == "Bash" and (target.startswith(out) or f"/{run_id}/" in target):
                    return True
    return False


def window(path, run_id, others=()):
    """First and last mention of the run id in the session. A session that runs several
    runs one after another (an h0-queue orchestrator) mentions earlier runs again later
    (status tables, summaries): the window then ends where the next run starts."""
    first = last = None
    starts = {}
    for d in records(path):
        if not d.get("timestamp"):
            continue
        text = json.dumps(d.get("message", ""))
        t = ts(d["timestamp"])
        if run_id in text:
            first = first if first is not None else t
            last = t
        for o in others:
            if o not in starts and o in text:
                starts[o] = t
    if first is not None:
        later = [t for t in starts.values() if t > first + 60]
        if later:
            last = min(last, min(later))
    return first, last


def log_end(out, run_id):
    """Local time of the run-log's last timestamped line ("- HH:MM ..." or "HH:MM — ..."),
    as epoch seconds plus a minute, or None. Lines are in order; a time earlier than the one
    before it by more than an hour means midnight passed."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})", run_id)
    times = re.findall(r"^(?:- )?(\d{1,2}):(\d{2})\b", read(f"{out}/run-log.md"), re.M)
    if not m or not times:
        return None
    day = datetime(*(int(x) for x in m.groups()[:3]))
    prev = datetime(*(int(x) for x in m.groups()))
    for h, mi in times:
        t = day.replace(hour=int(h), minute=int(mi))
        if t < prev - timedelta(hours=1):
            day += timedelta(days=1)
            t += timedelta(days=1)
        prev = max(prev, t)
    return prev.timestamp() + 60


def context_of(out):
    """The _h0_context folder a run folder (<ctx>/work/<ws>/tasks/.../runs/<id>) lives in, even when the
    project itself sits under a folder named work."""
    m = re.match(r"(.*)/work/[^/]+/tasks/", out)
    return m.group(1) if m else out.split("/work/")[0]


def sibling_runs(out, run_id):
    """Run ids that started after this one in the same _h0_context (a shared session moves on to them)."""
    ctx = context_of(out)
    ids = {os.path.basename(os.path.dirname(p)) for p in glob.glob(f"{ctx}/work/*/tasks/*/runs/*/state.md")}
    return sorted(i for i in ids if i > run_id)  # run ids sort by start time


def usage_of(recs):
    """Token sums (deduplicated by message id) and the peak context of one request."""
    by_id = {}
    for d in recs:
        m = d.get("message")
        if d.get("type") == "assistant" and isinstance(m, dict) and m.get("usage") and m.get("model") != "<synthetic>":
            by_id[m.get("id") or d.get("uuid")] = m
    models = defaultdict(lambda: defaultdict(int))
    peak = 0
    for m in by_id.values():
        u = m["usage"]
        cc = u.get("cache_creation") or {}
        w1h = cc.get("ephemeral_1h_input_tokens", 0)
        w5m = cc.get("ephemeral_5m_input_tokens", u.get("cache_creation_input_tokens", 0) - w1h)
        t = models[m.get("model", "?")]
        t["input"] += u.get("input_tokens", 0)
        t["output"] += u.get("output_tokens", 0)
        t["thinking"] += (u.get("output_tokens_details") or {}).get("thinking_tokens", 0)
        t["cache_read"] += u.get("cache_read_input_tokens", 0)
        t["cache_write_5m"] += w5m
        t["cache_write_1h"] += w1h
        t["requests"] += 1
        peak = max(peak, u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                   + u.get("cache_creation_input_tokens", 0))
    return tokens_total(models), peak


def tokens_total(models):
    """Per-model token counts summed into one, with the list of models."""
    tot = defaultdict(int)
    for t in models.values():
        for k, v in t.items():
            tot[k] += v
    tot = dict(tot)
    tot["models"] = sorted(models)
    return tot


def add_tokens(a, b):
    """Two token sums added key by key, the model lists merged."""
    out = dict(a)
    for k, v in b.items():
        if k == "models":
            out[k] = sorted(set(out.get(k, [])) | set(v))
        else:
            out[k] = out.get(k, 0) + v
    return out


def tests_of(recs, agent):
    """Test commands with their pass/fail counts, from Bash calls and results."""
    calls, out = {}, []
    for d in recs:
        content = d.get("message", {}).get("content") if isinstance(d.get("message"), dict) else None
        if not isinstance(content, list) or not d.get("timestamp"):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Bash":
                cmd = b.get("input", {}).get("command", "")
                if TEST_CMD.search(cmd) and "grep" not in cmd.split("|")[0]:
                    calls[b["id"]] = (cmd, ts(d["timestamp"]), b.get("input", {}).get("run_in_background"))
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                cmd, t0, bg = calls.pop(b["tool_use_id"])
                if bg:
                    continue
                counts = test_counts(text_of(b.get("content")))
                if not counts["known"]:
                    continue
                tool = "vitest" if re.search(r"vitest|yarn test|just f\w* test|jest", cmd) else \
                    "playwright" if "playwright" in cmd else "exunit" if re.search(r"mix (test|precommit)", cmd) else \
                    "cargo" if re.search(r"cargo (test|nextest)", cmd) else "go" if "go test" in cmd else "pytest"
                out.append({"agent": agent, "t": iso(t0), "secs": round(ts(d["timestamp"]) - t0),
                            "tool": tool, "cmd": cmd[:200], **counts})
    return out


def test_counts(text):
    """{passed, failed, errors, skipped, known, red} read from the tail of a test command's output (vitest,
    pytest-like or ExUnit summary lines); known is False when no summary was found."""
    tail = text[-4000:]
    vitest = re.findall(r"^\s*Tests\s+(.*)$", tail, re.M)
    line = vitest[-1] if vitest else ""
    if not line:
        lines = [l for l in tail.splitlines() if re.search(r"\d+ (passed|failed|error)", l)]
        line = lines[-1] if lines else ""
    c = {k: 0 for k in ("passed", "failed", "errors", "skipped")}
    for n, word in re.findall(r"(\d+) (passed|failed|errors?|skipped)", line):
        c["errors" if word.startswith("error") else word] += int(n)
    exunit = re.findall(r"(\d+) tests?, (\d+) failures?(?:, (\d+) (?:excluded|skipped))?", tail)
    if exunit and not line:
        total, failed, skipped = (int(x or 0) for x in exunit[-1])
        c.update(passed=total - failed, failed=failed, skipped=skipped)
        c["known"] = True
        c["red"] = failed > 0
        return c
    c["known"] = bool(re.search(r"\d+ (passed|failed|errors?)", line))
    c["red"] = c["failed"] + c["errors"] > 0
    return c


def human_of(recs, start, end):
    """Messages a person typed during the run, and how long the run waited for them."""
    msgs, wait, last_assistant = [], 0.0, None
    for d in recs:
        t = ts(d["timestamp"]) if d.get("timestamp") else None
        if t is None or t < start or t > end:
            continue
        if d.get("type") == "assistant":
            last_assistant = t
            continue
        if d.get("type") != "user" or d.get("isMeta") or d.get("isCompactSummary"):
            continue
        text = text_of(d.get("message", {}).get("content")) if not _has_tool_result(d) else ""
        text = re.sub(r"<(system-reminder|ide_[a-z_]+)>.*?</\1>", "", text, flags=re.S).strip()
        if not text or text.startswith(("<task-notification", "<command-", "This session is being continued",
                                         "[Request interrupted", "<local-command",
                                         "Another Claude session sent a message")) \
                or re.match(r"<(teammate|agent)-message", text):
            continue
        gap = t - last_assistant if last_assistant else 0
        wait += gap if gap > 120 else 0
        msgs.append({"t": iso(t), "text": text[:200]})
    return {"messages": len(msgs), "wait_s": round(wait), "rows": msgs}


def _has_tool_result(d):
    c = d.get("message", {}).get("content")
    return isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def agents_of(sessions, run_id, others=(), until=None):
    """Orchestrator windows and subagents of the run's sessions."""
    agents, tests, human = [], [], {"messages": 0, "wait_s": 0, "rows": []}
    for path in sessions:
        start, end = window(path, run_id, others)
        if start is None:
            continue
        if until and until > start:
            end = min(end, until)  # later mentions only read or report the finished run
        sid = os.path.basename(path)[:-6]
        sub = []
        metas = {}
        for meta in glob.glob(f"{path[:-6]}/subagents/agent-*.meta.json"):
            aid = os.path.basename(meta)[len("agent-"):-len(".meta.json")]
            tp = meta[:-len(".meta.json")] + ".jsonl"
            if not os.path.exists(tp):
                continue
            recs = list(records(tp))
            stamps = [ts(d["timestamp"]) for d in recs if d.get("timestamp")]
            if not stamps or not (start - 60 <= min(stamps) <= end + 60):
                continue
            metas[aid] = read_json(meta)
            sub.append((aid, recs, stamps))
        end = max([end] + [max(s) for _, _, s in sub])
        main = [d for d in records(path) if d.get("timestamp") and start <= ts(d["timestamp"]) <= end]
        h = human_of(main, start, end)
        human["messages"] += h["messages"]
        human["wait_s"] += h["wait_s"]
        human["rows"] += h["rows"]
        agents.append(agent_row(f"orchestrator {sid[:8]}", "orchestrator", "orchestrator", None, main,
                                start, end, sid))
        tests += tests_of(main, "orchestrator")
        for aid, recs, stamps in sub:
            meta = metas[aid]
            parent = meta.get("parentAgentId")
            desc = meta.get("description") or meta.get("name") or aid
            stage = stage_of(desc)
            if parent and parent in metas:
                stage = stage_of(metas[parent].get("description"))
            agents.append(agent_row(aid, desc, stage, parent, recs, min(stamps), max(stamps), sid))
            tests += tests_of(recs, desc)
    agents.sort(key=lambda a: a["start"])
    tests.sort(key=lambda t: t["t"])
    return agents, tests, human


def agent_row(aid, desc, stage, parent, recs, start, end, sid):
    """One agent's row: its window, tokens, peak context, turns, where its time went and its tool calls."""
    tokens, peak = usage_of(recs)
    total, count, turns, _ = breakdown(recs)
    tools = Counter()
    for d in recs:
        if d.get("type") == "assistant":
            for b in d.get("message", {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    tools[b["name"]] += 1
    return {"id": aid, "description": desc, "stage": stage, "parent": parent, "session": sid,
            "start": iso(start), "end": iso(end), "wall_s": round(end - start),
            "tokens": tokens, "peak_context": peak, "turns": len(turns),
            "median_turn_s": round(turns[len(turns) // 2], 1) if turns else 0,
            "time": {k: round(v) for k, v in sorted(total.items(), key=lambda kv: -kv[1]) if v >= 1},
            "tools": dict(tools.most_common())}


def merged(spans):
    """Time spans sorted and merged where they overlap."""
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def union_secs(spans):
    """Seconds covered by at least one of the spans."""
    return sum(e - s for s, e in merged(spans))


def overlap_secs(a, b):
    """Seconds covered by both sets of spans."""
    return sum(max(0, min(e1, e2) - max(s1, s2)) for s1, e1 in merged(a) for s2, e2 in merged(b))


def speed_of(state, agents, time_where, git, wall):
    """Ratios that compare runs of different sizes: where the wall time went, and how
    many turns the work took."""
    def spans(*stages):
        return [(ts(a["start"]), ts(a["end"])) for a in agents if a["stage"] in stages]
    impl = spans("implement")
    # Checkpoint reviews and their fixers; final-round fixers are review time, not checks.
    checks = [(ts(a["start"]), ts(a["end"])) for a in agents if a["stage"] == "checkpoint"
              or a["stage"] == "fixes" and re.search(r"checkpoint|\bcp\d", a.get("desc") or a.get("description") or "", re.I)]
    impl_agents = [a for a in agents if a["stage"] == "implement"]
    agent_time = sum(time_where.values()) or 1
    test_time = sum(v for k, v in time_where.items() if re.search(r"tests|vitest|playwright|mutants", k))
    lines = git["code"]["added"] + git["code"]["removed"] + git["test"]["added"] + git["test"]["removed"]
    turns = sum(a["turns"] for a in agents if a["stage"] != "orchestrator")
    return {
        "flow": state.get("FLOW", ""),
        "implement_min": round(union_secs(impl) / 60, 1),
        "implement_share": round(union_secs(impl) / wall, 2) if wall else None,
        "checks_blocking_min": round((union_secs(checks) - overlap_secs(checks, impl)) / 60, 1),
        "checks_overlapped_min": round(overlap_secs(checks, impl) / 60, 1),
        "model_share": round(time_where.get("model turns", 0) / agent_time, 2),
        "tests_share": round(test_time / agent_time, 2),
        "turns_per_phase": round(sum(a["turns"] for a in impl_agents) / len(impl_agents)) if impl_agents else None,
        "turns_per_100_lines": round(100 * turns / lines) if lines else None,
        "median_turn_s": round(sorted(a["median_turn_s"] for a in impl_agents)[len(impl_agents) // 2], 1) if impl_agents else None,
    }


# ---------------------------------------------------------------- collect / index


def collect(out, given_sessions=()):
    """The run's metrics from its folder, git and transcripts; writes <run>/metrics.json and returns it."""
    out = os.path.abspath(out).rstrip("/")
    state = state_of(out)
    run_id = state.get("RUN_ID") or os.path.basename(out)
    sessions = find_sessions(state, out, list(given_sessions))
    agents, tests, human = agents_of(sessions, run_id, sibling_runs(out, run_id),
                                   log_end(out, run_id))
    cap = cap_runs(out)

    spans = [(ts(a["start"]), ts(a["end"])) for a in agents]
    spans += [(ts(c["start"]), ts(c["start"]) + c["secs"]) for c in cap]
    start = min((s for s, _ in spans), default=None)
    end = max((e for _, e in spans), default=None)
    subs = [a for a in agents if a["stage"] != "orchestrator"]

    stages = defaultdict(lambda: {"agents": 0, "wall_s": 0, "turns": 0, "spans": [], "tokens": {}})
    for a in agents:
        g = stages[a["stage"]]
        g["agents"] += 1
        g["wall_s"] += a["wall_s"]
        g["turns"] += a["turns"]
        g["spans"].append((ts(a["start"]), ts(a["end"])))
        g["tokens"] = add_tokens(g["tokens"], a["tokens"])
    stage_rows = []
    for name, g in stages.items():
        stage_rows.append({"stage": name, "agents": g["agents"], "agent_s": g["wall_s"], "turns": g["turns"],
                           "elapsed_s": round(union_secs(g["spans"])),
                           "first": iso(min(s for s, _ in g["spans"])), "tokens": g["tokens"]})
    stage_rows.sort(key=lambda r: r["first"])

    time_where = Counter()
    for a in subs:
        for k, v in a["time"].items():
            time_where[k] += v

    tokens = {}
    for a in agents:
        tokens = add_tokens(tokens, a["tokens"])

    heavy = defaultdict(lambda: {"runs": 0, "secs": 0, "failed": 0, "peak_mb": 0})
    for c in cap:
        h = heavy[c["kind"]]
        h["runs"] += 1
        h["secs"] += c["secs"]
        h["failed"] += c["rc"] != 0
        h["peak_mb"] = max(h["peak_mb"], c["peak_mb"])

    test_sum = {"runs": len(tests), "red": sum(t["red"] for t in tests),
                "secs": sum(t["secs"] for t in tests), "by_tool": {}}
    for t in tests:
        b = test_sum["by_tool"].setdefault(t["tool"], {"runs": 0, "red": 0, "secs": 0, "max_passed": 0})
        b["runs"] += 1
        b["red"] += t["red"]
        b["secs"] += t["secs"]
        b["max_passed"] = max(b["max_passed"], t["passed"])

    git = git_of(state, out)
    m = {
        "schema": SCHEMA,
        "collected": iso(datetime.now().timestamp()),
        "run_id": run_id,
        "change_id": state.get("CHANGE_ID", ""),
        "work": os.path.basename(state.get("WORK", "")),
        "issue": (state.get("ISSUE") or state.get("issue") or "").split(" ")[0],
        "project": os.path.basename(state.get("MAIN", "")),
        "mode": state["mode"],
        "status": state.get("current", ""),
        "out": out,
        "sessions": [os.path.basename(p)[:-6] for p in sessions],
        "start": iso(start), "end": iso(end),
        "wall_s": round(end - start) if start else 0,
        "agent_s": sum(a["wall_s"] for a in subs),
        "busy_s": round(union_secs([(ts(a["start"]), ts(a["end"])) for a in subs])),
        "agents_n": len(subs),
        "tokens": tokens,
        "stages": stage_rows,
        "time_where": dict(time_where.most_common()),
        "speed": speed_of(state, agents, time_where, git, round(end - start) if start else 0),
        "agents": agents,
        "tests": {**test_sum, "rows": tests},
        "heavy": {"runs": len(cap), "secs": sum(c["secs"] for c in cap),
                  "peak_mb": max((c["peak_mb"] for c in cap), default=0),
                  "by_kind": dict(heavy), "rows": cap},
        "git": git,
        "decisions": decisions_of(out),
        "unknowns": unknowns_of(out),
        "findings": findings_of(out),
        "acs": acs_of(out),
        "human": human,
        "log": runlog_of(out, run_id),
    }
    write_file(f"{out}/metrics.json", json.dumps(m, indent=1))
    return m


def summary(m):
    """One flat row of a run for runs.jsonl."""
    t, g = m["tokens"], m["git"]
    return {
        "run_id": m["run_id"], "change_id": m["change_id"], "project": m["project"], "mode": m["mode"],
        "status": m["status"], "start": m["start"], "wall_min": round(m["wall_s"] / 60, 1),
        "busy_min": round(m["busy_s"] / 60, 1), "agent_min": round(m["agent_s"] / 60, 1),
        "agents": m["agents_n"], "turns": sum(a["turns"] for a in m["agents"]), "output_tokens": t.get("output", 0),
        "cache_read_tokens": t.get("cache_read", 0), "requests": t.get("requests", 0),
        "cache_write_tokens": t.get("cache_write_5m", 0) + t.get("cache_write_1h", 0),
        # what the weekly limit tracks best (calibrated 2026-11-09: ~1.8M of these per 1%)
        "usage_tokens": t.get("input", 0) + t.get("output", 0) + t.get("cache_write_5m", 0)
        + t.get("cache_write_1h", 0),
        "test_runs": m["tests"]["runs"], "test_red": m["tests"]["red"],
        "test_min": round(m["tests"]["secs"] / 60, 1), "heavy_min": round(m["heavy"]["secs"] / 60, 1),
        "commits": g.get("commits"), "code_added": g["code"]["added"], "test_added": g["test"]["added"],
        "decisions": m["decisions"]["total"], "needs_user": m["decisions"]["needs_user"] + m["unknowns"]["needs_user"],
        "unknowns": m["unknowns"]["total"], "findings": m["findings"]["total"], "fixed": m["findings"]["fixed"],
        "acs": m["acs"]["total"], "acs_covered": m["acs"]["status"].get("covered", 0),
        "human_messages": m["human"]["messages"], "human_wait_min": round(m["human"]["wait_s"] / 60, 1),
        **m.get("speed", {}),
    }


def all_metrics(ctx):
    """The paths of every run's metrics.json under the context."""
    return sorted(glob.glob(f"{ctx}/work/*/tasks/*/runs/*/metrics.json"))


def index(ctx):
    """Rebuilds metrics/runs.jsonl from every run's metrics.json, oldest first; returns (path, rows)."""
    rows = [summary(read_json(p)) for p in all_metrics(ctx)]
    rows.sort(key=lambda r: r["start"] or "")
    write_file(f"{ctx}/metrics/runs.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
    return f"{ctx}/metrics/runs.jsonl", len(rows)


def finding_kind(text):
    """What a fixed finding changed, by keywords: plan/docs, tests, else behaviour."""
    for kind, rx in FINDING_KIND:
        if rx.search(text or ""):
            return kind
    return "behaviour"


def stage_group(stage):
    """The yield report's stage group of a finding's stage."""
    s = (stage or "").lower()
    if s in ("", "?"):
        return "ledger (no stage)"
    if s.startswith("checkpoint") or s.startswith("cp"):
        return "checkpoint"
    if s.startswith("plan"):
        return "plan-review"
    if re.match(r"r\d", s) or "review" in s or "dupe" in s or "audit" in s or "ui" in s:
        return "review + fixes"
    return s or "ledger (no stage)"


def yield_report(ctx, mode="build"):
    """Per stage, over every run's metrics.json: critical-path minutes and what its findings
    became. Finding kinds come from keywords (heuristic): plan/docs, tests, behaviour."""
    stages = defaultdict(lambda: {"min": 0.0, "runs": 0, "found": 0, "hm": 0, "fix": Counter(), "rej": 0})
    runs = 0
    for path in all_metrics(ctx):
        m = read_json(path)
        if mode and m.get("mode") != mode:
            continue
        runs += 1
        subs = [(ts(a["start"]), ts(a["end"])) for a in m.get("agents", []) if a["stage"] != "orchestrator"]
        for st in m.get("stages", []):
            if st["stage"] == "orchestrator":  # only the time no subagent was running
                g, secs = "orchestrator alone", max(0, m.get("busy_s", 0) - union_secs(subs))
            else:
                g = "review + fixes" if st["stage"] in ("review", "fixes") else st["stage"]
                secs = st.get("elapsed_s", 0)
            stages[g]["min"] += secs / 60
            stages[g]["runs"] += 1
        for f in (m.get("findings") or {}).get("rows", []):
            if f["severity"] == "—" and f["decision"] not in ("FIX", "patch"):
                continue
            g = stages[stage_group(f["stage"])]
            g["found"] += 1
            g["hm"] += f["severity"] in ("high", "medium", "blocker", "critical", "major")
            if f["decision"] in ("FIX", "patch"):
                g["fix"][finding_kind(f["text"])] += 1
            elif f["decision"] in ("REJECT", "dismissed"):
                g["rej"] += 1
    lines = [f"# Stage yield ({runs} {mode or 'all'} runs)", "",
             ("Minutes = time the run waited on that stage (critical path), summed over runs. Fixed findings by "
             "kind (keyword heuristic): behaviour = changes what users get, tests, plan/docs. Orchestrator "
             "time is the glue between stages."), "",
             "| stage | minutes | per run | findings | high/medium | fixed: behaviour | fixed: tests | fixed: plan/docs | rejected | minutes per behaviour fix |",
             "|" + " --- |" * 10]
    for name, g in sorted(stages.items(), key=lambda x: -x[1]["min"]):
        b = g["fix"]["behaviour"]
        per = f"{g['min'] / b:.0f}" if b else "-"
        lines.append(f"| {name} | {g['min']:.0f} | {g['min'] / max(runs, 1):.0f} | {g['found']} | {g['hm']} | {b}"
                     f" | {g['fix']['tests']} | {g['fix']['plan/docs']} | {g['rej']} | {per} |")
    os.makedirs(f"{ctx}/metrics", exist_ok=True)
    dest = f"{ctx}/metrics/stage-yield.md"
    with open(dest, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return dest, lines


def _gz_copy(src, dest):
    """Copy src to dest (gzip) when dest is missing or older than src. True when copied."""
    if os.path.exists(dest) and os.path.getmtime(dest) >= os.path.getmtime(src):
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), prefix=".copy.", suffix=".tmp")
    with open(src, "rb") as fi, os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb") as fo:
        shutil.copyfileobj(fi, fo)
    os.replace(tmp, dest)
    return True


def earlier_rows(path, live):
    """The session rows and subagent sections of an earlier transcripts.md for sessions not in live:
    their originals are gone (cleanupPeriodDays) but the stored copies still belong to the run."""
    if not os.path.exists(path):
        return [], []
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rows = [m.group(0) for m in SESSION_ROW.finditer(text) if m.group(1) not in live]
    gone = {r.split()[1][:8] for r in rows}
    sections = []
    for block in text.split("\n## ")[1:]:
        head = block.split("\n", 1)[0].split()
        if head[1:] == ["subagents"] and head[0] in gone:
            sections += ["", "## " + block.rstrip("\n")]
    return rows, sections


def archive(out, given_sessions=()):
    """Keep the run's transcripts: Claude Code deletes them after cleanupPeriodDays (30 by
    default). Sessions are stored once per _h0_context, gzipped, under
    transcripts/<session>/ (a queue orchestrator's session serves several runs); the run
    folder gets transcripts.md with the run's window in each session and its subagents."""
    out = os.path.abspath(out).rstrip("/")
    state = state_of(out)
    run_id = state.get("RUN_ID") or os.path.basename(out)
    sessions = find_sessions(state, out, list(given_sessions))
    store = os.path.join(context_of(out), "transcripts")
    others = sibling_runs(out, run_id)
    rows, copied = [], 0
    for path in sessions:
        sid = os.path.basename(path)[:-6]
        dest = os.path.join(store, sid)
        copied += _gz_copy(path, f"{dest}/{sid}.jsonl.gz")
        start, end = window(path, run_id, others)
        subs = []
        for meta in sorted(glob.glob(f"{path[:-6]}/subagents/agent-*.meta.json")):
            tp = meta[:-len(".meta.json")] + ".jsonl"
            if not os.path.exists(tp):
                continue
            name = os.path.basename(tp)
            copied += _gz_copy(tp, f"{dest}/subagents/{name}.gz")
            if not os.path.exists(f"{dest}/subagents/{os.path.basename(meta)}"):
                shutil.copy2(meta, f"{dest}/subagents/{os.path.basename(meta)}")
            stamps = [ts(d["timestamp"]) for d in records(tp) if d.get("timestamp")]
            if start is not None and stamps and start - 60 <= min(stamps) <= end + 60:
                desc = read_json(meta).get("description") or ""
                subs.append((name[len("agent-"):-len(".jsonl")], iso(min(stamps)), desc))
        rows.append((sid, os.path.basename(os.path.dirname(path)),
                     iso(start) if start else "-", iso(end) if end else "-", subs))
    lines = [f"# Transcripts of {run_id}", "",
             ("Stored gzipped under `_h0_context/transcripts/<session>/` "
             "(`zcat <file> | jq` to read). Window = first to last mention of the run id."), "",
             "| Session | Project dir | Window start | Window end | Subagents in window |",
             "| --- | --- | --- | --- | --- |"]
    kept, kept_sections = earlier_rows(f"{out}/transcripts.md", {r[0] for r in rows})
    for sid, proj, s, e, subs in rows:
        lines.append(f"| {sid} | {proj} | {s} | {e} | {len(subs)} |")
    lines += kept
    for sid, _, _, _, subs in rows:
        if subs:
            lines += ["", f"## {sid[:8]} subagents", "", "| Agent | Start | Description |", "| --- | --- | --- |"]
            lines += [f"| {a} | {t} | {d.replace('|', '/')} |" for a, t, d in subs]
    lines += kept_sections
    with open(f"{out}/transcripts.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(rows) + len(kept), copied


def archive_all(ctx):
    """archive every run under ctx; returns (runs, sessions, files copied)."""
    runs = sorted({os.path.dirname(p) for name in ("state.md", "session.log")
                   for p in glob.glob(f"{ctx}/work/*/tasks/**/runs/*/{name}", recursive=True)})
    n_s = n_c = 0
    for p in runs:
        try:
            s, c = archive(p)
        except Exception as e:  # one broken run never stops the backfill
            print(f"{p}: {e}", file=sys.stderr)
            continue
        n_s, n_c = n_s + s, n_c + c
    return len(runs), n_s, n_c


def main(argv):
    """Runs collect, index, archive, archive-all or yield and prints a one-line summary (yield: its table)."""
    if len(argv) < 2 or argv[0] not in ("collect", "index", "archive", "archive-all", "yield"):
        sys.exit(__doc__)
    cmd, rest = argv[0], argv[1:]
    if cmd == "collect":
        sessions = [rest[i + 1] for i, a in enumerate(rest) if a == "--session"]
        m = collect(rest[0], sessions)
        s = summary(m)
        print(f"{m['out']}/metrics.json: {s['wall_min']} min, {s['agents']} agents, {s['turns']} model turns,"
              f" {s['test_runs']} test runs ({s['test_red']} red), {s['findings']} findings,"
              f" sessions {', '.join(x[:8] for x in m['sessions']) or 'none found'}")
    elif cmd == "yield":
        mode = rest[rest.index("--mode") + 1] if "--mode" in rest else "build"
        dest, lines = yield_report(os.path.abspath(rest[0]), None if mode == "all" else mode)
        print("\n".join(lines[4:]))
        print(dest)
    elif cmd == "archive":
        sessions = [rest[i + 1] for i, a in enumerate(rest) if a == "--session"]
        n, c = archive(rest[0], sessions)
        print(f"{rest[0]}/transcripts.md: {n} sessions, {c} files stored")
    elif cmd == "archive-all":
        r, n, c = archive_all(os.path.abspath(rest[0]))
        print(f"{rest[0]}/transcripts: {r} runs, {n} session links, {c} files stored")
    else:
        path, n = index(rest[0])
        print(f"{path}: {n} runs")


if __name__ == "__main__":
    main(sys.argv[1:])
