import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_finished as fin
import h0_tbase
import h0_tlife


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def pr(n, head, oid=None):
    p = {"number": n, "state": "MERGED", "headRefName": head, "mergedAt": "2026-12-01T00:00:00Z", "url": f"u{n}"}
    return dict(p, headRefOid=oid) if oid else p


class FinishedCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.main = os.path.join(self.tmp.name, "app")
        self.ctx = os.path.join(self.main, "_h0_context")
        os.makedirs(self.ctx)
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(self.tmp.name, "state")})
        env.start()
        self.addCleanup(env.stop)

    def task(self, tid, issue, **kw):
        d = h0_tlife.create(self.ctx, tid, "change", issue=issue)
        wt = os.path.join(self.tmp.name, f"h0-{tid}")
        os.makedirs(wt)
        with h0_tbase.editing(d) as t:
            t.update(status="waiting:user", stage="handover", resources={"branch": f"h0/{tid}"}, **kw)
        with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: {self.main}\nworktree\t{wt}\n")
        return d

    def finished(self, *prs):
        def fake(*args):
            return (list(prs), None) if args[:2] == ("pr", "list") else ({"data": {"repository": {}}}, None)
        with mock.patch.object(fin, "gh", side_effect=fake):
            return [(i["name"], i["why"]) for i in fin.finished(self.ctx, "acme/app", [])]


class TaskByItsOwnPR(FinishedCase):
    def test_a_merged_branch_that_only_holds_the_issue_number_does_not_finish_a_task(self):
        self.task("12-login", 12)
        self.assertEqual([], self.finished(pr(90, "bump-node-18.12")))

    def test_a_second_task_of_an_issue_is_not_finished_by_the_first_ones_pr(self):
        self.task("3324-part-two", 3324)
        self.assertEqual([], self.finished(pr(5, "h0/3324-block")))

    def test_a_task_without_a_recorded_pr_is_finished_by_the_merged_pr_of_its_own_branch(self):
        self.task("3324-block", 3324)
        self.task("web-typeerror", None)
        self.assertEqual([("3324-block", "its PR #5 merged 2026-12-01"), ("web-typeerror", "its PR #6 merged 2026-12-01")],
                         self.finished(pr(5, "h0/3324-block"), pr(6, "web-typeerror")))


class OwnWorktrees(FinishedCase):
    def setUp(self):
        super().setUp()
        git(self.main, "init", "-q")
        git(self.main, "commit", "-q", "--allow-empty", "-m", "base")
        self.wt = os.path.join(self.tmp.name, "mine")
        git(self.main, "worktree", "add", "-q", "-b", "patch-1", self.wt)
        git(self.wt, "commit", "-q", "--allow-empty", "-m", "never pushed")

    def test_a_worktree_with_commits_no_pr_holds_is_not_offered_for_a_pr_of_the_same_branch_name(self):
        self.assertEqual([], self.finished(pr(8, "patch-1")))
        self.assertEqual([], self.finished(pr(8, "patch-1", oid="1" * 40)))

    def test_a_worktree_whose_branch_is_its_merged_prs_head_is_offered_though_its_remote_branch_is_gone(self):
        self.assertEqual([("mine", "its PR #8 merged 2026-12-01")],
                         self.finished(pr(8, "patch-1", oid=git(self.wt, "rev-parse", "HEAD"))))


if __name__ == "__main__":
    unittest.main()


class GhMissing(unittest.TestCase):
    def test_a_missing_gh_is_said_in_plain_words(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"H0_GH": os.path.join(d, "missing")}):
            self.assertEqual((None, "is not installed"), fin.gh("pr", "list"))
