import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_qbase
import h0_reviewmodel as rm

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONF = {"primary": "claude:fable", "secondary": "claude:opus", "switch_at_pct": 80}


def reading(fable, weekly=20):
    return lambda: {"weekly": {"percent": weekly}, "models": {"Fable": {"percent": fable}}}


class ReviewModelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "queue"))

    def test_first_pass_on_the_primary_until_the_switch_then_the_secondary(self):
        self.assertEqual(("fable", "first pass"), rm.pick(CONF, 1, "change", reading(79)))
        self.assertEqual("opus", rm.pick(CONF, 1, "change", reading(80))[0])
        self.assertEqual("opus", rm.pick(CONF, 1, None, lambda: None)[0])

    def test_a_primary_without_its_own_gauge_reads_the_providers_weekly(self):
        conf = dict(CONF, primary="claude:sonnet")
        self.assertEqual("sonnet", rm.pick(conf, 1, None, reading(99, weekly=50))[0])
        self.assertEqual("opus", rm.pick(conf, 1, None, reading(0, weekly=85))[0])

    def test_later_and_feedback_rounds_use_the_secondary_without_reading_usage(self):
        def no_read():
            raise AssertionError("read usage")
        self.assertEqual(("opus", "later round"), rm.pick(CONF, 2, "change", no_read))
        self.assertEqual(("opus", "feedback round"), rm.pick(CONF, 1, "feedback", no_read))
        self.assertEqual((None, "no review_models: the session's model"), rm.pick(None, 1, None, no_read))

    def test_set_checks_models_and_percent_and_off_removes_it(self):
        self.assertEqual(CONF, rm.set_models(self.ctx, switch_at_pct="80"))
        self.assertEqual(CONF, rm.load(self.ctx))
        with self.assertRaises(h0_qbase.Refused):
            rm.set_models(self.ctx, primary="gemini")
        with self.assertRaises(h0_qbase.Refused):
            rm.set_models(self.ctx, switch_at_pct="150")
        rm.set_models(self.ctx, off=True)
        self.assertIsNone(rm.load(self.ctx))

    def test_the_cli_sets_and_shows_it(self):
        out = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "h0-queue.py"), "--ctx", self.ctx,
                              "review-models", "primary=claude:fable", "secondary=claude:opus", "switch_at_pct=70",
                              "--json"], capture_output=True, text=True, check=True).stdout
        self.assertEqual(dict(CONF, switch_at_pct=70), json.loads(out)["current"])
        self.assertIn("claude:fable", json.loads(out)["choices"])
