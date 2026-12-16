import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import h0_lang


def keys(d, path=""):
    out = set()
    for k, v in d.items():
        if isinstance(v, dict) and not h0_lang.is_forms(v):
            out |= keys(v, f"{path}{k}.")
        else:
            out.add(path + k)
    return out


class Lang(unittest.TestCase):
    def test_every_language_has_only_english_keys_and_its_plural_forms(self):
        en = h0_lang.Lang("en").data
        for code in h0_lang.available():
            data = h0_lang._load(code)
            self.assertIn(data.get("plural"), h0_lang.PLURAL, code)
            self.assertLessEqual(keys(data), keys(en) | {"plural"}, code)
            rule = h0_lang.PLURAL[data["plural"]]
            need = {rule(n) for n in range(0, 200)}
            for section in ("report", "roadmap"):
                for k, v in data.get(section, {}).items():
                    if h0_lang.is_forms(v):
                        self.assertLessEqual(need, set(v), f"{code} {section}.{k}")

    def test_profile_picks_the_language_unknown_ones_fall_back_to_english(self):
        with tempfile.TemporaryDirectory() as ctx:
            self.assertEqual("en", h0_lang.code_of(ctx))
            os.makedirs(os.path.join(ctx, "project"))
            for line, want in (("language: pl  # what the user reads", "pl"), ('language: "PL"', "pl"),
                               ("language: xx", "en"), ("default_base: origin/main", "en")):
                with open(os.path.join(ctx, "project", "profile.md"), "w", encoding="utf-8") as f:
                    f.write(line + "\n")
                self.assertEqual(want, h0_lang.code_of(ctx), line)

    def test_numbers_and_plurals(self):
        pl, en = h0_lang.Lang("pl"), h0_lang.Lang("en")
        self.assertEqual(("1 234,5", "1,234.5"), (pl.num(1234.5), en.num(1234.5)))
        self.assertEqual(("2,5 mln", "2.5M", "40k"), (pl.tokens(2.5e6), en.tokens(2.5e6), en.tokens(40e3)))
        self.assertEqual(["krok", "kroki", "kroków", "kroków", "kroki"],
                         [pl["report"].n("st", n) for n in (1, 2, 5, 12, 22)])
        self.assertEqual("steps", en["report"].n("st", 3))


if __name__ == "__main__":
    unittest.main()
