import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_today
import h0_today_page as tp


def pr(number=5, state="changes", **kw):
    return {"repo": "acme/app", "number": number, "title": "Mine", "url": f"https://gh/{number}", "draft": state == "draft",
            "review": "CHANGES_REQUESTED", "mergeable": "MERGEABLE", "ci_failed": [], "ci_running": 0, "new_comments": 0,
            "first_look": False, "state": state, "round": 1, "since": "2026-11-16T09:00:00Z", "who": ["kim"],
            "pushed": 0, **kw}


def task(tid, group, **kw):
    return {"id": tid, "title": tid, "group": group, "stage": "plan", "status": "ready", **kw}


def day(date="2026-11-17", scope="orbit"):
    return {
        "date": date, "scope": scope, "priorities": "reviews first", "github": True, "problems": ["x: no gh"],
        "review_requests": [{"repo": "acme/app", "number": 7, "title": "Fix <it>", "url": "https://gh/7", "author": "bob",
                             "created": "2026-11-10T10:00:00Z", "watched": True}],
        "my_prs": [pr()],
        "projects": [{"name": "orbit", "repo": "acme/app", "approvals": 3, "undated_notes": 0, "undated_list": [],
                      "last_run": None, "due_notes": [{"id": "W3", "title": "Ask about icons", "due": "2026-11-17"}],
                      "tasks": []}],
    }


def rows_of(g, title):
    return {t: rows for t, _, rows, _ in tp.sections(g)}[title]


def work(g, key):
    return next(r for r in rows_of(g, "My work") if r["key"] == key)


class TestLinks(unittest.TestCase):
    def test_links_come_from_the_users_config_and_bad_ones_are_left_out(self):
        d = tempfile.mkdtemp()
        cfg = os.path.join(d, "today.yaml")
        with open(cfg, "w", encoding="utf-8") as f:
            f.write("links:\n  - title: Open items\n    url: https://claude.ai/artifact/x\n"
                    "  - title: Bad\n    url: javascript:alert(1)\n  - just text\n")
        self.assertEqual([{"title": "Open items", "url": "https://claude.ai/artifact/x"}], tp.links(cfg))
        tp.write_index(d, cfg)
        with open(os.path.join(d, "days.js"), encoding="utf-8") as f:
            self.assertIn('"title": "Open items"', f.read())


