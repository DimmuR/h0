import glob
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_tbase
import h0_tchecks
import h0_tlife
import h0_tview

CLI = os.path.join(SCRIPTS, "h0-task.py")

TASK_MD = """# Hide a notebook

## Acceptance criteria
- AC-1 admins block
- AC-2 authors see it

## Approach constraints
- reuse reject

## Sources
- none found
"""

INDEX = "- AC-1 → manual: the block menu is checked by hand\n- AC-2 → manual: authors are checked by hand\n"

PLAN = """# plan

## Sources
- `task.md`: the criteria

## Scope of the diff
| file | why |

## Risk and test map
- AC-1 test_block
- AC-2 test_author_view

## Progress

### Phase 1: backend
- [x] 1.1 tests pass — abc1234

### Phase 2: frontend
- [x] 2.1 tests pass — def5678
"""

ARTIFACTS = {
    "refine": {"task.md": TASK_MD, "checks/acceptance/index.md": INDEX},
    "plan": {"plan.md": PLAN},
    "plan-check": {"plan-review.md": "Verdict: ok\n\n| sev | finding | triage |\n| major | x | applied |\n"},
    "implement:p1": {},
    "implement:p2": {},
    "self-check:r1": {"self-check/r1/pr-comments.md": "none\n", "self-check/r1/report.md": "## Patch\nnone\n",
                      "runs/run-self-check-r1/reviews-raw/prompts/disbelieve.md": "p\n"},
    "self-check:r2": {"self-check/r2/pr-comments.md": "none\n", "self-check/r2/report.md": "## Patch\nnone\n"},
    "proof": {"proof.md": "- AC-1 [video](proof/block.mp4)\n- AC-2 unproven: backend only\n", "proof/block.mp4": "v",
              "proof/scripts/flow.js": "require(process.env.H0 + '/scripts/video/lib.js')"},
    "pr-draft": {"pr-draft.md": "Admins hide notebooks.\n\nCloses #3324\n"},
    "handover": {"handover.md": "## In plain words\nIt was broken.\n## Left before review\n- post\n## Biggest risks\n- **perms**\n  Why: all users.\n"
                                "  Do: review.\n  Rating: who user · often rare · damage major · undo easy\n"
                                "  Technical side: test_block\n## Manual test\n- click\n## Known limits\n"
                                "- **none**\n  Why: x.\n  From: base\n  Change later: easy\n  Do: nothing.\n"
                                "  Technical side: probe p1\n## Tour\n- service\n"},
}


class TaskCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(self.ctx)
        self.d = h0_tlife.create(self.ctx, "3324-block", "change", title="Block", issue=3324, lane="full")

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, d=None):
        return h0_tbase.load(d or self.d)

    def write(self, files, d=None):
        for name, text in files.items():
            path = os.path.join(d or self.d, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)

    def run_stage(self, stage, result=None, files=None, d=None):
        d = d or self.d
        h0_tlife.start(self.ctx, d, stage, "auto", run=f"run-{stage.replace(':', '-')}")
        self.write(ARTIFACTS.get(stage, {}) if files is None else files, d)
        lock = h0_tbase.load(d)["lock"]
        with open(os.path.join(d, "runs", lock["run"], "result.json"), "w", encoding="utf-8") as f:
            json.dump(result or {"outcome": "done"}, f)
        return h0_tlife.end(self.ctx, d, stage)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *args], capture_output=True, text=True, check=False)


