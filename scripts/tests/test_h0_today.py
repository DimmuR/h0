import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_finished as hf
import h0_mailbox as mb
import h0_qbacklog
import h0_tbase
import h0_tlife
import h0_today as td

FAKE_GH = r'''#!/usr/bin/env python3
import json, sys
a = sys.argv[1:]
if a[:2] == ["search", "prs"] and "--review-requested=@me" in a:
    print(json.dumps([{"number": 7, "title": "Fix it", "repository": {"nameWithOwner": "acme/app"}, "createdAt": "2026-11-10T10:00:00Z",
                       "url": "u", "author": {"login": "bob"}, "isDraft": False},
                      {"number": 9, "title": "Other", "repository": {"nameWithOwner": "x/y"}, "createdAt": "2026-11-12T10:00:00Z",
                       "url": "u", "author": {"login": "eve"}, "isDraft": False},
                      {"number": 11, "title": "Not ready", "repository": {"nameWithOwner": "acme/app"}, "createdAt": "2026-11-11T10:00:00Z",
                       "url": "u", "author": {"login": "bob"}, "isDraft": True}]))
elif a[:2] == ["search", "prs"] and "--state=closed" in a:
    print(json.dumps([{"number": 3, "repository": {"nameWithOwner": "acme/app"}, "state": "merged"},
                      {"number": 4, "repository": {"nameWithOwner": "acme/app"}, "state": "closed"}]))
elif a[:2] == ["search", "prs"]:
    print(json.dumps([{"number": 5, "title": "Mine", "repository": {"nameWithOwner": "acme/app"}, "url": "u", "isDraft": False,
                       "updatedAt": "2026-11-16T09:00:00Z", "createdAt": "2026-11-12T09:00:00Z"},
                      {"number": 1, "title": "Fork", "repository": {"nameWithOwner": "me/fork"}, "url": "u", "isDraft": False,
                       "updatedAt": "2026-11-16T09:00:00Z"}]))
elif a[:2] == ["pr", "view"]:
    print(json.dumps({"reviewDecision": "CHANGES_REQUESTED", "mergeable": "CONFLICTING",
                      "statusCheckRollup": [{"name": "lint", "conclusion": "FAILURE", "status": "COMPLETED"}],
                      "comments": [{"createdAt": "2026-11-16T08:00:00Z"}], "updatedAt": "2026-11-16T09:00:00Z",
                      "reviewRequests": [{"login": "kim"}]}))
elif a[:2] == ["api", "user"]:
    print(json.dumps({"login": "Me"}))
elif a[:2] == ["api", "graphql"]:
    print(json.dumps({"data": {"search": {"nodes": [{"number": 7, "repository": {"nameWithOwner": "acme/app"},
                                                     "reviews": {"nodes": [{"submittedAt": "2026-11-15T07:16:05Z",
                                                                            "state": "APPROVED"}]}}, {}]}}}))
elif a[0] == "api" and a[1].startswith("repos/acme/app/issues/7/timeline"):
    print(json.dumps([{"event": "review_requested", "created_at": "2026-11-14T09:00:00Z", "requested_team": {"slug": "devs"}},
                      {"event": "committed", "sha": "a"},
                      {"event": "reviewed", "user": {"login": "eve"}, "state": "approved", "submitted_at": "2026-11-15T07:00:00Z"},
                      {"event": "reviewed", "user": {"login": "me"}, "state": "changes_requested",
                       "submitted_at": "2026-11-15T07:16:05Z"},
                      {"event": "committed", "sha": "b"}, {"event": "head_ref_force_pushed"},
                      {"event": "review_requested", "created_at": "2026-11-15T09:19:29Z", "requested_reviewer": {"login": "Me"}},
                      {"event": "committed", "sha": "c"},
                      {"event": "review_requested", "created_at": "2026-11-15T09:30:00Z", "requested_reviewer": {"login": "zed"}}]))
elif a[0] == "api" and a[1].startswith("repos/acme/app/issues/5/timeline"):
    print(json.dumps([{"event": "review_requested", "created_at": "2026-11-13T09:00:00Z", "requested_reviewer": {"login": "kim"}},
                      {"event": "reviewed", "user": {"login": "kim"}, "state": "changes_requested",
                       "submitted_at": "2026-11-14T09:00:00Z"},
                      {"event": "committed", "sha": "a"},
                      {"event": "review_requested", "created_at": "2026-11-15T10:00:00Z", "requested_reviewer": {"login": "kim"}}]))
elif a[0] == "api":
    print(json.dumps([{"created_at": "2026-11-15T08:00:00Z"}]))
else:
    sys.exit(1)
'''


