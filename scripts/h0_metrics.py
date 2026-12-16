"""h0 at a glance: one local page on where the machine time went across the project's tasks.

    python3 -I h0-queue.py [--ctx <_h0_context>] report --html [--since YYYY-MM-DD] [--no-estimate]

Writes <ctx>/metrics/report.html: four numbers (machine time, usage tokens, tasks, stopped
stage runs), one line saying where most time went, the time split by kind of work, one bar per
task split the same way with its failed and blocked stages marked, and the stages ranked by
time with how often each stopped. Hover any bar for its numbers; a table view holds them all.

Time is machine time: each stage run from start to end (the queue's metrics/stage-runs.jsonl,
else the task's history); waiting for the user is not counted. Tokens come from the same row or
the run's cap.log; a run with neither gets an estimate from the project's Claude Code session
logs (h0_report.SessionLogs), kept in metrics/token-estimates.json so the next page is quick;
--no-estimate skips that. Light and dark follow the system. Never published by the script.
"""

import datetime
import html
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_page
import h0_qbase
import h0_report
import h0_tbase

GROUPS = (
    ("plan", "Planning", ("refine", "plan", "plan-check", "research", "gather", "findings", "restack")),
    ("build", "Building", ("implement",)),
    ("review", "Review", ("self-check", "review")),
    ("wrap", "Proof & PR", ("proof", "pr-draft", "handover")),
    ("feedback", "Feedback", ("snapshot", "assess", "decide", "fix", "replies")),
)
GROUP_OF = {s: g for g, _, stages in GROUPS for s in stages}
NAMES = {g: n for g, n, _ in GROUPS}
ORDER = [s for _, _, stages in GROUPS for s in stages]
PAUSE = ('<svg class="ic" viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"><rect x="2" y="1.5" width="2.6" '
         'height="9" rx="1" fill="currentColor"/><rect x="7.4" y="1.5" width="2.6" height="9" rx="1" fill="currentColor"/></svg>')
