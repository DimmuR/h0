import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_resources as hr
import h0_tbase
import h0_tlife
import h0_tview

CLI = os.path.join(SCRIPTS, "h0-resources.py")

FAKE_SETUP = """#!/usr/bin/env bash
echo "$*" >> {tmp}/setup-calls.txt
echo CACHE_INDEX=5
[ -f {tmp}/setup-fails ] && {{ echo "step db failed" >&2; exit 4; }}
echo DATABASE=$2
"""

FAKE_STACK = """#!/usr/bin/env bash
echo "$*" >> {tmp}/stack-calls.txt
case $1 in
  start) [ -f {tmp}/stack-oom ] && exit 3; echo FE=http://localhost:3100; echo BE=http://localhost:8100; echo SHA=x ;;
esac
"""

PROFILE = """# profile

```yaml
project: fake
default_base: develop
worktrees:
  root: {tmp}/wt
  setup: <CTX>/project/scripts/setup.sh
database:
  name_pattern: "fake_h0_<SLUG>_<TS>"
  max_length: 40
  drop: echo <DB> >> {tmp}/dropped.txt
  forbidden: [fake]
cache:
  flush: echo {{index}} >> {tmp}/flushed.txt
stack:
  script: <CTX>/project/scripts/stack.sh
```
"""


