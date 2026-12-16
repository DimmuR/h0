import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
import h0_smoke

TASK = "shelf-item-quantity"
ROADMAP = textwrap.dedent(f"""\
    # Roadmap: shelf quantities

    ### T-01: Items have a quantity

    ```yaml
    id: T-01
    kind: change
    change_id: {TASK}
    status: todo
    ```
    """)
FAKE = textwrap.dedent("""\
    import json, os, sys
    from pathlib import Path
    tool, args = sys.argv[1], sys.argv[2:]
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
        f.write(json.dumps([tool, *args]) + "\\n")
    show = Path(os.environ["FAKE_SHOW"])
    if tool == "task" and "show" in args:
        if not show.exists():
            sys.exit(4)
        print(show.read_text(encoding="utf-8"))
    elif tool == "queue" and "machine" in args:
        print(json.dumps({"service": {"state": "stopped"}, "projects": []}))
    elif tool == "queue" and "add" in args:
        print("added shelf-item-quantity")
    elif tool == "tests":
        ok = Path("src/feature.txt").exists()
        print("3 passed" if ok else "1 failed")
        sys.exit(0 if ok else 1)
    """)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


class SmokeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "h0-smoke"
        self.wts = base / "h0-smoke-worktrees"
        fixture = self.root / "smoke" / "fixture"
        (fixture / "work" / "shelf-quantities").mkdir(parents=True)
        (fixture / "work" / "shelf-quantities" / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
        (fixture / "queue").mkdir()
        (fixture / "queue" / "stages.json").write_text('{"model": "sonnet"}\n', encoding="utf-8")
        (self.root / "src").mkdir()
        (self.root / "src" / "lib.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        git(self.root, "tag", "smoke-base")
        self.ctx = self.root / "_h0_context"
        (self.ctx / "project").mkdir(parents=True)
        (self.ctx / "project" / "profile.md").write_text("# profile\n", encoding="utf-8")
        (self.root / ".git" / "info" / "exclude").write_text("/_h0_context\n", encoding="utf-8")
        fake = base / "fake.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.log = base / "calls.jsonl"
        self.show = base / "show.json"
        self.saved = (h0_smoke.QUEUE, h0_smoke.TASK_CLI, h0_smoke.TEST_CMD, dict(os.environ))
        h0_smoke.QUEUE = [sys.executable, str(fake), "queue"]
        h0_smoke.TASK_CLI = [sys.executable, str(fake), "task"]
        h0_smoke.TEST_CMD = [sys.executable, str(fake), "tests"]
        os.environ.update(FAKE_LOG=str(self.log), FAKE_SHOW=str(self.show))
        self.out = []

    def tearDown(self):
        h0_smoke.QUEUE, h0_smoke.TASK_CLI, h0_smoke.TEST_CMD, env = self.saved
        os.environ.clear()
        os.environ.update(env)
        self.tmp.cleanup()

    def smoke(self):
        return h0_smoke.Smoke(self.root)

    def calls(self):
        if not self.log.exists():
            return []
        with self.log.open(encoding="utf-8") as f:
            return [json.loads(ln) for ln in f]

    def task_dir(self):
        return self.ctx / "work" / "shelf-quantities" / "tasks" / TASK

    def write_show(self, **over):
        ladder = [{"stage": s, "state": "done", "budget": None, "spent": 100_000,
                   "runs": [{"stage": s, "minutes": 2.0, "tokens": 100_000}]} for s in h0_smoke.LEAN]
        info = {"id": TASK, "kind": "change", "stage": "handover", "status": "waiting:user", "target": "handover",
                "block": None, "lock": None, "branch": f"h0/{TASK}", "dir": str(self.task_dir()),
                "limit": {"tokens": 1_000_000}, "totals": {"tokens": 400_000, "minutes": 8.0}, "ladder": ladder}
        info.update(over)
        self.show.write_text(json.dumps(info), encoding="utf-8")
        return info

    def build_task(self):
        git(self.root, "worktree", "add", "-q", "-b", f"h0/{TASK}", str(self.wts / f"h0-{TASK}"), "main")
        wt = self.wts / f"h0-{TASK}"
        (wt / "src" / "feature.txt").write_text("qty\n", encoding="utf-8")
        git(wt, "add", "-A")
        git(wt, "commit", "-qm", "feature")
        git(self.root, "tag", f"h0/{TASK}/cp1")
        d = self.task_dir()
        (d / "self-check" / "r1").mkdir(parents=True)
        for name in ("task.md", "handover.md", "report.html", "self-check/r1/report.md"):
            (d / name).write_text("x\n", encoding="utf-8")
        return wt


class Guards(SmokeTest):
    def test_refuses_a_repo_without_the_fixture(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        git(other, "init", "-q")
        with self.assertRaises(h0_smoke.Refused):
            h0_smoke.Smoke(other)

    def test_refuses_a_repo_without_the_base_tag(self):
        git(self.root, "tag", "-d", "smoke-base")
        with self.assertRaisesRegex(h0_smoke.Refused, "smoke-base"):
            self.smoke()

    def test_guard_allows_only_the_repo_and_its_worktrees(self):
        s = self.smoke()
        s.guard(self.root / "_h0_context" / "work")
        s.guard(self.wts / f"h0-{TASK}")
        for bad in (Path(self.tmp.name) / "elsewhere", self.root / ".." / "h0-smoke-other"):
            with self.subTest(bad=bad), self.assertRaises(h0_smoke.Refused):
                s.guard(bad)

    def test_task_id_comes_from_the_fixture_roadmap(self):
        self.assertEqual(("shelf-quantities", TASK), (self.smoke().work, self.smoke().task))

    def test_owned_names(self):
        self.assertTrue(h0_smoke.owned(f"h0/{TASK}", TASK))
        self.assertTrue(h0_smoke.owned(f"h0/{TASK}-old-1200", TASK))
        self.assertTrue(h0_smoke.owned(f"h0-{TASK}", TASK))
        self.assertFalse(h0_smoke.owned("main", TASK))
        self.assertFalse(h0_smoke.owned("h0/other-task", TASK))


class Reset(SmokeTest):
    def test_reset_removes_the_task_and_restores_the_fixture(self):
        wt = self.build_task()
        git(self.root, "branch", "keep-me")
        (self.root / "src" / "lib.txt").write_text("dirty\n", encoding="utf-8")
        h0_smoke.reset(self.smoke(), self.out.append)
        self.assertFalse(wt.exists())
        self.assertEqual("", git(self.root, "branch", "--list", f"h0/{TASK}*"))
        self.assertEqual("", git(self.root, "tag", "--list", f"h0/{TASK}*"))
        self.assertIn("keep-me", git(self.root, "branch", "--list", "keep-me"))
        self.assertEqual("v1\n", (self.root / "src" / "lib.txt").read_text(encoding="utf-8"))
        self.assertFalse(self.task_dir().exists())
        self.assertEqual(ROADMAP, (self.ctx / "work" / "shelf-quantities" / "roadmap.md").read_text(encoding="utf-8"))
        self.assertEqual('{"model": "sonnet"}\n', (self.ctx / "queue" / "stages.json").read_text(encoding="utf-8"))
        self.assertIn(["queue", "--ctx", str(self.ctx), "remove", TASK], self.calls())

    def test_reset_refuses_while_a_stage_runs(self):
        self.write_show(status="running")
        with self.assertRaisesRegex(h0_smoke.Refused, "going"):
            h0_smoke.reset(self.smoke(), self.out.append)


class Run(SmokeTest):
    def test_run_resets_then_adds_the_roadmap_id_with_target_and_limit(self):
        h0_smoke.run(self.smoke(), self.out.append, drain=False)
        adds = [c for c in self.calls() if "add" in c]
        self.assertEqual([["queue", "--ctx", str(self.ctx), "add", "T-01", "--target", "handover", "--limit", "1M"]], adds)
        state = json.loads((self.ctx / "logs" / "smoke-run.json").read_text(encoding="utf-8"))
        self.assertEqual(TASK, state["task"])
        self.assertIsNone(state["drain_pid"])

    def test_status_without_a_task(self):
        h0_smoke.status(self.smoke(), self.out.append)
        self.assertIn("no task", self.out[0])


class Check(SmokeTest):
    def test_a_finished_run_passes(self):
        self.build_task()
        self.write_show()
        rc = h0_smoke.check(self.smoke(), self.out.append)
        self.assertEqual(0, rc, "\n".join(self.out))
        self.assertTrue(all(ln.startswith("PASS") for ln in self.out[:-1]), self.out)
        self.assertIn("PASS branch tests: 3 passed", self.out)

    def test_missing_stage_file_and_budget_overrun_fail(self):
        self.build_task()
        (self.task_dir() / "handover.md").unlink()
        info = self.write_show()
        info["ladder"][1].update(state="failed", budget=50_000, spent=900_000)
        self.show.write_text(json.dumps(info), encoding="utf-8")
        rc = h0_smoke.check(self.smoke(), self.out.append)
        self.assertEqual(1, rc)
        fails = [ln.split(":")[0] for ln in self.out if ln.startswith("FAIL")]
        self.assertEqual(["FAIL stage implement", "FAIL file handover.md", "FAIL budget implement"], fails)

    def test_a_run_that_never_built_fails_on_the_branch(self):
        self.write_show()
        rc = h0_smoke.check(self.smoke(), self.out.append)
        self.assertEqual(1, rc)
        self.assertIn(f"FAIL branch: h0/{TASK} does not exist", self.out)

    def test_no_task_fails(self):
        self.assertEqual(1, h0_smoke.check(self.smoke(), self.out.append))
        self.assertTrue(self.out[0].startswith("FAIL task"))


def no_proc(read_bytes):
    """Path.read_bytes as on a machine without /proc (macOS)."""
    def read(path):
        if str(path).startswith("/proc/"):
            raise FileNotFoundError(str(path))
        return read_bytes(path)
    return read


class DrainWithoutProc(unittest.TestCase):
    def setUp(self):
        self.other = subprocess.Popen(["sleep", "300"], start_new_session=True)
        self.addCleanup(self.other.wait)
        self.addCleanup(self.other.kill)
        patch = mock.patch.object(Path, "read_bytes", no_proc(Path.read_bytes))
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_reused_pid_is_not_the_drain(self):
        self.assertFalse(h0_smoke.drain_alive({"drain_pid": self.other.pid}))

    def test_stop_leaves_an_unrelated_process_group_alone(self):
        s = mock.Mock()
        s.state.return_value = {"drain_pid": self.other.pid}
        out = []
        h0_smoke.stop(s, out.append)
        time.sleep(0.2)
        self.assertIsNone(self.other.poll())
        self.assertEqual(["stop: no drain of this script is running"], out)

    def test_a_running_drain_counts(self):
        drain = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", "drain"],
                                 start_new_session=True)
        self.addCleanup(drain.wait)
        self.addCleanup(drain.kill)
        self.assertTrue(h0_smoke.drain_alive({"drain_pid": drain.pid}))


if __name__ == "__main__":
    unittest.main()
