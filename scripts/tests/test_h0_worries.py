import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_worries as hw

CLI = os.path.join(SCRIPTS, "h0_worries.py")
TODAY = datetime.date(2026, 11, 16)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "app")
        self.ctx = os.path.join(self.repo, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "T")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T12:00:00"
        return subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True, check=True, env=env)

    def commit(self, subject, files, date="2026-11-01"):
        for name, text in files.items():
            write(os.path.join(self.repo, name), text)
        self.git("add", *files)
        self.git("commit", "-q", "-m", subject, date=date)

    def case(self, pr, comments):
        write(os.path.join(self.ctx, "bench", "reviews", "cases", str(pr), "case.json"),
              json.dumps({"pr": pr, "title": f"PR {pr}", "comments": comments}))

    def comment(self, body, kind, sev="S", path="api/views.py", day="2026-11-10", reviewer="maint"):
        return {"body": body, "path": path, "line": 12, "reviewer": reviewer, "created_at": f"{day}T10:00:00Z",
                "label": {"kind": kind, "sev": sev, "gist": body}}

    def build(self, today=TODAY):
        return hw.build(self.ctx, today=today)

    def by_key(self, entries):
        return {w["key"]: w for w in entries}


class TestParse(unittest.TestCase):
    def test_the_seed_list_has_every_general_worry(self):
        keys = [w["key"] for w in hw.load_seed()]
        for k in ("access", "data-loss", "migrations", "numbers", "outside", "concurrency", "screens"):
            self.assertIn(k, keys)

    def test_the_example_in_the_template_is_not_a_seed(self):
        seeds = hw.load_seed()
        self.assertFalse(any("backend/src/app/api" in p for w in seeds for p in w["paths"]))

    def test_render_then_parse_keeps_every_field(self):
        entry = {"key": "access", "title": "Someone sees what isn't theirs", "undo": "hard: seen can't be unseen",
                 "fix": "easy: a guard", "paths": ["api/**", "**/permission*"], "words": ["permission", "403"],
                 "seen": "3 review comments", "by": "user",
                 "evidence": ['"Check the owner" (review #1, maint, 2026-11-10, api/views.py:12)']}
        back = hw.parse(hw.render([entry], {"project": "p", "today": "2026-11-16", "counts": {}, "prs": 0,
                                            "thin": False}))[0]
        for k in ("key", "title", "undo", "fix", "paths", "words", "seen", "by", "evidence"):
            self.assertEqual(back[k], entry[k], k)

    def test_every_seed_says_how_hard_undo_and_fix_are(self):
        for w in hw.load_seed():
            self.assertRegex(w["undo"], r"^(easy|hard)\b", w["key"])
            self.assertRegex(w["fix"], r"^(easy|hard)\b", w["key"])

    def test_an_old_file_without_undo_and_fix_takes_the_seeds(self):
        with tempfile.TemporaryDirectory() as ctx:
            write(os.path.join(ctx, "project", "worries.md"), "# Worries\n\n## migrations: x\nweight: high\nwords: m\n")
            w = hw.load(ctx)[0][0]
            self.assertTrue(w["undo"].startswith("hard"))


