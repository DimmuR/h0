import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import callers

BEFORE = """def load(x):
    return x


class Handler:
    def save(self, row):
        return row
"""

AFTER = """def load(x):
    return x + 1


class Handler:
    def save(self, row):
        return row, None
"""

USE = """from app.core import load, Handler


def go(rows, handler):
    load(1)
    handler.save(rows)
    save(rows)
"""


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)


class CallersTest(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo)
        os.makedirs(os.path.join(self.repo, "app", "tests"))
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        self.write("app/core.py", BEFORE)
        self.write("app/use.py", USE)
        self.write("app/tests/test_core.py", "from app.core import load\nload(2)\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.write("app/core.py", AFTER)
        git(self.repo, "commit", "-qam", "change")

    def write(self, path, text):
        with open(os.path.join(self.repo, path), "w", encoding="utf-8") as f:
            f.write(text)

    def test_edited_functions_are_the_defs_the_change_touches(self):
        changed = callers.changed_lines(self.repo, "HEAD~1", "HEAD")
        found = {f[1] for f in callers.edited_functions(self.repo, "HEAD", changed)}
        self.assertEqual(found, {"load", "Handler.save"})

    def test_files_with_a_space_or_an_accent_in_the_name_count_as_changed(self):
        for name in ("app/my core.py", "app/modülé.py"):
            self.write(name, BEFORE)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "odd names")
        for name in ("app/my core.py", "app/modülé.py"):
            self.write(name, AFTER)
        git(self.repo, "commit", "-qam", "change odd names")
        changed = callers.changed_lines(self.repo, "HEAD~1", "HEAD")
        self.assertEqual({"app/my core.py", "app/modülé.py"}, set(changed))

    def test_method_names_count_only_as_attribute_calls(self):
        homes = {"save": {"app/core.py"}, "_x": {"app/core.py"}}
        self.assertTrue(callers.wanted("save", "app/use.py", "handler.save(rows)", homes, {"save"}))
        self.assertFalse(callers.wanted("save", "app/use.py", "save(rows)", homes, {"save"}))
        self.assertFalse(callers.wanted("_x", "app/use.py", "_x()", homes, set()))

    @unittest.skipUnless(shutil.which("ast-grep"), "ast-grep not installed")
    def test_lists_call_sites_outside_tests(self):
        out = os.path.join(self.repo, "callers.md")
        callers.main([self.repo, "HEAD~1", "HEAD", "--out", out])
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("`app/use.py:5` `load(1)`", text)
        self.assertIn("`app/use.py:6` `handler.save(rows)`", text)
        self.assertNotIn("save(rows)`\n- `app/use.py:7`", text)
        self.assertNotIn("test_core", text)


if __name__ == "__main__":
    unittest.main()
