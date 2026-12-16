"""h0 roadmap map: a feature's roadmap as one self-contained HTML page (inline CSS and SVG).

Used by h0-queue.py (`roadmap [<work>] --map [-o path] [--lang <code>]`, `roadmap --fix --apply`)
and by h0_tlife.py (refresh after every task transition).

The page leads with one count line per feature, then what needs the user, then the
dependency graph left to right in build order (a layered layout; a dependency that skips a
column runs through a gap kept free in that column), then a legend. Every box shows its story
(yaml `story:`, one sentence: what the user gets; else the outcome, else the title) with the
id small (and a small "foundation" label on groundwork the user does not see in the app), a state label (colour and words, so it reads without colour) and the live state in
plain words: the stage, "waiting on you: 2 questions", "waits for T-03". A box links to its
task's report.html when that file exists. The words follow the profile's `language:`
(templates/lang/<code>.json; --lang overrides).

    work_page(ctx, work, out_dir, lang=None)   html of one feature
    overview_page(ctx, out_dir, lang=None)     html of every feature, with a short overview
    write(ctx, work=None, out=None, lang=None) writes the page(s), returns their paths:
                                               work/<w>/roadmap.html, or with no work every
                                               feature's page plus <ctx>/roadmap.html
    refresh(d)                                 the page of the feature task dir d belongs to
                                               (and <ctx>/roadmap.html when it exists)
"""

import datetime
import html
import os
import tempfile
from itertools import pairwise

import h0_lang
import h0_page
import h0_roadmap as hr
import h0_tbase

BOX_W, BOX_H, DUMMY_H = 232, 124, 10
GAP_X, GAP_Y, MARGIN = 64, 18, 12
DUMMY_W, ROW_GAP, COL_GAP = 12, 44, 18
STORY_CHARS, DETAIL_CHARS = 28, 33
ORDER = ("done", "review", "building", "yours", "stuck", "ready", "waits", "idea", "dropped", "archived", "other")
CLOSED = ("done", "dropped", "archived")
SHOWN_ALWAYS = ORDER[:7]
CSS = """
:root{--edge:var(--muted);--edge-done:color-mix(in srgb,var(--muted) 35%,var(--panel));--ink:#fff;--shade:22%;
--s-done:var(--good);--s-review:var(--info);--s-building:var(--run);--s-yours:var(--wait);--s-stuck:var(--bad);
--s-ready:#1b7c83;--s-waits:var(--idle);--s-idea:#bf3989;--s-dropped:var(--idle);--s-archived:var(--idle);--s-other:var(--idle)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--ink:var(--bg);--shade:0%;--s-ready:#39c5cf;--s-idea:#db61a2}}
:root[data-theme="dark"]{--ink:var(--bg);--shade:0%;--s-ready:#39c5cf;--s-idea:#db61a2}
body{line-height:1.5}
main{max-width:1200px;margin:0 auto;padding:20px 16px 32px}
h1{font-size:1.5rem;margin:0 0 4px}h2{font-size:1.2rem;margin:28px 0 4px}h3{font-size:.95rem;margin:0 0 4px}
.rid{color:var(--muted);font-size:.85em}.sum{font-weight:600;margin:0 0 12px}.made{color:var(--muted);font-size:.85rem;margin:0 0 16px}
.overview{padding-left:20px}.overview li{margin:2px 0}
a{color:var(--run)}
.needs{border-left:4px solid var(--c);background:var(--c-bg);padding:8px 12px;border-radius:6px;margin:0 0 12px}
.needs ul{margin:0;padding-left:18px}
.map{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--panel);-webkit-overflow-scrolling:touch}
.map svg{display:block}
svg text{font-family:var(--sans);fill:var(--fg)}
.box{fill:var(--c-bg);stroke:var(--c);stroke-width:1.5}
.stripe{fill:var(--c)}
.id{font-size:11px;fill:var(--muted)}.kind{font-size:10px;fill:var(--muted);font-style:italic}.t{font-size:13px;font-weight:600}.w{font-size:12px;fill:var(--muted)}
.badge{fill:color-mix(in srgb,var(--c),#000 var(--shade))}.badge-text{fill:var(--ink);font-size:11px;font-weight:600;text-anchor:middle}
.node.waits .box,.node.dropped .box,.node.idea .box,.node.archived .box{stroke-dasharray:5 4}
.node.dropped text{text-decoration:line-through}
h3.band{margin:16px 0 6px}
.link .id{text-decoration:underline}.link:focus-visible .box{stroke-width:3}
.edge{fill:none;stroke-width:1.6}.edge.open{stroke:var(--edge)}.edge.done{stroke:var(--edge-done)}
.head.open{fill:var(--edge)}.head.done{fill:var(--edge-done)}
.legend{list-style:none;padding:0;margin:20px 0 0;display:grid;gap:4px;font-size:.9rem}
.legend .sw{display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:8px;vertical-align:-2px;
background:var(--c-bg);border:2px solid var(--c)}
.legend .waits .sw,.legend .dropped .sw,.legend .idea .sw,.legend .archived .sw{border-style:dashed}
.legend .arrow svg{vertical-align:middle;margin-right:8px}
.needs{--c:var(--s-yours)}
.node,.legend li,.needs{--c-bg:color-mix(in srgb,var(--c) 12%,var(--panel))}
""" + "".join(f".{c}{{--c:var(--s-{c})}}" for c in ORDER) + "\n"