class TestPage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        p = mock.patch.object(h0_today, "CONFIG", os.path.join(self.dir, "no-config.yaml"))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"H0_ITEMS_DIR": tempfile.mkdtemp()})
        p.start()
        self.addCleanup(p.stop)

    def read(self, date="2026-11-17"):
        with open(os.path.join(self.dir, f"{date}.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_the_day_file_keeps_what_was_done_as_completed(self):
        tp.write(day(), self.dir, now="2026-11-17T06:00")
        later = day()
        later["review_requests"] = []
        later["projects"][0]["due_notes"] = []
        page = tp.write(later, self.dir, now="2026-11-17T14:00")
        doc = self.read()
        review = doc["rows"]["review:acme/app#7"]
        self.assertEqual(("completed", "2026-11-17T14:00", "review done", "2026-11-17T06:00"),
                         (review["status"], review["completed_at"], review["completed_why"], review["first_seen"]))
        self.assertEqual("completed", doc["rows"]["note:orbit:W3"]["status"])
        self.assertEqual("open", doc["rows"]["pr:acme/app#5"]["status"])
        self.assertEqual(["Today's plan", "Reviews", "My work"], [x["title"] for x in doc["sections"]][:3])
        self.assertEqual(["review:acme/app#7"], doc["sections"][1]["keys"])
        self.assertEqual("index.html", os.path.basename(page))
        with open(os.path.join(self.dir, "2026-11-17.js"), encoding="utf-8") as f:
            self.assertTrue(f.read().startswith("H0_DAY({"))
        with open(os.path.join(self.dir, "days.js"), encoding="utf-8") as f:
            self.assertEqual('H0_DAYS(["2026-11-17"], [], []);\n', f.read())

    def test_the_three_blocks_come_first_and_only_notes_for_today_are_the_plan(self):
        g = day()
        g["projects"][0]["tasks"] = [task("3445-x", "blocked", status="blocked:question", questions=["Q-1 Why?"])]
        secs = tp.sections(g)
        self.assertEqual(["Today's plan", "Reviews", "My work"], [t for t, *_ in secs][:3])
        self.assertEqual(["note:orbit:W3"], [r["key"] for r in secs[0][2]])
        self.assertEqual(("today", "you", "N-W3"), (secs[0][2][0]["word"], secs[0][2][0]["turn"], secs[0][2][0]["word_sub"]))
        self.assertEqual(["today", "reviews", "mine"], [tp.category(t) for t, *_ in secs][:3])

    def test_a_pr_reads_where_it_stands_on_github_and_whose_turn_it_is(self):
        g = day()
        g["my_prs"] = [pr(1, "draft", who=[]), pr(7, "draft", who=[], ci_running=2, new_comments=1),
                       pr(2, "in review", round=2, since="2026-11-15T09:00:00Z"),
                       pr(3, "changes", asks=[{"who": "kim", "bot": False, "at": "2026-11-16T09:00:00Z"}]), pr(4, "approved"), pr(6, "in review", ci_failed=["lint"]),
                       pr(8, "changes", repo="other/repo", asks=[{"who": "kim", "bot": False, "at": "2026-11-16T09:00:00Z"}])]
        got = {r["ref"]: (r["word"], r["word_note"], r["dot"], r["turn"], r["cmd"]) for r in rows_of(g, "My work")}
        self.assertEqual({"PR #1": ("draft", "", "wait", "you", None),
                          "PR #7": ("draft", "", "wait", "you", None),
                          "PR #2": ("in review", "2nd", "info", "them", None),
                          "PR #3": ("changes", "", "bad", "you", "/h0-feedback 3"),
                          "PR #4": ("approved", "", "good", "you", None),
                          "PR #6": ("in review", "", "bad", "you", None),
                          "PR #8": ("changes", "", "bad", "you", None)}, got)
        self.assertEqual("waiting for kim for 2 days", work(g, "pr:acme/app#2")["sub"])
        self.assertEqual("reviewed by kim 1 day ago, not approved", work(g, "pr:acme/app#3")["sub"])
        self.assertEqual("waiting for kim for 1 day, CI failed: lint", work(g, "pr:acme/app#6")["sub"])
        self.assertEqual("draft for 1 day, CI running, 1 new comment", work(g, "pr:acme/app#7")["sub"])
        self.assertEqual([True, True, None], [work(g, f"pr:acme/app#{n}").get("draft") for n in (1, 7, 2)])

    def test_a_pr_in_review_waits_on_others_only_once_ci_is_green(self):
        g = day()
        g["my_prs"] = [pr(1, "in review", ci_running=1), pr(2, "in review", ci_failed=["tests"]), pr(3, "in review")]
        got = {r["ref"]: r["turn"] for r in rows_of(g, "My work")}
        self.assertEqual({"PR #1": "you", "PR #2": "you", "PR #3": "them"}, got)

    def test_what_still_needs_addressing_is_the_users_turn_with_the_feedback_command_whatever_the_state(self):
        bot = [{"who": "Qodo", "bot": True, "at": "2026-11-16T09:00:00Z"}]
        g = day()
        g["my_prs"] = [pr(1, "draft", who=[], ci_running=2, asks=bot),
                       pr(2, "in review"),
                       pr(3, "approved", asks=[{"who": "kim", "bot": False, "at": "2026-11-16T09:00:00Z"}]),
                       pr(4, "changes")]
        got = {r["ref"]: (r["turn"], r["cmd"]) for r in rows_of(g, "My work")}
        self.assertEqual({"PR #1": ("you", "/h0-feedback 1"), "PR #2": ("them", None),
                          "PR #3": ("you", "/h0-feedback 3"), "PR #4": ("you", None)}, got)
        self.assertEqual("draft for 1 day, CI running, Qodo flagged something", work(g, "pr:acme/app#1")["sub"])

    def test_a_project_workflow_names_its_steps_in_its_own_words(self):
        g = day()
        g["projects"][0]["steps"] = {"merge-ready": {"word": "scal do main", "turn": "you", "cmd": "/h0-hub {id} merged"},
                                     "your-ok": {"word": "twoje OK", "turn": None, "cmd": None}}
        g["projects"][0]["tasks"] = [task("m", "merge-ready", stage="handover", status="waiting:user"),
                                     task("o", "your-ok", stage="refine", status="waiting:user")]
        m, o = work(g, "task:orbit:m"), work(g, "task:orbit:o")
        self.assertEqual(("scal do main", "you", "/h0-hub m merged"), (m["word"], m["turn"], m["cmd"]))
        self.assertEqual("twoje OK", o["word_note"])

    def test_what_waits_for_the_user_comes_first_then_h0_then_planned_then_others(self):
        g = day()
        g["my_prs"] = [pr(2, "in review"), pr(4, "approved"), pr(3, "changes")]
        g["projects"][0]["tasks"] = [task("new", "queued", stage="none", next="refine"), task("run", "running"),
                                      task("ask", "blocked", status="blocked:question", questions=["Q-1 Why?"])]
        self.assertEqual(["pr:acme/app#3", "task:orbit:ask", "pr:acme/app#4", "task:orbit:run", "task:orbit:new",
                          "pr:acme/app#2"], [r["key"] for r in rows_of(g, "My work")])

    def test_an_h0_task_is_planned_or_in_progress_with_what_h0_asks_under_the_word(self):
        g = day()
        g["projects"][0]["tasks"] = [
            task("3646", "blocked", stage="refine", status="blocked:question", questions=["Q-3 Who may open it?", "Q-4 Cache?"],
                 issue=3646, issue_url="https://gh/i/3646"),
            task("3740", "pr-ready", stage="handover", status="waiting:user", steps=3, report="file:///r.html",
                 ready="Ready to post after the three steps below."),
            task("ok", "your-ok", status="waiting:user"),
            task("1th", "queued", stage="none", next="refine"),
            task("2nd", "queued", next="plan-check"),
            task("3rd", "queued", next="plan", in_queue=True)]
        got = {r["task"]: (r["word"], r["word_note"], r["turn"], r["cmd"], r["dot"])
               for r in rows_of(g, "My work") if r.get("task")}
        self.assertEqual({"3646": ("in progress", "question", "you", "/h0-hub continue 3646", "bad"),
                          "3740": ("make PR", "3 steps left", "you", None, "wait"),
                          "ok": ("in progress", "your OK", "you", None, "wait"),
                          "1th": ("planned", "", "you", "/h0-build 1th", "idle"),
                          "2nd": ("in progress", "", "you", "/h0-build 2nd", "idle"),
                          "3rd": ("queued", "", "h0", None, "idle")}, got)
        self.assertEqual("Next: plan.", work(g, "task:orbit:3rd")["sub"])
        ask = work(g, "task:orbit:3646")
        self.assertEqual(("#3646", "In refine"), (ask["ref"], ask["state"]))
        self.assertIn("2 questions at refine (what to build): Q-3 Who may open it? …", ask["sub"])
        self.assertEqual("Tested: it works. Ready to post after the three steps below. 3 steps left before review.",
                         work(g, "task:orbit:3740")["sub"])
        self.assertEqual("Built", work(g, "task:orbit:3740")["state"])

    def test_a_handed_over_task_asks_you_to_test_it_then_to_make_the_pr_or_merge(self):
        g = day()
        g["projects"][0]["tasks"] = [
            task("t1", "test", stage="handover", status="waiting:user", ready="Built and checked."),
            task("t2", "test", stage="handover", status="waiting:user", tested={"result": "bugs", "bugs": 2,
                                                                                  "text": "save loses the theme"}),
            task("t3", "merge-ready", stage="handover", status="waiting:user", branch="h0/t3")]
        got = {r["task"]: (r["word"], r["word_note"], r["cmd"], r["dot"]) for r in rows_of(g, "My work") if r.get("task")}
        self.assertEqual({"t1": ("test it", "", "/h0-hub t1 works", "wait"),
                          "t2": ("test it", "2 bugs", "/h0-hub t2 works", "bad"),
                          "t3": ("merge", "", "/h0-hub t3 merged", "wait")}, got)
        self.assertIn("Try it with the handover's test script", work(g, "task:orbit:t1")["sub"])
        self.assertIn("You found 2 bugs: save loses the theme", work(g, "task:orbit:t2")["sub"])
        self.assertIn("Merge h0/t3", work(g, "task:orbit:t3")["sub"])

    def test_a_failed_task_says_which_stage_and_why_and_a_live_session_takes_the_turn(self):
        g = day()
        failed = task("fb1", "blocked", stage="fix", status="blocked:failed",
                      failed={"stage": "self-check:r1", "why": "acceptance checks ran on 6c73, branch is at 592a"})
        g["projects"][0]["tasks"] = [failed]
        row = work(g, "task:orbit:fb1")
        self.assertEqual(("in progress", "failed", "you", "/h0-hub continue fb1"), (row["word"], row["word_note"], row["turn"], row["cmd"]))
        self.assertIn("failed twice: acceptance checks ran on 6c73", row["sub"])
        g["projects"][0]["tasks"] = [dict(failed, active_at="09:32")]
        row = work(g, "task:orbit:fb1")
        self.assertEqual(("working", "h0", "run"), (row["word_note"], row["turn"], row["dot"]))
        self.assertIn("still working on it (last change 09:32)", row["sub"])

    def test_the_h0_tasks_of_a_pr_are_lines_of_its_row_but_never_by_issue(self):
        g = day()
        g["projects"][0]["tasks"] = [task("fb1", "running", stage="fix", status="running", pr=5, issue=77),
                                      task("other", "pr-ready", stage="handover", status="waiting:user", issue=77)]
        keys = [r["key"] for r in rows_of(g, "My work")]
        self.assertEqual(["task:orbit:other", "pr:acme/app#5"], keys)
        row = work(g, "pr:acme/app#5")
        self.assertEqual(("in progress", "h0", "run", [("GitHub", "changes"), ("h0", "running")], ["task:orbit:fb1"]),
                         (row["word"], row["turn"], row["dot"], [(p["src"], p["word"]) for p in row["parts"]], row["folded"]))
        self.assertIsNone(row["cmd"])
        prev = tp.day_doc(dict(g, my_prs=[]), None, now="2026-11-17T06:00")
        self.assertIn("task:orbit:fb1", prev["rows"])
        doc = tp.day_doc(g, prev, now="2026-11-17T09:00")
        self.assertNotIn("task:orbit:fb1", doc["rows"])
        g["projects"][0]["tasks"][0].update(group="replies", stage="replies", status="waiting:user")
        later = tp.day_doc(g, doc, now="2026-11-17T11:00")["rows"]["pr:acme/app#5"]
        self.assertEqual(("in progress", "you", "wait"), (later["word"], later["turn"], later["dot"]))
        self.assertEqual("2026-11-17T11:00", later["history"][-1]["at"])
        self.assertTrue(later["history"][-1]["text"].startswith("h0: replies ready"), later["history"])

    def test_a_planned_task_whose_issue_closed_offers_drop_not_build(self):
        g = day()
        g["projects"][0]["tasks"] = [task("3570-x", "queued", stage="none", next="refine", issue=3570,
                                          issue_closed={"at": "2026-11-16", "reason": "completed"})]
        row = work(g, "task:orbit:3570-x")
        self.assertEqual(("closed", "you", "3570-x drop"), (row["word"], row["turn"], row["cmd"]))
        self.assertIn("Issue #3570 was closed as completed 2026-11-16", row["sub"])

    def test_replies_of_a_merged_pr_read_merged_and_offer_to_close_the_change(self):
        g = day()
        g["my_prs"] = []
        g["projects"][0]["tasks"] = [task("3740-tab-fb1", "replies", stage="replies", status="waiting:user", pr=3769,
                                          change="3740-tab", pr_end={"state": "merged", "at": "2026-11-19"})]
        row = work(g, "task:orbit:3740-tab-fb1")
        self.assertEqual(("merged", "good", "3740-tab merged", "you"), (row["word"], row["dot"], row["cmd"], row["turn"]))
        self.assertIn("PR #3769 merged 2026-11-19", row["sub"])

    def test_changes_are_the_users_turn_until_they_ask_for_the_review_again(self):
        g = day()
        fb = task("fb1", "replies", stage="replies", status="waiting:user", pr=5)
        g["projects"][0]["tasks"] = [fb]
        g["my_prs"] = [pr(5, "changes", pushed=2)]
        row = work(g, "pr:acme/app#5")
        self.assertEqual(("in progress", "you", ["changes", "replies ready"]),
                         (row["word"], row["turn"], [p["word"] for p in row["parts"]]))
        g["my_prs"] = [pr(5, "in review", round=2)]
        row = work(g, "pr:acme/app#5")
        self.assertEqual(("in review", "2nd", "them", "info", ["in review", "posted"]),
                         (row["word"], row["word_note"], row["turn"], row["dot"], [p["word"] for p in row["parts"]]))
        self.assertIn("in review again on GitHub", row["parts"][1]["text"])
        g["projects"][0]["tasks"] = [task("fb1", "queued", stage="snapshot", next="assess", pr=5)]
        g["my_prs"] = [pr(5, "changes")]
        row = work(g, "pr:acme/app#5")
        self.assertEqual(("in progress", "you", ["changes", "next"], "/h0-build fb1"),
                         (row["word"], row["turn"], [p["word"] for p in row["parts"]], row["cmd"]))
        g["projects"][0]["tasks"] = []
        g["my_prs"] = [pr(5, "changes", pushed=1)]
        row = work(g, "pr:acme/app#5")
        self.assertEqual(("in progress", "you", "wait", None), (row["word"], row["turn"], row["dot"], row["cmd"]))
        self.assertIn("you pushed since", row["sub"])

    def test_a_pr_that_comes_back_to_the_user_today_says_since_when(self):
        g = day()
        g["my_prs"] = [pr(5, "in review")]
        doc = tp.day_doc(g, None, now="2026-11-17T06:00")
        self.assertNotIn("back", doc["rows"]["pr:acme/app#5"])
        g["my_prs"] = [pr(5, "changes")]
        doc = tp.day_doc(g, doc, now="2026-11-17T10:00")
        self.assertEqual("2026-11-17T10:00", doc["rows"]["pr:acme/app#5"]["back"])
        doc = tp.day_doc(g, doc, now="2026-11-17T11:00")
        self.assertEqual("2026-11-17T10:00", doc["rows"]["pr:acme/app#5"]["back"])
        g["my_prs"] = [pr(5, "in review", round=2)]
        self.assertNotIn("back", tp.day_doc(g, doc, now="2026-11-17T12:00")["rows"]["pr:acme/app#5"])

    def test_a_failed_pr_search_keeps_the_open_reviews_and_prs_of_the_last_good_run(self):
        doc = tp.day_doc(day(), None, now="2026-11-17T06:00")
        failed = dict(day(), review_requests=[], my_prs=[], unread=["review_requests", "my_prs"],
                      problems=["your open PRs: gh ['HTTP 403: API rate limit exceeded']"])
        doc = tp.day_doc(failed, doc, now="2026-11-17T09:00")
        self.assertEqual(("open", "open"), (doc["rows"]["review:acme/app#7"]["status"], doc["rows"]["pr:acme/app#5"]["status"]))
        self.assertEqual(["your open PRs: gh ['HTTP 403: API rate limit exceeded']"], doc["problems"])
        redrawn = tp.day_doc(dict(day(), local=True, review_requests=[], my_prs=[]), doc, now="2026-11-17T09:30")
        self.assertEqual(("open", "open"), (redrawn["rows"]["review:acme/app#7"]["status"],
                                            redrawn["rows"]["pr:acme/app#5"]["status"]))
        gone = tp.day_doc(dict(day(), review_requests=[], my_prs=[]), doc, now="2026-11-17T10:00")["rows"]
        self.assertEqual(("completed", "completed"), (gone["review:acme/app#7"]["status"], gone["pr:acme/app#5"]["status"]))

    def test_a_merged_pr_reads_merged_and_a_closed_one_closed(self):
        g = day()
        g["my_prs"] = [pr(5, "approved"), pr(6, "changes"), pr(9, "in review")]
        doc = tp.day_doc(g, None, now="2026-11-17T06:00")
        gone = dict(g, my_prs=[], my_closed={"acme/app#5": "merged", "acme/app#6": "closed"})
        rows = tp.day_doc(gone, doc, now="2026-11-17T09:00")["rows"]
        self.assertEqual(("completed", "merged", "merged"), (rows["pr:acme/app#5"]["status"], rows["pr:acme/app#5"]["word"],
                                                           rows["pr:acme/app#5"]["completed_why"]))
        self.assertEqual(("dropped", "closed"), (rows["pr:acme/app#6"]["status"], rows["pr:acme/app#6"]["word"]))
        self.assertEqual(("completed", "in review", "PR merged or closed"),
                         (rows["pr:acme/app#9"]["status"], rows["pr:acme/app#9"]["word"], rows["pr:acme/app#9"]["completed_why"]))

    def test_a_review_request_shows_the_h0_review_running_then_ready(self):
        g = day()
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("to review", "you", "/h0-review 7", "by bob, waiting for 7 days"),
                         (row["word"], row["turn"], row["cmd"], row["sub"]))
        g["projects"][0]["reviews"] = {7: {"state": "queued", "dir": "/t/review-7"}}
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("queued", "h0", ["to review", "queued"]),
                         (row["word"], row["turn"], [p["word"] for p in row["parts"]]))
        g["projects"][0]["reviews"] = {7: {"state": "running", "part": "blind review", "at": "10:05", "dir": "/r/pr7"}}
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("reviewing", "h0", ["to review", "reviewing"]),
                         (row["word"], row["turn"], [p["word"] for p in row["parts"]]))
        self.assertIn("blind review", row["parts"][1]["text"])
        g["projects"][0]["reviews"] = {7: {"state": "done", "verdict": "request changes", "at": "11:13",
                                           "report": "/r/pr7/report.md", "dir": "/r/pr7", "lean": "changes"}}
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("ready", "you", None, ["to review", "ready"], "bad"),
                         (row["word"], row["turn"], row["cmd"], [p["word"] for p in row["parts"]], row["dot"]))
        g["projects"][0]["reviews"][7]["lean"] = "approve"
        self.assertEqual("good", rows_of(g, "Reviews")[0]["dot"])
        g["projects"][0]["reviews"][7]["lean"] = None
        self.assertEqual("wait", rows_of(g, "Reviews")[0]["dot"])
        g["projects"][0]["reviews"][7]["lean"] = "changes"
        self.assertIn("Review done 11:13: request changes", row["parts"][1]["text"])
        self.assertEqual("file:///r/pr7/report.md", row["parts"][1]["url"])

    def again(self, **kw):
        g = day()
        g["review_requests"][0].update(round=2, reviewed_at="2026-11-17T07:16:05Z", asked_at="2026-11-17T09:19:29Z",
                                       new_commits=2, force_pushed=True)
        g.update(kw)
        return g

    def test_asked_again_after_a_posted_review_the_same_row_is_to_review_again(self):
        first = day()
        first["projects"][0]["reviews"] = {7: {"state": "done", "verdict": "request changes", "at": "07:11",
                                               "report": "/r/pr7/report.md", "dir": "/r/pr7", "mtime": 100.0}}
        doc = tp.day_doc(first, None, now="2026-11-17T08:00")
        self.assertEqual("ready", doc["rows"]["review:acme/app#7"]["word"])
        posted = {"acme/app#7": {"at": "2026-11-17T07:16:05Z", "state": "CHANGES_REQUESTED"}}
        doc = tp.day_doc(dict(first, review_requests=[], my_reviews=posted), doc, now="2026-11-17T08:30")
        done = doc["rows"]["review:acme/app#7"]
        self.assertEqual(("completed", "published", "bad", True, None), (done["status"], done["word"], done["dot"], done["verdict"],
                                                                    done["turn"]))
        self.assertTrue(done["completed_why"].startswith("you asked for changes at "), done["completed_why"])
        g = self.again(my_reviews=posted)
        g["projects"][0]["reviews"] = first["projects"][0]["reviews"]
        doc = tp.day_doc(g, doc, now="2026-11-17T10:30")
        row = doc["rows"]["review:acme/app#7"]
        self.assertEqual(("open", "to review", "2nd", "/h0-review 7", None, "2026-11-17T10:30"),
                         (row["status"], row["word"], row["word_note"], row["cmd"], row.get("parts"), row["back"]))
        self.assertIn("by bob, asked again today, 2 new commits since your review at ", row["sub"])
        self.assertTrue(any(h["text"].startswith("published · you asked for changes") for h in row["history"]), row["history"])
        self.assertEqual(["review:acme/app#7"], doc["sections"][1]["keys"])
        self.assertNotEqual(done["sig"], row["sig"])

    def test_a_report_newer_than_the_posted_review_makes_the_next_round_ready(self):
        g = self.again()
        posted = tp._local("2026-11-17T07:16:05Z").timestamp()
        g["projects"][0]["reviews"] = {7: {"state": "done", "verdict": "approve", "at": "10:40", "mtime": posted + 3600,
                                           "report": "/r/pr7/r2/report.md", "dir": "/r/pr7"}}
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("ready", "2nd", None), (row["word"], row["word_note"], row["cmd"]))
        g["projects"][0]["reviews"][7].update(state="running", part="round 2")
        row = rows_of(g, "Reviews")[0]
        self.assertEqual(("reviewing", "2nd"), (row["word"], row["word_note"]))

    def test_a_request_that_left_without_a_review_of_the_user_is_dropped_not_done(self):
        doc = tp.day_doc(self.again(), None, now="2026-11-17T10:00")
        gone = self.again(review_requests=[], my_reviews={"acme/app#7": {"at": "2026-11-17T07:16:05Z", "state": "COMMENTED"}})
        row = tp.day_doc(gone, doc, now="2026-11-17T12:00")["rows"]["review:acme/app#7"]
        self.assertEqual(("dropped", "to review", "no longer waiting for your review"),
                         (row["status"], row["word"], row["completed_why"]))
        gone["my_reviews"] = {"acme/app#7": {"at": "2026-11-17T11:30:00Z", "state": "APPROVED"}}
        row = tp.day_doc(gone, doc, now="2026-11-17T12:00")["rows"]["review:acme/app#7"]
        self.assertEqual(("completed", "published", "good"), (row["status"], row["word"], row["dot"]))
        self.assertTrue(row["word_note"].startswith("2nd · "), row["word_note"])
        self.assertTrue(row["completed_why"].startswith("you approved at "), row["completed_why"])
        doc2 = tp.day_doc(gone, doc, now="2026-11-17T12:00")
        gone["my_reviews"]["acme/app#7"]["pr"] = "MERGED"
        row = tp.day_doc(gone, doc2, now="2026-11-17T15:00")["rows"]["review:acme/app#7"]
        self.assertEqual(("completed", "merged", "good"), (row["status"], row["word"], row["dot"]))
        self.assertEqual("merged", row["history"][-1]["text"])
        gone["my_reviews"]["acme/app#7"]["pr"] = "CLOSED"
        row = tp.day_doc(gone, doc2, now="2026-11-17T15:00")["rows"]["review:acme/app#7"]
        self.assertEqual(("closed", "good"), (row["word"], row["dot"]))

    def test_a_review_completed_while_github_could_not_say_is_done_once_it_can(self):
        doc = tp.day_doc(day(), None, now="2026-11-17T06:00")
        doc = tp.day_doc(dict(day(), review_requests=[]), doc, now="2026-11-17T08:00")
        self.assertEqual(("completed", "to review"), (doc["rows"]["review:acme/app#7"]["status"],
                                                      doc["rows"]["review:acme/app#7"]["word"]))
        later = dict(day(), review_requests=[], my_reviews={"acme/app#7": {"at": "2026-11-17T07:30:00Z", "state": "COMMENTED"}})
        row = tp.day_doc(later, doc, now="2026-11-17T09:00")["rows"]["review:acme/app#7"]
        self.assertEqual(("completed", "published", "idle", "2026-11-17T08:00"),
                         (row["status"], row["word"], row["dot"], row["completed_at"]))

    def test_reviews_and_work_put_the_users_turn_first_and_what_is_done_last(self):
        g = day()
        g["review_requests"].append(dict(g["review_requests"][0], number=8, title="Second"))
        doc = tp.day_doc(g, None, now="2026-11-17T06:00")
        g["review_requests"] = g["review_requests"][1:]
        doc = tp.day_doc(g, doc, now="2026-11-17T08:00")
        self.assertEqual(["review:acme/app#8", "review:acme/app#7"], doc["sections"][1]["keys"])
        g["review_requests"].insert(0, dict(g["review_requests"][0], number=9, title="Third"))
        doc = tp.day_doc(g, doc, now="2026-11-17T09:00")
        self.assertEqual(["review:acme/app#9", "review:acme/app#8", "review:acme/app#7"], doc["sections"][1]["keys"])

    def test_an_in_progress_task_is_never_completed_by_h0_and_shows_how_far_it_moved(self):
        def at(stage, group):
            g = day()
            g["projects"][0]["tasks"] = [task("3570", group, stage=stage, status="running" if group == "running" else "ready",
                                              next="plan")]
            return g
        tp.write(at("refine", "running"), self.dir, now="2026-11-17T06:00")
        tp.write(at("plan", "queued"), self.dir, now="2026-11-17T09:00")
        tp.write(at("plan-check", "running"), self.dir, now="2026-11-17T10:00")
        row = self.read()["rows"]["task:orbit:3570"]
        self.assertEqual(("open", "in-progress"), (row["status"], row["sig"]))
        self.assertTrue(row["progress"].startswith("moved today: refine → "), row["progress"])
        self.assertEqual(2, len(row["history"]))

    def test_a_run_without_github_draws_the_same_rows_from_what_the_last_full_run_read(self):
        g = day()
        g["projects"][0]["tasks"] = [task("3443", "pr-ready", stage="handover", status="waiting:user", issue=3443)]
        g["my_prs"].append(pr(9, "in review", branch="3443-copied-sync"))
        tp.write(g, self.dir, now="2026-11-17T06:00")
        local = dict(day(), github=False, local=True, review_requests=[], my_prs=[], problems=[])
        local["projects"][0]["due_notes"] = []
        local["projects"][0]["tasks"] = [task("3443", "pr-ready", stage="handover", status="waiting:user", issue=3443)]
        local["projects"][0]["reviews"] = {7: {"state": "running", "part": "facts", "at": "06:30", "dir": "/r/pr7"}}
        tp.write(local, self.dir, now="2026-11-17T09:00")
        doc = self.read()
        review = doc["rows"]["review:acme/app#7"]
        self.assertEqual(("reviewing", "open"), (review["word"], review["status"]))
        self.assertTrue(review["parts"][0]["text"].startswith("by bob"))
        self.assertEqual("open", doc["rows"]["pr:acme/app#5"]["status"])
        self.assertEqual("completed", doc["rows"]["note:orbit:W3"]["status"])
        self.assertEqual(["Today's plan", "Reviews", "My work"], [x["title"] for x in doc["sections"]][:3])
        self.assertEqual(("2026-11-17T06:00", ["x: no gh"]), (doc["github_updated"], doc["problems"]))

    def test_a_running_stage_whose_session_ended_reads_stopped_with_a_way_to_pick_it_up(self):
        g = day()
        g["projects"][0]["tasks"] = [task("fb1", "running", stage="snapshot", status="running", lock_stage="assess",
                                          stopped={"how": "gone", "at": "18:30"})]
        row = work(g, "task:orbit:fb1")
        self.assertEqual(("stopped", "bad", "you", "/h0-hub continue fb1", False),
                         (row["word_note"], row["dot"], row["turn"], row["cmd"], row["moving"]))
        self.assertIn("has ended (last change 18:30)", row["sub"])
        self.assertTrue(row["state"].startswith("In "), row["state"])
        self.assertNotIn("reading", row["state"].lower())

    def test_running_rows_say_quiet_finished_or_cut_from_what_the_files_show(self):
        g = day()
        g["projects"][0]["tasks"] = [
            task("a", "running", stage="none", status="running", lock_stage="plan", quiet={"at": "17:10", "mode": "interactive"}),
            task("b", "running", stage="none", status="running", lock_stage="proof", quiet={"at": "17:10", "mode": "auto"}),
            task("c", "running", stage="none", status="running", lock_stage="plan",
                 stopped={"how": "gone", "at": "17:10", "result": "done"}),
            task("d", "queued", stage="none", next="research", in_queue=True,
                 last={"stage": "research", "outcome": "stopped", "notes": "stopped by the queue: signal",
                       "end": "2026-11-17T07:00:02"})]
        a, b, c, d = (work(g, f"task:orbit:{x}") for x in "abcd")
        self.assertEqual(("quiet", "you", None), (a["word_note"], a["turn"], a["cmd"]))
        self.assertIn("may be waiting for you in its session", a["sub"])
        self.assertIn("may be stuck", b["sub"])
        self.assertIn("finished, but its session ended before recording it", c["sub"])
        self.assertIn("The queue was stopped during research at 07:00", d["sub"])

    def test_a_review_whose_session_died_reads_stopped_with_the_command_to_run_it_again(self):
        g = day()
        g["projects"][0]["reviews"] = {7: {"state": "stopped", "part": "facts", "at": "16:20", "dir": "/r/pr7"}}
        row = next(r for r in rows_of(g, "Reviews") if r["key"] == "review:acme/app#7")
        self.assertEqual(("stopped", "bad", "/h0-review 7"), (row["word"], row["dot"], row["cmd"]))

    def test_a_queued_task_waiting_for_its_start_says_so(self):
        g = day()
        g["projects"][0]["tasks"] = [task("fb1", "queued", stage="decide", status="waiting:user", next="fix",
                                          in_queue=True, queue_why="starts at 22:00")]
        row = work(g, "task:orbit:fb1")
        self.assertEqual(("queued", "h0"), (row["word"], row["turn"]))
        self.assertIn("starts at 22:00", row["sub"])

    def test_reply_drafts_offer_the_prompt_that_walks_and_posts_them(self):
        g = day()
        g["my_prs"] = []
        g["projects"][0]["tasks"] = [task("fb2", "replies", stage="replies", status="waiting:user", pr=9)]
        self.assertEqual("/h0-hub replies fb2", work(g, "task:orbit:fb2")["cmd"])

    def test_a_run_without_github_keeps_a_merged_pr_on_its_feedback_round(self):
        g = day()
        fb = task("3740-tab-fb1", "replies", stage="replies", status="waiting:user", pr=3769, change="3740-tab")
        g["projects"][0]["tasks"] = [dict(fb, pr_end={"state": "merged", "at": "2026-11-19"})]
        tp.write(g, self.dir, now="2026-11-17T06:00")
        local = dict(day(), github=False, local=True, review_requests=[], my_prs=[], problems=[])
        local["projects"][0]["tasks"] = [fb]
        tp.write(local, self.dir, now="2026-11-17T09:00")
        row = self.read()["rows"]["task:orbit:3740-tab-fb1"]
        self.assertEqual(("merged", "3740-tab merged"), (row["word"], row["cmd"]))

    def test_the_queue_column_shows_the_run_and_both_queues_as_they_stand_now(self):
        g = day()
        g["projects"][0]["queue"] = {
            "run": {"until": None, "limits": {"review": 2, "work": 1}},
            "review": [{"id": "review-8", "ref": "PR #8", "title": "Their fix", "pr": 8, "state": "running",
                        "stage": "review", "since": "2026-11-17T22:05:00"}],
            "work": [{"id": "3570-x", "ref": "#3570", "title": "Export", "state": "waiting", "next": "plan",
                      "why": "slot: work 1 at once, all running"},
                     {"id": "3601-y", "ref": "#3601", "state": "waiting", "next": "proof",
                      "why": "memory: 5 GB free, a dev stack needs 8 GB"},
                     {"id": "3646-z", "ref": "#3646", "title": "Previews", "state": "next", "next": "refine",
                      "again": "answer"},
                     {"id": "r1", "ref": "r1", "state": "next", "next": "plan-check"},
                     {"id": "r2", "ref": "r2", "state": "blocked", "why": "blocked:question"}]}
        tp.write(g, self.dir, now="2026-11-17T22:10")
        (col,) = self.read()["queue"]
        self.assertEqual({"going": True, "word": "running", "at_once": "2 reviews · 1 work at once"},
                         col["run"])
        reviews, work_ = col["groups"]
        self.assertEqual([(1, "PR #8", "Their fix", "run", "Reviewing since 22:05")],
                         [(r["n"], r["ref"], r["title"], r["tone"], r["line"]) for r in reviews["rows"]])
        self.assertEqual(["Waits for a free slot", "Waits for memory: 5 GB free, a dev stack needs 8 GB",
                          "Next: refine (what to build) · continues with your answer", "Next: plan check",
                          "Blocked: a question waits for your answer"], [r["line"] for r in work_["rows"]])
        self.assertEqual(["wait", "wait", "idle", "idle", "bad"], [r["tone"] for r in work_["rows"]])
        g["projects"][0]["queue"] = {"run": None, "review": [], "work": []}
        tp.write(g, self.dir, now="2026-11-17T22:20")
        (col,) = self.read()["queue"]
        self.assertEqual(({"going": False, "word": "idle", "at_once": "", "broken": False, "why": "", "start": ""}, [[], []]),
                         (col["run"], [x["rows"] for x in col["groups"]]))
        g["projects"][0].pop("queue")
        tp.write(g, self.dir, now="2026-11-17T22:30")
        self.assertEqual([], self.read()["queue"])
        with open(os.path.join(self.dir, "index.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn('<aside id="queue">', page)
        self.assertIn("nothing queued", page)

    def test_a_local_refresh_without_a_full_run_today_writes_nothing(self):
        tp.write(dict(day(), local=True), self.dir)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "2026-11-17.json")))
        with open(os.path.join(self.dir, "2026-11-17.json"), "w", encoding="utf-8") as f:
            json.dump({"date": "2026-11-17", "rows": {}, "sections": []}, f)
        tp.write(dict(day(), local=True), self.dir)
        self.assertEqual({"date": "2026-11-17", "rows": {}, "sections": []}, self.read())

    def test_a_task_at_handover_is_a_line_of_the_open_pr_of_its_issue_also_without_github(self):
        g = day()
        g["my_prs"].append(pr(9, "in review", branch="3443-copied-sync"))
        tp.write(g, self.dir, now="2026-11-17T06:00")
        local = dict(day(), github=False, local=True, review_requests=[], my_prs=[])
        local["projects"][0]["tasks"] = [task("3443", "pr-ready", stage="handover", status="waiting:user", issue=3443)]
        tp.write(local, self.dir, now="2026-11-17T09:00")
        doc = self.read()
        self.assertNotIn("task:orbit:3443", doc["rows"])
        self.assertEqual([("GitHub", "in review"), ("h0", "PR open")],
                         [(p["src"], p["word"]) for p in doc["rows"]["pr:acme/app#9"]["parts"]])

    def test_a_due_retro_is_a_housekeeping_row(self):
        g = day()
        g["projects"][0]["retro"] = "22 tasks finished and no retro yet"
        title, _, rows, _ = next(s for s in tp.sections(g) if s[0] == "orbit: retro")
        self.assertEqual(("house", "retro", "/h0-retro", "you"),
                         (tp.category(title), rows[0]["word"], rows[0]["cmd"], rows[0]["turn"]))
        self.assertIn("22 tasks finished", rows[0]["text"])

    def test_approvals_leads_and_reminders_keep_their_own_sections(self):
        g = day()
        g["projects"][0].update(
            approval_list=[{"id": "a1", "kind": "lesson", "title": "Check job limits", "why": "Two runs missed it.",
                            "also": 1}],
            lead_list=[{"id": "f1", "title": "Orphan files", "why": "Imports leave files.", "found_in": 3472,
                        "refs": [1105, 3472], "level": "high", "rating": {"effect": "storage fills up"}},
                       {"id": "f2", "title": "Redundant save", "why": "", "level": "stored", "rating": {}},
                       {"id": "f3", "title": "Odd toast", "why": "", "level": "unrated", "rating": None}],
            upcoming_notes=[{"id": "N9", "title": "Next week", "due": "2026-11-20"}])
        secs = {t: rows for t, _, rows, _ in tp.sections(g)}
        appr = secs["orbit: approvals (say OK or no in /h0-hub)"][0]
        self.assertEqual(("Two runs missed it. Proposed by 2 runs.", "you"), (appr["sub"], appr["turn"]))
        fu, stored, unrated, rate = secs["orbit: leads from runs: check, then ticket, task, bug or drop"]
        self.assertEqual(("#3472", "found in", "L-f1", ["mentions #1105"], "storage fills up"),
                         (fu["ref"], fu["state"], fu["word_sub"], [c for c, _ in fu["chips"]], fu["sub"]))
        self.assertEqual(("1 lead not rated yet", "/h0-hub rate leads"), (rate["text"], rate["cmd"]))
        self.assertEqual([(None, "Orphan files"), (True, "Redundant save"), (True, "Odd toast")],
                         [(r.get("later"), r["text"]) for r in (fu, stored, unrated)])
        self.assertEqual(("nit", "not rated"), (unrated["dot"], unrated["word"]))
        self.assertEqual(("coming", None), (secs["orbit: your reminders"][0]["word"], secs["orbit: your reminders"][0]["turn"]))
        self.assertEqual("planned", tp.category("orbit: your reminders"))

    def test_a_lead_shown_earlier_that_is_now_stored_folds_into_less_urgent_without_looking_handled(self):
        g = day()
        g["projects"][0]["lead_list"] = [{"id": "f2", "title": "Redundant save", "why": "", "level": "high",
                                          "rating": {"effect": "x"}}]
        first = tp.day_doc(g, None, now="2026-11-17T08:00")
        self.assertIn("lead:orbit:f2", first["rows"])
        g["projects"][0]["lead_list"] = [{"id": "f2", "title": "Redundant save", "why": "", "level": "stored",
                                          "rating": {"effect": "x"}}]
        doc = tp.day_doc(g, first, now="2026-11-17T09:00")
        self.assertEqual(("open", True), (doc["rows"]["lead:orbit:f2"]["status"], doc["rows"]["lead:orbit:f2"]["later"]))

    def test_leads_carry_a_severity_dot_and_come_worst_first(self):
        g = day()
        g["projects"][0]["lead_list"] = [
            {"id": "m1", "title": "Minor", "level": "stored", "rating": {"damage": "minor", "reach": "user"}},
            {"id": "j1", "title": "Major", "level": "high", "rating": {"damage": "major", "reach": "admin"}},
            {"id": "c1", "title": "Critical", "level": "high", "rating": {"damage": "critical", "reach": "user"}}]
        rows = {t: r for t, _, r, _ in tp.sections(g)}["orbit: leads from runs: check, then ticket, task, bug or drop"]
        self.assertEqual([("Critical", "crit", "critical", "user", None), ("Major", "major", "major", "admin", None),
                          ("Minor", "minor", "minor", "user", True)],
                         [(r["text"], r["dot"], r["word"], r["word_note"], r.get("later")) for r in rows])

    def test_a_section_whose_counts_change_stays_one_section(self):
        old = {"date": "2026-11-17", "rows": {"sec:b:nuxt": {"key": "sec:b:nuxt", "status": "open"}},
               "sections": [{"title": "b: security (18 alerts)", "tone": "idle", "folded": True,
                             "category": "house", "keys": ["sec:b:nuxt"]}]}
        g = day()
        doc = tp.day_doc(g, old, now="2026-11-17T09:00")
        sec_titles = [x["title"] for x in doc["sections"] if x["id"] == "b: security"]
        self.assertEqual(["b: security (18 alerts)"], sec_titles)
        old2 = dict(old, sections=old["sections"] + [{"title": "b: security (8 alerts)", "tone": "idle", "folded": True,
                                                      "category": "house", "keys": ["sec:b:x"]}])
        old2["rows"] = dict(old["rows"], **{"sec:b:x": {"key": "sec:b:x", "status": "open"}})
        doc = tp.day_doc(g, old2, now="2026-11-17T10:00")
        secs = [x for x in doc["sections"] if x["id"] == "b: security"]
        self.assertEqual(1, len(secs))
        self.assertCountEqual(["sec:b:nuxt", "sec:b:x"], secs[0]["keys"])

    def test_a_row_that_comes_back_is_open_again_and_a_new_day_starts_empty(self):
        g = day()
        tp.write(g, self.dir, now="2026-11-17T06:00")
        tp.write(dict(g, review_requests=[]), self.dir, now="2026-11-17T08:00")
        tp.write(g, self.dir, now="2026-11-17T09:00")
        self.assertEqual("open", self.read()["rows"]["review:acme/app#7"]["status"])
        tp.write(dict(day("2026-11-18"), review_requests=[]), self.dir, now="2026-11-18T06:00")
        self.assertNotIn("review:acme/app#7", self.read("2026-11-18")["rows"])
        with open(os.path.join(self.dir, "days.js"), encoding="utf-8") as f:
            self.assertIn('["2026-11-18", "2026-11-17"]', f.read())

    def test_a_note_closed_in_the_mailbox_says_what_really_happened(self):
        tp.write(day(), self.dir, now="2026-11-17T06:00")
        later = day()
        later["projects"][0]["due_notes"] = []
        later["projects"][0]["closed"] = {"note:orbit:W3": {"how": "dropped", "why": "moved to h0's mailbox",
                                                              "at": "2026-11-17T09:00"}}
        tp.write(later, self.dir, now="2026-11-17T09:05")
        row = self.read()["rows"]["note:orbit:W3"]
        self.assertEqual(("dropped", "moved to h0's mailbox"), (row["status"], row["completed_why"]))

    def test_a_task_dropped_after_it_left_as_completed_says_dropped(self):
        g = day()
        g["projects"][0]["tasks"] = [task("3570-x", "queued", stage="none", next="refine", issue=3570)]
        tp.write(g, self.dir, now="2026-11-17T06:00")
        g["projects"][0]["tasks"] = []
        tp.write(g, self.dir, now="2026-11-17T07:00")
        g["projects"][0]["closed"] = {"task:orbit:3570-x": {"how": "dropped", "why": "issue #3570 closed",
                                                              "at": "2026-11-17T08:00", "word": "dropped"}}
        tp.write(g, self.dir, now="2026-11-17T09:00")
        row = self.read()["rows"]["task:orbit:3570-x"]
        self.assertEqual(("dropped", "dropped", "issue #3570 closed", "Issue #3570 closed.", None),
                         (row["status"], row["word"], row["completed_why"], row["sub"], row["cmd"]))

    def test_merge_order_keeps_both_orders(self):
        self.assertEqual(["a", "b", "x", "c", "d"], tp.merge_order(["a", "b", "c", "d"], ["a", "x", "c"]))

    def test_without_github_there_is_no_reviews_block(self):
        g = dict(day(scope="all"), github=False, review_requests=[], my_prs=[])
        titles = [t for t, *_ in tp.sections(g)]
        self.assertEqual(["Today's plan", "My work"], titles[:2])
        self.assertEqual(tp.folder_for(g, "/x/_h0_context"), tp.PAGES)
        self.assertEqual(tp.folder_for(day(), "/x/_h0_context"), "/x/_h0_context/today")


if __name__ == "__main__":
    unittest.main()
