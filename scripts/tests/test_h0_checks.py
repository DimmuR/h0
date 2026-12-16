import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_checks as hc
import h0_tbase
import h0_tchecks
import h0_tlife
import h0_tview

TASK_CLI = os.path.join(SCRIPTS, "h0-task.py")
CHECKS_CLI = os.path.join(SCRIPTS, "h0-checks.py")

TASK_MD = """# Export a table

## Acceptance criteria
- AC-1 the export answers with a CSV
- AC-2 a member can't export another workspace's table
- AC-3 the file looks right in a spreadsheet

## Approach constraints
- None: parity with the view export

## Sources
- none found
"""

INDEX = """# Acceptance checks

- AC-1 → ac-1.sh: GET the export, expect text/csv
- AC-2 → ac-2.py: another member's token, expect 403
- AC-3 → manual: how the file looks in a spreadsheet is taste
"""

PROFILE = """# profile

```yaml
accounts:
  - {email: admin@example.test, password: admin-pass, name: Admin, role: admin}
  - {email: member@example.test, password: member-pass, name: Member, role: member}
browser:
  executable: /usr/bin/chromium
  node_path: /opt/pw/node_modules
```
"""
PROMPTS = {"runs/run-self-check-r1/reviews-raw/prompts/disbelieve.md": "p\n"}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.d = h0_tlife.create(self.ctx, "4002-export", "change", title="Export", lane="full")
        self.acc = os.path.join(self.d, "checks", "acceptance")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, files, d=None):
        for name, text in files.items():
            path = os.path.join(d or self.d, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

    def checks(self, ac1="exit 0\n", ac2="import sys\nsys.exit(0)\n", index=INDEX):
        self.write({"task.md": TASK_MD, "checks/acceptance/index.md": index,
                    "checks/acceptance/ac-1.sh": ac1, "checks/acceptance/ac-2.py": ac2})

    def stage(self, stage, files=None, result=None, d=None, rounds=None):
        d = d or self.d
        h0_tlife.start(self.ctx, d, stage, "auto", run=f"run-{stage.replace(':', '-')}", rounds=rounds)
        self.write(files or {}, d)
        with open(os.path.join(d, "runs", f"run-{stage.replace(':', '-')}", "result.json"), "w", encoding="utf-8") as f:
            json.dump(result or {"outcome": "done"}, f)
        return h0_tlife.end(self.ctx, d, stage)

    def refine(self, **checks):
        self.checks(**checks)
        task, fails = self.stage("refine")
        self.assertEqual(fails, [])
        return task

    def cli(self, script, *args, env=None):
        return subprocess.run([sys.executable, "-I", script, "--ctx", self.ctx, *args], capture_output=True,
                              text=True, env=env, check=False)


class TestIndex(Case):
    def fails(self, index, files=()):
        self.write({"task.md": TASK_MD, "checks/acceptance/index.md": index,
                    **{f"checks/acceptance/{f}": "exit 0\n" for f in files}})
        return h0_tlife.probe(self.ctx, self.d, "refine")

    def test_every_ac_has_a_check_or_a_manual_reason(self):
        self.assertEqual(self.fails(INDEX, ("ac-1.sh", "ac-2.py")), [])

    def test_refine_without_an_index_fails(self):
        self.write({"task.md": TASK_MD})
        self.assertIn("checks/acceptance/index.md missing", h0_tlife.probe(self.ctx, self.d, "refine")[0])

    def test_missing_line_file_reason_and_unknown_ac_are_named(self):
        index = "- AC-1 → ac-1.sh: csv\n- AC-2 → manual:\n- AC-9 → manual: not ours\n- AC-4 → ac-4.ts: typed\n"
        self.assertEqual(self.fails(index), [
            "AC-1: checks/acceptance/ac-1.sh missing",
            "AC-2: no check file and no 'manual: <why>' in checks/acceptance/index.md",
            "AC-9 in checks/acceptance/index.md is not an AC of task.md",
            "AC-4 in checks/acceptance/index.md is not an AC of task.md",
            "AC-3 has no line in checks/acceptance/index.md"])

    def test_holds_today_marks_a_check_that_passes_on_base(self):
        rows = h0_tchecks.parse_index("- AC-1 → ac-1.sh, holds today: stays\n- AC-2 → ac-2.py: new\n"
                              "- AC-3 → manual: holds today by taste\n")
        self.assertEqual([r["holds_today"] for r in rows], [True, False, False])

    def test_lint_refuses_networkidle_in_a_check_or_its_lib(self):
        self.checks()
        self.write({"checks/acceptance/lib.mjs": "await page.waitForLoadState('networkidle')\n"})
        self.assertEqual([p.split(":")[0] for p in hc.lint(self.ctx, "4002-export")], ["lib.mjs"])

    def test_lint_finds_a_check_that_does_not_parse(self):
        self.checks(ac1="if then fi\n", ac2="def (\n")
        problems = hc.lint(self.ctx, "4002-export")
        self.assertEqual([p.split(":")[0] for p in problems], ["AC-1", "AC-2"])


class TestLock(Case):
    def test_refine_locks_the_checks(self):
        task = self.refine()
        acc = task["acceptance"]
        self.assertEqual((acc["by"], acc["run"], sorted(acc["files"])), ("refine", "run-refine",
                                                                        ["ac-1.sh", "ac-2.py", "index.md"]))

    def test_a_later_stage_that_changed_a_check_is_refused_and_blocks(self):
        self.refine()
        task, fails = self.stage("plan", files={"checks/acceptance/ac-2.py": "pass\n"})
        self.assertEqual((task["stage"], task["status"], task["history"][-1]["outcome"]),
                         ("refine", "blocked:failed", "failed"))
        self.assertIn("the acceptance checks changed after refine (ac-2.py)", fails[-1])
        self.assertIn("ac-2.py", h0_tview.show(self.ctx, self.d))

    def test_run_results_are_not_a_change(self):
        self.refine()
        self.write({"checks/acceptance/results-plan.md": "x", "checks/acceptance/results-plan/ac-1.log": "x"})
        task, fails = self.stage("plan", files={"plan.md": "# plan\n"})
        self.assertEqual(task["status"], "ready")
        self.assertNotIn("changed after refine", " ".join(fails))

    def test_the_user_relocks_with_a_reason_and_the_old_lock_is_kept(self):
        first = self.refine()["acceptance"]["hash"]
        self.write({"checks/acceptance/ac-1.sh": "exit 1\n"})
        r = self.cli(TASK_CLI, "relock-checks", "4002-export")
        self.assertEqual(r.returncode, 2)
        r = self.cli(TASK_CLI, "relock-checks", "4002-export", "--why", "the CSV header is Name, not name")
        self.assertEqual(r.returncode, 0, r.stderr)
        acc = h0_tbase.load(self.d)["acceptance"]
        self.assertTrue(acc["by"].startswith("user"))
        self.assertEqual((acc["why"], acc["history"][0]["hash"]), ("the CSV header is Name, not name", first))
        self.assertNotEqual(acc["hash"], first)
        self.assertEqual(h0_tchecks.checks_changed(self.d, h0_tbase.load(self.d)), None)

    def test_a_stage_run_relocks_only_with_a_proof(self):
        first = self.refine()["acceptance"]["hash"]
        self.write({"checks/acceptance/ac-1.sh": "exit 1\n"})
        repair = os.path.join(self.d, "runs", "r7", "check-repair.md")
        with mock.patch.dict(os.environ, {"H0_STAGE": "implement:p1", "H0_RUN": "r7"}):
            with self.assertRaisesRegex(h0_tbase.Refused, "only with --proof"):
                h0_tlife.relock_checks(self.d, "looks wrong")
            with self.assertRaisesRegex(h0_tbase.Refused, "no such file in the task folder"):
                h0_tlife.relock_checks(self.d, "looks wrong", proof=repair)
            outside = os.path.join(self.tmp.name, "check-repair.md")
            self.write({"check-repair.md": "ac-1.sh: verdict: same\n"}, self.tmp.name)
            with self.assertRaisesRegex(h0_tbase.Refused, "no such file in the task folder"):
                h0_tlife.relock_checks(self.d, "looks wrong", proof=outside)
            self.write({"runs/r7/check-repair.md": "ac-1.sh: selector fixed; verdict: less, drops the 403\n"})
            with self.assertRaisesRegex(h0_tbase.Refused, "no 'verdict: same' line for ac-1.sh"):
                h0_tlife.relock_checks(self.d, "selector", proof=repair)
            self.write({"runs/r7/check-repair.md": "ac-1.sh: selector fixed; verdict: same\n"})
            task = h0_tlife.relock_checks(self.d, "selector", proof=repair)
        acc = task["acceptance"]
        self.assertEqual((acc["by"], acc["run"], acc["proof"]), ("h0 (implement:p1)", "r7", "runs/r7/check-repair.md"))
        self.assertEqual(acc["history"][0]["hash"], first)
        self.write({"checks/acceptance/ac-1.sh": "exit 3\n",
                    "questions.md": "## Q-3 AC-1 reworded\nAnswer: A (decider)\n## Q-4 AC-1 again\nAnswer: A (user)\n"})
        with mock.patch.dict(os.environ, {"H0_STAGE": "fix", "H0_RUN": "r8"}):
            with self.assertRaisesRegex(h0_tbase.Refused, "no question the user answered"):
                h0_tlife.relock_checks(self.d, "AC-1 reworded", proof="questions.md#Q-3")
            self.assertEqual(h0_tlife.relock_checks(self.d, "AC-1 reworded", proof="questions.md#Q-4")["acceptance"]["proof"],
                             "questions.md#Q-4")

    def test_relock_needs_a_complete_index(self):
        self.refine()
        self.write({"checks/acceptance/index.md": "- AC-1 → ac-1.sh: csv\n"})
        with self.assertRaisesRegex(h0_tbase.Refused, "AC-2 has no line"):
            h0_tlife.relock_checks(self.d, "dropped two")

    def test_a_feedback_task_is_held_to_its_change_tasks_checks(self):
        self.refine()
        fb = h0_tlife.create(self.ctx, kind="feedback", change="4002-export")
        self.write({"checks/acceptance/index.md": INDEX + "- AC-4 → manual: new\n"})
        task, fails = self.stage("snapshot", files={"snapshot/x.md": "x"}, d=fb)
        self.assertEqual(task["status"], "blocked:failed")
        self.assertIn("changed after refine (index.md)", fails[-1])


class FakeApp(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"name\nrow\n" if self.path == "/export" else b"no"
        self.send_response(200 if self.path == "/export" else 404)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestRunner(Case):
    def setUp(self):
        super().setUp()
        self.write({"project/profile.md": PROFILE}, self.ctx)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeApp)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        super().tearDown()

    def test_pass_fail_and_manual_go_to_the_results(self):
        self.refine(ac1='curl -sf "$H0_API_URL/export" | grep -q name\n',
                    ac2='import os, sys\nprint("expected 403, got 200 for", os.environ["H0_USER_EMAIL"])\nsys.exit(1)\n')
        r = self.cli(CHECKS_CLI, "run", "4002-export", "--url", self.url, "--label", "proof")
        self.assertEqual(r.returncode, 1, r.stderr)
        with open(os.path.join(self.acc, "results-proof.json"), encoding="utf-8") as f:
            res = json.load(f)
        self.assertEqual([(x["ac"], x["result"]) for x in res["results"]],
                         [("AC-1", "pass"), ("AC-2", "fail"), ("AC-3", "manual")])
        self.assertEqual(res["counts"], {"pass": 1, "fail": 1, "error": 0, "manual": 1})
        self.assertEqual(res["checks"], h0_tbase.load(self.d)["acceptance"]["hash"])
        with open(os.path.join(self.acc, "results-proof.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("expected 403, got 200 for member@example.test", md)
        self.assertIn("| AC-2 | ac-2.py | fail (exit 1) |", md)

    def test_the_proof_on_base_names_each_broken_check(self):
        index = INDEX.replace("ac-2.py:", "ac-2.py, holds today:") + "- AC-4 → ac-4.sh: x\n- AC-5 → ac-5.sh: y\n"
        self.checks(ac1='echo "expected 403, got 200"; exit 1\n', ac2="import sys\nsys.exit(0)\n", index=index)
        self.write({"task.md": TASK_MD.replace("- AC-3", "- AC-4 x\n- AC-5 y\n- AC-3"),
                    "checks/acceptance/ac-4.sh": "exit 0\n", "checks/acceptance/ac-5.sh": "exit 2\n"})
        r = self.cli(CHECKS_CLI, "run", "4002-export", "--url", self.url, "--base")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(r.stdout.splitlines()[1:], [
            "AC-4 broken: passes on base: it doesn't see the behaviour the criterion asks for",
            "AC-5 broken: errors on base: it could not check (setup, a selector, a control or a timeout)"])
        with open(os.path.join(self.acc, "results-base.json"), encoding="utf-8") as f:
            res = json.load(f)
        self.assertEqual(res["broken"], 2)
        with open(os.path.join(self.acc, "results-base.md"), encoding="utf-8") as f:
            self.assertIn("Proof on base: 2 broken", f.read())

    def test_the_environment_contract(self):
        self.checks(ac2="import json, os, sys\n"
                        "keys = ['H0_BASE_URL', 'H0_API_URL', 'H0_ADMIN_EMAIL', 'H0_BROWSER', 'NODE_PATH', 'H0_CHECK_OUT']\n"
                        "print(json.dumps({k: os.environ.get(k) for k in keys}))\n"
                        "out = os.path.realpath(os.environ['H0_CHECK_OUT'])\n"
                        "print(len(json.loads(os.environ['H0_ACCOUNTS'])), os.path.realpath(os.getcwd()) == out)\n"
                        "sys.exit(2)\n")
        summary, _ = hc.run(self.ctx, "4002-export", url=self.url, label="env")
        row = summary["results"][1]
        self.assertEqual(row["result"], "error")
        seen = json.loads(row["tail"].splitlines()[0])
        self.assertEqual((seen["H0_BASE_URL"], seen["H0_API_URL"], seen["H0_ADMIN_EMAIL"], seen["H0_BROWSER"]),
                         (self.url, self.url, "admin@example.test", "/usr/bin/chromium"))
        self.assertTrue(seen["NODE_PATH"].startswith("/opt/pw/node_modules"))
        self.assertTrue(seen["H0_CHECK_OUT"].endswith("checks/acceptance/results-env/ac-2"))
        self.assertEqual(row["tail"].splitlines()[1], "2 True")

    def test_a_check_past_its_timeout_is_killed_as_an_error(self):
        self.checks(ac1="sleep 30\n")
        summary, _ = hc.run(self.ctx, "4002-export", url=self.url, label="slow", timeout=1)
        row = summary["results"][0]
        self.assertEqual((row["result"], row["tail"].splitlines()[0]), ("error", "timed out after 1 s"))
        self.assertLess(row["seconds"], 10)

    def test_an_app_that_does_not_answer_runs_no_check(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.checks(ac1="touch ran\n")
        summary, _ = hc.run(self.ctx, "4002-export", url=f"http://127.0.0.1:{port}", label="down")
        self.assertEqual([x["result"] for x in summary["results"]], ["error", "error", "manual"])
        self.assertFalse(os.path.exists(os.path.join(self.acc, "results-down", "ac-1", "ran")))

    def test_the_label_follows_the_running_stage(self):
        self.refine()
        h0_tlife.start(self.ctx, self.d, "plan", "auto", run="p")
        self.assertEqual(hc.default_label(h0_tbase.load(self.d)), "plan")

    def test_a_feedback_task_records_its_own_worktree_head_and_keeps_its_own_results(self):
        self.refine()
        fb = h0_tlife.create(self.ctx, kind="feedback", change="4002-export")
        wt = tempfile.mkdtemp()
        git = ["git", "-C", wt, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git[:3] + ["init", "-q"], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "x"], check=True)
        head = subprocess.run(git[:3] + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        task = h0_tbase.load(fb)
        task["resources"] = {"worktree": wt}
        h0_tbase.write_atomic(fb, task)
        summary, _ = hc.run(self.ctx, task["id"], url=self.url, label="self-check-r1")
        self.assertEqual(head, summary["head"])
        self.assertEqual(f"{task['id']}-self-check-r1", summary["label"])
        self.assertFalse(os.path.exists(os.path.join(self.acc, "results-self-check-r1.json")))


class TestIds(Case):
    def test_a_feedback_task_continues_its_change_tasks_counters(self):
        self.refine()
        self.write({"decisions.md": "D-46 keep the width\n"})
        fb = h0_tlife.create(self.ctx, kind="feedback", change="4002-export")
        self.assertEqual("D-47", h0_tbase.next_id(fb, "D"))
        self.assertEqual("D-48", h0_tbase.next_id(self.d, "D"))


class TestStagesUseTheResults(Case):
    def results(self, label, ac2):
        rows = [{"ac": "AC-1", "result": "pass"}, {"ac": "AC-2", "result": ac2}]
        self.write({f"checks/acceptance/results-{label}.json": json.dumps(
            {"checks": h0_tbase.load(self.d)["acceptance"]["hash"], "results": rows})})

    def to_self_check(self):
        self.refine()
        plan = "## Sources\n- `task.md`: the criteria\n## Scope of the diff\n## Risk and test map\n- AC-1 t\n- AC-2 t\n- AC-3 t\n## Progress\n### Phase 1\n- [x] 1.1 ok — abc1234\n"
        for stage, files in (("plan", {"plan.md": plan}), ("plan-check", {"plan-review.md": "Verdict: ok\n"}),
                             ("implement:p1", {})):
            self.assertEqual(self.stage(stage, files=files)[1], [], stage)

    def test_proof_needs_every_check_passing_or_unproven(self):
        self.to_self_check()
        self.results("self-check-r1", "pass")
        report = {"self-check/r1/report.md": "## Patch\nnone\n", "self-check/r1/pr-comments.md": "none\n", **PROMPTS}
        self.assertEqual(self.stage("self-check:r1", files=report)[1], [])
        self.results("proof", "fail")
        proof = "- AC-1 [csv](checks/acceptance/results-proof.json)\n- AC-3 unproven: taste\n"
        h0_tlife.start(self.ctx, self.d, "proof", "auto", run="proof")
        self.write({"proof.md": proof})
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "proof"),
                         ["AC-2 acceptance check: fail, and proof.md has no 'AC-2 unproven: <why>' line"])
        self.write({"proof.md": proof + "- AC-2 unproven: contradicts the AC: a member got the CSV\n"})
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "proof"), [])

    def test_the_last_self_check_round_runs_the_checks_and_reports_a_failure(self):
        self.to_self_check()
        report = {"self-check/r1/report.md": "## Patch\nnone\n", "self-check/r1/pr-comments.md": "none\n", **PROMPTS}
        last = {"outcome": "done", "again": False}
        _, fails = self.stage("self-check:r1", files=report, result=last)
        self.assertEqual(fails, [("acceptance checks not run: checks/acceptance/results-self-check-r1.json missing "
                                 "(h0-checks.py run 4002-export)")])
        self.results("self-check-r1", "fail")
        task, fails = self.stage("self-check:r1", files=report, result=last)
        self.assertEqual(task["status"], "blocked:failed")
        self.assertEqual(fails, ["AC-2 acceptance check: fail, and self-check/r1/report.md has no row for it"])
        h0_tlife.unblock(self.d)
        report["self-check/r1/report.md"] = "## Decision needed\n| B-1 | major | AC-2 check fails: a member gets the CSV |\n"
        task, fails = self.stage("self-check:r1", files=report, result=last)
        self.assertEqual((fails, task["stage"]), ([], "self-check:r1"))

    def test_a_self_check_round_without_again_is_the_last_and_reports_a_failing_check(self):
        self.to_self_check()
        self.results("self-check-r1", "fail")
        report = {"self-check/r1/report.md": "## Patch\nnone\n", "self-check/r1/pr-comments.md": "none\n", **PROMPTS}
        _, fails = self.stage("self-check:r1", files=report, result={"outcome": "done"})
        self.assertEqual(fails, ["AC-2 acceptance check: fail, and self-check/r1/report.md has no row for it"])

    def test_the_self_check_round_at_the_cap_is_the_last_even_when_it_asks_again(self):
        self.to_self_check()
        for n in (1, 2, 3):
            self.results(f"self-check-r{n}", "fail")
            report = {f"self-check/r{n}/report.md": "## Patch\nnone\n", f"self-check/r{n}/pr-comments.md": "none\n",
                      f"runs/run-self-check-r{n}/reviews-raw/prompts/disbelieve.md": "p\n"}
            _, fails = self.stage(f"self-check:r{n}", files=report, result={"outcome": "done", "again": True})
        self.assertEqual(fails, ["AC-2 acceptance check: fail, and self-check/r3/report.md has no row for it"])
        self.assertNotEqual(h0_tlife.next_stage(self.d), "self-check:r4")

    def test_a_round_started_with_fewer_rounds_than_the_cap_is_the_last_and_reports_a_failing_check(self):
        self.to_self_check()
        self.results("self-check-r1", "fail")
        report = {"self-check/r1/report.md": "## Patch\nnone\n", "self-check/r1/pr-comments.md": "none\n", **PROMPTS}
        _, fails = self.stage("self-check:r1", files=report, result={"outcome": "done", "again": True}, rounds=1)
        self.assertEqual(fails, ["AC-2 acceptance check: fail, and self-check/r1/report.md has no row for it"])
        report["self-check/r1/report.md"] = "## Decision needed\n| B-1 | major | AC-2 check fails |\n"
        task, fails = self.stage("self-check:r1", files=report, result={"outcome": "done", "again": True}, rounds=1)
        self.assertEqual((fails, task["stage"]), ([], "self-check:r1"))
        self.assertNotEqual(h0_tlife.next_stage(self.d), "self-check:r2")

    def free(self, task):
        if task["status"].startswith("blocked:"):
            h0_tlife.unblock(self.d)

    def test_the_last_self_check_round_needs_related_tests_green_where_the_profile_has_them(self):
        self.to_self_check()
        self.results("self-check-r1", "pass")
        self.write({"project/profile.md": "```yaml\nrelated_runs:\n  - {match: [\"src/*\"], cmd: \"t {files}\"}\n```\n"},
                   self.ctx)
        report = {"self-check/r1/report.md": "## Patch\nnone\n", "self-check/r1/pr-comments.md": "none\n", **PROMPTS}
        last = {"outcome": "done", "again": False}
        task, fails = self.stage("self-check:r1", files=report, result=last)
        self.assertEqual(len(fails), 1)
        self.assertTrue(fails[0].startswith("related tests not run: self-check/r1/related.json missing"), fails)
        red = {"head": "abc", "green": False, "runs": [{"name": "fe", "broken": None, "new": ["test/a.spec.js"]}]}
        self.free(task)
        task, fails = self.stage("self-check:r1", files={**report, "self-check/r1/related.json": json.dumps(red)}, result=last)
        self.assertEqual(fails, ["related tests red: test/a.spec.js"])
        self.free(task)
        green = dict(red, green=True, runs=[{"name": "fe", "broken": None, "new": [], "flaky": ["test/a.spec.js"]}])
        task, fails = self.stage("self-check:r1", files={**report, "self-check/r1/related.json": json.dumps(green)},
                                 result=last)
        self.assertEqual(fails, [])


class TestRunId(unittest.TestCase):
    def test_time_is_spelled_in_letters(self):
        import datetime
        rid = hc.run_id("proof", datetime.datetime(2026, 11, 17, 1, 9, 28))
        self.assertEqual(rid, "proof-abajci")
        long = hc.run_id("3444-local-bank-feed-import-order-fb1-self-check-r1", datetime.datetime(2026, 11, 17, 1, 9, 28))
        self.assertLessEqual(len(long), 48)
        self.assertTrue(long.startswith("3444-local-bank-feed-import-order-fb1") and long.endswith("-abajci"))


if __name__ == "__main__":
    unittest.main()