def stage_words(L, table, kind, stage, d):
    """How a task's stage reads in the page's language, with its phase or round number."""
    base, n = h0_tbase.parse_stage(kind, stage)
    num = ""
    if base == "implement":
        of = h0_tbase.phase_count(d)
        num = L("phase_of", n=n, of=of) if of else L("phase", n=n)
    elif base == "self-check":
        num = L("round", n=n)
    return L[table].get(base, base).format(n=num)


def task_state(L, d, it):
    """(category, words) of a task, category one of ORDER."""
    kind, st = it["kind"], it["status"]
    try:
        base, _ = h0_tbase.parse_stage(kind, it["stage"])
    except h0_tbase.Refused:
        return "other", f"{it['stage']}, {st}"
    pr = f"#{it['pr']}" if it.get("pr") else ""
    if st.startswith("blocked:"):
        reason = st.split(":", 1)[1]
        if reason in ("question", "design"):
            return "yours", L.n("questions" if reason == "question" else "design", len(h0_tbase.open_questions(h0_tbase.read(d, "questions.md"))))
        return "stuck", L["blocked"].format(L["block"].get(reason, reason))
    if base == "merged":
        return "done", L["merged"] + (f" (PR {pr})" if pr else "")
    if st == "done":
        return "done", L["done"]
    if base in ("pr-posted", "in-review"):
        return "review", L["pr_review" if base == "in-review" else "pr_posted"].format(pr).replace("  ", " ")
    lock = it.get("lock") or {}
    if st == "running" and lock.get("stage"):
        return "building", L["now"].format(stage_words(L, "run", kind, lock["stage"], d))
    if base == "none":
        return "ready", L["not_started"]
    words = stage_words(L, "finished", kind, it["stage"], d)
    if st == "waiting:user":
        return "yours", L["turn"].format(words)
    return "building", words


def node(L, entry, match, tasks, report_from):
    """One box of the map for a roadmap entry: story, deps, report link, category and the words of its state,
    from its task when it has one, else from the roadmap's status."""
    story = entry.get("story") or entry["fields"].get("outcome") or entry["title"]
    row = {"id": entry["id"], "title": entry["title"], "story": story, "deps": entry["deps"], "report": None,
           "kind": entry.get("kind"), "parent": entry.get("parent")}
    rs = (entry["fields"].get("status") or "").lower()
    if hr.is_idea(entry) and rs not in (*hr.DROPPED, hr.ARCHIVED):
        row.update({"category": "idea", "words": ""})
        return row
    if match:
        d, it = match
        cat, words = task_state(L, d, it)
        fb = hr.open_feedback(d, tasks)
        if fb and cat == "review":
            fcat, fwords = task_state(L, *fb)
            if fcat in ("yours", "stuck", "building"):
                words += "; " + L["feedback"].format(fwords)
                cat = fcat if fcat != "building" else cat
        report = os.path.join(d, "report.html")
        if os.path.isfile(report):
            row["report"] = os.path.relpath(report, report_from)
    else:
        rs = (entry["fields"].get("status") or "").lower()
        _, rcat = hr.roadmap_state(rs)
        cat = {"done": "done", "progress": "building", "blocked": "stuck", "todo": "ready",
               "dropped": "dropped", "archived": "archived"}.get(rcat, "other")
        words = L["roadmap"].get(rs) or (rs if rs in hr.DROPPED or rs else L["no_status"])
        if cat in ("dropped", "archived"):
            words = L["label"][cat]
    row.update({"category": cat, "words": words})
    return row


