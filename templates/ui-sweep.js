// h0 UI sweep: run in the page (page.evaluate) on each open state of a screen, menu or modal.
// Returns [{kind, selector, detail}] for three layout defects a reviewer rarely sees in a
// screenshot: a scrollbar inside a small container, a double border at the end of a list,
// and text cut off without an ellipsis. Run it with classic scrollbars (Chromium launched
// without --hide-scrollbars), at the design's width, at 1280x600 and at 375px.
// Leads, not verdicts: a table meant to scroll sideways is fine; say why in the review.
(() => {
  const px = (v) => parseFloat(v) || 0;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const name = (el) => {
    if (el.id) return `#${el.id}`;
    const cls = [...el.classList].slice(0, 2).map((c) => `.${c}`).join("");
    const parent = el.parentElement && el.parentElement !== document.body ? name(el.parentElement) + " > " : "";
    return parent.length > 120 ? `${el.tagName.toLowerCase()}${cls}` : `${parent}${el.tagName.toLowerCase()}${cls}`;
  };
  const out = [];
  const all = [...document.querySelectorAll("body *")].filter(visible);
  for (const el of all) {
    const s = getComputedStyle(el);
    if (["auto", "scroll"].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 1 &&
        el.clientWidth < 600 && !el.matches("table, table *, pre, pre *, code, textarea")) {
      out.push({kind: "sideways-scroll", selector: name(el),
                detail: `content ${el.scrollWidth}px in ${el.clientWidth}px`});
    }
    const bottom = px(s.borderBottomWidth);
    const kids = [...el.children].filter(visible);
    const last = kids[kids.length - 1];
    if (bottom > 0 && last) {
      const ls = getComputedStyle(last);
      const gap = el.getBoundingClientRect().bottom - bottom - px(s.paddingBottom) - last.getBoundingClientRect().bottom;
      if (px(ls.borderBottomWidth) > 0 && ls.borderBottomStyle !== "none" && Math.abs(gap) <= 1) {
        out.push({kind: "double-border", selector: name(last),
                  detail: `last child's bottom border sits on ${name(el)}'s bottom border`});
      }
    }
    const text = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (text && ["hidden", "clip"].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 1 &&
        s.textOverflow !== "ellipsis") {
      out.push({kind: "cut-text", selector: name(el), detail: `text ${el.scrollWidth}px in ${el.clientWidth}px, no ellipsis`});
    }
    if (text && ["hidden", "clip"].includes(s.overflowY) && el.scrollHeight > el.clientHeight + 1 &&
        !s.webkitLineClamp?.match(/^\d/)) {
      out.push({kind: "cut-text", selector: name(el), detail: `text ${el.scrollHeight}px tall in ${el.clientHeight}px`});
    }
  }
  return out;
})();