def sh(*args, cwd):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class ResourcesCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self.tmpdir.name)
        self.main = os.path.join(self.tmp, "main")
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "develop", cwd=self.main)
        sh("git", "config", "user.email", "t@example.test", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        with open(os.path.join(self.main, "a.txt"), "w", encoding="utf-8") as f:
            f.write("a\n")
        sh("git", "add", "a.txt", cwd=self.main)
        sh("git", "commit", "-q", "-m", "a", cwd=self.main)
        self.base = sh("git", "rev-parse", "HEAD", cwd=self.main)
        with open(os.path.join(self.main, ".git", "info", "exclude"), "a", encoding="utf-8") as f:
            f.write("/_h0_context\n")
        self.ctx = os.path.join(self.main, "_h0_context")
        scripts = os.path.join(self.ctx, "project", "scripts")
        os.makedirs(scripts)
        for name, text in (("setup.sh", FAKE_SETUP), ("stack.sh", FAKE_STACK)):
            path = os.path.join(scripts, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.format(tmp=self.tmp))
            os.chmod(path, 0o755)
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write(PROFILE.format(tmp=self.tmp))
        self.env = {"H0_STACK_SLOTS": os.path.join(self.tmp, "slots")}
        self.old_env = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.d = h0_tlife.create(self.ctx, "3324-block", "change", title="Block", issue=3324, lane="full")

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmpdir.cleanup()

    def lines(self, name):
        path = os.path.join(self.tmp, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()

    def manifest(self):
        with open(os.path.join(self.d, "created.txt"), encoding="utf-8") as f:
            return f.read().splitlines()

    def resources(self, d=None):
        return h0_tbase.load(d or self.d)["resources"]

    def set_status(self, status, d=None):
        with h0_tbase.editing(d or self.d) as task:
            task["status"] = status

    def write_profile(self, text):
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_a_project_without_a_database_needs_no_pattern_and_no_setup(self):
        self.write_profile(f"# profile\n\n```yaml\ndefault_base: develop\nworktrees:\n  root: {self.tmp}/wt\n```\n")
        self.assertEqual([], hr.check(self.ctx, "3324-block"))
        out = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(("created", None), (out["ACTION"], out["DB"]))
        self.assertTrue(self.resources()["set_up"])
        self.assertEqual("reused", hr.ensure(self.ctx, "3324-block")["ACTION"])
        self.assertEqual([], self.lines("setup-calls.txt"))

    def test_check_names_what_ensure_would_refuse(self):
        self.assertEqual([], hr.check(self.ctx, "3324-block"))
        self.write_profile("# profile\n\n```yaml\ndatabase:\n  name_pattern: \"x_<SLUG>\"\n```\n")
        self.assertEqual(["the profile has no worktrees.root",
                          "the profile has a database.name_pattern but no worktrees.setup to create it"],
                         hr.check(self.ctx, "3324-block"))

    def test_first_ensure_creates_everything_under_the_task_names(self):
        out = hr.ensure(self.ctx, "3324-block", envs=["FEATURE_FLAGS=x"])
        wt = os.path.join(self.tmp, "wt", "h0-3324-block")
        self.assertEqual((out["WT"], out["BRANCH"], out["ACTION"]), (wt, "h0/3324-block", "created"))
        self.assertRegex(out["DB"], r"^fake_h0_3324_block_\d{12}$")
        self.assertEqual(sh("git", "rev-parse", "h0/3324-block", cwd=self.main), self.base)
        self.assertEqual(os.readlink(os.path.join(wt, "_h0_context")), self.ctx)
        self.assertEqual(sh("git", "config", "extensions.worktreeConfig", cwd=wt), "true")
        self.assertTrue(sh("git", "config", "--worktree", "core.hooksPath", cwd=wt))
        self.assertEqual(self.lines("setup-calls.txt"), [f"{wt} {out['DB']} h0-3324-block FEATURE_FLAGS=x"])
        res = self.resources()
        self.assertEqual((res["worktree"], res["branch"], res["db"], res["base_sha"], res["head_sha"]),
                         (wt, "h0/3324-block", out["DB"], self.base, self.base))
        self.assertEqual(self.manifest()[0], f"main: {self.main}")
        self.assertEqual(self.manifest()[2:], ["product\th0/3324-block", f"worktree\t{wt}", f"db\t{out['DB']}",
                                               "cache\t5"])
        env = dict(line.split("=", 1) for line in h0_tview.env_lines(self.ctx, self.d).splitlines())
        self.assertEqual((env["WT"], env["BRANCH"], env["DB"]), (wt, "h0/3324-block", out["DB"]))

    def test_second_ensure_reuses_without_setup(self):
        first = hr.ensure(self.ctx, "3324-block")
        manifest = self.manifest()
        second = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(second["ACTION"], "reused")
        self.assertEqual((second["WT"], second["DB"]), (first["WT"], first["DB"]))
        self.assertEqual(len(self.lines("setup-calls.txt")), 1)
        self.assertEqual(self.manifest(), manifest)

    def test_a_reused_database_is_migrated_when_the_branch_added_migrations(self):
        with open(os.path.join(self.ctx, "project", "profile.md"), encoding="utf-8") as f:
            text = f.read()
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write(text.replace("stack:\n", f"commands:\n  migrate: echo migrated >> {self.tmp}/migrate-calls.txt\n"
                                 "paths:\n  migrations: [\"**/migrations/*.py\"]\nstack:\n"))
        out = hr.ensure(self.ctx, "3324-block", stack=True)
        self.assertNotIn("migrated", out["ACTION"])
        self.assertEqual(self.lines("migrate-calls.txt"), [])
        for name, path in (("c.txt", "c.txt"), ("m.py", "app/migrations/0002_x.py")):
            full = os.path.join(out["WT"], path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write("x\n")
            sh("git", "add", path, cwd=out["WT"])
            sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", name, cwd=out["WT"])
            again = hr.ensure(self.ctx, "3324-block", stack=True)
            self.assertEqual("migrated" in again["ACTION"], name == "m.py", name)
        self.assertEqual(self.lines("migrate-calls.txt"), ["migrated"])
        self.assertNotIn("migrated", hr.ensure(self.ctx, "3324-block", stack=True)["ACTION"])

    def test_head_sha_follows_the_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        with open(os.path.join(out["WT"], "b.txt"), "w", encoding="utf-8") as f:
            f.write("b\n")
        sh("git", "add", "b.txt", cwd=out["WT"])
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "b", cwd=out["WT"])
        again = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(again["HEAD_SHA"], sh("git", "rev-parse", "HEAD", cwd=out["WT"]))
        self.assertEqual(again["BASE_SHA"], self.base)

    def test_failed_setup_is_retried_with_a_new_database(self):
        open(os.path.join(self.tmp, "setup-fails"), "w", encoding="utf-8").close()
        with self.assertRaises(hr.Refused) as cm:
            hr.ensure(self.ctx, "3324-block")
        self.assertIn("worktree setup failed", str(cm.exception))
        self.assertIsNone(self.resources()["db"])
        self.assertTrue(self.resources()["worktree"])
        failed_db = self.lines("setup-calls.txt")[0].split()[1]
        self.assertIn(f"db\t{failed_db}", self.manifest())
        os.unlink(os.path.join(self.tmp, "setup-fails"))
        out = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(out["ACTION"], "set up again (the last setup did not finish)")
        self.assertNotEqual(out["DB"], failed_db)
        self.assertEqual(self.resources()["db"], out["DB"])

    def test_worktree_gone_is_rebuilt_from_the_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        sh("git", "worktree", "remove", "--force", out["WT"], cwd=self.main)
        again = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(again["ACTION"], "rebuilt from the branch")
        self.assertTrue(os.path.isdir(again["WT"]))
        self.assertNotEqual(again["DB"], out["DB"])
        self.assertEqual(len(self.lines("setup-calls.txt")), 2)

    def test_a_worktree_folder_deleted_by_hand_is_rebuilt_from_the_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        subprocess.run(["rm", "-rf", out["WT"]], check=True)
        again = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(again["ACTION"], "rebuilt from the branch")
        self.assertTrue(os.path.isfile(os.path.join(again["WT"], "a.txt")))

    def test_a_worktree_root_with_placeholders_is_the_folder_the_watchdog_watches(self):
        self.write_profile(PROFILE.format(tmp=self.tmp).replace(f"{self.tmp}/wt", "<CTX>/wt"))
        out = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(out["WT"], os.path.join(self.ctx, "wt", "h0-3324-block"))
        self.assertTrue(os.path.isdir(out["WT"]))
        self.assertFalse(os.path.exists(os.path.join(self.main, "<CTX>")))
        with mock.patch.object(hr.h0_platform, "systemd_user", return_value=False), \
                mock.patch.object(hr, "start_background", side_effect=lambda c, u, s, env: env["H0_WATCHDOG_ROOT"]):
            self.assertEqual(hr.watchdog(self.ctx)["ACTION"], os.path.dirname(out["WT"]))
        self.write_profile(PROFILE.format(tmp=self.tmp).replace(f"{self.tmp}/wt", "<MAIN>-wt"))
        h0_tlife.create(self.ctx, "3400-x", "change")
        self.assertEqual(hr.ensure(self.ctx, "3400-x")["WT"], os.path.join(f"{self.main}-wt", "h0-3400-x"))

    def test_a_worktree_made_before_the_placeholders_were_filled_in_is_still_the_tasks_worktree(self):
        self.write_profile(PROFILE.format(tmp=self.tmp).replace(f"{self.tmp}/wt", "<CTX>/wt"))
        here = os.getcwd()
        os.chdir(self.main)
        self.addCleanup(os.chdir, here)
        with mock.patch.object(hr, "worktree_root", side_effect=lambda ctx, conf: hr.pget(conf, "worktrees", "root")):
            hr.ensure(self.ctx, "3324-block")
        os.chdir(self.tmp)
        old = os.path.join(self.main, "<CTX>", "wt", "h0-3324-block")
        out = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(out["WT"], old)
        self.assertIn(old, out["ACTION"])
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "wt", "h0-3324-block")))
        d = h0_tbase.task_dir(self.ctx, "3324-block")
        self.assertEqual(h0_tbase.load(d)["resources"]["worktree"], old)
        self.assertNotIn(os.path.join(self.ctx, "wt", "h0-3324-block"), hr.Manifest(d, self.main).values("worktree"))
        self.assertIn(old, hr.Manifest(d, self.main).values("worktree"))

    def test_a_branch_checked_out_in_another_worktree_is_refused_with_its_folder_and_nothing_recorded(self):
        h0_tlife.create(self.ctx, "3400-x", "change")
        elsewhere = os.path.join(self.tmp, "elsewhere")
        sh("git", "worktree", "add", "-q", "-b", "h0/3400-x", elsewhere, cwd=self.main)
        with self.assertRaisesRegex(hr.Refused, "checked out in .*elsewhere"):
            hr.ensure(self.ctx, "3400-x")
        self.assertEqual(hr.Manifest(h0_tbase.task_dir(self.ctx, "3400-x"), self.main).values("worktree"), set())

    def test_parent_task_branch_is_the_base(self):
        parent = h0_tlife.create(self.ctx, "3322-admin", "change", lane="full")
        pout = hr.ensure(self.ctx, "3322-admin")
        with open(os.path.join(pout["WT"], "p.txt"), "w", encoding="utf-8") as f:
            f.write("p\n")
        sh("git", "add", "p.txt", cwd=pout["WT"])
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "p", cwd=pout["WT"])
        phead = sh("git", "rev-parse", "HEAD", cwd=pout["WT"])
        h0_tlife.set_field(self.d, "parent", "3322-admin")
        out = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(out["BASE_SHA"], phead)
        self.assertTrue(parent)

    def test_explicit_base_and_parent_pr(self):
        out = hr.ensure(self.ctx, "3324-block", base="develop")
        self.assertEqual(out["BASE_SHA"], self.base)
        other = h0_tlife.create(self.ctx, "3400-x", "change")
        h0_tlife.set_field(other, "parent", "3399")
        sh("git", "update-ref", "refs/remotes/origin/feature-x", self.base, cwd=self.main)
        out = hr.ensure(self.ctx, "3400-x", gh=lambda main, pr: {"headRefName": "feature-x"})
        self.assertEqual(out["BASE_SHA"], self.base)

    def test_feedback_task_starts_from_its_change_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        with open(os.path.join(out["WT"], "c.txt"), "w", encoding="utf-8") as f:
            f.write("c\n")
        sh("git", "add", "c.txt", cwd=out["WT"])
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "c", cwd=out["WT"])
        head = sh("git", "rev-parse", "HEAD", cwd=out["WT"])
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        fout = hr.ensure(self.ctx, h0_tbase.load(fb)["id"])
        self.assertEqual(fout["BRANCH"], "h0/3324-block-fb1")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=fout["WT"]), head)
        self.assertEqual(fout["BASE_SHA"], out["BASE_SHA"])
        self.assertEqual(self.resources(fb)["start_sha"], head)

    def test_feedback_on_a_pr_starts_from_the_pr_head_and_reviews_against_its_base(self):
        out = hr.ensure(self.ctx, "3324-block")
        with open(os.path.join(out["WT"], "old.txt"), "w", encoding="utf-8") as f:
            f.write("old local\n")
        sh("git", "add", "old.txt", cwd=out["WT"])
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "old local", cwd=out["WT"])
        sh("git", "update-ref", "refs/remotes/origin/parent-pr", self.base, cwd=self.main)
        tmp = os.path.join(self.tmp, "pr-head")
        sh("git", "worktree", "add", "-q", "--detach", tmp, self.base, cwd=self.main)
        with open(os.path.join(tmp, "squashed.txt"), "w", encoding="utf-8") as f:
            f.write("as the reviewer saw it\n")
        sh("git", "add", "squashed.txt", cwd=tmp)
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "squashed", cwd=tmp)
        pr_head = sh("git", "rev-parse", "HEAD", cwd=tmp)
        sh("git", "update-ref", "refs/remotes/origin/3324-block", pr_head, cwd=self.main)
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        h0_tlife.set_field(fb, "pr", 77)
        fout = hr.ensure(self.ctx, h0_tbase.load(fb)["id"],
                         gh=lambda main, pr: {"headRefName": "3324-block", "baseRefName": "parent-pr"})
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=fout["WT"]), pr_head)
        self.assertFalse(os.path.exists(os.path.join(fout["WT"], "old.txt")))
        self.assertEqual(fout["BASE_SHA"], self.base)

    def test_feedback_from_a_pr_head_that_could_not_be_fetched_says_it_starts_from_the_local_copy(self):
        sh("git", "remote", "add", "origin", os.path.join(self.tmp, "unreachable.git"), cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/3324-block", self.base, cwd=self.main)
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block", pr=7)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = hr.ensure(self.ctx, h0_tbase.load(fb)["id"],
                            gh=lambda main, pr: {"headRefName": "3324-block", "baseRefName": "develop"})
        self.assertEqual(out["ACTION"], "created")
        self.assertIn("PR #7", err.getvalue())
        self.assertIn("could not be fetched", err.getvalue())
        self.assertIn(f"origin/3324-block as last fetched here ({self.base[:12]})", err.getvalue())

    def test_feedback_branch_rebuilt_without_a_recorded_base_reviews_the_whole_change(self):
        out = hr.ensure(self.ctx, "3324-block")
        with open(os.path.join(out["WT"], "c.txt"), "w", encoding="utf-8") as f:
            f.write("c\n")
        sh("git", "add", "c.txt", cwd=out["WT"])
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "c", cwd=out["WT"])
        with open(os.path.join(out["WT"], "scratch.txt"), "w", encoding="utf-8") as f:
            f.write("not committed\n")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        fid = h0_tbase.load(fb)["id"]
        fout = hr.ensure(self.ctx, fid)
        self.assertNotEqual(fout["WT"], out["WT"])
        sh("git", "worktree", "remove", "--force", fout["WT"], cwd=self.main)
        h0_tlife.set_field(fb, "resources", dict(self.resources(fb), base_sha=None))
        again = hr.ensure(self.ctx, fid)
        self.assertEqual(again["ACTION"], "rebuilt from the branch")
        self.assertEqual(again["BASE_SHA"], out["BASE_SHA"])

    def commit(self, wt, name, text="x\n"):
        with open(os.path.join(wt, name), "w", encoding="utf-8") as f:
            f.write(text)
        sh("git", "add", name, cwd=wt)
        sh("git", "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", name, cwd=wt)
        return sh("git", "rev-parse", "HEAD", cwd=wt)

    def test_a_feedback_round_works_in_the_change_worktree_on_its_own_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        head = self.commit(out["WT"], "c.txt")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        fid = h0_tbase.load(fb)["id"]
        fout = hr.ensure(self.ctx, fid)
        self.assertEqual((fout["WT"], fout["BRANCH"], fout["DB"]), (out["WT"], f"h0/{fid}", out["DB"]))
        self.assertIn("in the change's worktree (3324-block)", fout["ACTION"])
        self.assertEqual(sh("git", "branch", "--show-current", cwd=out["WT"]), f"h0/{fid}")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=out["WT"]), head)
        self.assertEqual(len(self.lines("setup-calls.txt")), 1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "wt", f"h0-{fid}")))
        with open(os.path.join(fb, "created.txt"), encoding="utf-8") as f:
            self.assertEqual([ln for ln in f.read().splitlines()[2:]], [f"product\th0/{fid}"])
        self.assertEqual(self.resources(fb)["borrowed_from"], "3324-block")
        self.assertEqual(hr.ensure(self.ctx, fid)["ACTION"], "reused (the change's worktree)")
        fix = self.commit(out["WT"], "fix.txt")
        back = hr.ensure(self.ctx, "3324-block")
        self.assertEqual(back["ACTION"], "switched to h0/3324-block")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=out["WT"]), head)
        again = hr.ensure(self.ctx, fid)
        self.assertEqual(again["ACTION"], f"switched to h0/{fid} (the change's worktree)")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=out["WT"]), fix)

    def test_a_busy_or_dirty_change_worktree_is_not_lent(self):
        out = hr.ensure(self.ctx, "3324-block")
        self.set_status("running")
        fb1 = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        self.assertNotEqual(hr.ensure(self.ctx, h0_tbase.load(fb1)["id"])["WT"], out["WT"])
        self.set_status("ready")
        with open(os.path.join(out["WT"], "scratch.txt"), "w", encoding="utf-8") as f:
            f.write("not committed\n")
        fb2 = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        self.assertNotEqual(hr.ensure(self.ctx, h0_tbase.load(fb2)["id"])["WT"], out["WT"])
        self.assertEqual(sh("git", "branch", "--show-current", cwd=out["WT"]), "h0/3324-block")

    def test_the_change_cannot_take_its_worktree_back_from_a_running_round(self):
        out = hr.ensure(self.ctx, "3324-block")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        hr.ensure(self.ctx, h0_tbase.load(fb)["id"])
        self.set_status("running", fb)
        with self.assertRaisesRegex(hr.Refused, "is running a stage"):
            hr.ensure(self.ctx, "3324-block")
        self.assertNotEqual(sh("git", "branch", "--show-current", cwd=out["WT"]), "h0/3324-block")

    def test_lending_stops_the_change_stack_and_the_next_round_follows_a_released_one(self):
        out = hr.ensure(self.ctx, "3324-block", stack=True)
        fb1 = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        f1 = h0_tbase.load(fb1)["id"]
        hr.ensure(self.ctx, f1)
        self.assertIn("stop h0-3324-block", self.lines("stack-calls.txt"))
        self.assertIsNone(self.resources()["stack"])
        self.set_status("done", fb1)
        rc, text = hr.release(self.ctx, f1)
        self.assertEqual(rc, 0, text)
        self.assertTrue(os.path.isdir(out["WT"]))
        fb2 = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        f2 = h0_tbase.load(fb2)["id"]
        self.assertEqual(hr.ensure(self.ctx, f2)["WT"], out["WT"])
        self.set_status("done", fb2)
        self.assertEqual(hr.ensure(self.ctx, "3324-block")["ACTION"], "switched to h0/3324-block")

    def test_deps_are_reinstalled_when_a_lock_file_changed(self):
        with open(os.path.join(self.ctx, "project", "profile.md"), encoding="utf-8") as f:
            text = f.read()
        self.write_profile(text.replace("stack:\n", f"commands:\n  install: echo ok >> {self.tmp}/installs.txt\nstack:\n"))
        out = hr.ensure(self.ctx, "3324-block")
        sh("git", "update-ref", "refs/remotes/origin/3324-block",
           self.commit(self.main, "uv.lock", "new\n"), cwd=self.main)
        sh("git", "reset", "-q", "--hard", self.base, cwd=self.main)
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        h0_tlife.set_field(fb, "pr", 77)
        fout = hr.ensure(self.ctx, h0_tbase.load(fb)["id"],
                         gh=lambda main, pr: {"headRefName": "3324-block", "baseRefName": "develop"})
        self.assertEqual(fout["WT"], out["WT"])
        self.assertIn("deps reinstalled", fout["ACTION"])
        self.assertEqual(self.lines("installs.txt"), ["ok"])

    def test_restack_task_uses_the_change_resources(self):
        rs = h0_tlife.create(self.ctx, None, "restack", change="3324-block")
        out = hr.ensure(self.ctx, h0_tbase.load(rs)["id"])
        self.assertEqual(out["BRANCH"], "h0/3324-block")
        self.assertEqual(self.resources(rs), self.resources())
        self.assertFalse(os.path.exists(os.path.join(rs, "created.txt")))

    def test_a_foreign_worktree_at_the_path_is_refused(self):
        os.makedirs(os.path.join(self.tmp, "wt", "h0-3324-block"))
        with self.assertRaises(hr.Refused):
            hr.ensure(self.ctx, "3324-block")

    def test_missing_exclude_line_is_refused(self):
        with open(os.path.join(self.main, ".git", "info", "exclude"), "w", encoding="utf-8") as f:
            f.write("")
        with self.assertRaises(hr.Refused) as cm:
            hr.ensure(self.ctx, "3324-block")
        self.assertIn("_h0_context", str(cm.exception))

    def test_fresh_renames_the_old_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        with self.assertRaises(hr.Refused):
            hr.ensure(self.ctx, "3324-block", fresh=True)
        sh("git", "worktree", "remove", "--force", out["WT"], cwd=self.main)
        again = hr.ensure(self.ctx, "3324-block", fresh=True)
        self.assertIn("renamed h0/3324-block to h0/3324-block-old-", again["ACTION"])
        self.assertTrue(again["ACTION"].endswith("created"))
        olds = sh("git", "branch", "--list", "h0/3324-block-old-*", cwd=self.main)
        self.assertTrue(olds)

    def test_stack_takes_a_slot_and_stops(self):
        out = hr.ensure(self.ctx, "3324-block", stack=True)
        self.assertEqual((out["STACK"], out["FE"], out["BE"]),
                         ("h0-3324-block", "http://localhost:3100", "http://localhost:8100"))
        self.assertEqual(self.resources()["stack"], "h0-3324-block")
        self.assertIn("stack\th0-3324-block", self.manifest())
        self.assertEqual([o["holder"] for _, o, _ in hr.slot_list()], ["task:3324-block"])
        hr.stack_stop(self.ctx, "3324-block")
        self.assertIsNone(self.resources()["stack"])
        self.assertEqual(hr.slot_list(), [])
        self.assertIn("stop h0-3324-block", self.lines("stack-calls.txt"))

    def test_release_keeps_the_slot_while_the_stack_could_not_be_stopped(self):
        hr.ensure(self.ctx, "3324-block", stack=True)
        with open(os.path.join(self.ctx, "project", "scripts", "stack.sh"), "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env bash\n[ $1 = stop ] && exit 1\nexit 0\n")
        self.set_status("done")
        rc, text = hr.release(self.ctx, "3324-block")
        self.assertEqual(rc, 1, text)
        self.assertIn("FAILED: stop stack h0-3324-block", text)
        self.assertEqual([o["holder"] for _, o, _ in hr.slot_list()], ["task:3324-block"])
        self.assertEqual(self.resources()["stack"], "h0-3324-block")
        with open(os.path.join(self.ctx, "project", "scripts", "stack.sh"), "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env bash\nexit 0\n")
        self.assertEqual(hr.release(self.ctx, "3324-block")[0], 0)
        self.assertEqual(hr.slot_list(), [])
        self.assertIsNone(self.resources()["stack"])

    def test_stack_out_of_memory_is_busy_and_frees_the_slot(self):
        open(os.path.join(self.tmp, "stack-oom"), "w", encoding="utf-8").close()
        with self.assertRaises(hr.Busy):
            hr.ensure(self.ctx, "3324-block", stack=True)
        self.assertEqual(hr.slot_list(), [])
        self.assertIsNone(self.resources()["stack"])

    def test_release_runs_the_cleanup_and_keeps_the_branch(self):
        out = hr.ensure(self.ctx, "3324-block")
        with self.assertRaises(hr.Refused):
            hr.release(self.ctx, "3324-block")
        self.set_status("done")
        rc, text = hr.release(self.ctx, "3324-block", dry_run=True)
        self.assertEqual(rc, 0, text)
        self.assertIn(f"would: remove worktree {out['WT']}", text)
        self.assertTrue(os.path.isdir(out["WT"]))
        rc, text = hr.release(self.ctx, "3324-block")
        self.assertEqual(rc, 0, text)
        self.assertFalse(os.path.exists(out["WT"]))
        self.assertIn(out["DB"], self.lines("dropped.txt"))
        self.assertIn(f"test_{out['DB']}", self.lines("dropped.txt"))
        self.assertEqual(self.lines("flushed.txt"), ["5"])
        self.assertEqual(sh("git", "rev-parse", "h0/3324-block", cwd=self.main), self.base)
        res = self.resources()
        self.assertEqual((res["worktree"], res["db"], res["stack"], res["branch"]), (None, None, None, "h0/3324-block"))
        self.assertTrue(all(ln.startswith(("main:", "#", "product")) for ln in self.manifest()))

    def test_release_refuses_a_running_task_even_forced(self):
        hr.ensure(self.ctx, "3324-block")
        self.set_status("running")
        with self.assertRaises(hr.Refused):
            hr.release(self.ctx, "3324-block", force=True)

    def test_release_without_a_manifest_does_nothing(self):
        self.set_status("done")
        self.assertEqual(hr.release(self.ctx, "3324-block")[0], 0)

    def test_release_keeps_a_worktree_with_uncommitted_work_and_names_it(self):
        out = hr.ensure(self.ctx, "3324-block")
        for name, text in (("new_feature.py", "two hours of work\n"), ("a.txt", "edited\n")):
            with open(os.path.join(out["WT"], name), "w", encoding="utf-8") as f:
                f.write(text)
        self.set_status("done")
        rc, text = hr.release(self.ctx, "3324-block", dry_run=True)
        self.assertEqual(rc, 1, text)
        self.assertIn("uncommitted", text)
        self.assertIn("new_feature.py", text)
        self.assertIn("a.txt", text)
        rc, text = hr.release(self.ctx, "3324-block")
        self.assertEqual(rc, 1, text)
        self.assertIn("new_feature.py", text)
        self.assertTrue(os.path.exists(os.path.join(out["WT"], "new_feature.py")))
        self.assertIn(f"worktree\t{out['WT']}", self.manifest())
        self.assertEqual(self.resources()["worktree"], out["WT"])
        os.remove(os.path.join(out["WT"], "new_feature.py"))
        sh("git", "checkout", "a.txt", cwd=out["WT"])
        rc, text = hr.release(self.ctx, "3324-block")
        self.assertEqual(rc, 0, text)
        self.assertFalse(os.path.exists(out["WT"]))

    def test_release_waits_for_a_feedback_round_running_in_the_change_worktree(self):
        out = hr.ensure(self.ctx, "3324-block")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="3324-block")
        fid = h0_tbase.load(fb)["id"]
        self.assertEqual(hr.ensure(self.ctx, fid)["WT"], out["WT"])
        self.set_status("running", fb)
        self.set_status("done")
        for force in (False, True):
            with self.assertRaisesRegex(hr.Refused, f"{fid} is running a stage"):
                hr.release(self.ctx, "3324-block", force=force)
        self.assertTrue(os.path.isdir(out["WT"]))
        self.assertEqual(self.lines("dropped.txt"), [])

    def test_database_name_fits_the_limit(self):
        conf, _ = hr.load_profile(self.ctx)
        name = hr.db_name(conf, "3324-a-very-long-task-id-that-goes-on-and-on", ts="202611141200")
        self.assertLessEqual(len(name), 40)
        self.assertTrue(name.startswith("fake_h0_3324_a_very") and name.endswith("_202611141200"))
        taken = {hr.db_name(conf, "x", ts=None)}
        self.assertNotIn(hr.db_name(conf, "x", taken=taken), taken)

    def test_a_database_name_the_profile_forbids_is_never_made(self):
        conf, _ = hr.load_profile(self.ctx)
        name = hr.db_name(conf, "x", ts="202611141200")
        conf["database"]["forbidden"] = [name]
        with self.assertRaisesRegex(hr.Refused, f"database name {name} is forbidden by the profile"):
            hr.db_name(conf, "x", ts="202611141200")

    def test_cli_ensure_prints_key_values_and_missing_task_is_4(self):
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "ensure", "3324-block"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        kv = dict(line.split("=", 1) for line in r.stdout.splitlines())
        self.assertEqual(kv["BRANCH"], "h0/3324-block")
        self.assertEqual(json.loads(json.dumps(kv))["ACTION"], "created")
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "ensure", "nope"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 4)



class SlotCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.old = os.environ.get("H0_STACK_SLOTS")
        os.environ["H0_STACK_SLOTS"] = os.path.join(self.tmpdir.name, "slots")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("H0_STACK_SLOTS", None)
        else:
            os.environ["H0_STACK_SLOTS"] = self.old
        self.tmpdir.cleanup()

    def test_at_most_two_then_busy(self):
        a = hr.slot_acquire("a")
        b = hr.slot_acquire("b")
        self.assertNotEqual(a, b)
        with self.assertRaises(hr.Busy):
            hr.slot_acquire("c")
        self.assertEqual(hr.slot_acquire("a"), a)
        hr.slot_release("a")
        self.assertEqual(hr.slot_acquire("c"), a)

    def test_dead_pid_and_expired_ttl_are_taken_over(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        hr.slot_acquire("gone", pid=dead.pid)
        hr.slot_acquire("old", ttl=-1)
        p = hr.slot_acquire("new", pid=os.getpid())
        self.assertTrue(p)
        hr.slot_acquire("newer")
        self.assertEqual(sorted(o["holder"] for _, o, _ in hr.slot_list()), ["new", "newer"])

    def test_taking_a_held_slot_again_renews_its_time(self):
        p = hr.slot_acquire("a", max_slots=1, ttl=60)
        with open(os.path.join(p, "owner.json"), encoding="utf-8") as f:
            owner = json.load(f)
        owner["since"] -= 59
        with open(os.path.join(p, "owner.json"), "w", encoding="utf-8") as f:
            json.dump(owner, f)
        self.assertEqual(hr.slot_acquire("a", max_slots=1, ttl=60), p)
        self.assertEqual([False], [stale for _, _, stale in hr.slot_list()])
        with mock.patch.object(hr.time, "time", return_value=owner["since"] + 61):
            with self.assertRaises(hr.Busy):
                hr.slot_acquire("b", max_slots=1)

    def test_wait_gets_a_slot_freed_meanwhile(self):
        hr.slot_acquire("a", max_slots=1, ttl=1)
        self.assertTrue(hr.slot_acquire("b", max_slots=1, wait=5))

    def test_cli(self):
        env = dict(os.environ)
        r = subprocess.run([sys.executable, "-I", CLI, "slot", "acquire", "ui-r1", "--max", "1"],
                           capture_output=True, text=True, env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("SLOT="))
        r = subprocess.run([sys.executable, "-I", CLI, "slot", "acquire", "ui-r2", "--max", "1"],
                           capture_output=True, text=True, env=env, check=False)
        self.assertEqual(r.returncode, 3)
        self.assertIn("busy", r.stderr)
        r = subprocess.run([sys.executable, "-I", CLI, "slot", "release", "ui-r1"], capture_output=True, text=True,
                           env=env, check=False)
        self.assertIn("released", r.stdout)


class WatchdogCase(unittest.TestCase):
    """systemctl and systemd-run are faked: `units` maps a unit name to the root it watches."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self.tmpdir.name)
        self.ctx = os.path.join(self.tmp, "main", "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.root = os.path.join(self.tmp, "wt")
        self.profile(systemd=True)
        self.units, self.calls, self.fail_start = {}, [], False
        self.real_run, self.real_systemd = hr.run, hr.h0_platform.systemd_user
        self.systemd = True
        hr.run = self.fake_run
        hr.h0_platform.systemd_user = lambda: self.systemd

    def tearDown(self):
        hr.run = self.real_run
        hr.h0_platform.systemd_user = self.real_systemd
        self.tmpdir.cleanup()

    def profile(self, systemd):
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            platform = "platform:\n  systemd_user: true\n" if systemd else ""
            f.write(f"```yaml\nproject: fake\nworktrees:\n  root: {self.root}\nresources:\n  watchdog_pattern: 'pytest|mix test'\n"
                    f"{platform}```\n")

    def fake_run(self, cmd, env=None, cwd=None):
        self.calls.append(cmd)
        out, rc = "", 0
        if cmd[:3] == ["systemctl", "--user", "list-units"]:
            out = "".join(f"{u}.service loaded active running x\n" for u in self.units)
        elif cmd[:3] == ["systemctl", "--user", "show"]:
            root = self.units.get(cmd[3])
            out = (f"ActiveState=active\nEnvironment=H0_WATCHDOG_ROOT={root} \"H0_WATCHDOG_PATTERN=a b\"\n" if root
                   else "ActiveState=inactive\nEnvironment=\n")
        elif cmd[0] == "systemd-run":
            unit = cmd[2].removeprefix("--unit=")
            env_args = dict(cmd[i + 1].split("=", 1) for i, a in enumerate(cmd) if a == "-E")
            self.units[unit] = env_args["H0_WATCHDOG_ROOT"]
            rc = 1 if self.fail_start else 0
        return subprocess.CompletedProcess(cmd, rc, out, "unit exists" if rc else "")

    def starts(self):
        return [c for c in self.calls if c[0] == "systemd-run"]

    def test_starts_once_then_reuses(self):
        self.assertEqual(hr.watchdog(self.ctx), {"WATCHDOG": "h0-watchdog-fake", "ACTION": "started"})
        cmd = self.starts()[0]
        self.assertIn(f"H0_WATCHDOG_ROOT={self.root}", cmd)
        self.assertIn("H0_WATCHDOG_PATTERN=pytest|mix test", cmd)
        self.assertIn(f"H0_WATCHDOG_LOG={self.ctx}/logs/watchdog.log", cmd)
        self.assertTrue(cmd[-1].endswith("scripts/watchdog.py"))
        self.assertFalse([a for a in cmd if a.startswith("H0_WATCHDOG_MIN_GB")])
        self.assertEqual(hr.watchdog(self.ctx)["ACTION"], "running")
        self.assertEqual(len(self.starts()), 1)

    def test_the_profiles_memory_floor_is_passed(self):
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write(f"```yaml\nproject: fake\nworktrees:\n  root: {self.root}\nresources:\n  watchdog_min_gb: 4\n```\n")
        hr.watchdog(self.ctx)
        self.assertIn("H0_WATCHDOG_MIN_GB=4", self.starts()[0])

    def test_a_folder_another_projects_watchdog_watches_is_refused(self):
        self.units["h0-watchdog-desk"] = self.root
        with self.assertRaisesRegex(hr.Refused, "already watched by h0-watchdog-desk"):
            hr.watchdog(self.ctx)
        self.assertEqual(self.starts(), [])
        self.units["h0-watchdog-desk"] = "/elsewhere"
        self.assertEqual(hr.watchdog(self.ctx)["ACTION"], "started")

    def test_unit_of_another_root_is_left_alone(self):
        self.units["h0-watchdog-fake"] = "/elsewhere"
        self.assertEqual(hr.watchdog(self.ctx), {"WATCHDOG": "h0-watchdog-fake-wt", "ACTION": "started"})
        self.assertEqual(self.units["h0-watchdog-fake"], "/elsewhere")
        self.assertFalse([c for c in self.calls if "stop" in c or "kill" in c])

    def test_a_race_lost_to_a_watchdog_of_the_same_root_is_running(self):
        self.fail_start = True
        self.assertEqual(hr.watchdog(self.ctx)["ACTION"], "running")
        self.units = {"h0-watchdog-fake": "/a", "h0-watchdog-fake-wt": "/b"}
        with self.assertRaises(hr.Refused):
            hr.watchdog(self.ctx)

    def test_without_systemd_it_runs_a_background_process_once(self):
        started = []
        real = hr.subprocess.Popen

        class FakePopen:
            def __new__(cls, cmd, env=None, **kw):
                if not cmd[-1].endswith("watchdog.py"):
                    return real(cmd, env=env, **kw)
                return super().__new__(cls)

            def __init__(self, cmd, env=None, **kw):
                started.append((cmd, env))
                self.pid = os.getpid()

        self.systemd = False
        hr.subprocess.Popen = FakePopen
        try:
            self.assertEqual(hr.watchdog(self.ctx)["ACTION"], "started (background process, no systemd)")
            self.assertEqual(hr.watchdog(self.ctx)["ACTION"], "running")
        finally:
            hr.subprocess.Popen = real
        self.assertEqual(1, len(started))
        self.assertTrue(started[0][0][-1].endswith("scripts/watchdog.py"))
        self.assertEqual(self.root, started[0][1]["H0_WATCHDOG_ROOT"])
        self.assertEqual([], self.starts())

    def test_without_systemd_a_process_that_took_the_old_pid_later_is_no_running_watchdog(self):
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        pid_file = os.path.join(self.ctx, "logs", "h0-watchdog-fake.pid")
        os.makedirs(os.path.dirname(pid_file))
        with open(pid_file, "w", encoding="utf-8") as f:
            f.write(f"{other.pid}\n{self.root}\n")
        an_hour_ago = time.time() - 3600
        os.utime(pid_file, (an_hour_ago, an_hour_ago))
        self.systemd = False
        with mock.patch.object(hr, "start_background", return_value="started"):
            self.assertEqual(hr.watchdog(self.ctx), {"WATCHDOG": "h0-watchdog-fake", "ACTION": "started"})


if __name__ == "__main__":
    unittest.main()


class StartStackCase(unittest.TestCase):
    def setUp(self):
        self.calls, self.rcs, self.sleeps = [], [3, 3, 0], []
        self.saved = hr.run, hr.slot_acquire, hr.slot_release, hr.time.sleep
        hr.run = self.fake_run
        hr.slot_acquire = lambda *a, **k: None
        hr.slot_release = lambda *a, **k: None
        hr.time.sleep = self.sleeps.append

    def tearDown(self):
        hr.run, hr.slot_acquire, hr.slot_release, hr.time.sleep = self.saved

    def fake_run(self, cmd, env=None, cwd=None):
        self.calls.append(env)
        rc = self.rcs.pop(0)
        return subprocess.CompletedProcess(cmd, rc, "FE=http://x:3100\nBE=http://x:8100\n" if rc == 0 else "",
                                           "only 14G available, need 16G" if rc == 3 else "")

    def conf(self, **res):
        return {"stack": {"script": "/s/stack.sh"}, "resources": res}

    def start(self, conf, wait):
        return hr.start_stack("/ctx", conf, "/d", "t1", "/wt", mock.Mock(), wait)

    def test_waits_for_memory_within_the_slot_wait_then_starts(self):
        got = self.start(self.conf(stack_min_free_gb=8, stack_mem="8G"), 600)
        self.assertEqual((got["STACK"], got["FE"]), ("h0-t1", "http://x:3100"))
        self.assertEqual(len(self.sleeps), 2)
        self.assertEqual((self.calls[0]["H0_STACK_MIN_FREE_GB"], self.calls[0]["H0_STACK_MEM"]), ("8", "8G"))

    def test_without_a_wait_low_memory_is_busy_at_once(self):
        with self.assertRaisesRegex(hr.Busy, "only 14G"):
            self.start(self.conf(), 0)
        self.assertEqual(self.sleeps, [])
        self.assertNotIn("H0_STACK_MIN_FREE_GB", self.calls[0])


class RunEnvCase(unittest.TestCase):
    def test_a_callers_virtual_env_never_reaches_project_commands(self):
        with mock.patch.dict(os.environ, {"VIRTUAL_ENV": "/home/x/.pyenv/versions/3.11.9"}):
            r = hr.run([sys.executable, "-c", "import os; print(os.environ.get('VIRTUAL_ENV', '-'))"])
        self.assertEqual(r.stdout.strip(), "-")

