import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import touched_checks as tc


def sh(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.wt = root / "repo"
        for d in ("api/tests", "api/tests/more", "web/test"):
            (self.wt / d).mkdir(parents=True)
        sh(root, "init", "-q", str(self.wt))
        sh(self.wt, "config", "user.email", "t@t")
        sh(self.wt, "config", "user.name", "t")
        (self.wt / "api" / "shop.py").write_text("x = 1\n", encoding="utf-8")
        (self.wt / "api" / "tests" / "more" / "test_old.py").write_text("", encoding="utf-8")
        sh(self.wt, "add", ".")
        sh(self.wt, "commit", "-qm", "base")
        self.base = sh(self.wt, "rev-parse", "HEAD")
        (self.wt / "api" / "shop.py").write_text("x = 2\n", encoding="utf-8")
        (self.wt / "api" / "tests" / "test_shop.py").write_text("", encoding="utf-8")
        (self.wt / "web" / "test" / "page.spec.js").write_text("", encoding="utf-8")
        self.log = root / "order.log"
        self.profile = root / "profile.md"
        mark = f"echo $(date +%s.%N) {{name}} >> {self.log}; sleep 1; echo $(date +%s.%N) {{name}}-end >> {self.log}"
        self.profile.write_text(f"""# p

```yaml
paths:
  frontend: ["web/**"]
commands:
  lint_backend: echo lint
facts_runs:
  - {{match: ["api/tests/more/*test_*.py"], name: more, cmd: "{mark.format(name='more')}; echo {{files}}", rel: api}}
  - {{match: ["api/tests/*test_*.py"], name: api, cmd: "{mark.format(name='api')}; echo n={{workers}} {{files}}", rel: api}}
  - {{match: ["web/test/*.spec.js"], name: web, cmd: "{mark.format(name='web')}", rel: web}}
```
""", encoding="utf-8")
        self.out = root / "out"
        env = mock.patch.dict(os.environ, {"H0_CAP_LOG": str(root / "cap.log")})
        env.start()
        self.addCleanup(env.stop)

    def run_checks(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = tc.main(["--worktree", str(self.wt), "--base", self.base, "--profile", str(self.profile),
                          "--out", str(self.out), *extra])
        return rc, out.getvalue()

    def events(self):
        rows = [line.split() for line in self.log.read_text(encoding="utf-8").splitlines()]
        return {name: float(t) for t, name in rows}

    def test_the_change_s_tests_and_lint_run_side_by_side(self):
        rc, out = self.run_checks()
        self.assertEqual(0, rc, out)
        ev = self.events()
        self.assertLess(ev["web"], ev["api-end"])
        self.assertIn("lint_backend: green", out)
        log = (self.out / "facts" / "api.log").read_text(encoding="utf-8")
        self.assertRegex(log, r"n=\d+ tests/test_shop.py")
        self.assertIn("api/shop.py", (self.out / "facts" / "lint_backend.log").read_text(encoding="utf-8"))
        self.assertNotIn("page.spec.js", (self.out / "facts" / "lint_backend.log").read_text(encoding="utf-8"))

    def test_runs_on_one_folder_wait_for_each_other(self):
        rc, out = self.run_checks("--add", "api/tests/more", "--no-lint")
        self.assertEqual(0, rc, out)
        ev = self.events()
        first, second = sorted(("api", "more"), key=ev.get)
        self.assertGreaterEqual(ev[second], ev[f"{first}-end"])
        self.assertIn("tests/more", (self.out / "facts" / "more.log").read_text(encoding="utf-8"))

    def test_a_test_no_entry_matches_is_named_and_fails_the_call(self):
        (self.wt / "tools").mkdir()
        (self.wt / "tools" / "test_x.py").write_text("", encoding="utf-8")
        rc, out = self.run_checks("--no-lint")
        self.assertEqual(1, rc)
        self.assertIn("no facts_runs entry for tools/test_x.py", out)


    def test_tests_with_a_space_or_an_accent_in_the_name_are_run(self):
        for name in ("test_my shop.py", "test_café.py"):
            (self.wt / "api" / "tests" / name).write_text("", encoding="utf-8")
        sh(self.wt, "add", "api/tests/test_café.py")
        self.assertIn("api/tests/test_my shop.py", tc.touched(str(self.wt), self.base))
        rc, out = self.run_checks("--no-lint")
        self.assertEqual(0, rc, out)
        log = (self.out / "facts" / "api.log").read_text(encoding="utf-8")
        self.assertIn("tests/test_café.py tests/test_my shop.py tests/test_shop.py", log)

class LintRuns(unittest.TestCase):
    def test_files_go_where_the_command_says_or_at_the_end(self):
        conf = {"commands": {"lint_backend": "flake8 {files} && pycodestyle {files}"}}
        runs = tc.lint_runs(conf, ["a.py", "b c.py"])
        self.assertEqual("flake8 a.py 'b c.py' && pycodestyle a.py 'b c.py'", runs[0]["cmd"])
        runs = tc.lint_runs({"commands": {"lint_backend": "ruff check"}}, ["a.py"])
        self.assertEqual("ruff check a.py", runs[0]["cmd"])


if __name__ == "__main__":
    unittest.main()
