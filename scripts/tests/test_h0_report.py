import base64
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_report as hr
import h0_tbase
import h0_tlife

CLI = os.path.join(SCRIPTS, "h0-report.py")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
TASK_MD_EN = """# Two content updates

## Outcome

Two requests at once start one job. The second is refused. Nothing is copied twice. A fourth sentence.

## Acceptance criteria

- **AC-1** (source: ticket): a second content update is refused right away,
  with the usual error.
- **AC-2** (source: ticket): two simultaneous requests start one job.
- **AC-3** (source: ticket): tests send both requests at once.

## Out of scope
"""
AC_MATRIX = """# AC matrix

| row | status | evidence |
| --- | --- | --- |
| AC-1 second update refused | covered | test_a |
| AC-2 simultaneous | partial | test_b |
"""
QUESTIONS = """# Questions

## Q-1 The second request waits for the first, only for templates

blocks: no
recommended: A
confidence: medium
stage: refine, run run-refine-09:00

- **A** (recommended): lock → fine
Answer: A (decider)

## Q-2 Two sales at once can oversell a stock

blocks: yes
recommended: A
confidence: high
stage: self-check:r1, run run-r1-blocked

- **A** (recommended): lock
Answer: A (user, 2026-11-15)

## Q-3 Old previews stay public until the author republishes

blocks: provisional
recommended: A
confidence: medium
commit: abc1234
stage: plan, run run-plan
Answer:

## Q-4 The import keeps empty rows

blocks: provisional
recommended: A
confidence: medium
stage: plan, run run-plan
Answer: B (user, 2026-11-15)
"""
REPORT = """# Review of h0/x: approve after fixes

Head abc on base def · reviewers: disbelieve
Facts: head 580 passed, 0 failed

## Patch
| id | severity | location | what goes wrong, for whom | sources | evidence | commit |
| --- | --- | --- | --- | --- | --- | --- |
| B-1 | minor | a.py:1 | A deleted user's request fails with a server error | dupe | t | 8960e8a |
| B-2 | minor | b.py:2 | A docstring names the wrong lock | pr | read | d956762 |
| B-3 | major | c.py:3 | Two saves at once both pass the \\| limit | dis | t | 1144e7d |

## Decision needed
none

## Follow-ups
| id | severity | location | what goes wrong | why it existed before | where it went |
| --- | --- | --- | --- | --- | --- |
| B-4 | minor | d.py:4 | An admin deleting a user mid-request gets a 500 | base | follow-ups |

## Dismissed
| id | location | claim | why dismissed |
| --- | --- | --- | --- |
| P-1 | x | y | z |
| P-2 | x | y | z |
"""
HANDOVER = """# Handover: one job per user, also for simultaneous requests

Two requests sent at the same moment no longer both start a job.
Ready to post after the steps below.

## What's left before review

1. All 3 criteria pass ([results](checks/acceptance/results-proof.md)).
2. Bring it in as one commit:
   ```
   git reset --soft abc && git commit -m "fix"
   ```
   Then open the draft PR.

## Biggest risks

- **Admin deleting a user mid-request gets a 500.**
  Why: rare; retry works.
  Do: nothing.
  Rating: who admin · often rare · damage minor · undo easy
  Technical side: `a.py:1`
- **CI may flake in Firefox.**
  Why: ran only in Chromium.
  Do: watch the first CI run.
  Rating: who internal · often sometimes · damage minor · undo easy
  Technical side: probe `e2e.txt`

## Manual test script

No stand-ins. About five minutes.

1. Start the stack: `stack.sh start`.
2. Send two requests at once: one job starts.

Automated tests cover the lock.

## Known limitations

- **Other job types still have the race.**
  Why: out of scope.
  From: this change
  Change later: easy
  Do: nothing.
  Technical side: `b.py:2`
- **The import page is slow on phones.**
  Why: as before this change.
  From: base
  Change later: hard
  Do: nothing.
  Technical side: `c.py:3`

## Tour: how it was built

- The lock → `a.py`
"""


def h(stage, start, end, outcome="done", mode="auto", run=None, notes=""):
    return {"stage": stage, "mode": mode, "run": run or f"run-{stage.replace(':', '-')}-{start[11:16]}",
            "start": start, "end": end, "outcome": outcome, "notes": notes, "h0": "abc1234"}


def utc(hour, minute):
    local = datetime.datetime(2026, 11, 14, hour, minute).astimezone()
    return local.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def write(d, name, text):
    path = os.path.join(d, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=True).stdout.strip()


class ReportCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.root)
        self.ctx = os.path.join(self.root, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "metrics"))
        os.makedirs(os.path.join(self.ctx, "queue"))
        write(self.ctx, "queue/stages.json", json.dumps({"tokens_per_pct": 1_000_000}))
        self.claude = os.path.join(self.tmp.name, "claude")
        self.old_cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.claude
        self.now = datetime.datetime(2026, 11, 15, 12, 0).timestamp()

    def tearDown(self):
        if self.old_cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.old_cfg
        self.tmp.cleanup()

    def task(self, task_id, kind="change", **fields):
        h0_tlife.create(self.ctx, task_id, kind)
        d = h0_tbase.task_dir(self.ctx, task_id)
        it = h0_tbase.load(d)
        it.update(fields)
        write(d, "task.json", json.dumps(it))
        return d

    def repo(self):
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
        base = git(self.root, "rev-parse", "HEAD")
        git(self.root, "switch", "-q", "-c", "h0/x")
        for n in (1, 2):
            write(self.root, f"f{n}.py", "x\n")
            git(self.root, "add", f"f{n}.py")
            git(self.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", f"phase {n}")
        git(self.root, "switch", "-q", "main")
        return base

    def full_change(self):
        base = self.repo()
        history = [
            h("refine", "2026-11-14T09:00:00", "2026-11-14T09:10:00", mode="interactive", run="run-refine-09:00"),
            h("implement:p1", "2026-11-14T09:10:00", "2026-11-14T09:30:00", run="run-p1"),
            h("self-check:r1", "2026-11-14T09:30:00", "2026-11-14T10:00:00", outcome="blocked", run="run-r1-blocked",
              notes="B-1 needs the owner"),
            h("self-check:r1", "2026-11-14T13:00:00", "2026-11-14T13:10:00", run="run-r1"),
            h("proof", "2026-11-14T13:10:00", "2026-11-14T13:12:00", outcome="failed", run="run-proof-1",
              notes="no stack: port taken"),
            {"stage": "proof", "outcome": "rewound", "notes": "proof again after the port fix", "start": "2026-11-14T13:12:30"},
            h("proof", "2026-11-14T13:13:00", "2026-11-14T13:20:00", run="run-proof-2"),
            h("handover", "2026-11-14T13:20:00", "2026-11-14T13:25:00", run="run-handover"),
        ]
        d = self.task("3472-two-updates", issue=3472, title="two updates", stage="handover", status="waiting:user",
                      history=history, resources={"worktree": None, "branch": "h0/x", "base_sha": base})
        rows = [{"task": "3472-two-updates", "run": "run-p1", "minutes": 20.0, "tokens": 400_000},
                {"task": "3472-two-updates", "run": "run-r1-blocked", "minutes": 30.0, "tokens": 900_000},
                {"task": "other", "run": "run-r1", "minutes": 1.0, "tokens": 5}]
        write(self.ctx, "metrics/stage-runs.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
        write(d, "runs/run-r1/cap.log", "12:00 final in 100000 write 50000 out 50000 (cache reads 9)\n")
        sess = os.path.join(self.claude, "projects", hr.slug(os.path.realpath(self.root)))
        lines = [
            {"type": "user", "timestamp": utc(9, 5), "message": {"content": "run run-refine-09:00 start"}},
            {"type": "assistant", "timestamp": utc(9, 6),
             "message": {"id": "m1", "model": "opus", "usage": {"input_tokens": 1000, "cache_creation_input_tokens": 20000,
                                                                "output_tokens": 9000, "cache_read_input_tokens": 99999}}},
            {"type": "assistant", "timestamp": utc(9, 7),
             "message": {"id": "m1", "model": "opus", "usage": {"input_tokens": 1000, "cache_creation_input_tokens": 20000,
                                                                "output_tokens": 9000}}},
            {"type": "assistant", "timestamp": utc(12, 0),
             "message": {"id": "m2", "model": "opus", "usage": {"input_tokens": 7, "output_tokens": 7}}},
        ]
        write(sess, "s1.jsonl", "".join(json.dumps(x) + "\n" for x in lines))
        sub = [{"type": "assistant", "timestamp": utc(9, 8),
                "message": {"id": "m3", "model": "opus", "usage": {"input_tokens": 0, "output_tokens": 70000}}}]
        write(sess, "s1/subagents/agent-1.jsonl", "".join(json.dumps(x) + "\n" for x in sub))
        write(d, "task.md", TASK_MD_EN)
        write(d, "ac-matrix.md", AC_MATRIX)
        write(d, "questions.md", QUESTIONS)
        write(d, "handover.md", HANDOVER)
        write(d, "pr-draft.md", "# fix: one job per user\n\nCloses #3472.\n\nThe PR text.\n")
        write(d, "self-check/r1/report.md", REPORT)
        write(d, "self-check/cp1/report.md", "# Checkpoint 1\n\n## Findings\n\n| Id | Severity |\n| --- | --- |\n| CP1-F1 | Low |\n")
        write(d, "self-check/r1/screens.md",
              "# Screens\n\n- Templates · `/templates` · sidebar → Templates · screens/t-1280.png, screens/t-375.png\n")
        os.makedirs(os.path.join(d, "self-check/r1/screens"))
        for name in ("t-1280.png", "t-375.png"):
            with open(os.path.join(d, "self-check/r1/screens", name), "wb") as f:
                f.write(PNG)
        write(d, "follow-ups.md", "# Follow-ups\n\n- `a.py:244` (B-4): deleting a user races the request. Can wait.\n")
        write(d, "decisions.jsonl", "".join(json.dumps(x) + "\n" for x in [
            {"stage": "refine", "recommended": "A", "chosen": "A", "question": "Lock where"},
            {"stage": "refine", "recommended": "A", "chosen": "B", "question": "Test how", "note": "real requests"},
            {"stage": "refine", "recommended": "B", "chosen": "B", "question": "Scope", "blind": True},
            {"stage": "self-check:r1", "recommended": "A", "chosen": "A", "question": "Two sales at once (Q-2)"}]))
        write(d, "notes.jsonl", json.dumps({"at": "x", "minutes": 25, "bugs": None, "text": None}) + "\n")
        write(self.ctx, "project/profile.md", "default_base: origin/main\n")
        frm = {"task": "3472-two-updates", "run": "run-r1"}
        mail = [
            {"type": "entry", "id": "a1", "from": frm, "entry": {"type": "lead", "title": "Two saves race on the cache"}},
            {"type": "entry", "id": "a2", "from": frm, "entry": {"type": "lead", "title": "Every export loses its last row"}},
            {"type": "entry", "id": "a3", "from": frm, "entry": {"kind": "follow-up", "title": "Old tokens never expire"}},
            {"type": "entry", "id": "a4", "from": frm, "entry": {"title": "h0-refine asked twice", "body": "h0-refine"}},
            {"type": "entry", "id": "a5", "from": {"task": "other"}, "entry": {"type": "lead", "title": "Not mine"}},
            {"type": "rate", "entry": "a1", "rating": {"reach": "admin", "often": "rare", "damage": "minor", "undo": "easy",
                                                         "effect": "a stale cache", "why": "x"}},
            {"type": "rate", "entry": "a2", "rating": {"reach": "user", "often": "often", "damage": "major", "undo": "hard",
                                                         "effect": "exports lose data", "why": "x"}},
            {"type": "mark", "entry": "a3", "mark": "used", "why": "ticket #9001"},
            {"type": "mark", "entry": "a4", "mark": "used", "why": "fixed in abc123"},
        ]
        write(self.ctx, "mailbox/backlog.jsonl", "".join(json.dumps(x) + "\n" for x in mail))
        write(self.ctx, "mailbox/project.jsonl", "".join(json.dumps(x) + "\n" for x in [
            {"type": "entry", "id": "b1", "from": frm, "entry": {"kind": "lesson", "text": "Lock per user, not per job"}},
            {"type": "mark", "entry": "b1", "mark": "used"}]))
        return d

    def page(self, ref, **kw):
        path = hr.write_report(self.ctx, ref, now=self.now, **kw)
        with open(path, encoding="utf-8") as f:
            return path, f.read()

    def test_change_report_sections_and_numbers(self):
        d = self.full_change()
        path, page = self.page("3472")
        self.assertEqual(path, os.path.join(d, "report.html"))
        self.assertIn('<i id="dark"></i><i id="light"></i>', page)
        self.assertIn(":root:has(#dark:target)", page)
        heads = re.findall(r"<h2>(.*?)</h2>", page)
        self.assertEqual(heads, ["Next steps", "Risks left", "Known limits", "What you got", "Time",
                                 "Where the flow stumbled", "Technical details"])
        self.assertEqual(page.count("Two requests sent at the same moment no longer both start a job."), 1)
        self.assertIn('<a href="checks/acceptance/results-proof.md">results</a>', page)
        self.assertNotIn("git reset", page)
        self.assertIn('Then open the draft PR.<br><code class="ask">3472: do &quot;Bring it in as one commit&quot; '
                      'from its handover.md</code>', page)
        self.assertIn("Manual test: 2 steps", page)
        self.assertIn("Send two requests at once: one job starts.", page)
        self.assertIn('<a href="handover.md"><b>Open handover.md</b></a>', page)
        self.assertIn("Nothing blocks review. Watch 1.", page)
        self.assertRegex(page, r"(?s)Watch</div>.*CI may flake.*Nothing to do \(1\).*Admin deleting a user")
        self.assertIn("No one-way doors: everything here can be changed later. 1 from this change, 1 already on main.", page)
        self.assertRegex(page, r"(?s)From this change</div>.*Other job types.*Already on main, not caused here \(1\)"
                               r".*The import page is slow")
        self.assertIn("<b>Decisions</b> <span class=\"muted\">· you answered 5, 3 as recommended · 1 decided for you", page)
        self.assertIn("<b>Quality</b> <span class=\"muted\">· 2 reviews: 4 found, 3 fixed, 1 left for later, 2 dismissed", page)
        self.assertRegex(page, r'<details class="fold" open><summary><b>Leads found while working on it</b>[^<]*'
                               r'<span class="muted">· 3 found · 1 high: decide in /h0-hub')
        self.assertLess(page.index("Every export loses its last row"), page.index("Two saves race on the cache"))
        self.assertIn("Handled: ticket #9001", page)
        self.assertIn("Stored for the next sweep (rare, minor).", page)
        self.assertIn("<b>Lessons from this run</b> <span class=\"muted\">· 1 approved, 0 waiting for your OK, 0 rejected", page)
        self.assertIn("About h0: fixed in abc123", page)
        self.assertIn("one job per user, also for simultaneous requests</h1>", page)
        self.assertIn("Ready for review", page)
        self.assertIn("1 provisional decision to confirm", page)
        self.assertIn("Two requests sent at the same moment no longer both start a job.", page)
        self.assertRegex(page, r'(?s)class="ac done".*AC-1.*class="ac partial".*AC-2.*class="ac unchecked".*AC-3')
        self.assertIn('<span class="muted">(source: ticket)</span>', page)
        self.assertIn("data:image/png;base64,", page)
        self.assertIn("sidebar → Templates", page)
        self.assertIn("You answered 5 questions; 3 matched h0&#x27;s recommendation (60%).", page)
        self.assertIn("1 asked without showing the recommendation; 1 of those matched it anyway.", page)
        self.assertIn("Test how", page)
        self.assertIn("Decided for you (1)", page)
        self.assertIn("medium confidence", page)
        self.assertIn("Old previews stay public until the author republishes", page)
        self.assertLess(page.index("Two saves at once both pass the | limit"), page.index("A deleted user&#x27;s request"))
        self.assertIn("Admin deleting a user mid-request gets a 500.", page)
        self.assertIn("Checkpoint reviews during the build found 1 more", page)
        # tokens: refine 100k from the session log (m1 once + subagent), p1 400k, r1 blocked 900k,
        # r1 200k from cap.log, the rest unknown
        self.assertIn("1.6M", page)
        self.assertIn("≈ 1.6% of the weekly limit", page)
        self.assertIn("≈ estimated from the session logs for 1 of 7 stage runs", page)
        self.assertIn("No token count for 3 stage runs.", page)
        self.assertIn("25 min", page)
        self.assertIn("Stood still 3 h waiting for your answer: Two sales at once can oversell a stock", page)
        self.assertIn("Lost 2.0 min: proof failed. No stack: port taken", page)
        self.assertIn("Went back to proof. Proof again after the port fix", page)
        self.assertIn("You changed a provisional decision: The import keeps empty rows (h0 chose A, you B)", page)
        self.assertIn("phase 2", page)
        self.assertIn("head 580 passed, 0 failed", page)
        self.assertIn('href="task.md"', page)
        self.assertIn('href="runs/run-r1/cap.log"', page)
        for bad in ("http://", "https://", "<script", "<link", "@import", "url(http"):
            self.assertNotIn(bad, page)
        self.assertIn("prefers-color-scheme: dark", page)
        self.assertIn('name="viewport"', page)

    def test_session_logs_off_and_output_path(self):
        self.full_change()
        out = os.path.join(self.tmp.name, "elsewhere", "r.html")
        path, page = self.page("3472-two-updates", out=out, use_logs=False)
        self.assertEqual(path, out)
        self.assertNotIn("estimated from the session logs", page)
        self.assertIn("No token count for 4 stage runs.", page)
        self.assertRegex(page, r'href="\.\./proj/_h0_context/work/[^"]+/task\.md"')

    def test_polish_task_in_progress(self):
        write(self.ctx, "project/profile.md", "language: pl\n")
        d = self.task("portfel", title="portfel: wpłaty i wypłaty", stage="implement:p1", status="blocked:question",
                      history=[h("refine", "2026-11-14T21:00:00", "2026-11-14T21:20:00", mode="interactive"),
                               h("implement:p1", "2026-11-14T21:20:00", "2026-11-14T22:00:00", outcome="blocked",
                                 run="run-p1")])
        write(d, "task.md", "# S-02\n\n## Outcome\n\nWłaściciel zapisuje wpłaty, wypłaty i opłaty. Kod liczy wynik.\n\n"
                             "## Acceptance criteria\n\n- AC-1 (użytkownik): zapisuję wpłatę, wypłatę i opłatę.\n")
        write(d, "questions.md", "## Q-1 Dwie sprzedaże naraz\n\nblocks: yes\nrecommended: A\nstage: implement:p1, run run-p1\n"
                                 "Answer:\n\n## Q-2 Trzecia\n\nblocks: yes\nrecommended: A\nAnswer:\n")
        _, page = self.page("portfel")
        self.assertIn('<html lang="pl">', page)
        self.assertEqual(re.findall(r"<h2>(.*?)</h2>", page)[:3], ["Co powstało", "Czas", "Gdzie h0 się potknął"])
        self.assertIn("Czeka na ciebie: 2 pytania", page)
        self.assertIn("Właściciel zapisuje wpłaty, wypłaty i opłaty. Kod liczy wynik.", page)
        self.assertIn("Przegląd jeszcze się nie odbył.", page)
        self.assertIn("Praca stoi od 14 h, czeka na twoją odpowiedź: Dwie sprzedaże naraz", page)
        self.assertIn("Commity (0)", page)
        self.assertIn("Gałęzi jeszcze nie ma.", page)

    def test_empty_task(self):
        self.task("bare", title="bare task")
        _, page = self.page("bare")
        self.assertIn("Not started", page)
        self.assertIn("No summary yet", page)
        self.assertIn("No stage has run yet.", page)
        self.assertIn("You were not asked anything.", page)
        self.assertIn("Nothing went wrong in the flow", page)

    def test_page_carries_the_shared_look_inline(self):
        self.task("bare", title="bare task")
        _, page = self.page("bare")
        self.assertEqual(1, page.count("h0 pages: the shared look"))
        self.assertNotIn('rel="stylesheet"', page)

    def test_feedback_task(self):
        self.task("3666-change", issue=3666)
        h0_tlife.create(self.ctx, None, "feedback", change="3666-change", pr=3696)
        fid = next(i for i in os.listdir(os.path.join(h0_tbase.task_dir(self.ctx, "3666-change"), "feedback")))
        d = h0_tbase.task_dir(self.ctx, fid)
        it = h0_tbase.load(d)
        it.update(stage="replies", status="waiting:user",
                  history=[h("assess", "2026-11-14T09:41:00", "2026-11-14T09:42:00", outcome="failed", notes="no worktree")])
        write(d, "task.json", json.dumps(it))
        write(d, "replies.md", "# Replies: PR #3696 (round 1)\n\nBoth threads are fixed in two local commits.\n")
        write(d, "feedback.md", "# Feedback\n\n## Open threads\n\n| thread | reviewer | claim | proposed action |\n"
                                "| --- | --- | --- | --- |\n| thread-1 | s | The helper leaves a temp table \\|\\| behind. | **FIX** as asked |\n")
        _, page = self.page(fid)
        self.assertIn("Replies: PR #3696 (round 1)</h1>", page)
        self.assertIn("Replies ready for you to post", page)
        self.assertIn("Both threads are fixed in two local commits.", page)
        self.assertIn("The helper leaves a temp table || behind.", page)
        self.assertIn('<span class="tag">FIX</span>', page)
        self.assertNotIn("Acceptance criteria", page)

    def test_a_handover_link_to_a_script_url_stays_plain_text(self):
        out = hr.inline_links("[a](javascript:alert(1)) [b](javascript://%0Aalert) [c](https://x.y/z) [d](checks/x.md#f)",
                              "/t", "/t")
        self.assertEqual(re.findall(r'href="([^"]*)"', out), ["https://x.y/z", "checks/x.md#f"])
        self.assertIn("a)", out)
        self.assertIn(" b ", out)

    def test_a_control_char_before_javascript_is_no_link(self):
        for t in ("\x01javascript:alert%281%29", "\x00javascript:alert%281%29", "\x08javascript:alert%281%29",
                  " javascript:alert%281%29"):
            out = hr.inline_links(f"[x]({t})", "/t", "/t")
            self.assertEqual(re.findall(r'href="([^"]*)"', out), [], repr(t))

    def test_the_report_page_has_no_script_link_from_handover(self):
        self.full_change()
        d = os.path.join(self.ctx, "work")
        task = next(os.path.join(r, "handover.md") for r, _, fs in os.walk(d) if "handover.md" in fs)
        with open(task, encoding="utf-8") as f:
            text = f.read()
        with open(task, "w", encoding="utf-8") as f:
            f.write(text.replace("(checks/acceptance/results-proof.md)", "(\x01javascript:alert%281%29)"))
        path = hr.write_report(self.ctx, "3472", now=self.now)
        with open(path, encoding="utf-8") as f:
            page = f.read()
        self.assertEqual([h for h in re.findall(r'href="([^"]*)"', page) if "javascript" in h.lower()], [])

    def test_two_writers_of_one_report_both_finish(self):
        self.full_change()
        real, calls = os.replace, []

        def replace(src, dst):
            calls.append(src)
            if len(calls) == 1:
                hr.write_report(self.ctx, "3472", now=self.now)
            real(src, dst)
        with mock.patch.object(hr.os, "replace", replace):
            path = hr.write_report(self.ctx, "3472", now=self.now)
        with open(path, encoding="utf-8") as f:
            self.assertTrue(f.read().rstrip().endswith("</html>"))
        self.assertEqual([], [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")])

    def test_cli(self):
        self.full_change()
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "3472", "--no-session-logs"],
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_CONFIG_DIR": self.claude}, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip().endswith("report.html"))
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "nope"], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 4)

    def test_plural_and_numbers(self):
        pl = hr.Lang("pl")
        self.assertEqual([pl.plural(n, "q") for n in (1, 2, 5, 12, 22, 25)],
                         ["pytanie", "pytania", "pytań", "pytań", "pytania", "pytań"])
        self.assertEqual(pl.tokens(1_234_567), "1,2 mln")
        self.assertEqual(pl.minutes(125), "2 h 5 min")
        self.assertEqual(hr.Lang("en").stage("self-check:r2"), "review, round 2")
        self.assertEqual(pl.stage("implement:p3"), "budowa, faza 3")


class TestCovered(unittest.TestCase):
    def test_your_time_counts_live_sessions_on_this_task_only(self):
        def ev(minute, kind="assistant", text=None, **extra):
            d = {"type": kind, "timestamp": utc(10, minute), **extra}
            if text is not None:
                d["message"] = {"content": text}
            return json.dumps(d) + "\n"

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pd = os.path.join(tmp.name, "sessions")
        write(pd, "live.jsonl", "".join([
            ev(0, "user", "let's finish 3472", entrypoint="claude-vscode"), ev(2), ev(4), ev(30),
            ev(31, "user", "now 3500 please"), ev(40),
            ev(41, "user", "back to 3472-two-updates"), ev(43)]))
        write(pd, "queue.jsonl", ev(0, "user", "run 3472", entrypoint="sdk-cli") + ev(20))
        write(pd, "other.jsonl", ev(0, "user", "only 3500") + ev(20))
        minutes, sessions = hr.your_time([pd], {"3472", "3472-two-updates"}, {"3500"})
        self.assertEqual(sessions, 1)
        self.assertAlmostEqual(minutes, 2 + 2 + 5 + 1 + 2)
        busy = [(hr.parse_time(utc(10, 0)), hr.parse_time(utc(10, 3)))]
        self.assertAlmostEqual(hr.your_time([pd], {"3472", "3472-two-updates"}, {"3500"}, busy)[0], 5 + 1 + 2)

    def test_overlaps_count_once_and_gaps_are_left_out(self):
        self.assertEqual(hr.covered([(0, 10), (5, 15), (30, 40)]), 25)
        self.assertEqual(hr.covered([]), 0)


if __name__ == "__main__":
    unittest.main()
