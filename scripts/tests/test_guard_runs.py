import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import guard_runs

SHOP = '''def withdraw(balance, amount):
    if amount <= 0:
        raise ValueError("amount")
    if amount > balance:
        raise ValueError("too much")
    return balance - amount
'''
TESTS = '''import pytest
from shop import withdraw


def test_withdraw():
    assert withdraw(10, 3) == 7


def test_too_much():
    with pytest.raises(ValueError):
        withdraw(1, 5)
'''
OTHER = '''def unused():
    if True:
        return 1
'''


class GuardRuns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wt = pathlib.Path(self.tmp.name, "wt")
        self.wt.mkdir()
        (self.wt / "shop.py").write_text(SHOP, encoding="utf-8")
        (self.wt / "other.py").write_text(OTHER, encoding="utf-8")
        (self.wt / "test_shop.py").write_text(TESTS, encoding="utf-8")
        self.out = pathlib.Path(self.tmp.name, "out")

    def tearDown(self):
        self.tmp.cleanup()

    def run_guards(self, guards, *extra):
        spec = pathlib.Path(self.tmp.name, "guards.json")
        spec.write_text(json.dumps(guards), encoding="utf-8")
        cmd = f"{sys.executable} -m pytest -q -x -p no:cacheprovider"
        old = os.environ.get("PYTHONPATH")
        os.environ["PYTHONPATH"] = str(self.wt)
        try:
            with open(os.devnull, "w", encoding="utf-8") as null:
                stdout, sys.stdout = sys.stdout, null
                try:
                    guard_runs.main([str(self.wt), str(spec), "--out", str(self.out), "--cmd", cmd, "--no-cap", *extra])
                finally:
                    sys.stdout = stdout
        finally:
            os.environ.pop("PYTHONPATH") if old is None else os.environ.__setitem__("PYTHONPATH", old)
        data = json.loads((self.out / "results.json").read_text(encoding="utf-8"))
        return data["baseline"], {r["id"]: r for r in data["guards"]}

    def test_each_guard_gets_its_own_verdict_and_no_file_changes(self):
        guards = [
            {"id": "G1", "file": "shop.py", "old": "    if amount > balance:\n        raise ValueError(\"too much\")\n",
             "new": "", "tests": ["test_shop.py"]},
            {"id": "G2", "file": "shop.py", "old": "    if amount <= 0:\n        raise ValueError(\"amount\")\n",
             "new": "", "tests": ["test_shop.py"]},
            {"id": "G3", "file": "other.py", "old": "if True:", "new": "if False:", "tests": ["test_shop.py"]},
            {"id": "G4", "file": "shop.py", "old": "raise ValueError", "new": "", "tests": ["test_shop.py"]},
        ]
        base, rows = self.run_guards(guards, "--jobs", "3")
        self.assertEqual(0, base["rc"])
        self.assertEqual("killed", rows["G1"]["result"])
        self.assertEqual(4, rows["G1"]["line"])
        self.assertEqual("survived", rows["G2"]["result"])
        self.assertIn("rerun", rows["G2"])
        self.assertEqual("not reached", rows["G3"]["result"])
        self.assertEqual("invalid", rows["G4"]["result"])
        self.assertEqual(SHOP, (self.wt / "shop.py").read_text(encoding="utf-8"))
        self.assertIn("| G1 |", (self.out / "results.md").read_text(encoding="utf-8"))

    def test_a_red_baseline_makes_a_kill_unclear(self):
        (self.wt / "test_shop.py").write_text(TESTS + "\n\ndef test_broken():\n    assert False\n", encoding="utf-8")
        guards = [{"id": "G1", "file": "shop.py", "old": "    if amount > balance:\n        raise ValueError(\"too much\")\n",
                   "new": "", "tests": ["test_shop.py"]}]
        base, rows = self.run_guards(guards, "--no-confirm")
        self.assertEqual(1, base["rc"])
        self.assertEqual("unclear", rows["G1"]["result"])

    def test_a_guard_only_a_subprocess_test_sees_is_unclear_not_survived(self):
        (self.wt / "shop.py").write_text(SHOP + "\n\nif __name__ == '__main__':\n    withdraw(1, 5)\n", encoding="utf-8")
        (self.wt / "test_shop.py").write_text(
            "import subprocess\nimport sys\n\nimport shop\n\n\ndef test_cli_refuses_too_much():\n"
            "    assert shop.withdraw(10, 3) == 7\n"
            "    assert subprocess.run([sys.executable, '-I', shop.__file__], capture_output=True).returncode == 1\n",
            encoding="utf-8")
        guards = [{"id": "G1", "file": "shop.py", "old": "    if amount > balance:\n        raise ValueError(\"too much\")\n",
                   "new": "", "tests": ["test_shop.py"]}]
        _, rows = self.run_guards(guards)
        self.assertEqual("unclear", rows["G1"]["result"])
        self.assertIn("subprocess", rows["G1"]["note"])

    def test_an_unrelated_python_subprocess_does_not_hide_a_survivor(self):
        (self.wt / "test_shop.py").write_text(
            "import subprocess\nimport sys\n\nfrom shop import withdraw\n\n\n"
            "def test_withdraw():\n    assert withdraw(10, 3) == 7\n\n\n"
            "def test_cli():\n    assert subprocess.run([sys.executable, '-c', 'print(1)']).returncode == 0\n",
            encoding="utf-8")
        guards = [{"id": "G1", "file": "shop.py", "old": "    if amount <= 0:\n        raise ValueError(\"amount\")\n",
                   "new": "", "tests": ["test_shop.py"]}]
        _, rows = self.run_guards(guards)
        self.assertEqual("survived", rows["G1"]["result"])

    def test_slot_env_fills_db_and_slot(self):
        env = guard_runs.slot_env(["DATABASE_URL=postgresql://h/{db}_gw9{slot}"], "orbit_h0_x", 2)
        self.assertEqual({"DATABASE_URL": "postgresql://h/orbit_h0_x_gw92"}, env)

    def test_bad_specs_are_named(self):
        seen = set()
        self.assertEqual("no tests", guard_runs.problems({"id": "A", "file": "shop.py", "old": "x"}, self.wt, seen))
        self.assertEqual("file missing or not Python",
                         guard_runs.problems({"id": "B", "file": "nope.py", "old": "x", "tests": ["t"]}, self.wt, seen))
        self.assertEqual("old text found 0 times",
                         guard_runs.problems({"id": "C", "file": "shop.py", "old": "zzz", "tests": ["t"]}, self.wt, seen))