class TestCreate(TaskCase):
    def test_new_task_starts_at_none_needing_triage(self):
        task = self.task()
        self.assertEqual((task["stage"], task["status"], task["target"]), ("none", "needs-triage", "handover"))
        self.assertEqual(task["schema"], 1)
        self.assertTrue(self.d.endswith("work/3324-block/tasks/3324-block"))

    def test_existing_task_folder_is_reused(self):
        os.makedirs(os.path.join(self.ctx, "work", "feature-x", "tasks", "3400-old"))
        d = h0_tlife.create(self.ctx, "3400-old", "change")
        self.assertTrue(d.endswith("work/feature-x/tasks/3400-old"))
        self.assertEqual(self.task(d)["work"], "feature-x")

    def test_lean_feedback_settles_threads_in_decide(self):
        d = h0_tlife.create(self.ctx, "3324-block-fb1", "feedback", change="3324-block")
        task = self.task(d)
        self.assertEqual(("lean", "replies"), (task["lane"], task["target"]))
        self.assertEqual(("snapshot", "decide", "fix", "self-check", "replies"), h0_tbase.task_ladder(task, d))
        h0_tlife.set_field(d, "target", "decide")
        self.run_stage("snapshot", files={"snapshot/threads.md": "thread-1 x\n"}, d=d)
        _, fails = self.run_stage("decide", files={"decisions.md": "thread-1 FIX\n"}, d=d)
        self.assertEqual(["feedback.md missing"], fails)

    def test_a_round_whose_decide_finds_nothing_to_answer_ends_done_with_no_later_stage(self):
        d = h0_tlife.create(self.ctx, "3324-block-fb1", "feedback", change="3324-block")
        self.run_stage("snapshot", files={"snapshot/threads.md": "## Resolved\n"}, d=d)
        task, fails = self.run_stage("decide", files={
            "decisions.md": "NOTHING TO ANSWER: the approval carries no ask and no thread is open\n",
            "questions.md": "None this round\n"}, d=d)
        self.assertEqual([], fails)
        self.assertEqual(("decide", "done", None), (task["stage"], task["status"], h0_tlife.next_stage(d)))

    def test_nothing_to_answer_is_refused_while_the_snapshot_lists_an_open_thread(self):
        d = h0_tlife.create(self.ctx, "3324-block-fb1", "feedback", change="3324-block")
        self.run_stage("snapshot", files={"snapshot/threads.md": "- thread-1 | rev | a.py:3 | rename x\n"
                                                                 "\n## Resolved\n- thread-0 | rev | b.py:1 | done\n"}, d=d)
        task, fails = self.run_stage("decide", files={"decisions.md": "NOTHING TO ANSWER: looks like an approval\n"}, d=d)
        self.assertNotEqual("done", task["status"])
        self.assertEqual(["feedback.md missing"], fails)

    def test_nothing_to_answer_ends_done_when_the_snapshot_lists_only_resolved_threads(self):
        d = h0_tlife.create(self.ctx, "3324-block-fb1", "feedback", change="3324-block")
        self.run_stage("snapshot", files={"snapshot/threads.md": "## Resolved\n- thread-1 | rev | a.py:3 | done\n"}, d=d)
        task, fails = self.run_stage("decide", files={"decisions.md": "NOTHING TO ANSWER: the approval asks nothing\n"}, d=d)
        self.assertEqual(([], "done"), (fails, task["status"]))

    def test_a_round_that_committed_nothing_skips_its_self_check(self):
        repo = os.path.join(self.ctx, "..", "fbrepo")
        os.makedirs(repo)
        for args in (["init", "-q", "-b", "main"], ["-c", "user.email=t@e.st", "-c", "user.name=t", "commit", "-q",
                                                     "--allow-empty", "-m", "pr head"]):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        d = h0_tlife.create(self.ctx, "3324-block-fb1", "feedback", change="3324-block")
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = "fix", "ready"
            t["resources"] = {"worktree": repo, "branch": "main", "start_sha": head}
        self.assertEqual(["replies"], h0_tbase.next_stages(self.task(d), d))
        subprocess.run(["git", "-c", "user.email=t@e.st", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                        "-m", "fix(x): thread-1"], cwd=repo, check=True)
        self.assertEqual(["self-check:r1"], h0_tbase.next_stages(self.task(d), d))
        with h0_tbase.editing(d) as t:
            t["resources"] = {}
        self.assertEqual(["self-check:r1"], h0_tbase.next_stages(self.task(d), d))

    def test_feedback_ids_count_up_under_the_change(self):
        first = h0_tlife.create(self.ctx, kind="feedback", change="3324-block")
        second = h0_tlife.create(self.ctx, kind="feedback", change="3324-block")
        self.assertEqual([os.path.basename(first), os.path.basename(second)], ["3324-block-fb1", "3324-block-fb2"])
        self.assertEqual((self.task(first)["target"], self.task(first)["issue"]), ("replies", 3324))

    def test_feedback_on_a_pr_links_the_pr_to_its_change(self):
        h0_tlife.create(self.ctx, kind="feedback", change="3324-block", pr=8)
        it = self.task(self.d)
        self.assertEqual((it["pr"], it["stage"], it["status"]), (8, "pr-posted", "waiting:maintainer"))

    def test_an_interactive_stage_records_the_claude_session_it_runs_in(self):
        chain = {"40": "30 python3", "30": "20 bash", "20": "1 /opt/x/claude", "50": "1 systemd"}

        def ps(cmd, **kw):
            return mock.Mock(returncode=0, stdout=chain.get(cmd[-1], ""))
        with mock.patch.object(subprocess, "run", ps):
            self.assertEqual((20, None), (h0_tlife.session_pid(40), h0_tlife.session_pid(50)))
        with mock.patch.object(h0_tlife, "session_pid", return_value=4242), mock.patch.dict(os.environ, {"H0_SESSION_PID": ""}):
            h0_tlife.start(self.ctx, self.d, "refine")
        self.assertEqual(4242, self.task(self.d)["lock"]["pid"])

    def test_restack_task_starts_toward_its_default_target(self):
        r = h0_tlife.create(self.ctx, kind="restack", change="3324-block")
        self.assertEqual(self.task(r)["target"], "self-check:r1")
        h0_tlife.start(self.ctx, r, "restack", "auto", run="run-restack")
        self.assertEqual(self.task(r)["status"], "running")

    def test_the_task_state_file_never_makes_a_stage_stale(self):
        self.run_stage("refine", files={"task.md": "AC-1\n"})
        h0_tlife.set_field(self.d, "lane", "full", user=True)
        self.assertEqual(h0_tlife.stale(self.d)[0], [])

    def test_merged_by_commit_without_a_pr(self):
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.gh_stage(self.d, "merged")
        it = h0_tlife.gh_stage(self.d, "merged", commit="1e630ef0000")
        self.assertEqual((it["stage"], it["status"], it["resources"]["merge_commit"]), ("merged", "done", "1e630ef0000"))

    def test_merging_the_change_closes_its_open_feedback_rounds(self):
        fb = h0_tlife.create(self.ctx, kind="feedback", change="3324-block")
        busy = h0_tlife.create(self.ctx, kind="restack", change="3324-block")
        h0_tlife.start(self.ctx, busy, "restack", "auto", run="run-restack")
        h0_tlife.gh_stage(self.d, "merged", pr=8)
        self.assertEqual(("done", "merged"), (self.task(fb)["status"], self.task(fb)["history"][-1]["stage"]))
        self.assertEqual("running", self.task(busy)["status"])

    def test_a_round_running_when_the_change_merges_is_done_after_its_stage(self):
        busy = h0_tlife.create(self.ctx, kind="feedback", change="3324-block", pr=8)
        run = h0_tlife.start(self.ctx, busy, "snapshot", "auto")["lock"]["run"]
        h0_tlife.gh_stage(self.d, "merged", pr=8)
        with open(os.path.join(busy, "runs", run, "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": "stopped"}, f)
        task, _ = h0_tlife.end(self.ctx, busy, "snapshot")
        self.assertEqual(("done", "merged"), (task["status"], task["history"][-1]["stage"]))

    def test_a_running_task_is_changed_only_by_its_end(self):
        h0_tlife.create(self.ctx, "3324-other", "change", issue=3324)
        h0_tlife.start(self.ctx, self.d, "refine", "auto", pid=os.getpid())
        for name, act in (("rewind", lambda: h0_tlife.rewind(self.d, "none", "x")),
                          ("block", lambda: h0_tlife.block(self.d, "question", "x")),
                          ("gh", lambda: h0_tlife.gh_stage(self.d, "pr-posted", pr=7)),
                          ("supersede", lambda: h0_tlife.supersede(self.ctx, self.d, "3324-other", "x")),
                          ("drop", lambda: h0_tlife.drop(self.d, "x"))):
            with self.subTest(name), self.assertRaisesRegex(h0_tbase.Refused, "task is running"):
                act()
            self.assertEqual("running", self.task(self.d)["status"], name)

    def test_duplicate_and_bad_ids_are_refused(self):
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.create(self.ctx, "3324-block", "change")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.create(self.ctx, "Not_Kebab", "research")


