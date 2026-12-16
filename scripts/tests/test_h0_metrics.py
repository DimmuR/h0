import datetime
import json
import os
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_metrics as hm
import h0_tbase
import h0_tlife


def utc(day, hour, minute):
    local = datetime.datetime(2026, 11, day, hour, minute).astimezone()
    return local.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def h(stage, day, h0, m0, h1, m1, outcome="done"):
    return {"stage": stage, "mode": "auto", "run": f"r-{stage}-{day}-{h0}{m0}", "start": utc(day, h0, m0),
            "end": utc(day, h1, m1), "outcome": outcome, "notes": ""}


class Metrics(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "app", "_h0_context")
        os.makedirs(os.path.join(self.ctx, "metrics"))

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, tid, history, **fields):
        d = h0_tlife.create(self.ctx, tid, fields.pop("kind", "change"), work="w", **fields)
        with h0_tbase.editing(d) as t:
            t["history"] = history
            t["status"] = fields.get("status", "done")
        return d

    def test_time_splits_by_kind_of_work_and_stops_are_counted(self):
        self.task("3570-export", [h("refine", 14, 9, 0, 9, 10), h("plan", 14, 9, 10, 9, 30),
                                  h("implement:p1", 14, 9, 30, 10, 30), h("self-check:r1", 14, 10, 30, 11, 30, "failed"),
                                  h("self-check:r1", 14, 11, 30, 12, 0), h("merged", 15, 9, 0, 9, 0)], issue=3570)
        self.task("3601-quick", [h("refine", 15, 9, 0, 9, 5, "blocked"), h("refine", 15, 10, 0, 10, 5)], issue=3601)
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"task": "3570-export", "run": "r-plan-14-910", "minutes": 20, "tokens": 400000}) + "\n")
        tasks = hm.gather(self.ctx, estimate=False)
        self.assertEqual(["#3570", "#3601"], [t["ref"] for t in tasks])
        a = tasks[0]
        self.assertEqual((180, 30, 60, 90), (round(a["minutes"]), round(a["groups"]["plan"]["minutes"]),
                                             round(a["groups"]["build"]["minutes"]), round(a["groups"]["review"]["minutes"])))
        self.assertEqual((400000, [("self-check:r1", "failed")]), (a["tokens"], [(s["stage"], s["outcome"]) for s in a["stops"]]))
        self.assertEqual([("refine", "blocked")], [(s["stage"], s["outcome"]) for s in tasks[1]["stops"]])
        self.assertEqual([], hm.gather(self.ctx, since="2026-11-16", estimate=False))
        out, _ = hm.write(self.ctx, estimate=False)
        with open(out, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("Most machine time went to review (47%), then building (32%)", page)
        self.assertIn("Quickest finished build: #3570, 3.0 h", page)
        self.assertIn("1 failed · 1 blocked", page)
        self.assertIn('class="seg s-review"', page)

    def test_variants_of_one_issue_are_told_apart(self):
        for tid in ("3445-x", "3445-y"):
            self.task(tid, [h("refine", 14, 9, 0, 9, 10)], issue=3445)
        self.assertEqual({"#3445 · variant x", "#3445 · variant y"}, {t["ref"] for t in hm.gather(self.ctx, estimate=False)})

    def test_page_carries_the_shared_look_inline(self):
        page = hm.render(self.ctx, [])
        self.assertEqual(1, page.count("h0 pages: the shared look"))
        self.assertNotIn('rel="stylesheet"', page)


if __name__ == "__main__":
    unittest.main()
