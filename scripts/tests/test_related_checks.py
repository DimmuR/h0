import contextlib
import io
import json
import os
import pathlib
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import related_checks as rc

RUNNER = '''import pathlib, sys
mode = pathlib.Path(sys.argv[1]).read_text().strip()
calls = pathlib.Path(sys.argv[1] + ".calls")
n = int(calls.read_text()) if calls.exists() else 0
calls.write_text(str(n + 1))
mod = pathlib.Path("pkg/mod.py")
head = not mod.exists() or "V = 2" in mod.read_text()
fail = {"new": head, "pre": True, "flaky": n == 0, "green": False}[mode]
print("ran", *sys.argv[2:])
if fail:
    print("FAILED tests/test_mod.py::test_v - boom")
    print("==== 1 failed, 1 passed in 0.1s ====")
    sys.exit(1)
print("==== 2 passed in 0.1s ====")
'''


KILL_RUNNER = '''import pathlib, time
if "V = 2" in pathlib.Path("pkg/mod.py").read_text():
    print("FAILED tests/test_mod.py::test_v - boom")
    print("==== 1 failed, 1 passed in 0.1s ====")
    raise SystemExit(1)
time.sleep(5)
'''


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


class Related(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.wt = root / "repo"
        for d in ("pkg", "tests"):
            (self.wt / d).mkdir(parents=True)
        sh(root, "init", "-q", str(self.wt))
        sh(self.wt, "config", "user.email", "t@t")
        sh(self.wt, "config", "user.name", "t")
        (self.wt / "pkg" / "mod.py").write_text("V = 1\n", encoding="utf-8")
        (self.wt / "tests" / "test_mod.py").write_text("from pkg.mod import V\n", encoding="utf-8")
        (self.wt / "tests" / "test_other.py").write_text("import os\n", encoding="utf-8")
        sh(self.wt, "add", ".")
        sh(self.wt, "commit", "-qm", "base")
        self.base = sh(self.wt, "rev-parse", "HEAD")
        (self.wt / "pkg" / "mod.py").write_text("V = 2\n", encoding="utf-8")
        sh(self.wt, "commit", "-qam", "change")
        self.mode = root / "mode"
        runner = root / "run.py"
        runner.write_text(RUNNER, encoding="utf-8")
        cmd = f"python3 {runner} {self.mode} {{files}}"
        self.profile = root / "profile.md"
        self.profile.write_text(f"""# p

```yaml
facts_runs:
  - {{match: ["tests/test_*.py"], name: py, cmd: "{cmd}", parse: pytest}}
related_runs:
  - {{match: ["pkg/*.py"], name: importers, select: importers, roots: [""], tests: ["tests"], cmd: "{cmd}", parse: pytest}}
```
""", encoding="utf-8")
        self.out, self.record = root / "out", root / "rec" / "related.json"
        env = mock.patch.dict(os.environ, {"H0_CAP_LOG": str(root / "cap.log")})
        env.start()
        self.addCleanup(env.stop)

    def run_it(self, mode):
        self.mode.write_text(mode, encoding="utf-8")
        pathlib.Path(f"{self.mode}.calls").unlink(missing_ok=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rc.main(["--worktree", str(self.wt), "--base", self.base, "--profile", str(self.profile),
                            "--out", str(self.out), "--record", str(self.record)])
        return code, out.getvalue(), json.loads(self.record.read_text(encoding="utf-8"))

    def test_only_tests_that_import_a_changed_module_run(self):
        code, out, rec = self.run_it("green")
        self.assertEqual(0, code, out)
        log = (self.out / "facts" / "importers.log").read_text(encoding="utf-8")
        self.assertIn("ran tests/test_mod.py\n", log)
        self.assertNotIn("test_other", log)
        self.assertEqual((True, sh(self.wt, "rev-parse", "HEAD")), (rec["green"], rec["head"]))

    def test_a_test_the_change_breaks_is_new_and_red(self):
        code, out, rec = self.run_it("new")
        self.assertEqual(1, code, out)
        self.assertEqual(["tests/test_mod.py"], rec["runs"][0]["new"])
        self.assertFalse(rec["green"])
        self.assertEqual("V = 2\n", (self.wt / "pkg" / "mod.py").read_text(encoding="utf-8"))
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))

    def test_red_on_base_too_is_pre_existing_and_green_again_is_flaky(self):
        code, out, rec = self.run_it("pre")
        self.assertEqual((0, ["tests/test_mod.py"], []), (code, rec["runs"][0]["pre_existing"], rec["runs"][0]["new"]))
        code, out, rec = self.run_it("flaky")
        self.assertEqual((0, ["tests/test_mod.py"]), (code, rec["runs"][0]["flaky"]), out)

    def test_too_many_importers_is_skipped_and_said(self):
        text = self.profile.read_text(encoding="utf-8")
        self.profile.write_text(text.replace("parse: pytest}\n```", "parse: pytest, max_files: 0}\n```"), encoding="utf-8")
        code, out, rec = self.run_it("new")
        self.assertEqual((0, []), (code, rec["runs"]), out)
        self.assertIn("skipped, 1 test files import", out)

    def test_a_failing_file_named_from_the_runner_s_own_root_is_found_in_the_repo(self):
        (self.out / "facts").mkdir(parents=True)
        (self.out / "facts" / "x.log").write_text("FAILED test_mod.py::test_v - boom\n", encoding="utf-8")
        got = rc.failing_files(str(self.wt), {"parse": "pytest", "rel": "."}, {"log": "facts/x.log"}, str(self.out))
        self.assertEqual(["tests/test_mod.py"], got)

    def test_an_uncommitted_change_is_refused(self):
        (self.wt / "pkg" / "mod.py").write_text("V = 3\n", encoding="utf-8")
        self.mode.write_text("green", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, rc.main(["--worktree", str(self.wt), "--base", self.base,
                                         "--profile", str(self.profile)]))

    def change(self, *git_args):
        sh(self.wt, *git_args)
        sh(self.wt, "commit", "-qam", "change more")

    def test_a_deleted_test_file_is_deleted_again_after_the_base_run(self):
        self.change("rm", "-q", "tests/test_other.py")
        code, out, rec = self.run_it("pre")
        self.assertEqual((0, ["tests/test_mod.py"]), (code, rec["runs"][0]["pre_existing"]), out)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))
        self.assertFalse((self.wt / "tests" / "test_other.py").exists())

    def test_a_renamed_test_file_has_its_new_name_again_after_the_base_run(self):
        self.change("mv", "tests/test_other.py", "tests/test_renamed.py")
        code, out, rec = self.run_it("pre")
        self.assertEqual((0, ["tests/test_mod.py"]), (code, rec["runs"][0]["pre_existing"]), out)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))
        self.assertEqual((False, True), ((self.wt / "tests" / "test_other.py").exists(),
                                         (self.wt / "tests" / "test_renamed.py").exists()))

    def test_a_new_file_with_a_non_ascii_name_is_back_after_the_base_run(self):
        (self.wt / "tests" / "test_données.py").write_text("d = 1\n", encoding="utf-8")
        self.change("add", ".")
        code, out, rec = self.run_it("pre")
        self.assertEqual(0, code, out)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))
        self.assertTrue((self.wt / "tests" / "test_données.py").exists())

    def test_deleting_a_module_runs_the_tests_that_import_it(self):
        self.change("rm", "-q", "pkg/mod.py")
        code, out, rec = self.run_it("new")
        self.assertEqual((1, ["tests/test_mod.py"]), (code, rec["runs"][0]["new"]), out)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))
        self.assertFalse((self.wt / "pkg" / "mod.py").exists())

    def test_renaming_a_module_runs_the_tests_that_import_its_old_name(self):
        self.change("mv", "pkg/mod.py", "pkg/moved.py")
        code, out, rec = self.run_it("new")
        self.assertEqual((1, ["tests/test_mod.py"]), (code, rec["runs"][0]["new"]), out)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))

    def test_a_local_ignored_file_at_a_path_the_change_stopped_tracking_is_kept(self):
        sh(self.wt, "rm", "-q", "--cached", "tests/test_other.py")
        (self.wt / ".gitignore").write_text("tests/test_other.py\n", encoding="utf-8")
        sh(self.wt, "add", ".gitignore")
        sh(self.wt, "commit", "-qm", "stop tracking")
        (self.wt / "tests" / "test_other.py").write_text("mine = 1\n", encoding="utf-8")
        code, out, rec = self.run_it("pre")
        self.assertEqual((0, ["tests/test_mod.py"]), (code, rec["runs"][0]["pre_existing"]), out)
        self.assertEqual("mine = 1\n", (self.wt / "tests" / "test_other.py").read_text(encoding="utf-8"))
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))

    def test_a_run_killed_at_base_leaves_the_worktree_back_at_head(self):
        root = pathlib.Path(self.tmp.name)
        runner = root / "killrunner.py"
        runner.write_text(KILL_RUNNER, encoding="utf-8")
        cmd = f"python3 {runner} {{files}}"
        profile = root / "kill-profile.md"
        profile.write_text(f"""# p

```yaml
facts_runs:
  - {{match: ["tests/test_*.py"], name: py, cmd: "{cmd}", parse: pytest}}
related_runs:
  - {{match: ["pkg/*.py"], name: importers, select: importers, roots: [""], tests: ["tests"], cmd: "{cmd}", parse: pytest}}
```
""", encoding="utf-8")
        p = subprocess.Popen([sys.executable, "-I", rc.__file__, "--worktree", str(self.wt), "--base", self.base,
                              "--profile", str(profile), "--out", str(self.out)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        mod = self.wt / "pkg" / "mod.py"
        for _ in range(600):
            if mod.read_text(encoding="utf-8") == "V = 1\n":
                break
            time.sleep(0.05)
        else:
            p.kill()
            _, err = p.communicate()
            self.fail(f"the base run never started: {err.strip()[-400:]}")
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=60)
        self.assertEqual("", sh(self.wt, "status", "--porcelain"))
        self.assertEqual("V = 2\n", mod.read_text(encoding="utf-8"))

    def test_select_files_passes_a_name_with_a_space_as_one_word(self):
        (self.wt / "pkg" / "my mod.js").write_text("1\n", encoding="utf-8")
        conf = {"related_runs": [{"name": "rel", "match": ["pkg/*"], "cmd": "vitest related {files}"}]}
        runs, _ = rc.plan_runs(str(self.wt), conf, ["pkg/my mod.js", "pkg/mod.py"], 2)
        self.assertEqual(["pkg/my mod.js", "pkg/mod.py"], shlex.split(runs[0]["cmd"])[2:])


if __name__ == "__main__":
    unittest.main()