def feature(ctx, work_dir, tasks, report_from, lang):
    """Everything one feature's page shows: title, rows in tree order with their states, summary and bands."""
    rm = hr.read_roadmap(os.path.join(work_dir, "roadmap.md"))
    L = h0_lang.Lang(lang)["roadmap"]
    rows = [node(L, e, None if hr.is_idea(e) else hr.entry_task(e, tasks), tasks, report_from) for e, _ in hr.in_tree_order(rm["entries"])]
    cats = {r["id"]: r["category"] for r in rows}
    for r in rows:
        if r["category"] == "idea":
            parts = [cats[x] for x in hr.descendants(rm["entries"], r["id"]) if cats[x] != "idea"]
            r["words"] = L.n("idea_count", len(parts), done=sum(1 for c in parts if c == "done"))
    ahead = hr.built_ahead(rm["entries"], tasks, {i for i, c in cats.items() if c in CLOSED})
    for r in rows:
        r["ahead"] = ahead.get(r["id"], [])
        if r["ahead"]:
            r["words"] += "; " + L["ahead"].format(", ".join(r["ahead"]))
        r["waits_for"] = [x for x in r["deps"] if x in cats and cats[x] not in CLOSED]
        if r["category"] == "ready" and r["waits_for"]:
            r["category"] = "waits"
        if r["category"] in ("ready", "waits") and r["words"] in (L["not_started"], L["roadmap"]["todo"]):
            r["words"] = L["waits_for"].format(", ".join(r["waits_for"])) if r["waits_for"] else L["can_start"]
    return {"work": os.path.basename(work_dir), "title": rm["title"] or hr.work_title(work_dir),
            "path": os.path.relpath(rm["path"], ctx), "rows": rows,
            "summary": summary(L, [r for r in rows if r["category"] != "idea"]),
            "bands": bands(rm["entries"], rows)}


def bands(entries, rows):
    """[(idea row or None, rows)]: each top-level idea with the parts under it, its own map; the
    rest first."""
    by = {r["id"]: r for r in rows}
    tops = [r for r in rows if r["category"] == "idea" and not (r.get("parent") in by)]
    taken, out = set(), []
    for t in tops:
        parts = [by[x] for x in hr.descendants(entries, t["id"]) if x in by]
        if parts:
            out.append((t, parts))
            taken |= {t["id"]} | {p["id"] for p in parts}
    rest = [r for r in rows if r["id"] not in taken]
    return ([(None, rest)] if rest else []) + out


def summary(L, rows):
    """The count line of a feature: how many entries, then how many in each state."""
    counts = {c: sum(1 for r in rows if r["category"] == c) for c in ORDER}
    parts = []
    for c in ORDER:
        if counts[c]:
            forms = L["count"].get(c)
            label = L.lang.form(forms, counts[c]) if forms else L["label"][c]
            parts.append(L("part", n=counts[c], label=label))
    return L.n("total", len(rows)) + (L["parts_after"] + L["parts_join"].join(parts) if parts else "")


def layers(rows):
    """({id: layer}, {id: deps on the map}): each entry's layer is one past its deepest dependency; cycles are cut."""
    ids = [r["id"] for r in rows]
    deps = {r["id"]: [x for x in r["deps"] if x in ids and x != r["id"]] for r in rows}
    level, busy = {}, set()

    def depth(i):
        """The entry's layer, computed once; a dependency already on the current path is skipped."""
        if i in level:
            return level[i]
        busy.add(i)
        lv = 1 + max((depth(x) for x in deps[i] if x not in busy), default=-1)
        busy.discard(i)
        level[i] = lv
        return lv

    for i in ids:
        depth(i)
    return level, deps


