"""What the user did in a week, one line per item, rebuilt from GitHub whenever it is asked for.

    h0-today.py --week [YYYY-MM-DD] [--page [--open]] [--all]

A log, not a list of what is open: every time the user handed something over (asked for a review,
asked again, posted a review, merged) is a step of its item's line, with the weekday. Nothing is
recorded day by day: GitHub keeps the events, so any week reads the same later.

- reviews: the PRs of others the user reviewed that week, with how often and each verdict;
- my work: the user's own PRs with what happened to them that week (opened, asked for review,
  reviews by people, asked again, merged, closed) and where each stands now; bots and the user's
  own replies don't count as reviews;
- notes done: the user's own notes marked used that week (h0's mailbox; a project without one has none).

One search reads it all (the PRs the user is involved in, changed since that Monday, each with its
latest events). `--page` writes `week-<monday>.html` next to the day page, which links it; a full
`--page` run of the day keeps the current week's log fresh.
"""
import datetime
import html
import os

import h0_mailbox
import h0_page
import h0_roadmap_map
import h0_today

PAGES = 4
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
QUERY = """query($q: String!, $me: String!, $after: String) { search(query: $q, type: ISSUE, first: 50, after: $after) {
  pageInfo { hasNextPage endCursor }
  nodes { ... on PullRequest { number title url state isDraft createdAt repository { nameWithOwner } author { login }
    reviews(last: 30, author: $me, states: [APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED]) { nodes { submittedAt state } }
    reviewRequests(first: 20) { nodes { requestedReviewer { ... on User { login } } } }
    timelineItems(last: 100, itemTypes: [PULL_REQUEST_REVIEW, REVIEW_REQUESTED_EVENT, MERGED_EVENT, CLOSED_EVENT]) {
      nodes { __typename
        ... on PullRequestReview { author { login __typename } state submittedAt }
        ... on ReviewRequestedEvent { createdAt actor { login } }
        ... on MergedEvent { createdAt } ... on ClosedEvent { createdAt } } } } } } }"""
SAID = {"APPROVED": "approved", "CHANGES_REQUESTED": "asked for changes"}
TONE = {"APPROVED": "good", "CHANGES_REQUESTED": "bad", "merged": "good", "closed": "idle", "asked": "info", "opened": "info"}
CSS = """
main { max-width: 900px; margin: 0 auto; padding: 20px 24px 60px; }
h1 { margin: 0; font-size: 20px; } h1 small { font-size: 16px; color: var(--muted); font-weight: 600; margin-left: 8px; }
.back { font-size: 13px; color: var(--accent); text-decoration: none; }
.sum { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; margin: 14px 0 0; }
.sum p { margin: 0; } .sum p + p { margin-top: 2px; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 22px 0 6px; }
h2 small { font-weight: 400; }
ul { list-style: none; margin: 0; padding: 0; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; }
li { padding: 9px 12px; border-top: 1px solid var(--line); display: grid; grid-template-columns: 84px minmax(0, 1fr) auto;
  gap: 8px; align-items: start; }
li:first-child { border-top: 0; }
.ref { font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; padding-top: 1px; }
.ref a, .t a { color: var(--fg); text-decoration: none; border-bottom: 1px solid var(--line); }
.t { font-weight: 500; overflow-wrap: anywhere; } .t i { font-style: normal; font-weight: 400; color: var(--muted); }
.steps { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 3px; font-size: 13px; color: var(--muted); }
.step { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.dot { width: 8px; height: 8px; }
.now { font-size: 12px; background: var(--chip); border-radius: 6px; padding: 1px 7px; white-space: nowrap; margin-top: 2px; }
.none { color: var(--muted); font-size: 13px; margin: 0; }
@media (max-width: 640px) { main { padding: 16px; } li { grid-template-columns: 64px minmax(0, 1fr); } .now { grid-column: 2; width: max-content; } }
"""


def monday_of(day=None):
    """The Monday of the week holding a YYYY-MM-DD day, today's week without one."""
    d = datetime.date.fromisoformat(day) if day else datetime.date.today()
    return d - datetime.timedelta(days=d.weekday())


