import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_post as hp
import h0_tbase
import h0_tlife

PROFILE = """# Project profile

```yaml
project: demo
tracker:
  kind: github
  repo: acme/demo
default_base: origin/develop
pr_remote: origin
pr_commits: squash
post:
  issue: true
  assignee: "@me"
  after_comments: ["/agentic_review"]
```
"""

FAKE_GH = """#!/bin/sh
echo "$@" >> "$GH_LOG"
case "$*" in
  *"reviews(states:PENDING"*) if [ -n "$GH_PENDING" ]; then v=true; else v=false; fi
    echo '{"data":{"repository":{"pullRequest":{"id":"PR_1","reviews":{"nodes":[{"id":"R0","viewerDidAuthor":'$v'}]}}}}}'; exit 0 ;;
  *addPullRequestReviewThreadReply*) echo '{"data":{"addPullRequestReviewThreadReply":{"comment":{"id":"C1"}}}}'; exit 0 ;;
  *addPullRequestReview*) echo '{"data":{"addPullRequestReview":{"pullRequestReview":{"id":"R1","url":"u"}}}}'; exit 0 ;;
  *submitPullRequestReview*) echo '{"data":{"submitPullRequestReview":{"pullRequestReview":{"url":"https://github.com/acme/demo/pull/42#r"}}}}'; exit 0 ;;
esac
case "$1 $2" in
  "issue create") echo "https://github.com/acme/demo/issues/41" ;;
  "pr create") if [ -n "$GH_FAIL_PR" ]; then echo "boom" >&2; exit 1; fi; echo "https://github.com/acme/demo/pull/42" ;;
  *) echo ok ;;
esac
"""


