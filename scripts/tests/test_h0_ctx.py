import os
import subprocess
import tempfile
import unittest

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CTX_SH = os.path.join(SCRIPTS, "h0-ctx.sh")


class OptionalFilesCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.ctx = os.path.join(self.root, "_h0_context")
        os.makedirs(os.path.join(self.ctx, "project"))
        self.touch("project/profile.md")

    def tearDown(self):
        self.tmp.cleanup()

    def touch(self, rel):
        path = os.path.join(self.ctx, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("x\n")

    def ctx_lines(self, *args):
        r = subprocess.run([CTX_SH, *args], cwd=self.root, capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)

    def test_absent_files_print_zero(self):
        os.makedirs(os.path.join(self.ctx, "adr"))
        os.makedirs(os.path.join(self.ctx, "project", "review-rules"))
        out = self.ctx_lines()
        for key in ("HAS_REVIEW_RULES", "HAS_ADR", "HAS_GLOSSARY", "HAS_APP_MAP", "HAS_BEHAVIOUR"):
            self.assertEqual(out[key], "0", key)
        self.assertNotIn("HAS_WORK_GLOSSARY", out)
        self.assertNotIn("HAS_CORE", out)

    def test_present_files_print_one(self):
        for rel in ("project/review-rules/README.md", "adr/0001-x.md",
                    "project/glossary.md", "project/app-map.yaml", "project/behaviour/templates.yaml"):
            self.touch(rel)
        out = self.ctx_lines()
        for key in ("HAS_REVIEW_RULES", "HAS_ADR", "HAS_GLOSSARY", "HAS_APP_MAP", "HAS_BEHAVIOUR"):
            self.assertEqual(out[key], "1", key)

    def test_task_files_list_what_exists(self):
        out = self.ctx_lines("--create", "c-two", "--work", "feat")
        self.assertEqual((out["TASK_FILES"], out["HAS_MAILBOX"], out["HAS_WORDS"]), ("", "0", "0"))
        task = os.path.join("work", "feat", "tasks", "c-two")
        for rel in ("notes.md", "ledger.md"):
            self.touch(os.path.join(task, rel))
        self.touch("mailbox/c-two.jsonl")
        self.touch("project/words.md")
        out = self.ctx_lines("--change", "c-two")
        self.assertEqual((out["TASK_FILES"], out["HAS_MAILBOX"], out["HAS_WORDS"]), ("notes.md ledger.md", "1", "1"))

    def test_work_glossary_follows_the_work(self):
        out = self.ctx_lines("--create", "c-one", "--work", "feat")
        self.assertEqual(out["HAS_WORK_GLOSSARY"], "0")
        self.touch("work/feat/glossary.md")
        self.assertEqual(self.ctx_lines("--change", "c-one")["HAS_WORK_GLOSSARY"], "1")

    def test_core_follows_the_work(self):
        self.assertEqual(self.ctx_lines("--create", "c-one", "--work", "feat")["HAS_CORE"], "0")
        self.touch("work/feat/core.md")
        self.assertEqual(self.ctx_lines("--change", "c-one")["HAS_CORE"], "1")


IDEA_ROADMAP = """# Roadmap: mk

### T-01: Share

```yaml
id: T-01
kind: idea
issue: 41
status: todo
```

### T-02: Public

```yaml
id: T-02
issue: 42
change_id:
status: todo
```

### T-03: Browse

```yaml
id: T-03
outcome: authors see: shared templates
issue: 43
change_id: t03-browse
status: todo
```
"""


class IssueLookupCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        ctx = os.path.join(self.root, "_h0_context")
        os.makedirs(os.path.join(ctx, "project"))
        os.makedirs(os.path.join(ctx, "work", "mk", "tasks", "T-01"))
        with open(os.path.join(ctx, "work", "mk", "roadmap.md"), "w", encoding="utf-8") as f:
            f.write(IDEA_ROADMAP)

    def tearDown(self):
        self.tmp.cleanup()

    def lookup(self, issue):
        return subprocess.run([CTX_SH, "--issue", issue], cwd=self.root, capture_output=True, text=True, check=False)

    def test_an_entry_without_change_id_has_no_task(self):
        r = self.lookup("41")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertNotIn("CHANGE_ID=", r.stdout)
        self.assertIn("has no change_id", r.stderr)

    def test_an_entry_with_an_empty_change_id_has_no_task(self):
        r = self.lookup("42")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertNotIn("CHANGE_ID=", r.stdout)
        self.assertIn("has no change_id", r.stderr)

    def test_a_colon_in_an_entrys_outcome_does_not_break_the_lookup(self):
        r = self.lookup("43")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("CHANGE_ID=t03-browse", r.stdout)



class OutsideAProjectCase(unittest.TestCase):
    def test_a_bad_flag_is_named_before_the_missing_context(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([CTX_SH, "--bogus"], cwd=d, capture_output=True, text=True, check=False)
            self.assertEqual((r.returncode, r.stderr.strip()), (2, "unknown argument: --bogus"))
            r = subprocess.run([CTX_SH], cwd=d, capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 3)
            self.assertIn("no _h0_context found", r.stderr)

if __name__ == "__main__":
    unittest.main()
