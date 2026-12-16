import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_workflow as wf


class WorkflowCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = os.path.join(self.tmp.name, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, text):
        with open(os.path.join(self.ctx, "project", "workflow.yaml"), "w", encoding="utf-8") as f:
            f.write(text)

    def test_without_a_project_file_the_default_holds(self):
        self.assertEqual(("OWNER", "MEMBER", "COLLABORATOR"), wf.team(self.ctx))
        self.assertEqual([], wf.bots(self.ctx))

    def test_a_project_key_replaces_the_default(self):
        self.project("team: [OWNER]\nbots:\n  - name: Qodo\n    logins: [qodo-merge-pro]\n"
                     "    counts_when: '\\([1-9]\\d*\\)'\n")
        self.assertEqual(("OWNER",), wf.team(self.ctx))
        qodo = wf.bot_of(wf.bots(self.ctx), "Qodo-Merge-Pro[bot]")
        self.assertEqual("Qodo", qodo["name"])
        self.assertTrue(wf.asks(qodo, "Medium (2)"))
        self.assertFalse(wf.asks(qodo, "Bugs (0)"))
        self.assertIsNone(wf.bot_of(wf.bots(self.ctx), "coderabbitai[bot]"))

    def test_a_bot_without_counts_when_asks_with_every_comment(self):
        self.project("bots:\n  - name: Rabbit\n    logins: [coderabbitai]\n")
        self.assertTrue(wf.asks(wf.bots(self.ctx)[0], "anything"))

    def test_mappings_merge_key_by_key_so_a_project_changes_one_word(self):
        self.project("steps:\n  test: {word: przetestuj}\ncaps:\n  auto_rounds: 2\nprs: false\n")
        self.assertEqual("przetestuj", wf.step(self.ctx, "test")["word"])
        self.assertEqual("/h0-hub {id} works", wf.step(self.ctx, "test")["cmd"])
        self.assertEqual("make PR", wf.step(self.ctx, "pr-ready")["word"])
        self.assertEqual((2, 3), (wf.cap(self.ctx, "auto_rounds"), wf.cap(self.ctx, "self_check_rounds")))
        self.assertFalse(wf.prs(self.ctx))

    def test_a_file_that_is_not_a_mapping_is_refused(self):
        self.project("- just a list\n")
        with self.assertRaises(ValueError):
            wf.load(self.ctx)


if __name__ == "__main__":
    unittest.main()
