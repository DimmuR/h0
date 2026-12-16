import os
import sys
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_helpers as hh


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Helpers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctx = self.tmp.name
        lib = hh.helpers_dir(self.ctx)
        write(os.path.join(lib, "app.mjs"), "export async function login(page) {}\nexport function makeTemplate() {}\n"
                                            "export const pick = async (x) => x\n")
        write(os.path.join(lib, "started"), "2000-01-01\n")
        run = os.path.join(self.ctx, "work", "w", "tasks", "t", "runs", "r1", "ui")
        write(os.path.join(run, "own.mjs"), "async function login(p) {}\nconst runJob = async (id) => id\nfunction step() {}\n")
        write(os.path.join(run, "uses.mjs"), "import * as app from '../../helpers/app.mjs'\nawait app.makeTemplate()\n")
        write(os.path.join(run, "node_modules", "x.js"), "function login() {}\n")

    def test_audit_counts_helpers_a_run_wrote_itself(self):
        r = hh.audit(self.ctx)
        self.assertEqual("2000-01-01", r["since"])
        self.assertEqual(["login", "makeTemplate", "pick"], r["library"])
        self.assertEqual([{"file": "work/w/tasks/t/runs/r1/ui/own.mjs", "helpers": ["login", "runJob"]}], r["files"])
        self.assertEqual(2, r["count"])

    def test_a_wrapper_around_the_library_and_a_project_test_are_not_re_writes(self):
        run = os.path.join(self.ctx, "work", "w", "tasks", "t", "runs", "r1", "ui")
        write(os.path.join(run, "wrap.mjs"), "import * as app from '../helpers/app.mjs'\n"
                                             "const login = (p) => app.login(p, 'demo')\n")
        write(os.path.join(run, "modal.spec.js"), "async function open() {}\n")
        self.assertEqual(["work/w/tasks/t/runs/r1/ui/own.mjs"], [f["file"] for f in hh.audit(self.ctx)["files"]])

    def test_check_names_each_re_written_helper_in_the_given_folders(self):
        run = os.path.join(self.ctx, "work", "w", "tasks", "t", "runs", "r1")
        fails = hh.run_fails(self.ctx, [run])
        self.assertEqual(1, len(fails))
        self.assertIn("own.mjs defines login, runJob: import them", fails[0])
        self.assertEqual([], hh.run_fails(self.ctx, [run], since="2999-01-01T00:00:00"))

    def test_unused_lists_exports_no_recent_script_names(self):
        self.assertEqual(["login", "pick"], hh.unused(self.ctx))

    def test_selftest_without_one_says_so(self):
        self.assertEqual(3, hh.selftest(self.ctx, "http://fe", "http://be"))


if __name__ == "__main__":
    unittest.main()
