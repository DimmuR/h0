import os
import pathlib
import subprocess
import tempfile
import threading
import unittest

NO_PUSH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "no-push.sh")


def git(wt, *args, check=True):
    return subprocess.run(["git", "-C", wt, *args], check=check, capture_output=True, text=True).stdout.strip()


class TestNoPush(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.real = os.path.join(t, "real.git")
        self.other = os.path.join(t, "other.git")
        for bare in (self.real, self.other):
            subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        self.main = os.path.join(t, "main")
        os.makedirs(self.main)
        git(self.main, "init", "-q")
        git(self.main, "config", "user.email", "t@t")
        git(self.main, "config", "user.name", "t")
        git(self.main, "commit", "-q", "--allow-empty", "-m", "one")
        git(self.main, "remote", "add", "origin", self.real)
        self.wt = os.path.join(t, "wt")

    def protect(self):
        git(self.main, "worktree", "add", "-q", "--detach", self.wt)
        subprocess.run([NO_PUSH, self.wt], capture_output=True, check=True)

    def pushed(self, bare):
        return git(bare, "branch", "--list", "leak")

    def test_a_remote_without_a_push_url_is_blocked(self):
        self.protect()
        git(self.wt, "push", "origin", "HEAD:refs/heads/leak", check=False)
        self.assertEqual(self.pushed(self.real), "")

    def test_a_push_url_set_for_the_repository_is_blocked_too(self):
        git(self.main, "config", "remote.origin.pushurl", self.other)
        git(self.main, "config", "--add", "remote.origin.pushurl", self.real)
        self.protect()
        git(self.wt, "push", "origin", "HEAD:refs/heads/leak", check=False)
        self.assertEqual((self.pushed(self.real), self.pushed(self.other)), ("", ""))

    def test_running_it_again_keeps_the_push_blocked(self):
        git(self.main, "config", "remote.origin.pushurl", self.other)
        self.protect()
        subprocess.run([NO_PUSH, self.wt], capture_output=True, check=True)
        git(self.wt, "push", "origin", "HEAD:refs/heads/leak", check=False)
        self.assertEqual(self.pushed(self.other), "")

    def test_the_main_checkout_still_pushes(self):
        git(self.main, "config", "remote.origin.pushurl", self.other)
        self.protect()
        git(self.main, "push", "origin", "HEAD:refs/heads/leak")
        self.assertNotEqual(self.pushed(self.other), "")

    def test_fetch_from_the_worktree_still_works_when_push_goes_elsewhere(self):
        git(self.main, "config", "remote.origin.pushurl", self.other)
        self.protect()
        self.assertEqual(subprocess.run(["git", "-C", self.wt, "fetch", "-q", "origin"], check=False, capture_output=True).returncode, 0)

    def test_a_config_locked_for_a_moment_still_ends_blocked(self):
        git(self.main, "worktree", "add", "-q", "--detach", self.wt)
        lock = os.path.join(self.main, ".git", "config.lock")
        pathlib.Path(lock).touch()
        release = threading.Timer(0.5, os.remove, [lock])
        release.start()
        r = subprocess.run([NO_PUSH, self.wt], capture_output=True, text=True, check=False)
        release.join()
        self.assertEqual(r.returncode, 0, r.stderr)
        git(self.wt, "push", "origin", "HEAD:refs/heads/leak", check=False)
        self.assertEqual(self.pushed(self.real), "")

    def test_two_worktrees_protected_at_once_both_end_blocked(self):
        wts = [self.wt, self.wt + "2"]
        for wt in wts:
            git(self.main, "worktree", "add", "-q", "--detach", wt)
        runs = [subprocess.Popen([NO_PUSH, wt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for wt in wts]
        self.assertEqual([p.wait() for p in runs], [0, 0])
        self.assertEqual([git(wt, "config", "--get", "remote.origin.pushurl") for wt in wts],
                         ["h0-no-push://origin"] * 2)


if __name__ == "__main__":
    unittest.main()