def sh(*args, cwd):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class TestHelp(unittest.TestCase):
    def help_of(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as e:
            hp.main([*argv, "--help"])
        self.assertEqual(0, e.exception.code)
        return out.getvalue()

    def test_every_subcommand_has_a_help_line_and_send_says_it_pushes(self):
        text = self.help_of()
        listed = text.split("positional arguments:")[1].split("options:")[0]
        for name in ("prepare", "check", "show", "current", "send", "ready", "review", "log"):
            line = next((ln.strip() for ln in listed.splitlines() if ln.strip().split(" ")[0] == name), name)
            self.assertNotEqual(name, line, f"{name} has no help line")
        send = " ".join(self.help_of("send").split())
        for words in ("opens the issue", "pushes the branch", "opens the PR"):
            self.assertIn(words, send)


class PostCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.remote = os.path.join(root, "remote.git")
        sh("git", "init", "-q", "--bare", self.remote, cwd=root)
        self.main = os.path.join(root, "main")
        os.makedirs(self.main)
        for args in (("init", "-q", "-b", "develop"), ("config", "user.email", "t@e.st"), ("config", "user.name", "T"),
                     ("remote", "add", "origin", self.remote)):
            sh("git", *args, cwd=self.main)
        self.write(self.main, "a.txt", "base\n")
        sh("git", "add", "-A", cwd=self.main)
        sh("git", "commit", "-qm", "base", cwd=self.main)
        self.base = sh("git", "rev-parse", "HEAD", cwd=self.main)
        self.wt = os.path.join(root, "wt")
        sh("git", "worktree", "add", "-q", "-b", "h0/fix-it", self.wt, self.base, cwd=self.main)
        for i in (1, 2):
            self.write(self.wt, "a.txt", f"change {i}\n")
            sh("git", "commit", "-qam", f"step {i}", cwd=self.wt)
        self.ctx = os.path.join(self.main, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.write(os.path.join(self.ctx, "project"), "profile.md", PROFILE)
        self.d = h0_tlife.create(self.ctx, "fix-it", "change")
        with h0_tbase.editing(self.d) as t:
            t["stage"], t["status"] = "handover", "waiting:user"
            t["resources"] = {"branch": "h0/fix-it", "worktree": self.wt, "base_sha": self.base}
        self.write(self.d, "created.txt", f"main: {self.main}\n")
        self.write(self.d, "handover.md", "# Handover: fix it\n\n## In plain words\n\nIt was broken; now it works.\n\n"
                                          "## What's left before review\n\nNothing.\n")
        self.log = os.path.join(root, "gh.log")
        gh = os.path.join(root, "gh")
        self.write(root, "gh", FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        env = {"H0_GH": gh, "GH_LOG": self.log}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        for k in ("H0_RUN", "H0_STAGE", "GH_FAIL_PR"):
            os.environ.pop(k, None)

    def write(self, d, name, text):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def bundle(self, pr_body="Closes #{issue}.\n\nFixes it.\n"):
        pd = os.path.join(self.d, "post")
        self.write(pd, "post.json", json.dumps({
            "schema": 1, "pr_branch": "fix-it", "commit_message": "fix: it works\n\nCloses the bug.",
            "issue": {"title": "It is broken", "labels": ["database"]},
            "pr": {"title": "fix: it works", "labels": ["database"]}}))
        self.write(pd, "issue.md", "Steps to see it.\n")
        self.write(pd, "pr.md", pr_body)
        return hp.prepare(self.ctx, "fix-it")

    def calls(self):
        with open(self.log, encoding="utf-8") as f:
            return f.read().splitlines()

    def profile(self, old, new):
        self.write(os.path.join(self.ctx, "project"), "profile.md", PROFILE.replace(old, new))

    def reject_pushes(self):
        hook = os.path.join(self.remote, "hooks", "pre-receive")
        self.write(os.path.dirname(hook), "pre-receive", "#!/bin/sh\necho 'secret scanning: a.txt has a key' >&2\nexit 1\n")
        os.chmod(hook, os.stat(hook).st_mode | stat.S_IEXEC)
        return hook


class TestReadiness(PostCase):
    def test_no_bundle_is_state_none_with_its_reason(self):
        data = hp.show(self.ctx, "fix-it")
        self.assertEqual(data["state"], "none")
        self.assertIn("no bundle yet", data["problems"][0])

    def test_a_prepared_bundle_is_ready_and_shows_plain_words(self):
        self.assertEqual(self.bundle(), [])
        data = hp.show(self.ctx, "fix-it")
        self.assertEqual(data["state"], "ready")
        self.assertEqual(data["plain"], "It was broken; now it works.")
        self.assertEqual(data["after_comments"], ["/agentic_review"])
        self.assertEqual((data["pr_branch"], data["base"]), ("fix-it", "develop"))
        self.assertTrue(data["diffstat"])
        self.assertEqual(data["risks"], [])

    def test_show_carries_the_handovers_biggest_risks_with_what_to_do(self):
        self.write(self.d, "handover.md", "# Handover: fix it\n\n## Biggest risks\n\n"
                   "- **Copying breaks everywhere**\n  Why: shared helper.\n  Do: review `clip.js:32` (9 lines)\n"
                   "  Rating: who user\n- **Safari may refuse**\n  Why: untested.\n\n## Manual test script\n\nNone.\n")
        self.assertEqual(hp.show(self.ctx, "fix-it")["risks"], [
            {"risk": "Copying breaks everywhere", "do": "review `clip.js:32` (9 lines)"},
            {"risk": "Safari may refuse", "do": None}])

    def test_prepare_inside_the_running_handover_has_no_problem(self):
        with h0_tbase.editing(self.d) as t:
            t["status"] = "running"
        self.assertEqual(self.bundle(), [])

    def test_pr_without_issue_placeholder_is_a_problem(self):
        probs = self.bundle(pr_body="Fixes it.\n")
        self.assertTrue(any("{issue}" in p for p in probs))

    def test_rebased_branch_squashes_onto_the_new_base_only(self):
        self.bundle()
        self.write(self.main, "dev.txt", "develop work\n")
        sh("git", "add", "dev.txt", cwd=self.main)
        sh("git", "commit", "-qm", "develop moved", cwd=self.main)
        sh("git", "push", "-q", "origin", "develop", cwd=self.main)
        sh("git", "fetch", "-q", "origin", cwd=self.main)
        sh("git", "rebase", "-q", "develop", cwd=self.wt)
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual(sh("git", "rev-parse", f"{pushed}^", cwd=self.main), sh("git", "rev-parse", "develop", cwd=self.main))
        self.assertEqual(sh("git", "diff", "--name-only", f"{pushed}^", pushed, cwd=self.main), "a.txt")

    def test_open_blocking_question_is_a_problem(self):
        self.write(self.d, "questions.md", "## Q-1 which way?\nblocks: yes\n")
        self.assertTrue(any("blocking question" in p for p in self.bundle()))

    def test_commits_after_prepare_are_a_warning_not_a_problem(self):
        self.bundle()
        self.write(self.wt, "b.txt", "mine\n")
        sh("git", "add", "-A", cwd=self.wt)
        sh("git", "commit", "-qm", "my tweak", cwd=self.wt)
        data = hp.show(self.ctx, "fix-it")
        self.assertEqual(data["state"], "ready")
        self.assertEqual([c["subject"] for c in data["user_commits"]], ["my tweak"])
        self.assertTrue(any("not re-tested" in w for w in data["warnings"]))


class TestSend(PostCase):
    def test_send_squashes_pushes_opens_issue_and_draft_pr_comments_and_logs(self):
        self.bundle()
        sent = hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual(sh("git", "rev-list", "--count", f"{self.base}..{pushed}", cwd=self.main), "1")
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), pushed)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "")
        calls = self.calls()
        self.assertTrue(calls[0].startswith("issue create -R acme/demo --title It is broken"))
        self.assertIn("--draft", calls[1])
        self.assertIn("--label database", calls[1])
        self.assertEqual(calls[2], "pr comment 42 -R acme/demo --body /agentic_review")
        self.assertEqual((sent["issue"]["number"], sent["pr"]["number"]), (41, 42))
        task = h0_tbase.load(self.d)
        self.assertEqual((task["stage"], task["pr"]), ("pr-posted", 42))
        self.assertEqual(hp.show(self.ctx, "fix-it")["state"], "sent")
        with open(hp.log_path(self.ctx), encoding="utf-8") as f:
            row = json.loads(f.read().splitlines()[-1])
        self.assertEqual((row["pr"], row["mode"]), (42, "draft"))
        self.assertEqual(hp.edited(row), [])

    def test_pr_body_gets_the_issue_number(self):
        self.bundle()
        seen = {}
        real = hp.gh

        def spy(*args, cwd=None):
            if args[:2] == ("pr", "create"):
                with open(args[args.index("--body-file") + 1], encoding="utf-8") as f:
                    seen["body"] = f.read()
            return real(*args, cwd=cwd)
        with mock.patch.object(hp, "gh", spy):
            hp.send(self.ctx, "fix-it", "ready", out=lambda *_: None)
        self.assertTrue(seen["body"].startswith("Closes #41."))
        self.assertNotIn("##", seen["body"])
        self.assertNotIn("--draft", self.calls()[1])

    def test_failed_step_resumes_without_a_second_issue(self):
        self.bundle()
        os.environ["GH_FAIL_PR"] = "1"
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        del os.environ["GH_FAIL_PR"]
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertEqual(sum(1 for c in self.calls() if c.startswith("issue create")), 1)
        self.assertEqual(h0_tbase.load(self.d)["pr"], 42)

    def test_mode_can_change_until_the_pr_exists(self):
        self.bundle()
        os.environ["GH_FAIL_PR"] = "1"
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        del os.environ["GH_FAIL_PR"]
        hp.send(self.ctx, "fix-it", "ready", out=lambda *_: None)
        self.assertNotIn("--draft", [c for c in self.calls() if c.startswith("pr create")][-1])

    def test_failed_send_json_lists_done_steps(self):
        import contextlib
        import io
        self.bundle()
        os.environ["GH_FAIL_PR"] = "1"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hp.main(["--ctx", self.ctx, "send", "fix-it", "--mode", "draft", "--json"])
        del os.environ["GH_FAIL_PR"]
        out = json.loads(buf.getvalue())
        self.assertEqual((rc, out["ok"], out["steps_done"]), (1, False, ["issue", "commit", "push"]))

    def with_changelog(self, entry=None):
        self.write(os.path.join(self.ctx, "project"), "profile.md", PROFILE.replace(
            '  after_comments: ["/agentic_review"]\n',
            '  after_comments: ["/agentic_review"]\n  changelog:\n    files: "changelog/entries/*/*.json"\n'
            '    prefix: "{issue}_"\n'))
        if entry is not None:
            self.write(os.path.join(self.wt, "changelog", "entries", "bug"), "fix_it.json", json.dumps(entry, indent=4))
            sh("git", "add", "-A", cwd=self.wt)
            sh("git", "commit", "-qm", "changelog", cwd=self.wt)

    def test_a_change_without_a_changelog_entry_is_not_ready(self):
        self.with_changelog()
        self.assertTrue(any("no changelog entry" in p for p in self.bundle()))
        with open(os.path.join(self.d, "post", "post.json"), encoding="utf-8") as f:
            post = json.load(f)
        post["no_changelog"] = "dependency bump, nothing a user sees"
        self.write(os.path.join(self.d, "post"), "post.json", json.dumps(post))
        self.assertEqual([], hp.prepare(self.ctx, "fix-it"))

    def test_send_gives_the_changelog_entry_the_new_issue(self):
        self.with_changelog({"type": "bug", "message": "Fix it", "issue_number": None})
        self.assertEqual([], self.bundle())
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual(sh("git", "rev-list", "--count", f"{self.base}..{pushed}", cwd=self.main), "1")
        names = sh("git", "show", "--name-only", "--format=", pushed, cwd=self.main).split()
        self.assertIn("changelog/entries/bug/41_fix_it.json", names)
        self.assertNotIn("changelog/entries/bug/fix_it.json", names)
        entry = json.loads(sh("git", "show", f"{pushed}:changelog/entries/bug/41_fix_it.json", cwd=self.main))
        self.assertEqual((entry["issue_number"], entry["message"]), (41, "Fix it"))
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.wt), pushed)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.wt), "")
        self.assertTrue(os.path.isfile(os.path.join(self.wt, "changelog", "entries", "bug", "41_fix_it.json")))

    def test_an_entry_that_has_its_number_is_left_alone(self):
        self.with_changelog({"type": "bug", "message": "Fix it", "issue_number": 7})
        self.bundle()
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertIn("changelog/entries/bug/fix_it.json",
                      sh("git", "show", "--name-only", "--format=", pushed, cwd=self.main).split())

    def test_dirty_worktree_makes_the_bundle_not_ready(self):
        self.bundle()
        self.write(self.wt, "a.txt", "half done\n")
        self.assertEqual(hp.show(self.ctx, "fix-it")["state"], "draft")

    def test_user_edits_are_logged(self):
        self.bundle()
        self.write(os.path.join(self.d, "post"), "pr.md", "Closes #{issue}.\n\nFixes it, better words.\n")
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        with open(hp.log_path(self.ctx), encoding="utf-8") as f:
            row = json.loads(f.read().splitlines()[-1])
        self.assertEqual(row["edits"]["pr.md"], 2)
        self.assertEqual(hp.edited(row), ["pr.md"])

    def test_refuses_inside_a_queue_stage(self):
        self.bundle()
        os.environ["H0_RUN"] = "r1"
        try:
            with self.assertRaises(h0_tbase.Refused):
                hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        finally:
            del os.environ["H0_RUN"]
        self.assertFalse(os.path.exists(self.log))

    def test_without_gh_installed_the_bundle_is_not_ready_and_send_pushes_nothing(self):
        self.assertEqual(self.bundle(), [])
        os.environ["H0_GH"] = os.path.join(self.tmp.name, "no-such-gh")
        self.assertIn("gh is not installed", "\n".join(hp.problems_of(self.ctx, self.d, h0_tbase.load(self.d))))
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertIn("gh auth login", str(e.exception))
        self.assertEqual(subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/heads/fix-it"], cwd=self.remote,
                                        capture_output=True, check=False).returncode, 1)

    def test_a_command_that_cannot_start_is_a_refusal_not_a_traceback(self):
        os.environ["H0_GH"] = os.path.join(self.tmp.name, "no-such-gh")
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.gh("pr", "view", "1")
        self.assertIn("gh pr view failed", str(e.exception))

    def test_refuses_dirty_worktree(self):
        self.bundle()
        self.write(self.wt, "a.txt", "half done\n")
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertIn("uncommitted", str(e.exception))

    def test_a_fix_committed_after_a_refused_push_is_what_goes_out(self):
        self.bundle()
        hook = self.reject_pushes()
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        original = sh("git", "rev-parse", "refs/h0/pre-post/fix-it", cwd=self.main)
        self.write(self.wt, "a.txt", "key removed\n")
        sh("git", "commit", "-qam", "remove the key", cwd=self.wt)
        self.assertTrue(any("stopped send" in w for w in hp.show(self.ctx, "fix-it")["warnings"]))
        os.unlink(hook)
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual("key removed", sh("git", "show", f"{pushed}:a.txt", cwd=self.main))
        self.assertEqual(sh("git", "rev-parse", f"{pushed}^", cwd=self.main), self.base)
        self.assertEqual(original, sh("git", "rev-parse", "refs/h0/pre-post/fix-it", cwd=self.main))

    def test_a_checkout_without_a_pr_remote_posts_nothing(self):
        self.profile("pr_remote: origin", "pr_remote: none")
        self.assertTrue(any("pr_remote: none" in p for p in self.bundle()))
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertFalse(os.path.exists(self.log))

    def test_the_base_branch_is_never_the_pr_branch(self):
        sh("git", "push", "-q", "origin", "develop", cwd=self.main)
        self.bundle()
        path = os.path.join(self.d, "post", "post.json")
        post = hp.read_json(path)
        post["pr_branch"] = "develop"
        hp.write_json(path, post)
        self.assertTrue(any("base branch" in p for p in hp.prepare(self.ctx, "fix-it")))
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertEqual(self.base, sh("git", "rev-parse", "refs/heads/develop", cwd=self.remote))

    def stacked_child(self):
        wt = os.path.join(self.tmp.name, "child")
        sh("git", "worktree", "add", "-q", "-b", "h0/child", wt, "h0/fix-it", cwd=self.main)
        self.write(wt, "child.txt", "child\n")
        sh("git", "add", "-A", cwd=wt)
        sh("git", "commit", "-qm", "child", cwd=wt)
        d = h0_tlife.create(self.ctx, "child", "change")
        h0_tlife.set_field(d, "parent", "fix-it", user=True)
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = "handover", "waiting:user"
            t["resources"] = {"branch": "h0/child", "worktree": wt,
                              "base_sha": sh("git", "rev-parse", "h0/fix-it", cwd=self.main)}
        self.write(d, "created.txt", f"main: {self.main}\n")
        pd = os.path.join(d, "post")
        self.write(pd, "post.json", json.dumps({
            "schema": 1, "pr_branch": "child", "commit_message": "child", "issue": {"title": "c", "labels": []},
            "pr": {"title": "child", "labels": []}}))
        self.write(pd, "issue.md", "x\n")
        self.write(pd, "pr.md", "Closes #{issue}.\n")

    def test_a_stacked_change_waits_until_its_parents_commits_are_on_the_base_branch(self):
        self.stacked_child()
        self.assertTrue(any("stacked on fix-it" in p for p in hp.prepare(self.ctx, "child")))
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "child", "draft", out=lambda *_: None)
        self.assertFalse(os.path.exists(self.log))
        self.assertEqual("", sh("git", "branch", "--list", "child", cwd=self.remote))
        sh("git", "push", "-q", "origin", "h0/fix-it:develop", cwd=self.main)
        sh("git", "fetch", "-q", "origin", cwd=self.main)
        self.assertEqual([], hp.prepare(self.ctx, "child"))
        hp.send(self.ctx, "child", "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/child", cwd=self.remote)
        self.assertEqual("child", sh("git", "log", "--format=%s", f"origin/develop..{pushed}", cwd=self.main))

    def test_a_task_with_its_own_issue_is_sent_without_opening_another(self):
        with h0_tbase.editing(self.d) as t:
            t["issue"] = 7
        pd = os.path.join(self.d, "post")
        self.write(pd, "post.json", json.dumps({
            "schema": 1, "pr_branch": "fix-it", "commit_message": "fix: it works", "issue": None,
            "pr": {"title": "fix: it works", "labels": []}}))
        self.write(pd, "pr.md", "Closes #7.\n\nFixes it.\n")
        self.assertEqual([], hp.prepare(self.ctx, "fix-it"))
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.assertFalse(any(c.startswith("issue create") for c in self.calls()))
        self.assertEqual(h0_tbase.load(self.d)["pr"], 42)

    def test_a_retry_posts_only_the_after_comments_still_missing(self):
        self.profile('["/agentic_review"]', '["/agentic_review", "/second"]')
        self.bundle()
        flag = os.path.join(self.tmp.name, "fail-second")
        self.write(self.tmp.name, "fail-second", "")
        gh = os.environ["H0_GH"]
        self.write(self.tmp.name, "gh", FAKE_GH.replace(
            'case "$1 $2" in', f'case "$*" in *"--body /second"*) if [ -f {flag} ]; then exit 1; fi ;; esac\n'
                               'case "$1 $2" in'))
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        with self.assertRaises(h0_tbase.Refused):
            hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        os.unlink(flag)
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        comments = [c for c in self.calls() if c.startswith("pr comment")]
        self.assertEqual(["/agentic_review", "/second", "/second"], [c.split("--body ")[1] for c in comments])
        self.assertEqual(h0_tbase.load(self.d)["stage"], "pr-posted")

    def test_two_sends_at_once_open_one_issue_and_one_pr(self):
        self.bundle()
        gh = os.environ["H0_GH"]
        self.write(self.tmp.name, "gh", FAKE_GH.replace('case "$1 $2" in', 'sleep 1\ncase "$1 $2" in'))
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        cmd = [sys.executable, "-I", os.path.join(SCRIPTS, "h0-post.py"), "--ctx", self.ctx, "send", "fix-it",
               "--mode", "draft"]
        procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for _ in (1, 2)]
        outs = [p.communicate()[0] for p in procs]
        self.assertEqual([0, 1], sorted(p.returncode for p in procs))
        self.assertIn("another send of this task", "".join(outs))
        calls = self.calls()
        self.assertEqual((1, 1), (sum(c.startswith("issue create") for c in calls),
                                  sum(c.startswith("pr create") for c in calls)))
