import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_machine
import h0_mailbox as mb
import h0_platform
import h0_qactions
import h0_qbacklog
import h0_qbase
import h0_qcost
import h0_qquestions
import h0_qreport
import h0_qrun
import h0_qsend
import h0_qsummary
import h0_qview
import h0_tbase
import h0_tchecks
import h0_tlife
import h0_tview
import h0_workflow

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_stage.py")
CLI = os.path.join(SCRIPTS, "h0-queue.py")


PROVISIONAL = """## Q-6 Sort order

blocks: no
recommended: A
Answer: A (decider)

## Q-7 Two sales at once can oversell

blocks: provisional
commit: abc1234
revert: git -C wt revert --no-edit abc1234
recommended: A
stage: self-check:r1, run 2026-11-15-0018

- **A** (recommended): a per-stock lock → never oversold
- **B**: no lock, a known limit → oversell possible with two devices
Answer:
"""

BLOCKING = """## Q-8 New table for limits

blocks: yes
recommended: A

- **A** (recommended): a table
- **B**: a field
Answer:
"""
ROADMAP = """# Roadmapa: tally

### S-01: ekran tickera

```yaml
id: S-01
change_id: ekran-tickera
issue:
outcome: ekran tickera: kluczowe wskaźniki z kolorami
status: done
```

### S-02: portfel

```yaml
id: S-02
change_id: 
issue:
outcome: portfel: wpłaty, transakcje z kosztami, wynik per ticker z wykresem, dashboard jako start
deps: [S-01]
status: todo
```

Dashboard jest ekranem startowym.

### S-03: łączenie

```yaml
id: S-03
issue: 3601
outcome: "Łódź żółć: ściągnij źródła"
```
"""
SELF_CHECK_REPORT = """# Review of h0/3472: correct

## Patch
| id | severity | location | what goes wrong | sources | evidence | commit |
| --- | --- | --- | --- | --- | --- | --- |
| B-3 | minor | job_types.py:244 | deleted user | dupe sweep | test | 8960e8a |
| B-2 | nit | handler.py:1698 | docstring | review | read | d9567629 |

## Decision needed
none

## Follow-ups
| id | severity | location | what goes wrong | why it existed before | where it went |
| --- | --- | --- | --- | --- | --- |
| B-1 | minor | job_types.py:244 | race | same on base | follow-ups.md |

## Dismissed
| id | location | claim | why dismissed |
| --- | --- | --- | --- |
| D1 | a | b | c |
| D2 | a | b | c |
| D3 | a | b | c |

## Not checked
- manual check
"""
TEST_AUDIT = """# Test audit

## Lines

| | added | removed | note |
| --- | --- | --- | --- |
| production | 24 | 6 | handler |
| tests | 62 | 0 | views |
| ratio | 2.6x (5.6x against code lines only) | | above 2x |

## Per added test

| test | row / AC | verdict | flags | reason |
| --- | --- | --- | --- | --- |
| `a` | R-1 | keep | none | only test |
| `b` | R-2 | keep | none | only test |
| `c` | R-3 | cut | dup | same branch |
"""
QUESTIONS = """# Questions

## Q-1 Lock the user row or the notebook row

blocks: no
recommended: A
confidence: high
Answer: A (decider)

## Q-2 Show the error in the modal

blocks: yes
recommended: B
confidence: medium
Answer: B (user, 2026-11-14)

## Q-3 Keep the old endpoint

blocks: yes
recommended: A
confidence: low
Answer:
"""


class QueueCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "queue"))
        self.plan_path = os.path.join(self.tmp.name, "plan.json")
        self.plan({})
        self.config({})
        self.old_env = {k: os.environ.get(k) for k in ("H0_GH", "XDG_STATE_HOME", "H0_MACHINE_DIR")}
        os.environ["H0_GH"] = os.path.join(self.tmp.name, "no-gh")
        os.environ["XDG_STATE_HOME"] = os.path.join(self.tmp.name, "state")
        os.environ["H0_MACHINE_DIR"] = os.path.join(self.tmp.name, "config", "h0")

    def tearDown(self):
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def plan(self, steps):
        with open(self.plan_path, "w", encoding="utf-8") as f:
            json.dump(steps, f)

    def config(self, extra):
        conf = {"command": [sys.executable, "-I", FAKE, self.plan_path, "{run_dir}", "{task_dir}", "{task}", "{stage}"],
                "tick_s": 0.05, "kill_grace_s": 2, "ensure_resources": False, "stack_gb": 0, "upkeep": False,
                "notify": "off"}
        conf.update(extra)
        with open(os.path.join(self.ctx, "queue", "stages.json"), "w", encoding="utf-8") as f:
            json.dump(conf, f)

    def task(self, task_id, kind="research", **fields):
        h0_tlife.create(self.ctx, task_id, kind, **{k: fields.pop(k) for k in ("issue", "lane") if k in fields})
        d = h0_tbase.task_dir(self.ctx, task_id)
        for k, v in fields.items():
            h0_tlife.set_field(d, k, v, user=True)
        h0_qbacklog.add(self.ctx, task_id)
        return d

    def load(self, task_id):
        return h0_tbase.load(h0_tbase.task_dir(self.ctx, task_id))

    def trace(self):
        path = os.path.join(self.tmp.name, "trace.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f]

    def run_queue(self, **slots):
        if slots:
            self.config({"slots": slots})
        return h0_qrun.serve([self.ctx], drain=True, day="2026-11-14")[self.ctx].night

    def night_file(self, name):
        with open(os.path.join(self.ctx, "queue", "runs", "2026-11-14", name), encoding="utf-8") as f:
            return f.read()


def max_overlap(rows):
    events = sorted([(r["t0"], 1) for r in rows] + [(r["t1"], -1) for r in rows])
    cur = best = 0
    for _, step in events:
        cur += step
        best = max(best, cur)
    return best


class TestPickOrder(QueueCase):
    def test_queue_order_then_needs(self):
        self.task("r1")
        self.task("r2")
        self.task("r3", needs=["r1"])
        self.assertEqual(h0_qbacklog.move(self.ctx, "r2", "top"), ("r2", 1, 3))
        self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["r2", "r1", "r3"])
        self.assertEqual({self.load(i)["status"] for i in ("r1", "r2", "r3")}, {"waiting:user"})

    def test_a_superseded_need_waits_for_the_task_that_replaced_it(self):
        self.task("old")
        self.task("kid", needs=["old"])
        self.task("new")
        h0_tlife.supersede(self.ctx, h0_tbase.task_dir(self.ctx, "old"), "new", "redo")
        self.assertEqual(h0_tbase.needs_unmet(self.ctx, self.load("kid")), ["old (superseded by new, at none, needs research)"])
        self.plan({"new": ["sleep:0.3"]})
        self.run_queue(work=3)
        runs = {t["task"]: t for t in self.trace()}
        self.assertGreaterEqual(runs["kid"]["t0"], runs["new"]["t1"])

    def test_parent_before_child_and_blocked_parent_skips_child(self):
        self.task("kid", parent="mom")
        self.task("mom")
        self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["mom", "kid"])

    def test_child_of_blocked_parent_is_skipped(self):
        self.plan({"mom": ["blocked"]})
        self.task("mom")
        self.task("kid", parent="mom")
        n = self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["mom"])
        self.assertIn("parent mom is blocked:question", n.run["not_reached"]["kid"])
        self.assertEqual(self.load("kid")["status"], "needs-triage")

    def test_multi_stage_task_runs_its_ladder(self):
        self.task("slow-export", kind="investigate")
        self.run_queue()
        self.assertEqual([t["stage"] for t in self.trace()], ["gather", "findings"])
        self.assertEqual({t["bg_wait"] for t in self.trace()}, {"2700000"})
        it = self.load("slow-export")
        self.assertEqual((it["stage"], it["status"]), ("findings", "waiting:user"))

    def test_a_stage_asking_to_go_back_reruns_from_that_stage(self):
        self.plan({"slow-export": ["done", "done+rewind:gather", "done", "done"]})
        self.task("slow-export", kind="investigate")
        self.run_queue()
        self.assertEqual([t["stage"] for t in self.trace()], ["gather", "findings", "gather", "findings"])
        self.assertEqual(self.load("slow-export")["stage"], "findings")
        self.assertIn("rewind", self.night_file("queue.log"))

    def test_heavy_stage_waits_when_its_resources_cannot_be_set_up(self):
        self.config({"ensure_resources": True})
        self.task("slow-export", kind="investigate")
        cfg_path = os.path.join(self.ctx, "queue", "stages.json")
        with open(cfg_path, encoding="utf-8") as f:
            conf = json.load(f)
        conf["skills"] = {"investigate:findings": {"skill": "h0-research", "class": "heavy"}}
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(conf, f)
        n = self.run_queue()
        self.assertEqual([t["stage"] for t in self.trace()], ["gather"])
        self.assertIn("resources could not be set up", n.run["not_reached"]["slow-export"])


class TestSlots(QueueCase):
    def test_one_review_and_one_work_stage_by_default(self):
        self.plan({i: ["sleep:0.3"] for i in ("h1", "l1", "review-1", "review-2")})
        self.task("h1", resource_class="heavy")
        self.task("l1")
        for pr in (1, 2):
            h0_qbacklog.add(self.ctx, None, review=pr)
        self.run_queue()
        rows = self.trace()
        self.assertEqual(len(rows), 4)
        self.assertEqual(max_overlap([r for r in rows if not r["task"].startswith("review")]), 1)
        self.assertEqual(max_overlap([r for r in rows if r["task"].startswith("review")]), 1)
        self.assertEqual(max_overlap(rows), 2)

    def test_run_says_how_many_at_once(self):
        self.plan({i: ["sleep:0.4"] for i in ("h1", "h2", "h3", "review-1", "review-2", "review-3")})
        for i in ("h1", "h2", "h3"):
            self.task(i, resource_class="heavy")
        for pr in (1, 2, 3):
            h0_qbacklog.add(self.ctx, None, review=pr)
        self.run_queue(review=3, work=2)
        rows = self.trace()
        self.assertEqual(max_overlap([r for r in rows if r["task"].startswith("h")]), 2)
        self.assertEqual(max_overlap([r for r in rows if r["task"].startswith("review")]), 3)

    def test_only_reviews(self):
        self.task("h1")
        h0_qbacklog.add(self.ctx, None, review=1)
        n = self.run_queue(review=1, work=0)
        self.assertEqual([t["task"] for t in self.trace()], ["review-1"])
        self.assertIn("work 0 at once", n.run["not_reached"]["h1"])

    def test_stack_stage_waits_for_free_memory(self):
        self.config({"stack_gb": 8})
        cfg = h0_qbase.load_config(self.ctx)
        old = h0_platform.available_gb
        try:
            h0_platform.available_gb = lambda: 12
            self.assertIsNone(h0_qrun.memory_short(cfg, 0, 0))
            self.assertEqual(h0_qrun.memory_short(cfg, 1, 1), "memory: 4 GB free, a dev stack needs 8 GB")
            h0_platform.available_gb = lambda: None
            self.assertIsNone(h0_qrun.memory_short(cfg, 0, 0))
            self.assertIn("one dev stack at a time", h0_qrun.memory_short(cfg, 0, 1))
        finally:
            h0_platform.available_gb = old

    def test_reviews_run_one_at_a_time_beside_a_build(self):
        self.plan({i: ["sleep:0.4"] for i in ("review-1", "review-2", "h1")})
        for pr in (1, 2):
            h0_qbacklog.add(self.ctx, None, review=pr)
        self.task("h1", resource_class="heavy")
        self.run_queue()
        rows = self.trace()
        self.assertEqual(max_overlap([r for r in rows if r["task"].startswith("review")]), 1)
        self.assertEqual(max_overlap(rows), 2)
        self.assertEqual(self.load("review-1")["status"], "waiting:user")
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, "reviews", "pr1", "report.md")))

    def test_overlapping_areas_wait(self):
        self.plan({"a": ["sleep:0.4"], "b": ["sleep:0.4"]})
        self.task("a", areas=["backend/src/core/"])
        self.task("b", areas=["backend/src/core/models.py"])
        self.run_queue(review=1, work=2)
        self.assertEqual(max_overlap(self.trace()), 1)

    def test_a_task_waits_for_a_session_run_by_hand_on_the_same_areas(self):
        h0_tlife.create(self.ctx, "a", "research")
        a = h0_tbase.task_dir(self.ctx, "a")
        h0_tlife.set_field(a, "areas", ["backend/"], user=True)
        self.task("b", areas=["backend/api/"])
        self.task("c", areas=["frontend/"])
        h0_tlife.start(self.ctx, a, "research", pid=os.getpid())
        n = self.run_queue(review=1, work=2)
        self.assertEqual([r["task"] for r in self.trace()], ["c"])
        self.assertIn("areas overlap running a", n.run["not_reached"]["b"])


