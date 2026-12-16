import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
H0 = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
import check_stage_protocol as csp
import h0_qbase


class StageProtocolCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.h0 = os.path.join(self.tmp, "h0")
        shutil.copytree(os.path.join(H0, "templates"), os.path.join(self.h0, "templates"))
        shutil.copytree(os.path.join(H0, "skills"), os.path.join(self.h0, "skills"))
        os.makedirs(os.path.join(self.h0, "scripts"))
        shutil.copy(os.path.join(SCRIPTS, "sync-preamble.sh"), os.path.join(self.h0, "scripts"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, skill, old, new):
        path = os.path.join(self.h0, "skills", skill, "SKILL.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))

    def test_the_real_skills_pass(self):
        self.assertEqual(csp.check(H0), [])

    def test_sync_check_agrees(self):
        r = subprocess.run(["bash", os.path.join(SCRIPTS, "sync-preamble.sh"), "--check"], capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_load_block_without_the_stage_protocol_is_reported(self):
        self.edit("h0-plan", "<!-- h0:load preamble stage-protocol", "<!-- h0:load preamble")
        self.assertIn("h0-plan: its h0:load block doesn't name stage-protocol", csp.check(self.h0))

    def test_a_skill_too_big_to_survive_compaction_is_reported(self):
        self.edit("h0-implement", "## Task stage", "## Task stage\n" + "x" * 20000)
        self.assertTrue(any(p.startswith("h0-implement: ") and "over 18000" in p for p in csp.check(self.h0)))

    def test_sync_fills_the_reads_and_gates_size(self):
        self.edit("h0-implement", "## Task stage", "## Task stage\n" + "x" * 20000)
        r = subprocess.run(["bash", os.path.join(self.h0, "scripts", "sync-preamble.sh"), "--check"],
                           capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("too big:", r.stdout)
        with open(os.path.join(H0, "skills", "h0-plan", "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("`$H0/templates/question-format.md`", text)
        self.assertNotIn("## Question format (shared)", text)

    def test_sync_keeps_hand_written_text_after_a_stray_start_marker(self):
        for start in ("<!-- h0:load preamble stage-protocol", "<!-- h0:preamble-blind -->"):
            skill = "h0-plan" if "load" in start else "h0-disbelieve"
            self.edit(skill, start, "<!-- h0:load preamble -->\n<!-- h0:preamble-blind -->\n"
                                    "## Hand-written\nkeep me\n\n" + start)
            subprocess.run(["bash", os.path.join(self.h0, "scripts", "sync-preamble.sh")],
                           capture_output=True, text=True, check=True)
            with open(os.path.join(self.h0, "skills", skill, "SKILL.md"), encoding="utf-8") as f:
                self.assertIn("## Hand-written\nkeep me\n", f.read())

    def test_unnamed_stage_is_reported(self):
        self.edit("h0-plan-review", "Stage: `plan-check`", "Stage: plan check")
        self.assertIn("h0-plan-review: '## Task stage' does not name `plan-check`", csp.check(self.h0))

    def test_queue_sending_a_stage_elsewhere_is_reported(self):
        skills = dict(h0_qbase.DEFAULT_CONFIG["skills"])
        del skills["investigate:gather"]
        self.assertEqual(csp.check(H0, skills), ["queue sends investigate:gather to h0-build, not h0-research",
                                                 "queue has no skill for investigate:gather"])

    def test_feedback_stages_are_checked(self):
        path = os.path.join(self.h0, "skills", "h0-feedback", "SKILL.md")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace("`decide`", "decide"))
        problems = csp.check(self.h0)
        self.assertIn("h0-feedback: '## Task stage' does not name `decide`", problems)

    def test_feedback_stage_sent_elsewhere_is_reported(self):
        skills = dict(h0_qbase.DEFAULT_CONFIG["skills"], **{"feedback:decide": {"skill": "h0-plan"}})
        self.assertEqual(csp.check(H0, skills), ["queue sends feedback:decide to h0-plan, not h0-feedback"])

    def test_stage_with_no_row_is_reported(self):
        skills = dict(h0_qbase.DEFAULT_CONFIG["skills"])
        del skills["change:proof"]
        self.assertEqual(csp.check(H0, skills), ["queue has no skill for change:proof"])

    def test_change_stage_sent_to_the_default_skill_is_reported(self):
        skills = dict(h0_qbase.DEFAULT_CONFIG["skills"], **{"change:handover": "h0-build"})
        self.assertEqual(csp.check(H0, skills), ["queue sends change:handover to h0-build, not h0-handover"])

    def test_unlisted_skill_with_the_block_is_reported(self):
        self.edit("h0-cleanup", "<!-- h0:load preamble -->", "<!-- h0:load preamble stage-protocol -->")
        self.assertIn("h0-cleanup: carries the stage protocol but runs no stage listed in STAGES", csp.check(self.h0))

    def test_command_line_exit_codes(self):
        ok = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "check_stage_protocol.py")],
                            capture_output=True, text=True, check=False)
        self.assertEqual((ok.returncode, ok.stdout), (0, ""))
        self.edit("h0-refine", "<!-- h0:load preamble stage-protocol", "<!-- h0:load preamble")
        bad = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "check_stage_protocol.py"), self.h0],
                             capture_output=True, text=True, check=False)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("h0-refine:", bad.stdout)


if __name__ == "__main__":
    unittest.main()
