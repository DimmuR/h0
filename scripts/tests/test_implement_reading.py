import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import implement_reading as ir

HANDLER = "".join(f"def filler_{i}():\n    return {i}\n\n" for i in range(120)) + """
def deactivate_auto_import(bank_feed, reason):
    bank_feed.auto_import = False
    bank_feed.save()


def other():
    return 1
"""


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.wt = root / "repo"
        for d in ("pro/bank_feed", "core/bank_feed", "pro/tests"):
            (self.wt / d).mkdir(parents=True)
        (self.wt / "pro" / "bank_feed" / "handler.py").write_text(HANDLER, encoding="utf-8")
        (self.wt / "pro" / "bank_feed" / "tasks.py").write_text(
            "from .handler import deactivate_auto_import\n\n\ndef run(ds):\n    deactivate_auto_import(ds, 'x')\n",
            encoding="utf-8")
        (self.wt / "pro" / "bank_feed" / "types.py").write_text("A = 1\n", encoding="utf-8")
        (self.wt / "core" / "bank_feed" / "types.py").write_text("B = 1\n", encoding="utf-8")
        for i in range(3):
            (self.wt / f"x{i}").mkdir()
            (self.wt / f"x{i}" / "types.py").write_text("C = 1\n", encoding="utf-8")
        (self.wt / "pro" / "tests" / "test_handler.py").write_text(
            "def test_off():\n    deactivate_auto_import(None, 'x')\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.wt)], check=True)
        subprocess.run(["git", "-C", str(self.wt), "add", "."], check=True)
        self.task = root / "task"
        self.task.mkdir()
        (self.task / "task.md").write_text(
            "Turn it off in `pro/.../handler.py:246` via `deactivate_auto_import(bank_feed, reason)`;"
            " see `pro/bank_feed/tasks.py`, `types.py` and `sources/probe.py`. `True` stays.\n",
            encoding="utf-8")

    def test_named_files_and_functions_are_gathered(self):
        text = ir.reading(str(self.task), str(self.wt))
        self.assertIn("### pro/bank_feed/tasks.py (5 lines)", text)
        self.assertIn("### pro/bank_feed/handler.py (", text)
        outline = text.split("Around line 246")[0].split("### pro/bank_feed/handler.py")[1]
        self.assertIn("  10  def filler_3():", outline)
        self.assertNotIn("return 3", outline)
        self.assertIn("Around line 246", text)
        self.assertIn("### pro/bank_feed/types.py", text)
        self.assertNotIn("### core/bank_feed/types.py", text)
        self.assertIn("bank_feed.save()", text.split("### `deactivate_auto_import`")[1])
        self.assertIn("Used at (2): pro/bank_feed/tasks.py:1, pro/bank_feed/tasks.py:5", text)
        self.assertIn("Tests that name it (1): pro/tests/test_handler.py", text)
        self.assertNotIn("sources/probe.py", text)
        self.assertNotIn("### `True`", text)


if __name__ == "__main__":
    unittest.main()
