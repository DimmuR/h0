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
import h0_finished as fin

CLEANUP = os.path.join(SCRIPTS, "h0-cleanup.sh")

PROFILE = """# profile

```yaml
database:
  name_pattern: "fake_h0_<SLUG>_<TS>"
{create}{drop}```
"""
GIT_ID = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def sh(*args, cwd):
    env = dict(os.environ, **GIT_ID)
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout.strip()


class CleanupCase(unittest.TestCase):
    """What used to stop a cleanup for good: pytest's test databases, notes after a name, older kinds,
    paths that are gone, ended processes, a profile without databases, a parked work folder."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self.tmpdir.name)
        self.main = os.path.join(self.tmp, "main")
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "develop", cwd=self.main)
        self.ctx = os.path.join(self.main, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.profile(create=True, drop=True)
        self.run_dir = os.path.join(self.ctx, "reviews", "pr1")
        os.makedirs(self.run_dir)

    def tearDown(self):
        self.tmpdir.cleanup()

    def profile(self, create, drop, extra="", pattern="fake_h0_<SLUG>_<TS>"):
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write(PROFILE.format(
                create="  create: createdb <DB>\n" if create else "",
                drop=(f"  drop: echo <DB> >> {self.tmp}/dropped.txt\n" if drop else "") + extra,
            ).replace("fake_h0_<SLUG>_<TS>", pattern))

    def manifest(self, *lines):
        with open(os.path.join(self.run_dir, "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: {self.main}\n" + "".join(f"{ln}\n" for ln in lines))

    def cleanup(self, *args, target=None):
        return subprocess.run(["bash", CLEANUP, target or self.run_dir, *args], capture_output=True, text=True,
                              check=False)

    def dropped(self):
        path = os.path.join(self.tmp, "dropped.txt")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return f.read().split()

    def open_lines(self):
        with open(os.path.join(self.run_dir, "created.txt"), encoding="utf-8") as f:
            return [ln for ln in f.read().splitlines() if "\t" in ln and not ln.startswith("#")]

    def test_no_arguments_prints_the_usage_line(self):
        r = subprocess.run(["bash", CLEANUP], capture_output=True, text=True, check=False)
        self.assertEqual(2, r.returncode)
        self.assertTrue(r.stderr.startswith("usage: h0-cleanup.sh <run-dir>"), r.stderr)

    def test_test_copies_notes_and_older_kinds_are_dropped(self):
        gone = os.path.join(self.tmp, "old-layout", "probes")
        report = os.path.join(self.run_dir, "report.md")
        with open(report, "w", encoding="utf-8") as f:
            f.write("# the run's report\n")
        self.manifest("db\ttest_fake_h0_a_1 (pytest -n 0 reuse-db)", "database\tfake_h0_b_2",
                      "db\ttest_fake_h0_c_3_gw1", f"file\t{report}", f"dir\t{gone}")
        r = self.cleanup()
        # a file line is what the run wrote: kept
        self.assertTrue(os.path.exists(report))
        self.assertIn(f"keep: file {report}", r.stdout)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        dropped = self.dropped()
        self.assertIn("test_fake_h0_a_1", dropped)
        self.assertIn("test_fake_h0_a_1_gw0", dropped)
        self.assertIn("fake_h0_b_2", dropped)
        self.assertIn("test_fake_h0_b_2", dropped)
        self.assertIn("test_fake_h0_c_3_gw1", dropped)
        self.assertNotIn("test_fake_h0_c_3_gw1_gw0", dropped)
        self.assertEqual(self.open_lines(), [])

    def test_a_name_outside_the_prefix_is_still_refused(self):
        self.manifest("db\torbit", "db\ttest_orbit")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.dropped(), [])
        self.assertIn("does not start with the profile's fake_h0_", r.stderr)

    def test_a_forbidden_database_is_never_dropped(self):
        self.profile(create=True, drop=True, extra="  forbidden: [fake_h0_dev]\n")
        self.manifest("db\tfake_h0_dev", "db\tfake_h0_b_2")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertIn("fake_h0_dev is in the profile's database.forbidden", r.stderr)
        self.assertNotIn("fake_h0_dev", self.dropped())
        self.assertIn("fake_h0_b_2", self.dropped())
        self.assertEqual(self.open_lines(), ["db\tfake_h0_dev"])

    def test_a_pattern_without_a_fixed_start_drops_nothing(self):
        self.profile(create=True, drop=True, pattern="<SLUG>_h0_<TS>")
        self.manifest("db\tfake")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no fixed start", r.stderr)
        self.assertEqual(self.dropped(), [])

    def test_a_profile_that_makes_no_databases_has_nothing_to_drop(self):
        self.profile(create=False, drop=False)
        self.manifest("db\tfake_h0_label_1")
        r = self.cleanup()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("the profile makes no databases", r.stdout)

    def test_a_profile_that_makes_databases_but_cannot_drop_says_what_to_add(self):
        self.profile(create=True, drop=False)
        self.manifest("db\tfake_h0_x_1")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertIn("add database.drop", r.stderr)

    def test_a_cache_index_without_a_cache_flush_is_kept_not_a_failure(self):
        self.manifest("cache\t5")
        r = self.cleanup()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("keep: cache index 5 (no cache.flush in the profile)", r.stdout)
        self.assertEqual(self.open_lines(), [])

    def test_a_profile_whose_yaml_cannot_be_read_stops_before_anything_is_marked_done(self):
        with open(os.path.join(self.ctx, "project", "profile.md"), "a", encoding="utf-8") as f:
            f.write("\n```yaml\nproject: fake: x\n```\n")
        self.manifest("db\tfake_h0_a_1")
        r = self.cleanup()
        self.assertEqual(r.returncode, 2)
        self.assertIn("can't be read", r.stderr)
        self.assertEqual(self.dropped(), [])
        self.assertEqual(self.open_lines(), ["db\tfake_h0_a_1"])

    def test_a_profile_fenced_as_yml_is_read(self):
        path = os.path.join(self.ctx, "project", "profile.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace("```yaml", "```yml"))
        self.manifest("db\tfake_h0_a_1")
        r = self.cleanup()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fake_h0_a_1", self.dropped())

    def test_a_stack_whose_script_cannot_run_is_not_called_stopped(self):
        script = os.path.join(self.ctx, "project", "stack.sh")
        with open(script, "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env bash\n")
        self.profile(create=True, drop=True, extra=f"stack:\n  script: {script}\n")
        state = os.path.join(self.ctx, "stacks", "h0-x")
        os.makedirs(state)
        self.manifest("stack\th0-x")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertIn("can't be run", r.stderr)
        self.assertTrue(os.path.isdir(state))
        self.assertEqual(self.open_lines(), ["stack\th0-x"])

    def test_an_ended_process_is_done_a_live_one_of_the_run_needs_the_users_yes(self):
        live = subprocess.Popen(["sleep", "60"], cwd=self.run_dir)
        self.addCleanup(lambda: (live.kill(), live.wait()))
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.manifest(f"undo\tkill {dead.pid}", f"undo\tkill {live.pid}")
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"gone: process {dead.pid}", r.stdout)
        self.assertIn(f"needs --with-undo: kill {live.pid}", r.stdout)
        self.assertEqual(self.open_lines(), [f"undo\tkill {live.pid}"])
        self.assertEqual(fin.cleanup_step(self.run_dir, self.open_lines()), f"h0-cleanup.sh {self.run_dir} --with-undo")

        r = self.cleanup("--with-undo")
        self.assertEqual(r.returncode, 0, r.stderr)
        live.wait(timeout=5)
        self.assertEqual(self.open_lines(), [])

    def test_a_pid_now_running_something_else_is_not_killed(self):
        other = subprocess.Popen(["sleep", "60"], cwd=self.tmp)
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.manifest(f"undo\tkill {other.pid}")
        r = self.cleanup()
        self.assertEqual(r.returncode, 0, r.stderr)
        time.sleep(0.1)
        self.assertIsNone(other.poll())
        self.assertFalse(fin.still_there(self.ctx, self.main, "undo", "kill 999999999"))

    def test_without_proc_a_live_process_of_the_run_still_needs_the_users_yes(self):
        noproc = os.path.join(self.tmp, "cleanup-noproc.sh")
        with open(CLEANUP, encoding="utf-8") as f:
            text = f.read()
        with open(noproc, "w", encoding="utf-8") as f:
            f.write(text.replace("/proc/", "/noproc/"))
        live = subprocess.Popen(["sleep", "60"], cwd=self.run_dir)
        self.addCleanup(lambda: (live.kill(), live.wait()))
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.manifest(f"undo\tkill {dead.pid}", f"undo\tkill {live.pid}")
        r = subprocess.run(["bash", noproc, self.run_dir], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(f"gone: process {dead.pid}", r.stdout)
        self.assertIn(f"needs --with-undo: kill {live.pid}", r.stdout)
        self.assertIsNone(live.poll())
        self.assertEqual(self.open_lines(), [f"undo\tkill {live.pid}"])

        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "lsof"), "w", encoding="utf-8") as f:
            f.write('#!/usr/bin/env bash\necho "p$3"; echo "n$(readlink /proc/$3/cwd)"\n')
        os.chmod(os.path.join(bin_dir, "lsof"), 0o755)
        other = subprocess.Popen(["sleep", "60"], cwd=self.tmp)
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.manifest(f"undo\tkill {other.pid}", f"undo\tkill {live.pid}")
        env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"])
        r = subprocess.run(["bash", noproc, self.run_dir], capture_output=True, text=True, check=False, env=env)
        self.assertIn(f"gone: process {other.pid}", r.stdout)
        self.assertIn(f"needs --with-undo: kill {live.pid}", r.stdout)
        self.assertIsNone(other.poll())
        self.assertEqual(self.open_lines(), [f"undo\tkill {live.pid}"])

    def test_a_dir_line_removes_only_inside_the_run_and_never_a_folder_holding_a_checkout_or_worktree(self):
        outside = os.path.join(self.tmp, "keep")
        inside = os.path.join(self.run_dir, "probes")
        for d in (outside, inside):
            os.makedirs(d)
        sh("git", "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        with tempfile.TemporaryDirectory(dir="/tmp") as t:
            holder = os.path.join(os.path.realpath(t), "a", "b")
            wt = os.path.join(holder, "wt")
            os.makedirs(holder)
            sh("git", "worktree", "add", "-q", "--detach", wt, cwd=self.main)
            self.manifest(f"dir\t{outside}", f"dir\t{inside}", f"dir\t{holder}", f"dir\t{self.tmp}")
            r = self.cleanup()
            self.assertEqual(r.returncode, 1)
            self.assertFalse(os.path.exists(inside))
            for kept in (outside, wt, self.main):
                self.assertTrue(os.path.isdir(kept), kept)
            self.assertEqual(self.open_lines(), [f"dir\t{outside}", f"dir\t{holder}", f"dir\t{self.tmp}"])

    def test_a_dir_line_holding_a_live_worktree_with_a_space_in_its_path_is_kept(self):
        sh("git", "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        with tempfile.TemporaryDirectory(dir="/tmp") as t:
            holder = os.path.join(os.path.realpath(t), "my work", "b")
            wt = os.path.join(holder, "wt")
            os.makedirs(holder)
            sh("git", "worktree", "add", "-q", "--detach", wt, cwd=self.main)
            self.manifest(f"dir\t{holder}")
            r = self.cleanup()
            self.assertEqual(1, r.returncode)
            self.assertTrue(os.path.isdir(wt), "the live worktree went with the folder above it")
            self.assertEqual(self.open_lines(), [f"dir\t{holder}"])

    def test_lines_added_to_the_manifest_while_the_cleanup_runs_stay(self):
        manifest = os.path.join(self.run_dir, "created.txt")
        self.manifest("db\tfake_h0_a_1")
        self.profile(create=True, drop=False, extra=(
            f"  drop: grep -q late {manifest} || printf 'worktree\\t/somewhere/late\\n' >> {manifest}\n"))
        r = self.cleanup()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(manifest, encoding="utf-8") as f:
            self.assertIn("worktree\t/somewhere/late", f.read())

    def test_the_dry_run_names_the_ignored_files_a_worktree_removal_deletes(self):
        with open(os.path.join(self.main, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("data/\n.env\n")
        sh("git", "add", ".gitignore", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        wt = os.path.join(self.tmp, "wt")
        sh("git", "worktree", "add", "-q", "--detach", wt, cwd=self.main)
        os.makedirs(os.path.join(wt, "data"))
        for name in ("data/mine.sqlite", ".env"):
            with open(os.path.join(wt, name), "w", encoding="utf-8") as f:
                f.write("x")
        self.manifest(f"worktree\t{wt}")
        r = self.cleanup("--dry-run")
        self.assertIn(f"would: remove worktree {wt}", r.stdout)
        self.assertIn("ignored files it deletes too: .env data/", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(wt, "data", "mine.sqlite")))

    def test_a_worktree_holding_only_python_bytecode_is_removed_and_one_with_more_is_kept(self):
        sh("git", "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        wts = [os.path.join(self.tmp, n) for n in ("bytecode", "work")]
        for wt in wts:
            sh("git", "worktree", "add", "-q", "--detach", wt, cwd=self.main)
            os.makedirs(os.path.join(wt, "tests", "__pycache__"))
            with open(os.path.join(wt, "tests", "__pycache__", "test_x.cpython-312.pyc"), "w", encoding="utf-8") as f:
                f.write("x")
        with open(os.path.join(wts[1], "notes.txt"), "w", encoding="utf-8") as f:
            f.write("mine")
        self.manifest(*(f"worktree\t{wt}" for wt in wts))
        r = self.cleanup()
        self.assertFalse(os.path.exists(wts[0]), r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(wts[1], "notes.txt")))
        self.assertIn("?? notes.txt", r.stderr)
        self.assertNotIn("__pycache__", r.stderr)
        self.assertEqual(self.open_lines(), [f"worktree\t{wts[1]}"])

    def test_a_branch_line_deletes_only_an_h0_pointer_branch_never_the_base_a_feature_or_a_tasks_branch(self):
        sh("git", "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        kept = ["develop", "other-feature", "h0/t1", "h0/t2", "h0x/a"]
        pointers = ["h0/pr7-head", "h0-bench/5-v1"]
        for b in kept[1:] + pointers:
            sh("git", "branch", b, cwd=self.main)
        sh("git", "checkout", "-q", "--detach", cwd=self.main)
        task = os.path.join(self.ctx, "work", "t2", "tasks", "t2")
        os.makedirs(task)
        with open(os.path.join(task, "task.json"), "w", encoding="utf-8") as f:
            f.write('{\n  "id": "t2",\n  "resources": {\n    "branch": "h0/t2"\n  }\n}')
        self.manifest("product\th0/t1", *(f"branch\t{b}" for b in kept + pointers))
        r = self.cleanup()
        self.assertEqual(r.returncode, 1)
        left = sh("git", "for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=self.main).split()
        self.assertEqual(sorted(left), sorted(kept))
        self.assertEqual(self.open_lines(), ["product\th0/t1", *(f"branch\t{b}" for b in kept)])

    def test_a_run_dir_outside_the_manifests_checkout_is_refused(self):
        elsewhere = os.path.join(self.tmp, "elsewhere")
        doomed = os.path.join(elsewhere, "probes")
        os.makedirs(doomed)
        with open(os.path.join(elsewhere, "created.txt"), "w", encoding="utf-8") as f:
            f.write(f"main: {self.main}\ndir\t{doomed}\n")
        r = self.cleanup(target=elsewhere)
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not inside", r.stderr)
        self.assertTrue(os.path.isdir(doomed))

    def test_a_parked_work_folder_goes_unless_something_in_it_runs(self):
        work = os.path.join(self.ctx, "work", "parked")
        os.makedirs(os.path.join(work, "tasks", "t1"))

        def folder(*args):
            return subprocess.run(["bash", CLEANUP, "--folder", work, *args], capture_output=True, text=True,
                                  check=False)

        with open(os.path.join(work, "tasks", "t1", "task.json"), "w", encoding="utf-8") as f:
            f.write('{"status": "running"}')
        self.assertEqual(folder().returncode, 1)
        self.assertTrue(os.path.isdir(work))
        with open(os.path.join(work, "tasks", "t1", "task.json"), "w", encoding="utf-8") as f:
            f.write('{"status": "done", "dropped": "not needed"}')
        self.assertIn("would: remove", folder("--dry-run").stdout)
        self.assertTrue(os.path.isdir(work))
        self.assertEqual(folder().returncode, 0)
        self.assertFalse(os.path.exists(work))

        outside = os.path.join(self.ctx, "reviews")
        r = subprocess.run(["bash", CLEANUP, "--folder", outside], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(os.path.isdir(outside))


    def test_a_work_folder_with_a_task_not_dropped_is_kept(self):
        work = os.path.join(self.ctx, "work", "live")
        for tid, body in (("t1", '{"status": "done", "dropped": "not needed"}'),
                          ("t2", '{"status": "waiting:user"}'), ("t3", '{"status": "done"}')):
            os.makedirs(os.path.join(work, "tasks", tid))
            with open(os.path.join(work, "tasks", tid, "task.json"), "w", encoding="utf-8") as f:
                f.write(body)
        r = subprocess.run(["bash", CLEANUP, "--folder", work], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("t2", r.stderr)
        self.assertIn("t3", r.stderr)
        self.assertTrue(os.path.isdir(work))
        empty = os.path.join(self.ctx, "work", "notes-only")
        os.makedirs(empty)
        r = subprocess.run(["bash", CLEANUP, "--folder", empty], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(os.path.isdir(empty))


class PrListCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def pr(self, n, state):
        return {"number": n, "state": state, "headRefName": f"b{n}", "url": f"u{n}"}

    def test_a_second_read_asks_only_for_updates_and_keeps_the_rest(self):
        calls = []

        def fake(*args):
            calls.append(args)
            return ([self.pr(1, "OPEN"), self.pr(2, "OPEN")] if "--search" not in args else [self.pr(2, "MERGED")]), None

        with mock.patch.object(fin, "gh", side_effect=fake):
            fin.PRs("acme/app", [])
            second = fin.PRs("acme/app", [])
        self.assertNotIn("--search", calls[0])
        self.assertTrue(calls[1][calls[1].index("--search") + 1].startswith("updated:>="))
        self.assertEqual("OPEN", second.get(1)["state"])
        self.assertEqual("MERGED", second.get(2)["state"])

    def test_an_old_cache_means_a_full_read(self):
        path = fin.pr_cache("acme/app")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"full_at": "2026-01-01T00:00:00+00:00", "read_at": "2026-01-01T00:00:00+00:00", "prs": {}}')
        with mock.patch.object(fin, "gh", return_value=([], None)) as gh:
            fin.PRs("acme/app", [])
        self.assertNotIn("--search", gh.call_args.args)


if __name__ == "__main__":
    unittest.main()
