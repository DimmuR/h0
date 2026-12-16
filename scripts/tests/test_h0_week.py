import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_mailbox as mb
import h0_week as wk

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if a[:2] == ["api", "graphql"]:
    print(json.dumps({"data": {"search": {"pageInfo": {"hasNextPage": "MORE" in os.environ, "endCursor": "c"}, "nodes": json.loads(os.environ["NODES"])}}}))
else:
    sys.exit(1)
'''


def review(who, state, at, kind="User"):
    return {"__typename": "PullRequestReview", "author": {"login": who, "__typename": kind}, "state": state, "submittedAt": at}


def asked(who, at):
    return {"__typename": "ReviewRequestedEvent", "actor": {"login": who}, "createdAt": at}


NODES = [
    {"number": 7, "title": "Theirs", "url": "u7", "state": "OPEN", "isDraft": False, "createdAt": "2026-11-10T09:00:00Z",
     "repository": {"nameWithOwner": "acme/app"}, "author": {"login": "bob"},
     "reviews": {"nodes": [{"submittedAt": "2026-11-13T09:00:00Z", "state": "APPROVED"},
                           {"submittedAt": "2026-11-17T09:00:00Z", "state": "CHANGES_REQUESTED"},
                           {"submittedAt": "2026-11-19T09:00:00Z", "state": "COMMENTED"}]},
     "reviewRequests": {"nodes": [{"requestedReviewer": {"login": "Me"}}]}, "timelineItems": {"nodes": []}},
    {"number": 8, "title": "Not reviewed this week", "url": "u8", "state": "MERGED", "isDraft": False,
     "createdAt": "2026-11-01T09:00:00Z", "repository": {"nameWithOwner": "acme/app"}, "author": {"login": "eve"},
     "reviews": {"nodes": [{"submittedAt": "2026-11-12T09:00:00Z", "state": "APPROVED"}]},
     "reviewRequests": {"nodes": []}, "timelineItems": {"nodes": []}},
    {"number": 5, "title": "Mine", "url": "u5", "state": "MERGED", "isDraft": False, "createdAt": "2026-11-17T08:00:00Z",
     "repository": {"nameWithOwner": "acme/app"}, "author": {"login": "me"}, "reviews": {"nodes": []},
     "reviewRequests": {"nodes": []}, "timelineItems": {"nodes": [
         asked("me", "2026-11-17T08:01:00Z"), asked("me", "2026-11-17T08:01:30Z"),
         review("qodo[bot]", "COMMENTED", "2026-11-17T08:05:00Z", "Bot"), review("me", "COMMENTED", "2026-11-17T08:06:00Z"),
         review("kim", "COMMENTED", "2026-11-17T12:00:00Z"), asked("me", "2026-11-18T09:00:00Z"),
         review("kim", "APPROVED", "2026-11-19T09:00:00Z"), {"__typename": "MergedEvent", "createdAt": "2026-11-19T10:00:00Z"},
         {"__typename": "ClosedEvent", "createdAt": "2026-11-19T10:00:00Z"}]}},
    {"number": 9, "title": "Old and quiet", "url": "u9", "state": "OPEN", "isDraft": True, "createdAt": "2026-11-02T08:00:00Z",
     "repository": {"nameWithOwner": "acme/app"}, "author": {"login": "me"}, "reviews": {"nodes": []},
     "reviewRequests": {"nodes": []}, "timelineItems": {"nodes": [asked("me", "2026-11-03T08:00:00Z")]}},
    {"number": 3, "title": "Elsewhere", "url": "u3", "state": "OPEN", "isDraft": False, "createdAt": "2026-11-17T08:00:00Z",
     "repository": {"nameWithOwner": "x/y"}, "author": {"login": "me"}, "reviews": {"nodes": []},
     "reviewRequests": {"nodes": []}, "timelineItems": {"nodes": []}},
]


class Week(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        import h0_today
        c = mock.patch.object(h0_today, "CONFIG", os.path.join(self.tmp.name, "no-config.yaml"))
        c.start()
        self.addCleanup(c.stop)
        c = mock.patch.dict(os.environ, {"H0_ITEMS_DIR": os.path.join(self.tmp.name, "no-items")})
        c.start()
        self.addCleanup(c.stop)
        gh = os.path.join(self.tmp.name, "gh")
        with open(gh, "w", encoding="utf-8") as f:
            f.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        p = mock.patch.dict(os.environ, {"H0_GH": gh, "NODES": json.dumps(NODES), "TZ": "UTC"})
        p.start()
        self.addCleanup(p.stop)
        self.ctx = os.path.join(self.tmp.name, "app", "_h0_context")
        os.makedirs(self.ctx)

    def test_a_week_is_one_line_per_pr_with_each_handover_and_the_days(self):
        log = wk.gather("Me", "2026-11-19", {"acme/app"}, scope="app")
        self.assertEqual(("2026-11-16", "2026-11-22", []), (log["monday"], log["sunday"], log["problems"]))
        self.assertEqual([7], [r["number"] for r in log["reviews"]])
        self.assertEqual("#7 Theirs (bob): reviewed 2×: asked for changes Tue, commented Thu · now asked again",
                         wk.line(log["reviews"][0], True))
        self.assertEqual([5], [r["number"] for r in log["work"]])
        self.assertEqual("#5 Mine: opened Tue, asked for review Tue, changes from kim Tue, asked again Wed, "
                         "approved by kim Thu, merged Thu · now merged", wk.line(log["work"][0]))
        self.assertEqual(["Reviewed 1 PR in 2 reviews: 1 with changes asked, 1 with comments.",
                          "Own PRs: 1 opened, asked for review 2 times, 2 reviews received, 1 merged."], wk.summary(log))

    def test_a_week_with_more_prs_than_are_read_says_it_is_cut_short(self):
        with mock.patch.dict(os.environ, {"MORE": "1"}):
            log = wk.gather("Me", "2026-11-19", {"acme/app"}, scope="app")
        self.assertEqual(["the week's PRs: only the first 20 were read; the counts may be too low"], log["problems"])
        self.assertIn("could not check: the week's PRs: only the first 20 ", wk.text(log))

    def test_notes_marked_done_in_the_week_are_listed_but_not_leads_or_other_weeks(self):
        mine, _ = mb.add(self.ctx, "Ask about icons", due="2026-11-17")
        early, _ = mb.add(self.ctx, "Earlier one")
        with open(mb.mailbox_path(self.ctx, "backlog"), "a", encoding="utf-8") as f:
            for eid, at in ((mine, "2026-11-18T10:00:00"), (early, "2026-11-12T10:00:00")):
                f.write(json.dumps({"type": "mark", "entry": eid, "mark": "used", "why": None, "stage": None, "run": None,
                                    "at": at}) + "\n")
        log = wk.gather("Me", "2026-11-19", {"acme/app"}, [{"name": "app", "ctx": self.ctx}])
        self.assertEqual([("Ask about icons", "app")], [(n["title"], n["project"]) for n in log["notes"]])
        self.assertIn("1 note done.", wk.summary(log))
        self.assertIn("notes done:\n  Wed Ask about icons", wk.text(log))

    def test_the_page_says_the_week_and_the_day_page_lists_it(self):
        log = wk.gather("Me", "2026-11-19", None)
        self.assertEqual([3, 5], [r["number"] for r in log["work"]])
        folder = os.path.join(self.tmp.name, "today")
        path = wk.write(log, folder)
        self.assertEqual("week-2026-11-16.html", os.path.basename(path))
        with open(path, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("Week 16.11 – 22.11.2026", page)
        self.assertIn('href="index.html"', page)
        with open(os.path.join(folder, "days.js"), encoding="utf-8") as f:
            self.assertEqual('H0_DAYS([], ["2026-11-16"], []);\n', f.read())

    def test_the_week_as_json_has_its_summary_and_each_steps_weekday(self):
        log = wk.gather("Me", "2026-11-19", {"acme/app"}, scope="app")
        data = json.loads(json.dumps(wk.as_json(log)))
        self.assertEqual(wk.summary(log), data["summary"])
        self.assertEqual(["Tue", "Thu"], [s["day"] for s in data["reviews"][0]["steps"]])
        self.assertEqual(log["sums"], data["sums"])

    def test_the_command_prints_the_week_as_json(self):
        import contextlib
        import io

        import h0_today
        log = wk.gather("Me", "2026-11-19", {"acme/app"}, scope="app")
        out = io.StringIO()
        with mock.patch.object(h0_today, "week_log", return_value=(log, None)), \
                mock.patch.object(h0_today, "load_config", return_value={}), contextlib.redirect_stdout(out):
            self.assertEqual(0, h0_today.main(["--week", "2026-11-19", "--json", "--all"]))
        self.assertEqual("2026-11-16", json.loads(out.getvalue())["monday"])

    def test_an_empty_week_says_so(self):
        os.environ["NODES"] = "[]"
        log = wk.gather("Me", "2026-11-19", None)
        self.assertEqual(["Nothing on GitHub or in the notes this week."], wk.summary(log))

    def test_the_page_carries_the_shared_look_inline(self):
        page = wk.page(wk.gather("Me", "2026-11-19", None))
        self.assertEqual(1, page.count("h0 pages: the shared look"))
        self.assertNotIn('rel="stylesheet"', page)


if __name__ == "__main__":
    unittest.main()
