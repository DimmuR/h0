import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_qbacklog
import h0_qitem
import h0_qrun
import h0_qsend
import h0_tbase
from test_h0_queue import QueueCase

REPORT = """# Review of PR #95 (x): request changes, y

Head abc1234567 on base 0000000000 · reviewers: disbelieve

## Verdict
**Request changes**
- z
"""
COMMENTS = """## Review summary comment

@author nice fix; one blocker inline.

## Inline comments

### web/a.js L12 (B-1)
Can we add a test for this?

### web/a.js L20-22 (B-2)
[non-blocking]
Range comment.

### web/b.js L5 (B-3)
[non-blocking]
Outside the diff.
"""
PATCH = "@@ -10,3 +10,6 @@ x\n ctx\n+add\n+add\n ctx\n+add\n ctx\n@@ -30,2 +18,6 @@ y\n ctx\n+a\n+b\n+c\n+d\n ctx"


class Send(QueueCase):
    def review_task(self, n=95, report=REPORT, comments=COMMENTS):
        tid, _ = h0_qbacklog.add(self.ctx, None, review=n)
        d = h0_tbase.task_dir(self.ctx, tid)
        with h0_tbase.editing(d) as t:
            t["status"], t["stage"] = "done", "review"
        out = os.path.join(self.ctx, "reviews", f"pr{n}")
        os.makedirs(out)
        for name, text in (("report.md", report), ("pr-comments.md", comments)):
            with open(os.path.join(out, name), "w", encoding="utf-8") as f:
                f.write(text)
        os.makedirs(os.path.join(d, "runs", "2026-12-12-000000-review"))
        with open(os.path.join(d, "runs", "2026-12-12-000000-review", "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": "done", "out": f"reviews/pr{n}"}, f)
        return h0_tbase.load(d), out

    def fake_gh(self, head="abc1234567ff", author="other", pending=False, state="open", fork=False, assoc="MEMBER"):
        calls = []

        def gh(args, cwd, stdin=None):
            calls.append((args, stdin))
            if args[:2] == ["api", "user"]:
                return {"login": "Me"}
            path = next(a for a in args if a.startswith("repos/"))
            if args[1] == "-X":
                return {"id": 7, "html_url": "https://x/review/7"}
            if path.split("?")[0].endswith("/reviews"):
                return [[{"user": {"login": "me"}, "state": "PENDING"}] if pending else []]
            if path.split("?")[0].endswith("/files"):
                return [[{"filename": "web/a.js", "patch": PATCH}]]
            return {"state": state, "user": {"login": author}, "author_association": assoc,
                    "head": {"sha": head, "repo": {"full_name": "fork/r" if fork else "o/r"}},
                    "base": {"repo": {"full_name": "o/r"}}}
        return gh, calls

    def test_levels_default_off_and_set_one_kind_at_a_time(self):
        self.assertEqual({"reviews": False, "code": False}, h0_qsend.settings(self.ctx))
        self.assertEqual("send", h0_qitem.set_level(self.ctx, "review", "send"))
        self.assertEqual({"reviews": True, "code": False}, h0_qsend.settings(self.ctx))
        self.assertEqual("prepare", h0_qitem.set_level(self.ctx, "feedback", "prepare"))
        self.assertEqual(({"reviews": True, "code": False}, "prepare"),
                         (h0_qsend.settings(self.ctx), h0_qitem.level(self.ctx, "feedback")))
        self.assertEqual("off", h0_qitem.set_level(self.ctx, "review", "off"))
        import h0_qauto
        self.assertEqual({"feedback": True, "reviews": False}, h0_qauto.settings(self.ctx))
        with open(os.path.join(self.ctx, "queue", "stages.json"), encoding="utf-8") as f:
            self.assertIn("command", json.load(f))

    def test_setting_a_level_refuses_a_damaged_stages_json_and_leaves_it_as_it_was(self):
        path = os.path.join(self.ctx, "queue", "stages.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        text = '{"slots": {"work": 3}, "quiet": "22:00-07:00",}'
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        with self.assertRaises(h0_qitem.Refused):
            h0_qitem.set_level(self.ctx, "review", "prepare")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(text, f.read())

    def test_an_item_on_or_off_beats_the_project_now_and_at_the_runs_start(self):
        task, _ = self.review_task()
        gh, calls = self.fake_gh()
        h0_qitem.set_mode(self.ctx, 95, "on", "review")
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh,
                                             at_start={"reviews": False, "code": False, "items": {}}))
        self.assertEqual([], calls)
        self.assertIsNotNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh,
                                                at_start={"reviews": False, "code": False, "items": {"95": "on"}}))
        task, _ = self.review_task(n=96)
        h0_qitem.set_level(self.ctx, "review", "send")
        h0_qitem.set_mode(self.ctx, 96, "off", "review")
        gh, calls = self.fake_gh()
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh))
        self.assertEqual([], calls)

    def test_review_is_posted_submitted_only_with_reviews_on(self):
        task, out = self.review_task()
        gh, calls = self.fake_gh()
        logged = []
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh))
        self.assertEqual([], calls)
        h0_qitem.set_level(self.ctx, "review", "send")
        text = h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh)
        self.assertIn("request changes", text)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual(("REQUEST_CHANGES", "abc1234567ff"), (body["event"], body["commit_id"]))
        self.assertEqual([("web/a.js", 12, None), ("web/a.js", 22, 20)],
                         [(c["path"], c["line"], c.get("start_line")) for c in body["comments"]])
        self.assertIn("`web/b.js` L5", body["body"])
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, "queue", "auto-sent.json")))
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh))
        self.assertIn("already posted", logged[-1])

    def test_review_not_posted_when_the_pr_moved_is_mine_or_has_my_pending_review(self):
        task, _ = self.review_task()
        h0_qitem.set_level(self.ctx, "review", "send")
        for kw, why in (({"head": "def0000000"}, "moved"), ({"author": "me"}, "your own"),
                        ({"pending": True}, "pending review"), ({"state": "closed"}, "closed"),
                        ({"fork": True}, "fork"), ({"assoc": "CONTRIBUTOR"}, "without access")):
            gh, calls = self.fake_gh(**kw)
            logged = []
            self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t, into=logged: into.append(t), gh=gh))
            self.assertIn(why, logged[-1])
            self.assertFalse(any(s for _, s in calls))

    def test_a_switch_turned_on_during_the_run_does_not_count(self):
        task, _ = self.review_task()
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        off_at_start = {"reviews": False, "code": False}
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh, at_start=off_at_start))
        self.assertEqual([], calls)
        self.assertIsNotNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh,
                                                at_start={"reviews": True, "code": False}))

    def test_review_out_folder_must_sit_under_reviews_pr(self):
        task, _ = self.review_task()
        d = h0_tbase.task_dir(self.ctx, task["id"])
        with open(os.path.join(d, "runs", "2026-12-12-000000-review", "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": "done", "out": "reviews/pr95/../../queue"}, f)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        logged = []
        h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh)
        self.assertIn("not under reviews/pr95", logged[-1])
        self.assertEqual([], calls)

    def test_by_hand_draft_is_a_pending_review_of_the_newest_round(self):
        self.review_task()
        r2 = os.path.join(self.ctx, "reviews", "pr95", "r2")
        os.makedirs(r2)
        for name, text in (("report.md", REPORT.replace("**Request changes**", "**Comment**")),
                           ("pr-comments.md", COMMENTS)):
            with open(os.path.join(r2, name), "w", encoding="utf-8") as f:
                f.write(text)
        gh, calls = self.fake_gh(author="me")
        text = h0_qsend.post_by_hand(self.ctx, 95, "draft", gh=gh)
        self.assertIn("pending review", text)
        body = json.loads(next(s for a, s in calls if s))
        self.assertNotIn("event", body)
        gh, calls = self.fake_gh()
        h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        self.assertEqual("COMMENT", json.loads(next(s for a, s in calls if s))["event"])

    def test_a_range_over_two_diff_hunks_is_posted_on_one_line(self):
        task, _ = self.review_task(comments=COMMENTS.replace("L20-22", "L14-20"))
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        c = next(c for c in body["comments"] if "Range" in c["body"])
        self.assertEqual(("web/a.js", 20), (c["path"], c["line"]))
        self.assertNotIn("start_line", c)

    def test_by_hand_refuses_a_moved_pr_and_a_queue_stage(self):
        self.review_task()
        gh, calls = self.fake_gh(head="def0000000")
        with self.assertRaisesRegex(h0_qsend.NotSent, "moved"):
            h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        os.environ["H0_STAGE"] = "review"
        try:
            with self.assertRaisesRegex(h0_qsend.NotSent, "user's go"):
                h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=self.fake_gh()[0])
        finally:
            del os.environ["H0_STAGE"]
        self.assertFalse(any(s for _, s in calls))

    def test_by_hand_ready_goes_out_only_once(self):
        self.review_task()
        gh, calls = self.fake_gh()
        h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        with self.assertRaisesRegex(h0_qsend.NotSent, "already posted"):
            h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        self.assertEqual(1, sum(1 for _, s in calls if s))

    def test_a_review_the_queue_posted_is_not_posted_again_by_hand(self):
        task, _ = self.review_task()
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        self.assertEqual(1, sum(1 for _, s in calls if s))
        with self.assertRaisesRegex(h0_qsend.NotSent, "already posted"):
            h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        self.assertEqual(1, sum(1 for _, s in calls if s))

    def test_a_review_posted_by_hand_is_not_posted_again_by_the_queue(self):
        task, _ = self.review_task()
        gh, calls = self.fake_gh()
        h0_qsend.post_by_hand(self.ctx, 95, "ready", gh=gh)
        h0_qitem.set_level(self.ctx, "review", "send")
        logged = []
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh))
        self.assertIn("already posted", logged[-1])
        self.assertEqual(1, sum(1 for _, s in calls if s))

    def test_feedback_not_sent_when_an_outsider_asked(self):
        task = {"id": "t", "kind": "feedback", "pr": 1}
        asks = {"state": "OPEN", "asks": [{"who": "stranger", "trusted": False}, {"who": "rev", "trusted": True}]}
        with self.assertRaises(h0_qsend.NotSent) as e:
            h0_qsend.send_feedback(self.ctx, task, pending=lambda pr, cwd: asks)
        self.assertIn("stranger", str(e.exception))

    def test_feedback_not_sent_when_github_cannot_say_who_asked(self):
        task = {"id": "t", "kind": "feedback", "pr": 1, "stage": "replies", "target": "replies"}
        h0_qitem.set_level(self.ctx, "feedback", "send")
        sent, logged = [], []
        with mock.patch.object(h0_qsend.h0_post, "send", lambda *a, **k: sent.append(a)), \
                mock.patch.object(h0_qsend.h0_prfeedback, "pending_for", lambda ctx: lambda pr, cwd: None):
            self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t)))
        self.assertEqual([], sent)
        self.assertIn("could not read who asked", logged[-1])

    def test_feedback_not_sent_to_a_pr_merged_or_closed_during_the_run(self):
        task = {"id": "t", "kind": "feedback", "pr": 1}
        sent = []
        with mock.patch.object(h0_qsend.h0_post, "send", lambda *a, **k: sent.append(a)):
            for state in ("MERGED", "CLOSED"):
                asks = {"state": state, "asks": [{"who": "rev", "trusted": True}]}
                with self.assertRaises(h0_qsend.NotSent) as e:
                    h0_qsend.send_feedback(self.ctx, task, pending=lambda pr, cwd, got=asks: got)
                self.assertIn(state.lower(), str(e.exception))
        self.assertEqual([], sent)

    def test_a_pr_switched_off_stays_off_when_more_prs_are_open_than_gh_lists_by_default(self):
        import h0_qauto
        h0_qitem.set_mode(self.ctx, 77, "off", "feedback")
        prs = [{"number": n, "title": "x"} for n in range(120, 76, -1)]

        def gh(args, cwd):
            return prs[:int(args[args.index("--limit") + 1]) if "--limit" in args else 30]
        said = []
        for limit in (h0_qauto.PR_LIMIT, 43):
            with mock.patch.object(h0_qauto, "PR_LIMIT", limit):
                h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t),
                                         pending=lambda pr, cwd: None, gh=gh)
        self.assertEqual({"77": "off"}, h0_qitem.modes(self.ctx))
        self.assertFalse([t for t in said if "#77" in t])

    def test_approve_with_no_comments_posts_the_short_summary(self):
        report = REPORT.replace("**Request changes**", "**Approve**")
        task, _ = self.review_task(report=report, comments="## Review summary comment\nLooks good 🚀\n\n"
                                                           "## Inline comments\nNo comments.\n")
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual(("APPROVE", "Looks good 🚀", []), (body["event"], body["body"], body["comments"]))

    def test_backticked_or_numbered_paths_stay_inline(self):
        comments = (COMMENTS.replace("### web/a.js L12", "### `web/a.js` L12")
                    .replace("### web/a.js L20-22", "### 2. web/a.js L20-22"))
        task, _ = self.review_task(comments=comments)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual([("web/a.js", 12), ("web/a.js", 22)], [(c["path"], c["line"]) for c in body["comments"]])

    def test_a_heading_inside_a_fenced_example_keeps_the_rest_of_the_comments(self):
        comments = COMMENTS.replace("Can we add a test for this?",
                                    "The config loses its header. It should read:\n\n```md\n## Settings\n### port\n"
                                    "```\n\nExpected: the header stays.")
        task, _ = self.review_task(comments=comments)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual([("web/a.js", 12), ("web/a.js", 22)], [(c["path"], c["line"]) for c in body["comments"]])
        self.assertIn("## Settings\n### port\n```\n\nExpected: the header stays.", body["comments"][0]["body"])
        self.assertIn("Outside the diff.", body["body"])

    def test_an_unclosed_fence_in_one_comment_keeps_the_later_comments_apart(self):
        comments = COMMENTS.replace("Can we add a test for this?", "Use this:\n\n```python\nx = 1\n")
        task, _ = self.review_task(comments=comments)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual([("web/a.js", 12), ("web/a.js", 22)], [(c["path"], c["line"]) for c in body["comments"]])
        self.assertNotIn("### web/a.js L20-22", body["comments"][0]["body"])

    def test_a_shorter_fence_inside_a_longer_one_does_not_close_it(self):
        comments = COMMENTS.replace("Can we add a test for this?",
                                    "The README should show:\n\n````md\n```\n### not a heading\n```\n````\n")
        task, _ = self.review_task(comments=comments)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        h0_qsend.after_run(self.ctx, task, lambda e, t: None, gh=gh)
        body = json.loads(next(s for a, s in calls if s))
        self.assertEqual([("web/a.js", 12), ("web/a.js", 22)], [(c["path"], c["line"]) for c in body["comments"]])
        self.assertIn("### not a heading", body["comments"][0]["body"])

    def test_unreadable_heading_is_not_sent(self):
        comments = COMMENTS.replace("### web/b.js L5 (B-3)", "### Reply in the existing thread on web/b.js")
        task, _ = self.review_task(comments=comments)
        h0_qitem.set_level(self.ctx, "review", "send")
        gh, calls = self.fake_gh()
        logged = []
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: logged.append(t), gh=gh))
        self.assertFalse(any(s for a, s in calls))
        self.assertIn("heading without", logged[-1])

    def test_code_switch_sends_feedback_rounds_never_changes(self):
        h0_qitem.set_level(self.ctx, "feedback", "send")
        sent = []
        real = h0_qsend.send_feedback
        h0_qsend.send_feedback = lambda ctx, task: sent.append(task["id"]) or "pushed"
        try:
            for kind, target in (("feedback", "replies"), ("change", "handover")):
                task = {"id": f"t-{kind}", "kind": kind, "stage": target, "target": target, "pr": 1}
                h0_qsend.after_run(self.ctx, task, lambda e, t: None)
            unfinished = {"id": "t-mid", "kind": "feedback", "stage": "decide", "target": "replies", "pr": 1}
            h0_qsend.after_run(self.ctx, unfinished, lambda e, t: None)
        finally:
            h0_qsend.send_feedback = real
        self.assertEqual(["t-feedback"], sent)
        h0_qitem.set_level(self.ctx, "feedback", "prepare")
        task = {"id": "t-feedback", "kind": "feedback", "stage": "replies", "target": "replies", "pr": 1}
        self.assertIsNone(h0_qsend.after_run(self.ctx, task, lambda e, t: None))

    def test_queue_runs_start_with_the_guard_hook(self):
        cfg = h0_qrun.load_config(self.ctx)
        cfg["command"] = ["claude", "-p", "--model", "{model}", "{prompt}"]
        task, _ = self.review_task()
        cmd = h0_qrun.stage_command(cfg, self.ctx, task, h0_tbase.task_dir(self.ctx, task["id"]), "review", "r",
                                    self.tmp.name, "none", 1)
        self.assertEqual("--settings", cmd[1])
        self.assertIn("queue_guard.py", cmd[2])


if __name__ == "__main__":
    unittest.main()
