import os
import sys
import tempfile
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_sync as sy
import h0_tbase
import h0_tlife
import h0_tview


def utc(local_text, minutes=0):
    t = time.mktime(time.strptime(local_text, "%Y-%m-%dT%H:%M:%S")) + minutes * 60
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class SyncCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(self.ctx)
        self.prs, self.reviews, self.calls = [], {}, []
        p = mock.patch.object(sy.h0_finished, "gh", self.gh)
        p.start()
        self.addCleanup(p.stop)

    def gh(self, *args):
        self.calls.append(args[:2])
        if args[:2] == ("pr", "list"):
            return self.prs, None
        if args[:2] == ("api", "user"):
            return {"login": "me"}, None
        if args[:2] == ("api", "graphql"):
            return {"data": {"repository": {f"p{n}": {"reviews": {"nodes": nodes}} for n, nodes in self.reviews.items()}}}, None
        return None, "unexpected"

    def built(self, tid, issue, status="waiting:user", stage="handover"):
        d = h0_tlife.create(self.ctx, tid, "change", issue=issue)
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = stage, status
            t.setdefault("resources", {})["branch"] = f"h0/{tid}"
        return d

    def reviewed(self, pr, end="2026-11-20T04:00:00"):
        d = h0_tlife.create(self.ctx, f"review-{pr}", "review", pr=pr)
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = "review", "waiting:user"
            t["history"].append({"stage": "review", "outcome": "done", "start": end, "end": end})
        return d


class TestMergedRounds(SyncCase):
    def test_open_rounds_of_a_merged_pr_close_and_the_change_waits_for_the_user(self):
        d = self.built("4125-lock", 4125, status="waiting:maintainer", stage="pr-posted")
        h0_tlife.set_field(d, "pr", "4126")
        fb1 = h0_tlife.create(self.ctx, None, "feedback", change="4125-lock")
        fb2 = h0_tlife.create(self.ctx, None, "feedback", change="4125-lock")
        with h0_tbase.editing(fb2) as t:
            t["status"] = "running"
        self.prs = [{"number": 4126, "state": "MERGED", "mergedAt": "2026-12-10T19:00:00Z"}]
        self.assertEqual(["4125-lock-fb1: PR #4126 merged, round closed"], sy.sync(self.ctx, "acme/app"))
        self.assertEqual("done", h0_tbase.load(fb1)["status"])
        self.assertIn("PR #4126 merged 2026-12-10", h0_tbase.load(fb1)["history"][-1]["notes"])
        self.assertEqual("done", h0_tview.show_json(self.ctx, fb1)["status"])  # its `merged` line is off the ladder
        self.assertEqual("running", h0_tbase.load(fb2)["status"])
        self.assertEqual("waiting:maintainer", h0_tbase.load(d)["status"])

    def test_rounds_of_an_open_pr_stay(self):
        d = self.built("4125-lock", 4125, status="waiting:maintainer", stage="pr-posted")
        h0_tlife.set_field(d, "pr", "4126")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="4125-lock")
        self.prs = []
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        self.assertNotEqual("done", h0_tbase.load(fb)["status"])


