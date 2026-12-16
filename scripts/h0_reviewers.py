"""Where the project's reviewers ask opposite things: evidence for a team retro, as a local page.

    python3 -I h0_reviewers.py gather <_h0_context> [--since YYYY-MM-DD] [--out <dir>]
    python3 -I h0_reviewers.py render <dir>

gather (no model): every review comment and review body by someone other than the PR's author,
from the labelled bench cases (<ctx>/bench/reviews/cases/*/case.json), with replies by other
reviewers, grouped by the label's kind; writes <dir>/comments.json (whole texts, what render
checks quotes against) and two reading parts, <dir>/input-1.md (how to build it: design,
tests, UX, style, docs, perf, questions: where asks conflict most) and <dir>/input-2.md (what
is wrong: bugs, security, data, review summaries), bodies shortened (default dir
<ctx>/retro/reviewers-<today>/). The review rules (<ctx>/project/review-rules/*.md) are listed
by path for the readers.

Models then read the parts and the rules and write <dir>/findings.json:

    {"items": [{"topic": "...", "question": "<what the team decides>",
                "asks": [{"reviewer": "...", "said": "<their ask in one line>", "comment": "<id>",
                          "quote": "<exact words from that comment>"} |
                         {"rule": "review-rules/<file>.md", "said": "...", "quote": "<exact words>"}],
                "kind": "reviewers disagree | a reviewer changed their mind | a rule against a newer comment",
                "times": <how many threads>, "cost": "<rework it caused, from the threads>",
                "options": ["..."], "meanwhile": "<what h0 does until the team decides>"}]}

render: checks every ask against the gathered comments and rules (the comment exists, the quote
is in the named reviewer's own words there, at least two asks per item), then writes
<dir>/report.html (self-contained, light and dark) and <dir>/report.md. An item whose evidence
does not check out is left out and named.
Nothing leaves the machine.
"""
import datetime
import glob
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_page

BODY_MAX = 400
REPLY_MAX = 250
TASTE = ("design", "duplication", "test", "style", "docs", "ux", "perf", "question", "other")
CSS = """
:root { --a: var(--run); --b: #b0572a; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --b: #e59a6f; } }
:root[data-theme="dark"] { --b: #e59a6f; }
body { line-height: 1.5; }
main { max-width: 920px; margin: 0 auto; padding: 28px 16px 64px; display: grid; gap: 22px; }
h1 { margin: 0; font-size: 24px; } h2 { margin: 0; font-size: 18px; } h3 { margin: 0; font-size: 13px;
  text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
p { margin: 0; max-width: 72ch; }
.how { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; display: grid; gap: 6px; }
.how ol { margin: 0; padding-left: 20px; }
nav ol { margin: 0; padding-left: 20px; columns: 2; column-gap: 28px; } nav a { color: var(--fg); }
article { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 16px; display: grid; gap: 12px; }
.tag { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; color: var(--muted);
  background: var(--chip); border: 0; border-radius: 999px; padding: 1px 8px; width: max-content; }
.q { font-size: 16px; font-weight: 600; }
.asks { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
.ask { border-left: 3px solid var(--a); padding: 4px 0 4px 12px; display: grid; grid-template-columns: minmax(0, 1fr);
  gap: 4px; min-width: 0; }
.ask:nth-child(even) { border-left-color: var(--b); }
.ask b { font-size: 14px; } blockquote { margin: 0; color: var(--muted); font-size: 14px; overflow-wrap: anywhere; }
.ask a { font: 12.5px var(--mono); color: var(--fg); overflow-wrap: anywhere; }
.facts { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 13px; color: var(--muted); }
ul.opts { margin: 0; padding-left: 20px; }
.meanwhile { font-size: 13px; color: var(--muted); }
.dropped { font-size: 13px; color: var(--muted); }
@media (max-width: 640px) { nav ol { columns: 1; } }
"""


def norm(text):
    """Text with whitespace collapsed, curly apostrophes straightened and case folded, for matching quotes."""
    return " ".join(str(text or "").replace("’", "'").split()).casefold()


def label_of(c):
    """A comment's label, or {} when it has none."""
    lab = c.get("label")
    return lab if isinstance(lab, dict) else {}


