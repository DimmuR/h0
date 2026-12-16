import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import bench_replay as br

SKILL = os.path.join("skills", "h0-disbelieve", "SKILL.md")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


class SkillCheckCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.bench = os.path.join(t, "bench")
        os.makedirs(os.path.join(self.bench, "cases", "7"))
        with open(os.path.join(self.bench, "cases", "7", "case.json"), "w", encoding="utf-8") as f:
            json.dump({"rounds": ["a" * 40], "base": "b" * 40}, f)
        self.pin = os.path.join(t, "h0-bench-abc1234")
        os.makedirs(self.pin)

    def tearDown(self):
        self.tmp.cleanup()

    def run_row(self, pins, dry=False, h0_ref="HEAD", until=0):
        return br.run_one(self.bench, "/nonexistent-main", pins, "/nonexistent-ctx", self.tmp.name,
                          ("8G", "1200"), "high", 0, until, 7, "disbelieve", "opus", 1000,
                          {"h0": h0_ref}, dry)

    def add_skill(self, root):
        os.makedirs(os.path.join(root, os.path.dirname(SKILL)), exist_ok=True)
        with open(os.path.join(root, SKILL), "w", encoding="utf-8") as f:
            f.write("# skill\n")

    def test_pin_without_skill_is_refused_before_anything_runs(self):
        with mock.patch.object(br.subprocess, "run") as run:
            msg = self.run_row({"HEAD": (self.pin, "abc1234" + "0" * 33)})
        run.assert_not_called()
        self.assertIn("refused, not started (h0 pin abc1234)", msg)
        self.assertIn(os.path.join(self.pin, SKILL), msg)
        self.assertFalse(os.path.exists(os.path.join(self.bench, "cases", "7", "runs")))

    def test_pin_with_skill_goes_on(self):
        self.add_skill(self.pin)
        msg = self.run_row({"HEAD": (self.pin, "abc1234" + "0" * 33)}, until=1)
        self.assertNotIn("refused", msg)
        self.assertIn("past --until", msg)

    def test_missing_prompt_template_is_refused(self):
        self.add_skill(self.pin)
        with mock.patch.object(br, "prompt_path", lambda skill: os.path.join(self.tmp.name, "nope.md")):
            msg = self.run_row({"HEAD": (self.pin, "abc1234" + "0" * 33)})
        self.assertIn("nope.md", msg)

    def test_dry_run_checks_the_ref_not_the_checkout(self):
        repo = os.path.join(self.tmp.name, "h0")
        os.makedirs(repo)
        git(repo, "init", "-q")
        git(repo, "commit", "-q", "--allow-empty", "-m", "old")
        git(repo, "tag", "old")
        self.add_skill(repo)
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "skill")
        self.assertEqual(br.missing_inputs(repo, "disbelieve", "HEAD"), [])
        self.assertEqual(br.missing_inputs(repo, "disbelieve", "old"), [os.path.join(repo, SKILL)])
        msg = self.run_row({"old": (repo, "old")}, dry=True, h0_ref="old")
        self.assertIn("refused", msg)

    def run_ready_row(self):
        self.add_skill(self.pin)
        out = os.path.join(self.bench, "cases", "7", "runs", "dis-opus-high")
        os.makedirs(out, exist_ok=True)
        with mock.patch.object(br.subprocess, "run") as run, mock.patch.object(br, "sh") as sh:
            msg = self.run_row({"HEAD": (self.pin, "abc1234" + "0" * 33)})
        run.assert_not_called()
        sh.assert_not_called()
        return msg, out

    def test_a_finished_run_is_never_replayed(self):
        out = os.path.join(self.bench, "cases", "7", "runs", "dis-opus-high")
        os.makedirs(out)
        with open(os.path.join(out, "stats.json"), "w", encoding="utf-8") as f:
            f.write('{"rc": 0}')
        msg, _ = self.run_ready_row()
        self.assertIn("done before, skipped", msg)
        with open(os.path.join(out, "stats.json"), encoding="utf-8") as f:
            self.assertEqual('{"rc": 0}', f.read())

    def test_a_run_another_live_invocation_holds_is_skipped(self):
        out = os.path.join(self.bench, "cases", "7", "runs", "dis-opus-high")
        os.makedirs(out)
        with open(os.path.join(out, "running.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getppid()))
        msg, _ = self.run_ready_row()
        self.assertIn("already running in another invocation, skipped", msg)
        with open(os.path.join(out, "running.pid"), encoding="utf-8") as f:
            self.assertEqual(str(os.getppid()), f.read())



class ShTest(unittest.TestCase):
    def test_check_true_raises_on_failure(self):
        with self.assertRaises(subprocess.CalledProcessError):
            br.sh(["false"], check=True)
        self.assertEqual(br.sh(["false"]).returncode, 1)


if __name__ == "__main__":
    unittest.main()
