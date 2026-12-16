import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_qbacklog
import h0_roadmap as hr
import h0_tbase
import h0_tlife

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CLI = os.path.join(SCRIPTS, "h0-queue.py")
PLAN3 = "# Plan\n\n## Progress\n\n### Phase 1\n- [x] a\n\n### Phase 2\n- [ ] b\n\n### Phase 3\n- [ ] c\n"
T_ROADMAP = """# Roadmap: scanner

### T-01: price feed

```yaml
id: T-01
kind: foundation
change_id: price-feed
status: done
```

### T-02: scanner screen

```yaml
id: T-02
change_id: scanner
deps: [T-01]
stack_parent: T-01
status: todo
```
"""
TASK_MD = "# Skaner\n\nAC-1 the scanner lists cheap companies\n\n## Approach constraints\n\nnone\n\n## Sources\n\n- none\n"
IDEAS = """# Roadmap: sharing

### T-01: Share recipes

```yaml
id: T-01
kind: idea
outcome: cooks share recipes
deps: []
status: todo
```

### T-02: Make a recipe public

```yaml
id: T-02
parent: T-01
change_id: t02-public
deps: []
status: todo
```

### T-03: Approval

```yaml
id: T-03
kind: idea
parent: T-01
deps: [T-02]
status: todo
```

### T-04: Approve a recipe

```yaml
id: T-04
parent: T-03
change_id: t04-approve
deps: []
status: todo
```

### T-05: Browse

```yaml
id: T-05
change_id: t05-browse
deps: []
status: archived
```
"""


class RoadmapCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "work"))

    def tearDown(self):
        self.tmp.cleanup()

    def roadmap(self, work, fixture):
        d = os.path.join(self.ctx, "work", work)
        os.makedirs(d, exist_ok=True)
        shutil.copy(os.path.join(FIXTURES, fixture), os.path.join(d, "roadmap.md"))
        return os.path.join(d, "roadmap.md")

    def single(self, work, title, status):
        d = os.path.join(self.ctx, "work", work)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "feature.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nid: {work}\nstatus: {status}\n---\n\n# {title}\n")

    def task(self, task_id, work, stage="none", status="needs-triage", **extra):
        d = h0_tlife.create(self.ctx, task_id, "change", work=work)
        with h0_tbase.editing(d) as it:
            it.update({"stage": stage, "status": status, **extra})
        return d

    def feedback(self, change, stage, status):
        d = h0_tlife.create(self.ctx, None, "feedback", change=change)
        with h0_tbase.editing(d) as it:
            it.update({"stage": stage, "status": status})
        return d

    def entries(self, work):
        v = hr.view(self.ctx, work)
        return {r["id"]: r for r in v["works"][0]["entries"]}, v

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, "--ctx", self.ctx, *args], capture_output=True, text=True, check=False)


class Parsing(RoadmapCase):
    def test_recipes_shape(self):
        rm = hr.read_roadmap(os.path.join(FIXTURES, "roadmap-recipes.md"))
        self.assertEqual(rm["title"], "recipe sharing")
        self.assertEqual([e["id"] for e in rm["entries"]], ["S-09", "S-11a", "S-11b", "S-04", "S-10", "S-12", "S-23"])
        by = {e["id"]: e for e in rm["entries"]}
        self.assertEqual(by["S-11a"]["title"], "Admin Recipes page and rejecting a public recipe")
        self.assertEqual(by["S-10"]["deps"], ["S-11a", "S-04"])
        self.assertEqual(by["S-09"]["deps"], [])
        self.assertEqual(by["S-23"]["fields"]["status"], "in-progress")
        self.assertEqual(by["S-23"]["fields"]["change_id"], "3666-ask-to-unhide")
        self.assertEqual(by["S-09"]["fields"]["stack_parent"], "")

    def test_tally_shape(self):
        rm = hr.read_roadmap(os.path.join(FIXTURES, "roadmap-tally.md"))
        self.assertEqual(rm["title"], "tally")
        self.assertEqual(len(rm["entries"]), 11)
        by = {e["id"]: e for e in rm["entries"]}
        self.assertTrue(by["F-01"]["title"].startswith("decyzja: darmowe źródła"))
        self.assertEqual(by["S-02"]["fields"]["change_id"], "")
        self.assertEqual(by["S-05"]["deps"], ["S-01", "S-03"])
        self.assertEqual(by["S-09"]["fields"]["change_id"], "skaner-wskaznikow")
        self.assertEqual(by["S-01"]["fields"]["issue"], "")

    def test_heading_without_the_id_falls_back_to_the_outcome(self):
        path = os.path.join(self.tmp.name, "roadmap.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Roadmap: x\n\n## Tasks\n\n```yaml\nid: S-1\noutcome: the outcome\nstatus: todo\n```\n")
        self.assertEqual(hr.read_roadmap(path)["entries"][0]["title"], "the outcome")