class TestTransitions(TaskCase):
    def test_full_ladder_reaches_the_target_and_waits_for_the_user(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2", "self-check:r1",
                      "self-check:r2", "proof", "pr-draft"):
            task, fails = self.run_stage(stage)
            self.assertEqual(fails, [], stage)
            self.assertEqual((task["stage"], task["status"]), (stage, "ready"))
        task, _ = self.run_stage("handover")
        self.assertEqual((task["stage"], task["status"]), ("handover", "waiting:user"))
        self.assertEqual([h["outcome"] for h in task["history"]], ["done"] * 10)
        self.assertIsNone(task["lock"])

    def test_history_entry_records_mode_run_and_hashes(self):
        self.run_stage("refine")
        task, _ = self.run_stage("plan")
        h = task["history"][-1]
        self.assertEqual((h["stage"], h["mode"], h["run"], h["outcome"]), ("plan", "auto", "run-plan", "done"))
        self.assertIn("task.md", h["artifacts"]["in"])
        self.assertIn("plan.md", h["artifacts"]["out"])
        self.assertEqual(len(h["artifacts"]["in"]["task.md"]), 8)

    def test_artifacts_given_as_a_plain_list_count_as_written(self):
        self.run_stage("refine")
        task, fails = self.run_stage("plan", result={"outcome": "done", "artifacts": ["plan.md", "task.md"]})
        self.assertEqual(fails, [])
        self.assertIn("task.md", task["history"][-1]["artifacts"]["out"])

    def test_artifacts_of_any_shape_end_the_stage(self):
        task, _ = self.run_stage("refine", result={"outcome": "done", "artifacts": {"wrote": None, "read": "task.md"}})
        self.assertEqual(task["status"], "ready")
        task, _ = self.run_stage("plan", result={"outcome": "done", "artifacts": "task.md"})
        self.assertIn("task.md", task["history"][-1]["artifacts"]["out"])
        task, _ = self.run_stage("plan-check", result={"outcome": "done", "artifacts": {"wrote": [{"path": "x"}]}})
        self.assertEqual((task["stage"], task["status"]), ("plan-check", "ready"))

    def test_skipping_a_stage_is_refused(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "next: refine"):
            h0_tlife.start(self.ctx, self.d, "plan")
        self.run_stage("refine")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.start(self.ctx, self.d, "implement:p1")

    def test_a_plan_lists_its_sources(self):
        self.run_stage("refine")
        task, fails = self.run_stage("plan", files={"plan.md": PLAN.replace("## Sources\n- `task.md`: the criteria\n", "")})
        self.assertIn("plan.md has no ## Sources (each file, doc and ticket read, and what it gave)", fails)
        task, fails = self.run_stage("plan", files={"plan.md": PLAN.replace("- `task.md`: the criteria\n", "")})
        self.assertIn("plan.md ## Sources lists nothing", fails)
        h0_tlife.unblock(self.d)
        task, fails = self.run_stage("plan")
        self.assertEqual((fails, task["stage"]), ([], "plan"))

    def test_lean_lane_goes_refine_implement_self_check_handover(self):
        h0_tlife.set_field(self.d, "lane", "lean", user=True)
        self.run_stage("refine")
        for skipped in ("plan", "plan-check"):
            with self.assertRaises(h0_tbase.Refused):
                h0_tlife.start(self.ctx, self.d, skipped)
        self.assertEqual(h0_tbase.next_stages(self.task(), self.d), ["implement:p1"])
        self.run_stage("implement:p1", files={"plan.md": PLAN.split("### Phase 2")[0]})
        self.assertEqual(h0_tbase.next_stages(self.task(), self.d), ["self-check:r1"])

    def test_a_project_without_pull_requests_has_no_pr_draft(self):
        self.assertIn("pr-draft", h0_tbase.task_ladder(self.task(), self.d))
        os.makedirs(os.path.join(self.ctx, "project"), exist_ok=True)
        with open(os.path.join(self.ctx, "project", "workflow.yaml"), "w", encoding="utf-8") as f:
            f.write("prs: false\n")
        self.assertFalse(h0_tbase.uses_prs(self.ctx))
        self.assertEqual(("refine", "plan", "plan-check", "implement", "self-check", "proof", "handover"),
                         h0_tbase.task_ladder(self.task(), self.d))

    def test_a_project_lane_picks_h0_stages_in_h0_order(self):
        os.makedirs(os.path.join(self.ctx, "project"), exist_ok=True)
        path = os.path.join(self.ctx, "project", "workflow.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write("lanes:\n  change:\n    full: [refine, implement, self-check, handover]\n")
        self.assertEqual(("refine", "implement", "self-check", "handover"), h0_tbase.task_ladder(self.task(), self.d))
        with open(path, "w", encoding="utf-8") as f:
            f.write("lanes:\n  change:\n    full: [refine, handover, implement]\n")
        with self.assertRaisesRegex(h0_tbase.Refused, "h0's order"):
            h0_tbase.task_ladder(self.task(), self.d)

    def test_lean_moved_to_full_continues_on_the_full_ladder(self):
        h0_tlife.set_field(self.d, "lane", "lean", user=True)
        h0_tlife.set_field(self.d, "lane", "full")
        self.assertEqual(h0_tbase.ladder("change", self.task()["lane"])[-3:], ("proof", "pr-draft", "handover"))

    def test_implement_moves_to_self_check_after_the_last_phase(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1"):
            self.run_stage(stage)
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.start(self.ctx, self.d, "self-check:r1")
        self.run_stage("implement:p2")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.start(self.ctx, self.d, "implement:p3")
        self.assertEqual(h0_tbase.next_stages(self.task(), self.d), ["self-check:r1"])

    def test_current_stage_can_run_again(self):
        self.run_stage("refine")
        task, _ = self.run_stage("refine")
        self.assertEqual(task["stage"], "refine")

    def test_github_stages_are_never_started(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "sync-gh"):
            h0_tlife.start(self.ctx, self.d, "pr-posted")

    def test_start_past_target_is_refused(self):
        h0_tlife.set_field(self.d, "target", "refine")
        task, _ = self.run_stage("refine")
        self.assertEqual(task["status"], "waiting:user")
        with self.assertRaisesRegex(h0_tbase.Refused, "past the target"):
            h0_tlife.start(self.ctx, self.d, "plan")

    def test_running_task_refuses_a_second_start(self):
        h0_tlife.start(self.ctx, self.d, "refine", pid=os.getpid())
        with self.assertRaisesRegex(h0_tbase.Refused, "running refine"):
            h0_tlife.start(self.ctx, self.d, "refine")

    def test_a_dead_lock_is_closed_as_stopped_and_taken_over(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        h0_tlife.start(self.ctx, self.d, "refine", run="old", pid=dead.pid)
        task = h0_tlife.start(self.ctx, self.d, "refine", run="new", pid=os.getpid())
        self.assertEqual(task["history"][-1]["outcome"], "stopped")
        self.assertEqual(task["lock"]["run"], "new")

    def test_a_dead_lock_keeps_what_its_run_wrote(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        h0_tlife.start(self.ctx, self.d, "refine", run="old", pid=dead.pid)
        with open(os.path.join(self.d, "runs", "old", "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": "stopped", "notes": "half the threads assessed"}, f)
        task = h0_tlife.start(self.ctx, self.d, "refine", run="new", pid=os.getpid())
        self.assertEqual(("stopped", "half the threads assessed"),
                         (task["history"][-1]["outcome"], task["history"][-1]["notes"]))

    def test_a_queue_stage_whose_runner_died_is_alive_while_its_own_process_runs(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        h0_tlife.start(self.ctx, self.d, "refine", run="old", pid=dead.pid, mode="auto")
        h0_tlife.set_stage_pid(self.d, os.getpid())
        self.assertTrue(h0_tlife.lock_alive(self.task(self.d)["lock"]))
        with self.assertRaisesRegex(h0_tbase.Refused, "running refine"):
            h0_tlife.start(self.ctx, self.d, "refine", run="new")

    def test_a_pid_taken_by_a_process_started_after_the_lock_is_not_its_run(self):
        later = subprocess.Popen(["sleep", "60"])
        self.addCleanup(later.wait)
        self.addCleanup(later.kill)
        h0_tlife.start(self.ctx, self.d, "refine", run="old", pid=later.pid, mode="auto")
        with h0_tbase.editing(self.d) as t:
            t["lock"]["since"] = "2026-11-14T10:00:00"
            t["lock"]["pid_start"] = "1"
        self.assertFalse(h0_tlife.lock_alive(self.task(self.d)["lock"]))
        h0_tlife.set_stage_pid(self.d, later.pid)
        self.assertTrue(h0_tlife.lock_alive(self.task(self.d)["lock"]))

    def test_a_live_stage_stays_alive_when_the_clock_steps_forward(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        stage = subprocess.Popen(["sleep", "60"])
        self.addCleanup(stage.wait)
        self.addCleanup(stage.kill)
        time.sleep(0.3)
        h0_tlife.start(self.ctx, self.d, "refine", run="old", pid=dead.pid, mode="auto")
        h0_tlife.set_stage_pid(self.d, stage.pid)
        real = time.time
        with mock.patch.object(h0_tlife.h0_platform.time, "time", lambda: real() + 10):
            self.assertTrue(h0_tlife.lock_alive(self.task(self.d)["lock"]))

    def test_an_interactive_sessions_lock_stays_alive_when_the_clock_steps_forward(self):
        session = subprocess.Popen(["sleep", "60"])
        self.addCleanup(session.wait)
        self.addCleanup(session.kill)
        time.sleep(0.3)
        h0_tlife.start(self.ctx, self.d, "refine", run="live", pid=session.pid)
        real = time.time
        with mock.patch.object(h0_tlife.h0_platform.time, "time", lambda: real() + 10):
            self.assertTrue(h0_tlife.lock_alive(self.task(self.d)["lock"]))

    def test_end_needs_the_running_stage(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "not running"):
            h0_tlife.end(self.ctx, self.d, "refine")
        h0_tlife.start(self.ctx, self.d, "refine")
        with self.assertRaisesRegex(h0_tbase.Refused, "running stage is refine"):
            h0_tlife.end(self.ctx, self.d, "plan")

    def test_missing_result_counts_as_failed(self):
        h0_tlife.start(self.ctx, self.d, "refine", run="r")
        task, _ = h0_tlife.end(self.ctx, self.d, "refine")
        self.assertEqual((task["stage"], task["status"], task["history"][-1]["outcome"]), ("none", "ready", "failed"))

    def test_list_notes_are_joined_not_a_crash(self):
        task, _ = self.run_stage("refine", result={"outcome": "blocked", "reason": ["design"],
                                                   "question": ["questions.md#Q-3"], "notes": ["a", None, "b"]})
        self.assertEqual(task["status"], "blocked:design")
        self.assertEqual(task["block"]["question"], "questions.md#Q-3")
        self.assertEqual(task["history"][-1]["notes"], "a; b")

    def test_result_that_is_not_an_object_counts_as_failed(self):
        h0_tlife.start(self.ctx, self.d, "refine", run="r")
        with open(os.path.join(self.d, "runs", "r", "result.json"), "w", encoding="utf-8") as f:
            json.dump(["done"], f)
        task, _ = h0_tlife.end(self.ctx, self.d, "refine")
        self.assertEqual((task["status"], task["history"][-1]["outcome"]), ("ready", "failed"))
        self.assertIn("not an object", task["history"][-1]["notes"])

    def test_failed_done_check_keeps_the_stage_and_the_second_failure_blocks(self):
        task, fails = self.run_stage("refine", files={"task.md": "# no criteria\n"})
        self.assertIn("task.md has no AC-n", fails)
        self.assertEqual((task["stage"], task["status"]), ("none", "ready"))
        task, _ = self.run_stage("refine", files={"task.md": "# still none\n"})
        self.assertEqual(task["status"], "blocked:failed")

    def test_failed_with_retry_false_blocks_at_once(self):
        task, _ = self.run_stage("refine", result={"outcome": "failed", "retry": False, "notes": "PR is merged"})
        self.assertEqual(task["status"], "blocked:failed")

    def test_self_check_needs_report_and_a_commit_per_patch_row(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2"):
            self.run_stage(stage)
        report = ("# Review\n\n## Patch\n| id | severity | commit |\n| --- | --- | --- |\n"
                  "| B-1 | major | 9a8b7c6 |\n| B-2 | major | |\n\n## Dismissed\n| P-3 | x | no trigger |\n")
        _, fails = self.run_stage("self-check:r1", files={"self-check/r1/report.md": report})
        self.assertEqual(fails, ["self-check/r1/pr-comments.md missing",
                                 ("no reviewer prompts in runs/run-self-check-r1/reviews-raw/prompts/ "
                                  "(round 1 launches disbelieve and project-review)"),
                                 "patch row B-2 has no commit"])
        _, fails = self.run_stage("self-check:r1", result={"outcome": "done", "suites_green": False},
                                  files={"self-check/r1/report.md": report.replace("| major | |", "| major | 1234abc |"),
                                         "self-check/r1/pr-comments.md": "No comments.\n",
                                         "runs/run-self-check-r1/reviews-raw/prompts/disbelieve.md": "p\n"})
        self.assertEqual(fails, ["suites not green"])

    def test_next_follows_the_ladder_and_the_again_flag(self):
        self.assertEqual(h0_tlife.next_stage(self.d), "refine")
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2"):
            self.run_stage(stage)
        self.run_stage("self-check:r1", result={"outcome": "done", "again": True})
        self.assertEqual(h0_tlife.next_stage(self.d), "self-check:r2")
        self.assertEqual(h0_tlife.next_stage(self.d, rounds=1), "proof")
        self.run_stage("self-check:r2", result={"outcome": "done", "again": False})
        self.assertEqual(h0_tlife.next_stage(self.d), "proof")
        h0_tlife.set_field(self.d, "target", "self-check:r2")
        self.assertIsNone(h0_tlife.next_stage(self.d))
        r = self.cli("next", "3324-block")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_last_self_check_round_shows_done_not_next(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2"):
            self.run_stage(stage)
        self.run_stage("self-check:r1", result={"outcome": "done", "again": True})
        states = {r["stage"]: r["state"] for r in h0_tview.ladder_view(self.ctx, self.d, h0_tbase.load(self.d), [])}
        self.assertEqual(("next", "todo"), (states["self-check"], states["proof"]))
        self.run_stage("self-check:r2", result={"outcome": "done", "again": False})
        states = {r["stage"]: r["state"] for r in h0_tview.ladder_view(self.ctx, self.d, h0_tbase.load(self.d), [])}
        self.assertEqual(("done", "next"), (states["self-check"], states["proof"]))
        h0_tlife.start(self.ctx, self.d, "proof", "auto", run="run-proof")
        states = {r["stage"]: r["state"] for r in h0_tview.ladder_view(self.ctx, self.d, h0_tbase.load(self.d), [])}
        self.assertEqual(("done", "running"), (states["self-check"], states["proof"]))

    def test_show_gives_the_running_stage_progress_lines(self):
        h0_tlife.start(self.ctx, self.d, "refine", "auto", run="run-refine")
        run_dir = os.path.join(self.d, "runs", "run-refine")
        self.assertEqual([], h0_tview.show_json(self.ctx, self.d)["steps"])
        with open(os.path.join(run_dir, "steps.txt"), "w", encoding="utf-8") as f:
            f.write("12:01 assessor comment 1/2: claim about totals\n\n12:04 assessor comment 1/2 done: valid\n")
        self.assertEqual(["12:01 assessor comment 1/2: claim about totals", "12:04 assessor comment 1/2 done: valid"],
                         h0_tview.show_json(self.ctx, self.d)["steps"])
        self.assertIn("  12:04 assessor comment 1/2 done: valid", h0_tview.show(self.ctx, self.d).splitlines())

    def test_source_paths_with_trailing_punctuation_are_found(self):
        self.write({"sources/issue-3444.md": "x", "checks/acceptance/index.md": INDEX})
        for form in ("`sources/issue-3444.md`:", "sources/issue-3444.md:", "sources/issue-3444.md,", "(sources/issue-3444.md).",
                     "`sources/issue-3444.md:12`", "sources/issue-3444.md:3-9,"):
            self.write({"task.md": TASK_MD.replace("- none found", f"- {form} the issue")})
            self.assertEqual(h0_tlife.probe(self.ctx, self.d, "refine"), [], form)
        self.write({"task.md": TASK_MD.replace("- none found", "- `sources/gone.md`: the issue")})
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "refine"), ["source not found: sources/gone.md"])

    def test_proof_reads_only_lines_that_start_with_an_ac(self):
        c = h0_tchecks.Check(self.ctx, self.d, self.task(), None, {})
        self.write({"task.md": TASK_MD, "checks/acceptance/index.md": INDEX, "proof/a.mp4": "v",
                    "proof/scripts/flow.js": "const V = require(process.env.H0 + '/scripts/video/lib.js')", "proof.md": (
            "- AC-1 [video](proof/a.mp4)\n"
            "Pokazują AC-3 i AC-7, zapisał worker w nagraniu AC-1.\n"
            "- Podpowiedź dla nieobserwowanej (AC-7)\n"
            "| AC-6 | covered by `ledger_test.exs` |\n"
            "- AC-2 unproven (part): contradicts the AC\n")})
        self.assertEqual(h0_tchecks.check_proof(c), [])
        self.write({"proof.md": "- AC-1 [video](proof/a.mp4)\n- AC-4 shown on the screen\n"})
        self.assertEqual(h0_tchecks.check_proof(c), ["AC line with no file or unproven: - AC-4 shown on the screen"])

    def test_proof_media_must_come_from_the_recorder(self):
        c = h0_tchecks.Check(self.ctx, self.d, self.task(), None, {})
        self.write({"task.md": TASK_MD, "checks/acceptance/index.md": INDEX, "proof/a.mp4": "v",
                    "proof/scripts/record.mjs": "await context.addInitScript(CURSOR)",
                    "proof.md": "- AC-1 [video](proof/a.mp4)\n"})
        self.assertEqual(len(h0_tchecks.check_proof(c)), 1)
        self.assertIn("h0 recorder", h0_tchecks.check_proof(c)[0])
        self.write({"proof/scripts/record.mjs": "const V = require(process.env.H0 + '/scripts/video/lib.js')"})
        self.assertEqual(h0_tchecks.check_proof(c), [])

    def test_a_rewind_to_another_self_check_round_runs_that_round(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2", "self-check:r1", "proof"):
            self.run_stage(stage)
        h0_tlife.rewind(self.d, "self-check:r2", "the user added a fix to this task")
        self.assertEqual(h0_tlife.next_stage(self.d), "self-check:r2")

    def test_a_probe_of_the_running_stage_reads_the_result_it_wrote(self):
        h0_tlife.start(self.ctx, self.d, "refine", run="r9")
        self.assertEqual(h0_tlife.running_result(self.d, self.task(), "refine"), {})
        self.write({"runs/r9/result.json": json.dumps({"outcome": "done", "out": "reviews/pr1/r1"})})
        self.assertEqual(h0_tlife.running_result(self.d, self.task(), "refine")["out"], "reviews/pr1/r1")
        self.assertEqual(h0_tlife.running_result(self.d, self.task(), "plan"), {})

    def test_a_stage_that_re_writes_a_shared_helper_is_not_done(self):
        files = dict(ARTIFACTS["refine"])
        files["proof/scripts/common.mjs"] = "async function login(page) {}\n"
        _, fails = self.run_stage("refine", files=files)
        self.assertTrue(any("proof/scripts/common.mjs defines login" in f for f in fails), fails)
        files["proof/scripts/common.mjs"] = "import * as app from '../helpers/app.mjs'\nawait app.login(page)\n"
        _, fails = self.run_stage("refine", files=files)
        self.assertEqual([], fails)

    def test_check_probes_without_changing_state(self):
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "refine"), ["task.md missing"])
        self.write({"task.md": TASK_MD, "checks/acceptance/index.md": INDEX})
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "refine"), ["lane not set"] if not self.task()["lane"] else [])
        r = self.cli("check", "3324-block", "plan")
        self.assertEqual((r.returncode, r.stdout), (1, "done check: plan.md missing\n"))
        self.assertEqual((self.task()["stage"], self.task()["history"]), ("none", []))

    def test_old_layout_plan_is_refused_with_the_re_plan_hint(self):
        self.run_stage("refine")
        old = PLAN.replace("## Risk and test map", "## AC map").replace(
            "### Phase 1: backend\n", "### Phase 1: backend\n#### Automated\n")
        _, fails = self.run_stage("plan", files={"plan.md": old})
        self.assertEqual(fails, [h0_tbase.OLD_PLAN])
        self.run_stage("plan")
        self.run_stage("plan-check")
        self.write({"plan.md": PLAN.replace("## Progress", "## Phase 1: backend\n### Success Criteria\n- x\n\n## Progress")})
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "implement:p1"), [h0_tbase.OLD_PLAN])
        self.assertEqual(h0_tlife.probe(self.ctx, self.d, "plan-check"), [h0_tbase.OLD_PLAN])

    def test_handover_in_the_skill_shape_passes_and_a_bare_risk_fails(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2", "self-check:r1", "proof",
                      "pr-draft"):
            self.run_stage(stage)
        text = ("# Handover: Block\n\nReady after two steps.\n\n## In plain words\nHidden notebooks stayed.\n\n"
                "## What's left before review\n1. drop the video\n\n"
                "## Biggest risks\n- **Blocking hides it from installers too.**\n  Why: every installer loses it.\n"
                "  Do: review the hide rule.\n  Rating: who user · often sometimes · damage major · undo hard\n"
                "  Technical side: test test_block_hides\n"
                "- **A slow listing at 10k notebooks.**\n  Why: only huge accounts.\n  Do: nothing.\n"
                "  Rating: who admin · often rare · damage minor · undo easy\n  Technical side: `core/handler.py:88`\n\n"
                "## Manual test script\n1. Click Block\n\n"
                "## Known limitations\nNone found.\n\n## Tour: how it was built\n- the handler blocks\n")
        _, fails = self.run_stage("handover", files={"handover.md": text})
        self.assertEqual(fails, [])
        h0_tlife.rewind(self.d, "handover", "rewrite")
        limit = ("- **Admins only.**\n  Why: members can't block.\n  From: this change\n  Change later: easy\n"
                 "  Do: nothing.\n")
        _, fails = self.run_stage("handover", files={"handover.md": text.replace("None found.", limit)})
        self.assertEqual(fails, ["no test, probe or path:line: Admins only."])
        bare = text.replace("None found.", "- **Admins only.** `perm.py:3`").replace("  Do: nothing.\n", "")
        _, fails = self.run_stage("handover", files={"handover.md": bare})
        self.assertEqual(fails, ["biggest risk 'A slow listing at 10k notebooks.' lacks: do",
                                 ("known limit 'Admins only.' lacks: why, do, from (this change or base), "
                                 "change later (easy, hard or one-way door)")])

    def test_open_blocking_question_fails_refine(self):
        files = {"task.md": TASK_MD, "checks/acceptance/index.md": INDEX,
                 "questions.md": "## Q-1 data model\nblocks: yes\nAnswer:\n\n## Q-2 copy\nblocks: yes\nAnswer: B\n"}
        _, fails = self.run_stage("refine", files=files)
        self.assertEqual(fails, ["open blocking question: Q-1 data model"])

    def test_provisional_question_does_not_block_and_stays_open(self):
        files = {"task.md": TASK_MD, "checks/acceptance/index.md": INDEX,
                 "questions.md": "## Q-7 two sales at once\nblocks: provisional\ncommit: abc1234\nAnswer:\n"}
        task, fails = self.run_stage("refine", files=files)
        self.assertEqual((fails, task["status"]), ([], "ready"))
        self.assertEqual([h for h, _ in h0_tbase.provisional_questions(h0_tbase.read(self.d, "questions.md"))],
                         ["Q-7 two sales at once"])

    def test_changed_provisional_answer_runs_a_redo_round_first_even_at_the_target(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1", "implement:p2", "self-check:r1", "proof",
                      "pr-draft", "handover"):
            self.run_stage(stage)
        self.assertEqual(self.task()["status"], "waiting:user")
        h0_tlife.add_redo(self.d, "Q-7", "B", "abc1234")
        self.assertEqual(h0_tlife.next_stage(self.d), "self-check:r2")
        self.assertIn("redo: Q-7 → B (revert abc1234 first)", h0_tview.show(self.ctx, self.d))
        task, fails = self.run_stage("self-check:r2")
        self.assertEqual(fails, ["redo waiting: Q-7 (B)"])
        h0_tlife.start(self.ctx, self.d, "self-check:r2", "auto", run="redo")
        h0_tlife.redone(self.d, "Q-7", "def5678")
        self.write({"runs/redo/result.json": '{"outcome": "done"}'})
        task, fails = h0_tlife.end(self.ctx, self.d, "self-check:r2")
        self.assertEqual((fails, task["status"]), ([], "ready"))
        self.assertEqual(h0_tlife.next_stage(self.d), "proof")
        with self.assertRaisesRegex(h0_tbase.Refused, "no redo waiting"):
            h0_tlife.redone(self.d, "Q-7")
        with self.assertRaisesRegex(h0_tbase.Refused, "not settable"):
            h0_tlife.set_field(self.d, "redo", "[]")

    def test_redo_during_implement_waits_for_the_next_phase(self):
        for stage in ("refine", "plan", "plan-check", "implement:p1"):
            self.run_stage(stage)
        h0_tlife.add_redo(self.d, "Q-2", "B", "abc1234")
        self.assertEqual(h0_tlife.next_stage(self.d), "implement:p2")
        _, fails = self.run_stage("implement:p2")
        self.assertEqual(fails, ["redo waiting: Q-2 (B)"])

    def test_blocked_result_blocks_with_the_question(self):
        task, _ = self.run_stage("refine", result={"outcome": "blocked", "reason": "design",
                                                   "question": "questions.md#Q-3", "partial": "drafts/"})
        self.assertEqual(task["status"], "blocked:design")
        self.assertEqual(task["block"]["question"], "questions.md#Q-3")
        with self.assertRaisesRegex(h0_tbase.Refused, "unblock"):
            h0_tlife.start(self.ctx, self.d, "refine")
        h0_tlife.unblock(self.d)
        self.assertEqual((self.task()["status"], self.task()["block"]), ("ready", None))

    def test_block_and_unblock(self):
        h0_tlife.block(self.d, "question", question="questions.md#Q-1")
        self.assertEqual(self.task()["status"], "blocked:question")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.block(self.d, "bored")
        h0_tlife.unblock(self.d)
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.unblock(self.d)

    def test_needs_must_reach_their_target(self):
        other = h0_tlife.create(self.ctx, "3322-admin", "change", lane="full")
        h0_tlife.set_field(other, "target", "refine")
        h0_tlife.set_field(self.d, "needs", "3322-admin")
        with self.assertRaisesRegex(h0_tbase.Refused, "needs not met: 3322-admin"):
            h0_tlife.start(self.ctx, self.d, "refine")
        self.run_stage("refine", d=other)
        h0_tlife.start(self.ctx, self.d, "refine")

    def test_a_hand_run_started_in_the_same_minute_never_reads_the_last_runs_result(self):
        minute = mock.Mock()
        minute.datetime.now.return_value.strftime.return_value = "2026-12-15-0300"
        with mock.patch.object(h0_tlife, "datetime", minute):
            first = h0_tlife.start(self.ctx, self.d, "refine")["lock"]["run"]
            self.write(ARTIFACTS["refine"])
            self.write({f"runs/{first}/result.json": json.dumps({"outcome": "done"})})
            h0_tlife.end(self.ctx, self.d, "refine")
            second = h0_tlife.start(self.ctx, self.d, "plan")["lock"]["run"]
        self.assertNotEqual(second, first)
        task, _ = h0_tlife.end(self.ctx, self.d, "plan")
        self.assertEqual(task["history"][-1]["outcome"], "failed")

    def test_rewind_makes_the_stage_run_next(self):
        for stage in ("refine", "plan", "plan-check"):
            self.run_stage(stage)
        task = h0_tlife.rewind(self.d, "plan", "plan finding F-2")
        self.assertEqual((task["stage"], task["history"][-1]["outcome"]), ("refine", "rewound"))
        self.assertEqual(h0_tbase.next_stages(task, self.d), ["plan"])
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.rewind(self.d, "proof", "ahead")

    def test_rewind_refuses_none_or_a_value_that_is_not_a_stage_name(self):
        self.run_stage("refine")
        for stg in ("none", True, None):
            with self.subTest(stg), self.assertRaisesRegex(h0_tbase.Refused, "not a stage to go back to"):
                h0_tlife.rewind(self.d, stg, "asked by a result")
        self.assertEqual(self.task()["stage"], "refine")


class TestBugRefine(TaskCase):
    def setUp(self):
        super().setUp()
        with h0_tbase.editing(self.d) as t:
            t["source"] = "sentry:APP-BACKEND-7Q"

    def test_a_bug_signal_needs_issue_sections_and_a_failing_reproduction(self):
        _, fails = self.run_stage("refine")
        self.assertIn("task.md has no ## Steps to reproduce", fails)
        self.assertTrue(any("AC-1 is manual but repro/" in f for f in fails))

    def test_reproduced_bug_passes(self):
        md = TASK_MD + "\n## Steps to reproduce\n1. save\n\n## Expected\nsaved\n\n## Actual\nerror\n"
        files = {"task.md": md, "checks/acceptance/index.md": "- AC-1 → ac-1.sh: save works\n- AC-2 → manual: by hand\n",
                 "checks/acceptance/ac-1.sh": "exit 1\n",
                 "checks/acceptance/results-refine.json": json.dumps({"results": [{"ac": "AC-1", "result": "fail"}]})}
        _, fails = self.run_stage("refine", files=files)
        self.assertEqual(fails, [])

    def test_a_reproduction_that_passes_on_the_base_is_not_a_bug(self):
        md = TASK_MD + "\n## Steps to reproduce\n1. save\n\n## Expected\nsaved\n\n## Actual\nerror\n"
        files = {"task.md": md, "checks/acceptance/index.md": "- AC-1 → ac-1.sh: save works\n- AC-2 → manual: by hand\n",
                 "checks/acceptance/ac-1.sh": "exit 0\n",
                 "checks/acceptance/results-refine.json": json.dumps({"results": [{"ac": "AC-1", "result": "pass"}]})}
        _, fails = self.run_stage("refine", files=files)
        self.assertEqual(fails, ["AC-1 must fail on the base before the fix (results-refine.json: pass)"])


class TestSupersede(TaskCase):
    def test_a_superseded_task_is_done_and_points_at_its_successor(self):
        other = h0_tlife.create(self.ctx, "3324-block-x", "change", title="Block", issue=3324)
        task = h0_tlife.supersede(self.ctx, self.d, "3324-block-x", "kept copy of the A/B")
        self.assertEqual((task["status"], task["superseded_by"]), ("done", "3324-block-x"))
        self.assertIn("superseded by 3324-block-x", task["history"][-1]["notes"])
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.supersede(self.ctx, other, "3324-block-x", "x")


class TestDrop(TaskCase):
    def test_a_dropped_task_is_done_with_why(self):
        task = h0_tlife.drop(self.d, "issue #3570 closed on GitHub")
        self.assertEqual((task["status"], task["dropped"]), ("done", "issue #3570 closed on GitHub"))
        self.assertEqual("dropped: issue #3570 closed on GitHub", task["history"][-1]["notes"])
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.drop(self.d, "again")


class TestParseIndex(unittest.TestCase):
    def test_manual_line_naming_a_check_file_stays_manual(self):
        rows = h0_tchecks.parse_index("- AC-1 → manual: ac-1.py can't hold the export open\n- AC-2 → ac-2.py: export, then delete\n")
        self.assertEqual([(r["ac"], r["check"], bool(r["manual"])) for r in rows],
                         [("AC-1", None, True), ("AC-2", "ac-2.py", False)])


class TestDecideCheck(unittest.TestCase):
    def test_every_thread_needs_a_verb_and_accept_is_one(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "feedback.md"), "w", encoding="utf-8") as f:
                f.write("thread-1 | a\nthread-2 | b\n")
            with open(os.path.join(d, "decisions.md"), "w", encoding="utf-8") as f:
                f.write("thread-1: FIX\nthread-2: noted\n")
            c = h0_tchecks.Check(d, d, {}, None, {})
            self.assertEqual(["thread-2 not settled in decisions.md"], h0_tchecks.check_decide(c))
            with open(os.path.join(d, "decisions.md"), "w", encoding="utf-8") as f:
                f.write("thread-1: FIX\nthread-2: ACCEPT, rare and recoverable\n")
            self.assertEqual([], h0_tchecks.check_decide(c))


    def test_nothing_to_answer_settles_decide_only_when_no_thread_is_open(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "decisions.md"), "w", encoding="utf-8") as f:
                f.write("No decisions.\n\nNOTHING TO ANSWER: an approval that asks nothing\n")
            c = h0_tchecks.Check(d, d, {}, None, {})
            self.assertEqual([], h0_tchecks.check_decide(c))
            self.assertTrue(h0_tchecks.nothing_to_answer(c))
            with open(os.path.join(d, "feedback.md"), "w", encoding="utf-8") as f:
                f.write("thread-1 | a\n")
            self.assertEqual(["thread-1 not settled in decisions.md"], h0_tchecks.check_decide(c))
            self.assertFalse(h0_tchecks.nothing_to_answer(c))


