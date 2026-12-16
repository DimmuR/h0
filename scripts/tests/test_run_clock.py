import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_qrun
import run_clock

START = 1_800_000_000


class Clock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {"H0_RUN_DIR": self.tmp.name, "H0_RUN_START": str(START), "H0_USUAL_MIN": "25",
                    "H0_DEADLINE": "none"}

    def tick(self, minute):
        out = run_clock.tick(self.env, START + minute * 60)
        return out and out["hookSpecificOutput"]["additionalContext"]

    def test_time_shown_on_first_call_then_every_ten_minutes(self):
        self.assertEqual("h0 clock: 0 min into this stage; it usually takes about 25 min.", self.tick(0))
        self.assertIsNone(self.tick(9))
        self.assertIn("10 min into this stage", self.tick(10))
        self.assertIsNone(self.tick(15))
        self.assertNotIn("Past usual", self.tick(21))
        self.assertIn("Past usual: finish what is in hand", self.tick(31))
        self.assertEqual(4, h0_qrun.clock_counts(self.tmp.name)["clock_ticks"])

    def test_deadline_said_and_no_usual_left_out(self):
        self.env.update(H0_USUAL_MIN="0", H0_DEADLINE="2026-12-14T06:00")
        self.assertEqual("h0 clock: 0 min into this stage. The queue stops it at 2026-12-14T06:00.", self.tick(0))

    def test_outside_a_queue_run_nothing(self):
        self.assertIsNone(run_clock.tick({}, START))
        self.assertIsNone(run_clock.stop({}))

    def test_ending_without_result_continues_at_most_twice(self):
        first = run_clock.stop(self.env)
        self.assertEqual("block", first["decision"])
        self.assertIn("result.json is missing", first["reason"])
        self.assertIsNotNone(run_clock.stop(self.env))
        self.assertIsNone(run_clock.stop(self.env))
        self.assertEqual(2, h0_qrun.clock_counts(self.tmp.name)["finish_nudges"])

    def test_two_hooks_saving_the_clock_at_once_both_finish(self):
        real, calls = os.replace, []

        def replace(src, dst):
            calls.append(src)
            if len(calls) == 1:
                run_clock.save(self.tmp.name, {"shown": [1], "nudges": 0})
            real(src, dst)
        with mock.patch.object(run_clock.os, "replace", replace):
            run_clock.save(self.tmp.name, {"shown": [2], "nudges": 0})
        self.assertEqual([2], run_clock.load(self.tmp.name)["shown"])
        self.assertEqual(["clock.json"], os.listdir(self.tmp.name))

    def test_waiting_for_background_agents_is_no_end(self):
        session = os.path.join(self.tmp.name, "s1")
        os.makedirs(os.path.join(session, "subagents"))
        meta = os.path.join(session, "subagents", "agent-a.meta.json")
        hook = {"transcript_path": session + ".jsonl"}
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({"description": "disbelieve"}, f)
        self.assertIsNone(run_clock.stop(self.env, hook))
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({"description": "disbelieve", "finished": True}, f)
        self.assertEqual("block", run_clock.stop(self.env, hook)["decision"])

    def test_ending_with_result_ends(self):
        with open(os.path.join(self.tmp.name, "result.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        self.assertIsNone(run_clock.stop(self.env))

    def test_hook_process_reads_stdin_and_prints_json(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_clock.py")
        r = subprocess.run([sys.executable, "-I", script, "stop"], input='{"hook_event_name": "Stop"}',
                           capture_output=True, text=True, env={**os.environ, **self.env}, check=True)
        self.assertEqual("block", json.loads(r.stdout)["decision"])

    def test_queue_runs_carry_the_hooks(self):
        hooks = json.loads(h0_qrun.GUARD_SETTINGS)["hooks"]
        self.assertIn("run_clock.py tick", hooks["PostToolUse"][0]["hooks"][0]["command"])
        self.assertIn("run_clock.py stop", hooks["Stop"][0]["hooks"][0]["command"])
        self.assertIn("queue_guard.py", hooks["PreToolUse"][0]["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()
