"""Did a merged fix make its production error go away? Read-only, from the error tracker's counts.

    python3 -I h0-errors.py --ctx <_h0_context> outcomes [--days 90]

Cases: merged PRs of the profile's tracker repo from the last --days that name a tracker issue (its
short id, or its URL), and h0 tasks created from one (`source: <kind>:<short id>`). Per issue, the
tracker's daily event counts in two 14-day windows: before the merge, and from a week after it
(time for the fix to be deployed). Verdict: gone (no events after), dropped (at most a fifth),
still there, too rare to tell (under 5 before), too early (the after window is not over), not merged.

Writes <ctx>/errors/outcomes.md and outcomes.json (only ids, cleaned titles, dates and counts; no
event data, no people). Changes nothing in the tracker or on GitHub.
"""
import datetime as dt
import json
import os
import re
import urllib.parse

import h0_errors
import h0_finished
import h0_roadmap_map

WINDOW = 14
DEPLOY = 7
RARE = 5
DAY = dt.timedelta(days=1)
ORDER = ["gone", "dropped", "still there", "too early", "not merged", "too rare to tell", "not found in the tracker"]


def parse(ts):
    """The datetime of an ISO timestamp, a trailing Z read as UTC."""
    return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def iso(t):
    """The time as the tracker's start/end parameter: ISO to the second, no timezone."""
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def refs_in(text, conf):
    """Tracker issues the text names, in order and once each: short ids of the profile's projects and issue URLs."""
    slugs = [re.escape(s.upper()) for s in sorted(conf.get("projects") or [], key=len, reverse=True)]
    out = []
    if slugs:
        out += re.findall(r"\b((?:" + "|".join(slugs) + r")-[0-9A-Z]+)\b", text or "")
    out += re.findall(r"sentry\.io/(?:organizations/[\w-]+/)?issues/(\d+)", text or "")
    return list(dict.fromkeys(out))


def linked_prs(conf, since, gh=h0_finished.gh):
    """([{pr, merged, refs}] of merged PRs since `since` naming a tracker issue, oldest first; problem or None).
    Searches GitHub; with no tracker repo or a failed search, no cases and the reason."""
    repo = (conf.get("tracker") or {}).get("repo")
    if not repo:
        return [], "no tracker repo in the profile"
    found = {}
    for term in [s.upper() for s in conf.get("projects") or []] + ["sentry.io/"]:
        prs, err = gh("search", "prs", term, "--repo", repo, "--merged", "--merged-at", f">={since:%Y-%m-%d}",
                      "--limit", "300", "--json", "number,title,body,closedAt")
        if err:
            return [], f"GitHub search failed: {err}"
        for p in prs or []:
            refs = refs_in((p.get("title") or "") + "\n" + (p.get("body") or ""), conf)
            if refs:
                found[p["number"]] = {"pr": p["number"], "merged": p["closedAt"], "refs": refs}
    return sorted(found.values(), key=lambda c: c["merged"]), None


def task_cases(ctx, kind, gh=h0_finished.gh, repo=None):
    """[{task, pr, merged, refs}] of h0 tasks made from a tracker issue; merged is asked of GitHub, None if not."""
    out = []
    for t in h0_errors.tasks(ctx):
        src = str(t.get("source") or "")
        if not src.startswith(kind + ":"):
            continue
        merged = None
        if t.get("pr") and repo:
            pr, _ = gh("pr", "view", str(t["pr"]), "--repo", repo, "--json", "mergedAt")
            merged = (pr or {}).get("mergedAt")
        out.append({"task": t["id"], "pr": t.get("pr"), "merged": merged, "refs": [src.split(":", 1)[1]]})
    return out


def issue_of(conf, token, ref, get):
    """The tracker issue for a numeric id or a short id, or None when the tracker doesn't know it."""
    if ref.isdigit():
        return get(conf, token, f"organizations/{conf['org']}/issues/{ref}/")
    return (get(conf, token, f"organizations/{conf['org']}/shortids/{ref.upper()}/") or {}).get("group")


def daily(conf, token, issue, start, end, get):
    """The issue's event count between start and end, summed from the tracker's daily counts."""
    q = urllib.parse.urlencode({"query": f"issue:{issue['shortId']}", "interval": "1d", "yAxis": "count()",
                                "project": (issue.get("project") or {}).get("id") or "",
                                "start": iso(start), "end": iso(end)})
    data = (get(conf, token, f"organizations/{conf['org']}/events-stats/?{q}") or {}).get("data") or []
    return sum(int((v[0] if v else {}).get("count") or 0) for _, v in data)


