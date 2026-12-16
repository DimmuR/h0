import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_appmap as am
import h0_tlife

CLI = os.path.join(SCRIPTS, "h0-appmap.py")


class AppMap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        am.set_screen(self.ctx, "watchlist", "base", {"name": "Watchlist", "route": "/", "reached_by": ["start screen"],
                                                       "states": {"empty": "ok", "phone": "unknown"}})

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *args], capture_output=True, text=True, check=False)

    def test_a_task_adds_a_screen_and_touches_another_then_merges(self):
        am.set_screen(self.ctx, "scanner", "0042-scanner", {"name": "Scanner", "route": "/scanner"})
        am.set_screen(self.ctx, "watchlist", "0042-scanner", {"reached_by": ["start screen", "menu: Watchlist"],
                                                               "states": {"phone": "ok"}})
        m = am.read_map(self.ctx)
        self.assertEqual("0042-scanner", m["screens"]["scanner"]["since"])
        self.assertEqual(["0042-scanner"], m["screens"]["watchlist"]["touched_by"])
        self.assertEqual({"empty": "ok", "phone": "ok"}, m["screens"]["watchlist"]["states"])
        self.assertIn("Scanner: reachable only by typing its URL", am.gaps(m))
        view = am.render(m, task="0042-scanner")
        self.assertIn("Scanner (`scanner`)", view)
        self.assertEqual(["scanner", "watchlist"], am.settle(self.ctx, "0042-scanner", merged=True))
        m = am.read_map(self.ctx)
        self.assertEqual(("base", None), (m["screens"]["scanner"]["since"], m["screens"]["watchlist"].get("touched_by")))

    def test_a_dropped_task_takes_its_screens_with_it(self):
        am.set_screen(self.ctx, "scanner", "0042-scanner", {"name": "Scanner", "route": "/scanner"})
        am.settle(self.ctx, "0042-scanner", merged=False)
        self.assertNotIn("scanner", am.read_map(self.ctx)["screens"])

    def test_a_dropped_task_leaves_the_screens_it_changed_as_they_were(self):
        am.set_screen(self.ctx, "watchlist", "4002-move", {"route": "/lists", "reached_by": ["sidebar"],
                                                            "purpose": "new", "states": {"empty": "broken",
                                                                                         "error": "ok"}})
        self.assertEqual(["watchlist"], am.settle(self.ctx, "4002-move", merged=False))
        self.assertEqual({"name": "Watchlist", "route": "/", "reached_by": ["start screen"],
                          "states": {"empty": "ok", "phone": "unknown"}, "since": "base"},
                         am.read_map(self.ctx)["screens"]["watchlist"])
        self.assertNotIn("undo", am.read_map(self.ctx))

    def test_dropping_one_of_two_tasks_keeps_the_others_edit(self):
        am.set_screen(self.ctx, "watchlist", "t1", {"route": "/one"})
        am.set_screen(self.ctx, "watchlist", "t2", {"route": "/two"})
        am.settle(self.ctx, "t1", merged=False)
        self.assertEqual("/two", am.read_map(self.ctx)["screens"]["watchlist"]["route"])
        am.settle(self.ctx, "t2", merged=False)
        self.assertEqual("/", am.read_map(self.ctx)["screens"]["watchlist"]["route"])

    def test_a_drop_never_undoes_a_merged_or_base_edit(self):
        am.set_screen(self.ctx, "watchlist", "t1", {"route": "/one", "purpose": "p1"})
        am.set_screen(self.ctx, "watchlist", "t2", {"route": "/two"})
        am.settle(self.ctx, "t2", merged=True)
        am.set_screen(self.ctx, "watchlist", "base", {"purpose": "from the code"})
        am.settle(self.ctx, "t1", merged=False)
        s = am.read_map(self.ctx)["screens"]["watchlist"]
        self.assertEqual(("/two", "from the code"), (s["route"], s["purpose"]))

    def test_gaps_are_worked_out(self):
        am.set_screen(self.ctx, "admin", "base", {"name": "Admin", "route": "/admin", "deliberate": "ops tool, D-3",
                                                   "states": {"phone": "broken"}, "state_notes": {"phone": "overflows"}})
        am.set_screen(self.ctx, "watchlist", "t1", {"purpose": "x"})
        am.set_screen(self.ctx, "watchlist", "t2", {"purpose": "y"})
        g = am.gaps(am.read_map(self.ctx))
        self.assertIn("Admin: phone broken (overflows)", g)
        self.assertIn("Watchlist: phone not checked, and t1, t2 are changing it", g)
        self.assertIn("Watchlist: changed by t1 and t2", g)
        self.assertFalse([x for x in g if x.startswith("Admin: reachable")])

    def test_bad_fields_and_states_are_refused(self):
        with self.assertRaises(am.Refused):
            am.parse_fields('{"since": "base"}')
        with self.assertRaises(am.Refused):
            am.set_screen(self.ctx, "x", "base", {"name": "X", "route": "/x", "states": {"phone": "fine"}})
        r = self.cli("set", "Bad Id", "--by", "base", "--json", json.dumps({"name": "B", "route": "/b"}))
        self.assertEqual(2, r.returncode, r.stderr)

    def test_rules_are_added_replaced_and_removed(self):
        r1 = am.add_rule(self.ctx, "billing", "Only owners see the Billing page.", "3740", ac="AC-1")
        r2 = am.add_rule(self.ctx, "billing", "Owners and accountants see it.", "3800", replaces=r1["id"])
        self.assertEqual(("billing-2", "Only owners see the Billing page."), (r2["id"], r2["was"]))
        self.assertIn("**billing-2** Owners and accountants see it. (was: Only owners", am.render_rules(self.ctx))
        am.remove_rule(self.ctx, "billing-2", "3900", "page removed")
        r3 = am.add_rule(self.ctx, "billing", "x", "4001")
        self.assertEqual("billing-3", r3["id"])
        self.assertEqual([], am.check(self.ctx))

    def test_cli_show_and_check(self):
        r = self.cli("show", "--full")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("| Watchlist (`watchlist`) | / | start screen |", r.stdout)
        self.assertEqual("ok", self.cli("check").stdout.strip())


