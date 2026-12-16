import os
import sys
import tempfile
import unittest

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import h0_page
import h0_today_page

MARK = "h0 pages: the shared look"


class SharedLook(unittest.TestCase):
    def assert_whole(self, html):
        self.assertIn(MARK, html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertEqual(1, html.count(MARK))

    def test_style_puts_the_base_before_the_page_rules(self):
        out = h0_page.style(".mine { color: red; }")
        self.assertTrue(out.startswith("<style>"))
        self.assertLess(out.index(MARK), out.index(".mine"))

    def test_the_day_page_carries_the_base(self):
        with tempfile.TemporaryDirectory() as d:
            with open(h0_today_page.write_index(d), encoding="utf-8") as f:
                self.assert_whole(f.read())


if __name__ == "__main__":
    unittest.main()
