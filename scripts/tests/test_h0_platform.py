import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_platform as hp

CAP = os.path.join(SCRIPTS, "cap.sh")


class Platform(unittest.TestCase):
    def test_a_script_without_pyyaml_says_how_to_install_it_instead_of_a_traceback(self):
        for script, args in (("h0-queue.py", ["list"]), ("h0-appmap.py", ["check"])):
            code = ("import runpy,sys; sys.modules['yaml'] = None; sys.path.insert(0, sys.argv[1]); "
                    "sys.argv = sys.argv[2:]; runpy.run_path(sys.argv[0], run_name='__main__')")
            r = subprocess.run([sys.executable, "-I", "-c", code, SCRIPTS, os.path.join(SCRIPTS, script), *args],
                               capture_output=True, text=True, check=False)
            self.assertEqual(1, r.returncode, script)
            self.assertNotIn("Traceback", r.stderr, script)
            self.assertIn(f"pyyaml is missing for {sys.executable}", r.stderr, script)
            self.assertIn(f"{sys.executable} -m pip install pyyaml", r.stderr, script)

    def test_this_process_is_listed_with_its_folder(self):
        me = [p for p in hp.procs() if p[0] == os.getpid()]
        self.assertEqual(1, len(me))
        self.assertEqual(os.path.realpath(os.getcwd()), os.path.realpath(hp.proc_cwd(os.getpid())))
        self.assertTrue(hp.alive(os.getpid()))
        self.assertGreater(hp.available_gb(), 0)

    def test_a_process_start_time_is_known_until_it_is_gone(self):
        before = time.time()
        p = subprocess.Popen(["sleep", "60"])
        self.assertLessEqual(abs(hp.started(p.pid) - before), 2)
        p.kill()
        p.wait()
        self.assertIsNone(hp.started(p.pid))

    def test_a_process_start_mark_holds_when_the_clock_steps_and_is_gone_with_it(self):
        p = subprocess.Popen(["sleep", "60"])
        mark = hp.start_mark(p.pid)
        self.assertTrue(mark)
        real = time.time
        with mock.patch.object(hp.time, "time", lambda: real() + 3600):
            self.assertEqual(mark, hp.start_mark(p.pid))
            self.assertTrue(hp.same_process(p.pid, mark, real()))
        p.kill()
        p.wait()
        self.assertIsNone(hp.start_mark(p.pid))

    def test_sizes(self):
        self.assertEqual(8 * 1024 ** 3, hp.parse_size("8G"))
        self.assertEqual(512 * 1024 ** 2, hp.parse_size("512M"))
        with self.assertRaises(ValueError):
            hp.parse_size("lots")


class SoftCap(unittest.TestCase):
    def cap(self, *cmd, **env):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "cap.log")
            e = dict(os.environ, H0_CAP_SOFT="1", H0_CAP_LOG=log, **env)
            r = subprocess.run([CAP, "-C", tmp, *cmd], env=e, capture_output=True, text=True, check=False)
            with open(log, encoding="utf-8") as f:
                return r.returncode, f.read()

    def test_over_the_cap_the_group_is_killed(self):
        rc, log = self.cap(sys.executable, "-c", "import time; x = bytearray(300 * 1024 * 1024); time.sleep(5)",
                           H0_CAP_MEM="100M")
        self.assertEqual(137, rc)
        self.assertIn("[soft cap]", log)

    def test_timeout_and_exit_codes(self):
        self.assertEqual(124, self.cap("sleep", "10", H0_CAP_TIMEOUT="1")[0])
        self.assertEqual(3, self.cap("bash", "-c", "exit 3")[0])

    def test_stopping_the_soft_cap_stops_the_command(self):
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig), tempfile.TemporaryDirectory() as tmp:
                pidf = os.path.join(tmp, "pid")
                p = subprocess.Popen([CAP, "bash", "-c", f"echo $$ > {pidf}.tmp; mv {pidf}.tmp {pidf}; exec sleep 60"],
                                     env=dict(os.environ, H0_CAP_SOFT="1", H0_CAP_LOG="/dev/null"))
                while not os.path.exists(pidf):
                    time.sleep(0.1)
                with open(pidf, encoding="utf-8") as f:
                    pid = int(f.read())
                p.send_signal(sig)
                self.assertEqual(128 + sig, p.wait(timeout=10))
                time.sleep(0.5)
                state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True,
                                       check=False).stdout.strip()
                if state and not state.startswith("Z"):
                    os.kill(pid, signal.SIGKILL)
                self.assertFalse(state and not state.startswith("Z"), "the command runs on without cap or timeout")


if __name__ == "__main__":
    unittest.main()