class Asks(unittest.TestCase):
    QODO = [{"name": "Qodo", "logins": {"qodo-free-for-open-source-projects"}, "counts_when": r"\([1-9]\d*\)</code>"}]

    def ev(self, event, who, at, body="x", kind="User", **kw):
        return {"event": event, "user": {"login": who, "type": kind}, "created_at": at, "body": body, **kw}

    def test_others_comments_since_the_users_last_word_or_push_need_addressing(self):
        push = {"event": "committed", "committer": {"date": "2026-12-10T08:00:00Z"}}
        rev = self.ev("commented", "rev", "2026-12-10T09:00:00Z")
        self.assertEqual(["rev"], [a["who"] for a in td.asks_of([push, rev], [], "me")])
        mine = self.ev("commented", "Me", "2026-12-10T10:00:00Z")
        self.assertEqual([], td.asks_of([push, rev, mine], [], "me"))
        inline = {"user": {"login": "rev", "type": "User"}, "created_at": "2026-12-10T11:00:00Z", "body": "nit"}
        self.assertEqual(["rev"], [a["who"] for a in td.asks_of([push, rev, mine], [inline], "me")])

    def test_a_bare_approval_is_no_ask_whatever_the_state_one_that_says_something_is(self):
        bare = dict(self.ev("reviewed", "rev", None, body=""), submitted_at="2026-12-10T09:00:00Z", state="approved")
        self.assertEqual([], td.asks_of([bare], [], "me"))
        said = dict(bare, body="approved, one nit")
        self.assertEqual(1, len(td.asks_of([said], [], "me")))

    def test_an_approval_a_finished_round_found_nothing_to_answer_in_asks_nothing_more(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = os.path.join(tmp, "_h0_context")
            os.makedirs(ctx)
            h0_tlife.create(ctx, "3320-share", "change", pr=77)
            d = h0_tlife.create(ctx, "3320-share-fb1", "feedback", change="3320-share", pr=77)
            for stage, name, text in (("snapshot", "snapshot/threads.md", "## Resolved\n"),
                                      ("decide", "decisions.md", "NOTHING TO ANSWER: the approval asks nothing\n")):
                h0_tlife.start(ctx, d, stage, "auto", run=f"run-{stage}")
                os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
                for path, body in ((name, text), (f"runs/run-{stage}/result.json", '{"outcome": "done"}')):
                    with open(os.path.join(d, path), "w", encoding="utf-8") as f:
                        f.write(body)
                h0_tlife.end(ctx, d, stage)
            old = {"who": "rev", "bot": False, "at": "2020-01-01T00:00:00Z"}
            new = dict(old, at="2999-01-01T00:00:00Z")
            prs = [{"repo": "acme/app", "number": 77, "asks": [old]}, {"repo": "acme/app", "number": 78, "asks": [old]}]
            td.unread_asks(prs, [{"repo": "acme/app", "ctx": ctx}])
            self.assertEqual([[], [old]], [p["asks"] for p in prs])
            prs[0]["asks"] = [old, new]
            td.unread_asks(prs, [{"repo": "acme/app", "ctx": ctx}])
            self.assertEqual([new], prs[0]["asks"])

    def test_a_trusted_bot_asks_only_with_a_matching_comment_and_a_push_answers_it(self):
        found = self.ev("commented", "qodo-free-for-open-source-projects[bot]", "2026-12-10T09:00:00Z",
                        "<h3>Code Review by Qodo</h3><code>🟠 Medium (2)</code>", "Bot")
        clean = dict(found, body="<h3>Code Review by Qodo</h3><code>🐞 Bugs (0)</code>")
        other = self.ev("commented", "coderabbitai[bot]", "2026-12-10T09:00:00Z", "<code>(4)</code>", "Bot")
        self.assertEqual([("Qodo", True)], [(a["who"], a["bot"]) for a in td.asks_of([found, clean, other], [], "me", self.QODO)])
        push = {"event": "committed", "committer": {"date": "2026-12-10T10:00:00Z"}}
        self.assertEqual([], td.asks_of([found, push], [], "me", self.QODO))


class Today(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "ws")
        self.state = os.path.join(self.tmp.name, "state.json")
        for name, tracker in (("app", "kind: github\n  repo: acme/app"), ("solo", "kind: none\n  repo: \"\"")):
            ctx = os.path.join(self.root, name, "_h0_context")
            os.makedirs(os.path.join(ctx, "project"))
            with open(os.path.join(ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
                f.write(f"# p\n\n```yaml\ntracker:\n  {tracker}\n```\n")
        self.app = os.path.join(self.root, "app", "_h0_context")
        gh = os.path.join(self.tmp.name, "gh")
        with open(gh, "w", encoding="utf-8") as f:
            f.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        for p in (mock.patch.dict(os.environ, {"H0_GH": gh}), mock.patch.object(td, "STATE", self.state)):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, **kw):
        return {"roots": [self.root], **kw}

    def test_brief_hands_over_todays_day_files_with_the_open_count(self):
        os.makedirs(os.path.join(self.app, "today"))
        doc = {"updated": "2026-11-18T10:00", "sections": [{"title": "Needs you now", "category": "now", "keys": ["a", "b"]}],
               "rows": {"a": {"word": "answer", "text": "Q", "dot": "bad", "status": "open", "sig": "answer"},
                        "b": {"word": "post", "text": "R", "status": "completed"}}}
        with open(os.path.join(self.app, "today", "2026-11-18.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        b = td.brief(self.cfg(), today="2026-11-18")
        self.assertEqual(["app"], [p["name"] for p in b["projects"]])
        p = b["projects"][0]
        self.assertEqual((["a", "b"], 1), (p["sections"][0]["keys"], p["open"]))
        self.assertEqual("answer", p["rows"]["a"]["word"])

    def test_brief_with_ctx_gives_that_project_also_outside_the_roots_with_its_ctx(self):
        away = os.path.join(self.tmp.name, "elsewhere", "garden", "_h0_context")
        os.makedirs(os.path.join(away, "project"))
        os.makedirs(os.path.join(away, "today"))
        with open(os.path.join(away, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write("# p\n\n```yaml\ntracker:\n  kind: none\n```\n")
        with open(os.path.join(away, "today", "2026-11-18.json"), "w", encoding="utf-8") as f:
            json.dump({"sections": [], "rows": {}}, f)
        b = td.brief(self.cfg(), today="2026-11-18", only=os.path.realpath(away))
        self.assertEqual([("garden", os.path.realpath(away))], [(p["name"], p["ctx"]) for p in b["projects"]])
        self.assertEqual([], td.brief(self.cfg(), today="2026-11-18")["projects"])

    def test_a_blocked_task_row_carries_its_questions_with_options(self):
        d = h0_tlife.create(self.app, "3570-fix", "change", work="3570-fix")
        with h0_tbase.editing(d) as t:
            t["status"] = "blocked:question"
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write("## Q-1 Which one?\n\nblocks: yes\nrecommended: B\n\n- **A**: this\n- **B** (recommended): that\nAnswer:\n")
        g = td.gather(self.cfg(), today="2026-11-16", mark=False, local=True)
        task = next(t for p in g["projects"] if p["name"] == "app" for t in p["tasks"] if t["id"] == "3570-fix")
        self.assertEqual([("Q-1", ["A", "B"], "B")],
                         [(q["id"], [o["letter"] for o in q["options"]], q["recommended"]) for q in task["question_list"]])

    def test_a_change_task_with_no_lane_or_an_old_one_goes_on_to_the_lean_ladder(self):
        for task_id, lane in (("3571-none", None), ("3572-fast", "fast")):
            d = h0_tlife.create(self.app, task_id, "change", work=task_id)
            with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
                f.write("## Progress\n\n" + "".join(f"### Phase {n}\n\n- [ ] step\n\n" for n in (1, 2)))
            with h0_tbase.editing(d) as t:
                t.update(lane=lane, stage="implement:p1", status="ready")
        g = td.gather(self.cfg(), today="2026-11-16", mark=False, local=True)
        rows = {t["id"]: t["next"] for p in g["projects"] if p["name"] == "app" for t in p["tasks"]}
        self.assertEqual({"3571-none": "self-check:r1", "3572-fast": "self-check:r1"},
                         {k: rows[k] for k in ("3571-none", "3572-fast")})

    def test_a_pr_of_the_user_stands_where_its_reviews_and_requests_put_it(self):
        def rev(who, state, at, kind="User"):
            return {"event": "reviewed", "user": {"login": who, "type": kind}, "state": state, "submitted_at": at}

        def ask(who, at):
            return {"event": "review_requested", "created_at": at, "requested_reviewer": {"login": who}}
        ev = [ask("kim", "2026-11-13T09:00:00Z"), rev("qodo[bot]", "commented", "2026-11-13T09:05:00Z", "Bot"),
              rev("me", "commented", "2026-11-13T09:06:00Z")]
        flow = td.author_flow(ev, "Me", "REVIEW_REQUIRED", ["kim"], created="2026-11-12T09:00:00Z")
        self.assertEqual(("in review", 1, "2026-11-13T09:00:00Z", ["kim"]),
                         (flow["state"], flow["round"], flow["since"], flow["who"]))
        self.assertEqual("draft", td.author_flow(ev, "me", draft=True, created="2026-11-12T09:00:00Z")["state"])
        ev += [rev("kim", "commented", "2026-11-14T09:00:00Z"), {"event": "committed"}, {"event": "head_ref_force_pushed"}]
        flow = td.author_flow(ev, "me", "REVIEW_REQUIRED", [])
        self.assertEqual(("changes", 1, "2026-11-14T09:00:00Z", ["kim"], 2),
                         (flow["state"], flow["round"], flow["since"], flow["who"], flow["pushed"]))
        ev += [ask("kim", "2026-11-15T09:00:00Z"), ask("eve", "2026-11-15T09:00:01Z")]
        flow = td.author_flow(ev, "me", "CHANGES_REQUESTED", ["kim", "eve"])
        self.assertEqual(("in review", 2, "2026-11-15T09:00:01Z", 0), (flow["state"], flow["round"], flow["since"], flow["pushed"]))
        ev += [rev("kim", "approved", "2026-11-16T09:00:00Z")]
        self.assertEqual("in review", td.author_flow(ev, "me", "REVIEW_REQUIRED", ["eve"])["state"])
        self.assertEqual(("approved", ["kim"]), tuple(td.author_flow(ev, "me", "APPROVED", ["eve"])[k] for k in ("state", "who")))
        ev += [rev("eve", "changes_requested", "2026-11-16T10:00:00Z")]
        self.assertEqual(("changes", ["eve"]), tuple(td.author_flow(ev, "me", "CHANGES_REQUESTED", [])[k] for k in ("state", "who")))
        ev += [{"event": "review_requested", "created_at": "2026-11-17T09:00:00Z", "requested_team": {"slug": "devs"}}]
        flow = td.author_flow(ev, "me", "CHANGES_REQUESTED", ["devs"])
        self.assertEqual(("in review", 3, ["devs"]), (flow["state"], flow["round"], flow["who"]))

    def test_a_finished_round_review_is_done_even_after_its_cleanup(self):
        d = os.path.join(self.app, "reviews", "pr7")
        os.makedirs(os.path.join(d, "r2", "proof"))
        for path, text, age in (("report.md", "# Review of PR #7: request changes\n", 4 * 3600),
                                ("r2/proof/shot.png", "x", 20 * 60),
                                ("r2/report.md", "# Review of PR #7 (round 2): approve — fixed\n", 20 * 60),
                                ("r2/created.txt", "# done worktree /w\n", 60)):
            with open(os.path.join(d, path), "w", encoding="utf-8") as f:
                f.write(text)
            t = 1_000_000 - age
            os.utime(os.path.join(d, path), (t, t))
        st = td.review_states(self.app, now=1_000_000)[7]
        self.assertEqual(("done", "approve"), (st["state"], st["verdict"]))
        self.assertTrue(st["report"].endswith("r2/report.md"))

    def test_a_queued_review_task_shows_until_it_runs(self):
        d = h0_tlife.create(self.app, "review-8", "review", pr=8)
        self.assertEqual("queued", td.review_states(self.app, now=1_000_000)[8]["state"])
        with h0_tbase.editing(d) as t:
            t["status"] = "ready"
        self.assertEqual("queued", td.review_states(self.app, now=1_000_000)[8]["state"])
        with h0_tbase.editing(d) as t:
            t["status"] = "waiting:user"
        self.assertNotIn(8, td.review_states(self.app, now=1_000_000))

    def test_a_review_task_the_queue_started_is_running_before_its_folder_moves(self):
        d = h0_tlife.create(self.app, "review-9", "review", pr=9)
        with h0_tbase.editing(d) as t:
            t["status"] = "running"
            t["lock"] = {"run": "r", "pid": os.getpid(), "since": "2026-12-01T23:21:52"}
        st = td.review_states(self.app, now=1_000_000)[9]
        self.assertEqual(("running", "starting", "23:21"), (st["state"], st["part"], st["at"]))
        # its lock's process gone: not running (the queue unblocks it)
        with h0_tbase.editing(d) as t:
            t["lock"]["pid"] = 2 ** 22 + 7
        self.assertNotIn(9, td.review_states(self.app, now=1_000_000))

    def test_the_queue_column_lists_reviews_and_work_in_start_order(self):
        app = next(p for p in td.gather(self.cfg(), today="2026-11-16", mark=False, local=True)["projects"]
                   if p["name"] == "app")
        self.assertIsNone(app["queue"])
        h0_qbacklog.add(self.app, None, review=8, title="Their fix")
        for tid in ("r1", "r2"):
            h0_tlife.create(self.app, tid, "research", title=f"Research {tid}")
            h0_qbacklog.add(self.app, tid)
        h0_tlife.start(self.app, h0_tbase.task_dir(self.app, "r1"), "research", mode="auto", run="x", pid=os.getpid())
        import h0_qview
        with mock.patch.object(h0_qview, "memory_short", return_value=None):
            g = td.gather(self.cfg(), today="2026-11-16", mark=False, local=True)
        q = next(p for p in g["projects"] if p["name"] == "app")["queue"]
        self.assertIsNone(q["run"])
        self.assertEqual([("review-8", "next", 8)], [(r["id"], r["state"], r["pr"]) for r in q["review"]])
        self.assertEqual([("r1", "running", "research"), ("r2", "next", None)],
                         [(r["id"], r["state"], r["stage"] if r["state"] == "running" else r["since"]) for r in q["work"]])
        self.assertNotIn("finished", q)
        self.assertEqual(("PR #8", None), (q["review"][0]["ref"], q["review"][0]["title"]))

    def test_gathers_reviews_own_prs_tasks_and_due_notes(self):
        d = h0_tlife.create(self.app, "3570-fix", "change", work="3570-fix")
        with h0_tbase.editing(d) as t:
            t["status"] = "blocked:question"
        mb.add(self.app, "Answer Kim", due="2026-11-16")
        mb.add(self.app, "Later thing")
        mb.add(self.app, "Next week", due="2026-11-20")
        g = td.gather(self.cfg(priorities="Reviews for others first"), today="2026-11-16")
        self.assertEqual("Reviews for others first", g["priorities"])
        self.assertEqual([7, 9], [r["number"] for r in g["review_requests"]])  # draft #11 left out
        self.assertEqual([True, False], [r["watched"] for r in g["review_requests"]])
        again, first = g["review_requests"]
        self.assertEqual((2, "2026-11-15T07:16:05Z", "2026-11-15T09:19:29Z", 2, True),
                         (again["round"], again["reviewed_at"], again["asked_at"], again["new_commits"],
                          again["force_pushed"]))
        self.assertEqual((1, None, 0), (first["round"], first["reviewed_at"], first["new_commits"]))
        self.assertEqual({"acme/app#7": {"at": "2026-11-15T07:16:05Z", "state": "APPROVED", "pr": ""}}, g["my_reviews"])
        self.assertEqual({"acme/app#3": "merged", "acme/app#4": "closed"}, g["my_closed"])
        self.assertIn("(asked again: review round 2)", td.text(g))
        mine = g["my_prs"]
        self.assertEqual([5], [p["number"] for p in mine])
        self.assertEqual((["lint"], "CONFLICTING", 2, True), (mine[0]["ci_failed"], mine[0]["mergeable"],
                                                             mine[0]["new_comments"], mine[0]["first_look"]))
        self.assertEqual(("in review", 2, "2026-11-15T10:00:00Z", ["kim"]),
                         (mine[0]["state"], mine[0]["round"], mine[0]["since"], mine[0]["who"]))
        self.assertIn("in review (round 2)", td.text(g))
        app = next(p for p in g["projects"] if p["name"] == "app")
        self.assertEqual(["Answer Kim"], [n["title"] for n in app["due_notes"]])
        self.assertEqual(1, app["undated_notes"])
        self.assertEqual(["3570-fix"], [t["id"] for t in app["blocked"]])
        self.assertIn("could not check", td.text(dict(g, problems=["x"])))

    def test_reminders_are_listed_and_run_findings_only_counted(self):
        mb.add(self.app, "Answer Kim", due="2026-11-16")
        mb.add(self.app, "Pricing analysis", due="2026-11-19")
        mb.add(self.app, "Far away", due="2026-12-30")
        outbox = os.path.join(self.app, "work", "x", "runs", "r1", "outbox")
        os.makedirs(outbox)
        with open(os.path.join(outbox, "notes.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "backlog", "title": "Orphan files after a failed import"}) + "\n")
            f.write(json.dumps({"kind": "note", "title": "h0-checks run id breaks names", "due": "2026-11-15"}) + "\n")
        mb.deliver(self.app, outbox, task="x", run="r1")
        g = td.gather(self.cfg(), today="2026-11-16", mark=False, only=self.app)
        app = g["projects"][0]
        self.assertEqual(["Answer Kim"], [n["title"] for n in app["due_notes"]])
        self.assertEqual((1, 1), (app["leads"], app["h0_fixes"]))
        out = td.text(g)
        self.assertIn("your reminders:\n    due 2026-11-16: Answer Kim", out)
        self.assertIn("leads from runs: 0 high to check (ticket, task, bug or drop), 1 not rated yet: '/h0-hub rate leads'", out)
        self.assertIn("h0 fixes: 1 waiting", out)
        self.assertIn("    coming 2026-11-19: Pricing analysis", out)
        self.assertNotIn("Far away", out)

    def test_a_task_whose_issue_has_an_open_pr_of_yours_is_no_longer_ready_for_one(self):
        g = {"my_prs": [{"repo": "acme/app", "number": 9, "url": "https://gh/9", "branch": "3444-local-sync"},
                        {"repo": "acme/app", "number": 8, "url": "https://gh/8", "branch": "16443-other"}],
             "projects": [{"repo": "acme/app", "tasks": [
                 {"id": "3444-x", "group": "pr-ready", "issue": 3444},
                 {"id": "3443-x", "group": "pr-ready", "issue": 3443}]}]}
        td.link_open_prs(g)
        a, b = g["projects"][0]["tasks"]
        self.assertEqual(("pr-open", 9), (a["group"], a["pr"]))
        self.assertEqual("pr-ready", b["group"])

    def test_cleanup_lists_only_worktrees_whose_work_is_finished(self):
        main = os.path.dirname(self.app)
        run = lambda *a: subprocess.run(["git", "-C", main, *a], check=True, capture_output=True)  # noqa: E731
        run("init", "-q")
        run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
        for b in ("merged-fix", "open-fix"):
            run("worktree", "add", "-q", "-b", b, os.path.join(self.tmp.name, b))
        prs = [{"number": 9, "state": "MERGED", "mergedAt": "2026-11-15T10:00:00Z", "url": "u9", "headRefName": "merged-fix"},
               {"number": 8, "state": "OPEN", "url": "u8", "headRefName": "open-fix"}]
        with mock.patch.object(hf, "gh", return_value=(prs, None)):
            got = td.cleanup(self.app, "acme/app", [])
        self.assertEqual([("merged-fix", "its PR #9 merged 2026-11-15")], [(c["name"], c["why"]) for c in got])
        self.assertIn("git worktree remove", got[0]["how"])

    def test_cleanup_rows_of_a_reviews_rounds_are_one_each_though_they_share_a_worktree(self):
        wt = os.path.join(self.tmp.name, "review-3921-dis")
        os.makedirs(wt)
        for sub in ("pr3921", os.path.join("pr3921", "r2")):
            d = os.path.join(self.app, "reviews", sub)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
                f.write(f"main: x\nworktree\t{wt}\n")
        prs = [{"number": 3921, "state": "MERGED", "mergedAt": "2026-12-01T07:00:00Z", "headRefName": "d", "url": "u"}]
        with mock.patch.object(hf, "gh", return_value=(prs, None)):
            got = td.cleanup(self.app, "acme/app", [])
        self.assertEqual([("pr3921", "PR #3921 review"), ("pr3921/r2", "PR #3921 review, round 2")],
                         sorted((c["name"], c["title"]) for c in got))

    def test_a_review_still_running_is_not_finished_with_its_rounds(self):
        wt = os.path.join(self.tmp.name, "review-9-dis")
        os.makedirs(wt)
        top = os.path.join(self.app, "reviews", "pr9")
        for d in (top, os.path.join(top, "r2")):
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
                f.write(f"main: x\nworktree\t{wt}\n")
        state = os.path.join(top, "r2", "run-state.json")
        prs = [{"number": 9, "state": "OPEN", "reviewDecision": "APPROVED", "headRefName": "d", "url": "u9"}]
        for st, names in (({"pid": os.getpid(), "started": "2026-12-02T08:00:00"}, set()),
                          ({"pid": os.getpid(), "started": "2026-12-02T08:00:00", "ended": "2026-12-02T08:30:00"},
                           {"pr9", "pr9/r2"})):
            with open(state, "w", encoding="utf-8") as f:
                json.dump(st, f)
            with mock.patch.object(hf, "gh", return_value=(prs, None)):
                self.assertEqual(names, {i["name"] for i in hf.finished(self.app, "acme/app", [])})

    def test_a_task_whose_pr_merged_is_finished_even_before_it_is_marked_done(self):
        w = lambda *p: os.makedirs(os.path.join(self.tmp.name, "w", *p), exist_ok=True) or os.path.join(  # noqa: E731
            self.tmp.name, "w", *p)

        def task(tid, **kw):
            d = h0_tlife.create(self.app, tid, kw.pop("kind", "change"), work="w")
            with h0_tbase.editing(d) as t:
                t.update(kw)
            with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
                f.write(f"main: {os.path.dirname(self.app)}\nproduct\th0/{tid}\nworktree\t{w(tid)}\ndb\tdb_{tid}\n")
            return d
        merged = task("flags", pr=5, status="waiting:maintainer")
        task("open-one", pr=6, status="waiting:maintainer")
        task("closed-one", pr=7, status="waiting:maintainer")
        task("old", status="done")
        os.makedirs(os.path.join(merged, "runs", "r1"))
        with open(os.path.join(merged, "runs", "r1", "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: x\n# done 2026-11-01T00:00:00 db\tgone\ndir\t{w('r1-tmp')}\nuser\tdui@example.test\n"
                    f"worktree\t{self.tmp.name}/gone\nstack stub\tpid 1\n")
        rev = os.path.join(self.app, "reviews", "pr9", "r2")
        os.makedirs(rev)
        with open(os.path.join(rev, "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: x\nworktree\t{w('review-pr9')}\n")
        prs = [{"number": 5, "state": "MERGED", "mergedAt": "2026-11-19T07:00:00Z", "headRefName": "a", "url": "u5"},
               {"number": 6, "state": "OPEN", "headRefName": "b", "url": "u6"},
               {"number": 7, "state": "CLOSED", "closedAt": "2026-11-18T07:00:00Z", "headRefName": "c", "url": "u7"},
               {"number": 9, "state": "OPEN", "reviewDecision": "APPROVED", "headRefName": "d", "url": "u9"}]
        with mock.patch.object(hf, "gh", return_value=(prs, None)):
            got = {i["name"]: i for i in hf.finished(self.app, "acme/app", [])}
        self.assertEqual({"flags", "closed-one", "old", "flags run r1", "pr9/r2"}, set(got))
        self.assertEqual(["h0-task.py gh flags merged --pr 5", "h0-resources.py release flags"], got["flags"]["steps"])
        self.assertEqual(("its PR #5 merged 2026-11-19", "db_flags", w("flags"), False),
                         (got["flags"]["why"], got["flags"]["db"], got["flags"]["worktree"], got["flags"]["ask"]))
        self.assertEqual((["h0-resources.py release closed-one --force"], True),
                         (got["closed-one"]["steps"], got["closed-one"]["ask"]))
        self.assertEqual(["h0-resources.py release old"], got["old"]["steps"])
        self.assertEqual((1, 1), (got["flags run r1"]["open"], got["flags run r1"]["other"]))
        self.assertEqual("reviewed PR #9 is approved", got["pr9/r2"]["why"])

    def test_a_task_with_no_pr_whose_issue_closed_is_finished_and_dropped_first(self):
        d = h0_tlife.create(self.app, "3570-x", "change", work="w")
        with h0_tbase.editing(d) as t:
            t.update(issue=3570)
        with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
            os.makedirs(os.path.join(self.tmp.name, "w", "3570-x"))
            f.write(f"main: x\nworktree\t{self.tmp.name}/w/3570-x\n")
        h0_tlife.create(self.app, "3571-y", "change", work="w2")

        def fake(*a):
            if a[:2] == ("api", "graphql"):
                self.assertIn("i3570: issueOrPullRequest(number: 3570)", a[-1])
                return {"data": {"repository": {"i3570": {"state": "CLOSED", "closedAt": "2026-11-16T07:12:21Z",
                                                          "stateReason": "COMPLETED"},
                                                "i9": {"state": "MERGED", "closedAt": "2026-11-19T10:00:00Z"}}}}, None
            return [], None
        with mock.patch.object(hf, "gh", side_effect=fake):
            got = {i["name"]: i for i in hf.finished(self.app, "acme/app", [])}
            tasks = [{"id": "3570-x", "issue": 3570}, {"id": "3571-y", "issue": 3571, "pr": 9}]
            td.closed_issues("acme/app", tasks, [])
        self.assertEqual(("its issue #3570 was closed 2026-11-16", True), (got["3570-x"]["why"], got["3570-x"]["ask"]))
        self.assertEqual(['h0-task.py drop 3570-x --why "issue #3570 closed on GitHub"', "h0-resources.py release 3570-x"],
                         got["3570-x"]["steps"])
        self.assertEqual(({"at": "2026-11-16", "reason": "completed"}, None),
                         (tasks[0].get("issue_closed"), tasks[1].get("issue_closed")))
        self.assertEqual((None, {"state": "merged", "at": "2026-11-19"}), (tasks[0].get("pr_end"), tasks[1].get("pr_end")))

    def test_notes_and_things_already_gone_hold_nothing_and_the_page_rechecks_on_disk(self):
        d = h0_tlife.create(self.app, "old", "change", work="w")
        with h0_tbase.editing(d) as t:
            t["status"] = "done"
        wt = os.path.join(self.tmp.name, "wt-old")
        os.makedirs(wt)
        with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: x\nworktree\t{wt}\nuser\tdui@example.test\nstack review-old-ui\treview-old-ui\n"
                    f"stack\tnot-running\ndata\tseeded in db_old\n")
        with mock.patch.object(hf, "gh", return_value=([], None)):
            rows = td.cleanup(self.app, "acme/app", [])
        self.assertEqual([("old", "a worktree")], [(r["name"], r["holds"]) for r in rows])
        self.assertEqual(rows, td.recheck_cleanup(rows))
        os.rmdir(wt)
        self.assertEqual([], td.recheck_cleanup(rows))
        self.assertEqual([{"name": "x", "holds": "1 other leftover"}], td.recheck_cleanup([{"name": "x", "holds": "1 other leftover"}]))

    def test_a_ready_review_says_whether_it_recommends_approving(self):
        self.assertEqual("approve", td.lean("# Review of PR #5 (x): approve, one nit\n"))
        self.assertEqual("changes", td.lean("# h0 review — PR #5\n\n**Verdict: request changes.** A blocker.\n"))
        self.assertIsNone(td.lean("# Review of PR #5\n\nSee approvals.spec.js for the approve path.\n"))
        self.assertEqual("approve", td.lean("# Review of PR #5\n\nHead x\n\n## Verdict\n**Approve**\n- holds\n"))

    def test_a_work_folder_whose_tasks_were_all_dropped_is_offered_for_removal(self):
        h0_tlife.drop(h0_tlife.create(self.app, "3570-x", "change", work="w1", issue=3570), "issue closed")
        h0_tlife.create(self.app, "3571-y", "change", work="w2")
        both = h0_tlife.create(self.app, "3572-z", "change", work="w3")
        h0_tlife.drop(both, "not wanted")
        h0_tlife.create(self.app, "3573-q", "change", work="w3")
        with mock.patch.object(hf, "gh", return_value=([], None)):
            got = [i for i in hf.finished(self.app, "acme/app", []) if i["kind"] == "folder"]
            rows = td.cleanup(self.app, "acme/app", [])
        w1 = os.path.join(self.app, "work", "w1")
        self.assertEqual([("w1", [f"h0-cleanup.sh --folder {w1}"], True)], [(i["name"], i["steps"], i["ask"]) for i in got])
        self.assertEqual(("/h0-cleanup 3570-x", f"its task folder ({w1})"), (rows[0]["how"], rows[0]["holds"]))

    def test_tasks_dropped_or_done_today_say_so_for_the_day_page(self):
        for tid in ("dropped-one", "done-one", "merged-one", "open-one"):
            h0_tlife.create(self.app, tid, "change", work=tid)
        h0_tlife.drop(h0_tbase.task_dir(self.app, "dropped-one"), "issue closed")
        with h0_tbase.editing(h0_tbase.task_dir(self.app, "done-one")) as t:
            t["status"] = "done"
            t["history"].append({"stage": "none", "end": h0_tbase.now(), "outcome": "done"})
        h0_tlife.gh_stage(h0_tbase.task_dir(self.app, "merged-one"), "merged", pr=12)
        today = h0_tbase.now()[:10]
        got = {k: (v["how"], v["why"], v["word"]) for k, v in td.closed_today(self.app, "app", today).items()}
        self.assertEqual({"task:app:dropped-one": ("dropped", "issue closed", "dropped"),
                          "task:app:done-one": ("done", "", "done"),
                          "task:app:merged-one": ("done", "PR merged", "merged")}, got)

    def test_security_alerts_are_grouped_by_the_upgrade_that_fixes_them(self):
        def alert(n, pkg, sev, fix, created):
            return {"number": n, "dependency": {"package": {"name": pkg}, "manifest_path": "web/yarn.lock"},
                    "security_advisory": {"severity": sev, "summary": f"{pkg} problem"},
                    "security_vulnerability": {"first_patched_version": {"identifier": fix}}, "created_at": created}
        dep = [alert(1, "nuxt", "medium", "4.6.4", "2026-11-16T00:00:00Z"),
               alert(2, "@nuxt/schema", "low", "4.6.4", "2026-11-01T00:00:00Z"),
               alert(3, "soupsieve", "high", "3.0.2", "2026-11-13T00:00:00Z"),
               alert(4, "soupsieve", "medium", "4.0.0", "2026-11-13T00:00:00Z")]

        with mock.patch.object(td, "gh", return_value=(dep, None)):
            got = td.security("acme/app", "2026-11-17", [])
        self.assertEqual([("soupsieve", "4.0.0", "high", 2), ("nuxt", "4.6.4", "medium", 1)],
                         [(g["package"], g["fix"], g["worst"], g["new"]) for g in got["upgrades"]])
        self.assertEqual((4, 3), (got["total"], got["new"]))

    def test_comments_count_only_what_is_new_since_the_last_look(self):
        td.gather(self.cfg(), today="2026-11-16")
        with open(self.state, encoding="utf-8") as f:
            self.assertIn("acme/app#5", json.load(f))
        g = td.gather(self.cfg(), today="2026-11-16")
        self.assertEqual((0, False), (g["my_prs"][0]["new_comments"], g["my_prs"][0]["first_look"]))

    def test_inside_a_project_only_that_project_and_its_repo(self):
        mb.add(os.path.join(self.root, "solo", "_h0_context"), "Solo note", due="2026-11-16")
        mb.add(self.app, "App note", due="2026-11-16")
        g = td.gather(self.cfg(), today="2026-11-16", mark=False, only=self.app)
        self.assertEqual(["app"], [p["name"] for p in g["projects"]])
        self.assertEqual([7], [r["number"] for r in g["review_requests"]])
        g = td.gather(self.cfg(), today="2026-11-16", mark=False, only=os.path.join(self.root, "solo", "_h0_context"))
        self.assertEqual((["solo"], [], []), ([p["name"] for p in g["projects"]], g["review_requests"], g["my_prs"]))
        self.assertEqual(["Solo note"], [n["title"] for n in g["projects"][0]["due_notes"]])

    def test_a_failed_pr_search_says_which_lists_it_could_not_read(self):
        real = td.gh

        def gh(*args):
            if args[:2] == ("search", "prs") and "--state=open" in args:
                return None, ["HTTP 403: API rate limit exceeded"]
            return real(*args)

        with mock.patch.object(td, "gh", side_effect=gh):
            g = td.gather(self.cfg(), today="2026-11-16", mark=False)
        self.assertEqual(([], [], ["review_requests", "my_prs"]), (g["review_requests"], g["my_prs"], g["unread"]))
        self.assertEqual([], td.gather(self.cfg(), today="2026-11-16", mark=False)["unread"])

    def test_no_gh_is_a_line_not_a_failure(self):
        with mock.patch.dict(os.environ, {"H0_GH": os.path.join(self.tmp.name, "missing")}):
            g = td.gather(self.cfg(), today="2026-11-16", mark=False)
        self.assertEqual([], g["review_requests"])
        self.assertTrue(any("gh" in p for p in g["problems"]))
        self.assertEqual({"app", "solo"}, {p["name"] for p in g["projects"]})

    def test_no_gh_says_gh_is_not_installed_in_plain_words(self):
        with mock.patch.dict(os.environ, {"H0_GH": os.path.join(self.tmp.name, "missing")}):
            g = td.gather(self.cfg(), today="2026-11-16", mark=False)
        self.assertIn("PRs waiting for your review: gh is not installed", g["problems"])
        self.assertFalse([p for p in g["problems"] if "Errno" in p])

    def test_a_failing_gh_gives_its_last_error_line_as_text(self):
        gh = os.path.join(self.tmp.name, "failing-gh")
        with open(gh, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho detail >&2\necho 'HTTP 401: Bad credentials' >&2\nexit 1\n")
        os.chmod(gh, 0o755)
        with mock.patch.dict(os.environ, {"H0_GH": gh}):
            self.assertEqual((None, "HTTP 401: Bad credentials"), td.gh("api", "user"))



class TestTaskGroupAfterHandover(unittest.TestCase):
    def test_test_it_then_make_pr_or_merge_and_a_newer_head_asks_again(self):
        t = {"status": "waiting:user", "stage": "handover", "resources": {"head_sha": "aaa"}}
        self.assertEqual("test", td.task_group(t))
        t["tested"] = {"result": "bugs", "bugs": 1, "head": "aaa"}
        self.assertEqual("test", td.task_group(t))
        t["tested"] = {"result": "works", "head": "aaa"}
        self.assertEqual(("pr-ready", "merge-ready"), (td.task_group(t), td.task_group(t, prs=False)))
        t["resources"]["head_sha"] = "bbb"
        self.assertEqual("test", td.task_group(t))


class TestTaskDocs(unittest.TestCase):
    def test_the_documents_that_exist_in_reading_order_with_the_newest_review(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("task.md", "handover.md", "plan.md", "self-check/r1/report.md", "self-check/r2/report.md"):
                os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
                open(os.path.join(d, rel), "w", encoding="utf-8").close()
            got = [(x["name"], os.path.relpath(x["path"], d), x["kind"]) for x in td.task_docs(d)]
            self.assertEqual([("Handover", "handover.md", "handover"), ("Task", "task.md", "task"),
                              ("Plan", "plan.md", "plan"), ("Review, round 2", "self-check/r2/report.md", "review")], got)
            self.assertEqual("What's left before review", td.task_docs(d)[0]["words"])


if __name__ == "__main__":
    unittest.main()
