import json
import os
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import skill_budget as sb


class SkillBudget(unittest.TestCase):
    def test_loaded_counts_the_skill_its_templates_and_references_read_now(self):
        files, total = sb.loaded(os.path.join(sb.H0, "skills", "h0-plan", "SKILL.md"))
        rel = [os.path.relpath(f, sb.H0) for f in files]
        self.assertEqual("skills/h0-plan/SKILL.md", rel[0])
        self.assertIn("templates/preamble.md", rel)
        self.assertIn("skills/h0-plan/references/write.md", rel)
        self.assertEqual(total, sum(sb.size(f) for f in files))

    def test_reads_count_sessions_that_read_h0_files_through_either_path(self):
        with tempfile.TemporaryDirectory() as root:
            d = os.path.join(root, "proj")
            os.makedirs(d)
            calls = [os.path.join(sb.H0, "templates", "preamble.md"),
                     os.path.expanduser("~/.claude/skills/h0-plan/references/write.md"), "/etc/hosts"]
            with open(os.path.join(d, "s1.jsonl"), "w", encoding="utf-8") as f:
                for p in calls + calls:
                    f.write(json.dumps({"message": {"content": [{"type": "tool_use", "name": "Read",
                                                                 "input": {"file_path": p}}]}}) + "\n")
            seen, n = sb.reads(root, 30)
        self.assertEqual((1, {"templates/preamble.md": 1, "skills/h0-plan/references/write.md": 1}), (n, seen))

    def test_reads_count_a_session_with_its_subagents_once_and_reads_through_a_bench_pin(self):
        pin = os.path.expanduser("~/worktrees/h0-bench-1a2b3c4")
        with tempfile.TemporaryDirectory() as root:
            d = os.path.join(root, "proj")
            os.makedirs(os.path.join(d, "s1", "subagents"))
            for name, path in [("s1.jsonl", os.path.join(sb.H0, "templates", "preamble.md")),
                               (os.path.join("s1", "subagents", "agent-a.jsonl"),
                                os.path.join(pin, "skills", "h0-plan", "references", "write.md")),
                               ("s2.jsonl", os.path.join(pin, "skills", "h0-plan", "references", "write.md"))]:
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(json.dumps({"message": {"content": [{"type": "tool_use", "name": "Read",
                                                                 "input": {"file_path": path}}]}}) + "\n")
            seen, n = sb.reads(root, 30)
        self.assertEqual((2, {"templates/preamble.md": 1, "skills/h0-plan/references/write.md": 2}), (n, seen))


if __name__ == "__main__":
    unittest.main()
