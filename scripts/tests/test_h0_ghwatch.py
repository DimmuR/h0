import json
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_ghwatch as w

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(a) + "\n")
answer = json.load(open(os.environ["FAKE_ANSWER"]))
etag = answer["etag"]
if "If-None-Match: " + etag in a:
    print("HTTP/2.0 304 Not Modified\nX-Poll-Interval: 60\n")
    sys.exit(1)
print("HTTP/2.0 200 OK\r\nEtag: " + etag + "\r\nX-Poll-Interval: 90\r\n\r\n" + json.dumps(answer["items"]))
'''


def item(repo, at):
    return {"repository": {"full_name": repo}, "updated_at": at, "reason": "review_requested"}


class Watch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        gh = os.path.join(self.tmp.name, "gh")
        with open(gh, "w", encoding="utf-8") as f:
            f.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        self.answer = os.path.join(self.tmp.name, "answer.json")
        self.log = os.path.join(self.tmp.name, "log")
        env = mock.patch.dict(os.environ, {"H0_GH": gh, "XDG_STATE_HOME": self.tmp.name, "FAKE_ANSWER": self.answer,
                                           "FAKE_LOG": self.log})
        env.start()
        self.addCleanup(env.stop)

    def say(self, etag, *items):
        with open(self.answer, "w", encoding="utf-8") as f:
            json.dump({"etag": etag, "items": list(items)}, f)

    def test_first_poll_is_a_baseline_then_only_newer_activity_counts(self):
        self.say("e1", item("acme/app", "2026-12-05T08:00:00Z"))
        self.assertIsNone(w.poll(now=0))
        self.assertIsNone(w.poll(now=30))
        self.assertEqual(set(), w.poll(now=100))
        self.say("e2", item("acme/app", "2026-12-05T08:00:00Z"), item("acme/web", "2026-12-05T09:00:00Z"))
        self.assertEqual({"acme/web"}, w.poll(now=200))
        with open(self.log, encoding="utf-8") as f:
            calls = [json.loads(x) for x in f]
        self.assertEqual(3, len(calls))
        self.assertIn("If-None-Match: e1", calls[1])

    def test_off_asks_nothing(self):
        with mock.patch.dict(os.environ, {"H0_GH_WATCH": "0"}):
            self.assertIsNone(w.poll(now=0))
        self.assertFalse(os.path.exists(self.log))

    def test_refresh_only_when_the_day_page_is_open(self):
        ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(ctx)
        with mock.patch.object(w.subprocess, "Popen") as popen:
            self.assertFalse(w.refresh(ctx))
            os.makedirs(os.path.join(ctx, "today"))
            day = w.datetime.date.today().isoformat()
            with open(os.path.join(ctx, "today", f"{day}.json"), "w", encoding="utf-8") as f:
                f.write("{}")
            popen.return_value.poll.return_value = None
            self.assertTrue(w.refresh(ctx))
            self.assertFalse(w.refresh(ctx))
        self.assertNotIn("--local", popen.call_args.args[0])

    def test_refresh_leaves_new_comment_counts_unread(self):
        ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(ctx, "today"))
        day = w.datetime.date.today().isoformat()
        with open(os.path.join(ctx, "today", f"{day}.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with mock.patch.object(w.subprocess, "Popen") as popen:
            self.assertTrue(w.refresh(ctx))
        self.assertIn("--no-mark", popen.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
