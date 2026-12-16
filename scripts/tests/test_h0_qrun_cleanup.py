import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_qrun


class AfterStage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        self.run_dir = os.path.join(self.ctx, "tasks", "review-7", "runs", "r1")
        self.out = os.path.join(self.ctx, "reviews", "pr7")
        for d in (self.run_dir, self.out):
            os.makedirs(d)
            with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
                f.write("main: /x\n")
        self.disp = SimpleNamespace(run_dir=self.run_dir, id="review-7", run="r1", stage="review",
                                    dir=os.path.dirname(os.path.dirname(self.run_dir)))
        self.n = mock.Mock()

    def cleaned(self, outcome, out="reviews/pr7"):
        with open(os.path.join(self.run_dir, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": outcome, "out": out}, f)
        with mock.patch.object(h0_qrun.subprocess, "run") as run:
            run.return_value.returncode = 0
            h0_qrun.after_stage(self.ctx, self.n, self.disp, outcome, "waiting:user")
        return [c.args[0][1] for c in run.call_args_list if c.args[0][0].endswith("h0-cleanup.sh")]

    def test_a_finished_review_cleans_its_run_and_its_review_folder(self):
        self.assertEqual([self.run_dir, os.path.realpath(self.out)], self.cleaned("done"))

    def test_a_failed_review_keeps_everything(self):
        self.assertEqual([], self.cleaned("failed"))

    def test_an_out_outside_the_context_is_ignored(self):
        self.assertEqual([self.run_dir], self.cleaned("done", out="../../elsewhere"))


if __name__ == "__main__":
    unittest.main()