def verdict(before, after, complete):
    """Whether the fix worked, from event counts before and after the merge and whether the after window is over."""
    if before < RARE:
        return "too rare to tell"
    if not complete:
        return "too early"
    if after == 0:
        return "gone"
    if after * 5 <= before:
        return "dropped"
    return "still there"


def measure(conf, token, case, now, get):
    """One row per tracker issue the case names: counts before and after the merge and the verdict.
    An issue of a project outside the profile's is left out."""
    rows = []
    for ref in case["refs"]:
        row = {"ref": ref, "pr": case.get("pr"), "task": case.get("task"), "merged": case.get("merged")}
        issue = issue_of(conf, token, ref, get)
        if not issue:
            rows.append({**row, "verdict": "not found in the tracker"})
            continue
        if conf.get("projects") and (issue.get("project") or {}).get("slug") not in conf["projects"]:
            continue
        row.update(ref=issue["shortId"], title=h0_errors.clean(issue.get("title") or "", 90),
                   status=issue.get("substatus") or issue.get("status"), last_seen=issue.get("lastSeen"))
        if not case.get("merged"):
            rows.append({**row, "verdict": "not merged"})
            continue
        m = parse(case["merged"])
        a0, a1 = m + DEPLOY * DAY, m + (DEPLOY + WINDOW) * DAY
        row["before"] = daily(conf, token, issue, m - WINDOW * DAY, m, get)
        row["after"] = daily(conf, token, issue, a0, min(a1, now), get) if now > a0 else 0
        row["verdict"] = verdict(row["before"], row["after"], now >= a1)
        rows.append(row)
    return rows


def outcomes(ctx, days=90, now=None, get=None, gh=h0_finished.gh, conf=None):
    """(rows, problem): one row per issue and PR across linked PRs and tracker tasks, problem from the PR search."""
    conf = conf or h0_errors.config(ctx)
    token = h0_errors.token_of(conf)
    get = get or h0_errors.sentry_get
    now = now or dt.datetime.now(dt.timezone.utc)
    cases, problem = linked_prs(conf, now - days * DAY, gh)
    repo = (conf.get("tracker") or {}).get("repo")
    tcases = task_cases(ctx, conf["kind"], gh, repo)
    by_pr = {c["pr"]: c for c in cases}
    for t in tcases:
        if t["pr"] in by_pr:
            by_pr[t["pr"]]["task"] = t["task"]
        else:
            cases.append(t)
    rows, seen = [], set()
    for c in cases:
        for r in measure(conf, token, c, now, get):
            key = (r["ref"], r.get("pr"))
            if key not in seen:
                seen.add(key)
                rows.append(r)
    return rows, problem


def markdown(rows, days, problem=None, now=None):
    """outcomes.md: how many fixes worked, then one table row per issue ordered by verdict."""
    now = now or dt.datetime.now(dt.timezone.utc)
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in ORDER}
    judged = counts["gone"] + counts["dropped"] + counts["still there"]
    lines = [f"# Fixes in production, {now:%Y-%m-%d}", "",
             (f"Merged PRs of the last {days} days naming a tracker issue, and h0 tasks made from one. Events in "
             f"{WINDOW} days before the merge vs {WINDOW} days from {DEPLOY} days after it."), ""]
    if problem:
        lines += [f"Not complete: {problem}", ""]
    lines += [f"**{counts['gone'] + counts['dropped']} of {judged} fixes worked** "
              f"({counts['gone']} gone, {counts['dropped']} dropped, {counts['still there']} still there); "
              + ", ".join(f"{counts[v]} {v}" for v in ORDER[3:] if counts[v]), "",
              "| issue | PR | task | merged | before | after | verdict | tracker status | title |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in sorted(rows, key=lambda r: (ORDER.index(r["verdict"]), r.get("merged") or "")):
        lines.append("| " + " | ".join(str(x) for x in (
            r["ref"], f"#{r['pr']}" if r.get("pr") else "-", r.get("task") or "-", (r.get("merged") or "-")[:10],
            r.get("before", "-"), r.get("after", "-"), r["verdict"], r.get("status") or "-",
            (r.get("title") or "").replace("|", "/"))) + " |")
    return "\n".join(lines) + "\n"


def write(ctx, rows, days, problem=None):
    """Writes errors/outcomes.md and outcomes.json under the context folder; (path of the .md, its text)."""
    d = os.path.join(ctx, "errors")
    os.makedirs(d, exist_ok=True)
    md = markdown(rows, days, problem)
    h0_roadmap_map.write_file(os.path.join(d, "outcomes.md"), md)
    h0_roadmap_map.write_file(os.path.join(d, "outcomes.json"), json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    return os.path.join(d, "outcomes.md"), md