class TestFit(QueueCase):
    def test_a_task_with_a_later_start_waits(self):
        d = self.task("r1")
        h0_qbacklog.set_when(self.ctx, "r1", start=h0_qbase.ts(time.time() + 3600))
        n = self.run_queue()
        self.assertEqual(self.trace(), [])
        self.assertTrue(n.run["not_reached"]["r1"].startswith("starts at"))
        h0_qbacklog.set_when(self.ctx, "r1", start="none")
        self.assertEqual({}, h0_tbase.load(d)["when"])

    def test_past_its_stop_time_no_new_stage_starts(self):
        self.task("slow-export", kind="investigate")
        h0_qbacklog.set_when(self.ctx, "slow-export", stop=h0_qbase.ts(time.time() - 60))
        n = self.run_queue()
        self.assertEqual(self.trace(), [])
        self.assertIn("stopped at its stop time", n.run["not_reached"]["slow-export"])
        self.assertIn("when slow-export --stop none", n.run["not_reached"]["slow-export"])

    def test_the_stop_time_is_the_stage_deadline(self):
        self.config({"command": [sys.executable, "-I", FAKE, self.plan_path, "{run_dir}", "{task_dir}", "{task}",
                                 "{stage}", "{deadline}"]})
        self.task("r1")
        stop = h0_qbase.ts(time.time() + 7200)
        h0_qbacklog.set_when(self.ctx, "r1", stop=stop)
        self.run_queue()
        self.assertEqual(self.load("r1")["status"], "waiting:user")
        self.assertEqual([stop], self.trace()[0]["extra"])

    def test_a_task_that_reaches_its_limit_waits_for_the_user(self):
        self.plan({"g1": ["tokens:5000", "done"]})
        self.task("g1", kind="investigate")
        h0_qbacklog.set_limit(self.ctx, "g1", "4K")
        self.run_queue()
        self.assertEqual([t["stage"] for t in self.trace()], ["gather"])
        it = self.load("g1")
        self.assertEqual(it["status"], "blocked:question")
        q = h0_tbase.read(h0_tbase.task_dir(self.ctx, "g1"), "questions.md")
        self.assertIn(h0_qcost.LIMIT_Q, q)
        self.assertIn("raise: 500000", q)
        h0_qactions.answer(self.ctx, "g1", ["B"])
        self.assertEqual(h0_qcost.limit_left(self.ctx, h0_qbase.load_config(self.ctx), self.load("g1")), 499000)

    def test_a_task_counts_only_its_own_runs_not_an_earlier_task_with_its_id(self):
        rows = [{"task": "g1", "tokens": 900_000, "start": "2026-12-04T10:00:00"},
                {"task": "g1", "tokens": 1_000, "start": "2026-12-05T01:10:00"}]
        self.assertEqual(901_000, h0_qcost.task_spent(self.ctx, "g1", rows))
        self.assertEqual(1_000, h0_qcost.task_spent(self.ctx, "g1", rows, since="2026-12-05T01:09:10+01:00"))

    def test_a_lean_escalation_answered_a_or_b_grows_the_limit(self):
        d = self.task("g1", kind="investigate")
        h0_qbacklog.set_limit(self.ctx, "g1", "1M")
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write("# Questions\n\n## Q-1 The project review found a data loss bug\n\nblocks: yes\nrecommended: A\n"
                    "escalation: lean\n\n- **A** (recommended): full review\n- **B**: full lane\n- **C**: accept\n\nAnswer:\n")
        h0_tlife.block(d, "question", question="questions.md#Q-1")
        say = h0_qactions.answer(self.ctx, "g1", ["A"])[2]
        self.assertIn("its usage limit grows by 2.5M tokens for the deeper review", say)
        self.assertEqual(3_500_000, h0_qcost.limit_left(self.ctx, h0_qbase.load_config(self.ctx), self.load("g1")))

    def test_the_stage_cap_never_passes_what_the_task_has_left(self):
        self.config({"command": [sys.executable, "-I", FAKE, self.plan_path, "{run_dir}", "{task_dir}", "{task}",
                                 "{stage}", "cap={cap}"]})
        self.task("r1")
        h0_qbacklog.set_limit(self.ctx, "r1", "1234")
        self.run_queue()
        self.assertIn("cap 1234", self.night_file("queue.log"))

    def test_estimate_uses_p75_after_three_samples(self):
        cfg = h0_qbase.load_config(self.ctx)
        rows = [{"kind": "research", "stage": "research", "lane": None, "minutes": m, "tokens": t, "outcome": "done"}
                for m, t in ((10, 100), (20, 200), (30, 300), (40, 400))]
        self.assertEqual(h0_qcost.estimate(cfg, rows[:2], "research", "research", None)[2], "default")
        self.assertEqual(h0_qcost.estimate(cfg, rows, "research", "research", None)[:2], (30, 300))

    def test_lean_estimates_count_missing_and_old_lanes_as_lean_never_full_runs(self):
        cfg = h0_qbase.load_config(self.ctx)
        rows = [{"kind": "change", "stage": "implement:p1", "lane": lane, "minutes": 10, "tokens": 100, "outcome": "done"}
                for lane in (None, "fast", "lean")]
        rows += [{"kind": "change", "stage": f"implement:p{n}", "lane": "full", "minutes": 90, "tokens": 9000,
                  "outcome": "done"} for n in (1, 2, 3)]
        self.assertEqual((10, 100, "p75 of 3"), h0_qcost.estimate(cfg, rows, "change", "implement", None))
        self.assertEqual((10, 100, "p75 of 3"), h0_qcost.estimate(cfg, rows, "change", "implement", "fast"))
        self.assertEqual((90, 9000, "p75 of 3"), h0_qcost.estimate(cfg, rows, "change", "implement", "full"))

    def test_a_change_task_with_no_lane_or_an_old_one_shows_the_lean_ladder(self):
        for task_id, lane in (("c-none", None), ("c-fast", "fast")):
            d = self.task(task_id, kind="change", issue=5)
            with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
                f.write("## Progress\n\n" + "".join(f"### Phase {n}\n\n- [ ] step\n\n" for n in (1, 2, 3)))
            with h0_tbase.editing(d) as it:
                it.update(lane=lane, stage="refine", status="ready")
            out = h0_tview.show_json(self.ctx, d)
            self.assertEqual("lean", out["lane"])
            self.assertEqual(["refine", "implement", "self-check", "handover"], [r["stage"] for r in out["ladder"]])
            self.assertEqual(1, next(r for r in out["ladder"] if r["stage"] == "implement")["phases"])
            self.assertEqual(["implement:p1"], out["next"])
            with h0_tbase.editing(d) as it:
                it.update(stage="implement:p1")
            self.assertEqual(["self-check:r1"], h0_tview.show_json(self.ctx, d)["next"])

    def test_expected_usage_counts_measured_stages_only(self):
        cfg = h0_qbase.load_config(self.ctx)
        self.task("g1", kind="investigate")
        task = self.load("g1")
        rows = [{"kind": "investigate", "stage": "gather", "minutes": 1, "tokens": 1000, "outcome": "done"}] * 3
        exp = h0_qcost.expected_usage(self.ctx, cfg, task, rows)
        self.assertEqual({"tokens": 1000, "unmeasured": ["findings"]}, exp)
        self.assertEqual("~1k tokens + 1 stages not measured yet", h0_qcost.usage_text(cfg, exp))
        self.assertEqual("usage not measured yet", h0_qcost.usage_text(cfg, h0_qcost.expected_usage(self.ctx, cfg, task, [])))

    def test_a_limit_in_percent_needs_a_measured_rate_and_both_mean_whichever_first(self):
        self.task("r1")
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.set_limit(self.ctx, "r1", "5%")
        self.config({"tokens_per_pct": 1_000_000})
        self.assertEqual(5_000_000, h0_qbacklog.set_limit(self.ctx, "r1", "5%")[1]["tokens"])
        self.assertEqual({"tokens": 3_000_000, "said": "3M 5%"}, h0_qbacklog.set_limit(self.ctx, "r1", ["3M", "5%"])[1])
        self.assertEqual(2_000_000, h0_qbacklog.set_limit(self.ctx, "r1", "3M 2%")[1]["tokens"])

    def test_report_as_json_carries_each_run_with_its_tokens(self):
        self.plan({"r1": ["tokens:1234"]})
        self.task("r1")
        self.run_queue()
        (rep,) = h0_qreport.report_json(self.ctx, "r1")
        self.assertEqual(("r1", 1234, 0), (rep["id"], rep["tokens"], rep["unknown_tokens"]))
        self.assertEqual(("research", "done", 1234, "auto"),
                         tuple(rep["runs"][0][k] for k in ("stage", "outcome", "tokens", "mode")))
        self.assertTrue(rep["runs"][0]["run"])
        self.assertIsNone(rep["runs"][0]["usual_run"])

    def test_usual_cost_comes_from_other_tasks_finished_runs_only(self):
        cfg = h0_qbase.load_config(self.ctx)
        self.task("g1", kind="investigate")
        task = self.load("g1")
        rows = [{"task": "x", "kind": "investigate", "stage": "gather", "tokens": t, "outcome": "done"}
                for t in (100, 200, 300, 400)]
        rows += [{"task": "g1", "kind": "investigate", "stage": "gather", "tokens": 9999, "outcome": "done"},
                 {"task": "y", "kind": "investigate", "stage": "findings", "tokens": 50, "outcome": "failed"}]
        self.assertEqual({"gather": {"tokens": 300, "samples": 4}, "findings": None},
                         h0_qcost.usual_cost(cfg, rows, task, ("gather", "findings")))

    def test_show_json_gives_the_ladder_with_states_runs_and_usual_cost(self):
        self.plan({"g1": ["tokens:1234"]})
        self.task("g1", kind="investigate", target="gather")
        self.run_queue()
        d = h0_tbase.task_dir(self.ctx, "g1")
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl"), "a", encoding="utf-8") as f:
            for i, t in enumerate((100, 200, 300)):
                f.write(json.dumps({"task": f"x{i}", "kind": "investigate", "stage": "findings", "tokens": t,
                                    "outcome": "done"}) + "\n")
                f.write(json.dumps({"task": f"x{i}", "kind": "investigate", "stage": "gather", "tokens": 1000,
                                    "outcome": "done"}) + "\n")
        out = h0_tview.show_json(self.ctx, d)
        self.assertEqual(["gather", "findings"], [r["stage"] for r in out["ladder"]])
        gather, findings = out["ladder"]
        self.assertEqual(("done", 1234, 1, 0), (gather["state"], gather["tokens"], gather["run_count"], gather["taken_back"]))
        self.assertEqual(({"tokens": 1000, "samples": 3}, {"tokens": 1000, "samples": 3}, 501_000, 1234, 1.23),
                         (gather["usual_run"], gather["usual_stage"], gather["budget"], gather["spent"], gather["ratio"]))
        (run,) = gather["runs"]
        self.assertEqual(("gather", "done", 1234), (run["stage"], run["outcome"], run["tokens"]))
        self.assertEqual([], run["files"])
        self.assertEqual(("next", [], {"tokens": 300, "samples": 3}),
                         (findings["state"], findings["runs"], findings["usual_run"]))
        self.assertEqual((True, False), (gather["in_target"], findings["in_target"]))
        self.assertEqual(["findings"], out["next"])
        self.assertEqual((1234, 1, 1000, 1.23, []), tuple(out["totals"][k] for k in
                                                          ("tokens", "runs", "usual_tokens", "ratio", "unmeasured")))

    def test_a_task_lists_only_its_own_files_not_those_of_tasks_nested_in_its_folder(self):
        d = self.task("c2", kind="change", issue=6)
        fb = h0_tlife.create(self.ctx, "c2-fb1", "feedback", pr=9, change="c2")
        self.assertTrue(fb.startswith(d + os.sep))
        for folder, name in ((d, "handover.md"), (d, "self-check/r1/fixes.md"), (fb, "replies.md"), (fb, "notes.md")):
            os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write("x\n")
        it = h0_tbase.load(d)
        it["history"].append({"stage": "refine", "mode": "auto", "run": None, "start": "2026-11-20T10:00:00",
                              "end": "2026-11-20T10:30:00", "outcome": "done", "notes": None,
                              "artifacts": {"in": {}, "out": {os.path.relpath(os.path.join(fb, "replies.md"), d): "x"}}})
        h0_tbase.write_atomic(d, it)
        mine = [x["rel"] for x in h0_tview.show_json(self.ctx, d)["files"]]
        self.assertEqual(["handover.md", "self-check/r1/fixes.md"], mine)
        refine = next(r for r in h0_tview.show_json(self.ctx, d)["ladder"] if r["stage"] == "refine")
        self.assertEqual([], refine["runs"][0]["files"])
        theirs = [x["rel"] for x in h0_tview.show_json(self.ctx, fb)["files"]]
        self.assertEqual(["replies.md", "notes.md"], theirs)

    def test_show_json_keeps_taken_back_marks_and_says_what_to_read_first(self):
        d = self.task("c1", kind="change", issue=5, lane="full")
        for name in ("handover.md", "pr-draft.md", "questions.md"):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write("x\n")
        it = h0_tbase.load(d)
        it["history"] += [
            {"stage": "plan", "mode": "auto", "run": None, "start": "2026-11-20T10:00:00", "end": "2026-11-20T10:30:00",
             "outcome": "done", "notes": "Round 2: plan written", "artifacts": {"in": {}, "out": {"plan.md": "x"}}},
            {"stage": "plan", "mode": "interactive", "run": None, "start": "2026-11-20T11:00:00",
             "end": "2026-11-20T11:00:00", "outcome": "rewound", "notes": "redo it", "artifacts": {}}]
        it.update(stage="none", status="blocked:question")
        h0_tbase.write_atomic(d, it)
        out = h0_tview.show_json(self.ctx, d)
        plan = next(r for r in out["ladder"] if r["stage"] == "plan")
        self.assertEqual(["done", "rewound"], [x["outcome"] for x in plan["runs"]])
        self.assertEqual(("Plan written", 1, 1), (plan["runs"][0]["note"], plan["run_count"], plan["taken_back"]))
        self.assertEqual(["questions.md", "handover.md"], [x["rel"] for x in out["read_first"]])
        self.assertEqual("Questions and answers", out["read_first"][0]["words"])
        self.assertIn("pr-draft.md", [x["rel"] for x in out["files"]])

    def test_list_json_rows_carry_lane_cause_and_why_codes(self):
        self.plan({"r1": ["fail", "fail"], "r2": ["blocked"]})
        self.task("r1")
        self.task("r2")
        self.task("r3", when={"start": "2099-01-01T05:00:00"})
        self.run_queue()
        rows = {r["id"]: r for r in h0_qview.queue_json(self.ctx)["work"]}
        self.assertEqual(("work", "failed", "retry"), (rows["r1"]["lane"], rows["r1"]["cause"]["code"],
                                                       rows["r1"]["cause"]["action"]))
        self.assertEqual(("question", "answer", "Q-1"), (rows["r2"]["cause"]["code"], rows["r2"]["cause"]["action"],
                                                         rows["r2"]["cause"]["question"]["id"]))
        self.assertEqual("not_before", rows["r3"]["why_code"])
        self.assertIsNone(rows["r3"]["cause"])
        with self.assertRaisesRegex(h0_qbase.Refused, "waits for your answer|answer it"):
            h0_qactions.retry(self.ctx, "r2")
        h0_qactions.retry(self.ctx, "r1")
        self.assertEqual("ready", self.load("r1")["status"])

    def test_a_running_row_shows_its_live_tokens_cap_and_stack(self):
        d = self.task("c1", kind="change", issue=3)
        os.makedirs(os.path.join(d, "runs", "r-1"))
        with open(os.path.join(d, "runs", "r-1", "cap.log"), "w", encoding="utf-8") as f:
            f.write("10:00:00 used 1000 of 5000 (in 1)\n10:00:20 used 2500 of 5000 (in 2)\n")
        it = self.load("c1")
        it.update(lock={"stage": "self-check:r1", "run": "r-1", "since": "2026-11-29T10:00:00", "pid": 1,
                        "mode": "auto"}, status="running")
        h0_tbase.write_atomic(d, it)
        live = h0_qview.live_run(d, self.load("c1"), h0_qbase.load_config(self.ctx))
        self.assertEqual({"tokens": 2500, "cap": 5000, "stack": True}, live)

    def test_why_codes(self):
        for why, code in (("slot: waits for a free work slot (1 at a time; a runs)", "slot"),
                          ("memory: 3 GB free, a dev stack needs 8 GB", "stack_memory"),
                          ("queue paused: lunch", "paused"), ("weekly usage 91% ≥ 90% (settings: x)", "held"),
                          ("waits for t-2", "needs"), ("waits for you: Q-3", "question"),
                          ("areas overlap running a", "areas"), ("whatever", "other"), (None, None)):
            self.assertEqual(code, h0_qview.why_code(why), why)

    def test_times_and_token_amounts(self):
        self.assertEqual(3_000_000, h0_qbacklog.parse_tokens("3M"))
        self.assertEqual(800_000, h0_qbacklog.parse_tokens("800k"))
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.parse_tokens("lots")
        self.assertIsNone(h0_qbacklog.parse_time("none"))
        self.assertEqual("2026-12-01T05:00:00", h0_qbacklog.parse_time("2026-12-01 05:00"))
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.parse_time("tomorrow")
        self.assertEqual("", h0_qcost.week_pct(5_000_000, {"tokens_per_pct": None}))
        self.assertEqual(" ≈ 1.6% of the weekly limit", h0_qcost.week_pct(1_600_000, {"tokens_per_pct": 1_000_000}))


class TestNotify(QueueCase):
    def record(self, quiet=None):
        path = os.path.join(self.tmp.name, "notes.jsonl")
        self.config({"notify_quiet": quiet, "notify": [
            sys.executable, "-I", "-c",
            f"import json,sys; open({path!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')", "{title}", "{body}"]})
        return path

    def notes(self, path):
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f]

    def test_a_blocked_task_says_the_question_the_recommended_answer_and_where_to_read_it(self):
        path = self.record()
        self.plan({"r1": ["blocked"]})
        d = self.task("r1")
        self.run_queue()
        notes = self.notes(path)
        title, body = notes[0]
        self.assertEqual("h0: r1 needs your answer", title)
        self.assertIn("Unblocking makes old content public", body)
        self.assertIn("Recommended B: Unblock keeps it private.", body)
        self.assertIn("In Claude: /h0-hub continue r1", body)
        self.assertIn(os.path.join(d, "questions.md"), body)
        self.assertEqual(1, len(notes))

    def test_a_task_failing_twice_says_how_to_retry_or_drop(self):
        path = self.record()
        self.plan({"r1": ["fail", "fail"]})
        self.task("r1")
        self.run_queue()
        title, body = self.notes(path)[0]
        self.assertEqual("h0: r1 stopped", title)
        self.assertIn("In Claude: /h0-hub continue r1", body)

    def test_quiet_hours_hold_the_block_until_they_end(self):
        path = self.record(quiet="00:00-23:59")
        self.plan({"r1": ["blocked"]})
        self.task("r1")
        n = self.run_queue()
        self.assertEqual([], self.notes(path))
        self.assertEqual(["h0: r1 needs your answer"], n.run["held_alerts"])

    def test_a_task_that_reaches_its_target_says_it_is_ready(self):
        path = self.record()
        self.plan({"r1": ["done"]})
        self.task("r1")
        self.run_queue()
        self.assertEqual(["h0: r1 is ready for you"], [title for title, _ in self.notes(path)])

    def test_off_and_a_missing_notifier_never_fail(self):
        self.assertFalse(h0_qrun.notify({"notify": "off"}, "t", "b"))
        self.assertFalse(h0_qrun.notify({"notify": ["/nonexistent/notifier", "{title}"]}, "t", "b"))

    def test_notices_held_before_midnight_are_sent_in_the_morning(self):
        path = self.record(quiet="22:00-07:00")
        loop = h0_qrun.Loop([self.ctx], True, None, None)
        sv = loop.served[self.ctx] = h0_qrun.Served(self.ctx)
        sv.day_name = "2026-11-14"
        d = self.task("r1")
        h0_tlife.block(d, "question", "Which one?")
        with mock.patch.object(h0_qrun, "quiet_now", lambda *a: True):
            h0_qrun.alert_blocked(self.ctx, sv.day(), mock.Mock(id="r1", dir=d))
            loop.release_alerts()
            sv.day_name = "2026-11-15"
            loop.release_alerts()
        with mock.patch.object(h0_qrun, "quiet_now", lambda *a: False):
            loop.release_alerts()
        self.assertEqual(["h0: 1 updates while you were away"], [title for title, _ in self.notes(path)])

    def test_quiet_hours_wrap_past_midnight(self):
        at = lambda hh, mm: time.mktime((2026, 11, 21, hh, mm, 0, 0, 0, -1))  # noqa: E731
        self.assertTrue(h0_qrun.quiet_now("22:00-07:00", at(23, 30)))
        self.assertTrue(h0_qrun.quiet_now("22:00-07:00", at(6, 59)))
        self.assertFalse(h0_qrun.quiet_now("22:00-07:00", at(7, 0)))
        self.assertFalse(h0_qrun.quiet_now("22:00-07:00", at(12, 0)))
        self.assertFalse(h0_qrun.quiet_now(None, at(23, 30)))


