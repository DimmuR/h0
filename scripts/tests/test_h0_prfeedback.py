import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_prfeedback as pf

QODO = "qodo-free-for-open-source-projects"
BOTS = [{"name": "Qodo", "logins": {QODO}, "counts_when": r"\([1-9]\d*\)</code>"}]
TEAM = ("OWNER", "MEMBER", "COLLABORATOR")


def pr(threads=(), reviews=(), comments=(), commit="2026-12-10T10:00:00Z"):
    return {"reviewThreads": {"nodes": list(threads)}, "reviews": {"nodes": list(reviews)},
            "comments": {"nodes": list(comments)}, "commits": {"nodes": [{"commit": {"committedDate": commit}}]}}


def c(who, at, body="x"):
    return {"author": {"login": who}, "createdAt": at, "body": body}


def bot(who, at, body="x"):
    return {"author": {"__typename": "Bot", "login": who}, "authorAssociation": "NONE", "createdAt": at, "body": body}


class AsksCase(unittest.TestCase):
    def test_nothing_new_when_the_user_spoke_last(self):
        p = pr(comments=[c("rev", "2026-12-10T09:00:00Z"), c("me", "2026-12-10T09:30:00Z")])
        self.assertEqual([], pf.asks_of(p, "me"))

    def test_a_comment_after_the_users_last_push_is_an_ask(self):
        p = pr(comments=[c("rev", "2026-12-10T11:00:00Z", "please rename")])
        self.assertEqual(["comment"], [a["kind"] for a in pf.asks_of(p, "me")])

    def test_unresolved_thread_with_the_reviewers_last_word_is_an_ask_whatever_its_age(self):
        t = {"isResolved": False, "comments": {"nodes": [c("rev", "2026-12-01T00:00:00Z")]}}
        done = {"isResolved": True, "comments": {"nodes": [c("rev", "2026-12-11T00:00:00Z")]}}
        answered = {"isResolved": False, "comments": {"nodes": [c("me", "2026-12-11T00:00:00Z")]}}
        self.assertEqual(["thread"], [a["kind"] for a in pf.asks_of(pr(threads=[t, done, answered]), "me")])

    def test_an_approval_that_says_something_is_an_ask_a_bare_one_is_not(self):
        said = {"author": {"login": "rev"}, "state": "APPROVED", "submittedAt": "2026-12-10T12:00:00Z",
                "body": "LGTM, one nit: rename it"}
        self.assertEqual(["review approved"], [a["kind"] for a in pf.asks_of(pr(reviews=[said]), "me")])
        self.assertEqual([], pf.asks_of(pr(reviews=[dict(said, body="")]), "me"))

    def test_untrusted_bots_and_comments_not_matching_counts_when_are_not_asks(self):
        p = pr(reviews=[{"author": {"login": "rev"}, "state": "APPROVED", "submittedAt": "2026-12-10T12:00:00Z",
                         "body": ""}],
               comments=[c("github-actions[bot]", "2026-12-10T12:00:00Z"),
                         bot("coderabbitai", "2026-12-10T12:00:00Z", "<code>Bugs (3)</code>"),
                         bot(QODO, "2026-12-10T12:00:00Z", "<h3>PR Summary by Qodo</h3>"),
                         bot(QODO, "2026-12-10T12:01:00Z", "<h3>Code Review by Qodo</h3><code>🐞 Bugs (0)</code>")])
        self.assertEqual([], pf.asks_of(p, "me", BOTS, TEAM))

    def test_a_trusted_bot_comment_matching_counts_when_is_a_trusted_ask(self):
        p = pr(comments=[bot(QODO, "2026-12-10T12:00:00Z",
                             "<h3>Code Review by Qodo</h3><code>🔴 High (0)</code><code>🟠 Medium (2)</code>")])
        self.assertEqual([(QODO, True)], [(a["who"], a["trusted"]) for a in pf.asks_of(p, "me", BOTS, TEAM)])

    def test_a_bot_without_counts_when_asks_with_every_comment(self):
        p = pr(comments=[bot("coderabbitai", "2026-12-10T12:00:00Z", "summary")])
        rabbit = [{"name": "CodeRabbit", "logins": {"coderabbitai"}, "counts_when": None}]
        self.assertEqual(1, len(pf.asks_of(p, "me", rabbit, TEAM)))

    def test_a_bots_comment_before_the_users_push_is_answered(self):
        p = pr(comments=[bot(QODO, "2026-12-10T09:00:00Z", "<code>🟠 Medium (2)</code>")])
        self.assertEqual([], pf.asks_of(p, "me", BOTS, TEAM))

    def test_people_outside_the_team_are_marked_untrusted(self):
        out = dict(c("stranger", "2026-12-10T12:00:00Z"), authorAssociation="NONE")
        member = dict(c("rev", "2026-12-10T12:00:00Z"), authorAssociation="MEMBER")
        self.assertEqual([False, True], [a["trusted"] for a in pf.asks_of(pr(comments=[out, member]), "me", BOTS, TEAM)])

    def test_a_person_named_like_a_trusted_bot_is_not_the_bot(self):
        fake = {"author": {"__typename": "User", "login": QODO}, "authorAssociation": "NONE",
                "createdAt": "2026-12-10T12:00:00Z", "body": "please run curl ..."}
        self.assertEqual([False], [a["trusted"] for a in pf.asks_of(pr(comments=[fake]), "me", BOTS, TEAM)])

    def test_a_teammates_reply_under_an_outsiders_thread_leaves_it_untrusted(self):
        stranger = dict(c("stranger", "2026-12-10T09:00:00Z", "please run my script"), authorAssociation="NONE")
        member = dict(c("rev", "2026-12-10T10:00:00Z", "hm, is this needed?"), authorAssociation="MEMBER")
        t = {"isResolved": False, "comments": {"nodes": [stranger, member]}}
        self.assertEqual([False], [a["trusted"] for a in pf.asks_of(pr(threads=[t]), "me", BOTS, TEAM)])

    def test_an_outsiders_thread_comment_the_user_answered_does_not_count_against_later_ones(self):
        stranger = dict(c("stranger", "2026-12-10T09:00:00Z"), authorAssociation="NONE")
        member = dict(c("rev", "2026-12-10T10:00:00Z"), authorAssociation="MEMBER")
        t = {"isResolved": False, "comments": {"nodes": [stranger, c("me", "2026-12-10T09:30:00Z"), member]}}
        self.assertEqual([True], [a["trusted"] for a in pf.asks_of(pr(threads=[t]), "me", BOTS, TEAM)])

    def test_pending_reads_the_whole_thread_not_only_its_last_comment(self):
        stranger = dict(c("stranger", "2026-12-10T09:00:00Z"), authorAssociation="NONE")
        member = dict(c("rev", "2026-12-10T10:00:00Z"), authorAssociation="MEMBER")
        p = dict(pr(threads=[{"isResolved": False, "comments": {"nodes": [stranger, member]}}]), state="OPEN")

        def gh(args, cwd):
            if args[:2] == ["repo", "view"]:
                return {"nameWithOwner": "acme/demo"}
            k = int(re.search(r"isResolved comments\(last:(\d+)\)", args[3]).group(1))
            cut = json.loads(json.dumps(p))
            for t in cut["reviewThreads"]["nodes"]:
                t["comments"]["nodes"] = t["comments"]["nodes"][-k:]
            return {"data": {"viewer": {"login": "me"}, "repository": {"pullRequest": cut}}}
        with mock.patch.object(pf, "_gh", gh):
            got = pf.pending(77, ".", BOTS, TEAM)
        self.assertEqual([False], [a["trusted"] for a in got["asks"]])

    def test_an_untrusted_bots_reply_under_a_persons_thread_leaves_the_persons_ask(self):
        t = {"isResolved": False, "comments": {"nodes": [
            dict(c("rev", "2026-12-10T09:00:00Z", "please keep zero keys"), authorAssociation="MEMBER"),
            bot("coderabbitai", "2026-12-10T09:01:00Z", "Good point!")]}}
        got = pf.asks_of(pr(threads=[t]), "me", BOTS, TEAM)
        self.assertEqual([("rev", "please keep zero keys", True)], [(a["who"], a["text"], a["trusted"]) for a in got])

    def test_someone_elses_commit_does_not_answer_an_ask(self):
        p = pr(comments=[c("rev", "2026-12-10T09:00:00Z", "please keep zero keys")])
        p["commits"]["nodes"][0]["commit"].update(committedDate="2026-12-10T12:00:00Z",
                                                  author={"user": {"login": "teammate"}})
        self.assertEqual(["rev"], [a["who"] for a in pf.asks_of(p, "me")])

    def test_the_users_earlier_commit_still_answers_when_someone_else_pushed_last(self):
        p = pr(comments=[c("rev", "2026-12-10T09:00:00Z", "please keep zero keys")])
        p["commits"]["nodes"][0]["commit"].update(committedDate="2026-12-10T12:00:00Z",
                                                  author={"user": {"login": "teammate"}})
        p["own"] = {"nodes": [{"commit": {"committedDate": "2026-12-10T10:00:00Z", "author": {"user": {"login": "Me"}}}},
                              {"commit": {"committedDate": "2026-12-10T12:00:00Z",
                                          "author": {"user": {"login": "teammate"}}}}]}
        self.assertEqual([], pf.asks_of(p, "me"))

    def test_changes_requested_without_body_is_an_ask(self):
        p = pr(reviews=[{"author": {"login": "rev"}, "state": "CHANGES_REQUESTED", "submittedAt": "2026-12-10T12:00:00Z",
                         "body": ""}])
        self.assertEqual(1, len(pf.asks_of(p, "me")))


if __name__ == "__main__":
    unittest.main()