class TestHandoverCheck(PostCase):
    def check(self):
        import h0_tchecks
        c = type("C", (), {"ctx": self.ctx, "dir": self.d, "task": h0_tbase.load(self.d)})()
        return h0_tchecks.post_bundle_fails(c)

    def test_handover_needs_a_prepared_bundle_for_a_github_project(self):
        self.assertIn("no post/post.json", self.check()[0])
        self.bundle()
        self.assertEqual(self.check(), [])

    def test_not_needed_once_the_task_has_a_pr(self):
        with h0_tbase.editing(self.d) as t:
            t["pr"] = 7
        self.assertEqual(self.check(), [])


class FeedbackCase(PostCase):
    def setUp(self):
        super().setUp()
        self.bundle()
        hp.send(self.ctx, "fix-it", "draft", out=lambda *_: None)
        self.pr_head = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.fd = h0_tlife.create(self.ctx, None, "feedback", pr=42, change="fix-it")
        self.fid = h0_tbase.load(self.fd)["id"]
        self.fwt = os.path.join(self.tmp.name, "fwt")
        sh("git", "worktree", "add", "-q", "-b", f"h0/{self.fid}", self.fwt, self.pr_head, cwd=self.main)
        for i in (1, 2):
            self.write(self.fwt, "a.txt", f"feedback {i}\n")
            sh("git", "commit", "-qam", f"Keep zero keys {i}", cwd=self.fwt)
        with h0_tbase.editing(self.fd) as t:
            t["stage"], t["status"] = "replies", "waiting:user"
            t["resources"] = {"branch": f"h0/{self.fid}", "worktree": self.fwt, "base_sha": self.base,
                              "start_sha": self.pr_head,
                              "head_sha": sh("git", "rev-parse", "HEAD", cwd=self.fwt)}
        self.write(self.fd, "created.txt", f"main: {self.main}\n")
        self.write(os.path.join(self.fd, "snapshot"), "threads.md",
                   "# Open threads\n\n- thread-1 · PRRT_aa (comment 11) · reviewer-a · a.txt:1 · keep zero keys\n"
                   "- thread-2 · PRRT_bb (comment 12) · qodo-free-for-open-source-projects[bot] · a.txt:2 · dup rows\n"
                   "\n## Resolved\n\n- thread-0 · PRRT_zz · x · y · z\n")
        self.write(self.fd, "feedback.md", "| thread | reviewer |\n| thread-1 | a |\n| thread-2 | q |\n")
        os.environ["GH_LOG"] = self.log
        with open(self.log, "w", encoding="utf-8"):
            pass

    def fb_bundle(self, replies=None, skips=()):
        replies = replies if replies is not None else [{"thread": "thread-1", "body": "Fixed in {commit}."},
                                                       {"thread": "thread-2", "body": "Fixed: one row per key."}]
        self.write(os.path.join(self.fd, "post"), "post.json", json.dumps({
            "schema": 1, "kind": "feedback", "pr_branch": "fix-it",
            "summary": "Two fixes, details inline.", "replies": replies, "skips": list(skips), "pr_body": False}))
        return hp.prepare(self.ctx, self.fid)


