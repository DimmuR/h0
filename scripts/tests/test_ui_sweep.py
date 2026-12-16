import json
import os
import shutil
import subprocess
import unittest

import closed_files  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
SWEEP = os.path.join(HERE, "..", "..", "templates", "ui-sweep.js")
PAGE = os.path.join(HERE, "fixtures", "ui-sweep.html")
CHROME = os.environ.get("H0_TEST_CHROME", "/usr/bin/google-chrome")
RUN = """
const { chromium } = require("playwright");
(async () => {
  const browser = await chromium.launch({ executablePath: process.argv[1], ignoreDefaultArgs: ["--hide-scrollbars"] });
  const page = await browser.newPage({ viewport: { width: 1280, height: 600 } });
  await page.goto("file://" + process.argv[2]);
  const found = await page.evaluate(require("fs").readFileSync(process.argv[3], "utf8"));
  console.log(JSON.stringify(found));
  await browser.close();
})();
"""


def playwright_path():
    path = os.environ.get("H0_TEST_NODE_PATH")
    if not path or not shutil.which("node") or not os.path.exists(CHROME):
        return None
    ok = subprocess.run(["node", "-e", "require.resolve('playwright')"], env={**os.environ, "NODE_PATH": path},
                        capture_output=True, check=False)
    return path if ok.returncode == 0 else None


class UiSweep(unittest.TestCase):
    def test_finds_the_three_defects_and_not_their_fixed_versions(self):
        path = playwright_path()
        if not path:
            self.skipTest("set H0_TEST_NODE_PATH to a node_modules with playwright (and have Chrome) to run it")
        r = subprocess.run(["node", "-e", RUN, "--", CHROME, os.path.abspath(PAGE), os.path.abspath(SWEEP)],
                           env={**os.environ, "NODE_PATH": path}, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        found = {(f["kind"], f["selector"].split(" > ")[-1]) for f in json.loads(r.stdout)}
        self.assertIn(("sideways-scroll", "div.picker"), found)
        self.assertIn(("double-border", "div.row"), found)
        self.assertIn(("cut-text", "div.label"), found)
        self.assertNotIn(("cut-text", "div.ok-label"), found)
        self.assertEqual(1, sum(1 for k, _ in found if k == "double-border"))


if __name__ == "__main__":
    unittest.main()
