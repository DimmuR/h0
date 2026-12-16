import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_guard

BLOCKED = [
    "git push origin HEAD",
    "cd /w && git add -A && git commit -qm x && git push -q origin h0/x",
    "git -C /w push --force-with-lease=b:abc origin b",
    "timeout 60 git push origin b",
    "FOO=1 git push",
    "git status\ngit push origin b",
    "echo $(git push origin b)",
    'R=$(gh api graphql -f query=\'mutation($pr:ID!){addPullRequestReview(input:{pullRequestId:$pr}){pullRequestReview{id}}}\' -f pr=X)',
    "gh api graphql -f query='\nmutation { submitPullRequestReview(input:{}) { clientMutationId } }'",
    "gh pr edit 4150 --add-reviewer reviewer-a",
    "gh pr review 4150 --approve",
    "gh pr comment 4150 -b hi",
    "gh pr create --draft -t x -b y",
    "gh pr ready 4150",
    "gh issue create -t x -b y",
    "gh api -X POST repos/o/r/pulls/1/reviews --input r.json",
    "gh api --method=PATCH repos/o/r/pulls/1 -f body=x",
    "gh api repos/o/r/issues/1/comments -f body=hi",
    "/usr/bin/gh pr merge 1",
    "bash -c 'cd /w && git push origin b'",
    "eval \"git push origin b\"",
    "bash -lc 'git push origin b'",
    "sh -ec 'git push'",
    "git -c alias.p=push p origin b",
    "gh run rerun 49232733918 --failed",
    "gh workflow run ci.yml",
    "git subtree push --prefix=x origin main",
    "git subtree -P x push origin main",
]
ALLOWED = [
    "git status && git log --oneline -3",
    "git -C /w log --format=%H -1",
    "git commit -qm 'push the fix later'",
    "echo 'git push origin b'",
    "gh pr view 4150 --json headRefOid",
    "gh pr list --search review-requested:@me",
    "gh pr diff 4150",
    "gh api repos/o/r/pulls/4150/reviews --paginate",
    "gh api graphql -f query='{ repository(owner:\"o\", name:\"r\") { pullRequest(number:1) { id } } }'",
    "gh api -X GET repos/o/r/pulls -f state=open",
    "grep -rn 'gh pr edit' skills",
    "python3 h0-post.py prepare t",
    "bash -c 'git log -1'",
    "gh run view 49232733918 --log-failed",
    "gh pr checks 4171",
    "git subtree split --prefix=x -b y",
]
COMPOUND_BLOCKED = [
    "# push the fix to the PR\ngit push origin HEAD",
    "# don't force\ngit push origin HEAD",
    "git status # check first\ngit push origin HEAD",
    "gh api repos/o/r/pulls/5/comments \\\n  -f body='Fixed'",
    "gh api \\\n  --method POST \\\n  repos/o/r/issues/5/comments -f body=hi",
    "git \\\n  push origin HEAD",
    "if git diff --quiet; then git push origin HEAD; fi",
    "for b in a b; do git push origin $b; done",
    "while true; do git push; done",
    "if ! git push origin HEAD; then echo no; fi",
    "{ git push origin HEAD; }",
    "(cd /w || exit 1; git push)",
    "f() { git push; }; f",
    "echo \\\"\ngit push",
    "gh pr -R o/r comment 5 --body hi",
    "gh issue --repo o/r comment 5 --body hi",
    "gh pr --repo=o/r edit 5 --add-label x",
    "gh api graphql -F query=@reply.graphql -f id=X",
    "echo 5 | xargs -I {} gh pr comment {} --body hi",
    "timeout -s KILL 60 git push origin HEAD",
    "nice -n 10 git push",
    "find . -maxdepth 0 -exec git push \\;",
    "gh release create v1",
    "gh label create x",
    "gh gist create notes.md",
    "gh pr lock 5",
    "gh alias set pc 'pr comment'",
]
COMPOUND_ALLOWED = [
    "# just look\ngit status",
    "git log --oneline -3 # no push here",
    "echo $# ${#x}",
    "for b in a b; do git log -1 $b; done",
    "if git diff --quiet; then echo clean; fi",
    "gh pr -R o/r view 5 --json state",
    "gh api \\\n  repos/o/r/pulls/5/comments --paginate",
    "gh release view v1",
]


