"""The fields h0-desk reads from h0's --json commands (handoff 2026-11-29-h0-after-desk-build.md): each must
exist with its type. A change here breaks the desk's pages: bump that output's `schema` and tell the desk."""

import json
import os
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401
import h0_machine
import h0_qview
import h0_tbase
import h0_tview
from test_h0_queue import QueueCase

N = type(None)
NUM = (int, float)


def get(obj, path):
    for part in path.split("."):
        if part.endswith("[]"):
            obj = obj[part[:-2]]
            assert isinstance(obj, list) and obj, f"{part}: an empty or missing list"
            obj = obj[0]
        else:
            if part not in obj:
                raise KeyError(path)
            obj = obj[part]
    return obj


class DeskContract(QueueCase):
    READING = {"at": "2026-11-29T19:00:00+00:00", "weekly": {"percent": 40, "resets_at": "2026-12-04T11:00:00+00:00"}}

    def setUp(self):
        super().setUp()
        self.plan({"r1": ["tokens:1234"], "r2": ["blocked"]})
        self.task("r1")
        self.task("r2")
        self.task("r3", when={"start": "2099-01-01T05:00:00"})
        self.run_queue()
        self.d = self.task("c1", kind="change", issue=3)
        os.makedirs(os.path.join(self.d, "runs", "r-1"))
        with open(os.path.join(self.d, "runs", "r-1", "cap.log"), "w", encoding="utf-8") as f:
            f.write("10:00:00 used 2500 of 5000 (in 2)\n")
        with open(os.path.join(self.d, "handover.md"), "w", encoding="utf-8") as f:
            f.write("# Handover\n")
        it = self.load("c1")
        it.update(lock={"stage": "refine", "run": "r-1", "since": "2026-11-29T10:00:00", "pid": os.getpid(),
                        "mode": "auto"}, status="running")
        h0_tbase.write_atomic(self.d, it)
        h0_machine.add_project(os.path.dirname(self.ctx))
        h0_machine.beat(os.getpid(), "2026-11-29T10:00:00", [], 15, {"held": None, "stacks": []})
        h0_machine.sample_memory(20.0, 0, time.time())

    def check(self, obj, spec):
        for path, types in spec.items():
            with self.subTest(path=path):
                self.assertIsInstance(get(obj, path), types, path)

    def test_machine(self):
        with mock.patch.object(h0_machine, "read_usage_cache", return_value=self.READING):
            out = json.loads(json.dumps(h0_qview.machine_json()))
        self.assertEqual(1, out["schema"])
        self.check(out, {"service.state": str, "service.text": str, "service.since": (str, N),
                         "service.heartbeat_age_s": (int, N), "service.tick_s": (int, N), "paused": (dict, N),
                         "held": (dict, N), "usage.known": bool, "usage.weekly_pct": (int, N),
                         "usage.threshold_pct": (int, N), "usage.resets_at": (str, N), "memory.total_gb": (*NUM, N),
                         "memory.available_gb": (*NUM, N), "memory.stack_gb": NUM, "memory.stacks": list,
                         "cpu.load1": (*NUM, N), "cpu.cores": (int, N), "tokens.today": int, "tokens.last_hour": int,
                         "projects[].name": str, "projects[].ctx": str, "projects[].served": bool,
                         "projects[].paused": (dict, N), "projects[].slots": dict, "projects[].counts.work": dict,
                         "projects[].counts.review": dict, "projects[].tokens_today": int})
        held = h0_machine.hold({"why": "lunch", "since": "x"})
        self.check({"held": held}, {"held.code": str, "held.text": str})

    def test_machine_history(self):
        out = json.loads(json.dumps(h0_qview.machine_history(hours=48)))
        self.assertEqual(1, out["schema"])
        self.check(out, {"stages[].project": str, "stages[].title": (str, N), "stages[].lane": str,
                         "stages[].stage": str, "stages[].start": (str, N), "stages[].end": (str, N),
                         "stages[].outcome": str, "stages[].usual_minutes": (*NUM, N),
                         "memory[].at": str, "memory[].available_gb": (*NUM, N)})

    def test_list_rows(self):
        out = json.loads(json.dumps(h0_qview.queue_json(self.ctx)))
        self.assertEqual(1, out["schema"])
        rows = {r["id"]: r for r in out["work"]}
        for r in rows.values():
            self.check(r, {"lane": str, "why_code": (str, N), "cause": (dict, N), "tokens": (int, N), "cap": (int, N),
                           "stack": (bool, N), "usual_minutes": (*NUM, N), "budget": (dict, N)})
        self.check(rows["r2"], {"cause.code": str, "cause.text": str})
        self.check(rows["r3"], {"why_code": str})
        self.check(rows["c1"], {"tokens": int, "cap": int, "stack": bool, "budget.budget": (int, N),
                                "budget.spent": int})

    def test_task_show(self):
        out = json.loads(json.dumps(h0_tview.show_json(self.ctx, h0_tbase.task_dir(self.ctx, "r1"))))
        self.assertEqual(1, out["schema"])
        self.check(out, {"read_first": list, "files": list, "totals.minutes": NUM, "totals.tokens": (int, N),
                         "totals.ratio": (*NUM, N), "totals.runs": int, "totals.taken_back": int,
                         "totals.first_start": (str, N), "totals.last_end": (str, N), "totals.unmeasured": list,
                         "ladder[].stage": str, "ladder[].state": str, "ladder[].in_target": bool,
                         "ladder[].run_count": int, "ladder[].tokens": (int, N), "ladder[].minutes": (*NUM, N),
                         "ladder[].budget": (int, N), "ladder[].spent": int, "ladder[].ratio": (*NUM, N),
                         "ladder[].runs": list, "ladder[].runs[].stage": str, "ladder[].runs[].outcome": str,
                         "ladder[].runs[].start": (str, N), "ladder[].runs[].minutes": (*NUM, N),
                         "ladder[].runs[].tokens": (int, N), "ladder[].runs[].note": (str, N),
                         "ladder[].runs[].files": list, "ladder[].runs[].logs": (str, N), "questions": list,
                         "steps": list})
        c1 = json.loads(json.dumps(h0_tview.show_json(self.ctx, self.d)))
        self.check(c1, {"files[].rel": str, "files[].path": str, "files[].name": str, "files[].words": (str, N),
                        "files[].group": str, "files[].kind": str, "read_first[].rel": str})
        impl = next(r for r in c1["ladder"] if r["stage"] == "implement")
        self.assertIn("phases", impl)
        r2 = json.loads(json.dumps(h0_tview.show_json(self.ctx, h0_tbase.task_dir(self.ctx, "r2"))))
        self.check(r2, {"questions[].title": str})


if __name__ == "__main__":
    unittest.main()
