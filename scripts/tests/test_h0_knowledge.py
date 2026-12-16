import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_knowledge as hk

LESSONS = """# Lessons

## 2026-11-01 — jobs keep their workspace

The handler in `backend/src/app/jobs/handler.py:40` and `JobHandler.run_job` decide it.

## 2026-11-02 — old helper

`backend/src/app/gone.py` and `GoneHelper` explain it; see [patterns](patterns.md) and [x](missing.md).

## 2026-11-03 — repeated

Every async job type checks the workspace permission before it starts and fails cleanly when the
workspace was deleted meanwhile, recording the reason so the user sees why it stopped early.

## 2026-11-04 — repeated again

Every async job type checks the workspace permission before it starts and fails cleanly when the
workspace was deleted meanwhile, recording the reason so the user sees why it ended early.
"""


class Stale(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        main = self.tmp.name
        os.makedirs(os.path.join(main, "backend/src/app/jobs"))
        with open(os.path.join(main, "backend/src/app/jobs/handler.py"), "w", encoding="utf-8") as f:
            f.write("class JobHandler:\n    def run_job(self):\n        pass\n")
        for cmd in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", main, *cmd], check=True)
        self.ctx = os.path.join(main, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        with open(os.path.join(self.ctx, "project", "lessons.md"), "w", encoding="utf-8") as f:
            f.write(LESSONS)
        with open(os.path.join(self.ctx, "project", "patterns.md"), "w", encoding="utf-8") as f:
            f.write("# Patterns\n")

    def test_gone_files_names_links_and_duplicates_are_candidates(self):
        found, problem = hk.stale(self.ctx, "HEAD")
        self.assertIsNone(problem)
        got = {(c["entry"][:14], c["kind"], c["what"]) for c in found}
        self.assertEqual({("2026-11-02 — o", "missing file", "backend/src/app/gone.py"),
                          ("2026-11-02 — o", "missing name", "GoneHelper"),
                          ("2026-11-02 — o", "broken link", "missing.md"),
                          ("2026-11-03 — r", "duplicate", "2026-11-04 — repeated again")}, got)

    def test_without_a_repository_it_says_why(self):
        found, problem = hk.stale(self.ctx, "no-such-ref")
        self.assertEqual([], found)
        self.assertIn("no-such-ref", problem)

    def result(self, run, used, day):
        d = os.path.join(self.ctx, "work", "w", "tasks", "t1", "runs", run)
        os.makedirs(d)
        path = os.path.join(d, "result.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"outcome": "done", **({"lessons_used": used} if used is not None else {})}, f)
        t = datetime.datetime.fromisoformat(day + "T12:00").timestamp()
        os.utime(path, (t, t))

    def test_lessons_no_stage_used_for_60_days_once_use_was_recorded_that_long(self):
        now = datetime.date(2027, 1, 15)
        self.result("r0", None, "2026-08-01")
        self.assertEqual([], hk.unused(self.ctx, now))
        self.result("r1", [], "2026-11-17")
        self.assertEqual([], hk.unused(self.ctx, now))
        self.result("r2", ["jobs keep their workspace"], "2026-09-01")
        self.result("r3", ["2026-11-03 — repeated"], "2026-11-20")
        got = {r["lesson"][13:]: r["last_used"] for r in hk.unused(self.ctx, now)}
        self.assertEqual({"jobs keep their workspace": "2026-09-01", "old helper": None, "repeated again": None}, got)

    def test_contradictions_are_due_until_checked_and_again_after_a_change(self):
        self.assertTrue(hk.contradictions_due(self.ctx))
        hk.mark_checked(self.ctx)
        self.assertFalse(hk.contradictions_due(self.ctx))
        with open(os.path.join(self.ctx, "project", "patterns.md"), "a", encoding="utf-8") as f:
            f.write("\n## New pattern\n")
        self.assertTrue(hk.contradictions_due(self.ctx))


if __name__ == "__main__":
    unittest.main()
