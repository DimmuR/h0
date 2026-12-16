import os
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_platform
import watchdog


class Stop(Exception):
    pass


class FloorCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("H0_WATCHDOG")}
        self.env.update(H0_WATCHDOG_ROOT=self.root, H0_WATCHDOG_LOG=os.path.join(self.root, "logs", "w.log"))

    def killed(self, avail, total, **env):
        """The pids the watchdog kills in its first check with avail of total GB free."""
        kills = []
        with mock.patch.dict(os.environ, dict(self.env, **env), clear=True), \
                mock.patch.object(h0_platform, "available_gb", lambda: avail), \
                mock.patch.object(h0_platform, "total_gb", lambda: total), \
                mock.patch.object(watchdog, "ours", lambda *a: [(4242, self.root, "pytest")]), \
                mock.patch.object(watchdog.os, "kill", lambda pid, sig: kills.append(pid)), \
                mock.patch.object(watchdog.time, "sleep", side_effect=[None, Stop]):
            with self.assertRaises(Stop):
                watchdog.main()
        return kills

    def test_the_default_floor_leaves_tests_alone_on_a_small_machine_with_most_memory_free(self):
        self.assertEqual(self.killed(7.0, 8.0), [])

    def test_the_default_floor_still_kills_on_a_small_machine_running_out(self):
        self.assertEqual(self.killed(1.5, 8.0), [4242])

    def test_the_default_floor_stays_10_gb_on_a_big_machine(self):
        self.assertEqual(self.killed(9.0, 64.0), [4242])

    def test_a_floor_set_by_hand_is_kept_on_a_small_machine(self):
        self.assertEqual(self.killed(7.0, 8.0, H0_WATCHDOG_MIN_GB="10"), [4242])


class OursCase(unittest.TestCase):
    def test_a_test_run_in_a_main_checkout_under_the_root_is_never_picked_but_one_in_a_worktree_is(self):
        root = os.path.realpath(tempfile.mkdtemp())
        main = os.path.join(root, "project")
        tree = os.path.join(root, "project-worktrees", "h0-task")
        os.makedirs(os.path.join(main, ".git"))
        os.makedirs(os.path.join(main, "src"))
        os.makedirs(tree)
        with open(os.path.join(tree, ".git"), "w", encoding="utf-8") as f:
            f.write("gitdir: " + os.path.join(main, ".git", "worktrees", "h0-task") + "\n")
        cwds = {1: main, 2: os.path.join(main, "src"), 3: tree}
        with mock.patch.object(h0_platform, "procs", lambda: [(p, 0, 0, 0, "pytest -q") for p in cwds]), \
                mock.patch.object(h0_platform, "proc_cwd", cwds.get):
            self.assertEqual([p for p, _, _ in watchdog.ours(root, "pytest", 0)], [3])


if __name__ == "__main__":
    unittest.main()