def _utc(d):
    """Local midnight of a date as GitHub writes times."""
    local = datetime.datetime.combine(d, datetime.time()).astimezone()
    return local.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(iso):
    """The local weekday (Mon … Sun) of a GitHub timestamp."""
    return DAYS[datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().weekday()]


def _nodes(me, monday, problems):
    """The PRs the user was involved in that changed since the day before Monday, up to PAGES pages of 50 from
    GitHub; a failed call, or more PRs than that, is added to `problems`."""
    out, after = [], None
    for _ in range(PAGES):
        args = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"me={me}",
                "-f", f"q=is:pr involves:{me} updated:>={(monday - datetime.timedelta(days=1)).isoformat()}"]
        data, err = h0_today.gh(*args, *(["-f", f"after={after}"] if after else []))
        found = ((data.get("data") or {}).get("search") or {}) if isinstance(data, dict) else {}
        if err or "nodes" not in found:
            problems.append(f"the week's PRs: gh {err or 'returned no search result'}")
            break
        out += [n for n in found["nodes"] if n and n.get("repository")]
        after = (found.get("pageInfo") or {}).get("endCursor")
        if not (found.get("pageInfo") or {}).get("hasNextPage"):
            break
    else:
        problems.append(f"the week's PRs: only the first {len(out)} were read; the counts may be too low")
    return out


def _reviewed(n, me, start, end):
    """A PR of someone else: the reviews the user posted in the week, or None."""
    mine = [r for r in (n.get("reviews") or {}).get("nodes") or [] if start <= (r.get("submittedAt") or "") < end]
    if not mine:
        return None
    asked = any(((q.get("requestedReviewer") or {}).get("login") or "").lower() == me
                for q in (n.get("reviewRequests") or {}).get("nodes") or [])
    now = {"MERGED": "merged", "CLOSED": "closed"}.get(n["state"], "asked again" if asked else "")
    steps = [{"at": r["submittedAt"], "what": SAID.get(r["state"], "commented"), "kind": r["state"]} for r in mine]
    return {"number": n["number"], "title": n["title"], "url": n["url"], "repo": n["repository"]["nameWithOwner"],
            "author": (n.get("author") or {}).get("login") or "", "steps": steps, "now": now}


def _own(n, me, start, end):
    """One of the user's PRs: what happened to it in the week, and where it stands now, or None."""
    steps, reviewed, state = [], False, "in review"
    if start <= n["createdAt"] < end:
        steps.append({"at": n["createdAt"], "what": "opened", "kind": "opened"})
    events = (n.get("timelineItems") or {}).get("nodes") or []
    for e in sorted(events, key=lambda e: e.get("submittedAt") or e.get("createdAt") or ""):
        kind, at = e.get("__typename"), e.get("submittedAt") or e.get("createdAt") or ""
        if kind == "PullRequestReview":
            who = e.get("author") or {}
            if not who.get("login") or who["login"].lower() == me or who.get("__typename") == "Bot" \
                    or e.get("state") in ("PENDING", "DISMISSED"):
                continue
            ok = e["state"] == "APPROVED"
            reviewed, state = True, "approved" if ok else "changes"
            step = {"at": at, "what": f"approved by {who['login']}" if ok else f"changes from {who['login']}",
                    "kind": "APPROVED" if ok else "CHANGES_REQUESTED"}
        elif kind == "ReviewRequestedEvent":
            if ((e.get("actor") or {}).get("login") or "").lower() != me:
                continue
            step, state = {"at": at, "what": "asked again" if reviewed else "asked for review", "kind": "asked"}, "in review"
        elif kind == "MergedEvent":
            step = {"at": at, "what": "merged", "kind": "merged"}
        elif kind == "ClosedEvent" and n["state"] != "MERGED":
            step = {"at": at, "what": "closed", "kind": "closed"}
        else:
            continue
        same = steps and steps[-1]["what"] == step["what"] and steps[-1]["at"][:13] == at[:13]
        if start <= at < end and not same:
            steps.append(step)
    if not steps:
        return None
    now = {"MERGED": "merged", "CLOSED": "closed"}.get(n["state"], "draft" if n.get("isDraft") else state)
    return {"number": n["number"], "title": n["title"], "url": n["url"], "repo": n["repository"]["nameWithOwner"],
            "steps": steps, "now": now}