STATUS = {"done": "done", "waiting:user": "waiting for you", "waiting:maintainer": "in review", "running": "running"}
CSS = """
:root { --plan: #2a78d6; --build: #eb6834; --review: #1baf7a; --wrap: #eda100; --feedback: #e87ba4; --on: #ffffff; --on-wrap: #0b0b0b; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --plan: #3987e5; --build: #d95926; --review: #199e70; --wrap: #c98500; --feedback: #d55181; --on-wrap: #ffffff; } }
:root[data-theme="dark"] { --plan: #3987e5; --build: #d95926; --review: #199e70; --wrap: #c98500; --feedback: #d55181; --on-wrap: #ffffff; }
main { max-width: 1080px; margin: 0 auto; padding: 28px 24px 60px; }
header h1 { margin: 0; font-size: 22px; } header p { margin: 4px 0 0; color: var(--muted); font-size: 13px; }
.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 22px 0 14px; }
.tile { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.tile .k { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
.tile .v { font-size: 26px; font-weight: 650; margin-top: 2px; font-variant-numeric: tabular-nums; }
.tile .d { font-size: 12px; color: var(--muted); min-height: 1.3em; }
.headline { font-size: 17px; margin: 8px 0 22px; }
section { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; margin-top: 16px; }
h2 { margin: 0 0 12px; font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
.split { display: flex; gap: 2px; height: 34px; border-radius: 6px; overflow: hidden; }
.split .seg { display: flex; align-items: center; padding: 0 8px; color: var(--on); font-size: 13px; white-space: nowrap; overflow: hidden; }
.split .s-wrap { color: var(--on-wrap); } .split .seg b { font-weight: 600; margin-right: 4px; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 10px; font-size: 13px; color: var(--muted); }
.lg { display: inline-flex; align-items: center; gap: 6px; } .lg em { font-style: normal; color: var(--muted); font-variant-numeric: tabular-nums; }
.sw { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
.seg { flex: 0 0 auto; min-width: 2px; }
.s-plan { background: var(--plan); } .s-build { background: var(--build); } .s-review { background: var(--review); }
.s-wrap { background: var(--wrap); } .s-feedback { background: var(--feedback); }
ol { list-style: none; margin: 0; padding: 0; }
.tasks li, .stages li { display: grid; grid-template-columns: 230px minmax(0, 1fr) 92px; gap: 4px 14px; align-items: center;
  padding: 8px 0; border-top: 1px solid var(--line); }
.tasks li:first-child, .stages li:first-child { border-top: 0; }
.who b { font-size: 13px; } .ttl { font-size: 12.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.st { font-size: 11px; color: var(--muted); margin-left: 4px; }
.st-blocked { color: var(--bad); } .st-waiting-for-you { color: var(--wait); } .st-done { color: var(--good); }
.track { height: 16px; } .bar { display: flex; gap: 2px; height: 100%; min-width: 2px; }
.bar .seg:last-child { border-radius: 0 4px 4px 0; }
.num { text-align: right; font-variant-numeric: tabular-nums; font-size: 13px; line-height: 1.25; }
.num span { display: block; color: var(--muted); font-size: 11.5px; }
.marks { grid-column: 2 / 4; display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; }
.marks:empty { display: none; }
.stop { display: inline-flex; align-items: center; gap: 4px; } .st-superseded { color: var(--muted); text-decoration: line-through; }
.stop em { font-style: normal; color: var(--muted); } .stop.bad { color: var(--bad); } .stop.wait { color: var(--wait); }
.stages li { grid-template-columns: 110px minmax(0, 1fr) 150px; }
.stages .marks { grid-column: 2 / 4; }
.sn { font-size: 13px; font-weight: 600; }
details { margin-top: 16px; } summary { color: var(--muted); font-size: 13px; }
table { width: 100%; margin-top: 10px; font-size: 12.5px; }
th, td { padding: 5px 6px; border-top: 1px solid var(--line); border-bottom: 0; }
td.r { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.tablewrap { overflow-x: auto; }
#tip { position: fixed; pointer-events: none; background: var(--fg); color: var(--bg); font-size: 12.5px;
  padding: 5px 8px; border-radius: 6px; display: none; max-width: 320px; z-index: 9; }
.seg[data-tip]:hover { filter: brightness(1.08); }
@media (max-width: 700px) { main { padding: 18px 16px 40px; } .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .tasks li, .stages li { grid-template-columns: minmax(0, 1fr) 84px; } .tasks .who, .stages .sn { grid-column: 1 / 3; }
  .marks, .stages .marks { grid-column: 1 / 3; } .split .seg b, .split .seg { font-size: 0; } }
"""
JS = """
const tip = document.getElementById('tip');
document.addEventListener('mousemove', e => {
  const t = e.target.closest('[data-tip]');
  if (!t) { tip.style.display = 'none'; return; }
  tip.textContent = t.dataset.tip; tip.style.display = 'block';
  const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  tip.style.left = x + 'px'; tip.style.top = (e.clientY + 16) + 'px';
});
"""
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{css}</style></head>
<body><main>
<header><h1>h0 at a glance · {project}</h1><p>{period}{since} · machine time, waiting for you not counted · updated {updated}</p></header>
<div class="tiles">{tiles}</div>
<p class="headline">{headline}</p>
<section><h2>Where the time went</h2><div class="split">{split}</div><div class="legend">{legend}</div></section>
<section><h2>Per task, longest first</h2><ol class="tasks">{rows}</ol></section>
<section><h2>Stages, by total time</h2><ol class="stages">{stages}</ol></section>
<details><summary>Show as a table</summary><div class="tablewrap"><table>
<tr><th>Task</th><th>Title</th><th>Status</th>{head}<th>Total</th><th>Tokens</th><th>Stopped</th></tr>{table}</table></div></details>
</main><div id="tip" role="tooltip"></div><script>{js}</script></body></html>
"""


class CachedLogs:
    """Session-log token estimates, remembered per run id in metrics/token-estimates.json."""

    def __init__(self, ctx):
        self.path = os.path.join(ctx, "metrics", "token-estimates.json")
        self.logs = h0_report.SessionLogs([os.path.dirname(ctx)])
        try:
            with open(self.path, encoding="utf-8") as f:
                self.known = json.load(f)
        except (OSError, ValueError):
            self.known = {}
        self.dirty = False

    def tokens(self, run, start, end):
        """The run's estimated tokens from the session logs; remembered once the run has ended."""
        if run in self.known:
            return self.known[run]
        got = self.logs.tokens(run, start, end)
        if run and end:
            self.known[run] = got
            self.dirty = True
        return got

    def save(self):
        """Writes the estimates file when an estimate was added."""
        if self.dirty:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            h0_qbase.write_json(self.path, self.known)


