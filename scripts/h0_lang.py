"""The words of h0's pages per language: templates/lang/<code>.json, picked by the profile's `language:`.

A language file:
    {"plural": "<rule>", "number": {"group": ",", "decimal": "."},
     "tokens": {"million": "{}M", "thousand": "{}k"},
     "<section>": {"<key>": "<text with {fields}>" | {<forms>} | {<nested keys>}}}
A text that changes with a count is a dict of CLDR plural forms ("one", "few", "many", "other"; plus "none"
for a count of 0 when that reads differently). PLURAL names the rules; a language without one uses "one"
and "other". A key missing from a language falls back to English. A new language is one file: copy
en.json, translate it, name its plural rule (add the rule here when it is new).
"""

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LANG_DIR = os.path.join(os.path.dirname(HERE), "templates", "lang")
FORMS = ("one", "few", "many", "other", "none")
PLURAL = {
    "one-other": lambda n: "one" if n == 1 else "other",
    "pl": lambda n: "one" if n == 1 else "few" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "many",
}


def available():
    """The language codes h0 has a words file for, sorted."""
    return sorted(f[:-5] for f in os.listdir(LANG_DIR) if f.endswith(".json"))


def code_of(ctx):
    """The profile's `language:` when h0 has words for it, else English."""
    try:
        with open(os.path.join(ctx, "project", "profile.md"), encoding="utf-8") as f:
            prof = f.read()
    except OSError:
        return "en"
    m = re.search(r"^\s*language:\s*[\"']?([A-Za-z]{2})\b", prof, re.M)
    code = m.group(1).lower() if m else "en"
    return code if code in available() else "en"


def _load(code):
    with open(os.path.join(LANG_DIR, f"{code}.json"), encoding="utf-8") as f:
        return json.load(f)


def _merge(base, over):
    """base with over laid on top, section by section; a plural-forms dict is replaced whole, not merged."""
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict) and not set(base[k]) <= set(FORMS):
            out[k] = _merge(base[k], v)
        else:
            out[k] = v
    return out


def is_forms(v):
    """Whether v is a dict of plural forms rather than a section."""
    return isinstance(v, dict) and bool(v) and set(v) <= set(FORMS)


class Lang:
    """Lang(code)[section] -> Words; numbers and token counts in the language's style."""

    def __init__(self, code="en"):
        self.code = code if code in available() else "en"
        data = _load("en")
        if self.code != "en":
            data = _merge(data, _load(self.code))
        self.data = data
        self.rule = PLURAL.get(data.get("plural"), PLURAL["one-other"])

    def __getitem__(self, section):
        return Words(self, self.data[section])

    def form(self, forms, n):
        """The text among forms that fits the count n in this language; "none" for 0 when the forms have it."""
        if n == 0 and "none" in forms:
            return forms["none"]
        cat = self.rule(n)
        return forms.get(cat) or forms.get("other") or forms.get("many") or next(iter(forms.values()))

    def num(self, x, digits=1):
        """x with the given decimals and the language's group and decimal marks."""
        num = self.data["number"]
        s = f"{x:,.{digits}f}"
        return s.replace(",", "\0").replace(".", num["decimal"]).replace("\0", num["group"])

    def tokens(self, t):
        """A token count in short form ("1.2M", "350k" in English); "?" for None."""
        if t is None:
            return "?"
        tk = self.data["tokens"]
        return tk["million"].format(self.num(t / 1e6)) if t >= 1e6 else tk["thousand"].format(f"{t / 1e3:.0f}")


class Words:
    """One section: w("key", **fields) formats a text; w.n("key", n, **fields) picks its plural form;
    w["key"] gives the raw value (a nested section comes back as Words)."""

    def __init__(self, lang, data):
        self.lang, self.data = lang, data

    def __getitem__(self, key):
        v = self.data[key]
        return Words(self.lang, v) if isinstance(v, dict) and not is_forms(v) else v

    def get(self, key, default=None):
        return self[key] if key in self.data else default

    def __contains__(self, key):
        return key in self.data

    def __call__(self, key, **kw):
        return self.data[key].format(**kw)

    def n(self, key, n, **kw):
        """The key's text in the plural form for n, formatted with n and the fields."""
        v = self.data[key]
        text = self.lang.form(v, n) if is_forms(v) else v
        return text.format(n=n, **kw)
