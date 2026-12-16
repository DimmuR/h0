import os
import unittest

import closed_files  # noqa: F401
import h0_qbase
import h0_roadmap_move as hm
import h0_tbase
import h0_tlife
from test_h0_roadmap import IDEAS, RoadmapCase, hr

OTHER = """# Roadmap: other

### T-01: Base

```yaml
id: T-01
kind: idea
status: todo
```

## Changes
"""

STACKED = """# Roadmap: stacked

### T-01: Base

```yaml
id: T-01
status: todo
```

Base body.

### T-02: Screen

```yaml
id: T-02
deps: [T-01]
stack_parent: T-01
status: todo
```

Screen body.

### T-03: Later

```yaml
id: T-03
deps: [T-02]
stack_parent: T-02
status: todo
```

## Changes
"""


class MoveAndArchive(RoadmapCase):
    def setUp(self):
        super().setUp()
        self.mk = os.path.join(self.ctx, "work", "mk")
        os.makedirs(os.path.join(self.mk, "tasks", "T-03"))
        self.put("work/mk/roadmap.md", IDEAS)
        self.put("work/mk/tasks/T-03/idea.md", "# T-03: Approval\n")
        self.put("work/other/roadmap.md", OTHER)
        self.t02 = self.task("t02-public", "mk", roadmap="T-02")
        self.t04 = self.task("t04-approve", "mk", roadmap="T-04")
        self.put("mailbox/t04-approve.jsonl", '{"body": "see work/mk/tasks/t04-approve/handover.md"}\n')

    def put(self, rel, text):
        path = os.path.join(self.ctx, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def get(self, rel):
        with open(os.path.join(self.ctx, rel), encoding="utf-8") as f:
            return f.read()

    def ids(self, work):
        return {e["id"]: e for e in hr.read_roadmap(os.path.join(self.ctx, "work", work, "roadmap.md"))["entries"]}

    def test_a_part_moves_to_another_idea_with_its_subtree_new_ids_and_its_folders(self):
        lines, do = hm.move(self.ctx, "mk", "T-03", to="other", parent="T-01")
        self.assertIn("mk/T-03 → other/T-02 (Approval)", lines)
        self.assertIn("dep dropped (not in other): T-03 → T-02", lines)
        self.assertIn("T-03", self.ids("mk"))
        do()
        other, mk = self.ids("other"), self.ids("mk")
        self.assertEqual(("mk/T-03", "T-01", "idea"), (other["T-02"]["fields"]["was"], other["T-02"]["parent"], other["T-02"]["kind"]))
        self.assertEqual(("mk/T-04", "T-02"), (other["T-03"]["fields"]["was"], other["T-03"]["parent"]))
        self.assertEqual(["T-01", "T-02", "T-05"], sorted(mk))
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, "work/other/tasks/T-02/idea.md")))
        d = h0_tbase.task_dir(self.ctx, "t04-approve")
        self.assertEqual(os.path.join(self.ctx, "work/other/tasks/t04-approve"), d)
        self.assertEqual(("other", "T-03"), (h0_tbase.load(d)["work"], h0_tbase.load(d)["roadmap"]))
        self.assertIn("work/other/tasks/t04-approve/handover.md", self.get("mailbox/t04-approve.jsonl"))
        self.assertIn("moved to other: T-03 → T-02, T-04 → T-03", self.get("work/mk/roadmap.md"))
        self.assertEqual("approve a recipe", hr.view(self.ctx, "other")["works"][0]["entries"][2]["title"].lower())

    def test_a_running_or_queued_task_is_not_moved(self):
        with h0_qbase.backlog_edit(self.ctx) as b:
            b["tasks"].append({"id": "t04-approve", "added": "x", "note": None})
        with self.assertRaisesRegex(h0_tbase.Refused, "queued; `h0-queue.py remove t04-approve`"):
            hm.move(self.ctx, "mk", "T-03", to="other")
        with h0_tbase.editing(self.t02) as it:
            it.update({"stage": "plan", "status": "running"})
        with self.assertRaisesRegex(h0_tbase.Refused, "t02-public is running"):
            hm.move(self.ctx, "mk", "T-02", alone=True)

    def test_alone_makes_one_task_its_own_work_folder_and_refuses_an_idea(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "T-03 has parts"):
            hm.move(self.ctx, "mk", "T-03", alone=True)
        _, do = hm.move(self.ctx, "mk", "T-02", alone=True)
        do()
        d = h0_tbase.task_dir(self.ctx, "t02-public")
        self.assertEqual(os.path.join(self.ctx, "work/t02-public/tasks/t02-public"), d)
        self.assertEqual(("t02-public", None), (h0_tbase.load(d)["work"], h0_tbase.load(d)["roadmap"]))
        self.assertIn("Was mk T-02", self.get("work/t02-public/feature.md"))
        self.assertNotIn("T-02", self.ids("mk"))

    def test_archiving_a_part_waits_for_answers_then_moves_its_folders_and_keeps_the_entries(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "not finished yet: T-04"):
            hm.archive(self.ctx, "mk", "T-03")
        with h0_tbase.editing(self.t04) as it:
            it.update({"stage": "merged", "status": "done"})
        self.put("work/mk/tasks/t04-approve/created.txt", "main: /x\nworktree\t/x/wt\n")
        with self.assertRaisesRegex(h0_tbase.Refused, "still holds worktree: /h0-cleanup first"):
            hm.archive(self.ctx, "mk", "T-03")
        self.put("work/mk/tasks/t04-approve/created.txt", "main: /x\n# done 2026-11-22T10:00 worktree\t/x/wt\n")
        lines, do = hm.archive(self.ctx, "mk", "T-03")
        self.assertIn("T-03, T-04: status archived", lines)
        do()
        mk = self.ids("mk")
        self.assertEqual(("archived", "archived"), (mk["T-03"]["fields"]["status"], mk["T-04"]["fields"]["status"]))
        self.assertTrue(os.path.isdir(os.path.join(self.ctx, "archive/work/mk/tasks/t04-approve")))
        self.assertTrue(os.path.isdir(os.path.join(self.ctx, "archive/work/mk/tasks/T-03")))
        self.assertIn("archive/work/mk/tasks/t04-approve/handover.md", self.get("mailbox/t04-approve.jsonl"))
        with self.assertRaisesRegex(h0_tbase.Refused, "is archived at"):
            h0_tlife.create(self.ctx, "t04-approve", "change", work="mk")

    def test_archiving_the_whole_idea_moves_the_folder_out_of_every_list(self):
        with self.assertRaisesRegex(h0_tbase.Refused, "not finished yet: T-02, T-04"):
            hm.archive(self.ctx, "mk")
        self.put("work/mk/roadmap.md", self.get("work/mk/roadmap.md").replace("id: T-02\n", "id: T-02\nstatus: dropped\n", 1)
                 .replace("id: T-04\n", "id: T-04\nstatus: archived\n", 1))
        _, do = hm.archive(self.ctx, "mk")
        do()
        self.assertFalse(os.path.exists(self.mk))
        self.assertTrue(os.path.isfile(os.path.join(self.ctx, "archive/work/mk/roadmap.md")))
        self.assertEqual(["other"], [w["work"] for w in hr.view(self.ctx)["works"]])
        self.assertIn("archive/work/mk/tasks/t04-approve/handover.md", self.get("mailbox/t04-approve.jsonl"))
        with self.assertRaises(h0_tbase.NotFound):
            h0_tbase.task_dir(self.ctx, "t02-public")

    def test_a_moved_entry_drops_a_stack_parent_left_behind_and_entries_left_behind_drop_their_links_to_it(self):
        self.put("work/st/roadmap.md", STACKED)
        lines, do = hm.move(self.ctx, "st", "T-02", to="other")
        self.assertIn("stack_parent dropped (not in other): T-02 → T-01", lines)
        self.assertIn("dep dropped (moved to other): T-03 → T-02", lines)
        self.assertIn("stack_parent dropped (moved to other): T-03 → T-02", lines)
        do()
        moved, left = self.ids("other")["T-02"], self.ids("st")["T-03"]
        self.assertEqual(("st/T-02", None, []), (moved["fields"]["was"], moved["fields"].get("stack_parent"), moved["deps"]))
        self.assertEqual(([], None), (left["deps"], left["fields"].get("stack_parent")))
        self.assertIn("Screen body.", self.get("work/other/roadmap.md"))

    def test_a_stack_parent_that_moves_along_gets_its_new_id(self):
        self.put("work/st/roadmap.md", STACKED.replace("id: T-03\n", "id: T-03\nparent: T-02\n"))
        self.put("work/other/roadmap.md", OTHER.replace("## Changes", "### T-02: Two\n\n```yaml\nid: T-02\nstatus: todo\n```\n\n## Changes"))
        _, do = hm.move(self.ctx, "st", "T-02", to="other")
        do()
        self.assertEqual("T-03", self.ids("other")["T-04"]["fields"]["stack_parent"])

    def test_moving_an_entry_without_its_own_heading_leaves_the_entry_above_it(self):
        self.put("work/st/roadmap.md", STACKED.replace("### T-03: Later\n\n", "").replace("id: T-03\n", "id: T-03\noutcome: later stuff\n"))
        lines, do = hm.move(self.ctx, "st", "T-03", to="other")
        self.assertIn("st/T-03 → other/T-02 (later stuff)", lines)
        do()
        self.assertEqual(["T-01", "T-02"], sorted(self.ids("st")))
        self.assertIn("Screen body.", self.get("work/st/roadmap.md"))
        self.assertEqual(["T-01", "T-02"], sorted(self.ids("other")))

    def test_an_entry_without_its_own_heading_takes_its_subheadings_along(self):
        self.put("work/st/roadmap.md", STACKED.replace("### T-02: Screen\n\n", "").replace(
            "Screen body.\n", "Screen body.\n\n#### Acceptance for the screen\n\n- the screen shows the total\n"))
        _, do = hm.move(self.ctx, "st", "T-02", to="other")
        do()
        self.assertNotIn("the screen shows the total", self.get("work/st/roadmap.md"))
        self.assertIn("Base body.", self.get("work/st/roadmap.md"))
        self.assertIn("#### Acceptance for the screen\n\n- the screen shows the total", self.get("work/other/roadmap.md"))
        self.assertEqual(["T-01", "T-03"], sorted(self.ids("st")))

    def test_moving_an_entry_leaves_an_entry_nested_under_its_heading(self):
        self.put("work/st/roadmap.md", STACKED.replace("### T-03", "#### T-03"))
        _, do = hm.move(self.ctx, "st", "T-02", to="other")
        do()
        self.assertEqual(["T-01", "T-03"], sorted(self.ids("st")))
        self.assertIn("#### T-03: Later", self.get("work/st/roadmap.md"))
        self.assertEqual(["T-01", "T-02"], sorted(self.ids("other")))

    def test_moved_tasks_own_files_naming_another_moved_folder_get_its_new_path(self):
        self.put("work/mk/tasks/t04-approve/task.md", "see work/mk/tasks/T-03/idea.md\n")
        _, do = hm.move(self.ctx, "mk", "T-03", to="other")
        do()
        self.assertIn("see work/other/tasks/T-02/idea.md", self.get("work/other/tasks/t04-approve/task.md"))

    def test_a_file_that_is_not_utf8_does_not_stop_a_move_halfway(self):
        self.put("metrics/t02.txt", "x")
        with open(os.path.join(self.ctx, "metrics", "t02.txt"), "wb") as f:
            f.write(b"caf\xe9 work/mk/tasks/t02-public/run.log\n")
        _, do = hm.move(self.ctx, "mk", "T-02", to="other")
        do()
        self.assertEqual("mk/T-02", self.ids("other")["T-02"]["fields"]["was"])
        self.assertNotIn("T-02", self.ids("mk"))
        with open(os.path.join(self.ctx, "metrics", "t02.txt"), "rb") as f:
            self.assertEqual(b"caf\xe9 work/other/tasks/t02-public/run.log\n", f.read())

    def test_the_cli_is_a_dry_run_until_apply(self):
        r = self.cli("roadmap", "mk", "--move", "T-02", "--alone")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("dry run, nothing moved", r.stdout)
        self.assertTrue(os.path.isdir(self.t02))
        r = self.cli("roadmap", "mk", "--move", "T-02", "--alone", "--apply")
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertFalse(os.path.isdir(self.t02))


if __name__ == "__main__":
    unittest.main()