class TestScreensCheck(TaskCase):
    PROFILE = "# profile\n\n```yaml\npaths:\n  frontend: [\"web/**\"]\n  migrations: []\n```\n"
    SCREENS = ("## Screens\n\n| Screen | New or changed | Reached by |\n| --- | --- | --- |\n"
               "| Dashboard `/` | new | start screen; menu: Dashboard |\n\n")

    def setUp(self):
        super().setUp()
        self.write({"project/profile.md": self.PROFILE}, d=self.ctx)
        self.run_stage("refine")

    def plan_fails(self, plan, task_md=None):
        if task_md is not None:
            self.write({"task.md": task_md})
        self.write({"plan.md": plan})
        return h0_tlife.probe(self.ctx, self.d, "plan")

    def test_backend_only_plan_needs_no_screens(self):
        plan = PLAN.replace("## Progress", "## Phase 1: backend\nChanges:\n- `api/views.py`: x\n\n## Progress")
        self.assertEqual(self.plan_fails(plan), [])

    def test_frontend_file_in_a_phase_needs_screens(self):
        plan = PLAN.replace("## Progress", "## Phase 2: frontend\nChanges:\n- `web/pages/dash.vue:12`: x\n\n## Progress")
        self.assertEqual(self.plan_fails(plan), ["plan.md has no ## Screens (the change touches the UI)"])
        self.assertEqual(self.plan_fails(plan.replace("## Scope", self.SCREENS + "## Scope")), [])

    def test_frontend_path_outside_the_phases_does_not_count(self):
        plan = PLAN.replace("## Scope", "## Starting point\n- `web/pages/old.vue:3` evidence\n\n## Scope")
        self.assertEqual(self.plan_fails(plan), [])

    def test_ui_task_or_frontend_area_needs_screens(self):
        self.assertEqual(self.plan_fails(PLAN, TASK_MD + "\n## Screens\n- Dashboard (/): new\n"),
                         ["plan.md has no ## Screens (the change touches the UI)"])
        self.assertEqual(self.plan_fails(PLAN, TASK_MD + "\n## Screens\nNone: backend only\n"), [])
        h0_tlife.set_field(self.d, "areas", "web/pages/")
        self.assertEqual(self.plan_fails(PLAN), ["plan.md has no ## Screens (the change touches the UI)"])

    def test_url_only_screen_must_be_deliberate(self):
        h0_tlife.set_field(self.d, "areas", "web/")
        hidden = self.SCREENS.replace("| Dashboard `/` | new | start screen; menu: Dashboard |",
                                      "| Scanner `/scanner` | new | URL only |")
        plan = PLAN.replace("## Scope", hidden + "## Scope")
        self.assertEqual(self.plan_fails(plan), ["URL only, not marked deliberate: | Scanner `/scanner` | new | URL only |"])
        self.assertEqual(self.plan_fails(plan.replace("URL only |", "URL only (deliberate: admin tool, D-3) |")), [])


