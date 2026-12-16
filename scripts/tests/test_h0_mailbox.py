import json
import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_mailbox as mb
import h0_tlife
import h0_tview

CLI = os.path.join(SCRIPTS, "h0-mailbox.py")
ORBIT = [
    ("3666-ask-to-unblock", "assess-1", "profile-fix", "Queue dispatches heavy feedback stages without task resources"),
    ("3570-update-content", "refine", "profile-fix", "Refine: check whether the ticket is already fixed on the base"),
    ("3666-ask-to-unblock", "assess-2", "profile-fix",
     "Core en django.po malformed on develop since #3611; make-translations silently no-ops"),
    ("3666-ask-to-unblock", "assess-2", "profile-fix", "Translations rule: add human-reviewer exception"),
    ("3666-ask-to-unblock", "assess-2", "profile-fix", "Feedback task resources: base_sha set to the PR head"),
    ("3666-ask-to-unblock", "fix", "profile-fix",
     "Boundary guard baseline stale: every commit hook fails on develop debt"),
    ("3666-ask-to-unblock", "fix", "profile-fix",
     "django.po hand-insert: replace the feature file's block with xgettext output"),
    ("3666-ask-to-unblock", "self-check-r1", "term", "django.po: human-reviewer exception"),
    ("3666-ask-to-unblock", "self-check-r1", "profile-fix",
     "profile.md Translations rule: add the human-reviewer django.po exception"),
    ("3472-two-updates", "implement-p1", "profile-fix", "Boundary guard baselines stale on origin/develop 5e1d0c9a47"),
    ("3472-two-updates", "self-check-r1", "profile-fix", "Django collector gathers cascades before pre_delete"),
    ("3472-two-updates", "pr-draft", "profile-fix", "Set pr_style_reference to PR #3611"),
    ("3472-two-updates", "handover", "profile-fix", "Translations rule: human-reviewer exception for django.po"),
]


class MailboxCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(self.ctx)
        self.task = h0_tlife.create(self.ctx, "3666-unblock", "change")
        self.outbox = os.path.join(self.task, "runs", "2026-11-14-0100", "outbox")
        os.makedirs(self.outbox)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, entries):
        with open(os.path.join(self.outbox, name), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))

    def lines(self, name):
        with open(os.path.join(self.ctx, "mailbox", f"{name}.jsonl"), encoding="utf-8") as f:
            return [json.loads(ln) for ln in f]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *args], capture_output=True, text=True, check=False)


