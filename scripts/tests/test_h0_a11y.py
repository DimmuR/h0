import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import closed_files  # noqa: F401

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_a11y as a

CLI = os.path.join(SCRIPTS, "h0-a11y.py")


def finding(key, criteria, severity="serious", effort="small", proof="evidence/p.png"):
    return {"key": key, "step": 1, "component": key.split(":")[0], "criteria": criteria, "severity": severity,
            "who": "keyboard-only users", "summary": f"{key} broken", "verified": "keyboard",
            "proof": [proof], "effort": effort}


def flow(slug, findings, checked=(), na=None, usage="daily", public=False):
    return {"flow": slug, "title": slug.title(), "area": "portfolio", "usage": usage, "public": public,
            "steps": ["one"], "checked": list(checked), "not_applicable": na or {}, "findings": findings}


class A11yCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_dir(self, name, flows):
        run = self.root / name
        (run / "flows").mkdir(parents=True)
        (run / "evidence").mkdir()
        (run / "evidence" / "p.png").write_bytes(b"")
        for fl in flows:
            (run / "flows" / f"{fl['flow']}.json").write_text(json.dumps(fl), encoding="utf-8")
        return run

    def test_check_names_each_problem(self):
        bad = finding("menu:2.1.1:x", ["9.9.9"], severity="awful", proof="evidence/missing.png")
        run = self.run_dir("r", [flow("grid", [bad], usage="sometimes")])
        out = "\n".join(a.problems(run))
        for part in ("usage must be", "unknown criterion 9.9.9", "severity must be", "proof evidence/missing.png"):
            self.assertIn(part, out)

    def test_cli_check_ok_and_rollup_writes_reports(self):
        run = self.run_dir("r", [flow("grid", [finding("cell:2.1.1:edit", ["2.1.1"])], checked=["1.1.1"])])
        ok = subprocess.run([sys.executable, "-I", "-W", "error::ResourceWarning", CLI, "check", str(run)], check=False,
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        subprocess.run([sys.executable, "-I", CLI, "rollup", str(run)], check=True, capture_output=True)
        for name in ("acr.md", "flows.md", "items.md", "rollup.json", "report.html"):
            self.assertTrue((run / name).exists(), name)

    def test_criterion_status_follows_flows(self):
        run = self.run_dir("r", [
            flow("grid", [finding("cell:2.1.1:edit", ["2.1.1"], severity="blocker")],
                 checked=["1.1.1", "2.4.7"], na={"1.2.1": "no media"}),
            flow("form", [finding("field:2.4.7:focus", ["2.4.7"], severity="minor")], checked=["1.1.1"]),
        ])
        st = {c["id"]: c["status"] for c in a.rollup(run)["criteria"]}
        self.assertEqual(st["1.1.1"], "Supports")
        self.assertEqual(st["2.1.1"], "Does Not Support")
        self.assertEqual(st["2.4.7"], "Partially Supports")
        self.assertEqual(st["1.2.1"], "Not Applicable")
        self.assertEqual(st["1.4.3"], "Not Evaluated")
        self.assertNotIn("12.1.1", st)

    def test_same_key_in_two_flows_is_one_item(self):
        shared = "dropdown:4.1.2:no-name"
        run = self.run_dir("r", [
            flow("grid", [finding(shared, ["4.1.2"], severity="moderate")], public=True),
            flow("form", [finding(shared, ["4.1.2"], severity="blocker", effort="medium")], usage="rare"),
        ])
        items = a.rollup(run)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["flows"], ["form", "grid"])
        self.assertEqual((items[0]["severity"], items[0]["effort"]), ("blocker", "medium"))
        self.assertEqual(items[0]["impact"], 2 * 3 * 2 + 8 * 1)
        page = (run / "report.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<details"), 1)
        self.assertIn('<img src="evidence/p.png"', page)
        self.assertIn("can't finish: Form", page)

    def test_page_carries_the_shared_look_inline(self):
        run = self.run_dir("r", [flow("grid", [finding("dropdown:4.1.2:no-name", ["4.1.2"])])])
        a.rollup(run)
        page = (run / "report.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("h0 pages: the shared look"), 1)
        self.assertNotIn('rel="stylesheet"', page)

    def test_design_value_and_reason_are_checked(self):
        odd = {**finding("menu:2.1.1:x", ["2.1.1"]), "design": "perhaps"}
        bare = {**finding("menu:2.4.7:y", ["2.4.7"]), "design": "likely"}
        out = "\n".join(a.problems(self.run_dir("r", [flow("grid", [odd, bare])])))
        self.assertIn("design must be one of none, maybe, likely", out)
        self.assertIn("design likely needs design_why", out)

    def test_item_takes_the_strongest_design_call(self):
        key = "grid:2.1.1:keys"
        run = self.run_dir("r", [
            flow("grid", [{**finding(key, ["2.1.1"]), "design": "maybe", "design_why": "focus ring"}]),
            flow("form", [{**finding(key, ["2.1.1"]), "design": "likely", "design_why": "Enter <edits> cells"}]),
            flow("menu", [finding("menu:4.1.2:name", ["4.1.2"])]),
        ])
        items = {i["key"]: i for i in a.rollup(run)["items"]}
        self.assertEqual((items[key]["design"], items[key]["design_why"]), ("likely", "Enter <edits> cells"))
        self.assertEqual(items["menu:4.1.2:name"]["design"], "none")
        self.assertIn("| likely: Enter <edits> cells |", (run / "items.md").read_text(encoding="utf-8"))
        page = (run / "report.html").read_text(encoding="utf-8")
        self.assertIn("design call likely", page)
        self.assertIn("Enter &lt;edits&gt; cells", page)
        self.assertEqual(page.count("design call"), 1)

    def test_diff_counts_fixed_only_in_checked_flows(self):
        old = self.run_dir("old", [
            flow("grid", [finding("cell:2.1.1:edit", ["2.1.1"]), finding("menu:4.1.2:name", ["4.1.2"], severity="minor")]),
            flow("form", [finding("field:3.3.1:error", ["3.3.1"])]),
        ])
        new = self.run_dir("new", [
            flow("grid", [finding("menu:4.1.2:name", ["4.1.2"], severity="serious"),
                          finding("toast:4.1.3:silent", ["4.1.3"])], checked=["2.1.1"]),
        ])
        a.rollup(old)
        a.rollup(new)
        counts = a.diff(old, new)
        self.assertEqual((counts["fixed"], counts["new"], counts["worse"], counts["better"]), (1, 1, 1, 0))
        text = (new / "diff.md").read_text(encoding="utf-8")
        self.assertIn("cell:2.1.1:edit", text)
        self.assertNotIn("field:3.3.1:error", text)

    def test_diff_does_not_count_fixed_when_its_criterion_was_not_checked_again(self):
        old = self.run_dir("old", [flow("grid", [finding("button:1.4.3:contrast", ["1.4.3"])], checked=["2.1.1"])])
        new = self.run_dir("new", [flow("grid", [], checked=["2.1.1"])])
        a.rollup(old)
        a.rollup(new)
        self.assertEqual(a.diff(old, new)["fixed"], 0)
        self.assertNotIn("button:1.4.3:contrast", (new / "diff.md").read_text(encoding="utf-8"))


class CatalogueCase(unittest.TestCase):
    def test_catalogue_is_wcag22_a_aa_plus_en(self):
        rows = a.load_catalogue()
        wcag = [r for r in rows if r["standard"] == "WCAG 2.2"]
        self.assertEqual(len(wcag), 56)
        self.assertNotIn("AAA", {r["level"] for r in wcag})
        self.assertTrue(any(r["id"] == "11.8.2" for r in rows))
        self.assertEqual(len({r["id"] for r in rows}), len(rows))


if __name__ == "__main__":
    unittest.main()