class TestLinkPRs(SyncCase):
    def test_a_built_task_gets_the_pr_that_closes_its_issue_under_a_renamed_branch(self):
        d = self.built("3445-job-y", 3445)
        self.prs = [{"number": 3818, "state": "OPEN", "headRefName": "3445-job-ends-when-workspace-deleted",
                     "closingIssuesReferences": [{"number": 3445}]}]
        self.assertEqual(["3445-job-y: PR #3818 linked (open)"], sy.sync(self.ctx, "acme/app"))
        t = h0_tbase.load(d)
        self.assertEqual((3818, "pr-posted", "waiting:maintainer"), (t["pr"], t["stage"], t["status"]))
        self.assertIn("linked from GitHub", t["history"][-1]["notes"])
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))

    def test_a_pr_from_the_task_branch_links_without_an_issue(self):
        d = self.built("web-typeerror", None)
        self.prs = [{"number": 9, "state": "MERGED", "headRefName": "web-typeerror", "closingIssuesReferences": []}]
        sy.sync(self.ctx, "acme/app")
        self.assertEqual((9, "waiting:maintainer"), (h0_tbase.load(d)["pr"], h0_tbase.load(d)["status"]))

    def test_unbuilt_closed_or_shared_matches_are_left_alone(self):
        early = self.built("3500-early", 3500, status="ready", stage="implement:p1")
        closed = self.built("3501-closed", 3501)
        a, b = self.built("3502-a", 3502), self.built("3502-b", 3502)
        self.prs = [{"number": n, "state": s, "headRefName": "x", "closingIssuesReferences": [{"number": i}]}
                    for n, s, i in ((1, "OPEN", 3500), (2, "CLOSED", 3501), (3, "OPEN", 3502))]
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        self.assertEqual([None] * 4, [h0_tbase.load(d)["pr"] for d in (early, closed, a, b)])

    def test_a_pr_another_task_already_has_is_not_linked_to_a_second_task_of_the_issue(self):
        first = self.built("500-first", 500, status="done", stage="merged")
        h0_tlife.set_field(first, "pr", "10")
        second = self.built("500-second", 500)
        self.prs = [{"number": 10, "state": "MERGED", "headRefName": "500-first",
                     "closingIssuesReferences": [{"number": 500}]}]
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        t = h0_tbase.load(second)
        self.assertEqual((None, "handover", "waiting:user"), (t["pr"], t["stage"], t["status"]))

    def test_nothing_to_link_asks_github_nothing(self):
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        self.assertEqual([], self.calls)


class TestPostedReviews(SyncCase):
    def test_a_review_posted_after_the_report_closes_the_review_task(self):
        d = self.reviewed(3738)
        self.reviews = {3738: [{"submittedAt": utc("2026-11-20T04:00:00", 30), "state": "CHANGES_REQUESTED"}]}
        lines = sy.sync(self.ctx, "acme/app")
        self.assertEqual(1, len(lines))
        self.assertIn("review-3738: your review is posted", lines[0])
        t = h0_tbase.load(d)
        self.assertEqual("done", t["status"])
        self.assertIn("(changes requested)", t["history"][-1]["notes"])

    def test_a_review_from_before_the_report_or_none_leaves_it_waiting(self):
        old, none = self.reviewed(3761), self.reviewed(3764)
        self.reviews = {3761: [{"submittedAt": utc("2026-11-20T04:00:00", -60), "state": "APPROVED"},
                               {"submittedAt": None, "state": "PENDING"}]}
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        self.assertEqual(["waiting:user"] * 2, [h0_tbase.load(d)["status"] for d in (old, none)])

    def test_a_reply_in_one_thread_is_not_the_posted_review(self):
        d = self.reviewed(3738)
        self.reviews = {3738: [{"submittedAt": utc("2026-11-20T04:00:00", 30), "state": "COMMENTED", "body": "",
                                "comments": {"nodes": [{"replyTo": {"id": "PRRC_1"}}]}}]}
        self.assertEqual([], sy.sync(self.ctx, "acme/app"))
        self.assertEqual("waiting:user", h0_tbase.load(d)["status"])

    def test_a_commented_review_with_new_inline_comments_closes_the_review_task(self):
        d = self.reviewed(3738)
        self.reviews = {3738: [{"submittedAt": utc("2026-11-20T04:00:00", 30), "state": "COMMENTED", "body": "",
                                "comments": {"nodes": [{"replyTo": None}, {"replyTo": {"id": "PRRC_1"}}]}}]}
        self.assertEqual(1, len(sy.sync(self.ctx, "acme/app")))
        self.assertEqual("done", h0_tbase.load(d)["status"])

    def test_without_github_nothing_changes_and_it_says_why(self):
        d = self.reviewed(3384)
        problems = []
        with mock.patch.object(sy.h0_finished, "gh", lambda *a: (None, "not logged in")):
            self.assertEqual([], sy.sync(self.ctx, "acme/app", problems))
        self.assertEqual("waiting:user", h0_tbase.load(d)["status"])
        self.assertTrue(problems and "not logged in" in problems[0])

    def test_no_tracker_no_sync(self):
        self.reviewed(3384)
        self.assertEqual([], sy.sync(self.ctx))
        self.assertEqual([], self.calls)


if __name__ == "__main__":
    unittest.main()