def layout(rows):
    """{id: (x, y)} of the boxes, edge paths [(from, to, [(x, y), ...])], width, height.
    Top to bottom: each layer is a row in build order, dependencies point down."""
    level, deps = layers(rows)
    n_layers = max(level.values(), default=-1) + 1
    rws = [[] for _ in range(n_layers)]
    for r in rows:
        rws[level[r["id"]]].append(r["id"])
    width = {i: BOX_W for i in level}
    chains = []
    for r in rows:
        for x in deps[r["id"]]:
            a, b = level[x], level[r["id"]]
            if b <= a:
                continue
            chain = [x]
            for lv in range(a + 1, b):
                dummy = f"\0{x}>{r['id']}@{lv}"
                rws[lv].append(dummy)
                width[dummy] = DUMMY_W
                chain.append(dummy)
            chains.append((x, r["id"], chain + [r["id"]]))
    up, down = {i: [] for i in width}, {i: [] for i in width}
    for _, _, chain in chains:
        for a, b in pairwise(chain):
            down[a].append(b)
            up[b].append(a)

    def centers():
        """({id: x center}, widest row width) with each row's boxes centred in their current order."""
        total = max((sum(width[i] for i in c) + COL_GAP * (len(c) - 1) for c in rws), default=0)
        xs = {}
        for c in rws:
            x = MARGIN + (total - sum(width[i] for i in c) - COL_GAP * (len(c) - 1)) / 2
            for i in c:
                xs[i] = x + width[i] / 2
                x += width[i] + COL_GAP
        return xs, total

    for sweep in range(6):
        xs, _ = centers()
        rng = range(1, n_layers) if sweep % 2 == 0 else range(n_layers - 2, -1, -1)
        for lv in rng:
            near = up if sweep % 2 == 0 else down
            pos = {i: k for k, i in enumerate(rws[lv])}
            rws[lv].sort(key=lambda i: (sum(xs[j] for j in near[i]) / len(near[i]) if near[i] else xs[i], pos[i]))
            xs, _ = centers()
    xs, total = centers()
    ys = {i: MARGIN + lv * (BOX_H + ROW_GAP) for lv, c in enumerate(rws) for i in c}
    boxes = {i: (xs[i] - BOX_W / 2, ys[i]) for i in level}
    edges = []
    for a, b, chain in chains:
        pts = [(xs[a], ys[a] + BOX_H)]
        for dmy in chain[1:-1]:
            pts += [(xs[dmy], ys[dmy]), (xs[dmy], ys[dmy] + BOX_H)]
        pts.append((xs[b], ys[b] - 3))
        edges.append((a, b, pts))
    height = MARGIN * 2 + max(n_layers, 1) * BOX_H + max(n_layers - 1, 0) * ROW_GAP
    return boxes, edges, total + MARGIN * 2, height


def wrap(text, width, lines):
    """The text cut into at most `lines` lines of `width` characters, the last one ending in … when it was cut."""
    words, out, cur = " ".join((text or "").split()).split(" "), [], ""
    for w in words:
        while len(w) > width:
            if cur:
                out.append(cur)
                cur = ""
            out.append(w[:width])
            w = w[width:]
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][:width - 1].rstrip() + "…"
    return out


def e(text):
    """The text escaped for HTML, quotes included."""
    return html.escape(str(text), quote=True)