class TestDeliver(MailboxCase):
    def test_entries_go_to_task_project_and_backlog(self):
        self.put("entries.jsonl", [
            {"kind": "inbox", "task": "3324-block", "title": "also handle X"},
            {"kind": "lesson", "task": "3666-unblock", "title": "pin revisions"},
            {"kind": "profile-fix", "title": "test command"},
            {"kind": "follow-up", "title": "stale view defaults"},
        ])
        done, skipped, problems = mb.deliver(self.ctx, self.outbox)
        self.assertEqual(sorted(t for _, t, _, _ in done), ["3324-block", "backlog", "project", "project"])
        self.assertEqual((skipped, problems), ([], []))
        rec = self.lines("3324-block")[0]
        self.assertEqual(rec["from"], {"task": "3666-unblock", "run": "2026-11-14-0100"})
        self.assertEqual(rec["entry"]["title"], "also handle X")

    def test_an_entry_written_as_text_gets_a_title_and_body(self):
        text = ("Top-level pages don't get the auth middleware; a component reading the user sees null "
                "on a direct load. Add middleware: ['auth'].")
        self.put("entries.jsonl", [{"kind": "lesson", "text": text}])
        mb.deliver(self.ctx, self.outbox)
        entry = self.lines("project")[0]["entry"]
        self.assertEqual(entry["title"], "Top-level pages don't get the auth middleware;")
        self.assertEqual((entry["body"], "text" in entry), (text, False))
        self.assertEqual([new for _, _, new, _ in mb.deliver(self.ctx, self.outbox)[0]], [False])

    def test_a_text_entry_stored_before_titling_reads_with_a_title(self):
        os.makedirs(os.path.join(self.ctx, "mailbox"))
        with open(os.path.join(self.ctx, "mailbox", "project.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "entry", "id": "577d7fb3c6bb", "delivered": "2026-11-21T17:03:46",
                                "from": {"task": "3242", "run": "r2"},
                                "entry": {"kind": "lesson", "text": "worktree-setup.sh fails at migrate. Drop VIRTUAL_ENV."}}) + "\n")
        entry = mb.read_mailbox(self.ctx, "project")[0]["entry"]
        self.assertEqual("worktree-setup.sh fails at migrate.", entry["title"])
        self.assertEqual("Checks that gate a tab (e.g. a count request) must answer the refusal.",
                         mb.titled({"text": "Checks that gate a tab (e.g. a count request) must answer the refusal. More."})["title"])

    def test_redelivery_is_a_no_op(self):
        self.put("entries.jsonl", [{"kind": "note", "task": "3324-block", "title": "a"}])
        mb.deliver(self.ctx, self.outbox)
        done, _, _ = mb.deliver(self.ctx, self.outbox)
        self.assertEqual([new for _, _, new, _ in done], [False])
        self.assertEqual(len(self.lines("3324-block")), 1)
        out = self.cli("deliver", self.outbox)
        self.assertEqual(out.returncode, 0)
        self.assertIn("already delivered", out.stdout)
        self.assertEqual(len(self.lines("3324-block")), 1)

    def test_explicit_id_dedupes_an_edited_entry(self):
        self.put("a.json", [{"id": "N-1", "task": "3324-block", "title": "first"}])
        mb.deliver(self.ctx, self.outbox)
        self.put("a.json", [{"id": "N-1", "task": "3324-block", "title": "reworded"}])
        mb.deliver(self.ctx, self.outbox)
        self.assertEqual(len(self.lines("3324-block")), 1)

    def test_same_entry_from_another_run_is_its_duplicate(self):
        self.put("a.jsonl", [{"task": "3324-block", "title": "same"}])
        mb.deliver(self.ctx, self.outbox)
        mb.deliver(self.ctx, self.outbox, run="2026-11-15-0100")
        first, second = self.lines("3324-block")
        self.assertEqual((first["type"], second["type"], second["duplicate_of"]), ("entry", "duplicate", first["id"]))
        self.assertNotEqual(first["id"], second["id"])

    def test_markdown_is_left_and_bad_entries_fail(self):
        with open(os.path.join(self.outbox, "lessons.md"), "w", encoding="utf-8") as f:
            f.write("# legacy\n")
        self.put("bad.jsonl", [{"task": "../escape", "title": "x"}])
        done, skipped, problems = mb.deliver(self.ctx, self.outbox)
        self.assertEqual((done, skipped), ([], ["lessons.md"]))
        self.assertEqual(len(problems), 1)
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "escape.jsonl")))
        self.assertEqual(self.cli("deliver", self.outbox).returncode, 1)

    def test_an_entry_with_a_task_that_is_not_text_is_not_delivered_and_the_rest_are(self):
        self.put("a.jsonl", [{"kind": "follow-up", "id": "a", "title": "cache headers missing on export"},
                             {"kind": "inbox", "id": "b", "task": 42, "title": "note for a task"},
                             {"kind": "follow-up", "id": "c", "title": "rounding of invoice totals is off"}])
        out = self.cli("deliver", self.outbox)
        self.assertEqual(out.returncode, 1, out.stderr[-300:])
        self.assertIn("not delivered", out.stderr)
        self.assertEqual([r["entry"]["title"] for r in self.lines("backlog")],
                         ["cache headers missing on export", "rounding of invoice totals is off"])

    def test_a_torn_last_line_leaves_the_mailbox_usable(self):
        self.assertEqual(self.cli("add", "first note about invoices").returncode, 0)
        with open(os.path.join(self.ctx, "mailbox", "backlog.jsonl"), "a", encoding="utf-8") as f:
            f.write('{"type": "entry", "id": "abc')
        out = self.cli("add", "second note about the login page")
        self.assertEqual(out.returncode, 0, out.stderr[-300:])
        out = self.cli("read", "backlog")
        self.assertEqual(out.returncode, 0, out.stderr[-300:])
        self.assertEqual([json.loads(ln)["entry"]["title"] for ln in out.stdout.splitlines()],
                         ["first note about invoices", "second note about the login page"])
        self.assertEqual(self.cli("pending").returncode, 0)

    def test_single_json_object_file(self):
        with open(os.path.join(self.outbox, "one.json"), "w", encoding="utf-8") as f:
            json.dump({"kind": "lesson", "title": "x"}, f)
        done, _, _ = mb.deliver(self.ctx, self.outbox)
        self.assertEqual([t for _, t, _, _ in done], ["project"])