class TestFields(TaskCase):
    def test_protected_fields_are_refused(self):
        for field in ("stage", "status", "history", "lock", "id"):
            with self.assertRaises(h0_tbase.Refused):
                h0_tlife.set_field(self.d, field, "x")
        self.assertNotEqual(self.cli("set", "3324-block", "status", "done").returncode, 0)
        self.assertEqual(self.task()["status"], "needs-triage")

    def test_risk_only_goes_up_for_agents(self):
        h0_tlife.set_field(self.d, "risk.level", "medium", why="permissions path")
        with self.assertRaisesRegex(h0_tbase.Refused, "only goes up"):
            h0_tlife.set_field(self.d, "risk.level", "low")
        self.assertEqual(self.task()["risk"]["level"], "medium")
        self.assertEqual(self.task()["risk"]["why"], ["permissions path"])

    def test_user_lowers_risk_to_the_floor_only(self):
        h0_tlife.set_field(self.d, "risk.floor", "medium")
        h0_tlife.set_field(self.d, "risk.level", "high")
        h0_tlife.set_field(self.d, "risk.level", "medium", user=True)
        with self.assertRaisesRegex(h0_tbase.Refused, "floor"):
            h0_tlife.set_field(self.d, "risk.level", "low", user=True)
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.set_field(self.d, "risk.floor", "low")

    def test_raising_the_floor_raises_the_level(self):
        h0_tlife.set_field(self.d, "risk.floor", "medium")
        self.assertEqual(self.task()["risk"]["level"], "medium")

    def test_high_risk_keeps_the_lane(self):
        h0_tlife.set_field(self.d, "lane", "lean", user=True)
        h0_tlife.set_field(self.d, "risk.level", "high")
        self.assertEqual(self.task()["lane"], "lean")

    def test_a_change_task_starts_lean(self):
        d = h0_tlife.create(self.ctx, "3400-plain", "change")
        self.assertEqual(self.task(d)["lane"], "lean")
        self.assertEqual(h0_tbase.ladder("change", None), h0_tbase.ladder("change", "lean"))

    def test_lane_only_goes_up_for_agents(self):
        h0_tlife.set_field(self.d, "lane", "lean", user=True)
        h0_tlife.set_field(self.d, "lane", "full")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.set_field(self.d, "lane", "lean")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.set_field(self.d, "lane", "trivial", user=True)

    def test_areas_only_grow(self):
        h0_tlife.set_field(self.d, "areas", "backend/a/,web/b/")
        h0_tlife.set_field(self.d, "areas", '["backend/a/", "backend/c/"]')
        self.assertEqual(self.task()["areas"], ["backend/a/", "web/b/", "backend/c/"])

    def test_a_field_read_as_an_object_refuses_plain_text(self):
        self.assertNotEqual(self.cli("set", "3324-block", "when", "18:00").returncode, 0)
        for field in ("when", "limit", "job", "resources"):
            with self.subTest(field), self.assertRaisesRegex(h0_tbase.Refused, f"{field} is an object"):
                h0_tlife.set_field(self.d, field, "18:00", user=True)
        self.assertIsNone(self.task().get("when"))
        h0_tlife.set_field(self.d, "when", {"start": "2026-11-14T18:00:00"}, user=True)
        h0_tlife.set_field(self.d, "when", None, user=True)

    def test_cli_get_and_set(self):
        self.assertEqual(self.cli("set", "3324-block", "resources.branch", "h0/3324-block").returncode, 0)
        self.assertEqual(self.cli("get", "3324-block", "resources.branch").stdout.strip(), "h0/3324-block")
        self.assertEqual(self.cli("set", "3324-block", "title", "3324").returncode, 0)
        self.assertEqual(self.task()["title"], "3324")