def path_d(pts):
    """The SVG path of an edge through its points: curves between rows, straight lines through a gap."""
    (x0, y0), out = pts[0], [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for k, (x1, y1) in enumerate(pts[1:]):
        if k % 2 == 1:
            out.append(f"L{x1:.1f},{y1:.1f}")
        else:
            my = (y0 + y1) / 2
            out.append(f"C{x0:.1f},{my:.1f} {x1:.1f},{my:.1f} {x1:.1f},{y1:.1f}")
        x0, y0 = x1, y1
    return " ".join(out)


def svg(L, f):
    """The SVG dependency graph of a feature: one box per row, one arrow per dependency."""
    rows = f["rows"]
    by = {r["id"]: r for r in rows}
    boxes, edges, width, height = layout(rows)
    out = [(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
           f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-labelledby="g-{e(f["work"])}">'
           f'<title id="g-{e(f["work"])}">{e(L["graph"].format(f["title"]))}</title>'),
           ('<defs><marker id="arr-open" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" '
           'orient="auto"><path d="M0,0 L8,4 L0,8 z" class="head open"/></marker>'
           '<marker id="arr-done" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" '
           'orient="auto"><path d="M0,0 L8,4 L0,8 z" class="head done"/></marker></defs>')]
    for a, b, pts in edges:
        state = "done" if by[a]["category"] in CLOSED else "open"
        out.append(f'<path class="edge {state}" d="{path_d(pts)}" marker-end="url(#arr-{state})">'
                   f'<title>{e(b)} ← {e(a)}</title></path>')
    for r in rows:
        x, y = boxes[r["id"]]
        cat, label = r["category"], L["label"][r["category"]]
        bw = round(len(label) * 6.4 + 14)
        g = [f'<rect class="box" x="{x:.1f}" y="{y:.1f}" width="{BOX_W}" height="{BOX_H}" rx="8"/>',
             f'<rect class="stripe" x="{x:.1f}" y="{y:.1f}" width="5" height="{BOX_H}" rx="2"/>',
             f'<text class="id" x="{x + 14:.1f}" y="{y + 21:.1f}">{e(r["id"])}</text>',
             *([f'<text class="kind" x="{x + 20 + len(r["id"]) * 7:.1f}" y="{y + 21:.1f}">{e(kinds)}</text>']
               if (kinds := ", ".join(([L["foundation"]] if r.get("kind") == "foundation" else [])
                                      + ([L["parent"].format(r["parent"])] if r.get("parent") else []))) else []),
             f'<rect class="badge" x="{x + BOX_W - 10 - bw:.1f}" y="{y + 8:.1f}" width="{bw}" height="19" rx="9.5"/>',
             f'<text class="badge-text" x="{x + BOX_W - 10 - bw / 2:.1f}" y="{y + 21.5:.1f}">{e(label)}</text>']
        for k, ln in enumerate(wrap(r["story"], STORY_CHARS, 3)):
            g.append(f'<text class="t" x="{x + 14:.1f}" y="{y + 44 + k * 17:.1f}">{e(ln)}</text>')
        detail = "" if r["words"] == label else r["words"]
        for k, ln in enumerate(wrap(detail, DETAIL_CHARS, 2)):
            g.append(f'<text class="w" x="{x + 14:.1f}" y="{y + 99 + k * 15:.1f}">{e(ln)}</text>')
        tip = f'<title>{e(r["id"])}: {e(r["story"])} ({e(label)}{": " + e(detail) if detail else ""})</title>'
        body = tip + "".join(g)
        if r["report"]:
            out.append(f'<a class="node {cat} link" href="{e(r["report"])}">{body}</a>')
        else:
            out.append(f'<g class="node {cat}">{body}</g>')
    out.append("</svg>")
    return "".join(out)


def section(L, f, level=2):
    """The HTML section of a feature: its summary, what needs the user and its map(s)."""
    needs = [r for r in f["rows"] if r["category"] in ("yours", "stuck") or r.get("ahead")]
    out = [f'<section id="{e(f["work"])}">']
    if level == 2:
        out.append(f'<h2>{e(f["title"][:1].upper() + f["title"][1:])}</h2>')
    out.append(f'<p class="sum">{e(f["summary"])}</p>')
    if needs:
        tasks = "".join(
            f'<li>{e(r["story"])} <span class="rid">({e(r["id"])})</span>: {e(r["words"])}'
            + (f' (<a href="{e(r["report"])}">{e(L["report"])}</a>)' if r["report"] else "") + "</li>"
            for r in needs)
        out.append(f'<div class="needs"><h3>{e(L["needs"])}</h3><ul>{tasks}</ul></div>')
    for idea, rows in f.get("bands") or [(None, f["rows"])]:
        if idea:
            out.append(f'<h3 class="band">{e(idea["story"])} <span class="rid">({e(idea["id"])}, '
                       f'{e(L["label"]["idea"])}: {e(idea["words"])})</span></h3>')
        part = dict(f, rows=rows, work=f'{f["work"]}-{idea["id"]}' if idea else f["work"])
        out.append(f'<div class="map">{svg(L, part)}</div>')
    out.append("</section>")
    return "".join(out)


def legend(L, cats):
    """The legend: every state always shown plus the ones the page uses, and the arrow."""
    shown = [c for c in ORDER if c in SHOWN_ALWAYS or c in cats]
    tasks = "".join(f'<li class="{c}"><span class="sw"></span><b>{e(L["label"][c])}</b>: {e(L["legend"][c])}</li>'
                    for c in shown)
    return (f'<ul class="legend">{tasks}<li class="arrow"><svg width="34" height="10" aria-hidden="true">'
            f'<path class="edge open" d="M1,5 H27" marker-end="url(#leg-arr)"/><defs><marker id="leg-arr" '
            f'viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
            f'<path d="M0,0 L8,4 L0,8 z" class="head open"/></marker></defs></svg>{e(L["edge"])}</li></ul>')


def page(lang, title, body):
    """A whole HTML document with the page's style around the body."""
    return (f'<!doctype html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{e(title)}</title>\n'
            f'{h0_page.style(CSS)}\n</head>\n<body>\n<main>\n{body}\n</main>\n</body>\n</html>\n')


def made(L, source):
    """The line saying when the page was made and from what."""
    return f'<p class="made">{e(L["made"].format(datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), source))}</p>'


def capital(s):
    """The text with its first letter upper-cased."""
    return s[:1].upper() + s[1:]


def work_dir_of(ctx, work):
    """The folder of a feature; refuses one without a roadmap.md."""
    wd = os.path.join(ctx, "work", work)
    if not os.path.isfile(os.path.join(wd, "roadmap.md")):
        raise h0_tbase.Refused(f"work/{work} has no roadmap.md")
    return wd


def work_page(ctx, work, out_dir, lang=None):
    """The HTML page of one feature; report links relative to out_dir."""
    wd = work_dir_of(ctx, work)
    lang = lang or h0_lang.code_of(ctx)
    L = h0_lang.Lang(lang)["roadmap"]
    f = feature(ctx, wd, hr.tasks_by_work(ctx).get(work, []), out_dir, lang)
    body = (f'<h1>{e(capital(f["title"]))}</h1>' + made(L, f["path"]) + section(L, f, level=1)
            + legend(L, {r["category"] for r in f["rows"]}))
    return page(lang, L["title"].format(capital(f["title"])), body)


def overview_page(ctx, out_dir, lang=None):
    """The HTML page of every feature with a roadmap, with a short overview line for each."""
    tasks = hr.tasks_by_work(ctx)
    wds = [wd for wd in hr.work_dirs(ctx) if os.path.isfile(os.path.join(wd, "roadmap.md"))]
    lang = lang or h0_lang.code_of(ctx)
    L = h0_lang.Lang(lang)["roadmap"]
    feats = [feature(ctx, wd, tasks.get(os.path.basename(wd), []), out_dir, lang) for wd in wds]
    lines = [f'<li><a href="#{e(f["work"])}">{e(capital(f["title"]))}</a>: {e(f["summary"])}</li>' for f in feats]
    single = [wd for wd in hr.work_dirs(ctx) if wd not in wds]
    if single:
        v = hr.view(ctx)
        lines.append(f"<li>{e(capital(v['single_summary']))}</li>")
    body = (f'<h1>{e(L["overview"])}</h1>' + made(L, "roadmap.md")
            + (f'<ul class="overview">{"".join(lines)}</ul>' if lines else "")
            + "".join(section(L, f) for f in feats)
            + legend(L, {r["category"] for f in feats for r in f["rows"]}))
    return page(lang, L["overview"], body)


def write_file(path, text):
    """Writes the text to path atomically (a temp file then a rename), folders made; returns the path."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".roadmap-map.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


def write(ctx, work=None, out=None, lang=None):
    """Writes the page of one feature, or with no work the overview (and, without `out`, every feature's page);
    returns the paths written."""
    if work:
        path = out or os.path.join(ctx, "work", work, "roadmap.html")
        return [write_file(path, work_page(ctx, work, os.path.dirname(os.path.abspath(path)), lang))]
    paths = []
    if not out:
        for wd in hr.work_dirs(ctx):
            if os.path.isfile(os.path.join(wd, "roadmap.md")):
                paths += write(ctx, os.path.basename(wd), None, lang)
    path = out or os.path.join(ctx, "roadmap.html")
    return paths + [write_file(path, overview_page(ctx, os.path.dirname(os.path.abspath(path)), lang))]


def place(d):
    """(ctx, work) of a task dir under <ctx>/work/<w>/..., or (None, None)."""
    parts = os.path.abspath(d).split(os.sep)
    for i in range(len(parts) - 3, 0, -1):
        if parts[i] == "work" and parts[i + 2] == "tasks":
            return os.sep.join(parts[:i]), parts[i + 1]
    return None, None


def refresh(d):
    """Rewrite the map of the feature task dir d belongs to; [paths written]."""
    ctx, work = place(d)
    if not ctx or not os.path.isfile(os.path.join(ctx, "work", work, "roadmap.md")):
        return []
    paths = write(ctx, work)
    if os.path.isfile(os.path.join(ctx, "roadmap.html")):
        paths += write(ctx, None, os.path.join(ctx, "roadmap.html"))
    return paths