def ref(it):
    """How the page names a task: its PR for a review or feedback, else its issue, else its id."""
    if it["kind"] == "review" and it.get("pr"):
        return f"PR #{it['pr']} review"
    if it["kind"] == "feedback" and it.get("pr"):
        return f"PR #{it['pr']} feedback"
    return f"#{it['issue']}" if it.get("issue") else it["id"]


def status(it):
    """The task's status in the page's words."""
    st = it.get("status") or ""
    if it.get("superseded_by"):
        return "superseded"
    return "blocked" if st.startswith("blocked:") else STATUS.get(st, "in progress")


def day(t):
    """The timestamp's local date as YYYY-MM-DD."""
    return datetime.datetime.fromtimestamp(t).date().isoformat()


def when(t):
    """The timestamp as "15 Dec 14:05"; "" without one."""
    return datetime.datetime.fromtimestamp(t).strftime("%d %b %H:%M") if t else ""


def gather(ctx, since=None, estimate=True):
    """One row per task with stage runs since `since`: time and tokens per kind of work, stops; longest first.
    With estimate, runs without tokens get them from session logs, cached in token-estimates.json."""
    logs = CachedLogs(ctx) if estimate else None
    tasks = []
    for d in h0_tbase.all_task_dirs(ctx):
        try:
            it = h0_tbase.load(d)
        except (OSError, ValueError):
            continue
        runs, _ = h0_report.stage_runs(ctx, d, it, logs)
        runs = [r for r in runs if r["minutes"] and r["base"] in GROUP_OF
                and not (since and r["start"] and day(r["start"]) < since)]
        if not runs:
            continue
        groups = {g: {"minutes": 0.0, "tokens": 0, "runs": 0} for g, _, _ in GROUPS}
        for r in runs:
            g = groups[GROUP_OF[r["base"]]]
            g["minutes"] += r["minutes"]
            g["tokens"] += r["tokens"] or 0
            g["runs"] += 1
        title = it.get("title") or it["id"]
        tasks.append({"id": it["id"], "ref": ref(it), "title": title if title not in (it["id"], ref(it)) else "",
                      "status": status(it), "groups": groups, "runs": runs,
                      "minutes": sum(r["minutes"] for r in runs),
                      "tokens": sum(r["tokens"] or 0 for r in runs),
                      "estimated": sum(r["tokens"] or 0 for r in runs if r["est"]),
                      "unknown": sum(1 for r in runs if r["tokens"] is None),
                      "stops": [{"stage": r["stage"], "outcome": r["outcome"],
                                 "at": when(r["start"])}
                                for r in runs if r["outcome"] in ("failed", "blocked")],
                      "first": min((r["start"] for r in runs if r["start"]), default=None),
                      "last": max((r["end"] for r in runs if r["end"]), default=None)})
    if logs:
        logs.save()
    seen = {}
    for t in tasks:
        seen.setdefault(t["ref"], []).append(t)
    for same in (v for v in seen.values() if len(v) > 1):
        for t in same:
            tail = t["id"].rsplit("-", 1)[-1]
            if len(tail) == 1:
                t["ref"] += f" · variant {tail}"
    tasks.sort(key=lambda t: -t["minutes"])
    return tasks


def stages(tasks):
    """One row per stage across the tasks: runs, total and median minutes, failed and blocked; by total time."""
    by = {}
    for t in tasks:
        for r in t["runs"]:
            s = by.setdefault(r["base"], {"minutes": [], "failed": 0, "blocked": 0})
            s["minutes"].append(r["minutes"])
            if r["outcome"] in ("failed", "blocked"):
                s[r["outcome"]] += 1
    rows = [{"stage": k, "group": GROUP_OF[k], "runs": len(v["minutes"]), "total": sum(v["minutes"]),
             "median": statistics.median(v["minutes"]), "failed": v["failed"], "blocked": v["blocked"]}
            for k, v in by.items()]
    return sorted(rows, key=lambda r: -r["total"])


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def hours(minutes):
    """Minutes as "N min", or as hours from 90 minutes on."""
    return f"{minutes / 60:.1f} h" if minutes >= 90 else f"{minutes:.0f} min"


def tok(n):
    """A token count as 1.2M, 800k or the plain number."""
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(int(n))