class TestMarks(MailboxCase):
    def setUp(self):
        super().setUp()
        self.put("e.jsonl", [{"task": "3666-unblock", "title": "one"}, {"task": "3666-unblock", "title": "two"},
                             {"task": "3666-unblock", "title": "three"}])
        mb.deliver(self.ctx, self.outbox)
        self.ids = [e["id"] for e in mb.read_mailbox(self.ctx, "3666-unblock")]

    def test_read_lists_unmarked_entries(self):
        self.assertEqual([e["entry"]["title"] for e in mb.read_mailbox(self.ctx, "3666-unblock")], ["one", "two", "three"])

    def test_used_and_rejected_leave_pending_carried_stays(self):
        mb.mark(self.ctx, "3666-unblock", self.ids[0], "used", stage="plan")
        mb.mark(self.ctx, "3666-unblock", self.ids[1], "rejected", why="already on the base")
        mb.mark(self.ctx, "3666-unblock", self.ids[2], "carried", stage="plan", run="r1")
        left = mb.read_mailbox(self.ctx, "3666-unblock")
        self.assertEqual([e["id"] for e in left], [self.ids[2]])
        self.assertEqual(left[0]["carried"], {"stage": "plan", "run": "r1", "why": None})
        self.assertEqual(mb.counts(self.ctx), {"3666-unblock": (0, 1)})

    def test_marks_are_appended_never_edits(self):
        before = self.lines("3666-unblock")
        mb.mark(self.ctx, "3666-unblock", self.ids[0], "carried")
        mb.mark(self.ctx, "3666-unblock", self.ids[0], "used")
        after = self.lines("3666-unblock")
        self.assertEqual(after[:len(before)], before)
        self.assertEqual([r["mark"] for r in after[len(before):]], ["carried", "used"])

    def test_rejected_needs_why(self):
        with self.assertRaisesRegex(mb.Refused, "why"):
            mb.mark(self.ctx, "3666-unblock", self.ids[0], "rejected")
        self.assertEqual(self.cli("mark", "3666-unblock", self.ids[0], "rejected").returncode, 1)

    def test_final_marks_cannot_be_changed(self):
        mb.mark(self.ctx, "3666-unblock", self.ids[0], "used")
        with self.assertRaisesRegex(mb.Refused, "already used"):
            mb.mark(self.ctx, "3666-unblock", self.ids[0], "carried")

    def test_unknown_entry_or_mailbox_is_refused(self):
        with self.assertRaises(mb.Refused):
            mb.mark(self.ctx, "3666-unblock", "nope", "used")
        with self.assertRaises(mb.Refused):
            mb.mark(self.ctx, "3324-block", self.ids[0], "used")

    def test_pending_counts_per_mailbox_and_show(self):
        self.put("more.jsonl", [{"kind": "profile-fix", "title": "l"}])
        mb.deliver(self.ctx, self.outbox)
        mb.mark(self.ctx, "3666-unblock", self.ids[0], "carried")
        out = self.cli("pending").stdout.splitlines()
        self.assertEqual(out, ["3666-unblock\t2 new\t1 carried", "project\t1 new\t0 carried"])
        self.assertIn("mailbox: 2 new, 1 carried", h0_tview.show(self.ctx, self.task))

    def test_cli_read_prints_json_lines(self):
        out = self.cli("read", "3666-unblock")
        self.assertEqual([json.loads(ln)["entry"]["title"] for ln in out.stdout.splitlines()], ["one", "two", "three"])


