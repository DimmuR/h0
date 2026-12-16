import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pythons():
    return {sys.executable} | {p for p in ("/usr/bin/python3", shutil.which("python3")) if p and os.path.exists(p)}


class CommandLines(unittest.TestCase):
    def test_every_h0_command_runs_directly(self):
        for path in sorted(glob.glob(os.path.join(SCRIPTS, "h0-*.py"))):
            with open(path, encoding="utf-8") as f:
                first = f.readline()
            self.assertEqual(first, "#!/usr/bin/env -S python3 -I\n", os.path.basename(path))
            self.assertTrue(os.access(path, os.X_OK), os.path.basename(path))

    def test_every_script_compiles_under_every_python_on_the_machine(self):
        paths = sorted(glob.glob(os.path.join(SCRIPTS, "**", "*.py"), recursive=True))
        code = ("import sys, warnings\nwarnings.simplefilter('error')\nbad = []\nfor p in sys.argv[1:]:\n"
                "    try:\n        with open(p, 'rb') as f:\n            compile(f.read(), p, 'exec')\n"
                "    except (SyntaxError, SyntaxWarning) as e:\n        bad.append(f'{p}: {e}')\nprint('\\n'.join(bad))")
        for py in sorted(pythons()):
            with self.subTest(python=py):
                r = subprocess.run([py, "-I", "-c", code, *paths], capture_output=True, text=True, timeout=120, check=False)
                self.assertEqual("", r.stdout.strip() + r.stderr.strip())

    def test_help_works_under_every_python_on_the_machine(self):
        for py in sorted(pythons()):
            for path in sorted(glob.glob(os.path.join(SCRIPTS, "h0-*.py"))):
                with self.subTest(python=py, script=os.path.basename(path)):
                    r = subprocess.run([py, "-I", path, "--help"], capture_output=True, text=True, timeout=60, check=False)
                    self.assertEqual(0, r.returncode, r.stderr[-500:])

    def test_every_shell_script_prints_its_header_on_help_and_does_nothing_else(self):
        for path in sorted(glob.glob(os.path.join(SCRIPTS, "*.sh"))):
            name = os.path.basename(path)
            with open(path, encoding="utf-8") as f:
                first = f.readlines()[1][2:].strip()
            for flag in ("--help", "-h"):
                with self.subTest(script=name, flag=flag), tempfile.TemporaryDirectory() as d:
                    env = {**os.environ, "HOME": d, "H0_CAP_SOFT": "1"}
                    r = subprocess.run(["bash", path, flag], cwd=d, env=env, capture_output=True, text=True, timeout=60, check=False)
                    self.assertEqual(0, r.returncode, r.stderr[-500:])
                    self.assertEqual(first, r.stdout.splitlines()[0])
                    self.assertIn(name, r.stdout)
                    self.assertNotIn("#", r.stdout.splitlines()[0])
                    self.assertEqual([], os.listdir(d))


if __name__ == "__main__":
    unittest.main()
