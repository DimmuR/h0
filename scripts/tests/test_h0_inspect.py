import base64
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_inspect as hi

CLI = os.path.join(SCRIPTS, "h0-inspect.py")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def write(d, name, text):
    path = os.path.join(d, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def item(slug, severity, **kw):
    base = {
        "slug": slug, "short": f"short {slug}", "title": f"Title of {slug}", "severity": severity,
        "reach": {"actor_code": "member", "hard_code": "easy", "path": "Clicks Save twice."},
        "who": "Any member", "where": ["app/save.py:10"], "expected": "One save.", "facts": [], "tracked": [],
        "proof": {"what": "Two rows appear.", "tests": [], "logs": [], "shots": []},
    }
    base.update(kw)
    return base


def data(d, **meta):
    write(d, "evidence/test_save_twice.py", "def test_save_twice():\n    assert rows() == 1\n")
    write(d, "evidence/red.log", "E   assert 2 == 1\n")
    write(d, "evidence/out.txt", "POST /save 200\nPOST /save 200\n")
    with open(os.path.join(d, "evidence/shot.png"), "wb") as f:
        f.write(PNG)
    first = item("save-twice", "major", tracked=[{"ref": "#4321", "url": "https://example.test/4321", "text": "duplicate saves"}],
                 pre=True, worse="Now also reachable by {{ref:slow-list}}.", decision="question-1")
    first["proof"]["tests"] = [{"title": "Saving twice keeps one row", "means": "Expected 1 row, got 2.", "name": "test_save_twice.py",
                                "place": "app/tests/", "src": "evidence/test_save_twice.py", "red_src": "evidence/red.log"}]
    first["proof"]["logs"] = [{"title": "Two saves on the wire", "means": "Both requests succeed.", "src": "evidence/out.txt"}]
    first["proof"]["shots"] = [{"title": "Two rows in the list", "src": "evidence/shot.png"}]
    doc = {
        "meta": {"title": "Saving: issues found", "feature": "Saving", "branch": "main", "commit": "abc1234", "checked": "2026-11-25",
                 "ref_url": "https://example.test/issues/{n}", "forbidden": [r"\bsaving-\d+\b"], **meta},
        "severities": ["critical", "major", "minor"],
        "items": [item("slow-list", "minor"), first],
        "by_design": [item("no-undo", "minor", reason="Undo is out of scope (#1234).")],
        "decisions": [{"slug": "question-1", "question": "Should a second save wait?", "options": ["A wait", "B refuse"],
                       "rec": "A", "items": ["save-twice"], "facts": [], "logs": []}],
        "leads": [{"what": "Saves may also double on reconnect.", "settle": "Drop the socket mid-save."}],
    }
    path = write(d, "report-data.json", json.dumps(doc))
    return path


def run(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fn(*args)
    return code, out.getvalue()


class Render(unittest.TestCase):
    def test_page_holds_every_part_and_no_external_request(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run(hi.render, data(d))
            self.assertEqual(code, 0, out)
            with open(os.path.join(d, "report.html"), encoding="utf-8") as f:
                page = f.read()
            for text in ("Saving: issues found", "Title of save-twice", "Saving twice keeps one row", "Expected 1 row, got 2.",
                         "assert rows() == 1", "assert 2 == 1", "POST /save 200", "Two rows in the list", "data:image/",
                         "Worse with Saving", "Existed before Saving", "Should a second save wait?", "Saves may also double on reconnect.",
                         "Why it stays", '<a href="https://example.test/issues/1234">#1234</a>', "Failing output on <code>main</code>"):
                self.assertIn(text, page)
            self.assertIn('<a class="ref" href="#slow-list">#2 short slow-list</a>', page)
            self.assertLess(page.index('id="save-twice"'), page.index('id="slow-list"'))
            self.assertNotIn("<script src", page)
            self.assertNotIn("<link", page)

    def test_page_carries_the_shared_look_inline(self):
        with tempfile.TemporaryDirectory() as d:
            run(hi.render, data(d))
            with open(os.path.join(d, "report.html"), encoding="utf-8") as f:
                page = f.read()
            self.assertEqual(page.count("h0 pages: the shared look"), 1)
            self.assertNotIn('rel="stylesheet"', page)

    def test_check_names_codes_model_words_local_paths_and_missing_means(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d)
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            doc["items"][0]["facts"] = ["Raised as saving-3 by the Opus checker in /home/someone/run."]
            doc["items"][1]["proof"]["logs"][0]["means"] = ""
            doc["items"][1]["proof"]["tests"][0]["content"] = "token = 'sk-" + "a" * 24 + "'\n"
            write(d, "report-data.json", json.dumps(doc))
            code, out = run(hi.check, path)
            self.assertEqual(code, 1)
            for text in ("'saving-3'", "'Opus'", "'checker'", "local detail '/home/someone'", "without a Means line", "secret-like"):
                self.assertIn(text, out)

    def test_render_still_writes_the_page_but_exits_1_on_a_problem(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d, intro="Found by the validator.")
            code, out = run(hi.render, path)
            self.assertEqual(code, 1)
            self.assertIn("'validator'", out)
            self.assertTrue(os.path.exists(os.path.join(d, "report.html")))

    def test_impact_shows_hosted_count_self_hosted_and_what_we_lose(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d)
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            doc["items"][0]["impact"] = {
                "saas": {"applies": "yes", "lose": "Lists load slowly.",
                         "count": {"kind": "happened", "what": "slow lists", "query": "q1", "things": 7, "workspaces": 3,
                                   "users": 1, "as_of": "2026-12-01"}},
                "self": {"applies": "some", "lose": "Only big installs."}}
            write(d, "report-data.json", json.dumps(doc))
            code, out = run(hi.check, path)
            self.assertEqual(code, 1)
            self.assertIn("no impact in save-twice", out)
            doc["items"][1]["impact"] = {"saas": {"applies": "yes", "lose": "Rows double.",
                                                  "count": {"kind": "exposed", "what": "save forms", "query": "q2"}},
                                         "self": {"applies": "maybe", "lose": "Same."}}
            write(d, "report-data.json", json.dumps(doc))
            code, out = run(hi.check, path)
            self.assertIn("impact.self of save-twice needs applies", out)
            doc["items"][1]["impact"]["self"]["applies"] = "yes"
            write(d, "report-data.json", json.dumps(doc))
            code, out = run(hi.render, path)
            self.assertEqual(code, 0, out)
            with open(os.path.join(d, "report.html"), encoding="utf-8") as f:
                page = f.read()
            for text in ('class="colhead"', ">Hit 3 ws<", "7 · 3 workspaces · 1 user</b>", "as of 2026-12-01", ">Could hit ?<",
                         "Not counted yet (production query not run): save forms", "Lists load slowly.", "Only some setups are affected"):
                self.assertIn(text, page)


class Share(unittest.TestCase):
    def test_archive_has_page_readme_and_tests_at_their_repo_paths(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d, test_command="make test <path>")
            run(hi.render, path)
            code, out = run(hi.share, path)
            self.assertEqual(code, 0, out)
            zpath = os.path.join(d, "share", "saving-issues-2026-11-25.zip")
            with zipfile.ZipFile(zpath) as z:
                names = set(z.namelist())
                readme = z.read("saving-issues-2026-11-25/README.md").decode()
            self.assertIn("saving-issues-2026-11-25/report.html", names)
            self.assertIn("saving-issues-2026-11-25/tests/app/tests/test_save_twice.py", names)
            self.assertIn("| `app/tests/test_save_twice.py` | short save-twice |", readme)
            self.assertIn("make test <path>", readme)

    def test_refuses_a_local_path(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d, local=[r"\bstack-a\b"])
            write(d, "evidence/test_save_twice.py", "BASE = 'http://stack-a:8000'\n")
            run(hi.render, path)
            code, out = run(hi.share, path)
            self.assertEqual(code, 1)
            self.assertIn("refused: local detail 'stack-a' in", out)
            self.assertFalse(os.path.exists(os.path.join(d, "share")))

    def test_refuses_a_secret_or_local_path_after_a_word_ending_in_data(self):
        for log in ("request metadata: Bearer " + "a" * 40 + "\n", "metadata: written to /home/alice/app\n"):
            with self.subTest(log=log[:20]), tempfile.TemporaryDirectory() as d:
                path = data(d)
                write(d, "evidence/out.txt", log)
                run(hi.render, path)
                code, out = run(hi.share, path)
                self.assertEqual(code, 1, out)
                self.assertFalse(os.path.exists(os.path.join(d, "share")))


class Untrusted(unittest.TestCase):
    def edit(self, d, change):
        path = data(d)
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        change(doc)
        write(d, "report-data.json", json.dumps(doc))
        return path

    def test_a_slug_with_a_quote_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.edit(d, lambda doc: doc["items"][0].update(slug='x" onmouseover="alert(1)'))
            with self.assertRaises(SystemExit) as e:
                hi.render(path)
            self.assertIn("is not a slug", str(e.exception))
            self.assertFalse(os.path.exists(os.path.join(d, "report.html")))

    def test_a_test_place_with_dotdot_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.edit(d, lambda doc: doc["items"][1]["proof"]["tests"][0].update(place="app/../../etc/"))
            with self.assertRaises(SystemExit) as e:
                hi.share(path)
            self.assertIn("without '..'", str(e.exception))
            self.assertFalse(os.path.exists(os.path.join(d, "share")))

    def test_an_evidence_file_outside_the_run_is_refused(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other:
            secret = write(other, "secret.txt", "x\n")
            path = self.edit(d, lambda doc: doc["items"][1]["proof"]["logs"][0].update(src=secret))
            with self.assertRaises(SystemExit) as e:
                hi.render(path)
            self.assertIn("is outside", str(e.exception))
            run(hi.render, path, None, os.path.commonpath([d, other]))
            self.assertTrue(os.path.exists(os.path.join(d, "report.html")))

    def test_a_storage_key_that_leaves_the_script_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d, storage_key="x</script><script>alert(1)//")
            with self.assertRaises(SystemExit) as e:
                hi.render(path)
            self.assertIn("storage_key", str(e.exception))

    def test_numbers_in_the_data_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            def change(doc):
                doc["items"][0]["n"] = '"><img src=x onerror=alert(1)>'
                doc["decisions"][0]["n"] = "<b>9</b>"
            path = self.edit(d, change)
            run(hi.render, path)
            with open(os.path.join(d, "report.html"), encoding="utf-8") as f:
                page = f.read()
            self.assertNotIn("onerror", page)
            self.assertNotIn("<b>9</b>", page)
            self.assertIn('<span class="num">Q1</span>', page)

    def test_a_link_that_is_not_http_is_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.edit(d, lambda doc: doc["items"][1]["tracked"][0].update(url="javascript:alert(1)"))
            run(hi.render, path)
            with open(os.path.join(d, "report.html"), encoding="utf-8") as f:
                self.assertNotIn("javascript:", f.read())


class Usage(unittest.TestCase):
    def reading(self, d, weekly, fable=None):
        doc = {"at": "x", "weekly": {"percent": weekly}, "models": {} if fable is None else {"Fable": {"percent": fable}}}
        return write(d, f"reading-{weekly}-{fable}.json", json.dumps(doc))

    def test_gate_goes_stops_at_a_limit_and_says_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, "limits.json", json.dumps({"weekly": 80, "models": {"Fable": 50}}))
            self.assertEqual(run(hi.gate, d, "hunt", self.reading(d, 60, 10))[0], 0)
            code, out = run(hi.gate, d, "deep", self.reading(d, 70, 50))
            self.assertEqual(code, 4)
            self.assertIn("Fable 50% ≥ limit 50%", out)
            code, out = run(hi.gate, d, "leads", self.reading(d, 71))
            self.assertEqual(code, 3)
            self.assertIn("no reading for Fable", out)
            with open(os.path.join(d, "usage.jsonl"), encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            self.assertEqual([r["verdict"] for r in rows], ["go", "stop", "unknown"])

    def test_notes_show_what_each_stage_used_and_its_agents_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            run(hi.gate, d, "hunt", self.reading(d, 60, 10))
            run(hi.gate, d, "validate", self.reading(d, 63, 12))
            run(hi.agent, d, "hunt", "engine", 300000, "30")
            run(hi.agent, d, "hunt", "triggers", 200000)
            run(hi.agent, d, "report", "report", 90000)
            code, out = run(hi.notes, d)
            self.assertEqual(code, 0)
            self.assertIn("| hunt | 60% | +3 | 10% / +2 | 2 | 500,000 |", out)
            self.assertIn("| validate | 63% | (last reading) | 12% / - | 0 | 0 |", out)
            self.assertIn("| report | no reading | unknown | - | 1 | 90,000 |", out)

    def test_command_line_runs(self):
        with tempfile.TemporaryDirectory() as d:
            path = data(d)
            r = subprocess.run([sys.executable, "-W", "error::ResourceWarning", CLI, "render", path], capture_output=True, text=True, check=False)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