class TIds(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.ctx, "work", "sc", "roadmap.md")
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(T_ROADMAP)

    def test_kind_and_deps_are_read(self):
        e1, e2 = hr.read_roadmap(self.path)["entries"]
        self.assertEqual((e1["kind"], e2["kind"]), ("foundation", None))
        self.assertEqual((e2["deps"], e2["fields"]["stack_parent"]), (["T-01"], "T-01"))
        self.assertIs(hr.find([e1, e2], "T-01"), e1)
        self.assertIsNone(hr.find([e1, e2], "S-01"))

    def test_a_task_finds_its_entry_by_change_id(self):
        self.task("scanner", "sc", stage="refine", status="ready")
        rows, _ = self.entries("sc")
        self.assertEqual((rows["T-02"]["task"], rows["T-02"]["waits_for"]), ("scanner", []))

    def test_next_id_follows_the_highest(self):
        self.assertEqual(hr.next_id(self.path), "T-03")
        self.assertEqual(hr.next_id(os.path.join(self.ctx, "work", "none", "roadmap.md")), "T-01")
        r = self.cli("roadmap", "sc", "--next-id")
        self.assertEqual((r.returncode, r.stdout), (0, "T-03\n"))

    def test_text_marks_foundation(self):
        lines = hr.text(hr.view(self.ctx, "sc")).splitlines()
        self.assertTrue(lines[1].startswith("  T-01  (foundation) price feed"), lines[1])
        self.assertNotIn("foundation", lines[2])


