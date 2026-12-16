import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(SCRIPTS, "h0-check.py")


class FailedLookupCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(self.repo, "_h0_context", "project"))
        with open(os.path.join(self.repo, "_h0_context", "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write("default_base: origin/main\n")
        git = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "one"], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, *args, env=None):
        return subprocess.run([sys.executable, "-I", CHECK, *args, "--repo", self.repo], capture_output=True,
                              text=True, check=False, env={**os.environ, **(env or {})})

    def test_a_base_without_a_merge_base_is_named_not_a_traceback(self):
        r = self.run_check("HEAD")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("no merge base with origin/main", r.stderr)

    def test_a_pr_number_without_gh_says_gh_is_not_installed(self):
        r = self.run_check("601", env={"H0_GH": os.path.join(self.tmp.name, "no-gh")})
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("gh is not installed", r.stderr)

    def test_an_unknown_target_is_named_not_a_traceback(self):
        r = self.run_check("no-such-branch", "--base", "HEAD")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("no-such-branch", r.stderr)
