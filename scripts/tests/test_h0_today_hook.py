import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_today_hook as hook


class TestNudge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        self.task = os.path.join(self.ctx, "work", "w", "tasks", "t")
        os.makedirs(self.task)

    def nudge(self):
        with mock.patch.dict(os.environ, {"H0_TODAY_HOOK": "1"}), mock.patch.object(hook.subprocess, "Popen") as p:
            return hook.nudge(self.task), p

    def test_nothing_happens_until_the_page_was_opened_today(self):
        started, popen = self.nudge()
        self.assertFalse(started)
        popen.assert_not_called()

    def test_a_change_refreshes_the_h0_rows_of_todays_page(self):
        os.makedirs(os.path.join(self.ctx, "today"))
        open(os.path.join(self.ctx, "today", f"{datetime.date.today().isoformat()}.json"), "w", encoding="utf-8").close()
        started, popen = self.nudge()
        self.assertTrue(started)
        cmd = popen.call_args[0][0]
        self.assertEqual(["--page", "--local", "--no-mark", "--ctx", os.path.realpath(self.ctx)], cmd[-5:])

    def test_switched_off_and_never_raising(self):
        with mock.patch.dict(os.environ, {"H0_TODAY_HOOK": "0"}):
            self.assertFalse(hook.nudge(self.task))
        with mock.patch.dict(os.environ, {"H0_TODAY_HOOK": "1"}), \
                mock.patch.object(hook, "ctx_of", side_effect=RuntimeError("x")):
            self.assertFalse(hook.nudge(self.task))


if __name__ == "__main__":
    unittest.main()
