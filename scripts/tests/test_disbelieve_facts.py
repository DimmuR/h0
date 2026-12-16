import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import disbelieve_facts as df

COLOR = "\x1b[2m Tests \x1b[22m \x1b[1m\x1b[31m4 failed\x1b[39m\x1b[22m | \x1b[1m\x1b[32m138 passed\x1b[39m\x1b[22m (142)\n"


class TestVitestSummary(unittest.TestCase):
    def test_summary_before_a_long_failure_dump_is_read(self):
        text = "x\n" + COLOR + " Errors  2 errors\n" + "failure detail\n" * 2000
        self.assertEqual(df.parse("vitest", text), {"passed": 138, "failed": 4, "error": 2, "skipped": 0})

    def test_last_summary_wins(self):
        text = " Tests  1 passed (1)\n" + COLOR
        self.assertEqual(df.parse("vitest", text)["failed"], 4)

    def test_no_summary_is_none(self):
        self.assertIsNone(df.parse("vitest", "error Command failed with exit code 1.\n"))


class TestPytestSummary(unittest.TestCase):
    def test_quiet_summary_without_a_border_is_counted(self):
        self.assertEqual(df.parse("pytest", "..s [100%]\n2 passed, 1 skipped in 0.10s\n"),
                         {"passed": 2, "failed": 0, "error": 0, "skipped": 1})

    def test_quiet_summary_of_a_failing_run_is_counted(self):
        text = "F. [100%]\nFAILED tests/test_a.py::test_x - assert 1 == 2\n1 failed, 1 passed in 0.12s\n"
        self.assertEqual(df.parse("pytest", text), {"passed": 1, "failed": 1, "error": 0, "skipped": 0})

    def test_bordered_summary_is_still_counted(self):
        text = "===== 3 passed, 1 error in 1.20s =====\n"
        self.assertEqual(df.parse("pytest", text), {"passed": 3, "failed": 0, "error": 1, "skipped": 0})

    def test_a_log_line_that_only_mentions_seconds_is_not_a_summary(self):
        self.assertIsNone(df.parse("pytest", "connected in 0.5s\nTraceback: boom\n"))

    def test_colored_summary_is_counted(self):
        e = "\x1b"
        text = (f"test_x.py .F\n{e}[31m===== {e}[31m{e}[1m1 failed{e}[0m, {e}[32m1 passed{e}[0m"
                f"{e}[31m in 0.01s{e}[0m{e}[31m ====={e}[0m\n")
        self.assertEqual(df.parse("pytest", text), {"passed": 1, "failed": 1, "error": 0, "skipped": 0})


class TestLogPaths(unittest.TestCase):
    def test_head_and_base_runs_of_one_name_keep_separate_logs(self):
        head = df.log_path("/o", {"name": "backend changed tests"})
        base = df.log_path("/o", {"name": "backend changed tests", "tree": "base"})
        self.assertEqual((head, base), ("/o/facts/backend-changed-tests.log", "/o/facts/backend-changed-tests.base.log"))


class TestOtherRunners(unittest.TestCase):
    def test_cargo_sums_every_test_binary(self):
        text = ("running 3 tests\ntest result: ok. 3 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out\n"
                "running 2 tests\ntest result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out\n")
        self.assertEqual(df.parse("cargo", text), {"passed": 4, "failed": 1, "error": 0, "skipped": 1})

    def test_go_counts_verbose_results(self):
        text = "=== RUN   TestA\n--- PASS: TestA (0.00s)\n--- FAIL: TestB (0.01s)\n--- SKIP: TestC\nFAIL\tex/pkg\t0.1s\n"
        self.assertEqual(df.parse("go", text), {"passed": 1, "failed": 1, "error": 0, "skipped": 1})

    def test_exunit_reads_the_finished_line(self):
        text = "Finished in 0.4 seconds\n1 doctest, 41 tests, 2 failures, 3 excluded\n"
        self.assertEqual(df.parse("exunit", text), {"passed": 36, "failed": 2, "error": 0, "skipped": 3})

    def test_jest_reads_the_tests_line(self):
        text = "Tests:       1 failed, 2 skipped, 40 passed, 43 total\n"
        self.assertEqual(df.parse("jest", text), {"passed": 40, "failed": 1, "error": 0, "skipped": 2})

    def test_no_summary_is_none(self):
        for kind in ("cargo", "go", "exunit", "jest"):
            self.assertIsNone(df.parse(kind, "error: could not compile\n"), kind)


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, "-c", "user.email=t@t", "-c", "user.name=t", *args],
                          capture_output=True, text=True, check=True).stdout


