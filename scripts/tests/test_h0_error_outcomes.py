import datetime as dt
import os
import sys
import tempfile
import unittest
import urllib.parse
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_error_outcomes as eo
import h0_tbase
import h0_tlife

NOW = dt.datetime(2026, 11, 22, tzinfo=dt.timezone.utc)
CONF = {"kind": "sentry", "org": "acme", "api": "https://tracker", "projects": ["app-backend", "app-web"],
        "tracker": {"repo": "acme/app"}}


def issue(short, slug="app-backend", title="KeyError: 'name'"):
    return {"id": short.lower(), "shortId": short, "project": {"slug": slug, "id": "1"}, "title": title,
            "status": "resolved", "lastSeen": "2026-11-01T00:00:00Z"}


class Refs(unittest.TestCase):
    def test_a_project_whose_slug_starts_with_another_projects_slug_keeps_its_issues(self):
        conf = {"projects": ["web", "web-admin"]}
        self.assertEqual(eo.refs_in("Fixes WEB-ADMIN-3K and WEB-12", conf), ["WEB-ADMIN-3K", "WEB-12"])


class Outcomes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(self.ctx)
        self.issues, self.counts, self.prs, self.views = {}, {}, [], {}

    def get(self, conf, token, path):
        if "/shortids/" in path:
            short = path.rstrip("/").rsplit("/", 1)[1]
            return {"group": self.issues[short]} if short in self.issues else None
        if "/events-stats/" in path:
            q = dict(urllib.parse.parse_qsl(path.split("?", 1)[1]))
            short = q["query"].split(":", 1)[1]
            before = q["end"] <= self.merged_of(short)
            return {"data": [[0, [{"count": self.counts[short][0 if before else 1]}]]]}
        if "/issues/" in path:
            num = path.rstrip("/").rsplit("/", 1)[1]
            return next((i for i in self.issues.values() if i["id"] == num), None)
        return None

    def merged_of(self, short):
        for p in self.prs:
            if short in (p.get("body") or "") or short in p.get("title", ""):
                return p["closedAt"][:19]
        return "9999"

    def gh(self, *args):
        if args[:2] == ("search", "prs"):
            return [p for p in self.prs if args[2] in (p.get("title", "") + (p.get("body") or ""))], None
        if args[:2] == ("pr", "view"):
            return {"mergedAt": self.views.get(args[2])}, None
        return None, "unexpected"

    def run_(self):
        with mock.patch.object(eo.h0_errors, "token_of", lambda c: "t"):
            return eo.outcomes(self.ctx, 90, NOW, self.get, self.gh, CONF)

    def pr(self, n, merged, body):
        self.prs.append({"number": n, "title": "fix", "body": body, "closedAt": merged})

    def test_verdicts_from_counts_before_and_after_the_merge(self):
        for short, counts in {"APP-BACKEND-1": (40, 0), "APP-BACKEND-2": (40, 8), "APP-BACKEND-3": (40, 30),
                              "APP-BACKEND-4": (3, 0)}.items():
            self.issues[short], self.counts[short] = issue(short), counts
        self.pr(1, "2026-10-01T10:00:00Z", "Fixes APP-BACKEND-1 and APP-BACKEND-2")
        self.pr(2, "2026-10-02T10:00:00Z", "APP-BACKEND-3, APP-BACKEND-4")
        rows, problem = self.run_()
        self.assertIsNone(problem)
        self.assertEqual({"APP-BACKEND-1": "gone", "APP-BACKEND-2": "dropped", "APP-BACKEND-3": "still there",
                          "APP-BACKEND-4": "too rare to tell"}, {r["ref"]: r["verdict"] for r in rows})
        self.assertIn("**2 of 3 fixes worked**", eo.markdown(rows, 90, now=NOW))

    def test_a_tracker_url_counts_and_a_recent_merge_is_too_early(self):
        self.issues["APP-WEB-9"], self.counts["APP-WEB-9"] = dict(issue("APP-WEB-9", "app-web"), id="77"), (50, 0)
        self.pr(3, "2026-11-15T10:00:00Z", "see https://acme.sentry.io/issues/77/ APP-WEB-9")
        rows, _ = self.run_()
        self.assertEqual([("APP-WEB-9", "too early")], [(r["ref"], r["verdict"]) for r in rows])

    def test_a_task_made_from_an_issue_is_listed_before_its_pr_merges(self):
        d = h0_tlife.create(self.ctx, "web-1th", "change")
        with h0_tbase.editing(d) as t:
            t["source"], t["pr"] = "sentry:APP-WEB-1TH", 12
        self.issues["APP-WEB-1TH"] = issue("APP-WEB-1TH", "app-web")
        rows, _ = self.run_()
        self.assertEqual([("APP-WEB-1TH", "web-1th", "not merged")], [(r["ref"], r["task"], r["verdict"]) for r in rows])

    def test_other_projects_issues_are_skipped(self):
        self.issues["APP-BACKEND-5"] = issue("APP-BACKEND-5", "someone-else")
        self.pr(4, "2026-10-01T10:00:00Z", "APP-BACKEND-5")
        self.assertEqual([], self.run_()[0])

    def test_written_files_hold_no_event_data(self):
        self.issues["APP-BACKEND-1"], self.counts["APP-BACKEND-1"] = issue("APP-BACKEND-1", title="KeyError for jane@example.com"), (9, 0)
        self.pr(1, "2026-10-01T10:00:00Z", "APP-BACKEND-1")
        rows, _ = self.run_()
        path, md = eo.write(self.ctx, rows, 90)
        self.assertTrue(path.endswith("errors/outcomes.md"))
        self.assertNotIn("jane@example.com", md)


if __name__ == "__main__":
    unittest.main()