class TestDuplicates(MailboxCase):
    def deliver_from(self, task, run, entries):
        outbox = os.path.join(self.tmp.name, "runs", task, run, "outbox")
        os.makedirs(outbox, exist_ok=True)
        with open(os.path.join(outbox, "notes.jsonl"), "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))
        return mb.deliver(self.ctx, outbox, task, run)

    def orbit(self):
        for task, run, kind, title in ORBIT:
            self.deliver_from(task, run, [{"kind": kind, "title": title, "body": "..."}])
        return {e["entry"]["title"]: e for e in mb.read_mailbox(self.ctx, "project")}

    def test_orbit_proposals_collapse_to_one_entry_each(self):
        pend = self.orbit()
        self.assertEqual(len(pend), 10)
        rule = pend["Translations rule: add human-reviewer exception"]
        self.assertEqual(rule["also"], 2)
        self.assertEqual([d["from"]["run"] for d in rule["duplicates"]], ["self-check-r1", "handover"])
        self.assertEqual(mb.also(rule), " (also proposed by 2 runs)")
        guard = pend["Boundary guard baseline stale: every commit hook fails on develop debt"]
        self.assertEqual((guard["also"], guard["duplicates"][0]["from"]["task"]), (1, "3472-two-updates"))
        self.assertEqual(mb.also(guard), " (also proposed by 1 run)")
        self.assertIn("django.po: human-reviewer exception", pend)
        self.assertEqual(pend["django.po: human-reviewer exception"]["also"], 0)
        self.assertEqual(mb.also(pend["Set pr_style_reference to PR #3611"]), "")
        self.assertEqual(mb.counts(self.ctx), {"project": (10, 0)})

    def test_distinct_lessons_stay_apart(self):
        pend = self.orbit()
        for title in ("Queue dispatches heavy feedback stages without task resources",
                      "Feedback task resources: base_sha set to the PR head",
                      "django.po hand-insert: replace the feature file's block with xgettext output",
                      "Django collector gathers cascades before pre_delete"):
            self.assertEqual(pend[title]["also"], 0, title)

    def test_marking_the_first_closes_its_duplicates(self):
        pend = self.orbit()
        rule = pend["Translations rule: add human-reviewer exception"]
        mb.mark(self.ctx, "project", rule["id"], "rejected", why="h0 matter", stage="approval")
        left = mb.read_mailbox(self.ctx, "project")
        self.assertEqual(len(left), 9)
        marks = {r["entry"]: r for r in self.lines("project") if r["type"] == "mark"}
        for d in rule["duplicates"]:
            self.assertEqual((marks[d["id"]]["mark"], marks[d["id"]]["why"]),
                             ("rejected", f"duplicate of {rule['id']}: h0 matter"))
        with self.assertRaisesRegex(mb.Refused, "is a duplicate of"):
            mb.mark(self.ctx, "project", rule["duplicates"][0]["id"], "used")
        self.deliver_from("3700-x", "later",
                          [{"kind": "profile-fix", "title": "Translations rule: human-reviewer exception"}])
        again = {e["entry"]["title"]: e for e in mb.read_mailbox(self.ctx, "project")}
        self.assertEqual(again["Translations rule: human-reviewer exception"]["also"], 0)

    def test_carried_first_keeps_collecting_and_used_closes_all(self):
        pend = self.orbit()
        guard = pend["Boundary guard baseline stale: every commit hook fails on develop debt"]
        mb.mark(self.ctx, "project", guard["id"], "carried")
        self.deliver_from("3800-y", "r9", [{"kind": "profile-fix", "title": "boundary guard baseline is stale"}])
        guard = next(e for e in mb.read_mailbox(self.ctx, "project") if e["id"] == guard["id"])
        self.assertEqual(guard["also"], 2)
        mb.mark(self.ctx, "project", guard["id"], "used")
        marks = [r for r in self.lines("project") if r["type"] == "mark" and r["mark"] == "used"]
        self.assertEqual(len(marks), 3)

    def test_topic_decides_when_both_entries_give_one(self):
        self.deliver_from("a", "r1", [{"kind": "profile-fix", "title": "Pin notebook versions", "topic": "revisions"}])
        self.deliver_from("b", "r2", [{"kind": "profile-fix", "title": "Different words entirely", "topic": "Revisions"}])
        self.deliver_from("c", "r3", [{"kind": "profile-fix", "title": "Pin notebook versions", "topic": "other"}])
        self.deliver_from("d", "r4", [{"kind": "profile-fix", "title": "Pin the notebook versions"}])
        pend = mb.read_mailbox(self.ctx, "project")
        self.assertEqual([(e["entry"]["title"], e["also"]) for e in pend],
                         [("Pin notebook versions", 2), ("Pin notebook versions", 0)])

    def test_redelivering_a_duplicate_is_a_no_op(self):
        self.deliver_from("a", "r1", [{"kind": "profile-fix", "title": "Pin notebook versions"}])
        done = self.deliver_from("b", "r2", [{"kind": "profile-fix", "title": "Pin notebook version"}])[0]
        first = mb.read_mailbox(self.ctx, "project")[0]["id"]
        self.assertEqual([(new, dup) for _, _, new, dup in done], [(True, first)])
        done = self.deliver_from("b", "r2", [{"kind": "profile-fix", "title": "Pin notebook version"}])[0]
        self.assertEqual([(new, dup) for _, _, new, dup in done], [(False, first)])
        self.assertEqual(len(self.lines("project")), 2)

    def test_cli_says_duplicate_of(self):
        self.deliver_from("a", "r1", [{"kind": "profile-fix", "title": "Pin notebook versions"}])
        outbox = os.path.join(self.tmp.name, "runs", "b", "r2", "outbox")
        os.makedirs(outbox)
        with open(os.path.join(outbox, "n.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "profile-fix", "title": "pin the notebook versions"}) + "\n")
        out = self.cli("deliver", outbox, "--task", "b", "--run", "r2")
        first = mb.read_mailbox(self.ctx, "project")[0]["id"]
        self.assertIn(f"(duplicate of {first})", out.stdout)
        read = [json.loads(ln) for ln in self.cli("read", "project").stdout.splitlines()]
        self.assertEqual([(e["id"], e["also"]) for e in read], [(first, 1)])


class TestLeadRating(MailboxCase):
    RACE = {"reach": "internal", "often": "rare", "damage": "major", "undo": "hard",
            "effect": "a second export job starts past the limit", "why": "check-then-create in JobHandler"}

    def setUp(self):
        super().setUp()
        self.put("notes.jsonl", [
            {"kind": "backlog", "title": "Job limit race", "type": "lead", "rating": self.RACE},
            {"kind": "backlog", "title": "Imported column fails on a name clash", "type": "lead",
             "rating": {"reach": "user", "often": "sometimes", "damage": "major", "undo": "easy",
                        "effect": "the sync stops with an error", "why": "unique name check"}},
            {"kind": "backlog", "title": "Deleted user leaves rows pointing at nothing", "type": "lead",
             "rating": {"reach": "admin", "often": "rare", "damage": "critical", "undo": "impossible",
                        "effect": "rows lose their owner", "why": "no FK cascade"}},
            {"kind": "backlog", "title": "Redundant save override", "type": "lead", "rating": {"reach": "maybe"}},
        ])
        mb.deliver(self.ctx, self.outbox)
        self.by = {e["entry"]["title"]: e for e in mb.read_mailbox(self.ctx, "backlog")}

    def test_high_is_critical_or_major_and_reachable_by_a_user_the_rest_stored_or_unrated(self):
        self.assertEqual("stored", self.by["Job limit race"]["level"])
        self.assertEqual("high", self.by["Imported column fails on a name clash"]["level"])
        self.assertEqual("high", self.by["Deleted user leaves rows pointing at nothing"]["level"])
        self.assertEqual(("unrated", None), (self.by["Redundant save override"]["level"],
                                             self.by["Redundant save override"]["rating"]))
        high, stored, unrated = mb.leads(self.ctx)
        self.assertEqual(["Deleted user leaves rows pointing at nothing", "Imported column fails on a name clash"],
                         [e["entry"]["title"] for e in high])
        self.assertEqual((1, ["Redundant save override"]), (stored, [e["entry"]["title"] for e in unrated]))
        self.assertIn("2 high, 1 stored for a sweep, 1 not rated yet", mb.leads_text(self.ctx))

    def test_a_later_rating_wins_and_a_bad_one_is_refused(self):
        eid = self.by["Job limit race"]["id"]
        r = self.cli("rate", "backlog", "L-" + eid[:4], "--reach", "user", "--often", "often", "--damage", "major",
                     "--undo", "hard", "--effect", "export fails for everyone", "--why", "seen on prod")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual(f"L-{eid[:4]}: high\n", r.stdout)
        self.assertEqual("high", next(e for e in mb.read_mailbox(self.ctx, "backlog") if e["id"] == eid)["level"])
        with self.assertRaisesRegex(mb.Refused, "reach: user|admin"):
            mb.rate(self.ctx, "backlog", eid, dict(self.RACE, reach="everyone"))
        with self.assertRaisesRegex(mb.Refused, "--effect"):
            mb.rate(self.ctx, "backlog", eid, dict(self.RACE, effect=""))


class TestH0Notes(MailboxCase):
    def test_h0_notes_stay_until_exported_then_import_into_h0s_own_backlog(self):
        self.put("notes.jsonl", [{"kind": "note", "type": "h0", "title": "Runner drops the last line of cap.log",
                                  "body": "cap.sh: the tail is cut."}])
        mb.deliver(self.ctx, self.outbox)
        mine, _ = mb.add(self.ctx, "Hub said the wrong command for stop", "it ran stop --now", note_type="h0")
        notes = [e for e in mb.read_mailbox(self.ctx, "backlog") if e["note_type"] == "h0"]
        self.assertEqual(2, len(notes))
        path = mb.export_h0(self.ctx, [mine[:6]], now="2026-11-22T20:00:00")
        self.assertTrue(path.endswith("_h0_context/h0-notes/2026-11-22.md"))
        left = [e["entry"]["title"] for e in mb.read_mailbox(self.ctx, "backlog") if e["note_type"] == "h0"]
        self.assertEqual(["Runner drops the last line of cap.log"], left)
        mb.export_h0(self.ctx, ["all"], now="2026-11-22T21:00:00")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("## Hub said the wrong command for stop", text)
        self.assertIn("## Runner drops the last line of cap.log", text)
        h0ctx = os.path.join(self.tmp.name, "h0ctx")
        os.makedirs(h0ctx)
        got = mb.import_h0(h0ctx, path)
        self.assertEqual(2, len(got))
        bodies = [e["entry"]["body"] for e in mb.read_mailbox(h0ctx, "backlog")]
        self.assertTrue(all(e["note_type"] == "h0" for e in mb.read_mailbox(h0ctx, "backlog")))
        self.assertTrue(any("From _h0_context" in b or "From " in b for b in bodies))
        with self.assertRaisesRegex(mb.Refused, "no h0 notes waiting"):
            mb.export_h0(self.ctx, ["all"])


if __name__ == "__main__":
    unittest.main()


class TestUserNote(MailboxCase):
    def test_a_note_for_later_lands_in_the_backlog_and_shows_as_pending(self):
        r = self.cli("add", "Export a whole workspace as one zip", "--body", "asked by a customer", "--work", "exports")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("saved for later:", r.stdout)
        pending = mb.read_mailbox(self.ctx, "backlog")
        self.assertEqual(1, len(pending))
        e = pending[0]["entry"]
        self.assertEqual(("backlog", "user", "exports"), (e["kind"], e["by"], e["work"]))
        self.assertEqual("Export a whole workspace as one zip", e["title"])

    def test_the_same_note_twice_is_stored_once_and_a_close_one_is_a_duplicate(self):
        mb.add(self.ctx, "Export a whole workspace as one zip", now="2026-11-16T10:00:00")
        eid, first = mb.add(self.ctx, "Export a whole workspace as one zip", now="2026-11-16T10:00:00")
        self.assertIsNone(first)
        _, dup = mb.add(self.ctx, "Export the whole workspace as a zip", now="2026-11-16T11:00:00")
        self.assertEqual(eid, dup)
        self.assertEqual(1, len(mb.read_mailbox(self.ctx, "backlog")))

    def test_an_empty_note_is_refused(self):
        self.assertNotEqual(0, self.cli("add", "  ").returncode)


class TestNoteTypes(MailboxCase):
    def test_reminders_follow_ups_and_h0_fixes_are_told_apart(self):
        mb.add(self.ctx, "Answer Kim on Thursday")
        self.put("notes.jsonl", [
            {"kind": "backlog", "title": "Job admission race affects every job type", "body": "registries.py:80"},
            {"kind": "note", "title": "h0_resources base_sha is the PR head for feedback items", "body": "x"},
            {"kind": "note", "title": "App map: Admin row gains a tab", "body": "In _h0_context/project/app-map.md"},
            {"kind": "note", "title": "Runner parser marks a base run broken", "body": "fix in the facts runner",
             "type": "h0"},
        ])
        mb.deliver(self.ctx, self.outbox)
        got = {e["entry"]["title"]: e["note_type"] for e in mb.read_mailbox(self.ctx, "backlog")}
        self.assertEqual({"Answer Kim on Thursday": "reminder",
                          "Job admission race affects every job type": "lead",
                          "h0_resources base_sha is the PR head for feedback items": "h0",
                          "App map: Admin row gains a tab": "lead",
                          "Runner parser marks a base run broken": "h0"}, got)

    def test_an_older_follow_up_type_reads_as_a_lead_and_ids_resolve_from_l_prefixes(self):
        self.put("notes.jsonl", [{"kind": "backlog", "title": "Old style", "type": "follow-up"}])
        mb.deliver(self.ctx, self.outbox)
        e = mb.read_mailbox(self.ctx, "backlog")[0]
        self.assertEqual("lead", e["note_type"])
        mb.mark(self.ctx, "backlog", f"L-{e['id'][:4]}", "rejected", why="not real")
        self.assertEqual([], mb.read_mailbox(self.ctx, "backlog"))
        with self.assertRaises(mb.Refused):
            mb.mark(self.ctx, "backlog", "L-zz", "used")

    def test_a_users_note_is_stored_as_a_reminder(self):
        mb.add(self.ctx, "Ping design about the empty state")
        self.assertEqual("reminder", mb.read_mailbox(self.ctx, "backlog")[0]["entry"]["type"])
        nid = mb.read_mailbox(self.ctx, "backlog")[0]["id"]
        mb.set_due(self.ctx, "backlog", f"N-{nid[:4]}", "2026-12-01")
        self.assertEqual("2026-12-01", mb.read_mailbox(self.ctx, "backlog")[0]["entry"]["due"])


class TestDueNote(MailboxCase):
    def test_a_dated_note_keeps_its_due_date_and_a_bad_date_is_refused(self):
        mb.add(self.ctx, "Answer about the modal width", due="2026-11-17")
        self.assertEqual("2026-11-17", mb.read_mailbox(self.ctx, "backlog")[0]["entry"]["due"])
        self.assertNotEqual(0, self.cli("add", "x", "--due", "17.11").returncode)


class TestMoveDue(MailboxCase):
    def test_moving_a_note_to_another_day_and_back_to_undated(self):
        eid, _ = mb.add(self.ctx, "Answer Kim", due="2026-11-17")
        r = self.cli("due", "backlog", eid, "2026-11-18")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual("2026-11-18", mb.read_mailbox(self.ctx, "backlog")[0]["entry"]["due"])
        mb.set_due(self.ctx, "backlog", eid, None)
        self.assertNotIn("due", mb.read_mailbox(self.ctx, "backlog")[0]["entry"])
        mb.set_due(self.ctx, "backlog", eid, "2026-11-19")
        self.assertEqual("2026-11-19", mb.read_mailbox(self.ctx, "backlog")[0]["entry"]["due"])

    def test_unknown_entry_or_bad_date_is_refused(self):
        eid, _ = mb.add(self.ctx, "x")
        self.assertNotEqual(0, self.cli("due", "backlog", "nope", "2026-11-18").returncode)
        self.assertNotEqual(0, self.cli("due", "backlog", eid, "18.11").returncode)