class Guard(unittest.TestCase):
    def test_blocks_what_reaches_github(self):
        for cmd in BLOCKED:
            self.assertIsNotNone(queue_guard.refused(cmd), cmd)

    def test_lets_reads_and_local_work_through(self):
        for cmd in ALLOWED:
            self.assertIsNone(queue_guard.refused(cmd), cmd)

    def test_judges_every_command_in_multiline_and_compound_shell(self):
        for cmd in COMPOUND_BLOCKED:
            self.assertIsNotNone(queue_guard.refused(cmd), cmd)
        for cmd in COMPOUND_ALLOWED:
            self.assertIsNone(queue_guard.refused(cmd), cmd)

    def test_blocks_push_through_a_git_alias_already_configured(self):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            subprocess.run(["git", "init", "-q", d], check=True, env=env)
            for name, value in (("up", "push"), ("ship", "up --force"), ("pp", "!git push origin HEAD"),
                                ("lg", "log --oneline")):
                subprocess.run(["git", "-C", d, "config", f"alias.{name}", value], check=True, env=env)
            self.assertIsNotNone(queue_guard.refused(f"git -C {d} up origin main"))
            self.assertIsNotNone(queue_guard.refused(f"git -C {d} ship"))
            self.assertIsNotNone(queue_guard.refused(f"cd x && git -C {d} pp"))
            self.assertIsNone(queue_guard.refused(f"git -C {d} lg -3"))
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "queue_guard.py")
            r = subprocess.run([sys.executable, "-I", script], cwd=d, env=env, capture_output=True, text=True,
                               input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "git up origin main"}}),
                               check=False)
            self.assertEqual(2, r.returncode)
        self.assertIsNotNone(queue_guard.refused("git send-pack origin main"))

    def test_hook_exit_codes(self):
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "queue_guard.py")

        def run(payload):
            return subprocess.run([sys.executable, "-I", script], input=json.dumps(payload), capture_output=True,
                                  text=True, check=False)
        r = run({"tool_name": "Bash", "tool_input": {"command": "git push"}})
        self.assertEqual(2, r.returncode)
        self.assertIn("auto switch", r.stderr)
        self.assertEqual(0, run({"tool_name": "Bash", "tool_input": {"command": "git status"}}).returncode)
        self.assertEqual(0, run({"tool_name": "Read", "tool_input": {"file_path": "x"}}).returncode)
        self.assertEqual(0, run({"tool_name": "Write", "tool_input": {"file_path": "/c/tasks/t/notes.md"}}).returncode)

    def test_queue_runs_cant_touch_the_switches(self):
        g = queue_guard.switch_touched
        self.assertTrue(g("Write", {"file_path": "/p/_h0_context/queue/stages.json"}))
        self.assertTrue(g("Edit", {"file_path": "/p/_h0_context/queue/auto-sent.json"}))
        self.assertTrue(g("Bash", {"command": "python3 $H0/scripts/h0-queue.py auto reviews send"}))
        self.assertTrue(g("Bash", {"command": "python3 $H0/scripts/h0-queue.py --ctx /p/_h0_context auto 7 on --kind review"}))
        self.assertTrue(g("Write", {"file_path": "/p/_h0_context/queue/auto-items.json"}))
        self.assertTrue(g("Bash", {"command": "jq '.auto_github.reviews=true' s > t"}))
        self.assertTrue(g("Bash", {"command": "bash -c 'python3 h0-queue.py auto 7 on --kind review'"}))
        self.assertTrue(g("Bash", {"command": "python3 -c 'import h0_queue; h0_queue.main([\"auto\", \"7\", \"on\"])'"}))
        self.assertTrue(g("Bash", {"command": "python3 h0-que''ue.py a\\uto 7 on"}))
        self.assertFalse(g("Bash", {"command": "python3 $H0/scripts/h0-queue.py add --pr 7"}))
        self.assertTrue(g("Bash", {"command": 'python3 h0-queue.py --ctx "/p/my ctx" auto 7 on --kind review'}))
        self.assertTrue(g("Bash", {"command": "cd x && H=1 timeout 9 python3 $H0/scripts/h0-queue.py -q auto 7 on"}))
        self.assertTrue(g("Bash", {"command": "jq '.auto_push.code=true' s > t"}))
        self.assertTrue(g("Bash", {"command": "sed -i s/false/true/ _h0_context/queue/stages.json"}))
        self.assertFalse(g("Bash", {"command": "cat _h0_context/queue/stages.json"}))
        self.assertFalse(g("Write", {"file_path": "/p/_h0_context/tasks/t/result.json"}))


if __name__ == "__main__":
    unittest.main()