class MergedSettlesTheMap(unittest.TestCase):
    def test_merging_a_task_turns_its_rows_into_base_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = os.path.join(tmp, "_h0_context")
            os.makedirs(os.path.join(ctx, "project"))
            d = h0_tlife.create(ctx, "3324-block", "change", title="Block", issue=3324, lane="full")
            am.set_screen(ctx, "block", "3324-block", {"name": "Block", "route": "/block"})
            h0_tlife.gh_stage(d, "merged", commit="1e630ef0000")
            self.assertEqual("base", am.read_map(ctx)["screens"]["block"]["since"])

    def test_dropping_a_task_takes_its_app_map_edits_away(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = os.path.join(tmp, "_h0_context")
            os.makedirs(os.path.join(ctx, "project"))
            am.set_screen(ctx, "settings", "base", {"name": "Settings", "route": "/settings"})
            d = h0_tlife.create(ctx, "4002-move", "change", title="Move", issue=4002, lane="full")
            am.set_screen(ctx, "settings", "4002-move", {"route": "/account/settings"})
            am.set_screen(ctx, "account", "4002-move", {"name": "Account", "route": "/account"})
            h0_tlife.drop(d, "issue closed")
            self.assertEqual({"settings": {"name": "Settings", "route": "/settings", "since": "base"}},
                             am.read_map(ctx)["screens"])

    def test_dropping_a_task_with_a_broken_app_map_still_drops_the_task_and_names_the_map_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = os.path.join(tmp, "_h0_context")
            os.makedirs(os.path.join(ctx, "project"))
            am.set_screen(ctx, "settings", "base", {"name": "Settings", "route": "/settings"})
            d = h0_tlife.create(ctx, "4002-move", "change", title="Move", issue=4002, lane="full")
            am.set_screen(ctx, "settings", "4002-move", {"route": "/account/settings"})
            with open(am.map_path(ctx), "w", encoding="utf-8") as f:
                f.write("screens: [")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                task = h0_tlife.drop(d, "issue closed")
            self.assertEqual(("done", "issue closed"), (task["status"], task["dropped"]))
            self.assertIn("app map not settled", err.getvalue())


if __name__ == "__main__":
    unittest.main()