class TestFeedback(FeedbackCase):
    def test_prepare_attaches_threads_and_marks_bots(self):
        self.assertEqual(self.fb_bundle(), [])
        data = hp.current(self.ctx, "fix-it")
        self.assertEqual((data["kind"], data["task"], data["state"]), ("feedback", self.fid, "ready"))
        r1, r2 = data["replies"]
        self.assertEqual((r1["node"], r1["reviewer"], r1["bot"], r2["bot"]), ("PRRT_aa", "reviewer-a", False, True))
        self.assertEqual(r1["ask"], "keep zero keys")

    def test_every_thread_needs_a_reply_or_a_skip(self):
        probs = self.fb_bundle(replies=[{"thread": "thread-1", "body": "ok"}])
        self.assertIn("no reply or skip for thread-2", probs)
        self.assertEqual(self.fb_bundle(replies=[{"thread": "thread-1", "body": "ok"}],
                                        skips=[{"thread": "thread-2", "why": "same as thread-1"}]), [])

    def test_send_draft_pushes_the_fix_commits_as_they_are_and_leaves_a_pending_review(self):
        self.fb_bundle()
        sent = hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual(sh("git", "rev-parse", f"{pushed}~2", cwd=self.main), self.pr_head)
        self.assertEqual(sh("git", "log", "--format=%s", f"{self.pr_head}..{pushed}", cwd=self.main),
                         "Keep zero keys 2\nKeep zero keys 1")
        calls = self.calls()
        self.assertTrue(any("addPullRequestReview(" in c for c in calls))
        replies = [c for c in calls if "addPullRequestReviewThreadReply" in c]
        self.assertEqual(len(replies), 2)
        self.assertIn(f"b=Fixed in {pushed[:10]}.", replies[0])
        self.assertFalse(any("submitPullRequestReview" in c for c in calls))
        self.assertEqual(sent["submit"], "left pending: submit it on GitHub")
        self.assertEqual(h0_tbase.load(self.fd)["status"], "done")
        self.assertEqual(hp.current(self.ctx, "fix-it")["kind"], "change")

    def test_a_shared_worktree_on_another_rounds_branch_is_left_alone(self):
        self.fb_bundle()
        sh("git", "switch", "-q", "-c", "h0/other-round", self.pr_head, cwd=self.fwt)
        hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        pushed = sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote)
        self.assertEqual(sh("git", "rev-parse", f"h0/{self.fid}", cwd=self.main), pushed)
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.fwt), self.pr_head)
        self.assertEqual(sh("git", "branch", "--show-current", cwd=self.fwt), "h0/other-round")

    def test_send_ready_submits_the_review(self):
        self.fb_bundle()
        hp.send(self.ctx, self.fid, "ready", out=lambda *_: None)
        self.assertTrue(any("submitPullRequestReview" in c for c in self.calls()))

    def test_moved_pr_refuses_before_anything_public(self):
        self.fb_bundle()
        other = os.path.join(self.tmp.name, "other")
        sh("git", "clone", "-q", "-b", "fix-it", self.remote, other, cwd=self.tmp.name)
        for args in (("config", "user.email", "o@e.st"), ("config", "user.name", "O"),
                     ("commit", "-q", "--allow-empty", "-m", "someone else")):
            sh("git", *args, cwd=other)
        sh("git", "push", "-q", "origin", "fix-it", cwd=other)
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        self.assertIn("PR moved", str(e.exception))
        self.assertFalse(any("mutation" in c for c in self.calls()))

    def test_round_head_missing_from_the_pr_refuses_instead_of_reviewing_it(self):
        self.fb_bundle()
        path = os.path.join(self.fd, "post", "post.json")
        with open(path, encoding="utf-8") as f:
            post = json.load(f)
        post["pr_head"] = post["prepared_head"]
        self.write(os.path.join(self.fd, "post"), "post.json", json.dumps(post))
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        self.assertIn("PR moved", str(e.exception))
        self.assertFalse(any("mutation" in c for c in self.calls()))
        self.assertEqual(sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote), self.pr_head)

    def test_a_round_already_on_the_pr_pushes_nothing(self):
        self.fb_bundle()
        sh("git", "push", "-q", "origin", f"h0/{self.fid}:refs/heads/fix-it", cwd=self.main)
        sent = hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        self.assertTrue(sent["push"].startswith("nothing to push"))
        self.assertTrue(any("addPullRequestReview(" in c for c in self.calls()))

    def test_a_round_redone_on_the_moved_pr_sends_its_new_commits(self):
        self.fb_bundle()
        other = os.path.join(self.tmp.name, "other")
        sh("git", "clone", "-q", "-b", "fix-it", self.remote, other, cwd=self.tmp.name)
        self.write(other, "theirs.txt", "x\n")
        for args in (("config", "user.email", "o@e.st"), ("config", "user.name", "O"), ("add", "-A"),
                     ("commit", "-q", "-m", "someone else"), ("push", "-q", "origin", "fix-it")):
            sh("git", *args, cwd=other)
        with self.assertRaises(h0_tbase.Refused) as e:
            hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        self.assertIn("run the round again", str(e.exception))
        sh("git", "fetch", "-q", "origin", "fix-it", cwd=self.fwt)
        moved = sh("git", "rev-parse", "FETCH_HEAD", cwd=self.fwt)
        sh("git", "rebase", "-q", moved, cwd=self.fwt)
        with h0_tbase.editing(self.fd) as t:
            t["resources"]["start_sha"] = moved
        self.assertEqual([], self.fb_bundle())
        hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.fwt),
                         sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote))

    def test_a_feedback_send_that_fails_midway_names_the_steps_it_did(self):
        self.fb_bundle()
        gh = os.environ["H0_GH"]
        self.write(self.tmp.name, "gh", FAKE_GH.replace(
            'echo \'{"data":{"addPullRequestReviewThreadReply"', 'echo boom >&2; exit 1; '
            'echo \'{"data":{"addPullRequestReviewThreadReply"'))
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hp.main(["--ctx", self.ctx, "send", self.fid, "--mode", "draft", "--json"])
        out = json.loads(buf.getvalue())
        self.assertEqual((1, ["commit", "push", "review"]), (rc, out["steps_done"]))

    def test_existing_pending_review_refuses(self):
        self.fb_bundle()
        os.environ["GH_PENDING"] = "1"
        try:
            with self.assertRaises(h0_tbase.Refused) as e:
                hp.send(self.ctx, self.fid, "draft", out=lambda *_: None)
        finally:
            del os.environ["GH_PENDING"]
        self.assertIn("pending review", str(e.exception))
        self.assertEqual(sh("git", "rev-parse", "refs/heads/fix-it", cwd=self.remote), self.pr_head)


class TestMarkReady(unittest.TestCase):
    def fake(self, draft):
        calls = []

        def gh(*args, cwd=None):
            calls.append(args)
            return json.dumps({"isDraft": draft}) if args[:2] == ("pr", "view") else ""
        return calls, mock.patch.object(hp, "gh", gh)

    def test_a_draft_goes_ready_once(self):
        calls, patch = self.fake(True)
        with patch:
            self.assertTrue(hp.mark_ready("acme/demo", 7, out=lambda *_: None))
        self.assertEqual(("pr", "ready", "7", "-R", "acme/demo"), calls[-1])
        calls, patch = self.fake(False)
        with patch:
            self.assertFalse(hp.mark_ready("acme/demo", 7, out=lambda *_: None))
        self.assertEqual(1, len(calls))

    def test_never_inside_a_queue_stage(self):
        calls, patch = self.fake(True)
        with patch, mock.patch.dict(os.environ, {"H0_STAGE": "handover"}), self.assertRaises(hp.Refused):
            hp.mark_ready("acme/demo", 7, out=lambda *_: None)
        self.assertEqual([], calls)


if __name__ == "__main__":
    unittest.main()