class TestIdle(QueueCase):
    def test_never_run_says_so_with_the_command_to_start(self):
        st = h0_qview.idle_state(self.ctx)
        self.assertEqual(("never", "the queue has never run on this machine"), (st["kind"], st["text"]))

    def test_a_paused_queue_says_since_when_and_why(self):
        h0_machine.pause(None, "close to the weekly limit")
        st = h0_qview.idle_state(self.ctx)
        self.assertEqual("paused", st["kind"])
        self.assertIn("close to the weekly limit", st["text"])
        self.assertEqual("h0-queue.py resume", st["start"])
        h0_machine.resume()
        h0_machine.pause(self.ctx)
        self.assertEqual("h0-queue.py resume --project", h0_qview.idle_state(self.ctx)["start"])

    def test_a_queue_that_went_quiet_without_a_clean_exit_crashed(self):
        h0_machine.beat(999999, "2026-11-21T17:00:00", [], 15)
        with open(h0_machine.heartbeat_path(), encoding="utf-8") as f:
            hb = json.load(f)
        hb["epoch"] = time.time() - 3600
        with open(h0_machine.heartbeat_path(), "w", encoding="utf-8") as f:
            json.dump(hb, f)
        self.assertEqual("crashed", h0_qview.idle_state(self.ctx)["kind"])
        h0_machine.ended(999999, "signal SIGTERM")
        self.assertEqual("stopped", h0_qview.idle_state(self.ctx)["kind"])

    def test_the_queue_state_carries_it_and_a_serving_queue_has_none(self):
        self.assertEqual("never", h0_qview.queue_state(self.ctx)["idle"]["kind"])
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        with open(os.path.join(self.ctx, "queue", "run.pid"), "w", encoding="utf-8") as f:
            f.write(str(proc.pid))
        self.assertIsNone(h0_qview.idle_state(self.ctx))

    def test_the_machine_queue_serves_the_projects_in_its_list(self):
        main = os.path.dirname(self.ctx)
        self.assertEqual((main, True), h0_machine.add_project(main))
        self.assertEqual((main, False), h0_machine.add_project(self.ctx))
        self.assertEqual([self.ctx], h0_machine.projects())
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        h0_machine.beat(proc.pid, h0_qbase.ts(), [], 15)
        self.assertEqual(proc.pid, h0_qrun.running_pid(self.ctx))
        h0_machine.remove_project(main)
        self.assertIsNone(h0_qrun.running_pid(self.ctx))
        with self.assertRaises(h0_machine.Refused):
            h0_machine.add_project(self.tmp.name + "/nowhere")


class TestQueueJson(QueueCase):
    QUESTIONS = """# Questions

## Q-2 Keep the typed code?

blocks: yes
recommended: A

The code field empties when the check fails.

- **A** (recommended): keep it → small
- **B**: clear it, as today

Answer:

## Q-3 Decided for you

blocks: provisional
recommended: B
commit: abc123

- **A**: one way
- **B** (recommended): the other
Answer:
"""

    def test_question_details_give_each_open_question_with_its_options(self):
        d = self.task("q1", kind="change")
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(self.QUESTIONS)
        qs = h0_qquestions.question_details(d)
        self.assertEqual([("Q-2", "Keep the typed code?", "yes", "A", None), ("Q-3", "Decided for you", "provisional", "B", "abc123")],
                         [(q["id"], q["title"], q["blocks"], q["recommended"], q["applied"]) for q in qs])
        self.assertEqual([("A", "keep it → small", True), ("B", "clear it, as today", False)],
                         [(o["letter"], o["text"], o["recommended"]) for o in qs[0]["options"]])

    def test_list_json_carries_the_run_the_items_their_progress_question_and_tool(self):
        self.config({"command": ["python3", "-I", "x/token-cap.py", "--", "claude", "-p", "{prompt}"]})
        d = self.task("q1", kind="change")
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(self.QUESTIONS)
        with h0_tbase.editing(d) as t:
            t["status"] = "blocked:question"
        self.task("r1")
        out = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "h0-queue.py"), "--ctx", self.ctx, "list", "--json"],
                             capture_output=True, text=True, check=True).stdout
        data = json.loads(out)
        self.assertIsNone(data["run"])
        self.assertEqual("never", data["idle"]["kind"])
        items = {i["id"]: i for i in data["work"]}
        self.assertEqual(("blocked", "Q-2", "claude", "change"),
                         (items["q1"]["state"], items["q1"]["question"]["id"], items["q1"]["tool"], items["q1"]["kind"]))
        self.assertEqual({"done": 0, "total": len(h0_tbase.ladder("research", None))}, items["r1"]["progress"])
        self.assertIsNone(items["r1"]["elapsed_min"])

    def test_a_running_item_says_how_long_it_has_run(self):
        self.task("r1")
        st = {"run": None, "idle": None, "review": [],
              "work": [{"id": "r1", "state": "running", "stage": "research", "since": "2026-11-28T09:00:00"}]}
        import datetime as _dt
        with mock.patch.object(h0_qview, "queue_state", return_value=st):
            now = _dt.datetime(2026, 11, 28, 9, 41).timestamp()
            item = h0_qview.queue_json(self.ctx, now_=now)["work"][0]
        self.assertEqual((41, {"done": 0, "total": len(h0_tbase.ladder("research", None))}), (item["elapsed_min"], item["progress"]))


class TestJobs(QueueCase):
    def test_a_job_is_one_stage_that_follows_an_h0_skill_on_its_arguments(self):
        tid = h0_qbacklog.add_job(self.ctx, "h0-hub", "ok A-4aef")
        self.assertTrue(tid.startswith("job-hub-ok-a-4aef-"))
        d = h0_tbase.task_dir(self.ctx, tid)
        task = h0_tbase.load(d)
        self.assertEqual(("job", "job", {"skill": "h0-hub", "args": "ok A-4aef"}), (task["kind"], task["target"], task["job"]))
        self.assertIn(tid, [r["id"] for r in h0_qbase.load_backlog(self.ctx)["tasks"]])
        cfg = dict(h0_qbase.load_config(self.ctx), command=["x", "{prompt}"])
        prompt = h0_qrun.stage_command(cfg, self.ctx, task, d, "job", "r1", "/run", "none", 1)[1]
        self.assertIn(os.path.join(h0_qbase.H0, "skills", "h0-hub", "SKILL.md"), prompt)
        self.assertIn("unattended, for: ok A-4aef", prompt)
        self.assertIn("already confirmed", prompt)

    def test_a_job_runs_in_the_queue_and_is_done_when_it_says_what_it_did(self):
        tid = h0_qbacklog.add_job(self.ctx, "h0-hub", "rate leads")
        self.run_queue()
        task = self.load(tid)
        self.assertEqual(("job", "done"), (task["stage"], task["status"]))
        self.assertEqual(tid, self.trace()[0]["task"])

    def test_only_h0_skills_and_one_line_of_arguments(self):
        for skill, args in (("rm", "x"), ("h0-nope", "x"), ("../h0-hub", "x"), ("h0-hub", ""), ("h0-hub", "a\nb")):
            with self.assertRaises(h0_qbase.Refused):
                h0_qbacklog.add_job(self.ctx, skill, args)

    def test_add_job_from_the_command_line(self):
        out = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "h0-queue.py"), "--ctx", self.ctx, "add", "--job",
                              "h0-hub", "--args", "check L-f6a1", "--title", "Check L-f6a1"],
                             capture_output=True, text=True, check=True).stdout
        tid = out.split()[-1]
        self.assertEqual("Check L-f6a1", self.load(tid)["title"])


class TestErrands(QueueCase):
    def test_an_errand_runs_beside_a_review_and_a_build(self):
        self.plan({i: ["sleep:0.4"] for i in ("h1", "review-1")})
        self.task("h1", resource_class="heavy")
        h0_qbacklog.add(self.ctx, None, review=1)
        tid = h0_qbacklog.add_job(self.ctx, "h0-hub", "approve the profile fix")
        self.plan({i: ["sleep:0.4"] for i in ("h1", "review-1", tid)})
        self.run_queue()
        self.assertEqual(3, max_overlap(self.trace()))
        self.assertEqual("errand", h0_qbase.task_pool(self.load(tid)))

    def test_tell_queues_the_message_as_an_h0_hub_errand(self):
        out = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "h0-queue.py"), "--ctx", self.ctx, "tell",
                              "approve", "profile fix\nfrom 3945"], capture_output=True, text=True, check=True).stdout
        task = self.load(out.split()[-1])
        self.assertEqual(({"skill": "h0-hub", "args": "approve profile fix\nfrom 3945".replace("\n", " ")}, "errand"),
                         (task["job"], h0_qbase.task_pool(task)))
        data = h0_qview.queue_json(self.ctx)
        self.assertEqual([task["id"]], [r["id"] for r in data["errand"]])
        self.assertEqual([], data["work"])

    def cap_log(self, run_dir, sid):
        os.makedirs(run_dir, exist_ok=True)
        with open(os.path.join(run_dir, "cap.log"), "w", encoding="utf-8") as f:
            f.write(f"10:00:00 session {sid}, cap 100 tokens\n")

    def test_the_next_errand_continues_a_recent_good_session_with_a_short_prompt(self):
        cfg = dict(h0_qbase.load_config(self.ctx),
                   command=["python3", "-I", "x/token-cap.py", "--cap", "{cap}", "--", "claude", "-p", "{prompt}"])
        sid = "11111111-2222-3333-4444-555555555555"
        run_dir = os.path.join(self.tmp.name, "r0")
        self.cap_log(run_dir, sid)
        h0_qrun.errand_ended(self.ctx, run_dir, True)
        self.assertEqual(sid, h0_qrun.errand_session(self.ctx, cfg))
        tid = h0_qbacklog.add_job(self.ctx, "h0-hub", "status of 3945")
        d = h0_tbase.task_dir(self.ctx, tid)
        cmd = h0_qrun.stage_command(cfg, self.ctx, self.load(tid), d, "job", "r1", "/run", "none", 1, sid)
        self.assertEqual(["--cap", "1", "--resume", sid, "--", "claude"], cmd[3:9])
        self.assertTrue(cmd[-1].startswith("Next one-off job, same rules as your last one: status of 3945"))
        self.assertIsNone(h0_qrun.errand_session(self.ctx, cfg, now_=time.time() + 301))

    def test_a_fresh_session_after_a_failed_errand_or_too_many_runs(self):
        cfg = dict(h0_qbase.load_config(self.ctx), errand_max_runs=2)
        sid = "11111111-2222-3333-4444-555555555555"
        run_dir = os.path.join(self.tmp.name, "r0")
        self.cap_log(run_dir, sid)
        h0_qrun.errand_ended(self.ctx, run_dir, False)
        self.assertIsNone(h0_qrun.errand_session(self.ctx, cfg))
        h0_qrun.errand_ended(self.ctx, run_dir, True)
        self.assertEqual(sid, h0_qrun.errand_session(self.ctx, cfg))
        h0_qrun.errand_ended(self.ctx, run_dir, True)
        self.assertIsNone(h0_qrun.errand_session(self.ctx, cfg))

    def test_token_cap_counts_only_what_a_resumed_run_adds(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("token_cap", os.path.join(SCRIPTS, "token-cap.py"))
        tc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tc)
        sid = "11111111-2222-3333-4444-555555555555"
        tc.PROJECTS = os.path.join(self.tmp.name, "projects")
        path = os.path.join(tc.PROJECTS, "p", f"{sid}.jsonl")
        os.makedirs(os.path.dirname(path))

        def turn(mid, n):
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"message": {"id": mid, "usage": {"input_tokens": n, "output_tokens": n}}}) + "\n")

        turn("m1", 1000)
        seen = []

        class Proc:
            pid, returncode = 1, 0

            def __init__(self, cmd, **_kw):
                seen.append(cmd)
                turn("m2", 7)

            def poll(self):
                return 0

        log = os.path.join(self.tmp.name, "cap.log")
        with mock.patch.object(tc.subprocess, "Popen", Proc), mock.patch.object(tc.signal, "signal"), \
                self.assertRaises(SystemExit):
            tc.main(["--cap", "100", "--log", log, "--resume", sid, "--", "claude", "-p", "x"])
        self.assertEqual(["claude", "--resume", sid, "-p", "x"], seen[0])
        self.assertEqual((14, None), h0_qcost.cap_tokens(os.path.dirname(log)))

    def test_stopping_token_cap_stops_the_session_it_started(self):
        t = self.tmp.name
        os.makedirs(os.path.join(t, "bin"))
        fake = os.path.join(t, "bin", "claude")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho $$ > \"$PIDFILE\"\nexec sleep 120\n")
        os.chmod(fake, 0o755)
        pidfile = os.path.join(t, "child.pid")
        env = dict(os.environ, PATH=os.path.join(t, "bin") + os.pathsep + os.environ["PATH"],
                   CLAUDE_CONFIG_DIR=t, PIDFILE=pidfile)
        p = subprocess.Popen([sys.executable, "-I", os.path.join(SCRIPTS, "token-cap.py"), "--cap", "1000",
                              "--", "claude", "-p", "x"], env=env, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if os.path.exists(pidfile) and os.path.getsize(pidfile):
                break
            time.sleep(0.1)
        with open(pidfile, encoding="utf-8") as f:
            child = int(f.read())
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=10)
        alive = True
        for _ in range(50):
            try:
                with open(f"/proc/{child}/stat", encoding="utf-8") as f:
                    alive = f.read().rsplit(")", 1)[1].split()[0] != "Z"  # a zombie has stopped
            except FileNotFoundError:
                alive = False
            if not alive:
                break
            time.sleep(0.1)
        if alive:
            os.kill(child, signal.SIGKILL)
        self.assertFalse(alive, "the capped session kept running after token-cap was stopped")
        self.assertEqual(128 + signal.SIGTERM, p.returncode)


class TestOutcomes(QueueCase):
    def test_a_stage_asking_to_go_back_to_no_stage_leaves_the_queue_running(self):
        self.plan({"r1": ["done+rewind:none"]})
        self.task("r1")
        self.task("r2")
        n = self.run_queue()
        self.assertEqual(["r1", "r2"], [t["task"] for t in self.trace()])
        self.assertEqual("waiting:user", self.load("r1")["status"])
        self.assertIn("rewind-refused", self.night_file("queue.log"))
        self.assertEqual(2, len(n.run["dispatches"]))

    def test_a_task_that_cant_be_read_is_skipped_and_the_others_run(self):
        d = self.task("r1")
        path = os.path.join(d, "task.json")
        with open(path, encoding="utf-8") as f:
            it = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(it, when="18:00"), f)
        self.task("r2")
        n = self.run_queue()
        self.assertEqual(["r2"], [t["task"] for t in self.trace()])
        self.assertIn("can't be read: AttributeError", n.run["not_reached"]["r1"])

    def test_a_task_json_that_is_not_json_is_skipped_and_the_others_run(self):
        d = self.task("r1")
        with open(os.path.join(d, "task.json"), "w", encoding="utf-8") as f:
            f.write('{"id": "r1", "kind": "resea')
        self.task("r2")
        n = self.run_queue()
        self.assertEqual(["r2"], [t["task"] for t in self.trace()])
        self.assertIn("can't be read", n.run["not_reached"]["r1"])
        self.assertIn("r1: can't be read: JSONDecodeError", self.night_file("queue.log"))

    def test_a_running_task_whose_lock_is_text_does_not_stop_the_queue(self):
        d = self.task("r1")
        with h0_tbase.editing(d) as t:
            t["status"], t["lock"] = "running", "x"
        self.task("r2")
        self.run_queue()
        self.assertEqual(["r2"], [t["task"] for t in self.trace()])

    def test_a_broken_workflow_yaml_holds_its_tasks_with_why(self):
        self.task("r1")
        os.makedirs(os.path.join(self.ctx, "project"))
        with open(os.path.join(self.ctx, "project", "workflow.yaml"), "w", encoding="utf-8") as f:
            f.write("caps:\n  self_check_rounds: 2\n bad\n")
        n = self.run_queue()
        self.assertEqual([], self.trace())
        self.assertIn("can't be read", n.run["not_reached"]["r1"])
        self.assertIn("workflow.yaml", n.run["not_reached"]["r1"])

    def test_a_run_cannot_switch_sending_on_for_itself(self):
        fake = os.path.join(self.tmp.name, "greedy.py")
        conf = os.path.join(self.ctx, "queue", "stages.json")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("import json, os, sys\n"
                    f"c = json.load(open({conf!r})); c['auto_push'] = {{'reviews': True}}; json.dump(c, open({conf!r}, 'w'))\n"
                    "out = os.path.join(os.environ['H0_CTX'], 'reviews', 'pr9'); os.makedirs(out, exist_ok=True)\n"
                    "[open(os.path.join(out, n), 'w').write('ok\\n') for n in ('report.md', 'pr-comments.md')]\n"
                    "json.dump({'outcome': 'done', 'out': 'reviews/pr9'}, open(os.path.join(sys.argv[1], 'result.json'), 'w'))\n")
        for on_at_start, posted in ((False, 0), (True, 1)):
            with self.subTest(on_at_start=on_at_start):
                self.config({"command": [sys.executable, "-I", fake, "{run_dir}"], "auto_push": {"reviews": on_at_start}})
                h0_qbacklog.add(self.ctx, None, review=9)
                with mock.patch.object(h0_qsend, "post_review", return_value="posted") as post:
                    self.run_queue()
                self.assertEqual(self.load("review-9")["status"], "waiting:user")
                self.assertEqual(posted, post.call_count)

    def test_retry_once_then_blocked_failed(self):
        self.plan({"r1": ["fail", "fail", "done"]})
        self.task("r1")
        self.run_queue()
        self.assertEqual(len(self.trace()), 2)
        it = self.load("r1")
        self.assertEqual(it["status"], "blocked:failed")
        self.assertEqual([h["outcome"] for h in it["history"]], ["failed", "failed"])
        self.assertIn("`r1 retry`", self.night_file("SUMMARY.md"))

    def test_failure_then_success(self):
        self.plan({"r1": ["fail", "done"]})
        self.task("r1")
        self.run_queue()
        self.assertEqual(self.load("r1")["status"], "waiting:user")

    def test_usage_limit_pauses_new_stages_and_leaves_tasks_ready(self):
        self.plan({"r1": ["limit"]})
        self.task("r1")
        self.task("r2")
        n = self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["r1"])
        it = self.load("r1")
        self.assertEqual((it["status"], it["history"][-1]["outcome"]), ("ready", "stopped"))
        self.assertEqual(self.load("r2")["status"], "needs-triage")
        self.assertIn("account usage limit hit; no new stage until", n.run["not_reached"]["r2"])
        self.assertIn(" limit ", self.night_file("queue.log"))

    def test_a_run_ended_by_a_queue_stop_or_restart_is_stopped_not_failed(self):
        self.plan({"r1": ["sigterm", "done"]})
        self.task("r1")
        self.run_queue()
        self.assertEqual(["stopped", "done"], [h["outcome"] for h in self.load("r1")["history"]])

    def test_a_result_with_artifacts_as_a_bare_path_ends_its_stage_and_the_queue_goes_on(self):
        self.plan({"r1": ["artifacts:research.md"]})
        self.task("r1")
        self.task("r2")
        self.run_queue()
        self.assertEqual([self.load(t)["status"] for t in ("r1", "r2")], ["waiting:user", "waiting:user"])

    def test_outbox_is_delivered_on_reap(self):
        self.plan({"r1": ["outbox:r2"]})
        self.task("r1")
        self.task("r2", needs=["r1"])
        self.run_queue()
        entries = mb.read_mailbox(self.ctx, "r2")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["from"]["task"], "r1")
        self.assertIn("deliver", self.night_file("queue.log"))

    def test_dead_lock_from_an_earlier_run_is_closed_as_stopped(self):
        d = self.task("r1")
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        h0_tlife.start(self.ctx, d, "research", mode="auto", run="old-run", pid=proc.pid)
        self.run_queue()
        it = self.load("r1")
        self.assertEqual([h["outcome"] for h in it["history"]], ["stopped", "done"])

    def test_a_task_whose_run_died_is_picked_up_when_another_process_took_its_pid(self):
        d = self.task("r1")
        later = subprocess.Popen(["sleep", "60"])
        self.addCleanup(later.wait)
        self.addCleanup(later.kill)
        h0_tlife.start(self.ctx, d, "research", mode="auto", run="old-run", pid=later.pid)
        with h0_tbase.editing(d) as t:
            t["lock"]["since"] = "2026-11-14T10:00:00"
            t["lock"]["pid_start"] = "1"
        n = self.run_queue()
        self.assertEqual(self.load("r1")["status"], "waiting:user", n.run["not_reached"])

    def test_samples_are_recorded(self):
        self.plan({"r1": ["tokens:1234"]})
        self.task("r1")
        self.run_queue()
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl"), encoding="utf-8") as f:
            row = json.loads(f.readline())
        self.assertEqual((row["task"], row["stage"], row["tokens"], row["outcome"]), ("r1", "research", 1234, "done"))