class TestBaseSwap(unittest.TestCase):
    def facts_after(self, change):
        t = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", t], check=False)
        r = os.path.join(t, "repo")
        os.makedirs(os.path.join(r, "src"))
        git(t, "init", "-q", r)
        for p, text in {"src/keep.py": "a = 1\n", "src/gone.py": "g = 1\n", "tests/test_x.py": "x = 1\n"}.items():
            os.makedirs(os.path.dirname(os.path.join(r, p)), exist_ok=True)
            with open(os.path.join(r, p), "w", encoding="utf-8") as f:
                f.write(text)
        git(r, "add", "-A")
        git(r, "commit", "-qm", "base")
        base = git(r, "rev-parse", "HEAD").strip()
        change(r)
        git(r, "add", "-A")
        git(r, "commit", "-qm", "head")
        head = git(r, "rev-parse", "HEAD").strip()
        wt, out = os.path.join(t, "wt"), os.path.join(t, "out")
        git(r, "worktree", "add", "-q", "--detach", wt, head)
        plan = {"worktree": wt, "head": head, "base": base, "out": out,
                "runs": [{"name": "b", "cmd": "ls -R src > seen.txt", "tree": "base", "parse": "rc"}]}
        with open(os.path.join(t, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f)
        p = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "disbelieve_facts.py"), os.path.join(t, "plan.json")],
                           capture_output=True, text=True, env=dict(os.environ, HOME=t), check=False)
        self.assertEqual(git(wt, "status", "--porcelain", "--untracked-files=no"), "", p.stderr[-800:])
        self.assertTrue(os.path.exists(os.path.join(out, "facts.md")), p.stderr[-800:])
        with open(os.path.join(wt, "seen.txt"), encoding="utf-8") as f:
            return wt, f.read()

    def test_a_deleted_file_is_back_at_base_for_the_run_and_gone_again_after(self):
        wt, seen = self.facts_after(lambda r: os.remove(os.path.join(r, "src/gone.py")))
        self.assertIn("gone.py", seen)
        self.assertFalse(os.path.exists(os.path.join(wt, "src/gone.py")))

    def test_a_renamed_file_has_its_old_name_for_the_run_and_its_new_one_after(self):
        wt, seen = self.facts_after(lambda r: os.rename(os.path.join(r, "src/gone.py"), os.path.join(r, "src/moved.py")))
        self.assertEqual(("gone.py" in seen, "moved.py" in seen), (True, False))
        self.assertEqual((os.path.exists(os.path.join(wt, "src/gone.py")), os.path.exists(os.path.join(wt, "src/moved.py"))),
                         (False, True))

    def test_a_new_file_with_a_non_ascii_name_is_away_for_the_run_and_back_after(self):
        def change(r):
            with open(os.path.join(r, "src/données.py"), "w", encoding="utf-8") as f:
                f.write("d = 1\n")
        wt, seen = self.facts_after(change)
        self.assertNotIn("données.py", seen)
        self.assertTrue(os.path.exists(os.path.join(wt, "src/données.py")))

    def test_a_run_killed_at_base_leaves_the_worktree_back_at_head(self):
        t = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", t], check=False)
        r, wt, out = os.path.join(t, "repo"), os.path.join(t, "wt"), os.path.join(t, "out")
        git(t, "init", "-q", r)
        os.makedirs(os.path.join(r, "src"))
        for text in ("a = 1\n", "a = 2\n"):
            with open(os.path.join(r, "src/keep.py"), "w", encoding="utf-8") as f:
                f.write(text)
            git(r, "add", "-A")
            git(r, "commit", "-qm", text)
        base, head = git(r, "rev-parse", "HEAD~1").strip(), git(r, "rev-parse", "HEAD").strip()
        git(r, "worktree", "add", "-q", "--detach", wt, head)
        plan = {"worktree": wt, "head": head, "base": base, "out": out,
                "runs": [{"name": "b", "cmd": "sleep 30", "tree": "base", "parse": "rc"}]}
        with open(os.path.join(t, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f)
        p = subprocess.Popen([sys.executable, "-I", os.path.join(SCRIPTS, "disbelieve_facts.py"),
                              os.path.join(t, "plan.json")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=dict(os.environ, HOME=t))
        keep = os.path.join(wt, "src/keep.py")
        for _ in range(600):
            with open(keep, encoding="utf-8") as f:
                if f.read() == "a = 1\n":
                    break
            time.sleep(0.05)
        else:
            p.kill()
            _, err = p.communicate()
            self.fail(f"the base run never started: {err.strip()[-400:]}")
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=60)
        self.assertEqual("", git(wt, "status", "--porcelain", "--untracked-files=no"))
        with open(keep, encoding="utf-8") as f:
            self.assertEqual("a = 2\n", f.read())

    def test_uncommitted_edits_are_never_overwritten_and_nothing_runs(self):
        t = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", t], check=False)
        r, wt, out = os.path.join(t, "repo"), os.path.join(t, "wt"), os.path.join(t, "out")
        git(t, "init", "-q", r)
        os.makedirs(os.path.join(r, "src"))
        for text in ("a = 1\n", "a = 2\n"):
            with open(os.path.join(r, "src/keep.py"), "w", encoding="utf-8") as f:
                f.write(text)
            git(r, "add", "-A")
            git(r, "commit", "-qm", text)
        base, head = git(r, "rev-parse", "HEAD~1").strip(), git(r, "rev-parse", "HEAD").strip()
        git(r, "worktree", "add", "-q", "--detach", wt, head)
        with open(os.path.join(wt, "src/keep.py"), "w", encoding="utf-8") as f:
            f.write("a = 'my unsaved edit'\n")
        plan = {"worktree": wt, "head": head, "base": base, "out": out,
                "runs": [{"name": "b", "cmd": "touch ran.txt", "tree": "base", "parse": "rc"}]}
        with open(os.path.join(t, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f)
        subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "disbelieve_facts.py"), os.path.join(t, "plan.json")],
                       capture_output=True, text=True, env=dict(os.environ, HOME=t), check=False)
        with open(os.path.join(wt, "src/keep.py"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "a = 'my unsaved edit'\n")
        self.assertFalse(os.path.exists(os.path.join(wt, "ran.txt")))
        with open(os.path.join(out, "facts.md"), encoding="utf-8") as f:
            self.assertIn("uncommitted changes", f.read())

    def test_a_local_ignored_file_at_a_path_the_change_stopped_tracking_is_kept(self):
        t = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", t], check=False)
        r, out = os.path.join(t, "repo"), os.path.join(t, "out")
        git(t, "init", "-q", r)
        for p, text in {".env": "DEFAULT=1\n", "app.py": "1\n"}.items():
            with open(os.path.join(r, p), "w", encoding="utf-8") as f:
                f.write(text)
        git(r, "add", "-A")
        git(r, "commit", "-qm", "base")
        base = git(r, "rev-parse", "HEAD").strip()
        git(r, "rm", "-q", "--cached", ".env")
        for p, text in {".gitignore": ".env\n", "app.py": "2\n"}.items():
            with open(os.path.join(r, p), "w", encoding="utf-8") as f:
                f.write(text)
        git(r, "add", "-A")
        git(r, "commit", "-qm", "stop tracking .env")
        head = git(r, "rev-parse", "HEAD").strip()
        with open(os.path.join(r, ".env"), "w", encoding="utf-8") as f:
            f.write("SECRET=mine\n")
        plan = {"worktree": r, "head": head, "base": base, "out": out,
                "runs": [{"name": "b", "cmd": "cat .env > seen.txt", "tree": "base", "parse": "rc"}]}
        with open(os.path.join(t, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(plan, f)
        p = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "disbelieve_facts.py"), os.path.join(t, "plan.json")],
                           capture_output=True, text=True, env=dict(os.environ, HOME=t), check=False)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        with open(os.path.join(r, ".env"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "SECRET=mine\n")
        with open(os.path.join(r, "seen.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "DEFAULT=1\n")
        with open(os.path.join(out, "facts.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["restored"])


if __name__ == "__main__":
    unittest.main()
