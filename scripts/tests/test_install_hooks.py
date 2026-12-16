import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import install_hooks as ih

CHECK = "grep -rn BAD --include=*.py {WT} | sed 's|{WT}/||' | grep . && exit 1 || exit 0"


def git(wt, *args):
    return subprocess.run(["git", "-C", wt, *args], check=True, capture_output=True, text=True).stdout.strip()


class TestBoundaryAgainstBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wt = os.path.join(self.tmp.name, "repo")
        os.makedirs(self.wt)
        git(self.wt, "init", "-q")
        git(self.wt, "config", "user.email", "t@t")
        git(self.wt, "config", "user.name", "t")
        self.write("old.py", "x = 1\nBAD = 2\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-qm", "base")
        self.base = git(self.wt, "rev-parse", "HEAD")
        self.cfg = os.path.join(self.tmp.name, "cfg.json")
        with open(self.cfg, "w", encoding="utf-8") as f:
            json.dump({"worktree": self.wt, "base": self.base, "profile": "", "log": os.path.join(self.tmp.name, "log.md"),
                       "h0": os.path.dirname(SCRIPTS), "prev_hook": "", "precommit": [], "boundary_check": [CHECK],
                       "tools": ""}, f)

    def write(self, name, text):
        with open(os.path.join(self.wt, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_a_flag_already_on_the_base_does_not_block(self):
        self.write("old.py", "y = 0\nx = 1\nBAD = 2\n")
        self.write("new.py", "ok = 1\n")
        git(self.wt, "add", "-A")
        self.assertEqual(ih.run(self.cfg), 0)

    def test_a_new_flag_blocks(self):
        self.write("new.py", "BAD = 3\n")
        git(self.wt, "add", "-A")
        self.assertEqual(ih.run(self.cfg), 1)

    def test_the_base_output_is_cached(self):
        ih.run(self.cfg)
        common = git(self.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        self.assertEqual(len(os.listdir(os.path.join(common, "h0-boundary-base"))), 1)
        self.assertNotIn("h0-boundary-base-", git(self.wt, "worktree", "list"))

    def test_the_base_run_leaves_the_index_being_committed_alone(self):
        self.write("new.py", "ok = 1\n")
        git(self.wt, "add", "-A")
        staged = git(self.wt, "diff", "--cached", "--name-only")
        index = os.path.join(self.wt, ".git", "index")
        old = {k: os.environ.get(k) for k in ("GIT_INDEX_FILE", "GIT_DIR")}
        os.environ.update(GIT_INDEX_FILE=index, GIT_DIR=os.path.join(self.wt, ".git"))
        try:
            self.assertEqual(ih.run(self.cfg), 0)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(git(self.wt, "diff", "--cached", "--name-only"), staged)
        self.assertEqual([d for d in os.listdir(tempfile.gettempdir()) if d.startswith("h0-boundary-base-")
                          and os.path.getmtime(os.path.join(tempfile.gettempdir(), d)) > os.path.getmtime(index)], [])

    def test_a_check_the_base_checkout_cannot_run_does_not_block_old_flags(self):
        os.makedirs(os.path.join(self.wt, "deps"))
        self.write("deps/.gitignore", "*\n")
        self.write("deps/check", "#!/bin/sh\n" + CHECK.replace("{WT}", ".") + "\n")
        os.chmod(os.path.join(self.wt, "deps", "check"), 0o755)
        with open(self.cfg, encoding="utf-8") as f:
            cfg = json.load(f)
        with open(self.cfg, "w", encoding="utf-8") as f:
            json.dump(dict(cfg, boundary_check=["cd {WT} && deps/check"]), f)
        self.write("new.py", "ok = 1\n")
        git(self.wt, "add", "-A")
        self.assertEqual(ih.run(self.cfg), 0)


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o755)


class TestProjectHooksInAWorktree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.main = os.path.join(self.tmp.name, "main")
        os.makedirs(self.main)
        git(self.main, "init", "-q")
        git(self.main, "config", "user.email", "t@t")
        git(self.main, "config", "user.name", "t")
        put(os.path.join(self.main, "a.txt"), "a\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "base")
        self.base = git(self.main, "rev-parse", "HEAD")
        self.wt = os.path.join(self.tmp.name, "wt")
        git(self.main, "worktree", "add", "-q", "-b", "task", self.wt)

    def install(self, *extra):
        self.assertEqual(0, ih.main(["install", self.wt, "--base", self.base,
                                     "--log", os.path.join(self.tmp.name, "hook.log"), *extra]))

    def commit(self):
        put(os.path.join(self.wt, "b.txt"), "b\n")
        git(self.wt, "add", "-A")
        return subprocess.run(["git", "-C", self.wt, "commit", "-qm", "change"], capture_output=True, text=True,
                              check=False).returncode

    def failing_hook(self, *parts):
        put(os.path.join(*parts), "#!/bin/sh\necho refused >&2\nexit 1\n")

    def test_the_projects_commit_msg_hook_still_runs(self):
        self.failing_hook(self.main, ".git", "hooks", "commit-msg")
        self.install()
        self.assertNotEqual(0, self.commit())

    def test_a_second_install_keeps_the_projects_hooks_path(self):
        self.failing_hook(self.main, ".githooks", "pre-commit")
        git(self.main, "config", "core.hooksPath", os.path.join(self.main, ".githooks"))
        self.install()
        self.install()
        self.assertNotEqual(0, self.commit())

    def test_a_project_hook_created_after_the_install_is_chained(self):
        git(self.main, "config", "core.hooksPath", ".husky/_")
        self.install()
        self.failing_hook(self.wt, ".husky", "_", "pre-commit")
        self.assertNotEqual(0, self.commit())

    def test_a_tilde_hooks_path_still_blocks_commits_in_a_task_worktree(self):
        home = os.path.join(self.tmp.name, "home")
        self.failing_hook(home, ".githooks", "pre-commit")
        git(self.main, "config", "core.hooksPath", "~/.githooks")
        with mock.patch.dict(os.environ, HOME=home):
            self.install()
            self.assertNotEqual(0, self.commit())

    def test_guards_in_a_later_yaml_block_of_the_profile_run(self):
        profile = os.path.join(self.tmp.name, "ctx", "project", "profile.md")
        put(profile, "# Profile\n\n```yaml\nname: demo\n```\n\nGuards:\n\n```yaml\nguards:\n  precommit: ['exit 1']\n```\n")
        self.install("--profile", profile)
        self.assertNotEqual(0, self.commit())


if __name__ == "__main__":
    unittest.main()
