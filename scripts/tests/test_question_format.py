import os
import unittest

import closed_files  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
H0 = os.path.dirname(os.path.dirname(HERE))
ASKING_SKILLS = ("h0-plan", "h0-plan-review", "h0-refine", "h0-feedback")


class QuestionFormatCase(unittest.TestCase):
    def test_skills_that_ask_load_the_question_format(self):
        for skill in ASKING_SKILLS:
            with self.subTest(skill=skill):
                with open(os.path.join(H0, "skills", skill, "SKILL.md"), encoding="utf-8") as f:
                    text = f.read()
                self.assertRegex(text, r"<!-- h0:load [a-z -]*question-format")
                self.assertIn("`$H0/templates/question-format.md`", text)


if __name__ == "__main__":
    unittest.main()