class TestMatch(unittest.TestCase):
    W = [{"key": "access", "title": "a", "undo": "hard: x", "fix": "easy: y", "paths": ["api/**"],
          "words": ["permission", "owner", "403"]},
         {"key": "numbers", "title": "n", "undo": "hard: x", "fix": "easy: y", "paths": [], "words": ["sum", "balance"]},
         {"key": "screens", "title": "s", "undo": "easy: x", "fix": "easy: y", "paths": ["web/**"], "words": ["button"]},
         {"key": "migrations", "title": "m", "undo": "hard: x", "fix": "hard: y", "paths": ["**/migrations/**"],
          "words": ["migration"]}]

    def keys(self, paths, text):
        return [w["key"] for w in hw.match(self.W, paths, text)["worries"]]

    def test_matching_lists_the_touched_worries_with_undo_and_fix_and_rates_nothing(self):
        r = hw.match(self.W, ["api/views.py"], "AC-1: a non-owner gets 403")
        self.assertEqual(r["worries"][0]["key"], "access")
        self.assertEqual((r["worries"][0]["undo"], r["worries"][0]["fix"]), ("hard: x", "easy: y"))
        self.assertNotIn("level", r)
        self.assertIn("owner", r["why"])

    def test_place_alone_counts_and_nothing_touched_is_empty(self):
        self.assertEqual(self.keys(["api/views.py"], "AC-1: the list is sorted by name"), ["access"])
        self.assertEqual(self.keys(["docs/readme.md"], "AC-1: the docs say how to start"), [])

    def test_short_words_match_whole_words_and_long_ones_their_endings(self):
        self.assertEqual(self.keys([], "AC-1: the summary shows the name"), [])
        self.assertEqual(self.keys([], "AC-1: the sum of the rows"), ["numbers"])
        self.assertEqual(self.keys([], "AC-1: balances add up"), ["numbers"])

    def test_a_telling_path_counts_as_words(self):
        r = hw.match(self.W, ["app/db/migrations/0012_add.py"], "AC-1: a new field")
        self.assertEqual(r["worries"][0]["key"], "migrations")
        self.assertEqual(r["worries"][0]["place"], ["app/db/migrations/0012_add.py"])

    def test_an_area_that_holds_the_worry_counts_as_its_place(self):
        w = [{"key": "access", "title": "a", "undo": "", "fix": "", "paths": ["backend/src/app/api/views/**"], "words": []}]
        self.assertEqual(len(hw.match(w, ["backend/src/app"], "")["worries"]), 1)
        self.assertEqual(hw.match(w, ["backend"], "")["worries"], [])