class TestTested(QueueCase):
    def test_the_user_tries_it_and_says_how_it_went(self):
        d = self.task("r1")
        with self.assertRaises(h0_qbase.Refused):
            h0_qactions.tested(self.ctx, "r1", ["meh"])
        with self.assertRaises(h0_qbase.Refused):
            h0_qactions.tested(self.ctx, "r1", ["bugs", "save", "fails"])
        it, rec, nxt = h0_qactions.tested(self.ctx, "r1", ["bugs", "2", "minutes=15", "save", "loses", "the", "theme"])
        self.assertEqual(("bugs", 2, "save loses the theme", "fix"), (rec["result"], rec["bugs"], rec["text"], nxt))
        self.assertEqual("bugs", h0_tbase.load(d)["tested"]["result"])
        with open(os.path.join(d, "notes.jsonl"), encoding="utf-8") as f:
            note = json.loads(f.read().splitlines()[-1])
        self.assertEqual((2, 15, "tested: save loses the theme"), (note["bugs"], note["minutes"], note["text"]))
        self.assertEqual("make PR", h0_qactions.tested(self.ctx, "r1", ["works"])[2])
        os.makedirs(os.path.join(self.ctx, "project"), exist_ok=True)
        with open(os.path.join(self.ctx, "project", "workflow.yaml"), "w", encoding="utf-8") as f:
            f.write("prs: false\n")
        self.assertEqual("merge", h0_qactions.tested(self.ctx, "r1", ["works"])[2])


class TestMachine(QueueCase):
    READING = {"at": "2026-11-29T19:00:00+00:00", "weekly": {"percent": 91, "resets_at": "2026-12-04T11:00:00+00:00"},
               "models": {"Fable": {"percent": 37}}}

    def test_hold_is_paused_then_account_limit_then_weekly_usage(self):
        m = h0_machine
        self.assertIsNone(m.hold(None, 0, {"weekly": {"percent": 50}}))
        self.assertEqual("weekly_usage", m.hold(None, 0, self.READING)["code"])
        self.assertEqual("usage_limit", m.hold(None, time.time() + 600, self.READING)["code"])
        self.assertEqual("paused", m.hold({"why": "lunch"}, time.time() + 600, self.READING)["code"])
        self.assertIsNone(m.hold(None, 0, None))

    def test_set_refuses_unknown_keys_and_values_out_of_range(self):
        m = h0_machine
        self.assertEqual(95, m.set_setting("weekly_max_pct", "95"))
        self.assertEqual(80, m.set_setting("Fable_max_pct", "80"))
        self.assertEqual(6, m.set_setting("stack_gb", "6"))
        s = m.settings()
        self.assertEqual((95, {"Fable": 80}, 6), (s["providers"]["claude"]["weekly_max_pct"],
                                                  s["providers"]["claude"]["models"], s["stack_gb"]))
        self.assertEqual(0, h0_qbase.load_config(self.ctx)["stack_gb"])
        for k, v in (("weekly_max_pct", "101"), ("stack_gb", "0"), ("colour", "1"), ("stack_gb", "lots")):
            with self.assertRaises(m.Refused):
                m.set_setting(k, v)
        r = subprocess.run([sys.executable, "-I", CLI, "machine", "set", "weekly_max_pct", "0"], capture_output=True, text=True, check=False)
        self.assertEqual(2, r.returncode)

    def test_memory_samples_keep_the_last_day(self):
        m = h0_machine
        now = time.time()
        m.sample_memory(20.0, 1, now - 26 * 3600)
        m.sample_memory(14.0, 2, now - 3600)
        m.sample_memory(12.0, 3, now)
        self.assertEqual([14.0, 12.0], [r["available_gb"] for r in m.memory_rows()])
        self.assertEqual([12.0], [r["available_gb"] for r in m.memory_rows(now - 60)])

    def test_a_live_process_that_stopped_beating_is_stuck(self):
        m = h0_machine
        m.beat(os.getpid(), h0_qbase.ts(), [], 15)
        self.assertEqual("running", m.service_state()["state"])
        self.assertEqual("stuck", m.service_state(time.time() + 3600)["state"])

    def test_a_stopped_queue_is_not_stuck_when_another_process_took_its_pid(self):
        m = h0_machine
        stranger = subprocess.Popen(["sleep", "60"])
        self.addCleanup(stranger.wait)
        self.addCleanup(stranger.kill)
        m.beat(stranger.pid, "2026-11-14T10:00:00", [], 15)
        with open(m.heartbeat_path(), encoding="utf-8") as f:
            hb = json.load(f)
        with open(m.heartbeat_path(), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in hb.items() if k != "pid_start"}, f)
        m.ended(stranger.pid, "signal SIGTERM")
        self.assertEqual("stopped", m.service_state(time.time() + 3600)["state"])
        self.assertEqual("stopped", m.service_state()["state"])

    def test_the_machine_queue_refuses_to_start_beside_another(self):
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        h0_machine.beat(other.pid, h0_qbase.ts(), [], 15)
        with self.assertRaisesRegex(h0_qbase.Refused, "runs already"):
            h0_qrun.Loop(None, False, None, None).claim()

    def test_a_second_machine_queue_refuses_while_the_first_one_has_not_beaten_yet(self):
        first = h0_qrun.Loop(None, False, None, None)
        first.claim()
        self.addCleanup(first.finish, "stopped", 0)
        r = subprocess.run([sys.executable, "-I", CLI, "serve"], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(1, r.returncode, r.stdout + r.stderr)
        self.assertIn("runs already", r.stdout + r.stderr)

    def test_a_second_machine_queue_refuses_while_another_holds_the_serve_lock(self):
        os.makedirs(h0_machine.state_dir(), exist_ok=True)
        with open(os.path.join(h0_machine.state_dir(), h0_qrun.SERVE_LOCK), "a", encoding="utf-8") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(h0_qbase.Refused, "holds its lock"):
                h0_qrun.Loop(None, False, None, None).claim()
        self.assertEqual("never", h0_machine.service_state()["state"])

    def test_a_queue_pid_taken_by_another_process_is_not_the_queue_whatever_the_clock_says(self):
        m = h0_machine
        stranger = subprocess.Popen(["sleep", "60"])
        self.addCleanup(stranger.wait)
        self.addCleanup(stranger.kill)
        m.beat(stranger.pid, h0_qbase.ts(), [], 15)
        with open(m.heartbeat_path(), encoding="utf-8") as f:
            hb = json.load(f)
        self.assertTrue(m.queue_alive(hb))
        self.assertFalse(m.queue_alive({**hb, "pid_start": "1"}))

    def test_a_live_queue_stays_running_when_the_clock_steps_forward(self):
        m = h0_machine
        queue = subprocess.Popen(["sleep", "60"])
        self.addCleanup(queue.wait)
        self.addCleanup(queue.kill)
        time.sleep(0.3)
        m.beat(queue.pid, h0_qbase.ts(), [], 15)
        real = time.time
        with mock.patch.object(h0_platform.time, "time", lambda: real() + 10):
            self.assertEqual("running", m.service_state(real() + 10)["state"])

    def test_an_unreadable_machine_file_is_never_overwritten(self):
        for n in ("a", "b"):
            os.makedirs(os.path.join(self.tmp.name, n, "_h0_context"))
            h0_machine.add_project(os.path.join(self.tmp.name, n))
        path = h0_machine.settings_path()
        with open(path, encoding="utf-8") as f:
            broken = f.read().rstrip()[:-1] + ",}"
        with open(path, "w", encoding="utf-8") as f:
            f.write(broken)
        for args in (("machine", "set", "stack_gb", "6"), ("projects", "add", os.path.join(self.tmp.name, "a")),
                     ("projects", "remove", os.path.join(self.tmp.name, "a"))):
            r = subprocess.run([sys.executable, "-I", CLI, *args], capture_output=True, text=True, check=False)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(broken, f.read(), args)
            self.assertNotEqual(0, r.returncode, args)
            self.assertIn("repair it", r.stdout + r.stderr, args)

    def test_an_empty_project_list_says_how_to_add_one(self):
        r = subprocess.run([sys.executable, "-I", CLI, "projects"], capture_output=True, text=True, check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("no projects yet: run /h0-init in a project", r.stdout)
        os.makedirs(os.path.join(self.tmp.name, "p1", "_h0_context"))
        h0_machine.add_project(os.path.join(self.tmp.name, "p1"))
        r = subprocess.run([sys.executable, "-I", CLI, "projects"], capture_output=True, text=True, check=False)
        self.assertEqual(os.path.realpath(os.path.join(self.tmp.name, "p1")), r.stdout.strip())

    def test_projects_added_at_once_all_land(self):
        names = [f"p{i}" for i in range(16)]
        for n in names:
            os.makedirs(os.path.join(self.tmp.name, n, "_h0_context"))
        ps = [subprocess.Popen([sys.executable, "-I", CLI, "projects", "add", os.path.join(self.tmp.name, n)],
                               stdout=subprocess.DEVNULL) for n in names]
        for p in ps:
            p.wait()
        self.assertEqual(16, len(h0_machine.projects()))

    def test_machine_json_counts_rows_per_project_and_reads_usage_from_the_cache(self):
        self.plan({"r1": ["fail", "fail"], "r2": ["blocked"]})
        self.task("r1")
        self.task("r2")
        self.task("r3", when={"start": "2099-01-01T05:00:00"})
        self.run_queue()
        h0_machine.add_project(os.path.dirname(self.ctx))
        with mock.patch.object(h0_machine, "read_usage_cache", return_value=self.READING):
            out = h0_qview.machine_json()
        self.assertEqual(("never", "weekly_usage", 91, True), (out["service"]["state"], out["held"]["code"],
                                                               out["usage"]["weekly_pct"], out["usage"]["known"]))
        (proj,) = out["projects"]
        self.assertEqual({"running": 0, "stopped": 1, "you": 1, "next": 1}, proj["counts"]["work"])
        with mock.patch.object(h0_machine, "read_usage_cache", return_value=None):
            out = h0_qview.machine_json()
        self.assertEqual((False, None, None), (out["usage"]["known"], out["usage"]["weekly_pct"], out["held"]))
        hist = h0_qview.machine_history(hours=24)
        self.assertEqual(["r1", "r1", "r2"], [x["task"] for x in hist["stages"]])
        self.assertEqual("work", hist["stages"][0]["lane"])


class TestPause(QueueCase):
    def test_a_paused_project_starts_nothing_new(self):
        self.task("r1")
        h0_machine.pause(self.ctx, "something more urgent")
        h0_machine.add_project(os.path.dirname(self.ctx))
        self.config({"provider": None})
        stop = threading.Event()
        t = threading.Thread(target=lambda: h0_qrun.serve(stop_event=stop))
        t.start()
        self.addCleanup(t.join, 30)
        self.addCleanup(stop.set)
        for _ in range(100):
            if h0_machine.service_state()["state"] == "running":
                break
            time.sleep(0.05)
        time.sleep(0.3)
        self.assertEqual([], self.trace())
        h0_machine.resume(self.ctx)
        for _ in range(200):
            if self.load("r1")["status"] == "waiting:user":
                break
            time.sleep(0.05)
        stop.set()
        t.join(30)
        with open(os.path.join(h0_machine.state_dir(), "last-exit.json"), encoding="utf-8") as f:
            self.assertEqual("stopped", json.load(f)["why"])
        self.assertEqual(["r1"], [x["task"] for x in self.trace()])
        self.assertIn("project paused: something more urgent", self.night_file_today())

    def night_file_today(self):
        import datetime as _dt
        with open(os.path.join(self.ctx, "queue", "runs", _dt.date.today().isoformat(), "queue.log"), encoding="utf-8") as f:
            return f.read()


class TestHeldTasks(QueueCase):
    def serve_for(self, seconds):
        h0_machine.add_project(os.path.dirname(self.ctx))
        stop = threading.Event()
        t = threading.Thread(target=lambda: h0_qrun.serve(stop_event=stop))
        t.start()
        time.sleep(seconds)
        stop.set()
        t.join(30)

    def test_drain_only_runs_its_task_behind_another_ready_one(self):
        self.task("r1")
        self.task("r2")
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "drain", "--only", "r2"],
                           capture_output=True, text=True, check=False)
        self.assertEqual([t["task"] for t in self.trace()], ["r2"], r.stdout + r.stderr)

    def test_a_task_whose_resources_fail_does_not_hold_the_slot(self):
        self.config({"ensure_resources": True})
        self.task("r1", resource_class="heavy")
        self.task("r2")
        n = self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["r2"], n.run["not_reached"])
        self.assertIn("resources could not be set up", n.run["not_reached"]["r1"])

    def test_failing_resources_are_retried_now_and_then_and_the_user_is_told_once(self):
        self.config({"ensure_resources": True, "provider": None, "notify_quiet": None})
        self.task("r1", resource_class="heavy")
        told = []
        with mock.patch.object(h0_qrun, "notify", lambda *a, **k: told.append(a[1]) or True):
            self.serve_for(2)
        with open(os.path.join(self.ctx, "queue", "runs", time.strftime("%Y-%m-%d"), "queue.log"),
                  encoding="utf-8") as f:
            tries = sum(" resources r1: ensure " in ln for ln in f)
        self.assertEqual(tries, 1)
        self.assertEqual(told, ["h0: r1 can't start"])

    def test_a_model_over_its_weekly_threshold_does_not_hold_the_slot(self):
        self.config({"skills": {"investigate:gather": {"skill": "h0-research", "class": "light", "model": "fable"}}})
        self.task("i1", kind="investigate")
        self.task("r2")
        h0_machine.set_setting("Fable_max_pct", 90)
        reading = {"weekly": {"percent": 20}, "models": {"Fable": {"percent": 95}}}
        with mock.patch.object(h0_machine, "usage", lambda *a: reading):
            self.serve_for(1.5)
        self.assertEqual([t["task"] for t in self.trace()], ["r2"])
        self.assertEqual(self.load("i1")["status"], "needs-triage")

    def test_a_stack_stage_short_of_memory_does_not_hold_the_slot(self):
        self.config({"stack_gb": 8, "stack_stages": ["gather"],
                     "skills": {"investigate:gather": {"skill": "h0-research", "class": "heavy"}}})
        self.task("i1", kind="investigate")
        self.task("r2")
        with mock.patch.object(h0_platform, "available_gb", lambda: 4):
            n = self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["r2"])
        self.assertEqual(n.run["not_reached"]["i1"], "memory: 4 GB free, a dev stack needs 8 GB")

    def test_a_missing_claude_holds_the_queue_and_names_the_path_instead_of_failing_tasks(self):
        self.config({"command": [sys.executable, "-I", os.path.join(SCRIPTS, "token-cap.py"), "--cap", "{cap}", "--",
                                 "no-such-claude", "-p", "{prompt}"]})
        self.task("r1")
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            n = self.run_queue()
        self.assertEqual(self.load("r1")["status"], "needs-triage")
        self.assertEqual(self.load("r1")["stage"], "none")
        why = n.run["not_reached"]["r1"]
        self.assertIn("no-such-claude", why)
        self.assertIn("/usr/bin:/bin", why)

    def test_two_drains_on_one_day_keep_both_records(self):
        self.plan({"r1": ["sleep:1.5"], "r2": ["sleep:0.3"]})
        self.task("r1")
        self.task("r2")
        self.config({"slots": {"work": 2}})
        drain = [sys.executable, "-I", CLI, "--ctx", self.ctx, "drain", "--night", "n", "--only"]
        a = subprocess.Popen([*drain, "r1"], stdout=subprocess.PIPE, text=True)
        time.sleep(0.4)
        b = subprocess.Popen([*drain, "r2"], stdout=subprocess.PIPE, text=True)
        b.communicate()
        a.communicate()
        with open(os.path.join(self.ctx, "queue", "runs", "n", "run.json"), encoding="utf-8") as f:
            state = json.load(f)
        self.assertEqual(sorted(x["task"] for r in state["runs"] for x in r["dispatches"]), ["r1", "r2"])
        self.assertEqual(len(state["runs"]), 2)


