import json
import os
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_ab as ab
import h0_tbase
import h0_tlife


class AB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "queue"))
        self.old_gh = os.environ.get("H0_GH")
        os.environ["H0_GH"] = os.path.join(self.tmp.name, "no-gh")

    def tearDown(self):
        if self.old_gh is None:
            os.environ.pop("H0_GH", None)
        else:
            os.environ["H0_GH"] = self.old_gh
        self.tmp.cleanup()

    def task(self, task_id, refined=True):
        d = h0_tlife.create(self.ctx, task_id, "change", work=task_id)
        with open(os.path.join(d, "task.md"), "w", encoding="utf-8") as f:
            f.write("# T\n\n## Acceptance criteria\n\n- AC-1 x\n")
        os.makedirs(os.path.join(d, "runs", "r1"))
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = ("refine", "ready") if refined else ("none", "ready")
            if refined:
                t["history"] = [{"stage": "refine", "mode": "interactive", "outcome": "done", "run": "r1",
                                 "start": "2026-11-16T10:00:00", "end": "2026-11-16T10:30:00"}]
        return d

    def test_split_makes_two_blind_copies_queued_to_handover(self):
        self.task("3443-sync-key")
        pairs = ab.split(self.ctx, "n1", ["3443-sync-key"], seed=1)
        self.assertEqual({"x": "3443-sync-key-x", "y": "3443-sync-key-y"}, pairs[0]["ids"])
        for i in pairs[0]["ids"].values():
            d = h0_tbase.task_dir(self.ctx, i)
            t = h0_tbase.load(d)
            self.assertEqual(("refine", "ready", "handover"), (t["stage"], t["status"], t["target"]))
            self.assertTrue(os.path.exists(os.path.join(d, "task.md")))
            self.assertFalse(os.path.exists(os.path.join(d, "runs")))
        with open(os.path.join(self.ctx, "ab", "n1", "key.json"), encoding="utf-8") as f:
            key = json.load(f)
        self.assertEqual({pairs[0]["a"], pairs[0]["b"]}, {"x", "y"})
        self.assertEqual(key["pairs"][0]["task"], "3443-sync-key")

    def test_split_refuses_an_unrefined_task_and_a_second_split(self):
        self.task("3445-job", refined=False)
        with self.assertRaises(h0_tbase.Refused):
            ab.split(self.ctx, "n2", ["3445-job"])
        self.task("3447-thumbs")
        ab.split(self.ctx, "n3", ["3447-thumbs"])
        with self.assertRaises(h0_tbase.Refused):
            ab.split(self.ctx, "n3", ["3447-thumbs"])

    def test_a_split_refused_on_a_later_task_copies_nothing_and_can_be_retried(self):
        self.task("100-good")
        self.task("200-unrefined", refined=False)
        with self.assertRaisesRegex(h0_tbase.Refused, "200-unrefined is not refined"):
            ab.split(self.ctx, "n5", ["100-good", "200-unrefined"], seed=1)
        for label in ("x", "y"):
            self.assertFalse(os.path.exists(os.path.join(os.path.dirname(h0_tbase.task_dir(self.ctx, "100-good")),
                                                         f"100-good-{label}")))
        pairs = ab.split(self.ctx, "n5", ["100-good"], seed=1)
        self.assertEqual({"x": "100-good-x", "y": "100-good-y"}, pairs[0]["ids"])

    def test_a_split_refused_while_queueing_the_copies_leaves_none_and_can_be_retried(self):
        self.task("100-good")
        with open(os.path.join(self.ctx, "queue", "backlog.json"), "w", encoding="utf-8") as f:
            f.write("{torn")
        with self.assertRaises(h0_tbase.Refused):
            ab.split(self.ctx, "n6", ["100-good"], seed=1)
        work = os.path.dirname(h0_tbase.task_dir(self.ctx, "100-good"))
        self.assertEqual([], sorted(n for n in os.listdir(work) if n.startswith("100-good-")))
        with open(os.path.join(self.ctx, "queue", "backlog.json"), "w", encoding="utf-8") as f:
            f.write('{"tasks": []}')
        pairs = ab.split(self.ctx, "n6", ["100-good"], seed=1)
        self.assertEqual({"x": "100-good-x", "y": "100-good-y"}, pairs[0]["ids"])

    def test_report_is_blind_until_reveal(self):
        self.task("3443-sync-key")
        ab.split(self.ctx, "n4", ["3443-sync-key"], seed=2)
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl") if os.path.isdir(
                os.path.join(self.ctx, "metrics")) else self._metrics(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"task": "3443-sync-key-x", "minutes": 12.4, "tokens": 900000}) + "\n")
        text = ab.report(self.ctx, "n4")
        self.assertIn("| minutes | 12 | 0 |", text)
        self.assertNotIn("version", text)
        self.assertIn("| version |", ab.report(self.ctx, "n4", reveal=True))

    def _metrics(self):
        os.makedirs(os.path.join(self.ctx, "metrics"))
        return os.path.join(self.ctx, "metrics", "stage-runs.jsonl")


if __name__ == "__main__":
    unittest.main()
