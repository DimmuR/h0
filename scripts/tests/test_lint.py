import ast
import os
import shutil
import subprocess
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUFF = ["uvx", "-q", "ruff@0.17.6", "check", "--no-cache", "--output-format", "concise"]
PREVIEW = ["--preview", "--select", "PLW1514"]
COMPLEX = ["--select", "C901", "--config", "lint.mccabe.max-complexity=10"]
COMPLEX_MAX = 65


@unittest.skipUnless(shutil.which("uvx"), "uvx is not on PATH (install uv to run ruff)")
class TestLint(unittest.TestCase):
    def test_ruff_finds_nothing(self):
        for rules in ([], PREVIEW):
            with self.subTest(rules=rules[-1] if rules else "ruff.toml"):
                r = subprocess.run(RUFF + rules + [SCRIPTS], capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertNotIn("has no effect", r.stderr)


    def test_no_more_complex_functions_than_before(self):
        r = subprocess.run(RUFF + COMPLEX + [SCRIPTS], capture_output=True, text=True, check=False)
        found = [ln for ln in r.stdout.splitlines() if " C901 " in ln]
        self.assertLessEqual(len(found), COMPLEX_MAX, "\n".join(found))
        self.assertEqual(len(found), COMPLEX_MAX, f"down to {len(found)}: lower COMPLEX_MAX to keep it there")


def shipped_scripts():
    """The scripts git tracks (local-only files left out), else every .py under scripts/ but its tests."""
    r = subprocess.run(["git", "-C", SCRIPTS, "ls-files", "*.py"], capture_output=True, text=True, check=False)
    rel = r.stdout.split() if r.returncode == 0 and r.stdout.strip() else [
        os.path.relpath(os.path.join(d, f), SCRIPTS) for d, _, fs in os.walk(SCRIPTS) for f in fs if f.endswith(".py")]
    return [os.path.join(SCRIPTS, p) for p in rel if not p.startswith("tests" + os.sep)]


class TestDocstrings(unittest.TestCase):
    def test_public_functions_and_classes_say_what_they_do(self):
        missing = []
        for path in shipped_scripts():
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in tree.body:
                for d in [node] + (node.body if isinstance(node, ast.ClassDef) else []):
                    if (isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                            and not d.name.startswith("_") and d.end_lineno - d.lineno > 3
                            and ast.get_docstring(d) is None):
                        missing.append(f"{os.path.relpath(path, SCRIPTS)}:{d.lineno} {d.name}")
        self.assertEqual([], missing, "add a short docstring (what it does or returns for its caller)")


if __name__ == "__main__":
    unittest.main()