class TestBuild(Project):
    def history(self):
        self.commit("feat: start", {"api/views.py": "x\n", "api/permissions.py": "p\n", "web/List.vue": "v\n",
                                    "core/money.py": "m\n"}, date="2026-01-05")
        self.commit("fix: hide private templates from non-members", {"api/permissions.py": "p2\n"}, date="2026-10-01")
        self.commit("fix(api): check the owner before delete", {"api/views.py": "x2\n"}, date="2026-10-20")
        self.commit("fix: round the total balance to cents", {"core/money.py": "m2\n"}, date="2026-11-02")
        self.commit("Revert \"show the export button\"", {"web/List.vue": "v2\n"}, date="2026-09-10")
        self.commit("fix(x): Round 1 review fixes", {"web/List.vue": "v3\n"}, date="2026-11-03")
        self.case(3312, [self.comment("This lists templates of every workspace. Only the owner may see them.",
                                      "security"),
                         self.comment("Thanks!", "style"),
                         self.comment("Nice. The button label is cut on phones.", "ux", path="web/List.vue"),
                         self.comment("Does this check the permission of the member?", "question", sev="m")])
        write(os.path.join(self.ctx, "work", "w", "tasks", "t1", "task.json"), json.dumps({"areas": ["core"]}))
        write(os.path.join(self.ctx, "work", "w", "tasks", "t1", "notes.jsonl"),
              json.dumps({"at": "2026-11-12T10:00:00", "minutes": 5, "bugs": 1,
                          "text": "the balance was off by one cent after a fee"}) + "\n"
              + json.dumps({"at": "2026-11-12T11:00:00", "minutes": 3, "bugs": 0, "text": "fine"}) + "\n")
        write(os.path.join(self.ctx, "project", "lessons.md"),
              "# Lessons\n\n## 2026-10 — access checks live in one place\n\n- **Problem**: a permission check "
              "missed the token path, so a member saw private rows.\n- **Applies to**: `api/permissions.py`\n")
        write(os.path.join(self.ctx, "work", "w", "roadmap.md"),
              "### T-01: export\nRyzyko: zewnętrzne źródła blokują skrypty, timeout przy imporcie.\n")

    def test_each_signal_feeds_its_worry_with_evidence_and_place(self):
        self.history()
        entries, meta = self.build()
        w = self.by_key(entries)
        self.assertTrue(w["access"]["undo"].startswith("hard"))
        self.assertIn("api/**", w["access"]["paths"])
        self.assertTrue(w["access"]["evidence"][0].startswith('"Only the owner may see them."')
                        or w["access"]["evidence"][0].startswith('"This lists templates'))
        self.assertIn("review #3312", w["access"]["evidence"][0])
        self.assertIn("2 review comments", w["access"]["seen"])
        self.assertIn("2 fix commits", w["access"]["seen"])
        self.assertIn("1 lesson", w["access"]["seen"])
        self.assertIn("numbers", w)
        self.assertIn("bug note", w["numbers"]["seen"])
        self.assertIn("core/**", w["numbers"]["paths"])
        self.assertIn("1 revert", w["screens"]["seen"])
        self.assertIn('"The button label is cut on phones."', w["screens"]["evidence"][0])
        self.assertIn("outside", w)
        self.assertIn("risk line, work/w/roadmap.md", w["outside"]["evidence"][0])
        self.assertEqual(meta["counts"]["fix"], 3)

    def test_traced_bugs_feed_their_class_or_a_seed_and_classes_become_worries(self):
        self.history()
        write(os.path.join(self.ctx, "bench", "bugs", "traced.json"), json.dumps({
            "classes": [{"key": "approved-differs", "title": "What someone approves isn't what runs",
                         "undo": "hard: the action already ran", "fix": "easy: show the full payload",
                         "paths": ["api/**"], "words": ["approve", "approval"]}],
            "bugs": [{"what": "The approver sees a cut-down copy of the arguments.", "class": "approved-differs",
                      "severity": "medium", "day": "2026-11-20", "introduced_by": "#3664", "fixed_by": "#3900",
                      "paths": ["api/views.py"]},
                     {"what": "A member sees private rows of another workspace through a token.",
                      "severity": "high", "day": "2026-11-21", "paths": ["api/permissions.py"]}]}))
        entries, meta = self.build()
        w = self.by_key(entries)
        self.assertEqual(w["approved-differs"]["undo"], "hard: the action already ran")
        self.assertIn("1 traced production bug", w["approved-differs"]["seen"])
        self.assertIn("api/**", w["approved-differs"]["paths"])
        self.assertIn("from #3664, fixed in #3900", w["approved-differs"]["evidence"][0])
        self.assertIn("1 traced production bug", w["access"]["seen"])
        self.assertEqual(meta["counts"]["bug"], 2)
        self.assertIn("2 traced production bugs", hw.render(entries, meta))
        self.assertEqual(hw.match(entries, [], "the approval card")["worries"][0]["key"], "approved-differs")

    def test_h0s_own_review_fix_commits_and_thanks_are_not_signals(self):
        self.history()
        entries, meta = self.build()
        self.assertEqual(meta["counts"].get("revert"), 1)
        self.assertFalse(any("Round 1" in e for w in entries for e in w["evidence"]))
        self.assertFalse(any("Thanks" in e for w in entries for e in w["evidence"]))

    def test_recent_signals_weigh_more(self):
        self.history()
        now = self.by_key(self.build()[0])["access"]["score"]
        later = self.by_key(self.build(today=datetime.date(2027, 6, 1))[0])
        self.assertLess(later.get("access", {"score": 0})["score"], now)

    def test_the_same_inputs_give_the_same_file(self):
        self.history()
        a = hw.render(*self.build())
        b = hw.render(*self.build())
        self.assertEqual(a, b)

    def test_a_project_without_history_gets_the_seeds_the_repo_shows(self):
        self.commit("feat: start", {"db/migrations/0001_init.sql": "create table t (amount numeric);\n",
                                    "src/app.py": "import requests\nrequests.get('https://x')\n"})
        w = self.by_key(self.build()[0])
        self.assertTrue(w["migrations"]["undo"].startswith("hard"))
        self.assertIn("**/migrations/**", w["migrations"]["paths"])
        self.assertIn("detected: db/migrations/0001_init.sql", w["migrations"]["evidence"])
        self.assertIn("outside", w)
        self.assertIn("src/**", w["outside"]["paths"])
        self.assertNotIn("access", w)

    def test_docs_and_data_files_do_not_seed_worries(self):
        self.commit("feat: start", {"docs/evidence.json": '{"permission": "admin", "amount": 3}\n',
                                    "README.md": "Calls requests.get on a webhook.\n",
                                    "LICENSE": "Permission is hereby granted, free of charge\n",
                                    ".github/workflows/ci.yml": "permissions:\n  contents: read\n",
                                    "src/lib.py": "def slug(text):\n    return text.lower()\n"})
        w = self.by_key(self.build()[0])
        for key in ("access", "numbers", "outside", "screens"):
            self.assertNotIn(key, w)

    def test_a_library_gets_library_seeds_and_no_app_seeds(self):
        write(os.path.join(self.ctx, "project", "profile.md"), "```yaml\nproject: p\nships: [library]\n```\n")
        self.commit("feat: start", {"src/money.py": "from decimal import Decimal\nprice = Decimal(1)\n"})
        w = self.by_key(self.build()[0])
        self.assertNotIn("numbers", w)
        self.assertEqual({"api-contract", "release"}, {"api-contract", "release"} & set(w))
        self.assertIn("profile: ships library", w["release"]["evidence"])
        self.assertTrue(w["release"]["undo"].startswith("hard"))

    def test_an_app_and_library_gets_both_and_an_app_alone_no_library_seeds(self):
        self.commit("feat: start", {"src/money.py": "price = Decimal(1)\n"})
        self.assertNotIn("release", self.by_key(self.build()[0]))
        write(os.path.join(self.ctx, "project", "profile.md"), "```yaml\nproject: p\nships: [app, library]\n```\n")
        w = self.by_key(self.build()[0])
        self.assertIn("numbers", w)
        self.assertIn("release", w)

    def test_the_users_own_entries_survive_a_refresh(self):
        self.history()
        write(os.path.join(self.ctx, "project", "worries.md"),
              "# Worries\n\n## access: My own words\nundo: easy: mine\nwords: secret\nby: user\n\n"
              "## old: Gone now\nwords: x\nby: h0\n")
        built, _ = self.build()
        merged = hw.merge(built, hw.load(self.ctx)[0])
        w = self.by_key(merged)
        self.assertEqual(w["access"]["title"], "My own words")
        self.assertNotIn("old", w)
        lines = hw.changes(hw.load(self.ctx)[0], merged)
        self.assertIn("dropped: old: Gone now", lines)
        self.assertTrue(any(x.startswith("new: numbers") for x in lines))