def notes_done(projects, monday):
    """The user's own notes marked used in the week, per project mailbox."""
    start, end = monday.isoformat(), (monday + datetime.timedelta(days=7)).isoformat()
    out = []
    for p in projects:
        try:
            entries, last, _ = h0_mailbox.state(h0_mailbox.records(h0_mailbox.mailbox_path(p["ctx"], "backlog")))
        except (OSError, ValueError):
            continue
        for eid, m in last.items():
            e = (entries.get(eid) or {}).get("entry") or {}
            if m.get("mark") == "used" and start <= (m.get("at") or "") < end and h0_mailbox.note_type(e) == "reminder":
                out.append({"at": m["at"], "title": e.get("title") or eid, "project": p["name"]})
    return sorted(out, key=lambda x: x["at"])


def gather(me, day=None, repos=None, projects=(), scope="all"):
    """The week's log: {"monday", "sunday", "scope", "reviews", "work", "notes", "sums", "problems"}."""
    monday = monday_of(day)
    start, end = _utc(monday), _utc(monday + datetime.timedelta(days=7))
    problems, reviews, work = [], [], []
    for n in _nodes(me, monday, problems):
        if repos and n["repository"]["nameWithOwner"] not in repos:
            continue
        own = ((n.get("author") or {}).get("login") or "").lower() == me.lower()
        item = (_own if own else _reviewed)(n, me.lower(), start, end)
        if item:
            (work if own else reviews).append(item)
    for rows in (reviews, work):
        rows.sort(key=lambda r: r["steps"][-1]["at"])
    given = [s["kind"] for r in reviews for s in r["steps"]]
    got = [s["kind"] for r in work for s in r["steps"]]
    notes = notes_done(projects, monday)
    return {"monday": monday.isoformat(), "sunday": (monday + datetime.timedelta(days=6)).isoformat(), "scope": scope,
            "reviews": reviews, "work": work, "notes": notes, "problems": problems,
            "sums": {"reviewed": len(reviews), "reviews": len(given), "approved": given.count("APPROVED"),
                     "changes": given.count("CHANGES_REQUESTED"), "opened": got.count("opened"), "asked": got.count("asked"),
                     "received": got.count("APPROVED") + got.count("CHANGES_REQUESTED"), "merged": got.count("merged"),
                     "notes": len(notes)}}


def _n(n, one, many=None):
    """A count with its noun: singular for 1, else `many` or the noun plus s."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def summary(log):
    """The week in up to three sentences."""
    s, out = log["sums"], []
    if s["reviews"]:
        rest = s["reviews"] - s["approved"] - s["changes"]
        bits = [f"{s['approved']} approved" if s["approved"] else "", f"{s['changes']} with changes asked" if s["changes"] else "",
                f"{rest} with comments" if rest else ""]
        out.append(f"Reviewed {_n(s['reviewed'], 'PR')} in {_n(s['reviews'], 'review')}: {', '.join(b for b in bits if b)}.")
    bits = [f"{s['opened']} opened" if s["opened"] else "", f"asked for review {_n(s['asked'], 'time')}" if s["asked"] else "",
            f"{_n(s['received'], 'review')} received" if s["received"] else "", f"{s['merged']} merged" if s["merged"] else ""]
    if any(bits):
        out.append(f"Own PRs: {', '.join(b for b in bits if b)}.")
    if s["notes"]:
        out.append(f"{_n(s['notes'], 'note')} done.")
    return out or ["Nothing on GitHub or in the notes this week."]


def said(item):
    """An item's steps as one phrase: "asked for changes Tue, approved Thu"."""
    return ", ".join(f"{s['what']} {_day(s['at'])}" for s in item["steps"])