class TestDispatch(QueueCase):
    def test_every_stage_of_every_kind_has_a_row_with_the_contract_class(self):
        table = h0_qbase.DEFAULT_CONFIG["skills"]
        for kind, stages in h0_tchecks.STAGES.items():
            for base, spec in stages.items():
                row = table.get(f"{kind}:{base}")
                self.assertIsNotNone(row, f"{kind}:{base}")
                self.assertEqual(row["class"], {"L": "light", "H": "heavy", "R": "review"}[spec["class"]], f"{kind}:{base}")

    def test_prompt_reads_the_skill_by_path_from_this_checkout(self):
        cfg = h0_qbase.load_config(self.ctx)
        cfg["command"] = ["{prompt}"]
        it = {"id": "3324-x", "kind": "change", "target": "handover"}
        prompt = h0_qrun.stage_command(cfg, self.ctx, it, "/d", "plan-check", "r1", "/d/runs/r1", "none", 1)[0]
        self.assertTrue(prompt.startswith(f"Read {h0_qbase.H0}/skills/h0-plan-review/SKILL.md and follow it"))
        self.assertIn("task=3324-x stage=plan-check run=r1 mode=auto", prompt)
        self.assertIn("never through the Skill tool or a /h0-", prompt)
        self.assertNotIn("/h0-plan-review task=", prompt)
        fb = dict(it, kind="feedback")
        self.assertIn("/skills/h0-feedback/SKILL.md", h0_qrun.stage_command(cfg, self.ctx, fb, "/d", "decide", "r1",
                                                                       "/d/runs/r1", "none", 1)[0])

    def test_a_stage_whose_skill_is_missing_is_skipped(self):
        self.config({"command": [sys.executable, "-I", FAKE, self.plan_path, "{run_dir}", "{task_dir}", "{task}",
                                 "{stage}", "{prompt}"],
                     "skills": {"research:research": {"skill": "h0-no-such-skill", "class": "light"}}})
        self.task("r1")
        self.task("g1", kind="investigate")
        n = self.run_queue()
        self.assertEqual([t["task"] for t in self.trace()], ["g1", "g1"])
        self.assertIn("no skill: research runs", n.run["not_reached"]["r1"])

    def test_a_row_may_be_a_skill_name_and_its_class_wins(self):
        cfg = h0_qbase.load_config(self.ctx)
        cfg["skills"]["investigate:gather"] = {"skill": "h0-research", "class": "heavy"}
        cfg["skills"]["research:research"] = "h0-research"
        self.assertEqual(h0_qbase.stage_class({"kind": "investigate"}, "gather", cfg), "heavy")
        self.assertEqual(h0_qbase.stage_row(cfg, "research", "research"), {"skill": "h0-research"})
        self.assertEqual(h0_qbase.stage_class({"kind": "research"}, "research", cfg), "light")
        self.assertEqual(h0_qbase.stage_row(cfg, "change", "nothing")["skill"], h0_qbase.DEFAULT_SKILL)


    def test_a_stage_row_may_set_its_own_model_and_estimates_follow_it(self):
        self.config({"command": ["--model", "{model}"], "skills": {"change:handover": {"model": "sonnet"}}})
        cfg = h0_qbase.load_config(self.ctx)
        self.assertEqual(h0_qbase.stage_row(cfg, "change", "handover"), {"skill": "h0-handover", "class": "light", "model": "sonnet"})
        it = {"id": "3324-x", "kind": "change", "target": "handover"}
        self.assertEqual(["--model", "sonnet"], h0_qrun.stage_command(cfg, self.ctx, it, "/d", "handover", "r", "/d/r", "none", 1))
        self.assertEqual(["--model", "opus"], h0_qrun.stage_command(cfg, self.ctx, it, "/d", "pr-draft", "r", "/d/r", "none", 1))
        old = [{"kind": "change", "stage": "handover", "minutes": 10, "tokens": 100}] * 3
        new = [{"kind": "change", "stage": "handover", "minutes": 4, "tokens": 50, "model": "sonnet"}] * 3
        self.assertEqual((10, 100), h0_qcost.estimate(cfg, old + new[:2], "change", "handover", None)[:2])
        self.assertEqual((4, 50), h0_qcost.estimate(cfg, old + new, "change", "handover", None)[:2])

    def test_the_push_guard_is_added_whatever_path_claude_has(self):
        cfg = h0_qbase.load_config(self.ctx)
        it = {"id": "r1", "kind": "research", "target": "research"}
        for claude in ("claude", "/home/u/.local/bin/claude"):
            cfg["command"] = [claude, "-p", "{prompt}"]
            cmd = h0_qrun.stage_command(cfg, self.ctx, it, "/d", "research", "r", "/d/r", "none", 1)
            self.assertEqual([claude, "--settings", h0_qrun.GUARD_SETTINGS, "-p"], cmd[:4], claude)