class TestCli(Project):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, *args], capture_output=True, text=True, check=False)

    def test_build_prints_and_writes_only_where_told(self):
        self.commit("feat: start", {"db/migrations/0001_init.sql": "x\n"})
        r = self.run_cli("build", self.ctx, "--today", "2026-11-16")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## migrations:", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "project", "worries.md")))
        out = os.path.join(self.tmp.name, "dry", "worries.md")
        r = self.run_cli("build", self.ctx, "--today", "2026-11-16", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(read(out), self.run_cli("build", self.ctx, "--today", "2026-11-16").stdout)
        self.assertEqual(os.listdir(os.path.dirname(out)), ["worries.md"])
        r = self.run_cli("build", self.ctx, "--today", "2026-11-16", "--write")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, "project", "worries.md")))
        r = self.run_cli("match", self.ctx, "--paths", "db/migrations/0002.sql", "--text", "AC-1: x")
        self.assertTrue(r.stdout.startswith("touches migrations"), r.stdout)

    def test_changes_prints_nothing_for_the_same_file(self):
        self.commit("feat: start", {"db/migrations/0001_init.sql": "x\n"})
        out = os.path.join(self.tmp.name, "w.md")
        self.run_cli("build", self.ctx, "--today", "2026-11-16", "--out", out)
        r = self.run_cli("changes", out, out)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_write_keeps_every_line_of_the_users_own_entry(self):
        mine = ("## payroll: Payroll runs twice for one month\n"
                "undo: medium: money already left the account\n"
                "fix: hard: needs manual reconciliation with the bank\n"
                "paths: `billing/**`\nwords: payroll, payout\nby: user\n"
                "Only on the 1st when the cron overlaps the deploy; ask Ana before touching billing/cron.py.\n"
                "```\nnote: kept\n```\n")
        path = os.path.join(self.ctx, "project", "worries.md")
        write(path, "# Worries: x\n\n" + mine)
        r = self.run_cli("build", self.ctx, "--today", "2026-11-16", "--write")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(mine, read(path))
        r = self.run_cli("build", self.ctx, "--today", "2026-11-16", "--write")
        self.assertEqual(read(path).count("## payroll:"), 1)
        self.assertIn(mine, read(path))

    def test_a_bad_date_is_a_usage_error(self):
        self.assertEqual(self.run_cli("build", self.ctx, "--today", "16.11").returncode, 2)


if __name__ == "__main__":
    unittest.main()
