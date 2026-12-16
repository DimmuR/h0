import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_tlife
import review_prep

PROFILE = """# Project profile

```yaml
worktrees:
  root: /wt
database:
  forbidden: [prod]
paths:
  frontend: ["web/**"]
resources:
  heavy_mem: 4G
  max_subagents: 3
  heavy_timeout: 600
review:
  hunter_min_lines: 3
facts_runs:
  - {match: ["api/tests/*test_*.py"], name: api, cmd: "pytest -q {files}", rel: api, parse: pytest}
```
"""

SHOP = "def total(items):\n    return sum(items)\n\n\ndef count(items):\n    return len(items)\n"


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.repo = root / "repo"
        (self.repo / "api" / "tests").mkdir(parents=True)
        (self.repo / "web").mkdir()
        sh(root, "init", "-q", str(self.repo))
        sh(self.repo, "config", "user.email", "t@t")
        sh(self.repo, "config", "user.name", "t")
        (self.repo / "api" / "shop.py").write_text(SHOP, encoding="utf-8")
        sh(self.repo, "add", ".")
        sh(self.repo, "commit", "-qm", "base")
        self.base = sh(self.repo, "rev-parse", "HEAD")
        (self.repo / "api" / "shop.py").write_text(SHOP.replace("sum(items)", "sum(i for i in items if i > 0)"),
                                                   encoding="utf-8")
        (self.repo / "api" / "tests" / "test_shop.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
        (self.repo / "web" / "page.vue").write_text("<template/>\n", encoding="utf-8")
        (self.repo / "notes.txt").write_text("x\n", encoding="utf-8")
        sh(self.repo, "add", ".")
        sh(self.repo, "commit", "-qm", "fix: skip negative items", "-m", "Refunds came in negative.")
        self.head = sh(self.repo, "rev-parse", "HEAD")
        self.ctx = root / "_h0_context"
        (self.ctx / "project").mkdir(parents=True)
        self.profile = self.ctx / "project" / "profile.md"
        self.profile.write_text(PROFILE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = review_prep.main(list(argv))
        return rc, out.getvalue(), err.getvalue()


class TestBundle(Case):
    def test_holds_the_commit_message_the_whole_function_and_the_tests(self):
        text = review_prep.bundle(str(self.repo), self.base, self.head, 3000)
        self.assertIn("Refunds came in negative.", text)
        self.assertIn(" def total(items):", text)
        self.assertIn("+def test_x():", text)
        self.assertLess(text.index("non-test files"), text.index("test files\n"))

    def test_over_the_limit_lists_files_by_path(self):
        text = review_prep.bundle(str(self.repo), self.base, self.head, 25)
        self.assertIn("## Not included", text)
        self.assertIn(f"`git show {self.head[:12]}:api/tests/test_shop.py`", text)

    def test_files_with_a_space_or_an_accent_in_the_name_show_their_diff(self):
        for name in ("my shop.py", "naïve.py"):
            (self.repo / "api" / name).write_text("x = 1\n", encoding="utf-8")
        sh(self.repo, "add", ".")
        sh(self.repo, "commit", "-qm", "odd names")
        text = review_prep.bundle(str(self.repo), self.head, sh(self.repo, "rev-parse", "HEAD"), 3000)
        self.assertIn("diff --git a/api/my shop.py", text)
        self.assertIn("diff --git a/api/naïve.py", text)


class TestFactsPlan(Case):
    def test_matched_tests_get_a_head_and_a_base_run(self):
        plan, unmatched = review_prep.facts_plan(str(self.repo), self.head, self.base, "/out", str(self.profile))
        self.assertEqual([("api-head", "head"), ("api-base", "base")], [(r["name"], r["tree"]) for r in plan["runs"]])
        self.assertEqual("pytest -q tests/test_shop.py", plan["runs"][0]["cmd"])
        self.assertEqual([], unmatched)

    def test_tests_with_a_space_or_an_accent_in_the_name_run_as_one_quoted_word(self):
        for name in ("test_my shop.py", "test_café.py"):
            (self.repo / "api" / "tests" / name).write_text("def test_y():\n    pass\n", encoding="utf-8")
        sh(self.repo, "add", ".")
        sh(self.repo, "commit", "-qm", "odd names")
        head = sh(self.repo, "rev-parse", "HEAD")
        plan, unmatched = review_prep.facts_plan(str(self.repo), head, self.base, "/out", str(self.profile))
        self.assertEqual("pytest -q 'tests/test_café.py' 'tests/test_my shop.py' tests/test_shop.py",
                         plan["runs"][0]["cmd"])
        self.assertEqual([], unmatched)

    def test_no_facts_runs_means_by_hand(self):
        self.profile.write_text("# none\n", encoding="utf-8")
        rc, _, err = self.run_main("facts-plan", "--worktree", str(self.repo), "--head", self.head, "--base", self.base,
                                   "--out", str(self.ctx / "f"), "--profile", str(self.profile))
        self.assertEqual(3, rc)
        self.assertIn("by hand", err)


class TestPlan(Case):
    def test_frontend_and_hunter_from_the_diff(self):
        lines = review_prep.review_plan(str(self.repo), self.base, self.head, review_prep.load_profile(self.profile))
        self.assertEqual("frontend: yes", lines[0])
        self.assertTrue(lines[1].startswith("hunter: yes"), lines[1])

    def test_no_hunter_without_room_beside_the_reviewers(self):
        conf = review_prep.load_profile(self.profile)
        conf["resources"]["max_subagents"] = 2
        lines = review_prep.review_plan(str(self.repo), self.base, self.head, conf)
        self.assertTrue(lines[1].startswith("hunter: no"), lines[1])
        self.assertIn("no room", lines[1])


class TestPrompts(Case):
    def prompts(self, *extra):
        raw = pathlib.Path(self.tmp.name, "raw")
        rc, out, err = self.run_main("prompts", "--raw", str(raw), "--roles", ",".join(review_prep.ROLES),
                                     "--head", self.head, "--base", self.base, "--run", "r1", "--ctx", str(self.ctx),
                                     "--set", "WORRIES=- money: Totals go wrong", "--set", "CHANGE=/raw/change.md", *extra)
        return rc, err, {r: (raw / "prompts" / f"{r}.md").read_text(encoding="utf-8") for r in review_prep.ROLES}

    def test_pr_mode_fills_every_placeholder(self):
        rc, err, texts = self.prompts("--pr", "7", "--flag", "prepared", "--set", "DIS_DB=d1", "--set", "RPR_DB=d2")
        self.assertEqual(0, rc, err)
        dis = texts["disbelieve"]
        self.assertIn("You are part of an h0 review run on PR #7", dis)
        self.assertIn("worktree=/wt/review-7-dis", dis)
        self.assertIn("db=d1", dis)
        self.assertNotIn("{if", dis)
        self.assertNotIn("read its task.md", dis)
        self.assertIn("Reports: report.md", dis)
        self.assertNotIn("Reports: report.md", texts["dupe-sweep"])
        self.assertIn("H0_CAP_MEM=4G", dis)
        w1, w2 = texts["worries"], texts["worries-2"]
        self.assertIn("write only under", w1)
        self.assertIn("/worries/", w1)
        self.assertIn("/worries-2/", w2)
        self.assertIn("- money: Totals go wrong", w2)
        self.assertIn("PR author's words", w1)
        self.assertIn("Reports: report.md", w1)
        self.assertNotIn("You are part of an h0", w1)

    def test_pr_re_review_gets_its_own_worktrees(self):
        rc, err, texts = self.prompts("--pr", "7", "--round", "2", "--set", "DIS_DB=d1", "--set", "RPR_DB=d2")
        self.assertEqual(0, rc, err)
        self.assertIn("worktree=/wt/review-7-r2-dis", texts["disbelieve"])
        self.assertIn("worktree=/wt/review-7-r2-ui", texts["disbelieve-ui"])

    def test_task_mode_round_two_says_where_to_focus(self):
        h0_tlife.create(str(self.ctx), "7-shop", "change", title="Shop", lane="lean")
        rc, err, texts = self.prompts("--task", "7-shop", "--round", "2", "--set", "FOCUS=the fix commit",
                                      "--set", "RED_LINES=shop.py:2", "--set", "DIS_DB=d1", "--set", "RPR_DB=d2")
        self.assertEqual(0, rc, err)
        self.assertIn("Focus first on the fix commit", texts["disbelieve"])
        self.assertIn("/wt/h0-7-shop-r2-dis", texts["disbelieve"])
        self.assertIn("ledger.md", texts["project-review"])

    def test_a_missing_value_is_named(self):
        rc, err, _ = self.prompts("--pr", "7")
        self.assertEqual(1, rc)
        self.assertIn("<DIS_DB>", err)

    def test_nested_conditions(self):
        self.assertEqual("a b c", review_prep.resolve("a {if x: b{if y: z} }c", {"x"}))
        self.assertEqual("a c", review_prep.resolve("a {if q: b{if y: z} }c", {"x"}))


class TestSkeleton(Case):
    def test_rows_of_every_reviewer_in_one_table_with_near_duplicates(self):
        raw = pathlib.Path(self.tmp.name, "raw")
        for who, rows in (("disbelieve", ["| P-1 | major | api/shop.py:2 | negative refund lost |"]),
                          ("project-review", ["| P-2 | minor | `api/shop.py:9` | name misleads |",
                                              "| P-3 | minor | web/page.vue:1 | no empty state |"])):
            (raw / who).mkdir(parents=True)
            (raw / who / "report.md").write_text("| id | severity | location | one line |\n| --- | --- | --- | --- |\n"
                                                 + "\n".join(rows) + "\n", encoding="utf-8")
        (raw / "facts").mkdir()
        (raw / "facts" / "facts.json").write_text(json.dumps({"runs": [{"name": "api-head", "rc": 0}]}),
                                                  encoding="utf-8")
        text, n = review_prep.skeleton(raw, self.head, self.base)
        self.assertEqual(3, n)
        self.assertIn("| P-1 | disbelieve | major | api/shop.py:2 | negative refund lost | P-2 |", text)
        self.assertIn("api-head rc 0", text)
        self.assertIn("## Dismissed", text)


class TestUiStack(Case):
    def test_worktree_and_stack_are_made_and_recorded(self):
        stack = pathlib.Path(self.tmp.name, "stack.sh")
        stack.write_text("#!/bin/sh\necho FE=http://localhost:3101\necho BE=http://localhost:8101\necho SHA=x\n",
                         encoding="utf-8")
        stack.chmod(0o755)
        setup = pathlib.Path(self.tmp.name, "setup.sh")
        setup.write_text("#!/bin/sh\necho DATABASE=$2\necho CACHE_INDEX=27\n", encoding="utf-8")
        setup.chmod(0o755)
        self.profile.write_text(PROFILE.replace("worktrees:\n", f"stack:\n  script: {stack}\nworktrees:\n  setup: {setup}\n"),
                                encoding="utf-8")
        wt, out, man = (pathlib.Path(self.tmp.name, n) for n in ("ui-wt", "raw/ui-stack", "raw/created.txt"))
        out.parent.mkdir()
        rc, _, _ = self.run_main("ui-stack", "--main", str(self.repo), "--worktree", str(wt), "--head", self.head,
                                 "--db", "db_ui", "--run", "r1", "--name", "dui-7", "--out", str(out), "--man", str(man),
                                 "--profile", str(self.profile))
        self.assertEqual(0, rc)
        env = pathlib.Path(f"{out}.env").read_text(encoding="utf-8")
        self.assertIn("FE=http://localhost:3101", env)
        self.assertIn("rc=0", env)
        self.assertTrue(pathlib.Path(f"{out}.done").exists())
        self.assertEqual(f"worktree\t{wt}\ndb\tdb_ui\ncache\t27\nstack\tdui-7\n", man.read_text(encoding="utf-8"))
        self.assertEqual(self.head, sh(wt, "rev-parse", "HEAD"))

    def test_an_existing_worktree_is_refused_untouched(self):
        wt, out, man = (pathlib.Path(self.tmp.name, n) for n in ("ui-wt", "raw/ui-stack", "raw/created.txt"))
        wt.mkdir()
        out.parent.mkdir()
        rc, _, _ = self.run_main("ui-stack", "--main", str(self.repo), "--worktree", str(wt), "--head", self.head,
                                 "--db", "db_ui", "--run", "r1", "--name", "dui-7", "--out", str(out), "--man", str(man),
                                 "--profile", str(self.profile))
        self.assertEqual(1, rc)
        self.assertIn("rc=worktree exists", pathlib.Path(f"{out}.env").read_text(encoding="utf-8"))
        self.assertFalse(man.exists())


if __name__ == "__main__":
    unittest.main()
