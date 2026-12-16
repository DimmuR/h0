import datetime
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_rules as hr

RULE = "- **Trigger:** a thing\n- **Failure:** it breaks\n- **Verification:** a test\n"


class Rules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = self.tmp.name
        d = hr.rules_dir(self.ctx)
        os.makedirs(d)
        with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
            f.write("# router\n\n## Not a rule\n")
        with open(os.path.join(d, "api.md"), "w", encoding="utf-8") as f:
            f.write(f"# API\n\n## Where things live\n\n- a note\n\n## Old rule\n\n{RULE}\n## Other rule\n\n{RULE}")
        self.text = os.path.join(self.ctx, "rule.md")
        with open(self.text, "w", encoding="utf-8") as f:
            f.write(RULE)

    def run_cli(self, *args):
        out = StringIO()
        with redirect_stdout(out):
            hr.main([args[0], self.ctx, *args[1:]])
        return out.getvalue()

    def api(self):
        with open(os.path.join(hr.rules_dir(self.ctx), "api.md"), encoding="utf-8") as f:
            return f.read()

    def review(self, name, checked, rows):
        out = os.path.join(self.ctx, name)
        os.makedirs(out)
        with open(os.path.join(out, "rules.json"), "w", encoding="utf-8") as f:
            json.dump({"checked": checked, "rows": rows}, f)
        return self.run_cli("record", out)

    def ids(self):
        return {t: i for i, t in ((e["id"], e["title"]) for e in hr.entries(self.ctx))}

    def test_ids_are_hex_given_once_to_rules_and_lessons(self):
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## 2026-11 — one\n\n- **Rule**: x\n\n## LS-0bad: 2026-11 — two\n\n- **Rule**: y\n")
        out = self.run_cli("ids")
        ids = self.ids()
        self.assertRegex(ids["Old rule"], r"^RR-[0-9a-f]{4}$")
        self.assertRegex(ids["2026-11 — one"], r"^LS-[0-9a-f]{4}$")
        self.assertEqual("LS-0bad", ids["2026-11 — two"])
        self.assertIn(f"{ids['Old rule']} api.md: Old rule", out)
        self.assertIn("## Where things live", self.api())
        self.assertEqual("every rule and lesson has an id\n", self.run_cli("ids"))
        self.assertEqual(ids, self.ids())
        self.run_cli("add", "--topic", "api.md", "--title", "New one", "--text-file", self.text, "--why", "missed #1",
                     "--source", "pr1 thread-2")
        new = self.ids()["New one"]
        self.assertNotIn(new, ids.values())
        self.assertTrue(hr.stats(self.ctx)[new]["trial"])
        self.assertIn(f"added {new} (api.md): New one. Why: missed #1", self.run_cli("recent"))

    def test_a_noisy_rule_is_removed_and_kept_aside(self):
        self.run_cli("ids")
        old, other = self.ids()["Old rule"], self.ids()["Other rule"]
        dismissed = [{"rule": old, "row": f"P-{i}", "bucket": "dismissed"} for i in range(2)]
        self.assertEqual("", self.review("r1", [old, other], dismissed))
        self.assertIn("already recorded", self.run_cli("record", os.path.join(self.ctx, "r1")))
        out = self.review("r2", [old], [{"rule": old, "row": "P-9", "bucket": "dismissed"},
                                        {"rule": "RR-ffff", "row": "P-1", "bucket": "patch"}])
        self.assertIn(f"{old} removed (Old rule): noisy: 3 of its rows dismissed in triage, 0 kept", out)
        self.assertIn("unknown ids, not recorded: RR-ffff", out)
        self.assertNotIn("Old rule", self.api())
        with open(hr.removed_path(self.ctx), encoding="utf-8") as f:
            self.assertIn(f"## {old}: Old rule", f.read())
        self.assertEqual([other], list(hr.stats(self.ctx)))

    def test_second_miss_removes_unless_rewritten_between(self):
        self.run_cli("ids")
        rid = self.ids()["Other rule"]
        self.assertIn("rewrite it", self.run_cli("miss", rid, "--source", "pr1", "--why", "x"))
        self.run_cli("rewrite", rid, "--text-file", self.text, "--why", "sharper", "--source", "pr1")
        self.assertEqual(rid, self.ids()["Other rule"])
        self.assertIn("rewrite it", self.run_cli("miss", rid, "--source", "pr2", "--why", "y"))
        self.assertIn(f"{rid} removed", self.run_cli("miss", rid, "--source", "pr3", "--why", "z"))
        self.assertIn("Old rule", self.api())

    def test_quiet_rule_is_flagged_not_removed(self):
        self.run_cli("ids")
        rid = self.ids()["Other rule"]
        for i in range(hr.QUIET_CHECKS):
            self.review(f"r{i}", [rid], [])
        self.assertEqual("never fired", hr.stats(self.ctx)[rid]["flag"])
        self.assertIn(rid, self.run_cli("report"))

    def test_a_lesson_older_than_tracking_is_not_unused_on_day_one(self):
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## LS-a1b2: 2026-11 — Old lesson\n\n- **Rule**: x\n")
        hr.log(self.ctx, type="checked", rule="RR-0000")
        self.assertEqual("", hr.stats(self.ctx)["LS-a1b2"]["flag"])

    def test_a_run_lesson_goes_in_on_trial_or_backs_the_one_it_repeats(self):
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## LS-a1b2: 2026-11 — Restart the task stack after backend commits\n\n- **Rule**: x\n")
        import h0_mailbox as mb
        lid, new = hr.take_lesson(self.ctx, "Restart the task stack after a backend commit", "- **Rule**: y", "t r",
                                  mb.similarity, mb.DUP_RATIO)
        self.assertEqual(("LS-a1b2", False), (lid, new))
        lid, new = hr.take_lesson(self.ctx, "Fixtures need a Faker", "Give Fixtures() a Faker in manage shell", "t r2",
                                  mb.similarity, mb.DUP_RATIO)
        self.assertTrue(new)
        with open(hr.lessons_path(self.ctx), encoding="utf-8") as f:
            page = f.read()
        self.assertIn(f"## {lid}: Fixtures need a Faker\n\n- **Rule**: Give Fixtures() a Faker in manage shell\n- **Added**: ", page)
        st = hr.stats(self.ctx)
        self.assertEqual((1, True), (st["LS-a1b2"]["support"], st[lid]["trial"]))

    def test_a_trial_lesson_no_stage_used_in_two_weeks_goes_and_comes_back_on_repeat(self):
        import h0_mailbox as mb
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## LS-aaa1: Old trial\n\n- **Rule**: x\n\n## LS-bbb2: Old trial that helped\n\n- **Rule**: y\n\n"
                    "## LS-ccc3: Fresh trial\n\n- **Rule**: z\n")
        for lid, at in (("LS-aaa1", "2026-01-01T10:00"), ("LS-bbb2", "2026-01-01T10:00"), ("LS-ccc3", hr.now())):
            hr.log(self.ctx, type="added", rule=lid, at=at)
        run = os.path.join(self.ctx, "work", "w", "tasks", "t", "runs", "r1")
        os.makedirs(run)
        with open(os.path.join(run, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"lessons_used": ["LS-bbb2"]}, f)
        self.assertEqual("stale trial", hr.stats(self.ctx)["LS-aaa1"]["flag"])
        hr.take_lesson(self.ctx, "Fixtures need a Faker", "x", "t r2", mb.similarity, mb.DUP_RATIO)
        ids = set(self.ids().values())
        self.assertNotIn("LS-aaa1", ids)
        self.assertIn("LS-bbb2", ids)
        self.assertIn("LS-ccc3", ids)
        with open(hr.removed_path(self.ctx), encoding="utf-8") as f:
            self.assertIn("no stage used it in 14 days", f.read())
        lid, new = hr.take_lesson(self.ctx, "Old trial", "x", "t r3", mb.similarity, mb.DUP_RATIO)
        self.assertTrue(new)
        self.assertTrue(hr.stats(self.ctx)[lid]["trial"])

    def test_a_stale_trial_lesson_proposed_again_stays_on_a_fresh_trial(self):
        import h0_mailbox as mb
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## LS-aaa1: Count imported rows before and after\n\n- **Rule**: x\n")
        added = (datetime.date.today() - datetime.timedelta(days=hr.TRIAL_DAYS + 6)).isoformat()
        hr.log(self.ctx, type="added", rule="LS-aaa1", at=added + "T10:00")
        self.assertEqual("stale trial", hr.stats(self.ctx)["LS-aaa1"]["flag"])
        lid, new = hr.take_lesson(self.ctx, "Count imported rows before and after", "x", "t r2", mb.similarity, mb.DUP_RATIO)
        self.assertEqual(("LS-aaa1", False), (lid, new))
        self.assertIn("LS-aaa1", set(self.ids().values()))
        st = hr.stats(self.ctx)["LS-aaa1"]
        self.assertEqual((1, True, ""), (st["support"], st["trial"], st["flag"]))

    def test_a_lesson_used_by_a_stage_counts_and_misses_remove_it(self):
        with open(hr.lessons_path(self.ctx), "w", encoding="utf-8") as f:
            f.write("# Lessons\n\n## LS-c3d4: 2026-11 — one\n\n- **Rule**: x\n")
        run = os.path.join(self.ctx, "work", "w", "tasks", "t", "runs", "r1")
        os.makedirs(run)
        with open(os.path.join(run, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"lessons_used": ["LS-c3d4"]}, f)
        self.assertTrue(hr.stats(self.ctx)["LS-c3d4"]["last_used"])
        self.run_cli("miss", "LS-c3d4", "--source", "t", "--why", "came back")
        self.assertIn("LS-c3d4 removed", self.run_cli("miss", "LS-c3d4", "--source", "t", "--why", "came back again"))

    def test_inline_lesson_parts_become_bullets(self):
        self.assertEqual("- **Context**: lint ran.\n- **Problem**: it passed.\n- **Rule**: use root paths.",
                         hr.shape_lesson("Context: lint ran. Problem: it passed. Rule: use root paths."))
        self.assertEqual("- **Rule**: plain advice", hr.shape_lesson("plain advice"))

    def test_a_heading_inside_a_lesson_or_rule_stays_part_of_it_and_goes_with_it(self):
        import h0_mailbox as mb
        body = "Context: the import job.\nProblem: rows were dropped.\nRule: check counts.\n\n## Example\n\nrun `wc -l` before and after"
        hr.give_ids(self.ctx)
        rid = self.ids()["Old rule"]
        lid, _new = hr.take_lesson(self.ctx, "Count imported rows", body, "t r", mb.similarity, mb.DUP_RATIO)
        self.assertEqual([lid], [e["id"] for e in hr.entries(self.ctx) if e["topic"] == "lessons.md"])
        self.assertEqual([], hr.give_ids(self.ctx))
        hr.rewrite(self.ctx, rid, RULE + "\n## Example\n\nsee `api/x.py`\n", "w", "s")
        self.assertEqual(["Old rule", "Other rule"], [e["title"] for e in hr.entries(self.ctx) if e["topic"] == "api.md"])
        hr.remove(self.ctx, lid, "w")
        hr.remove(self.ctx, rid, "w")
        with open(hr.lessons_path(self.ctx), encoding="utf-8") as f:
            self.assertNotIn("wc -l", f.read())
        self.assertNotIn("api/x.py", self.api())

    def test_add_refuses_a_rule_without_its_lines(self):
        with open(self.text, "w", encoding="utf-8") as f:
            f.write("just advice\n")
        with self.assertRaises(SystemExit):
            self.run_cli("add", "--topic", "api.md", "--title", "x", "--text-file", self.text, "--why", "w", "--source", "s")


    def test_the_context_can_be_given_as_ctx_or_found_from_the_current_folder(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, hr.main(["ids", "--ctx", self.ctx]))
        self.assertIn("RR-", out.getvalue())
        project = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(project, "_h0_context", "project"))
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(project)
        with redirect_stdout(StringIO()) as found:
            self.assertEqual(0, hr.main(["report"]))
        self.assertNotIn("RR-", found.getvalue())

    def test_no_context_found_says_so_instead_of_a_usage_error(self):
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(empty)
        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual(2, hr.main(["report"]))
        self.assertIn("no _h0_context found (run /h0-init or pass --ctx)", err.getvalue())

if __name__ == "__main__":
    unittest.main()
