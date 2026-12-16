import json
import os
import shutil
import subprocess
import tempfile
import unittest

import closed_files  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(os.path.join(HERE, "..", "video", "lib.js"))
CHROME = os.environ.get("H0_TEST_CHROME", "/usr/bin/google-chrome")

WORDS = """
const V = require(process.argv[1]);
console.log(JSON.stringify(JSON.parse(process.argv[2]).map((t) => V.unnatural(t, JSON.parse(process.argv[3])).map((h) => h.word))));
"""

SHOT = """
const V = require(process.argv[1]);
(async () => {
  V.config({ out: process.argv[2], chrome: process.argv[3] });
  const s = await V.start({ record: false });
  const out = {};
  for (const [name, html] of [["ok", "<h1>Customer feedback</h1><p>Ana Kowalska, 3 open requests</p>"],
                              ["bad", "<h1>h0 proof recorded</h1><p>row 9a09220b7f</p>"]]) {
    await s.page.setContent(html);
    try { await V.shot(s.page, name); out[name] = "saved"; } catch (e) { out[name] = e.message; }
  }
  await s.browser.close();
  console.log(JSON.stringify(out));
})();
"""

FAKE_PLAYWRIGHT = """
const fs = require('fs'), path = require('path');
function page(ctx) {
  let body = '';
  return {
    setContent: async (h) => { body = h.replace(/<[^>]+>/g, ' '); },
    evaluate: async () => body,
    screenshot: async ({ path: p }) => fs.writeFileSync(p, 'PNG'),
    url: () => 'http://localhost:3000/x',
    on: () => {},
    video: () => (ctx.rec ? { path: async () => ctx.rec } : null),
  };
}
exports.chromium = { launch: async () => ({
  newContext: async (o = {}) => {
    const ctx = { rec: null, addInitScript: async () => {}, close: async () => {} };
    if (o.recordVideo) {
      fs.mkdirSync(o.recordVideo.dir, { recursive: true });
      ctx.rec = path.join(o.recordVideo.dir, 'pw-' + process.pid + '.webm');
      fs.writeFileSync(ctx.rec, 'NEW TAKE');
    }
    ctx.newPage = async () => page(ctx);
    return ctx;
  },
  close: async () => {},
}) };
"""

REFUSED = """
const V = require(process.argv[1]); const fs = require('fs'); const out = process.argv[2] + '/';
(async () => {
  V.config({ out });
  const res = {};
  let s = await V.start({ record: false });
  await s.page.setContent('<h1>h0 proof recorded</h1>');
  try { await V.shot(s.page, 'bad'); } catch (e) { res.shot = e.message; }
  await s.browser.close();
  fs.mkdirSync(out + 'raw', { recursive: true });
  fs.writeFileSync(out + 'raw/demo.webm', 'GOOD TAKE');
  s = await V.start({ record: true });
  await s.page.setContent('<p>test1 row</p>');
  try { await V.finish(s, 'demo'); } catch (e) { res.finish = e.message; }
  res.files = fs.readdirSync(out, { recursive: true }).sort();
  res.take = fs.readFileSync(out + 'raw/demo.webm', 'utf8');
  console.log(JSON.stringify(res));
})();
"""


def node():
    return shutil.which("node")


def playwright_path():
    path = os.environ.get("H0_TEST_NODE_PATH")
    if not path or not node() or not os.path.exists(CHROME):
        return None
    ok = subprocess.run(["node", "-e", "require.resolve('playwright')"], env={**os.environ, "NODE_PATH": path},
                        capture_output=True, check=False)
    return path if ok.returncode == 0 else None


class OnScreenWords(unittest.TestCase):
    def words(self, texts, allow=()):
        if not node():
            self.skipTest("needs node")
        r = subprocess.run(["node", "-e", WORDS, "--", LIB, json.dumps(texts), json.dumps(list(allow))],
                           capture_output=True, text=True, check=True)
        return json.loads(r.stdout)

    def test_tool_and_test_words_are_caught(self):
        found = self.words(["h0 proof recorded", "h0 page", "Lorem ipsum dolor", "test1 row",
                            "commit 9a09220b7f", "run 2026-11-22-004044"])
        self.assertEqual(found, [["h0", "proof"], ["h0"], ["Lorem"], ["test1"], ["9a09220b7f"], ["2026-11-22-004044"]])

    def test_natural_product_text_passes(self):
        found = self.words(["A/B testing plan", "Bar chart", "Customer feedback", "Ana Kowalska",
                            "Test connection", "Rating variants", "2026-11-22", "Row 12 of 340"])
        self.assertEqual(found, [[]] * 8)

    def test_allow_list_skips_text_the_product_shows(self):
        self.assertEqual(self.words(["Proof of purchase"], allow=["Proof of purchase"]), [[]])


class Screenshot(unittest.TestCase):
    def test_shot_refuses_a_page_with_unnatural_text(self):
        path = playwright_path()
        if not path:
            self.skipTest("set H0_TEST_NODE_PATH to a node_modules with playwright (and have Chrome) to run it")
        with tempfile.TemporaryDirectory() as out:
            r = subprocess.run(["node", "-e", SHOT, "--", LIB, out, CHROME], env={**os.environ, "NODE_PATH": path},
                               capture_output=True, text=True, check=True, timeout=120)
            res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(res["ok"], "saved")
        self.assertIn("does not read like a real person's work", res["bad"])
        self.assertIn('"h0"', res["bad"])


class RefusedTake(unittest.TestCase):
    def run_refused(self):
        if not node():
            self.skipTest("needs node")
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "node_modules", "playwright")
            os.makedirs(fake)
            with open(os.path.join(fake, "index.js"), "w", encoding="utf-8") as f:
                f.write(FAKE_PLAYWRIGHT)
            out = os.path.join(tmp, "out")
            os.makedirs(out)
            r = subprocess.run(["node", "-e", REFUSED, "--", LIB, out],
                               env={**os.environ, "NODE_PATH": os.path.join(tmp, "node_modules")},
                               capture_output=True, text=True, check=True, timeout=60)
            return json.loads(r.stdout.strip().splitlines()[-1])

    def test_refused_screenshot_leaves_no_image(self):
        res = self.run_refused()
        self.assertIn("does not read like a real person's work", res["shot"])
        self.assertNotIn("frames/bad.png", res["files"])

    def test_refused_retake_keeps_the_earlier_take_and_no_raw_video(self):
        res = self.run_refused()
        self.assertIn("does not read like a real person's work", res["finish"])
        self.assertEqual(res["take"], "GOOD TAKE")
        self.assertEqual([f for f in res["files"] if f.startswith("raw/")], ["raw/demo.webm"])


if __name__ == "__main__":
    unittest.main()