def cases(ctx):
    """Yields the labelled bench cases; one that can't be read is skipped."""
    for path in sorted(glob.glob(os.path.join(ctx, "bench", "reviews", "cases", "*", "case.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                yield json.load(f)
        except (OSError, ValueError):
            continue


def gather(ctx, since=None):
    """Every review comment (with replies by others) and review body by someone other than the PR's author, from
    the bench cases, as rows; comments before `since` are left out."""
    rows = []
    for case in cases(ctx):
        author, url, pr = case.get("author"), case.get("url") or "", case.get("pr")
        for c in case.get("comments") or []:
            who = c.get("reviewer")
            if not who or who == author or (since and (c.get("created_at") or "") < since):
                continue
            lab = label_of(c)
            replies = [{"user": r.get("user"), "body": str(r.get("body") or "")}
                       for r in c.get("replies") or [] if r.get("user") not in (author, None)]
            rows.append({"id": str(c.get("id")), "pr": pr, "reviewer": who, "path": c.get("path"), "line": c.get("line"),
                         "date": (c.get("created_at") or "")[:10], "kind": lab.get("kind") or "other",
                         "sev": lab.get("sev"), "gist": lab.get("gist"), "body": str(c.get("body") or ""),
                         "url": f"{url}#discussion_r{c.get('id')}" if url else None, "replies": replies})
        for i, b in enumerate(case.get("review_bodies") or []):
            who = b.get("reviewer") or b.get("user")
            if not who or who == author or not (b.get("body") or "").strip():
                continue
            rows.append({"id": f"{pr}-review-{i + 1}", "pr": pr, "reviewer": who, "path": None, "line": None,
                         "date": "", "kind": "review summary", "sev": None, "gist": None, "body": str(b["body"]),
                         "url": url or None, "replies": []})
    return rows


def rules(ctx):
    """The paths of the project's review rule files."""
    return sorted(glob.glob(os.path.join(ctx, "project", "review-rules", "*.md")))


def input_md(ctx, rows, part=""):
    """A reading part for the models: the rules to read, then the rows grouped by kind (largest first), each with
    its id, reviewer, place and shortened body and replies."""
    out = [f"# Review comments by reviewer, grouped by kind{part}", "",
           (f"{len(rows)} comments from {len({r['pr'] for r in rows})} PRs by "
           f"{len({r['reviewer'] for r in rows})} reviewers. Cite a comment by its id; quote its exact words."), "",
           "Review rules to read too (cite as `review-rules/<file>.md`):"]
    out += [f"- {os.path.relpath(p, os.path.join(ctx, 'project'))}" for p in rules(ctx)] + [""]
    by_kind = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)
    for kind in sorted(by_kind, key=lambda k: -len(by_kind[k])):
        out += [f"## {kind} ({len(by_kind[kind])})", ""]
        for r in sorted(by_kind[kind], key=lambda r: (r["path"] or "", r["date"])):
            where = f"{r['path']}:{r['line']}" if r["path"] else "review summary"
            out.append(f"- id {r['id']} · {r['reviewer']} · #{r['pr']} {where} · {r['date']}"
                       + (f" · {r['gist']}" if r["gist"] else ""))
            out.append("  > " + " ".join(r["body"].split())[:BODY_MAX])
            out += [f"  > reply {x['user']}: " + " ".join(x["body"].split())[:REPLY_MAX] for x in r["replies"]]
        out.append("")
    return "\n".join(out) + "\n"


def write(path, text):
    """Writes a text file atomically."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def gather_cmd(ctx, since=None, out=None):
    """Gathers the comments and writes comments.json, input-1.md (how to build it) and input-2.md (what is
    wrong) into the out folder; returns (folder, rows)."""
    out = out or os.path.join(ctx, "retro", f"reviewers-{datetime.date.today().isoformat()}")
    os.makedirs(out, exist_ok=True)
    rows = gather(ctx, since)
    write(os.path.join(out, "comments.json"), json.dumps({"ctx": ctx, "since": since, "rules": rules(ctx), "comments": rows},
                                                         ensure_ascii=False, indent=1) + "\n")
    taste = [r for r in rows if r["kind"] in TASTE]
    rest = [r for r in rows if r["kind"] not in TASTE]
    write(os.path.join(out, "input-1.md"), input_md(ctx, taste, ": how to build it (design, tests, UX, style, docs, ...)"))
    write(os.path.join(out, "input-2.md"), input_md(ctx, rest, ": what is wrong (bugs, security, data, review summaries)"))
    return out, rows


def verify(item, by_id, ctx, rule_files):
    """(item with each ask's evidence filled in, problem or None)."""
    asks, problems = [], []
    for a in item.get("asks") or []:
        quote = norm(a.get("quote"))
        if a.get("rule"):
            path = os.path.join(ctx, "project", a["rule"])
            if path not in rule_files:
                problems.append(f"no rule file {a['rule']}")
                continue
            with open(path, encoding="utf-8") as f:
                if not quote or quote not in norm(f.read()):
                    problems.append(f"quote not in {a['rule']}")
                    continue
            asks.append(dict(a, reviewer="review rule", where=a["rule"], url=None, date=""))
            continue
        c = by_id.get(str(a.get("comment")))
        if not c:
            problems.append(f"no comment {a.get('comment')}")
            continue
        who = a.get("reviewer") or c["reviewer"]
        said = [c["body"]] * (who == c["reviewer"]) + [x["body"] for x in c["replies"] if x["user"] == who]
        if not quote or quote not in norm(" ".join(said)):
            problems.append(f"quote not by {who} in comment {c['id']}")
            continue
        where = f"#{c['pr']} {c['path']}:{c['line']}" if c["path"] else f"#{c['pr']} review"
        asks.append(dict(a, reviewer=who, where=where, url=c["url"], date=c["date"]))
    if not problems and len(asks) < 2:
        problems.append("fewer than two asks")
    return dict(item, asks=asks), "; ".join(problems) or None


def load(d):
    """(gathered comments, model findings) from a reviewers folder."""
    with open(os.path.join(d, "comments.json"), encoding="utf-8") as f:
        g = json.load(f)
    with open(os.path.join(d, "findings.json"), encoding="utf-8") as f:
        found = json.load(f)
    return g, found


def check(d):
    """(gathered comments, items whose evidence checks out, [(topic, problem)] left out) for a folder."""
    g, found = load(d)
    by_id = {c["id"]: c for c in g["comments"]}
    kept, dropped = [], []
    for item in found.get("items") or []:
        v, problem = verify(item, by_id, g["ctx"], set(g["rules"]))
        (dropped.append((item.get("topic") or "?", problem)) if problem else kept.append(v))
    return g, kept, dropped


def e(text):
    """HTML-escapes any value, None as empty."""
    return html.escape(str(text or ""), quote=True)


def page(g, items, dropped, now):
    """The self-contained HTML report: how to use it, an index, one card per item with its quoted asks, and the
    items left out."""
    rows = g["comments"]
    head = (f"{len(rows)} review comments from {len({r['pr'] for r in rows})} PRs by "
            f"{len({r['reviewer'] for r in rows})} reviewers, and the project's review rules"
            + (f", since {g['since']}" if g.get("since") else ""))
    out = ["<!doctype html><html lang=en><head><meta charset=utf-8>",
           "<meta name=viewport content='width=device-width,initial-scale=1'>",
           "<title>Reviewer asks that conflict</title>", f"{h0_page.style(CSS)}</head><body><main>",
           "<header><h1>Reviewer asks that conflict</h1>",
           f"<p class=muted>{e(head)}. Generated {e(now)}.</p></header>",
           ("<section class=how><h3>How to use it</h3><ol>"
           "<li>Each item shows two or more asks we got on the same kind of change, quoted and linked.</li>"
           "<li>Decide one answer per item: which ask wins, or when each one applies.</li>"
           "<li>The answer becomes a team rule in the project's review rules, so reviews and h0 follow it.</li>"
           "</ol><p class=muted>Nobody did anything wrong here: reviewers see different parts of the code and "
           "different risks. The point is one answer the whole team can expect.</p></section>")]
    if items:
        out.append("<nav><h3>Items</h3><ol>" + "".join(f"<li><a href='#i{n}'>{e(it.get('topic'))}</a></li>"
                                                       for n, it in enumerate(items, 1)) + "</ol></nav>")
    else:
        out.append("<p>No conflicting asks found.</p>")
    for n, it in enumerate(items, 1):
        asks = "".join(
            f"<div class=ask><b>{e(a['reviewer'])}</b><span>{e(a.get('said'))}</span>"
            f"<blockquote>“{e(a.get('quote'))}”</blockquote>"
            + (f"<a href='{e(a['url'])}' target=_blank rel=noopener>{e(a['where'])}</a>" if a.get("url")
               else f"<span class=muted>{e(a['where'])}</span>")
            + (f"<span class=muted>{e(a['date'])}</span>" if a.get("date") else "") + "</div>" for a in it["asks"])
        facts = [x for x in (it.get("times") and f"{it['times']} threads", it.get("cost") and f"cost: {it['cost']}") if x]
        out.append(f"<article id='i{n}'><span class=tag>{e(it.get('kind') or 'reviewers disagree')}</span>"
                   f"<h2>{n}. {e(it.get('topic'))}</h2><p class=q>{e(it.get('question'))}</p>"
                   f"<div class=asks>{asks}</div>"
                   + (f"<div class=facts>{''.join(f'<span>{e(x)}</span>' for x in facts)}</div>" if facts else "")
                   + ("<div><h3>Options</h3><ul class=opts>" + "".join(f"<li>{e(o)}</li>" for o in it.get("options") or [])
                      + "</ul></div>" if it.get("options") else "")
                   + (f"<p class=meanwhile>Until decided: {e(it['meanwhile'])}</p>" if it.get("meanwhile") else "")
                   + "</article>")
    if dropped:
        out.append("<p class=dropped>Left out, evidence did not check out: "
                   + "; ".join(f"{e(t)} ({e(p)})" for t, p in dropped) + "</p>")
    out.append("</main></body></html>")
    return "\n".join(out) + "\n"


def markdown(g, items, dropped, now):
    """The report as markdown: per item the question, quoted asks with links, options and what happens meanwhile."""
    out = ["# Reviewer asks that conflict", "", f"Generated {now}; {len(g['comments'])} review comments read.", ""]
    for n, it in enumerate(items, 1):
        out += [f"## {n}. {it.get('topic')}", "", f"**To decide:** {it.get('question')}", ""]
        for a in it["asks"]:
            link = f"[{a['where']}]({a['url']})" if a.get("url") else a["where"]
            out.append(f"- **{a['reviewer']}** ({link}{', ' + a['date'] if a.get('date') else ''}): {a.get('said')}  ")
            out.append(f"  > {a.get('quote')}")
        if it.get("options"):
            out += ["", "Options:"] + [f"- {o}" for o in it["options"]]
        if it.get("meanwhile"):
            out += ["", f"Until decided: {it['meanwhile']}"]
        out.append("")
    if dropped:
        out += ["Left out (evidence did not check out): " + "; ".join(f"{t} ({p})" for t, p in dropped), ""]
    return "\n".join(out)


def render(d, now=None):
    """Checks the findings and writes report.html and report.md into the folder; returns (html path, items kept,
    items left out)."""
    now = now or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    g, items, dropped = check(d)
    write(os.path.join(d, "report.html"), page(g, items, dropped, now))
    write(os.path.join(d, "report.md"), markdown(g, items, dropped, now))
    return os.path.join(d, "report.html"), items, dropped


def main(argv):
    """Runs gather or render and prints where the output went; 1 when render finds no findings.json, 2 with usage."""
    if not argv or argv[0] not in ("gather", "render") or len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    if argv[0] == "gather":
        since = argv[argv.index("--since") + 1] if "--since" in argv else None
        out = argv[argv.index("--out") + 1] if "--out" in argv else None
        d, rows = gather_cmd(os.path.abspath(argv[1]), since, out and os.path.abspath(out))
        print(f"{len(rows)} comments from {len({r['pr'] for r in rows})} PRs: {os.path.join(d, 'input-1.md')}, "
              f"{os.path.join(d, 'input-2.md')}")
        return 0
    if not os.path.isfile(os.path.join(argv[1], "findings.json")):
        print(f"no findings.json in {argv[1]}", file=sys.stderr)
        return 1
    path, items, dropped = render(os.path.abspath(argv[1]))
    print(f"{len(items)} items" + (f", {len(dropped)} left out: " + "; ".join(f"{t} ({p})" for t, p in dropped)
                                   if dropped else "") + f"\n{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