def headline(tasks, totals, stage_rows):
    """The page's summary line: where most time went, the stage that stopped most, the quickest finished build."""
    total = sum(totals.values()) or 1
    top = sorted(totals.items(), key=lambda kv: -kv[1])
    parts = [f"Most machine time went to {NAMES[top[0][0]].lower()} ({top[0][1] / total:.0%})"]
    if len(top) > 1 and top[1][1]:
        parts[0] += f", then {NAMES[top[1][0]].lower()} ({top[1][1] / total:.0%})"
    worst = max(stage_rows, key=lambda r: r["failed"] + r["blocked"], default=None)
    if worst and worst["failed"] + worst["blocked"]:
        parts.append(f"{worst['stage']} stopped most often ({worst['failed'] + worst['blocked']} of {worst['runs']} runs)")
    built = [t for t in tasks if t["status"] == "done" and t["groups"]["build"]["minutes"]]
    if built:
        fast = min(built, key=lambda t: t["minutes"])
        parts.append(f"quickest finished build: {fast['ref']}, {hours(fast['minutes'])}")
    return ". ".join(p[:1].upper() + p[1:] for p in parts) + "."


def esc(s):
    return html.escape(str(s), quote=True)


def seg_bar(groups, scale, label=""):
    """A bar's segments, one per kind of work with time, sized against `scale` minutes, each with hover text."""
    out = []
    for g, name, _ in GROUPS:
        m = groups[g]["minutes"]
        if not m:
            continue
        tip = f"{label}{name}: {hours(m)}, {groups[g]['runs']} run{'s' if groups[g]['runs'] != 1 else ''}" \
              + (f", {tok(groups[g]['tokens'])} tokens" if groups[g]["tokens"] else "")
        out.append(f'<span class="seg s-{g}" style="flex-basis:{m / scale * 100:.3f}%" data-tip="{esc(tip)}"></span>')
    return "".join(out)


def stop_marks(r):
    """The failed and blocked marks of a stage row; "" when it never stopped."""
    out = f'<span class="stop bad">✕ {r["failed"]} failed</span>' if r["failed"] else ""
    return out + (f'<span class="stop wait">{PAUSE} {r["blocked"]} blocked</span>' if r["blocked"] else "")