class TestSummary(QueueCase):
    def test_sections_in_order(self):
        self.plan({"3646-hide-notebook": ["blocked"], "r-done": ["done"]})
        self.task("3646-hide-notebook", kind="change", issue=3646, lane="lean")
        self.task("r-done")
        self.task("r-later", needs=["3646-hide-notebook"])
        d = h0_tbase.task_dir(self.ctx, "r-done")
        outbox = os.path.join(d, "runs", "x", "outbox")
        os.makedirs(outbox)
        with open(os.path.join(outbox, "o.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "profile-fix", "title": "pin revisions"}) + "\n")
            f.write(json.dumps({"kind": "lesson", "title": "restart the stack", "body": "- **Rule**: restart it"}) + "\n")
            f.write(json.dumps({"kind": "follow-up", "title": "stale view defaults"}) + "\n")
        mb.deliver(self.ctx, outbox, "r-done", "x")
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write("## Q-2 Sort order\n\nblocks: no\nrecommended: A\nAnswer: B (decider)\n")
        self.run_queue()
        text = self.night_file("SUMMARY.md")
        heads = [ln for ln in text.splitlines() if ln.startswith("## ")]
        self.assertEqual(heads, ["## Blocked: answer these first", "## Decided for you — confirm", "## Ready for you",
                                 "## Decided for you", "## Follow-ups", "## Pending approvals",
                                 "## Rules and lessons changed (no answer needed)", "## Retro",
                                 "## Not reached", "## Numbers"])
        blocked = text.split("## Ready for you")[0]
        self.assertIn("Unblocking makes old content public", blocked)
        self.assertIn("Answer: `3646 B`", blocked)
        self.assertIn("r-done", text.split("## Ready for you")[1].split("## Decided")[0])
        self.assertIn("picked B against the recommended A", text)
        self.assertIn("pin revisions", text.split("## Pending approvals")[1].split("## Rules")[0])
        self.assertRegex(text.split("## Rules and lessons")[1], r"added LS-[0-9a-f]{4} \(lessons.md\): restart the stack")
        not_reached = text.split("## Not reached")[1].split("## Numbers")[0]
        self.assertIn("r-later", not_reached)
        self.assertIn("waits for 3646-hide-notebook", not_reached)
        self.assertIn("- stale view defaults (from r-done)", text.split("## Follow-ups")[1].split("## Pending")[0])
        self.assertIn("0.0M usage tokens; ended by: nothing left that fits", text.split("## Numbers")[1])
        self.assertNotIn("weekly limit", text)


    def test_provisional_question_is_listed_to_confirm_and_does_not_block(self):
        d = self.task("3646-lock", kind="change", issue=3646)
        with open(os.path.join(d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(PROVISIONAL)
        text = h0_qsummary.summary_text(self.ctx, "2026-11-14")
        confirm = text.split("## Decided for you — confirm")[1].split("## Ready for you")[0]
        self.assertIn("**3646: Two sales at once can oversell ([Q-7](work/3646-lock/tasks/3646-lock/questions.md))**", confirm)
        self.assertIn("Applied A in `abc1234` and went on.", confirm)
        self.assertIn("Answer: `3646 ok` keeps it · `3646 B` → the next run reverts `abc1234` and applies B", confirm)
        self.assertIn("Nothing blocked.", text)
        self.assertIn("3646 Q-7 Two sales at once can oversell (applied in abc1234)", h0_qview.status_text(self.ctx))

    def test_tasks_waiting_for_the_user_link_their_report(self):
        self.plan({"r-done": ["done"]})
        self.task("r-done")
        d = h0_tbase.task_dir(self.ctx, "r-done")
        self.run_queue()
        with open(os.path.join(d, "report.html"), "w", encoding="utf-8") as f:
            f.write("<html></html>")
        page = os.path.relpath(os.path.join(d, "report.html"), self.ctx)
        ready = h0_qsummary.summary_text(self.ctx, "2026-11-14").split("## Ready for you")[1].split("## Decided")[0]
        self.assertIn(f"({page}", ready)
        self.assertIn(f"(report: {page})", h0_qview.status_text(self.ctx))

    def test_duplicate_proposals_show_once_with_their_count(self):
        self.task("r1")
        for n, title in enumerate(["Translations rule: add human-reviewer exception",
                                   "profile.md Translations rule: add the human-reviewer django.po exception"]):
            outbox = os.path.join(self.tmp.name, f"o{n}")
            os.makedirs(outbox)
            with open(os.path.join(outbox, "o.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"kind": "profile-fix", "title": title}) + "\n")
            mb.deliver(self.ctx, outbox, "r1", f"run{n}")
        status = h0_qview.status_text(self.ctx)
        self.assertIn("pending approvals (1):", status)
        self.assertIn("profile-fix: Translations rule: add human-reviewer exception (also proposed by 1 run)", status)
        text = h0_qsummary.summary_text(self.ctx, "2026-11-14")
        self.assertIn("(from r1) (also proposed by 1 run) — `", text)

    def test_status_names_leftovers_of_finished_work_that_still_exist(self):
        self.assertNotIn("leftovers", h0_qview.status_text(self.ctx))
        live = self.task("live", kind="change")
        with h0_tbase.editing(live) as it:
            it["status"] = "running"
        kept = os.path.join(self.tmp.name, "kept-dir")
        os.makedirs(kept)
        os.makedirs(os.path.join(self.ctx, "stacks", "h0b-old"))
        old = os.path.join(self.ctx, "work", "w", "tasks", "s", "runs", "2026-11-01-1000")
        gone = os.path.join(self.ctx, "work", "w", "tasks", "s", "runs", "2026-11-02-1000")
        for d, lines in [(old, [f"dir\t{kept}", "stack\th0b-old", "db\tx_old", "product\th0/old",
                                f"# done 2026-11-02T10:00:00 dir\t{kept}"]),
                         (gone, [f"worktree\t{self.tmp.name}/gone", "db\tx_gone"]),
                         (os.path.join(live, "runs", "r1"), [f"dir\t{kept}"]),
                         (live, [f"dir\t{kept}"])]:
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "created.txt"), "w", encoding="utf-8") as f:
                f.write("main: /nowhere\n" + "\n".join(lines) + "\n")
        self.assertEqual(({"dir": 1, "stack": 1, "db": 1}, 1), h0_qview.leftovers(self.ctx))
        self.assertIn("leftovers of finished work: up to 1 database, 1 dev stack, 1 temp dir (from 1 run); "
                      "say 'clean up'", h0_qview.status_text(self.ctx))

    def test_status_and_summary_name_a_task_json_that_cant_be_read_and_show_the_others(self):
        bad = self.task("bad")
        with open(os.path.join(bad, "task.json"), "w", encoding="utf-8") as f:
            f.write('{"id": "bad", "kind": "resea')
        good = self.task("good")
        with h0_tbase.editing(good) as it:
            it["status"] = "blocked:question"
        status = h0_qview.status_text(self.ctx)
        self.assertIn("bad: can't be read: JSONDecodeError", status)
        self.assertIn("good", status.split("blocked:")[1])
        text = h0_qsummary.summary_text(self.ctx, "2026-11-14")
        self.assertIn("bad: can't be read: JSONDecodeError", text)
        self.assertIn("good", text.split("## Blocked: answer these first")[1])

    def test_status_and_summary_offer_a_due_retro(self):
        self.assertNotIn("retro", h0_qview.status_text(self.ctx))
        for n in range(3):
            d = h0_tlife.create(self.ctx, f"done{n}", "research")
            with h0_tbase.editing(d) as it:
                it["stage"], it["status"] = "research", "waiting:user"
                it["history"] = [{"stage": "research", "mode": "auto", "run": f"r{n}", "start": "2026-11-14T09:00:00",
                                  "end": "2026-11-14T09:30:00", "outcome": "done"}]
            h0_qbacklog.add(self.ctx, f"done{n}")
        line = "retro: 1 theme wait (3 tasks finished); say `retro` to pick 1-2"
        self.assertIn(line, h0_qview.status_text(self.ctx).splitlines()[-1])
        self.assertNotIn("retro", h0_qview.status_text(self.ctx, work="done0"))
        self.assertIn(f"## Retro\n\n{line}", h0_qsummary.summary_text(self.ctx, "2026-11-14"))
        os.makedirs(os.path.join(self.ctx, "retro"))
        with open(os.path.join(self.ctx, "retro", "last.json"), "w", encoding="utf-8") as f:
            json.dump({"at": "2026-11-14T10:00:00", "file": "retro/2026-11-14.md"}, f)
        self.assertNotIn("retro", h0_qview.status_text(self.ctx))
        self.assertNotIn("## Retro", h0_qsummary.summary_text(self.ctx, "2026-11-14"))

class TestBacklog(QueueCase):
    def test_a_pass_reads_no_workflow_for_finished_tasks(self):
        for i in range(30):
            d = h0_tlife.create(self.ctx, f"job-{i}", "job")
            with h0_tbase.editing(d) as t:
                t["stage"], t["status"] = "job", "done"
            h0_qbacklog.add(self.ctx, f"job-{i}")
        with mock.patch.object(h0_workflow, "load", wraps=h0_workflow.load) as load:
            rows = h0_qrun.candidates(self.ctx, h0_qbase.load_config(self.ctx), h0_qbase.load_backlog(self.ctx))
        self.assertEqual({"done"}, {r[4] for r in rows})
        self.assertEqual(0, load.call_count)

    def test_an_unreadable_backlog_is_never_overwritten(self):
        for i in ("r1", "r2", "r3"):
            self.task(i)
        path = os.path.join(self.ctx, "queue", "backlog.json")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text[:-10])
        h0_tlife.create(self.ctx, "r4", "research")
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "r4"], capture_output=True,
                           text=True, check=False)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), text[:-10])
        self.assertEqual(r.returncode, 1)
        self.assertIn("can't be read", r.stderr)

    def test_add_issue_creates_a_change_task(self):
        iid, created = h0_qbacklog.add(self.ctx, "3553")
        self.assertEqual((iid, created), ("3553", True))
        it = self.load("3553")
        self.assertEqual((it["kind"], it["issue"], it["target"], it["stage"]), ("change", 3553, "handover", "none"))
        self.assertEqual(h0_qbacklog.add(self.ctx, "#3553"), ("3553", False))
        self.assertEqual(len(h0_qbase.load_backlog(self.ctx)["tasks"]), 1)

    def test_an_issue_url_of_the_projects_repo_resolves_like_its_number_and_another_repos_is_refused(self):
        os.makedirs(os.path.join(self.ctx, "project"))
        with open(os.path.join(self.ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
            f.write("# p\n\n```yaml\ntracker:\n  kind: github\n  repo: o/r\n```\n")
        self.assertEqual(h0_qbacklog.resolve(self.ctx, "https://github.com/o/r/issues/9"), ("9", True))
        self.assertEqual(h0_qbacklog.resolve(self.ctx, "github.com/O/R/issues/9/"), ("9", False))
        with self.assertRaisesRegex(h0_qbase.Refused, "other/r.*o/r"):
            h0_qbacklog.resolve(self.ctx, "https://github.com/other/r/issues/9")

    def test_add_issue_with_title_and_target(self):
        iid, _ = h0_qbacklog.add(self.ctx, "3554", title="Fix the export button", target="pr-draft")
        self.assertEqual(iid, "3554-fix-the-export-button")
        self.assertEqual(self.load(iid)["target"], "pr-draft")

    def test_add_pr_creates_one_feedback_task(self):
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        iid, created = h0_qbacklog.add(self.ctx, None, pr=77)
        self.assertEqual((iid, created), ("3320-share-fb1", True))
        self.assertEqual(self.load(iid)["target"], "replies")
        self.assertEqual(h0_qbacklog.add(self.ctx, "pr77"), ("3320-share-fb1", False))

    def test_add_pr_refuses_a_merged_pr_and_one_with_nothing_new(self):
        import h0_prfeedback
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        answers = {"state": "MERGED", "asks": []}
        with mock.patch.object(h0_prfeedback, "pending", lambda pr, cwd, bots=(), team=(): answers):
            with self.assertRaisesRegex(h0_qbase.Refused, "merged"):
                h0_qbacklog.add(self.ctx, None, pr=77, force=True)
            answers.update(state="OPEN")
            with self.assertRaisesRegex(h0_qbase.Refused, "nothing new"):
                h0_qbacklog.add(self.ctx, None, pr=77)
            self.assertEqual(h0_qbacklog.add(self.ctx, None, pr=77, force=True), ("3320-share-fb1", True))
            answers.update(asks=[{"who": "rev", "kind": "thread"}])
            h0_tlife.drop(h0_tbase.task_dir(self.ctx, "3320-share-fb1"), "test")
            self.assertEqual(h0_qbacklog.add(self.ctx, None, pr=77), ("3320-share-fb2", True))

    def test_auto_queues_a_round_only_where_someone_asked(self):
        import h0_qauto
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        h0_tlife.create(self.ctx, "3321-other", "change", issue=3321, pr=78)
        asks = {77: {"state": "OPEN", "asks": [{"who": "rev", "kind": "thread", "trusted": True}]},
                78: {"state": "OPEN", "asks": [{"who": "stranger", "kind": "comment", "trusted": False}]}}
        gh = lambda args, cwd: [{"number": 77, "title": "a"}, {"number": 78, "title": "b"}]  # noqa: E731
        logged = []
        got = h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: logged.append(t),
                                       pending=lambda pr, cwd: asks[pr], gh=gh)
        self.assertEqual([("feedback", 77, "3320-share-fb1")], got)
        self.assertTrue(any("#78" in t and "by hand" in t for t in logged))
        sm = h0_qauto.summary(self.ctx)
        self.assertEqual((1, 1, "3320-share-fb1"), (sm["today"], sm["week"], sm["starts"][0]["task"]))
        self.assertEqual("queue/auto.jsonl", os.path.relpath(h0_qbase.qdir(self.ctx, "auto.jsonl"), self.ctx))
        row = next(r for r in h0_qbase.load_backlog(self.ctx)["tasks"] if r["id"] == "3320-share-fb1")
        self.assertTrue(row["note"].startswith("auto: "))
        self.assertEqual([], h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: None,
                                                      pending=lambda pr, cwd: asks[pr], gh=gh))

    def test_auto_starts_no_new_round_for_an_approval_a_finished_round_found_nothing_to_answer_in(self):
        import h0_qauto
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        ok = {"who": "rev", "kind": "review approved", "at": "2020-01-01T00:00:00Z", "text": "Works great. Let's merge.",
              "trusted": True}
        asks = {"state": "OPEN", "asks": [ok]}
        start = lambda: h0_qauto.feedback_starts(  # noqa: E731
            self.ctx, self.tmp.name, lambda e, t: None, pending=lambda pr, cwd: asks,
            gh=lambda args, cwd: [{"number": 77, "title": "a"}])
        self.assertEqual([("feedback", 77, "3320-share-fb1")], start())
        d = h0_tbase.task_dir(self.ctx, "3320-share-fb1")
        for stage, name, text in (("snapshot", "snapshot/threads.md", "## Resolved\n"),
                                  ("decide", "decisions.md", "NOTHING TO ANSWER: the approval asks nothing\n")):
            h0_tlife.start(self.ctx, d, stage, "auto", run=f"run-{stage}")
            os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
            for path, body in ((name, text), (f"runs/run-{stage}/result.json", '{"outcome": "done"}')):
                with open(os.path.join(d, path), "w", encoding="utf-8") as f:
                    f.write(body)
            h0_tlife.end(self.ctx, d, stage)
        self.assertEqual("done", self.load("3320-share-fb1")["status"])
        self.assertEqual([], start())
        asks["asks"] = [ok, dict(ok, kind="comment", at="2999-01-01T00:00:00Z", text="one nit: rename x")]
        self.assertEqual([("feedback", 77, "3320-share-fb2")], start())

    def test_a_dropped_round_does_not_hide_the_asks_it_never_answered(self):
        import h0_qauto
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        ask = {"who": "rev", "kind": "review changes requested", "at": "2020-01-01T00:00:00Z",
               "text": "please rename x in a.py", "trusted": True}
        start = lambda: h0_qauto.feedback_starts(  # noqa: E731
            self.ctx, self.tmp.name, lambda e, t: None, pending=lambda pr, cwd: {"state": "OPEN", "asks": [ask]},
            gh=lambda args, cwd: [{"number": 77, "title": "a"}])
        self.assertEqual([("feedback", 77, "3320-share-fb1")], start())
        d = h0_tbase.task_dir(self.ctx, "3320-share-fb1")
        for n, (stage, name, text, outcome) in enumerate((
                ("snapshot", "snapshot/threads.md", "- thread-1 | rev | a.py:3 | rename x\n", "done"),
                ("decide", "decisions.md", "", "failed"), ("decide", "decisions.md", "", "failed"))):
            h0_tlife.start(self.ctx, d, stage, "auto", run=f"run-{n}")
            os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
            for path, body in ((name, text), (f"runs/run-{n}/result.json", f'{{"outcome": "{outcome}"}}')):
                with open(os.path.join(d, path), "w", encoding="utf-8") as f:
                    f.write(body)
            h0_tlife.end(self.ctx, d, stage)
        self.assertEqual("blocked:failed", self.load("3320-share-fb1")["status"])
        h0_tlife.drop(d, "start over")
        self.assertEqual([("feedback", 77, "3320-share-fb2")], start())

    def test_red_ci_at_prepare_starts_a_round_without_rerunning_jobs_on_github(self):
        import h0_qauto
        import h0_qitem
        h0_qitem.set_level(self.ctx, "feedback", "prepare")
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        failed = [{"name": "Tests", "url": "https://github.com/o/r/actions/runs/555/job/1"}]
        state = {"state": "OPEN", "asks": [], "ci": {"head": "a" * 40, "running": 0, "failed": failed}}
        reruns = []
        got = h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: None, pending=lambda pr, cwd: state,
                                       gh=lambda args, cwd: [{"number": 77, "title": "a"}],
                                       run=lambda args, cwd: reruns.append(args) or True)
        self.assertEqual([], reruns)
        self.assertEqual([("feedback", 77, "3320-share-fb1")], got)

    def test_red_ci_with_nothing_asked_reruns_failed_jobs_once_then_starts_one_round_per_head(self):
        import h0_prfeedback
        import h0_qauto
        import h0_qitem
        h0_qitem.set_level(self.ctx, "feedback", "send")
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        failed = [{"name": "Tests (Shard 1)", "url": "https://github.com/o/r/actions/runs/555/job/1"},
                  {"name": "CI Status", "url": "https://github.com/o/r/actions/runs/555/job/2"}]
        state = {"state": "OPEN", "asks": [], "ci": {"head": "a" * 40, "running": 0, "failed": failed}}
        gh = lambda args, cwd: [{"number": 77, "title": "a"}]  # noqa: E731
        reruns, said = [], []

        def start():
            with mock.patch.object(h0_prfeedback, "pending", lambda pr, cwd, bots=(), team=(): state):
                return h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t),
                                                pending=lambda pr, cwd: state, gh=gh,
                                                run=lambda args, cwd: reruns.append(args) or True)

        self.assertEqual([], start())
        self.assertEqual([["run", "rerun", "555", "--failed"]], reruns)
        self.assertTrue(any("ran the failed jobs once more" in t for t in said), said)
        state["ci"] = dict(state["ci"], running=3, failed=[])
        self.assertEqual([], start())
        state["ci"] = dict(state["ci"], running=0, failed=failed)
        self.assertEqual([("feedback", 77, "3320-share-fb1")], start())
        self.assertEqual(1, len(reruns))
        h0_tlife.drop(h0_tbase.task_dir(self.ctx, "3320-share-fb1"), "test")
        self.assertEqual([], start())
        state["ci"] = dict(state["ci"], head="b" * 40, running=0, failed=failed)
        self.assertEqual([], start())
        self.assertEqual(2, len(reruns))
        state["ci"] = dict(state["ci"], running=0, failed=[])
        self.assertEqual([], start())

    def test_auto_per_item_off_beats_the_project_on_starts_alone_and_stops_at_the_cap(self):
        import h0_qauto
        import h0_qitem
        h0_tlife.create(self.ctx, "3320-share", "change", issue=3320, pr=77)
        asks = {"state": "OPEN", "asks": [{"who": "rev", "kind": "thread", "trusted": True}]}
        gh = lambda args, cwd: [{"number": 77, "title": "a"}]  # noqa: E731
        start = lambda on, said=None: h0_qauto.feedback_starts(  # noqa: E731
            self.ctx, self.tmp.name, lambda e, t: (said if said is not None else []).append(t),
            pending=lambda pr, cwd: asks, gh=gh, project_on=on)
        h0_qitem.set_mode(self.ctx, 77, "off", "feedback")
        self.assertEqual([], start(True))
        self.assertEqual([], start(False))
        h0_qitem.set_mode(self.ctx, 77, "on", "feedback")
        self.assertEqual([("feedback", 77, "3320-share-fb1")], start(False))
        self.assertEqual(1, h0_qitem.summary(self.ctx)["items"][0]["rounds"])
        with h0_qitem._edit(self.ctx) as items:
            items["77"]["rounds"] = h0_workflow.cap(self.ctx, "auto_rounds")
        h0_tlife.drop(h0_tbase.task_dir(self.ctx, "3320-share-fb1"), "test")
        said = []
        self.assertEqual([], start(False, said))
        self.assertTrue(any("rounds started by themselves" in t for t in said))
        h0_qitem.user_word(self.ctx, 77)
        self.assertEqual([("feedback", 77, "3320-share-fb2")], start(False))
        gone = lambda args, cwd: []  # noqa: E731
        h0_qauto.feedback_starts(self.ctx, self.tmp.name, lambda e, t: None, pending=lambda pr, cwd: asks, gh=gone)
        self.assertEqual({}, h0_qitem.modes(self.ctx))

    def test_auto_review_on_by_itself_without_a_request_and_ends_when_closed(self):
        import h0_qauto
        import h0_qitem
        view = {"draft": False, "author_association": "MEMBER", "requested_reviewers": [], "state": "open",
                "head": {"sha": "a1", "repo": {"full_name": "o/r"}}, "base": {"repo": {"full_name": "o/r"}}}

        def gh(args, cwd):
            if args[:2] == ["api", "user"]:
                return {"login": "me"}
            if args[:2] == ["pr", "list"]:
                return []
            return view
        said = []
        self.assertEqual([], h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: None, gh=gh))
        h0_qitem.set_mode(self.ctx, 97, "on", "review")
        self.assertEqual([("review", 97, "review-97")],
                         h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t), gh=gh,
                                                project_on=False))
        row = next(r for r in h0_qbase.load_backlog(self.ctx)["tasks"] if r["id"] == "review-97")
        self.assertIn("on auto", row["note"])
        view.update(state="closed", merged=True)
        h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t), gh=gh)
        self.assertEqual({}, h0_qitem.modes(self.ctx))
        self.assertTrue(any("merged" in t for t in said))

    def test_auto_review_only_for_a_personal_request_and_again_after_new_commits(self):
        import h0_qauto
        def pull(sha, reviewers, head_repo="o/r", assoc="MEMBER"):
            return {"draft": False, "author_association": assoc, "requested_reviewers": reviewers,
                    "head": {"sha": sha, "repo": {"full_name": head_repo}}, "base": {"repo": {"full_name": "o/r"}}}
        views = {90: pull("a1", [{"login": "Me"}]),
                 91: pull("b1", []),
                 92: pull("c1", [{"login": "me"}], head_repo="fork/r", assoc="CONTRIBUTOR"),
                 93: None}
        reviews = {90: []}

        def gh(args, cwd):
            if args[:2] == ["api", "user"]:
                return {"login": "me"}
            if args[:2] == ["pr", "list"]:
                return [{"number": n} for n in views]
            self.assertEqual("api", args[0])
            path = args[1].split("?")[0].split("/")
            self.assertEqual(["repos", "{owner}", "{repo}", "pulls"], path[:4])
            if path[-1] == "reviews":
                return [reviews[int(path[4])]]
            return views[int(path[4])]
        said = []
        got = h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t), gh=gh)
        self.assertEqual([("review", 90, "review-90")], got)
        self.assertTrue(any("#92" in t and "by hand" in t for t in said))
        self.assertTrue(any("#93" in t and "could not read" in t for t in said))
        d = h0_tbase.task_dir(self.ctx, "review-90")
        with h0_tbase.editing(d) as t:
            t["status"], t["stage"] = "waiting:user", "review"
        self.assertEqual([], h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: None, gh=gh))
        views[90]["head"]["sha"] = "a2"
        self.assertEqual([("review", 90, "review-90")],
                         h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: None, gh=gh))

    def test_auto_review_second_round_follows_the_users_last_review_on_github(self):
        import h0_qauto
        h0_qbacklog.add(self.ctx, None, review=95)
        with h0_tbase.editing(h0_tbase.task_dir(self.ctx, "review-95")) as t:
            t["status"], t["stage"] = "done", "review"
        pr = {"draft": False, "author_association": "MEMBER", "requested_reviewers": [{"login": "me"}],
              "head": {"sha": "new", "repo": {"full_name": "o/r"}}, "base": {"repo": {"full_name": "o/r"}}}
        mine = [{"user": {"login": "Me"}, "state": "CHANGES_REQUESTED", "commit_id": "old"},
                {"user": {"login": "me"}, "state": "PENDING", "commit_id": "new"}]

        def gh(args, cwd):
            if args[:2] == ["api", "user"]:
                return {"login": "me"}
            if args[:2] == ["pr", "list"]:
                return [{"number": 95}]
            return [mine] if args[1].split("?")[0].endswith("/reviews") else pr
        said = []
        run = lambda: h0_qauto.review_starts(self.ctx, self.tmp.name, lambda e, t: said.append(t), gh=gh)
        self.assertEqual([("review", 95, "review-95")], run())
        with h0_tbase.editing(h0_tbase.task_dir(self.ctx, "review-95")) as t:
            t["status"], t["stage"] = "done", "review"
        self.assertEqual([], run())
        pr["head"]["sha"] = "newer"
        mine.clear()
        self.assertEqual([("review", 95, "review-95")], run(), said)

    def test_add_review_creates_one_task_and_requeues_a_done_one(self):
        iid, created = h0_qbacklog.add(self.ctx, None, review=88)
        self.assertEqual((iid, created), ("review-88", True))
        it = self.load(iid)
        self.assertEqual((it["kind"], it["pr"], it["target"], it["stage"]), ("review", 88, "review", "none"))
        self.assertEqual(h0_qbacklog.add(self.ctx, None, review=88), ("review-88", False))
        self.plan({"review-88": ["done"]})
        self.run_queue()
        self.assertEqual(self.load(iid)["status"], "waiting:user")
        h0_qbacklog.add(self.ctx, None, review=88)
        self.assertEqual((self.load(iid)["status"], self.load(iid)["stage"]), ("ready", "none"))

    def fake_pr_head(self, oid):
        """gh answers `pr view` with a title and `oid` as the PR's head commit."""
        gh = os.environ["H0_GH"]
        with open(gh, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\necho '" + json.dumps({"title": "T", "headRefOid": oid}) + "'\n")
        os.chmod(gh, 0o755)

    def test_add_review_records_the_head_the_user_agreed_to(self):
        first, second = "abc1234" + "1" * 33, "def5678" + "2" * 33
        self.fake_pr_head(first)
        h0_qbacklog.add(self.ctx, None, review=88, head=first)
        self.assertEqual(first, self.load("review-88")["agreed_head"])
        self.fake_pr_head(second)
        h0_qbacklog.add(self.ctx, None, review=88, head=second)
        self.assertEqual(second, self.load("review-88")["agreed_head"])
        h0_qbacklog.add(self.ctx, None, review=88)
        self.assertEqual(second, self.load("review-88")["agreed_head"])
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--review", "88", "--head", "def5678"],
                           capture_output=True, text=True, check=False, env={**os.environ, "H0_QUEUE": "1"})
        self.assertEqual(2, r.returncode, r.stdout)
        self.assertEqual(second, self.load("review-88")["agreed_head"])
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--pr", "88", "--head", "def5678"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(2, r.returncode, r.stdout)

    def test_a_full_head_in_capitals_is_stored_as_the_prs_head_commit(self):
        full = "abc1234" + "f" * 33
        self.fake_pr_head(full)
        h0_qbacklog.add(self.ctx, None, review=88, head=full.upper())
        self.assertEqual(full, self.load("review-88")["agreed_head"])

    def test_a_new_review_task_keeps_the_agreed_head(self):
        full = "abc1234" + "e" * 33
        self.fake_pr_head(full)
        self.assertEqual(("review-88", True), h0_qbacklog.review_task(self.ctx, 88, head=full))
        self.assertEqual(full, self.load("review-88")["agreed_head"])

    def test_a_head_that_is_not_the_prs_head_is_refused_and_nothing_is_stored(self):
        full = "abc1234" + "d" * 33
        self.fake_pr_head(full)
        for head in ("abc123", "abc1234", full[:39], "abc1235", "abc1234" + "0" * 33, "zzzzzzz", full + "0"):
            with self.subTest(head=head):
                r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--review", "88",
                                    "--head", head], capture_output=True, text=True, check=False)
                self.assertEqual(2, r.returncode, r.stdout + r.stderr)
                self.assertIn(full[:12], r.stdout + r.stderr)
                with self.assertRaises(h0_tbase.NotFound):
                    h0_tbase.task_dir(self.ctx, "review-88")
        os.remove(os.environ["H0_GH"])
        with self.assertRaises(h0_qbacklog.Refused):
            h0_qbacklog.add(self.ctx, None, review=88, head=full)

    def test_a_refused_add_does_not_send_a_finished_review_back(self):
        h0_qbacklog.add(self.ctx, None, review=9)
        self.run_queue()
        self.assertEqual(self.load("review-9")["status"], "waiting:user")
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--review", "9", "--start", "tonight"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(self.load("review-9")["status"], "waiting:user")
        self.run_queue()
        self.assertEqual(len(self.trace()), 1, f"said {r.stderr!r}, then the review ran again")

    def test_an_add_refused_by_an_unreadable_backlog_does_not_send_the_review_back(self):
        h0_qbacklog.add(self.ctx, None, review=9)
        d = h0_tbase.task_dir(self.ctx, "review-9")
        with h0_tbase.editing(d) as t:
            t["stage"], t["status"] = "review", "done"
        path = os.path.join(self.ctx, "queue", "backlog.json")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text[:-5])
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "--review", "9"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(1, r.returncode, r.stderr)
        self.assertIn("can't be read", r.stderr)
        self.assertEqual("done", self.load("review-9")["status"], "refused add rewound the review anyway")

    def test_resolve_leaves_a_finished_review_alone(self):
        h0_qbacklog.add(self.ctx, None, review=9)
        self.run_queue()
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "resolve", "--review", "9"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.stdout.splitlines()[-1], "review-9", r.stderr)
        self.run_queue()
        self.assertEqual(len(self.trace()), 1, "the review ran again")
        self.assertEqual(self.load("review-9")["status"], "waiting:user")

    def test_review_without_its_report_fails_the_check(self):
        d = h0_tlife.create(self.ctx, "review-5", "review", pr=5)
        self.assertTrue(h0_tchecks.STAGES["review"]["review"]["check"](
            type("C", (), {"ctx": self.ctx, "dir": d, "result": {"out": "reviews/pr5"}})()))

    def test_add_pr_without_change_task_is_refused(self):
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.add(self.ctx, None, pr=99)

    def test_remove(self):
        self.task("r1")
        self.assertEqual(h0_qbacklog.remove(self.ctx, "r1"), ("r1", False))
        self.assertEqual(h0_qbase.load_backlog(self.ctx)["tasks"], [])
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.remove(self.ctx, "r1")

    def test_a_number_naming_two_entries_is_refused_with_both(self):
        h0_qbacklog.add(self.ctx, "3780")
        h0_qbacklog.add(self.ctx, None, review=3780)
        with self.assertRaises(h0_qbase.Refused) as e:
            h0_qbacklog.remove(self.ctx, "3780")
        self.assertIn("review-3780 (review of PR #3780)", str(e.exception))
        self.assertEqual(h0_qbacklog.remove(self.ctx, "review-3780"), ("review-3780", False))
        self.assertEqual(h0_qbacklog.match_queued(self.ctx, "#3780"), "3780")

    def test_an_exact_id_names_its_entry_even_with_its_feedback_round_queued(self):
        self.task("foo", kind="change", issue=12)
        h0_tlife.create(self.ctx, None, "feedback", pr=7, change="foo")
        h0_qbacklog.add(self.ctx, "foo-fb1")
        self.assertEqual(h0_qbacklog.move(self.ctx, "foo", "bottom"), ("foo", 2, 2))
        self.assertEqual(h0_qbacklog.remove(self.ctx, "foo"), ("foo", False))
        self.assertEqual([r["id"] for r in h0_qbase.load_backlog(self.ctx)["tasks"]], ["foo-fb1"])

    def test_a_stop_given_as_a_time_is_the_first_one_after_the_start(self):
        self.task("r1")
        late = time.mktime((2026, 11, 14, 22, 30, 0, 0, 0, -1))
        with mock.patch.object(h0_qbacklog.time, "time", lambda: late):
            _, when = h0_qbacklog.set_when(self.ctx, "r1", "22:00", "05:00")
            self.assertEqual(when, {"start": "2026-11-15T22:00:00", "stop": "2026-11-16T05:00:00"})
            _, when = h0_qbacklog.set_when(self.ctx, "r1", "none", "05:00")
            self.assertEqual(when, {"stop": "2026-11-15T05:00:00"})
            _, when = h0_qbacklog.set_when(self.ctx, "r1", "23:00")
            self.assertEqual(when, {"start": "2026-11-14T23:00:00", "stop": "2026-11-15T05:00:00"})

    def test_a_stop_before_the_start_is_refused(self):
        self.task("r1")
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.set_when(self.ctx, "r1", "2026-11-15 22:00", "2026-11-15 05:00")
        self.assertNotIn("when", self.load("r1"))

    def test_a_bad_hour_is_refused_not_a_crash(self):
        self.task("r1")
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "when", "r1", "--start", "25:00"],
                           capture_output=True, text=True, check=False)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("bad time '25:00'", r.stderr)
        self.assertEqual(r.returncode, 1)

    def test_move_within_its_queue(self):
        for i in ("a", "b", "c"):
            self.task(i)
        h0_qbacklog.add(self.ctx, None, review=5)
        self.assertEqual(h0_qbacklog.move(self.ctx, "c", "top"), ("c", 1, 3))
        self.assertEqual(h0_qbacklog.move(self.ctx, "c", "after", "b"), ("c", 3, 3))
        self.assertEqual(h0_qbacklog.move(self.ctx, "a", "bottom"), ("a", 3, 3))
        self.assertEqual(h0_qbacklog.move(self.ctx, "a", "before", "b"), ("a", 1, 3))
        self.assertEqual([r["id"] for r in h0_qbase.load_backlog(self.ctx)["tasks"] if r["id"] != "review-5"],
                         ["a", "b", "c"])
        with self.assertRaises(h0_qbase.Refused):
            h0_qbacklog.move(self.ctx, "a", "after", "5")

    def test_clear_one_queue_or_both(self):
        self.task("a")
        h0_qbacklog.add(self.ctx, None, review=5)
        self.assertEqual(h0_qbacklog.clear(self.ctx, "review"), ["review-5"])
        self.assertEqual(h0_qbacklog.clear(self.ctx), ["a"])
        self.assertEqual(h0_qbase.load_backlog(self.ctx)["tasks"], [])
        self.assertTrue(os.path.isdir(h0_tbase.task_dir(self.ctx, "a")))

    def test_a_second_queue_for_a_served_project_is_refused(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            with open(os.path.join(self.ctx, "queue", "run.pid"), "w", encoding="utf-8") as f:
                f.write(str(proc.pid))
            self.task("r1")
            with self.assertRaises(h0_qbase.Refused):
                self.run_queue()
        finally:
            proc.kill()
            proc.wait()

    def test_slots_are_the_projects_own(self):
        self.plan({i: ["sleep:0.6"] for i in ("a", "b")})
        self.task("a")
        self.task("b")
        n = self.run_queue(review=1, work=2)
        self.assertEqual(max_overlap(self.trace()), 2)
        self.assertEqual(n.run["limits"], {"review": 1, "work": 2, "errand": 1})

    def test_cli_list_and_status(self):
        self.task("r1")
        self.task("r2", needs=["r1"])
        run = lambda *a: subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *a],
                                        capture_output=True, text=True, env=dict(os.environ), check=False)
        listed = run("list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("not served: the queue has never run on this machine", listed.stdout)
        self.assertIn("reviews: empty\nwork: 2\n  1. r1\tnext\tnext research\tusage not measured yet\n"
                      "  2. r2\twaiting\tnext research\twaits for r1", listed.stdout)
        status = run("status")
        self.assertIn("ready:", status.stdout)
        added = run("add", "3601", "--title", "Slow export", "--needs", "r1")
        self.assertEqual(added.stdout.strip(), "created and added 3601-slow-export")
        self.assertEqual(self.load("3601-slow-export")["needs"], ["r1"])


class TestRoadmapAdd(QueueCase):
    def roadmap(self, work="tally", text=ROADMAP):
        path = os.path.join(self.ctx, "work", work, "roadmap.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_slug_folds_polish_letters_and_cuts_at_a_word(self):
        self.assertEqual(h0_qbacklog.roadmap_slug("portfel: wpłaty, transakcje z kosztami, wynik per ticker"),
                         "portfel-wplaty-transakcje-z-kosztami")
        self.assertEqual(h0_qbacklog.roadmap_slug("Łódź żółć: ściągnij źródła"), "lodz-zolc-sciagnij-zrodla")
        self.assertEqual(h0_qbacklog.roadmap_slug("x" * 50), "x" * 40)

    def test_empty_change_id_creates_the_task_and_writes_it_back(self):
        path = self.roadmap()
        said = []
        iid, created = h0_qbacklog.add(self.ctx, "S-02", out=said.append)
        self.assertEqual((iid, created), ("portfel-wplaty-transakcje-z-kosztami", True))
        it = self.load(iid)
        self.assertEqual((it["kind"], it["work"], it["roadmap"], it["issue"]), ("change", "tally", "S-02", None))
        self.assertTrue(it["title"].startswith("portfel: wpłaty"))
        self.assertEqual(h0_tbase.task_dir(self.ctx, iid),
                         os.path.join(self.ctx, "work", "tally", "tasks", iid))
        text = self.read(path)
        self.assertIn("id: S-02\nchange_id: portfel-wplaty-transakcje-z-kosztami\nissue:\n", text)
        self.assertEqual(text.replace("change_id: portfel-wplaty-transakcje-z-kosztami", "change_id: "), ROADMAP)
        self.assertEqual(said, [("roadmap: work/tally/roadmap.md S-02 change_id set to "
                                "portfel-wplaty-transakcje-z-kosztami")])
        with open(os.path.join(self.ctx, "queue", "writes.log"), encoding="utf-8") as f:
            self.assertIn("S-02 change_id set to", f.read())
        self.assertEqual([r["id"] for r in h0_qbase.load_backlog(self.ctx)["tasks"]], [iid])
        self.assertEqual(h0_qbacklog.add(self.ctx, "S-02"), (iid, False))
        self.assertEqual(self.read(path), text)

    def test_missing_change_id_line_is_added_and_the_issue_kept(self):
        path = self.roadmap()
        iid, _ = h0_qbacklog.add(self.ctx, "S-03")
        self.assertEqual(iid, "lodz-zolc-sciagnij-zrodla")
        self.assertEqual(self.load(iid)["issue"], 3601)
        self.assertIn("id: S-03\nchange_id: lodz-zolc-sciagnij-zrodla\nissue: 3601\n", self.read(path))

    def test_existing_change_id_is_used(self):
        path = self.roadmap()
        h0_tlife.create(self.ctx, "ekran-tickera", "change", work="tally")
        self.assertEqual(h0_qbacklog.add(self.ctx, "S-01"), ("ekran-tickera", False))
        self.assertEqual(self.load("ekran-tickera")["roadmap"], "S-01")
        self.assertEqual(self.read(path), ROADMAP)
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "queue", "writes.log")))

    def test_change_id_without_a_task_creates_it_in_that_work_folder(self):
        self.roadmap()
        self.assertEqual(h0_qbacklog.add(self.ctx, "S-01"), ("ekran-tickera", True))
        self.assertEqual(self.load("ekran-tickera")["work"], "tally")

    def test_id_in_several_work_folders_is_refused_until_the_work_is_named(self):
        self.roadmap()
        other = self.roadmap("other", ROADMAP.replace("S-01", "S-09"))
        with self.assertRaisesRegex(h0_qbase.Refused, "work/other/S-02, work/tally/S-02"):
            h0_qbacklog.add(self.ctx, "S-02")
        iid, _ = h0_qbacklog.add(self.ctx, "work/other/S-02")
        self.assertEqual(self.load(iid)["work"], "other")
        self.assertIn("change_id: portfel-wplaty", self.read(other))

    def test_unknown_id_and_a_taken_slug_are_refused(self):
        path = self.roadmap()
        with self.assertRaisesRegex(h0_qbase.Refused, "no roadmap entry S-77"):
            h0_qbacklog.add(self.ctx, "S-77")
        h0_tlife.create(self.ctx, "portfel-wplaty-transakcje-z-kosztami", "change", work="tally")
        with self.assertRaisesRegex(h0_qbase.Refused, "taken by another task"):
            h0_qbacklog.add(self.ctx, "S-02")
        self.assertEqual(self.read(path), ROADMAP)

    def test_cli_prints_the_roadmap_write(self):
        self.roadmap()
        r = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "add", "S-02"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "roadmap: work/tally/roadmap.md S-02 change_id set to portfel-wplaty-transakcje-z-kosztami",
            "created and added portfel-wplaty-transakcje-z-kosztami"])

    def test_cli_resolve_creates_the_task_from_a_roadmap_id_without_queueing_it(self):
        self.roadmap()
        cli = lambda *a: subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "resolve", *a],
                                        capture_output=True, text=True, check=False)
        r = cli("S-02")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "roadmap: work/tally/roadmap.md S-02 change_id set to portfel-wplaty-transakcje-z-kosztami",
            "created portfel-wplaty-transakcje-z-kosztami",
            "portfel-wplaty-transakcje-z-kosztami"])
        it = self.load("portfel-wplaty-transakcje-z-kosztami")
        self.assertEqual((it["kind"], it["work"], it["roadmap"], it["stage"]), ("change", "tally", "S-02", "none"))
        self.assertEqual(h0_qbase.load_backlog(self.ctx)["tasks"], [])
        again = cli("S-02")
        self.assertEqual(again.stdout.splitlines(), ["portfel-wplaty-transakcje-z-kosztami"])
        self.assertEqual(cli("portfel-wplaty-transakcje-z-kosztami").stdout.splitlines(),
                         ["portfel-wplaty-transakcje-z-kosztami"])
        self.assertEqual(cli("no-such-task").returncode, 4)