def line(item, reviews=False):
    """One item as a text line: number, title, author, its steps with weekdays and where it stands now."""
    times = f"reviewed {len(item['steps'])}×: " if reviews and len(item["steps"]) > 1 else ""
    who = f" ({item['author']})" if item.get("author") else ""
    return f"#{item['number']} {item['title']}{who}: {times}{said(item)}" + (f" · now {item['now']}" if item["now"] else "")


def text(log):
    """The week's log as plain text: the summary, then reviews, own work and notes done, then what could not be
    checked."""
    out = [f"week {log['monday']} to {log['sunday']} ({'all projects' if log['scope'] == 'all' else log['scope']})",
           *summary(log)]
    for title, rows, rev in (("reviews", log["reviews"], True), ("my work", log["work"], False)):
        out += [f"{title}:"] + [f"  {line(r, rev)}" for r in rows] if rows else []
    if log["notes"]:
        out += ["notes done:"] + [f"  {_day(n['at'])} {n['title']}" for n in log["notes"]]
    return "\n".join(out + [f"could not check: {p}" for p in log["problems"]])


def _short(iso):
    """An ISO date as day.month ("7.03")."""
    d = datetime.date.fromisoformat(iso[:10])
    return f"{d.day}.{d.month:02d}"


def _item(r):
    """One PR's row on the week page: link, title, author, its steps as coloured dots, and where it stands now."""
    e = html.escape
    steps = "".join(f'<span class="step"><span class="dot {TONE.get(s["kind"], "")}"></span>{e(s["what"])} {_day(s["at"])}</span>'
                    for s in r["steps"])
    who = f' <i>· {e(r["author"])}</i>' if r.get("author") else ""
    return (f'<li><span class="ref"><a href="{e(r["url"])}" target="_blank" rel="noopener">PR #{r["number"]}</a></span>'
            f'<div><div class="t">{e(r["title"])}{who}</div><div class="steps">{steps}</div></div>'
            + (f'<span class="now">{e(r["now"])}</span>' if r["now"] else "") + "</li>")


def page(log):
    """The week's log as a standalone HTML page: summary, reviews, own work, notes done and what could not be
    checked."""
    e = html.escape
    where = "all projects" if log["scope"] == "all" else log["scope"]
    title = f"Week {_short(log['monday'])} – {_short(log['sunday'])}.{log['sunday'][:4]}"
    body = [f'<a class="back" href="index.html">← today</a><h1>{title}<small>{e(where)}</small></h1>',
            '<div class="sum">' + "".join(f"<p>{e(s)}</p>" for s in summary(log)) + "</div>"]
    for name, rows in (("Reviews", log["reviews"]), ("My work", log["work"])):
        inner = f'<ul>{"".join(_item(r) for r in rows)}</ul>' if rows else '<p class="none">nothing</p>'
        body.append(f"<h2>{name} <small>{len(rows)}</small></h2>{inner}")
    if log["notes"]:
        notes = "".join(f'<li><span class="ref">{_day(n["at"])}</span><div class="t">{e(n["title"])}</div></li>' for n in log["notes"])
        body.append(f'<h2>Notes done <small>{len(log["notes"])}</small></h2><ul>{notes}</ul>')
    if log["problems"]:
        body.append("<h2>Could not check</h2>" + "".join(f'<p class="none">{e(p)}</p>' for p in log["problems"]))
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>h0 week log · {title} · {e(where)}</title>{h0_page.style(CSS)}</head>\n"
            f"<body><main>{''.join(body)}</main></body></html>\n")


def as_json(log):
    """The log as the desk reads it (`h0-today.py --week … --json`): the log itself, its summary lines,
    and each step's weekday as the page says it, so every reader words the week the same."""
    def item(r):
        return dict(r, steps=[dict(s, day=_day(s["at"])) for s in r["steps"]])

    return dict(log, summary=summary(log), reviews=[item(r) for r in log["reviews"]],
                work=[item(r) for r in log["work"]],
                notes=[dict(n, day=_day(n["at"])) for n in log["notes"]])


def write(log, folder):
    """Writes the week's page into the day page's folder and lists it there; returns its path."""
    import h0_today_page
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"week-{log['monday']}.html")
    h0_roadmap_map.write_file(path, page(log))
    h0_today_page.write_index(folder)
    return path
