import json
import os
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_reviewers as rv


def comment(cid, who, body, kind="design", replies=(), date="2026-10-01T10:00:00Z"):
    return {"id": cid, "reviewer": who, "path": "api/views.py", "line": "12", "created_at": date, "body": body,
            "replies": list(replies), "label": {"sev": "S", "kind": kind, "gist": body[:30]}}


class Reviewers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        for pr, cs in ((10, [comment("1", "ana", "Please reuse the shared helper instead of a local copy."),
                             comment("2", "me", "Done.")]),
                       (11, [comment("3", "bob", "Keep this local; the shared helper drags in too much.",
                                     replies=[{"user": "ana", "body": "I'd still reuse it."},
                                              {"user": "me", "body": "ok"}]),
                             comment("4", "bob", "Typo here.", kind="bug")])):
            d = os.path.join(self.ctx, "bench", "reviews", "cases", str(pr))
            os.makedirs(d)
            with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as f:
                json.dump({"pr": pr, "author": "me", "url": f"https://github.com/o/r/pull/{pr}", "comments": cs,
                           "review_bodies": [{"reviewer": "ana", "body": "Looks good overall."}]}, f)
        rules = os.path.join(self.ctx, "project", "review-rules")
        os.makedirs(rules)
        with open(os.path.join(rules, "layering.md"), "w", encoding="utf-8") as f:
            f.write("# Layering\n\n## Helpers\n\nA helper used once stays next to its caller.\n")
        self.out = os.path.join(self.tmp.name, "out")

    def test_gather_keeps_other_reviewers_and_splits_how_from_what(self):
        d, rows = rv.gather_cmd(self.ctx, out=self.out)
        self.assertEqual({"1", "3", "4", "10-review-1", "11-review-1"}, {r["id"] for r in rows})
        three = next(r for r in rows if r["id"] == "3")
        self.assertEqual((["ana"], "https://github.com/o/r/pull/11#discussion_r3"),
                         ([x["user"] for x in three["replies"]], three["url"]))
        with open(os.path.join(d, "input-1.md"), encoding="utf-8") as f:
            how = f.read()
        with open(os.path.join(d, "input-2.md"), encoding="utf-8") as f:
            what = f.read()
        self.assertIn("id 3 · bob · #11 api/views.py:12", how)
        self.assertIn("reply ana: I'd still reuse it.", how)
        self.assertIn("review-rules/layering.md", how)
        self.assertIn("id 4 · bob", what)
        self.assertNotIn("id 4 ·", how)

    def test_render_keeps_items_whose_quotes_check_out_and_names_the_rest(self):
        d, _ = rv.gather_cmd(self.ctx, out=self.out)
        with open(os.path.join(d, "findings.json"), "w", encoding="utf-8") as f:
            json.dump({"items": [
                {"topic": "Shared helper or local code", "question": "When do we reuse a shared helper?",
                 "kind": "reviewers disagree", "times": 2, "options": ["Always reuse", "Reuse from the second caller"],
                 "meanwhile": "h0 reuses and says why in the PR",
                 "asks": [{"comment": "1", "said": "reuse it", "quote": "reuse the shared helper"},
                          {"comment": "3", "said": "keep it local", "quote": "Keep this local;"},
                          {"rule": "review-rules/layering.md", "said": "local when used once",
                           "quote": "A helper used once stays next to its caller."}]},
                {"topic": "Made up", "question": "?", "asks": [{"comment": "1", "quote": "never said this"},
                                                              {"comment": "99", "quote": "x"}]},
                {"topic": "Lonely", "question": "?", "asks": [{"comment": "4", "quote": "Typo here."}]},
            ]}, f)
        path, items, dropped = rv.render(d, now="2026-11-22 20:00")
        self.assertEqual(["Shared helper or local code"], [i["topic"] for i in items])
        self.assertEqual(["#10 api/views.py:12", "#11 api/views.py:12", "review-rules/layering.md"],
                         [a["where"] for a in items[0]["asks"]])
        self.assertEqual({"Made up", "Lonely"}, {t for t, _ in dropped})
        self.assertIn("quote not by ana in comment 1; no comment 99", dict(dropped)["Made up"])
        with open(path, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("When do we reuse a shared helper?", page)
        self.assertIn("https://github.com/o/r/pull/11#discussion_r3", page)
        self.assertIn("prefers-color-scheme: dark", page)
        self.assertIn("Left out, evidence did not check out: Made up", page)
        with open(os.path.join(d, "report.md"), encoding="utf-8") as f:
            self.assertIn("**To decide:** When do we reuse a shared helper?", f.read())

    def test_render_drops_an_ask_whose_quote_is_another_reviewers_words(self):
        d, _ = rv.gather_cmd(self.ctx, out=self.out)
        with open(os.path.join(d, "findings.json"), "w", encoding="utf-8") as f:
            json.dump({"items": [
                {"topic": "Bob in Ana's words", "question": "?",
                 "asks": [{"reviewer": "ana", "comment": "1", "quote": "reuse the shared helper"},
                          {"reviewer": "bob", "comment": "1", "quote": "instead of a local copy"}]},
                {"topic": "Bob credited with Ana's reply", "question": "?",
                 "asks": [{"comment": "1", "quote": "reuse the shared helper"},
                          {"comment": "3", "quote": "I'd still reuse it."}]},
                {"topic": "Ana's reply under her name", "question": "?",
                 "asks": [{"reviewer": "bob", "comment": "3", "quote": "Keep this local;"},
                          {"reviewer": "ana", "comment": "3", "quote": "I'd still reuse it."}]},
            ]}, f)
        _, items, dropped = rv.render(d, now="2026-11-22 20:00")
        self.assertEqual(["Ana's reply under her name"], [i["topic"] for i in items])
        self.assertEqual(["bob", "ana"], [a["reviewer"] for a in items[0]["asks"]])
        self.assertEqual({"Bob in Ana's words": "quote not by bob in comment 1",
                          "Bob credited with Ana's reply": "quote not by bob in comment 3"}, dict(dropped))

    def test_the_page_carries_the_shared_look_inline(self):
        g = {"comments": [], "since": None}
        page = rv.page(g, [], [], "2026-11-22 20:00")
        self.assertEqual(1, page.count("h0 pages: the shared look"))
        self.assertNotIn('rel="stylesheet"', page)


if __name__ == "__main__":
    unittest.main()