class TestLockAndWrite(TaskCase):
    def test_writer_waits_for_the_task_lock(self):
        with h0_tbase.locked(self.d):
            proc = subprocess.Popen([sys.executable, "-I", CLI, "--ctx", self.ctx, "set", "3324-block", "title", "Later"])
            time.sleep(0.5)
            self.assertIsNone(proc.poll())
            self.assertEqual(self.task()["title"], "Block")
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual(self.task()["title"], "Later")

    def test_parallel_starts_lock_the_task_once(self):
        procs = [subprocess.Popen([sys.executable, "-I", CLI, "--ctx", self.ctx, "start", "3324-block", "refine",
                                   "--run", f"r{i}", "--pid", str(os.getpid())],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(8)]
        codes = [p.wait(timeout=30) for p in procs]
        self.assertEqual(sorted(codes), [0] + [1] * 7)
        self.assertEqual(self.task()["status"], "running")

    def test_parallel_area_appends_all_land(self):
        procs = [subprocess.Popen([sys.executable, "-I", CLI, "--ctx", self.ctx, "set", "3324-block", "areas", f"dir{i}/"])
                 for i in range(8)]
        self.assertEqual([p.wait(timeout=30) for p in procs], [0] * 8)
        self.assertEqual(sorted(self.task()["areas"]), [f"dir{i}/" for i in range(8)])

    def test_failed_write_leaves_the_old_file_and_no_temp(self):
        path = os.path.join(self.d, "task.json")
        with open(path, encoding="utf-8") as f:
            before = f.read()
        with mock.patch.object(json, "dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                h0_tlife.set_field(self.d, "title", "Never")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(glob.glob(os.path.join(self.d, ".task.*.tmp")), [])

    def test_refused_change_writes_nothing(self):
        before = os.stat(os.path.join(self.d, "task.json")).st_mtime_ns
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.start(self.ctx, self.d, "plan")
        self.assertEqual(os.stat(os.path.join(self.d, "task.json")).st_mtime_ns, before)


class TestStale(TaskCase):
    def setUp(self):
        super().setUp()
        for stage in ("refine", "plan", "plan-check"):
            self.run_stage(stage)

    def test_nothing_stale_after_clean_runs(self):
        self.assertEqual(h0_tlife.stale(self.d), ([], {}))

    def test_plan_edited_after_plan_check_makes_plan_check_stale(self):
        self.write({"plan.md": PLAN + "\nextra step\n"})
        stages, why = h0_tlife.stale(self.d)
        self.assertEqual(stages, ["plan-check"])
        self.assertIn("plan.md", why)
        r = self.cli("stale", "3324-block")
        self.assertEqual((r.returncode, r.stdout.splitlines()[0]), (0, "stale: plan-check"))

    def test_task_edit_makes_plan_and_later_stale(self):
        self.write({"task.md": TASK_MD + "- AC-3 new\n"})
        self.assertEqual(h0_tlife.stale(self.d)[0], ["plan", "plan-check"])

    def test_a_stage_writing_its_input_is_not_stale(self):
        self.run_stage("implement:p1", files={"plan.md": PLAN + "\n<!-- ticked -->\n"})
        self.assertEqual(h0_tlife.stale(self.d), ([], {}))

    def test_edit_between_stages_is_caught_after_the_next_stage(self):
        self.write({"plan.md": PLAN + "\nuser edit\n"})
        self.run_stage("implement:p1")
        self.assertEqual(h0_tlife.stale(self.d)[0], ["plan-check", "implement:p1"])

    def test_rerun_clears_staleness(self):
        self.write({"plan.md": PLAN + "\nextra step\n"})
        self.run_stage("plan-check")
        self.assertEqual(h0_tlife.stale(self.d), ([], {}))


class TestStaleOwnWrites(TaskCase):
    def test_a_stage_reading_and_writing_the_same_file_is_not_stale(self):
        both = {"outcome": "done", "artifacts": {"read": ["decisions.md"], "wrote": ["decisions.md"]}}
        self.run_stage("refine", result={"outcome": "done", "artifacts": {"wrote": ["decisions.md"]}},
                       files={**ARTIFACTS["refine"], "decisions.md": "D-0\n"})
        self.run_stage("plan", result=both, files={**ARTIFACTS["plan"], "decisions.md": "D-1\n"})
        self.run_stage("plan-check", result=both, files={**ARTIFACTS["plan-check"], "decisions.md": "D-2\n"})
        self.assertEqual(h0_tlife.stale(self.d), ([], {}))

    def test_the_commit_of_a_progress_row_is_its_last_hex_token(self):
        row = "- [x] 2.4 checks locked (lock 53351625aa35) — 9b64632"
        self.assertEqual("9b64632", h0_tchecks.last_sha(row).group())


class TestShowAndList(TaskCase):
    def test_show_and_list(self):
        self.run_stage("refine")
        text = h0_tview.show(self.ctx, self.d)
        self.assertIn("stage refine · status ready · target handover", text)
        self.assertIn("next: plan", text)
        out = self.cli("list")
        self.assertEqual(out.stdout.strip(), "3324-block\tchange\trefine\tready\thandover\tfull")

    def test_unknown_task_exits_4(self):
        self.assertEqual(self.cli("show", "nope").returncode, 4)


class TestNextId(TaskCase):
    def test_ids_start_above_the_files_and_never_repeat(self):
        self.write({"decisions.md": "### D-012 — x\n### D-7 — y\n", "questions.md": "## Q-3 z\n",
                    "runs/r1/notes.md": "D-99 Q-40\n"})
        self.assertEqual([h0_tbase.next_id(self.d, "D") for _ in range(2)], ["D-13", "D-14"])
        self.assertEqual(h0_tbase.next_id(self.d, "Q"), "Q-4")
        self.assertEqual(h0_tbase.next_id(self.d, "B"), "B-1")
        self.assertEqual(self.cli("next-id", "3324-block", "P").stdout, "P-1\n")
        self.assertEqual(h0_tlife.stale(self.d), ([], {}))

    def test_a_review_folder_outside_any_task(self):
        folder = os.path.join(self.tmp.name, "review")
        os.makedirs(folder)
        out = [self.cli("next-id", folder, "P").stdout for _ in range(2)]
        self.assertEqual(out, ["P-1\n", "P-2\n"])

    def test_parallel_writers_get_distinct_ids(self):
        procs = [subprocess.Popen([sys.executable, "-I", CLI, "--ctx", self.ctx, "next-id", "3324-block", "D"],
                                  stdout=subprocess.PIPE, text=True) for _ in range(8)]
        got = sorted(int(p.communicate()[0].strip()[2:]) for p in procs)
        self.assertEqual(got, list(range(1, 9)))

    def test_unknown_code_is_refused(self):
        with self.assertRaises(h0_tbase.Refused):
            h0_tbase.next_id(self.d, "X")
        self.assertEqual(self.cli("next-id", "3324-block", "T").returncode, 2)


class TestCtxTask(TaskCase):
    def ctx_sh(self, *args):
        out = subprocess.run(["bash", os.path.join(SCRIPTS, "h0-ctx.sh"), *args], cwd=self.ctx,
                             capture_output=True, text=True, check=False)
        return out.returncode, dict(ln.split("=", 1) for ln in out.stdout.splitlines() if "=" in ln)

    def test_change_task_prints_its_change_and_state_lines(self):
        h0_tlife.set_field(self.d, "resources.branch", "h0/3324-block")
        rc, env = self.ctx_sh("--task", "3324-block")
        self.assertEqual(rc, 0)
        self.assertEqual(env["TASK"], os.path.join(self.d, "task.json"))
        self.assertEqual((env["TASK_DIR"], env["CHANGE_DIR"]), (self.d, self.d))
        self.assertEqual(env["CHANGE_ID"], "3324-block")
        self.assertEqual((env["KIND"], env["STAGE"], env["STATUS"], env["BRANCH"]),
                         ("change", "none", "needs-triage", "h0/3324-block"))
        self.assertIn("PROFILE", env)

    def test_nested_and_research_tasks(self):
        fb = h0_tlife.create(self.ctx, kind="feedback", change="3324-block")
        rc, env = self.ctx_sh("--task", "3324-block-fb1")
        self.assertEqual((rc, env["TASK_DIR"], env["CHANGE_DIR"], env["CHANGE_ID"], env["KIND"]), (0, fb, self.d, "3324-block", "feedback"))
        r = h0_tlife.create(self.ctx, "export-slow", "investigate", work="3324-block")
        rc, env = self.ctx_sh("--task", "export-slow")
        self.assertEqual((env["TASK_DIR"], env["WORK"]), (r, os.path.join(self.ctx, "work", "3324-block")))
        self.assertNotIn("CHANGE_DIR", env)

    def test_unknown_task_exits_4(self):
        self.assertEqual(self.ctx_sh("--task", "nope")[0], 4)


if __name__ == "__main__":
    unittest.main()
