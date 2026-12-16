import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bench


def answer(spec):
    """A fake scorer that returns each control's frozen verdicts, keyed by the review text."""
    by_text = {r["text"]: r for r in spec["reviews"]}

    def fake(prompt, system, schema, name):
        r = next(v for t, v in by_text.items() if prompt.endswith(t))
        return {"matches": [{"id": int(i), "verdict": v, "finding": "", "why": ""} for i, v in r["expect"].items()],
                "extra": [], "unsupported": [{"finding": "x", "why": "y"}] * r["unsupported"][0]}
    return fake


class ControlsCase(unittest.TestCase):
    def test_the_frozen_controls_pass_with_a_scorer_that_agrees(self):
        spec = bench.read_json(bench.CONTROLS)
        self.assertEqual(len(spec["reviews"]), 6)
        with mock.patch.object(bench, "model", answer(spec)):
            self.assertEqual(bench.controls("sonnet"), 0)

    def test_one_wrong_verdict_fails_the_controls(self):
        spec = bench.read_json(bench.CONTROLS)
        spec["reviews"][0]["expect"]["1"] = "MISS"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(spec, f)
            good = bench.read_json(bench.CONTROLS)
            with mock.patch.object(bench, "model", answer(good)):
                self.assertEqual(bench.controls("sonnet", p), 1)


class CollectCase(unittest.TestCase):
    def test_collecting_again_keeps_the_labels_and_structural_marks_of_known_comments(self):
        label = {"sev": "S", "kind": "bug", "gist": "g", "by": "user"}
        old = {"pr": 5, "head": "h", "comments": [{"id": 1, "label": label, "structural": {"is": True}}]}
        fresh = {"pr": 5, "head": "h", "rounds": ["h"], "base": "x",
                 "comments": [{"id": 1, "round": 1}, {"id": 2, "round": 1}]}
        with tempfile.TemporaryDirectory() as b:
            os.makedirs(os.path.join(b, "cases", "5"))
            with open(bench.case_path(b, 5), "w", encoding="utf-8") as f:
                json.dump(old, f)
            with mock.patch.object(bench, "collect_case", lambda repo, n: json.loads(json.dumps(fresh))), \
                    mock.patch("builtins.print"):
                bench.collect(b, "o/r", [5])
            got = {c["id"]: c for c in bench.load(b, 5)["comments"]}
        self.assertEqual(got[1]["label"], label)
        self.assertEqual(got[1]["structural"], {"is": True})
        self.assertNotIn("label", got[2])
        self.assertNotIn("structural", got[2])


if __name__ == "__main__":
    unittest.main()