def render(ctx, tasks, since=None, now=None):
    """The whole report page as HTML."""
    now = now or datetime.datetime.now()
    project = os.path.basename(os.path.dirname(os.path.realpath(ctx)))
    totals = {g: sum(t["groups"][g]["minutes"] for t in tasks) for g, _, _ in GROUPS}
    tokens = {g: sum(t["groups"][g]["tokens"] for t in tasks) for g, _, _ in GROUPS}
    all_min = sum(totals.values())
    all_tok = sum(t["tokens"] for t in tasks)
    est = sum(t["estimated"] for t in tasks)
    unknown = sum(t["unknown"] for t in tasks)
    runs = sum(len(t["runs"]) for t in tasks)
    failed = sum(1 for t in tasks for s in t["stops"] if s["outcome"] == "failed")
    blocked = sum(1 for t in tasks for s in t["stops"] if s["outcome"] == "blocked")
    done = sum(1 for t in tasks if t["status"] == "done")
    first = min((t["first"] for t in tasks if t["first"]), default=None)
    last = max((t["last"] for t in tasks if t["last"]), default=None)
    fmt = datetime.datetime.fromtimestamp
    period = f"{fmt(first):%d %b} – {fmt(last):%d %b %Y}" if first and last else "no runs yet"
    stage_rows = stages(tasks)

    tiles = [("Machine time", hours(all_min), f"{runs} stage runs"),
             ("Usage", f"{tok(all_tok)} tokens", (f"{tok(est)} estimated from session logs" if est else "")
              + (f"{', ' if est else ''}{unknown} runs unknown" if unknown else "")),
             ("Tasks", str(len(tasks)), f"{done} done"),
             ("Stopped", f"{failed + blocked} runs", f"{failed} failed · {blocked} blocked")]
    tiles_html = "".join(f'<div class="tile"><div class="k">{esc(k)}</div><div class="v">{esc(v)}</div>'
                         f'<div class="d">{esc(d)}</div></div>' for k, v, d in tiles)

    split = []
    for g, name, _ in GROUPS:
        if not totals[g]:
            continue
        pct = totals[g] / (all_min or 1)
        tip = f"{name}: {hours(totals[g])} ({pct:.0%})" + (f", {tok(tokens[g])} tokens" if tokens[g] else "")
        inner = f'<b>{esc(name)}</b> {pct:.0%}' if pct >= 0.09 else ""
        split.append(f'<span class="seg s-{g}" style="flex-basis:{pct * 100:.3f}%" data-tip="{esc(tip)}">{inner}</span>')
    legend = "".join(f'<span class="lg"><i class="sw s-{g}"></i>{esc(n)} <em>{hours(totals[g])}</em></span>'
                     for g, n, _ in GROUPS if totals[g])

    scale = max((t["minutes"] for t in tasks), default=1) or 1
    rows = []
    for t in tasks:
        fails = [s for s in t["stops"] if s["outcome"] == "failed"]
        blocks = [s for s in t["stops"] if s["outcome"] == "blocked"]
        marks = ""
        if fails:
            names = ", ".join(sorted({s["stage"].split(":")[0] for s in fails}))
            marks += f'<span class="stop bad" title="failed: {esc(names)}">✕ {len(fails)} failed <em>{esc(names)}</em></span>'
        if blocks:
            names = ", ".join(sorted({s["stage"].split(":")[0] for s in blocks}))
            marks += f'<span class="stop wait" title="blocked: {esc(names)}">{PAUSE} blocked <em>{esc(names)}</em></span>'
        rows.append(
            f'<li><div class="who"><b>{esc(t["ref"])}</b> <span class="st st-{esc(t["status"].replace(" ", "-"))}">'
            f'{esc(t["status"])}</span><div class="ttl" title="{esc(t["title"])}">{esc(t["title"])}</div></div>'
            f'<div class="track"><div class="bar" style="width:{t["minutes"] / scale * 100:.3f}%">'
            f'{seg_bar(t["groups"], t["minutes"], t["ref"] + " · ")}</div></div>'
            f'<div class="num"><b>{hours(t["minutes"])}</b><span>{tok(t["tokens"]) + " tok" if t["tokens"] else "–"}'
            f'</span></div><div class="marks">{marks}</div></li>')

    smax = max((r["total"] for r in stage_rows), default=1) or 1
    srows = "".join(
        f'<li><span class="sn">{esc(r["stage"])}</span><div class="track"><div class="bar" style="width:{r["total"] / smax * 100:.3f}%">'
        f'<span class="seg s-{r["group"]}" style="flex-basis:100%" data-tip="{esc(r["stage"])}: {hours(r["total"])} over '
        f'{plural(r["runs"], "run")}, typical run {hours(r["median"])}"></span></div></div>'
        f'<span class="num"><b>{hours(r["total"])}</b><span>{plural(r["runs"], "run")} · typical {hours(r["median"])}</span></span>'
        f'<span class="marks">{stop_marks(r)}</span></li>'
        for r in stage_rows)

    head = "".join(f"<th>{esc(n)}</th>" for _, n, _ in GROUPS)
    table = "".join(
        f'<tr><td>{esc(t["ref"])}</td><td>{esc(t["title"])}</td><td>{esc(t["status"])}</td>'
        + "".join(f'<td class="r">{hours(t["groups"][g]["minutes"]) if t["groups"][g]["minutes"] else ""}</td>' for g, _, _ in GROUPS)
        + f'<td class="r"><b>{hours(t["minutes"])}</b></td><td class="r">{tok(t["tokens"]) if t["tokens"] else ""}</td>'
        f'<td>{esc(", ".join(s["stage"] + " " + s["outcome"] for s in t["stops"]))}</td></tr>' for t in tasks)

    return PAGE.format(
        title=esc(f"h0 at a glance · {project}"), project=esc(project), period=esc(period),
        since=esc(f" · since {since}" if since else ""), updated=esc(now.strftime("%d %b %H:%M")),
        tiles=tiles_html, headline=esc(headline(tasks, totals, stage_rows)) if tasks else "No stage runs yet.",
        split="".join(split), legend=legend, rows="".join(rows), stages=srows, head=head, table=table,
        css=h0_page.css(CSS), js=JS)


def write(ctx, since=None, estimate=True, out=None):
    """Writes the report page (metrics/report.html unless `out`) atomically; (path, task rows).
    The default page is also added to the project's list of pages."""
    tasks = gather(ctx, since, estimate)
    out = out or os.path.join(ctx, "metrics", "report.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render(ctx, tasks, since))
    os.replace(tmp, out)
    if out == os.path.join(ctx, "metrics", "report.html"):
        try:
            import h0_artifacts
            h0_artifacts.add(ctx, "measurement", "Where the time went", out, skill="h0-queue",
                             summary=f"{len(tasks)} tasks: time, tokens and stopped stages per stage"
                             + (f" since {since}" if since else ""))
        except Exception:  # noqa: BLE001 - the page is written whatever the list says
            pass
    return out, tasks