class States(RoadmapCase):
    def test_roadmap_status_without_a_task(self):
        self.roadmap("sr", "roadmap-recipes.md")
        rows, v = self.entries("sr")
        self.assertEqual(rows["S-09"]["state"], "done")
        self.assertEqual(rows["S-09"]["source"], "roadmap")
        self.assertEqual(rows["S-23"]["state"], "in progress")
        self.assertEqual(v["works"][0]["summary"], "7 tasks: 6 done, 1 in progress")

    def test_states_from_the_task(self):
        self.roadmap("sk", "roadmap-tally.md")
        cases = [
            ({"stage": "none", "status": "needs-triage"}, "not started", "todo"),
            ({"stage": "none", "status": "running", "lock": {"stage": "refine", "run": "r", "pid": None}},
             "refining now", "progress"),
            ({"stage": "plan-check", "status": "ready"}, "planned", "progress"),
            ({"stage": "implement:p2", "status": "ready"}, "building (implement p2 of 3)", "progress"),
            ({"stage": "implement:p2", "status": "running", "lock": {"stage": "implement:p3", "run": "r", "pid": None}},
             "building (implement p3 of 3) now", "progress"),
            ({"stage": "self-check:r1", "status": "ready"}, "self-check r1", "progress"),
            ({"stage": "handover", "status": "waiting:user"}, "handover ready", "yours"),
            ({"stage": "plan", "status": "waiting:user"}, "planned, your turn", "yours"),
            ({"stage": "in-review", "status": "waiting:maintainer", "pr": 3696}, "PR #3696 in review", "review"),
            ({"stage": "pr-posted", "status": "waiting:maintainer", "pr": 7}, "PR #7 posted", "review"),
            ({"stage": "plan", "status": "blocked:question",
              "block": {"since": "x", "question": "questions.md#Q-2", "partial": None}},
             "blocked: open question Q-2", "blocked"),
            ({"stage": "implement:p1", "status": "blocked:failed", "block": {"since": "x"}},
             "blocked: failed twice", "blocked"),
            ({"stage": "merged", "status": "done", "pr": 9}, "merged", "done"),
        ]
        d = self.task("skaner-wskaznikow", "sk")
        with open(os.path.join(d, "plan.md"), "w", encoding="utf-8") as f:
            f.write(PLAN3)
        for fields, words, cat in cases:
            with self.subTest(words=words):
                with h0_tbase.editing(d) as it:
                    it.update({"lock": None, "block": None, "pr": None, **fields})
                rows, _ = self.entries("sk")
                self.assertEqual((rows["S-09"]["state"], rows["S-09"]["category"]), (words, cat))
                self.assertEqual(rows["S-09"]["source"], "task")

    def test_task_found_by_its_roadmap_id(self):
        self.roadmap("sk", "roadmap-tally.md")
        d = self.task("portfel-wplaty", "sk", stage="refine", status="ready")
        h0_tlife.set_field(d, "roadmap", "S-02")
        rows, _ = self.entries("sk")
        self.assertEqual((rows["S-02"]["task"], rows["S-02"]["state"]), ("portfel-wplaty", "refined"))

    def test_task_of_another_work_folder_is_not_matched(self):
        self.roadmap("sk", "roadmap-tally.md")
        self.task("skaner-wskaznikow", "other", stage="refine", status="ready")
        rows, _ = self.entries("sk")
        self.assertEqual(rows["S-09"]["source"], "roadmap")

    def test_open_feedback_waiting_for_the_user_is_shown(self):
        self.roadmap("sr", "roadmap-recipes.md")
        self.task("3666-ask-to-unhide", "sr", stage="in-review", status="waiting:maintainer", pr=3696)
        self.feedback("3666-ask-to-unhide", "replies", "waiting:user")
        rows, _ = self.entries("sr")
        self.assertEqual(rows["S-23"]["state"], "PR #3696 in review, replies drafted, your turn")
        self.assertEqual(rows["S-23"]["category"], "review")

    def test_dropped_and_unknown_roadmap_statuses(self):
        path = self.roadmap("sk", "roadmap-tally.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        text = text.replace("id: S-07\nchange_id: \nissue:\noutcome: wielkość zakupu z kosztów i sugerowana wpłata\n"
                            "deps: [S-02]\nstack_parent: \nstatus: todo",
                            "id: S-07\nchange_id: \nissue:\noutcome: wielkość zakupu z kosztów i sugerowana wpłata\n"
                            "deps: [S-02]\nstack_parent: \nstatus: dropped")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        rows, _ = self.entries("sk")
        self.assertEqual((rows["S-07"]["state"], rows["S-07"]["category"]), ("dropped", "dropped"))
        self.assertEqual(rows["S-07"]["waits_for"], [])


class Deps(RoadmapCase):
    def test_waits_for_unfinished_deps_and_summary(self):
        self.roadmap("sk", "roadmap-tally.md")
        rows, v = self.entries("sk")
        self.assertEqual(rows["S-04"]["waits_for"], ["S-03"])
        self.assertEqual(rows["S-05"]["waits_for"], ["S-03"])
        self.assertEqual(rows["S-02"]["waits_for"], [])
        self.assertEqual(v["works"][0]["summary"], "11 tasks: 3 done, 8 not started (4 can start, 4 wait for deps)")

    def test_a_merged_dep_frees_the_entry(self):
        self.roadmap("sk", "roadmap-tally.md")
        d = self.task("analiza", "sk", stage="in-review", status="waiting:maintainer", pr=3)
        h0_tlife.set_field(d, "roadmap", "S-03")
        rows, _ = self.entries("sk")
        self.assertEqual(rows["S-04"]["waits_for"], ["S-03"])
        with h0_tbase.editing(d) as it:
            it.update({"stage": "merged", "status": "done"})
        rows, v = self.entries("sk")
        self.assertEqual(rows["S-04"]["waits_for"], [])
        self.assertEqual(v["works"][0]["summary"], "11 tasks: 4 done, 7 not started (5 can start, 2 wait for deps)")

    def test_work_built_before_its_dependency_merged_is_named(self):
        self.roadmap("sk", "roadmap-tally.md")
        dep = self.task("analiza", "sk", stage="plan", status="ready", roadmap="S-03")
        d = self.task("obserwacja", "sk", stage="plan", status="ready", roadmap="S-04")
        rows, _ = self.entries("sk")
        self.assertEqual(rows["S-04"]["ahead"], [])
        with h0_tbase.editing(d) as it:
            it.update({"status": "running", "lock": {"stage": "implement:p1", "since": "2026-11-15T10:00:00"}})
        rows, v = self.entries("sk")
        self.assertEqual(rows["S-04"]["ahead"], ["S-03"])
        self.assertIn("built before S-03 merged: update it once that merges", hr.text(v))
        with h0_tbase.editing(d) as it:
            it.update({"parent": "analiza"})
        self.assertEqual(self.entries("sk")[0]["S-04"]["ahead"], [])
        with h0_tbase.editing(d) as it:
            it.pop("parent")
        with h0_tbase.editing(dep) as it:
            it.update({"stage": "merged", "status": "done"})
        self.assertEqual(self.entries("sk")[0]["S-04"]["ahead"], [])

    def test_blocked_task_counts_as_blocked(self):
        self.roadmap("sk", "roadmap-tally.md")
        self.task("skaner-wskaznikow", "sk", stage="refine", status="blocked:question",
                  block={"since": "x", "question": "questions.md#Q-1", "partial": None})
        rows, v = self.entries("sk")
        self.assertEqual(rows["S-09"]["state"], "blocked: open question Q-1")
        self.assertIn("1 blocked", v["works"][0]["summary"])