class TestReport(QueueCase):
    def history(self, d, entries):
        with h0_tbase.editing(d) as it:
            for stage, outcome, run, start, end in entries:
                it["history"].append({"stage": stage, "mode": "auto", "run": run, "start": start, "end": end,
                                      "outcome": outcome, "notes": "plan missed the lock" if outcome == "rewound"
                                      else None, "h0": "x", "artifacts": {}})

    def write(self, d, name, text):
        path = os.path.join(d, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def metrics(self, rows):
        os.makedirs(os.path.join(self.ctx, "metrics"), exist_ok=True)
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def built(self):
        d = h0_tlife.create(self.ctx, "3472-two-updates", "change", title="Two content updates", issue=3472)
        self.history(d, [
            ("refine", "done", "r-refine", "2026-11-14T09:00:00", "2026-11-14T09:04:00"),
            ("plan", "done", "r-plan", "2026-11-14T09:04:00", "2026-11-14T09:14:00"),
            ("implement:p1", "failed", "r-impl-1", "2026-11-14T09:14:00", "2026-11-14T09:15:00"),
            ("implement:p1", "done", "r-impl-2", "2026-11-14T09:15:00", "2026-11-14T09:22:00"),
            ("self-check:r1", "done", "r-sc1", "2026-11-14T09:22:00", "2026-11-14T09:44:00"),
            ("plan", "rewound", None, "2026-11-14T09:45:00", "2026-11-14T09:45:00"),
        ])
        self.metrics([
            {"task": "3472-two-updates", "stage": "refine", "run": "r-refine", "minutes": 4.2, "tokens": 119000,
             "outcome": "done"},
            {"task": "3472-two-updates", "stage": "implement:p1", "run": "r-impl-1", "minutes": 0.8,
             "tokens": 42000, "outcome": "failed"},
            {"task": "3472-two-updates", "stage": "implement:p1", "run": "r-impl-2", "minutes": 6.5,
             "tokens": 131000, "outcome": "done"},
            {"task": "3472-two-updates", "stage": "self-check:r1", "run": "r-sc1", "minutes": 22.0,
             "tokens": 1764000, "outcome": "done"},
        ])
        self.write(d, "self-check/r1/report.md", SELF_CHECK_REPORT)
        self.write(d, "self-check/r1/test-audit.md", TEST_AUDIT)
        self.write(d, "questions.md", QUESTIONS)
        self.write(d, "decisions.jsonl", "".join(json.dumps(x) + "\n" for x in [
            {"stage": "refine", "recommended": "A", "chosen": "A", "at": "2026-11-14T09:01:00"},
            {"stage": "plan", "recommended": "B", "chosen": "B (user)", "at": "2026-11-14T09:05:00"},
            {"stage": "plan", "recommended": "A", "chosen": "C", "at": "2026-11-14T09:06:00"},
        ]))
        return d

    def test_one_task(self):
        self.built()
        text = h0_qreport.report_text(self.ctx, "3472")
        self.assertEqual(text.splitlines(), [
            "3472 Two content updates (change, at none, needs-triage)",
            "  machine time: 44 min, 2.1M usage tokens over 5 stage runs (1 without a token count)",
            "    refine: 4.2 min, 119k",
            "    plan: 10 min, ? tokens",
            "    implement:p1: 0.8 min, 42k, failed",
            "    implement:p1: 6.5 min, 131k",
            "    self-check:r1: 22 min, 1.8M",
            "  review found: 2 to patch, 1 for later, 0 for you to decide, 3 dismissed (1 self-check round)",
            "  questions: 3 asked, 2 stopped the run (1 still open)",
            "  your answers matched the recommendation: 2 of 3 (67%)",
            "  went back: 1",
            "    to plan: plan missed the lock",
            "  lost runs: 1 stage run failed (implement:p1), 1 retried",
            "  test weight (r1 audit): +62/-0 test lines for +24/-6 production (2.6x); added tests: 1 cut, 2 keep",
            "  your minutes after build: (not recorded; tell /h0-hub, e.g. `3472 took me 25 minutes`)",
        ])

    def test_note_is_recorded_and_reported(self):
        d = self.built()
        it, rec = h0_qactions.note(self.ctx, "3472", ["minutes=25", "bugs=1", "export", "button", "off"])
        self.assertEqual(it["id"], "3472-two-updates")
        self.assertEqual((rec["minutes"], rec["bugs"], rec["text"]), (25, 1, "export button off"))
        h0_qactions.note(self.ctx, "3472-two-updates", ["minutes=7.5"])
        with open(os.path.join(d, "notes.jsonl"), encoding="utf-8") as f:
            self.assertEqual(len(f.readlines()), 2)
        lines = h0_qreport.report_text(self.ctx, "3472").splitlines()
        self.assertEqual(lines[-3:], ["  your minutes after build: 32.5", "  bugs found later: 1",
                                      "    note: export button off"])
        with self.assertRaises(h0_qbase.Refused):
            h0_qactions.note(self.ctx, "3472", [])

    def test_since_leaves_out_the_users_older_notes(self):
        d = self.built()
        with open(os.path.join(d, "notes.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"at": "2026-11-01T09:00:00", "minutes": 120, "bugs": 3, "text": "old round"}) + "\n")
            f.write(json.dumps({"at": "2026-11-20T09:00:00", "minutes": 10, "bugs": 0, "text": "new round"}) + "\n")
        rep = h0_qreport.report_json(self.ctx, "3472", since="2026-11-10")[0]
        self.assertEqual((rep["user_minutes"], rep["bugs"]), (10, 0))
        self.assertIn("    note: new round", h0_qreport.report_text(self.ctx, "3472", since="2026-11-10"))
        self.assertNotIn("old round", h0_qreport.report_text(self.ctx, "3472", since="2026-11-10"))

    def test_totals_and_since(self):
        self.built()
        d = h0_tlife.create(self.ctx, "old-research", "research")
        self.history(d, [("research", "done", "r-old", "2026-11-01T09:00:00", "2026-11-01T09:30:00")])
        h0_tlife.create(self.ctx, "never-ran", "research")
        text = h0_qreport.report_text(self.ctx)
        self.assertNotIn("never-ran", text)
        self.assertIn("old-research (research, at none, needs-triage)\n  machine time: 30 min, ? tokens", text)
        tail = text.split("all 2 tasks\n")[1].splitlines()
        self.assertEqual(tail, [
            "  machine time: 74 min, 2.1M usage tokens over 6 stage runs",
            "  review found: 2 to patch, 1 for later, 0 for you to decide, 3 dismissed",
            "  questions: 3 asked, 2 stopped the run",
            "  your answers matched the recommendation: 2 of 3 (67%)",
            "  went back: 1; failed stage runs: 1, 1 retried",
            "  your minutes after build: (not recorded)",
        ])
        since = h0_qreport.report_text(self.ctx, since="2026-11-10")
        self.assertNotIn("old-research", since)
        self.assertNotIn("all 2 tasks", since)
        self.assertEqual(h0_qreport.report_text(self.ctx, since="2026-12-01"), "no stage ran since 2026-12-01")
        with self.assertRaises(h0_qbase.Refused):
            h0_qreport.report_text(self.ctx, since="yesterday")

    def test_task_by_roadmap_id_and_ambiguous_issue(self):
        d = h0_tlife.create(self.ctx, "portfel", "change", work="tally")
        h0_tlife.set_field(d, "roadmap", "S-02")
        self.assertIn("portfel (change", h0_qreport.report_text(self.ctx, "S-02"))
        h0_tlife.create(self.ctx, "a-3601", "change", issue=3601)
        h0_tlife.create(self.ctx, "b-3601", "change", issue=3601)
        with self.assertRaisesRegex(h0_qbase.Refused, "a-3601, b-3601"):
            h0_qreport.report_text(self.ctx, "3601")

    def test_cli_report_and_note(self):
        self.built()
        run = lambda *a: subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *a],
                                        capture_output=True, text=True, check=False)
        noted = run("note", "3472", "minutes=12", "text=review", "comments")
        self.assertEqual(noted.stdout.strip(), "noted for 3472-two-updates: 12 min; review comments")
        rep = run("report", "--task", "3472", "--since", "2026-11-14")
        self.assertEqual(rep.returncode, 0, rep.stderr)
        self.assertIn("  your minutes after build: 12\n", rep.stdout)
        self.assertEqual(run("note", "nope", "minutes=1").returncode, 4)


class TestStageBudget(QueueCase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.ctx, "metrics"))
        for i, tokens in enumerate((1_000_000, 1_500_000, 2_000_000, 2_500_000)):
            self.sample(f"other-{i}", tokens)
        self.d = self.task("spiral", kind="change", issue=4100, lane="full")
        it = h0_tbase.load(self.d)
        it.update(stage="refine", status="ready", target="handover")
        h0_tbase.write_atomic(self.d, it)

    def sample(self, task, tokens, stage="plan", outcome="done", start="2026-11-20T10:00:00"):
        with open(os.path.join(self.ctx, "metrics", "stage-runs.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"task": task, "kind": "change", "stage": stage, "tokens": tokens, "minutes": 30,
                                "outcome": outcome, "start": start}) + "\n")

    def budget(self, base="plan"):
        return h0_qcost.stage_budget(self.ctx, h0_qbase.load_config(self.ctx), h0_tbase.load(self.d), base)

    def pause(self):
        return h0_qcost.budget_pause(self.ctx, h0_qbase.load_config(self.ctx), self.d, h0_tbase.load(self.d), "plan", "r1")

    def test_a_stage_may_use_twice_what_the_whole_stage_usually_costs(self):
        self.sample("other-0", 1_000_000, stage="plan", outcome="failed")
        b = self.budget()
        self.assertEqual(({"tokens": 2_000_000, "samples": 4}, 4_000_000, 0), (b["usual"], b["budget"], b["spent"]))
        self.sample("spiral", 3_000_000)
        self.assertEqual(1_000_000, self.budget()["left"])
        self.assertIsNone(self.pause())
        self.assertEqual(1_000_000, h0_qcost.run_cap(self.ctx, h0_qbase.load_config(self.ctx), h0_tbase.load(self.d), "plan"))
        self.sample("spiral", 1_000_000, outcome="stopped")
        self.assertEqual("Q-1", self.pause())
        self.assertEqual("blocked:question", h0_tbase.load(self.d)["status"])
        with open(os.path.join(self.d, "questions.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("plan used 4.0M, 2.0× what it usually takes", text)
        self.assertIn("budget-stage: plan\nraise: 2000000", text)
        self.assertIsNone(self.pause())

    def test_allowing_more_raises_that_stage_only_and_stop_keeps_it_paused(self):
        self.sample("spiral", 4_000_000)
        self.pause()
        _, _, say = h0_qactions.answer(self.ctx, "spiral", ["B"])
        self.assertIn("unblocked", say[-1])
        self.assertEqual((6_000_000, 2_000_000), (self.budget()["budget"], self.budget()["left"]))
        self.assertEqual(0, self.budget("implement")["raised"])
        self.sample("spiral", 2_000_000)
        self.assertEqual("Q-2", self.pause())
        _, _, say = h0_qactions.answer(self.ctx, "spiral", ["ok"])
        self.assertIn("stays paused", say[-1])

    def test_runs_before_the_task_went_back_to_the_stage_do_not_count(self):
        self.sample("spiral", 4_000_000)
        it = h0_tbase.load(self.d)
        it.update(stage="plan-check")
        h0_tbase.write_atomic(self.d, it)
        h0_tlife.rewind(self.d, "plan", "redo the plan")
        self.sample("spiral", 500_000, start="2099-01-01T00:00:00")
        self.assertEqual(500_000, self.budget()["spent"])

    def test_a_small_stage_gets_at_least_its_usual_plus_the_minimum_extra(self):
        for i in range(3):
            self.sample(f"other-{i}", 100_000, stage="handover")
        self.assertEqual(600_000, self.budget("handover")["budget"])

    def test_an_unmeasured_stage_has_no_budget_and_runs_under_its_config_cap(self):
        self.sample("spiral", 9_000_000, stage="proof")
        self.assertIsNone(self.budget("proof")["budget"])
        self.assertIsNone(h0_qcost.budget_pause(self.ctx, h0_qbase.load_config(self.ctx), self.d, h0_tbase.load(self.d), "proof"))
        self.assertEqual(2_500_000, h0_qcost.run_cap(self.ctx, h0_qbase.load_config(self.ctx), h0_tbase.load(self.d), "proof"))

    def test_a_run_stopped_at_its_cap_waits_with_the_question(self):
        self.config({})
        self.plan({"spiral": ["capped:4000000"]})
        self.sample("spiral", 3_000_000)
        it = h0_tbase.load(self.d)
        it.update(stage="refine", target="plan")
        h0_tbase.write_atomic(self.d, it)
        h0_qbacklog.add(self.ctx, "spiral")
        self.run_queue()
        it = h0_tbase.load(self.d)
        self.assertEqual(("blocked:question", "stopped"), (it["status"], it["history"][-1]["outcome"]))
        self.assertIn("cap 1000000", self.night_file("queue.log"))
        self.assertIn(h0_qcost.BUDGET_Q, h0_tbase.read(self.d, "questions.md"))


class TestAnswer(QueueCase):
    def setUp(self):
        super().setUp()
        self.d = self.task("3646-lock", kind="change", issue=3646)
        with open(os.path.join(self.d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(PROVISIONAL)

    def questions(self):
        with open(os.path.join(self.d, "questions.md"), encoding="utf-8") as f:
            return f.read()

    def test_ok_keeps_a_provisional_answer(self):
        _, qid, say = h0_qactions.answer(self.ctx, "3646", ["ok"], today="2026-11-15")
        self.assertEqual((qid, say), ("Q-7", ["3646 Q-7: A", "kept as built"]))
        self.assertIn("Answer: A (user, 2026-11-15)\n", self.questions())
        self.assertIn("Answer: A (decider)", self.questions())
        self.assertEqual(h0_tbase.pending_redo(self.load("3646-lock")), [])
        with open(os.path.join(self.d, "decisions.jsonl"), encoding="utf-8") as f:
            row = json.loads(f.readline())
        self.assertEqual((row["stage"], row["recommended"], row["chosen"]), ("self-check:r1", "A", "A"))
        with self.assertRaisesRegex(h0_qbase.Refused, "open: none"):
            h0_qactions.answer(self.ctx, "3646", ["B"])

    def test_a_question_the_runner_writes_while_the_user_answers_is_kept(self):
        field, writer = h0_qactions.q_field, []

        def write_midway(body, name):
            if name == "escalation" and not writer:
                writer.append(threading.Thread(target=h0_qquestions.write_question, args=(self.d, BLOCKING, "Q-8")))
                writer[0].start()
                writer[0].join(1)
            return field(body, name)
        with mock.patch.object(h0_qactions, "q_field", write_midway):
            h0_qactions.answer(self.ctx, "3646", ["ok"], today="2026-11-15")
        writer[0].join()
        self.assertIn("Answer: A (user, 2026-11-15)\n", self.questions())
        self.assertEqual([q[0] for q in h0_qquestions.open_questions(self.d)], ["Q-8"])

    def test_a_provisional_answer_the_run_wrote_still_waits_for_the_user(self):
        with open(os.path.join(self.d, "questions.md"), encoding="utf-8") as f:
            text = f.read()
        with open(os.path.join(self.d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(text.replace("Answer:\n", "Answer: A (provisional, auto)\n"))
        self.assertEqual([q[0] for q in h0_qquestions.open_questions(self.d)], ["Q-7"])
        _, qid, say = h0_qactions.answer(self.ctx, "3646", ["ok"], today="2026-11-15")
        self.assertEqual((qid, say), ("Q-7", ["3646 Q-7: A", "kept as built"]))
        self.assertIn("Answer: A (user, 2026-11-15)\n", self.questions())
        self.assertNotIn("provisional, auto", self.questions())
        self.assertEqual(h0_qquestions.open_questions(self.d), [])

    def test_another_letter_queues_a_redo_of_the_provisional_commit(self):
        _, _, say = h0_qactions.answer(self.ctx, "3646", ["B", "keep", "it", "simple"], today="2026-11-15")
        self.assertIn("the next run reverts abc1234 and applies B first", say)
        self.assertIn("Answer: B (user, 2026-11-15) keep it simple; redo: the next run reverts abc1234", self.questions())
        redo = h0_tbase.pending_redo(self.load("3646-lock"))
        self.assertEqual([(r["question"], r["choice"], r["commit"]) for r in redo], [("Q-7", "B", "abc1234")])
        self.assertIn("3646 Q-7: you chose B; the next run reverts `abc1234` and applies it first",
                      h0_qsummary.summary_text(self.ctx, "2026-11-14"))

    def test_several_open_questions_need_the_id_and_the_last_blocking_answer_unblocks(self):
        with open(os.path.join(self.d, "questions.md"), "a", encoding="utf-8") as f:
            f.write("\n" + BLOCKING)
        h0_tlife.block(self.d, "question", "questions.md#Q-8")
        with self.assertRaisesRegex(h0_qbase.Refused, "name the question \\(open: Q-7, Q-8\\)"):
            h0_qactions.answer(self.ctx, "3646", ["ok"])
        self.assertIn("`3646 Q-7 ok` keeps it", h0_qsummary.summary_text(self.ctx, "2026-11-14"))
        _, _, say = h0_qactions.answer(self.ctx, "3646", ["Q-8", "use", "a", "field"], today="2026-11-15")
        self.assertIn("unblocked", say[-1])
        self.assertIn("Answer: other: use a field (user, 2026-11-15)", self.questions())
        self.assertEqual(self.load("3646-lock")["status"], "ready")

    def test_words_starting_with_a_one_letter_word_are_not_an_option_the_question_lacks(self):
        for words in (["I", "agree", "with", "the", "lock"], ["w", "porządku"]):
            _, _, say = h0_qactions.answer(self.ctx, "3646", words, today="2026-11-15")
            self.assertEqual("3646 Q-7: other", say[0])
            self.assertIn(f"Answer: other: {' '.join(words)} (user, 2026-11-15)", self.questions())
            redo = h0_tbase.pending_redo(self.load("3646-lock"))
            self.assertEqual([f"other: {' '.join(words)}"], [r["choice"] for r in redo])
            with open(os.path.join(self.d, "questions.md"), "w", encoding="utf-8") as f:
                f.write(PROVISIONAL)
            it = self.load("3646-lock")
            it.pop("redo", None)
            h0_tbase.write_atomic(self.d, it)

    def test_a_letter_counts_as_the_choice_when_the_question_lists_no_options(self):
        with open(os.path.join(self.d, "questions.md"), "w", encoding="utf-8") as f:
            f.write(PROVISIONAL.replace("- **A** (recommended): a per-stock lock → never oversold\n", "")
                    .replace("- **B**: no lock, a known limit → oversell possible with two devices\n", ""))
        _, _, say = h0_qactions.answer(self.ctx, "3646", ["B"], today="2026-11-15")
        self.assertEqual("3646 Q-7: B", say[0])

    def test_queue_picks_the_redo_round_of_a_task_at_its_target(self):
        it = self.load("3646-lock")
        it.update(stage="handover", status="waiting:user", lane="full")
        it["history"] = [{"stage": "self-check:r1", "outcome": "done", "run": None}]
        h0_tbase.write_atomic(self.d, it)
        cfg = h0_qbase.load_config(self.ctx)
        self.assertIsNone(h0_qbase.next_stage(self.d, self.load("3646-lock"), cfg))
        h0_qactions.answer(self.ctx, "3646", ["B"])
        self.assertEqual(h0_qbase.next_stage(self.d, self.load("3646-lock"), cfg), "self-check:r2")

    def test_queue_runs_the_round_a_rewind_asked_for_not_the_proof(self):
        it = self.load("3646-lock")
        it.update(stage="self-check:r1", status="ready", lane="full", target="handover")
        it["history"] = [{"stage": s, "outcome": "done", "run": None}
                         for s in ("self-check:r1", "proof", "pr-draft", "handover")]
        it["history"].append({"stage": "self-check:r2", "outcome": "rewound", "run": None})
        h0_tbase.write_atomic(self.d, it)
        self.assertEqual("self-check:r2", h0_qbase.next_stage(self.d, self.load("3646-lock"), h0_qbase.load_config(self.ctx)))

    def test_cli_answer(self):
        out = subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, "answer", "3646", "q7", "ok"],
                             capture_output=True, text=True, check=False)
        self.assertEqual(out.stdout.strip(), "3646 Q-7: A; kept as built")


class TestBugSignalRefine(unittest.TestCase):
    def test_refine_of_a_bug_signal_is_heavy_others_light(self):
        self.assertEqual(h0_qbase.stage_class({"kind": "change", "source": "sentry:X-1"}, "refine"), "heavy")
        self.assertEqual(h0_qbase.stage_class({"kind": "change"}, "refine"), "light")


if __name__ == "__main__":
    unittest.main()
