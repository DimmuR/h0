"""The shared look of every HTML page h0 writes: templates/page.css, inlined so a page is one file
that keeps its styles when shared alone. A page adds only its own rules after the base.

    h0_page.style(page_css)   "<style>…</style>": the base, then the page's own rules
    h0_page.css(page_css)     the same without the tag, for a page that builds its own <style>
"""

import functools
import os

BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "page.css")


@functools.cache
def base():
    """The text of templates/page.css, read once."""
    with open(BASE, encoding="utf-8") as f:
        return f.read()


def css(page_css=""):
    """The base styles followed by the page's own rules."""
    return base() + "\n" + (page_css or "")


def style(page_css=""):
    """The base and the page's own rules in one <style> tag."""
    return f"<style>\n{css(page_css)}\n</style>"