class Output(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.roadmap("recipe-sharing", "roadmap-recipes.md")
        self.roadmap("tally", "roadmap-tally.md")
        self.task("3666-ask-to-unhide", "recipe-sharing", stage="in-review", status="waiting:maintainer",
                  pr=3696)
        self.single("3472-two-updates", "Only one job per user", "in-progress")
        self.task("3472-two-updates", "3472-two-updates", stage="handover", status="waiting:user")
        self.single("3249-print", "Print a recipe", "done")

    def test_text_default(self):
        r = self.cli("roadmap")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertIn("Tally: 11 tasks: 3 done, 8 not started (4 can start, 4 wait for deps)", lines)
        self.assertIn("Recipe sharing (recipe-sharing): 7 tasks: 6 done, 1 in review", lines)
        s23 = next(ln for ln in lines if ln.strip().startswith("S-23"))
        self.assertIn("Way back for a hidden recipe", s23)
        self.assertIn("PR #3696 in review", s23)
        s04 = next(ln for ln in lines if ln.strip().startswith("S-04") and "codzienna" in ln)
        self.assertIn("waits for S-03", s04)
        self.assertEqual(lines[-1], "2 single tickets: 1 done, 1 ready for you")
        self.assertNotIn("3249-print", r.stdout)

    def test_all_lists_single_tickets(self):
        out = self.cli("roadmap", "--all").stdout
        line = next(ln for ln in out.splitlines() if "3472-two-updates" in ln)
        self.assertIn("Only one job per user", line)
        self.assertIn("handover ready", line)
        self.assertIn("Print a recipe", out)

    def test_one_work_folder_by_part_of_its_title(self):
        out = self.cli("roadmap", "sharing").stdout
        self.assertIn("Recipe sharing", out)
        self.assertNotIn("Tally", out)
        self.assertNotIn("single", out)

    def test_ambiguous_or_unknown_work(self):
        self.single("3250-print-other", "x", "done")
        r = self.cli("roadmap", "print")
        self.assertEqual(r.returncode, 1)
        self.assertIn("several work folders", r.stderr)
        r = self.cli("roadmap", "nothing-like-it")
        self.assertIn("no work folder matches", r.stderr)

    def test_a_unique_feature_wins_over_single_tickets(self):
        self.single("3320-recipe-photos", "A recipe keeps its photos", "in-progress")
        self.assertEqual(hr.resolve_work(self.ctx, "recipe"), "recipe-sharing")

    def test_json(self):
        r = self.cli("roadmap", "--json")
        v = json.loads(r.stdout)
        works = {w["work"]: w for w in v["works"]}
        s23 = next(e for e in works["recipe-sharing"]["entries"] if e["id"] == "S-23")
        self.assertEqual((s23["task"], s23["stage"], s23["pr"], s23["category"]),
                         ("3666-ask-to-unhide", "in-review", 3696, "review"))
        self.assertEqual(works["tally"]["counts"], {"done": 3, "todo": 8})
        self.assertEqual({r["id"] for r in v["single"]}, {"3472-two-updates", "3249-print"})


class Sync(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.path = self.roadmap("sk", "roadmap-tally.md")
        with open(self.path, encoding="utf-8") as f:
            self.original = f.read()
        self.d = self.task("skaner-wskaznikow", "sk")
        with open(os.path.join(self.d, "task.md"), "w", encoding="utf-8") as f:
            f.write(TASK_MD)
        os.makedirs(os.path.join(self.d, "checks", "acceptance"))
        with open(os.path.join(self.d, "checks", "acceptance", "index.md"), "w", encoding="utf-8") as f:
            f.write("- AC-1 → manual: read by eye\n")
        h0_tlife.set_field(self.d, "lane", "lean")

    def text(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def status(self, rid="S-09"):
        return next(e for e in hr.read_roadmap(self.path)["entries"] if e["id"] == rid)["fields"].get("status", "")

    def changed_lines(self):
        old, new = self.original.splitlines(), self.text().splitlines()
        return [ln for ln in new if ln not in old], [ln for ln in old if ln not in new]

    def log(self):
        path = os.path.join(self.ctx, "queue", "writes.log")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()

    def run_stage(self, stage, outcome, **extra):
        task = h0_tlife.start(self.ctx, self.d, stage)
        with open(os.path.join(self.d, "runs", task["lock"]["run"], "result.json"), "w", encoding="utf-8") as f:
            json.dump({"outcome": outcome, **extra}, f)
        return h0_tlife.end(self.ctx, self.d, stage)[0]

    def test_stage_done_sets_in_progress(self):
        self.run_stage("refine", "done")
        self.assertEqual(self.status(), "in-progress")
        added, _ = self.changed_lines()
        self.assertEqual(added, ["status: in-progress"])
        self.assertEqual(self.text().count("status: todo"), self.original.count("status: todo") - 1)
        self.assertEqual(len(self.text().splitlines()), len(self.original.splitlines()))
        self.assertEqual(len(self.log()), 1)
        self.assertIn("work/sk/roadmap.md S-09 status todo → in-progress", self.log()[0])

    def test_block_unblock_and_rewind(self):
        self.run_stage("refine", "blocked", question="questions.md#Q-1")
        self.assertEqual(self.status(), "blocked")
        h0_tlife.unblock(self.d)
        self.assertEqual(self.status(), "todo")
        self.run_stage("refine", "done")
        h0_tlife.block(self.d, "design")
        self.assertEqual(self.status(), "blocked")
        h0_tlife.unblock(self.d)
        self.assertEqual(self.status(), "in-progress")
        h0_tlife.rewind(self.d, "refine", "redo")
        self.assertEqual(self.status(), "todo")

    def test_merged_writes_done_and_one_changes_line(self):
        self.run_stage("refine", "done")
        h0_tlife.gh_stage(self.d, "in-review", pr=12)
        self.assertEqual(self.status(), "in-progress")
        h0_tlife.gh_stage(self.d, "merged")
        self.assertEqual(self.status(), "done")
        added, _ = self.changed_lines()
        line = [ln for ln in added if ln.startswith("- ")]
        self.assertEqual(len(line), 1)
        self.assertRegex(line[0], r"^- \d{4}-\d{2}-\d{2}: S-09 done: skaner-wskaznikow merged \(PR #12\)")
        self.assertEqual(self.text().index(line[0]) > self.text().index("## Changes"), True)
        self.assertTrue(self.text().endswith(line[0] + "\n"))
        writes = len(self.log())
        h0_tlife.gh_stage(self.d, "merged")
        self.assertEqual(self.text().count(line[0]), 1)
        self.assertEqual(len(self.log()), writes)
        self.assertEqual(hr.fix(self.ctx), [])

    def test_changes_section_added_when_missing(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(self.original.split("## Changes")[0])
        h0_tlife.gh_stage(self.d, "merged", pr=3)
        text = self.text()
        self.assertIn("\n\n## Changes\n\n- ", text)
        self.assertEqual(self.status(), "done")

    def test_changes_line_before_a_following_section(self):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("\n## Notes\n\nkeep me\n")
        h0_tlife.gh_stage(self.d, "merged", pr=3)
        text = self.text()
        changes = text[text.index("## Changes"):text.index("## Notes")]
        self.assertIn("S-09 done:", changes)
        self.assertTrue(text.endswith("## Notes\n\nkeep me\n"))

    def test_status_missing_from_the_yaml_is_added(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(self.original.replace("deps: [S-01]\nstack_parent: \nstatus: todo\nest_days: 2\nowner: me\n```\n\n"
                                          "Strona", "deps: [S-01]\nstack_parent: \nest_days: 2\nowner: me\n```\n\nStrona"))
        self.assertEqual(self.status(), "")
        self.run_stage("refine", "done")
        self.assertEqual(self.status(), "in-progress")

    def test_dropped_and_done_are_left(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(self.original.replace("skaner-wskaznikow\nissue:\noutcome: skaner wskaźników: tanie spółki z GPW "
                                          "według wskaźników z S-01\ndeps: [S-01]\nstack_parent: \nstatus: todo",
                                          "skaner-wskaznikow\nissue:\noutcome: skaner wskaźników: tanie spółki z GPW "
                                          "według wskaźników z S-01\ndeps: [S-01]\nstack_parent: \nstatus: dropped"))
        self.run_stage("refine", "done")
        self.assertEqual(self.status(), "dropped")
        self.assertEqual(hr.fix(self.ctx), ["sk S-09: left dropped, the user's call (task skaner-wskaznikow: refined)"])
        text = self.text().replace("status: dropped", "status: done")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)
        h0_tlife.block(self.d, "question")
        self.assertEqual(self.status(), "done")
        self.assertIn("left done although task skaner-wskaznikow is blocked: open question", hr.fix(self.ctx)[0])
        self.assertEqual(self.log(), [])

    def test_feedback_and_tasks_outside_a_roadmap_do_not_write(self):
        h0_tlife.gh_stage(self.d, "in-review", pr=5)
        before = self.text()
        fb = h0_tlife.create(self.ctx, None, "feedback", change="skaner-wskaznikow")
        h0_tlife.block(fb, "question")
        other = self.task("loose", "loose")
        h0_tlife.block(other, "question")
        self.assertEqual(self.text(), before)

    def test_gh_needs_a_pr_and_a_change_task(self):
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.gh_stage(self.d, "merged")
        fb = h0_tlife.create(self.ctx, None, "feedback", change="skaner-wskaznikow")
        with self.assertRaises(h0_tbase.Refused):
            h0_tlife.gh_stage(fb, "merged", pr=3)
        r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "h0-task.py"), "--ctx", self.ctx, "gh",
                            "skaner-wskaznikow", "merged", "--pr", "#8"], capture_output=True, text=True, check=False)
        self.assertEqual(r.stdout.strip(), "skaner-wskaznikow: stage merged, status done")
        self.assertEqual(self.status(), "done")

    @unittest.skipIf(os.geteuid() == 0, "root writes anywhere")
    def test_a_failed_sync_does_not_stop_the_transition(self):
        os.chmod(os.path.dirname(self.path), 0o555)
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                task = h0_tlife.block(self.d, "question")
        finally:
            os.chmod(os.path.dirname(self.path), 0o755)
        self.assertIn("roadmap not synced", err.getvalue())
        self.assertEqual(task["status"], "blocked:question")
        self.assertEqual(h0_tbase.load(self.d)["status"], "blocked:question")
        self.assertEqual(self.status(), "todo")


class Fix(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.path = self.roadmap("sr", "roadmap-recipes.md")
        self.roadmap("sk", "roadmap-tally.md")
        for cid, stage, status in (("3250-make-recipe-public", "merged", "done"),
                                   ("3666-ask-to-unhide", "merged", "done"),
                                   ("3324-hide-recipe", "in-review", "waiting:maintainer")):
            self.task(cid, "sr", stage=stage, status=status, pr=1)
        self.task("skaner-wskaznikow", "sk", stage="plan", status="ready")
        with open(self.path, encoding="utf-8") as f:
            self.original = f.read()

    def test_dry_run_prints_and_writes_nothing(self):
        r = self.cli("roadmap", "--fix")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), [
            "sk S-09: todo → in-progress (task skaner-wskaznikow: planned)",
            ("sr S-12: left done although task 3324-hide-recipe is PR #1 in review; if it merged: "
            "h0-task.py gh 3324-hide-recipe merged"),
            "sr S-23: in-progress → done (task 3666-ask-to-unhide: merged)",
            "dry run, nothing written: add --apply to write these"])
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), self.original)
        self.assertFalse(os.path.exists(os.path.join(self.ctx, "queue", "writes.log")))

    def test_apply_then_nothing_left(self):
        r = self.cli("roadmap", "sr", "--fix", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sr S-23: in-progress → done", r.stdout)
        self.assertNotIn("sk S-09", r.stdout)
        rows, _ = self.entries("sr")
        self.assertEqual(rows["S-23"]["roadmap_status"], "done")
        with open(self.path, encoding="utf-8") as f:
            self.assertIn("S-23 done: 3666-ask-to-unhide merged (PR #1)", f.read())
        with open(os.path.join(self.ctx, "queue", "writes.log"), encoding="utf-8") as f:
            self.assertIn("S-23 status in-progress → done", f.read())
        again = self.cli("roadmap", "sr", "--fix", "--apply").stdout
        self.assertNotIn("→", again)

    def test_apply_needs_fix(self):
        self.assertEqual(self.cli("roadmap", "--apply").returncode, 2)

    def test_view_points_at_fix(self):
        out = self.cli("roadmap", "sr").stdout
        self.assertIn("roadmap.md differs from the tasks on S-12, S-23: `roadmap --fix` shows the change", out)
        s23 = next(ln for ln in out.splitlines() if ln.strip().startswith("S-23"))
        self.assertIn("merged", s23)
        self.assertIn("roadmap.md says in-progress", s23)


class WorkFilter(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.roadmap("recipe-sharing", "roadmap-recipes.md")
        self.roadmap("tally", "roadmap-tally.md")
        self.task("3666-ask-to-unhide", "recipe-sharing", stage="in-review", status="waiting:maintainer",
                  pr=3696)
        self.task("3324-hide-recipe", "recipe-sharing", stage="plan", status="blocked:question",
                  block={"since": "x", "question": "questions.md#Q-1", "partial": None})
        self.task("skaner-wskaznikow", "tally", stage="refine", status="ready")
        for iid in ("3666-ask-to-unhide", "3324-hide-recipe", "skaner-wskaznikow"):
            h0_qbacklog.add(self.ctx, iid)
        with open(os.path.join(self.ctx, "queue", "backlog.json"), encoding="utf-8") as f:
            b = json.load(f)
        b["tasks"].append({"id": "gone-task", "priority": None, "added": "x", "note": None})
        with open(os.path.join(self.ctx, "queue", "backlog.json"), "w", encoding="utf-8") as f:
            json.dump(b, f)

    def test_status_one_feature(self):
        whole = self.cli("status").stdout
        self.assertIn("skaner-wskaznikow", whole)
        self.assertIn("gone-task", whole)
        r = self.cli("status", "--work", "sharing")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3666-ask-to-unhide", r.stdout)
        self.assertIn("3324-hide-recipe", r.stdout)
        self.assertNotIn("skaner-wskaznikow", r.stdout)
        self.assertNotIn("gone-task", r.stdout)
        self.assertNotIn("mailboxes", r.stdout)

    def test_list_one_feature(self):
        out = self.cli("list", "--work", "tally").stdout
        self.assertIn("skaner-wskaznikow", out)
        self.assertNotIn("3666", out)
        self.assertNotIn("gone-task", out)

    def test_feature_with_nothing_queued_and_unknown_feature(self):
        os.makedirs(os.path.join(self.ctx, "work", "usa-stocks"))
        self.assertEqual(self.cli("status", "--work", "usa-stocks").stdout.strip(), "nothing of usa-stocks in the backlog")
        self.assertEqual(self.cli("list", "--work", "usa-stocks").stdout.strip(), "nothing of usa-stocks in the backlog")
        r = self.cli("status", "--work", "nope")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no work folder matches 'nope'", r.stderr)


if __name__ == "__main__":
    unittest.main()


class Ideas(RoadmapCase):
    def setUp(self):
        super().setUp()
        d = os.path.join(self.ctx, "work", "mk")
        os.makedirs(d)
        self.path = os.path.join(d, "roadmap.md")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(IDEAS)

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_parts_sit_under_their_idea_and_the_idea_counts_them_never_done(self):
        self.task("t02-public", "mk", stage="merged", status="done", roadmap="T-02")
        self.task("t04-approve", "mk", stage="pr-posted", status="waiting:maintainer", roadmap="T-04", pr=7)
        rows, v = self.entries("mk")
        self.assertEqual("idea: 1 of 2 parts merged, 1 in review", rows["T-01"]["state"])
        self.assertEqual("idea: 0 of 1 parts merged, 1 in review", rows["T-03"]["state"])
        self.assertEqual(["T-01", "T-02", "T-03", "T-04", "T-05"], [r["id"] for r in v["works"][0]["entries"]])
        self.assertEqual([0, 1, 1, 2, 0], [r["level"] for r in v["works"][0]["entries"]])
        self.assertEqual("archived", rows["T-05"]["category"])
        self.assertIn("3 tasks", v["works"][0]["summary"])
        self.assertIn("2 ideas not cut into tasks yet", v["works"][0]["summary"])
        out = hr.text(v)
        self.assertIn("    (idea) Approval", out)

    def test_a_business_need_shows_as_required_not_as_a_dep(self):
        self.write(IDEAS.replace("id: T-02\n", "id: T-02\nrequired_by: client Acme via sales, 2026-11-25\n"))
        rows, v = self.entries("mk")
        self.assertEqual("client Acme via sales, 2026-11-25", rows["T-02"]["required_by"])
        self.assertEqual([], rows["T-02"]["deps"])
        self.assertIn("  required: T-02 by client Acme via sales, 2026-11-25", hr.text(v))

    def test_a_fourth_level_an_unknown_parent_and_a_loop_are_reported_not_fixed(self):
        deep = IDEAS + "\n### T-06: Unblock\n\n```yaml\nid: T-06\nparent: T-04\nstatus: todo\n```\n"
        deep += "\n### T-07: Lost\n\n```yaml\nid: T-07\nparent: T-99\nstatus: todo\n```\n"
        self.write(deep.replace("id: T-05\n", "id: T-05\nparent: T-05\n"))
        problems = hr.shape_problems(hr.read_roadmap(self.path)["entries"])
        self.assertTrue(any(p.startswith("T-06: level 4 under T-01") for p in problems), problems)
        self.assertIn("T-07: parent T-99 is not an entry of this roadmap", problems)
        self.assertTrue(any(p.startswith("T-05: its parents loop back") for p in problems), problems)
        lines = hr.fix(self.ctx, "mk", apply=True)
        self.assertTrue(any("T-06: level 4" in ln and "not changed" in ln for ln in lines), lines)
        with open(self.path, encoding="utf-8") as f:
            self.assertIn("parent: T-04", f.read())

    def test_an_idea_is_not_queued_and_its_status_is_never_synced(self):
        r = self.cli("add", "T-03")
        self.assertNotEqual(0, r.returncode)
        self.assertIn("T-03 is still an idea", r.stdout + r.stderr)
        d = self.task("x-idea", "mk", stage="plan", status="ready", roadmap="T-01")
        self.assertIsNone(hr.sync_task(d, h0_tbase.load(d)))
        with open(self.path, encoding="utf-8") as f:
            self.assertIn("id: T-01\nkind: idea\noutcome: cooks share recipes\ndeps: []\nstatus: todo", f.read())

    def test_archived_is_the_users_status_and_counts_as_closed_for_deps(self):
        self.write(IDEAS.replace("id: T-02\nparent: T-01\nchange_id: t02-public\ndeps: []",
                                 "id: T-02\nparent: T-01\nchange_id: t02-public\ndeps: [T-05]"))
        rows, _ = self.entries("mk")
        self.assertEqual([], rows["T-02"]["waits_for"])
        self.assertEqual("user", hr.decide("archived", "in-progress"))
