"""h0 task report: one self-contained HTML page per task on how the work went.

    python3 -I h0-report.py [--ctx <_h0_context>] <task id | issue | roadmap id> [-o <page.html>]

Writes <task dir>/report.html (or -o): what the user got, the decisions, what the reviews found,
time and tokens, where the flow stumbled, and the technical detail folded. It reads only what
the task already holds (task.json history, <ctx>/metrics/stage-runs.jsonl, questions.md,
decisions.jsonl, notes.jsonl, handover.md, pr-draft.md, task.md, ac-matrix.md, follow-ups.md,
self-check reports and screens, the task branch's git log) and quotes the stages' own lines;
every number is computed here. A stage run with no token count in stage-runs.jsonl or its
cap.log gets one from the Claude Code session logs of the project (assistant usage between the
run's start and end, in sessions that mention the run id), marked as an estimate.

The page is in the profile's `language:` (templates/lang/<code>.json; English when h0 has no words for
it), works offline (inline CSS, SVG and screenshots), follows the system's light or
dark mode. This script never publishes it; a Claude session can, on request.
"""

import argparse
import base64
import datetime
import glob
import html
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h0_lang
import h0_mailbox
import h0_page
import h0_qbase
import h0_qcost
import h0_qquestions
import h0_qreport
import h0_roadmap_map
import h0_tbase
import h0_tchecks
import h0_tlife

IMAGE_BUDGET = 6_000_000
PHONE = re.compile(r"-(3[2-9]\d|4[0-2]\d)\.png$")
STATUS_MARK = (("not tested by design", "design"), ("not checked", "unchecked"), ("not covered", "missing"), ("missing", "missing"),
               ("unproven", "missing"), ("partial", "partial"), ("covered", "done"), ("proven", "done"),
               ("done", "done"))
FINDING_COLS = (("id", ("id",)), ("sev", ("severity",)), ("text", ("what goes wrong", "finding", "claim")),
                ("commit", ("commit",)))
GAP_CAP = 300
SEVERITY = ("critical", "major", "minor")
URL_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
LINK_SCHEMES = ("http", "https", "file", "mailto")
URL_IGNORED = re.compile(r"[\x00-\x20]")
CSS = """
:root{--auto:var(--info);--inter:var(--run);--okbg:color-mix(in srgb,var(--good) 13%,var(--panel));
--warnbg:color-mix(in srgb,var(--wait) 15%,var(--panel));--badbg:color-mix(in srgb,var(--bad) 13%,var(--panel));
--infobg:color-mix(in srgb,var(--info) 13%,var(--panel))}
body{font-size:16px;line-height:1.55}
main{max-width:780px;margin:0 auto;padding:24px 16px 48px}
header .kicker{color:var(--muted);font-size:13px;letter-spacing:.04em;text-transform:uppercase}
h1{font-size:26px;line-height:1.25;margin:6px 0 10px}
h2{font-size:20px;margin:0 0 12px}
h3{font-size:15px;margin:20px 0 6px;color:var(--muted)}
section{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px 18px 14px;margin:16px 0}
.summary{font-size:17px;margin:0 0 6px}
.pill{display:inline-block;padding:3px 10px;border:0;font-weight:600;font-size:14px;cursor:default}
.pill.ok{background:var(--okbg);color:var(--good)}.pill.wait{background:var(--warnbg);color:var(--wait)}
.pill.bad{background:var(--badbg);color:var(--bad)}.pill.info{background:var(--infobg);color:var(--info)}
.note{color:var(--muted);font-size:13px}
ul{padding-left:20px;margin:6px 0}li{margin:4px 0}
ul.acs{list-style:none;padding:0}
.ac{display:flex;gap:10px;align-items:flex-start;padding:6px 0;border-top:1px solid var(--line)}
.ac:first-child{border-top:0}
.ac .mark{flex:0 0 22px;height:22px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;
font-size:13px;font-weight:700;background:var(--chip);color:var(--muted)}
.ac.done .mark{background:var(--okbg);color:var(--good)}.ac.partial .mark,.ac.design .mark{background:var(--warnbg);color:var(--wait)}
.ac.missing .mark{background:var(--badbg);color:var(--bad)}
details{margin:4px 0}details.more{display:inline}details.more summary{display:inline;font-size:13px}
details.more[open]{display:block;color:var(--muted);font-size:14px}details summary{color:var(--muted);font-size:14px}
section.tech details{border-top:1px solid var(--line);padding:8px 0}
.tag{display:inline-block;font-size:12px}
.tag.warn{background:var(--warnbg);color:var(--wait);border-color:transparent}
ul.findings{list-style:none;padding:0}ul.findings li{display:flex;gap:8px;align-items:baseline}
.sev{flex:0 0 auto;display:inline-block;min-width:64px;text-align:center;font-size:12px;font-weight:600;padding:0 6px;
border-radius:6px;margin-right:6px;background:var(--chip);color:var(--muted)}
.sev.critical{background:var(--badbg);color:var(--bad)}.sev.major{background:var(--warnbg);color:var(--wait)}
code{font:13px/1.4 var(--mono);background:var(--chip);padding:0 4px;border-radius:4px;
overflow-wrap:anywhere}
.mono{font:13px/1.5 var(--mono);overflow-wrap:anywhere}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:8px}
.tile{border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.tile .big{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}
.tile .muted{font-size:13px}
figure{margin:16px 0}figcaption{font-weight:600;font-size:14px;margin-bottom:8px}
.bar{margin:8px 0}.bar-label{display:flex;justify-content:space-between;gap:8px;font-size:14px}
.bar-label .val{color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.bar svg{display:block;width:100%;height:10px}
.bar .track{fill:var(--chip)}.bar .fill{fill:var(--accent)}
.timeline svg{display:block;width:100%;height:84px;border-bottom:1px solid var(--line)}
.timeline .auto{fill:var(--auto)}.timeline .inter{fill:var(--inter)}.timeline .bad{fill:var(--bad)}
.timeline .live{fill:var(--auto);opacity:.45}.timeline .wait{fill:url(#hatch);stroke:var(--wait);stroke-width:1}
.wait-bg{fill:var(--warnbg)}.wait-line{stroke:var(--wait);stroke-width:2}
.timeline .grid{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.ticks{position:relative;height:18px;font-size:11px;color:var(--muted)}
.ticks span{position:absolute;transform:translateX(-50%);white-space:nowrap}
.legend{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:13px;color:var(--muted);margin-bottom:6px}
.chip{display:inline-block;width:10px;height:10px;padding:0;border-radius:3px;margin-right:5px;vertical-align:-1px}
.chip.auto{background:var(--auto)}.chip.inter{background:var(--inter)}.chip.wait{background:var(--wait)}.chip.bad{background:var(--bad)}
.screen{border-top:1px solid var(--line);padding-top:10px}
.shots{display:flex;gap:10px;align-items:flex-start;margin-top:8px}
.shots img{border:1px solid var(--line);border-radius:8px;height:auto;max-width:100%;max-height:520px;
object-fit:cover;object-position:top}
.reach{font-weight:400}
.shots img.desk{flex:3 1 0;min-width:0}.shots img.phone{flex:1 1 0;min-width:0;max-width:28%}
.scroll{overflow-x:auto}table{font-size:13px;min-width:640px}
th,td{padding:4px 8px}
td.num{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}td.notes{min-width:280px;color:var(--muted)}
a{color:var(--accent)}
footer{color:var(--muted);font-size:12px;margin-top:20px}
ol.steps{padding-left:22px;margin:8px 0}ol.steps>li{margin:10px 0}
code.ask{display:inline-block;margin-top:6px;padding:6px 10px;border-radius:8px;font-size:13px;user-select:all;cursor:copy}
details.manual{margin:6px 0 4px}
section>details.fold>summary{font-size:16px;color:var(--fg)}
section>details.fold>summary b{font-weight:650}section>details.fold[open]>summary{margin-bottom:8px}
.verdict{padding:8px 12px;border-radius:8px;background:var(--okbg);margin:4px 0 10px;font-size:15px}
.verdict.warn{background:var(--warnbg)}
.grp{margin:14px 0 4px;font-size:14px;font-weight:650;display:flex;align-items:center;gap:8px}
.dot.act{background:var(--wait)}.dot.calm{background:var(--line)}
details.grp-fold>summary{font-size:14px;font-weight:650;color:var(--fg);display:flex;align-items:center;gap:8px;
list-style:none;margin-top:14px}
details.grp-fold>summary::before{content:"▸";color:var(--muted);font-size:12px}
details.grp-fold[open]>summary::before{content:"▾"}
ul.plain{list-style:none;padding:0;margin:4px 0}
ul.plain>li{padding:8px 0;border-top:1px solid var(--line)}ul.plain>li:first-child{border-top:0}
.what{font-weight:600}.why{color:var(--muted);font-size:14px;margin-top:2px}
.cal-head{margin:12px 0 0}
.cal{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:8px 0 4px;background:var(--chip)}
.cal i{display:block;height:100%}.cal .w{background:var(--auto)}.cal .y{background:var(--wait)}.cal .q{background:var(--chip)}
.chip.w{background:var(--auto)}.chip.y{background:var(--wait)}.chip.q{background:var(--chip);border:1px solid var(--line)}
@media (max-width:520px){h1{font-size:22px}section{padding:14px 12px}.shots{flex-direction:column}
.shots img.phone{max-width:60%}}
"""


class Lang(h0_lang.Lang):
    """The report's words (templates/lang/<code>.json, section "report") and its number styles."""

    def __call__(self, key, **kw):
        return self.data["report"][key].format(**kw)

    def plural(self, n, stem):
        """The report's text for stem in the plural form that fits n."""
        return self.form(self.data["report"][stem], n)

    def minutes(self, m):
        """Minutes for a person: "7.5 min", "42 min", "1 h 5 min"."""
        m = max(0.0, m or 0.0)
        if m >= 60:
            h, rest = divmod(round(m), 60)
            return f"{h}\u00a0h {rest}\u00a0min" if rest else f"{h}\u00a0h"
        return f"{self.num(m, 0 if m >= 10 else 1)}\u00a0min"

    def span(self, m):
        """A duration for a person: in days and hours from 48 hours on, else as minutes() writes it."""
        m = max(0.0, m or 0.0)
        if m >= 48 * 60:
            d, rest = divmod(round(m / 60), 24)
            return self("days", d=d, h=rest)
        return self.minutes(m)

    def pct(self, x):
        """A percentage with one decimal under 10, none from 10 up."""
        return f"{self.num(x, 0 if x >= 10 else 1)}%"

    def stage(self, s):
        """A stage's name in the report's words; "implement:2" becomes the numbered label when there is one."""
        labels = self.data["stage"]
        base, _, num = s.partition(":")
        n = re.sub(r"\D", "", num)
        if n and f"{base}:n" in labels:
            return labels[f"{base}:n"].format(n=n)
        return labels.get(base, s)


# ------------------------------------------------------------------ reading the task


def read(d, name):
    """The task file's text, or "" when it isn't there."""
    return h0_tbase.read(d, name) or ""


def parse_time(s):
    """The ISO time as a Unix timestamp, or None when empty or unreadable."""
    if not s:
        return None
    try:
        t = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.timestamp()


def first_paragraph(text, skip=()):
    """The first plain paragraph of markdown, joined into one line: no heading, table, list, code or HTML.
    Skips paragraphs matching a pattern in skip; None when there is none."""
    for para in re.split(r"\n\s*\n", text or ""):
        p = " ".join(ln.strip() for ln in para.strip().splitlines())
        if not p or p.startswith(("#", "|", "```", "<", "- ", "* ", "1.")):
            continue
        if any(re.match(rx, p) for rx in skip):
            continue
        return p
    return None


def sentences(text, n):
    """The first n sentences of text, with " …" when there were more."""
    if not text:
        return text
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ„\"`])", text)
    return " ".join(parts[:n]) + (" …" if len(parts) > n else "")


def h1(text):
    """The text of the first `# ` heading, or None."""
    m = re.search(r"^# (.+)$", text or "", re.M)
    return m.group(1).strip() if m else None


def acceptance(d):
    """The task's acceptance criteria: [{id, label, text, status}], status from ac-matrix.md.
    status is done, partial, missing, unchecked, design, or None when the matrix doesn't list the criterion."""
    body = h0_tbase.section(read(d, "task.md"), "Acceptance criteria|Kryteria akceptacji") or ""
    acs, cur = [], None
    for ln in body.splitlines():
        m = re.match(r"\s*[-*] +\**(AC-\d+)\**\s*(.*)", ln)
        if m:
            cur = {"id": m.group(1), "text": m.group(2).strip()}
            acs.append(cur)
        elif cur and ln.startswith((" ", "\t")) and ln.strip():
            cur["text"] += " " + ln.strip()
        elif not ln.strip():
            cur = None
    status = {}
    head, rows = h0_qreport.md_table(read(d, "ac-matrix.md"))
    cols = [h.lower() for h in head]
    col = next((i for i, h in enumerate(cols) if h.startswith("status")), len(cols) - 1)
    for r in rows:
        m = re.match(r"\s*(AC-\d+)\b", r[0] if r else "")
        if m and len(r) > col:
            low = r[col].lower()
            status[m.group(1)] = next((v for k, v in STATUS_MARK if low.startswith(k)), "partial")
    for ac in acs:
        ac["status"] = status.get(ac["id"])
        m = re.match(r"\(([^)]*)\):?\s*(.*)", ac["text"], re.S)
        ac["label"], ac["text"] = (m.group(1), m.group(2)) if m else ("", ac["text"])
    return acs


def screens(d):
    """The last self-check round's screens: [{name, url, reach, images}], one desktop and one phone image at most."""
    paths = sorted(glob.glob(os.path.join(d, "self-check", "r*", "screens.md")),
                   key=lambda p: int(re.sub(r"\D", "", os.path.basename(os.path.dirname(p))) or 0))
    if not paths:
        return []
    base = os.path.dirname(paths[-1])
    out = []
    for ln in read(base, "screens.md").splitlines():
        if not ln.lstrip().startswith(("- ", "* ")):
            continue
        parts = [p.strip() for p in ln.strip()[2:].split(" · ")]
        files = [os.path.join(base, f) for f in re.findall(r"screens/[\w.@-]+\.png", ln)]
        files = [f for f in files if os.path.isfile(f)]
        desk = next((f for f in files if not PHONE.search(f)), None)
        phone = next((f for f in files if PHONE.search(f)), None)
        out.append({"name": parts[0], "url": parts[1].strip("`") if len(parts) > 1 else "",
                    "reach": parts[2] if len(parts) > 2 and not parts[2].startswith("screens/") else "",
                    "images": [f for f in (desk, phone) if f]})
    return out


def questions(d):
    """The task's blocking questions: [{id, head, blocks, answer, answered, by, rec, conf, run}]."""
    out = []
    for head, body in h0_qquestions.q_sections(read(d, "questions.md")):
        blocks = (h0_qquestions.q_field(body, "blocks") or "").lower().split(" ")[0]
        if not blocks:
            continue
        m = re.match(r"(Q-\d+)\s+(.*)", head)
        ans = h0_qquestions.q_field(body, "Answer") if h0_tbase.answered(body) else None
        run = re.search(r"^stage:.*\brun (\S+)", body, re.M)
        out.append({"id": m.group(1) if m else "", "head": m.group(2) if m else head, "blocks": blocks,
                    "answer": h0_qquestions.letter(ans) if ans else None, "answered": ans is not None,
                    "by": None if ans is None else ("decider" if re.search(r"\(decider", ans, re.I) else "user"),
                    "rec": h0_qquestions.letter(h0_qquestions.q_field(body, "recommended") or "A") or "A",
                    "conf": (h0_qquestions.q_field(body, "confidence") or "").lower(),
                    "run": run.group(1).rstrip(",") if run else None})
    return out


def md_table(body):
    """(header cells, body rows) of the first markdown table in body; ([], []) without one."""
    rows = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
            for ln in (body or "").splitlines() if ln.strip().startswith("|")]
    return (rows[0], rows[2:]) if len(rows) >= 2 else ([], [])


def table_rows(body, *want):
    """The table's rows as dicts: per (key, column name prefixes) in want, the first matching column's cell."""
    head, rows = md_table(body)
    cols = [h.lower() for h in head]
    idx = {}
    for key, names in want:
        idx[key] = next((i for i, c in enumerate(cols) for n in names if c.startswith(n)), None)
    out = []
    for r in rows:
        out.append({k: (r[i].strip() if i is not None and i < len(r) else "") for k, i in idx.items()})
    return out


def reviews(d):
    """(self-check rounds with their findings by bucket and dismissed count, [{name, found}] per checkpoint)."""
    def num(p):
        """The number of the round folder holding the report (r2 gives 2)."""
        return int(re.sub(r"\D", "", os.path.basename(os.path.dirname(p))) or 0)

    rounds = []
    for path in sorted(glob.glob(os.path.join(d, "self-check", "r*", "report.md")), key=num):
        text = read(os.path.dirname(path), "report.md")
        rnd = {"name": os.path.basename(os.path.dirname(path)), "patch": [], "defer": [], "decision": [],
               "dismissed": 0, "facts": None}
        m = re.search(r"^Facts: (.*)$", text, re.M)
        rnd["facts"] = m.group(1).strip() if m else None
        for title, body in h0_qreport.md_sections(text):
            key = next((k for k, start in h0_qreport.BUCKETS if title.strip().lower().startswith(start)), None)
            if key == "dismissed":
                rnd["dismissed"] = len(h0_qreport.md_table(body)[1])
            elif key:
                rnd[key] = [r for r in table_rows(body, *FINDING_COLS) if r["text"]]
        rounds.append(rnd)
    cps = []
    for path in sorted(glob.glob(os.path.join(d, "self-check", "cp*", "report.md")), key=num):
        body = h0_tbase.section(read(os.path.dirname(path), "report.md"), "Findings")
        cps.append({"name": os.path.basename(os.path.dirname(path)), "found": len(h0_qreport.md_table(body)[1])})
    return rounds, cps


def steps(text):
    """A numbered list in markdown: (intro, [(step text, had a code block)], outro)."""
    intro, out, outro, fence = [], [], [], False
    for ln in (text or "").splitlines():
        if ln.strip().startswith("```"):
            fence = not fence
            if out:
                out[-1][1] = True
            continue
        if fence:
            continue
        m = re.match(r"\s{0,2}\d+\.\s+(.*)", ln)
        if m:
            out.append([m.group(1).strip(), False])
            outro = []
        elif out and ln[:1] in (" ", "\t") and ln.strip():
            out[-1][0] += " " + ln.strip()
        elif ln.strip():
            (outro if out else intro).append(ln.strip())
    return " ".join(intro), [tuple(x) for x in out], " ".join(outro)


def base_name(ctx):
    """The short name of the profile's default_base branch, or "base"."""
    m = re.search(r"^default_base:\s*[\"']?([^\s\"'#]+)", read(ctx, os.path.join("project", "profile.md")), re.M)
    return m.group(1).split("/")[-1] if m else "base"


def rated_items(text):
    """The fields of each rated item in the text."""
    return [h0_tchecks.item_fields(i) for i in h0_tchecks.items(text)]


def task_ids(it):
    """The ids a prompt can name the task by: its id, issue and roadmap id."""
    ids = {it["id"]}
    if it.get("issue"):
        ids.add(str(it["issue"]))
    if it.get("roadmap"):
        ids.add(str(it["roadmap"]))
    return ids


def mailbox_finds(ctx, task_id):
    """Leads and lessons this task's runs sent: [(kind, text, status, rating, why)]."""
    out = []
    for name in ("backlog", "project"):
        path = h0_mailbox.mailbox_path(ctx, name)
        if not os.path.isfile(path):
            continue
        recs = h0_mailbox.records(path)
        rated = h0_mailbox.ratings(recs)
        last = {}
        for r in recs:
            if r.get("type") == "mark":
                last[r.get("entry")] = r
        for r in recs:
            if r.get("type") != "entry" or (r.get("from") or {}).get("task") != task_id:
                continue
            e = r.get("entry") or {}
            kind = e.get("kind")
            if name == "project" and kind in h0_mailbox.PROJECT_KINDS:
                k = "lesson" if kind != "profile-fix" else "profile-fix"
            elif e.get("type") == "lead" or kind == "follow-up":
                k = "lead"
            elif h0_mailbox.note_type(e) == "h0":
                k = "h0"
            else:
                continue
            m = last.get(r["id"]) or {}
            out.append({"kind": k, "text": e.get("title") or e.get("text") or e.get("body") or "",
                        "mark": m.get("mark"), "why": m.get("why"),
                        "rating": h0_mailbox.clean_rating(rated.get(r["id"]))})
    return out


def other_ids(ctx, mine):
    """The ids of every other task in the project, to tell when a session moved on to another one."""
    ids = set()
    for p in glob.glob(os.path.join(ctx, "work", "*", "tasks", "*", "task.json")):
        try:
            with open(p, encoding="utf-8") as f:
                t = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        ids |= task_ids(t)
    return ids - mine


def human_prompt(d):
    """The text the user typed in a session log line, or None for anything else (tool results, meta, subagents)."""
    if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        t = [x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text"]
        return "\n".join(t) if t else None
    return None


def your_time(dirs, mine, others, busy=(), since=None):
    """Minutes the user spent in live sessions on this task: from a prompt naming it until a prompt
    names another task, gaps over five minutes cut. Unattended runs (claude -p) and the task's own
    stage runs (`busy`, h0's time even in a live session) are left out."""
    def names(text, ids):
        """Whether the text names one of the ids as a whole word."""
        return any(re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", text) for i in ids)

    needles = [i.encode() for i in mine]
    total, sessions = 0.0, 0
    for pd in dirs:
        for path in glob.glob(os.path.join(pd, "*.jsonl")):
            if since and os.path.getmtime(path) < since:
                continue
            with open(path, "rb") as f:
                raw = f.read()
            if not any(n in raw for n in needles) or b'"entrypoint":"sdk-cli"' in raw.replace(b" ", b""):
                continue
            ev = []
            for ln in raw.decode("utf-8", "replace").splitlines():
                try:
                    d = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                t = parse_time(d.get("timestamp") or "")
                if t is not None and not d.get("isSidechain"):
                    ev.append((t, human_prompt(d)))
            ev.sort(key=lambda e: e[0])
            on, prev, secs = False, None, 0.0
            for t, text in ev:
                if text and not text.lstrip().startswith("<"):
                    if names(text, mine):
                        on = True
                    elif names(text, others):
                        on = False
                if on and prev is not None and not any(a <= prev < b for a, b in busy):
                    secs += min(t - prev, GAP_CAP)
                prev = t
            if secs >= 60:
                total += secs / 60
                sessions += 1
    return (total, sessions) if sessions else (None, 0)


def feedback_threads(d):
    """The open feedback threads from feedback.md: [{id, text, action}], action the bold word of the proposed one."""
    body = h0_tbase.section(read(d, "feedback.md"), "Open threads") or ""
    rows = table_rows(body, ("id", ("t-n", "id")), ("claim", ("claim",)), ("action", ("proposed action",)))
    out = []
    for r in rows:
        act = re.search(r"\*\*([A-Z-]+)\*\*", r["action"])
        out.append({"id": r["id"], "text": r["claim"], "action": act.group(1) if act else ""})
    return out


# ------------------------------------------------------------------ tokens from session logs


def projects_dir():
    """Claude Code's session logs folder: $CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects."""
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", os.path.expanduser("~/.claude")), "projects")


def slug(path):
    """The folder name Claude Code gives a project path in its logs."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


class SessionLogs:
    """Usage tokens (input + cache writes + output) of Claude Code sessions, by time window."""

    def __init__(self, roots):
        self.dirs = sorted({os.path.join(projects_dir(), slug(r)) for r in roots if r})
        self.dirs = [p for p in self.dirs if os.path.isdir(p)]
        self.cache = {}

    def entries(self, path):
        """[(time, (message id, usage tokens) or None, raw line)] of a log file, read once and cached."""
        if path not in self.cache:
            rows = []
            with open(path, encoding="utf-8", errors="replace") as f:
                for ln in f:
                    try:
                        d = json.loads(ln)
                    except json.JSONDecodeError:
                        continue
                    t = parse_time(d.get("timestamp") or "")
                    if t is None:
                        continue
                    m = d.get("message")
                    use = None
                    if d.get("type") == "assistant" and isinstance(m, dict) and m.get("usage") \
                            and m.get("model") != "<synthetic>":
                        u = m["usage"]
                        use = (m.get("id") or d.get("uuid"), u.get("input_tokens", 0)
                               + u.get("cache_creation_input_tokens", 0) + u.get("output_tokens", 0))
                    rows.append((t, use, ln))
            self.cache[path] = rows
        return self.cache[path]

    def tokens(self, run, start, end):
        """Usage tokens between start and end in the sessions (and their subagents) that mention run, each message once.
        None when a time is missing or no session mentions the run in that window."""
        if not (run and start and end):
            return None
        needle = run.encode()
        seen, total, found = set(), 0, False
        for pd in self.dirs:
            for path in glob.glob(os.path.join(pd, "*.jsonl")):
                with open(path, "rb") as f:
                    if needle not in f.read():
                        continue
                window = [e for e in self.entries(path) if start <= e[0] <= end]
                if not any(run in e[2] for e in window):
                    continue
                found = True
                subs = glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "*.jsonl"))
                for e in window + [e for s in subs for e in self.entries(s) if start <= e[0] <= end]:
                    if e[1] and e[1][0] not in seen:
                        seen.add(e[1][0])
                        total += e[1][1]
        return total if found else None


# ------------------------------------------------------------------ gathering


def git_lines(main, *args):
    """git's output lines in main, or None when git fails or times out."""
    try:
        r = subprocess.run(["git", "-C", main, *args], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.splitlines() if r.returncode == 0 else None


def stage_runs(ctx, d, it, logs):
    """(the task's stage runs with minutes, tokens and whether the tokens are an estimate, the rewound entries).
    Tokens come from stage-runs.jsonl, else the run's cap log, else the session logs (an estimate)."""
    rows = {r["run"]: r for r in h0_qbase.jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
            if r.get("task") == it["id"] and r.get("run")}
    runs, rewinds = [], []
    for h in it.get("history") or []:
        if h.get("outcome") == "rewound":
            rewinds.append(h)
            continue
        if h.get("outcome") == "migrated":
            continue
        start, end = parse_time(h.get("start")), parse_time(h.get("end"))
        r = rows.get(h.get("run"))
        tokens, est = None, False
        if r:
            minutes, tokens = r.get("minutes") or 0.0, r.get("tokens")
        else:
            minutes = h0_qbase.span_min(h.get("start"), h.get("end"))
        if tokens is None and h.get("run"):
            final, used = h0_qcost.cap_tokens(os.path.join(d, "runs", h["run"]))
            tokens = final if final is not None else used
        if tokens is None and logs:
            tokens = logs.tokens(h.get("run"), start, end)
            est = tokens is not None
        runs.append({"stage": h["stage"], "base": h["stage"].split(":")[0], "mode": h.get("mode") or "auto",
                     "run": h.get("run"), "start": start, "end": end, "minutes": minutes, "tokens": tokens,
                     "est": est, "outcome": h.get("outcome"), "notes": h.get("notes") or ""})
    return runs, rewinds


def waits(it, runs, qs, now):
    """The times the task waited on the user: from a blocked run to the next run, or to now while still blocked."""
    out = []
    for i, r in enumerate(runs):
        if r["outcome"] != "blocked" or not r["end"]:
            continue
        nxt = runs[i + 1]["start"] if i + 1 < len(runs) else None
        q = next((q for q in qs if q["run"] == r["run"] and q["blocks"] == "yes"), None)
        ongoing = nxt is None and it["status"].startswith("blocked:")
        if nxt is None and not ongoing:
            continue
        out.append({"start": r["end"], "end": nxt or now, "ongoing": ongoing, "stage": r["stage"],
                    "what": q["head"] if q else None})
    return out


def gather(ctx, d, it, now=None, use_logs=True):
    """Everything the report shows about the task, read from its files, the metrics, git and the session logs."""
    now = now or datetime.datetime.now().timestamp()
    L = Lang(h0_lang.code_of(ctx))
    res = it.get("resources") or {}
    main = os.path.dirname(os.path.realpath(ctx))
    logs = SessionLogs([main, res.get("worktree")]) if use_logs else None
    runs, rewinds = stage_runs(ctx, d, it, logs)
    qs = questions(d)
    rounds, cps = reviews(d)
    handover, pr = read(d, "handover.md"), read(d, "pr-draft.md")
    title = (h1(handover) or "").removeprefix("Handover: ") or h1(pr) or None
    if it["kind"] == "feedback":
        title = title or h1(read(d, "replies.md")) or h1(read(d, "feedback.md"))
    title = title or it.get("title") or it["id"]
    summary = sentences(first_paragraph(handover)
               or first_paragraph(pr, skip=(r"(Closes|Fixes|Part of|Refs) #", r".*Feature flag:"))
               or (first_paragraph(read(d, "replies.md")) if it["kind"] == "feedback" else None)
               or first_paragraph(h0_tbase.section(read(d, "task.md"), "Outcome") or ""), 3)
    decisions = h0_qbase.jsonl(os.path.join(d, "decisions.jsonl"))
    notes = h0_qbase.jsonl(os.path.join(d, "notes.jsonl"))
    commits = git_lines(main, "log", "--format=%h %s", f"{res.get('base_sha')}..{res.get('branch')}") \
        if res.get("base_sha") and res.get("branch") else None
    stat = git_lines(main, "diff", "--shortstat", res.get("base_sha"), res.get("branch")) if commits is not None else None
    return {
        "L": L, "ctx": ctx, "dir": d, "task": it, "now": now, "title": title, "summary": summary,
        "acs": acceptance(d), "threads": feedback_threads(d) if it["kind"] == "feedback" else [],
        "screens": screens(d), "questions": qs, "decisions": decisions, "notes": notes,
        "runs": runs, "rewinds": rewinds, "waits": waits(it, runs, qs, now), "rounds": rounds, "cps": cps,
        "risks": rated_items(h0_tbase.section(handover, h0_tchecks.HANDOVER["biggest risks"])) if handover else None,
        "limits": rated_items(h0_tbase.section(handover, h0_tchecks.HANDOVER["known limits"])) if handover else None,
        "left": steps(h0_tbase.section(handover, h0_tchecks.HANDOVER["left before review"])) if handover else None,
        "manual": steps(h0_tbase.section(handover, h0_tchecks.HANDOVER["manual test"])) if handover else None,
        "finds": mailbox_finds(ctx, it["id"]), "base": base_name(ctx),
        "you": your_time([os.path.join(projects_dir(), slug(main))], task_ids(it), other_ids(ctx, task_ids(it)),
                         [(r["start"], r["end"]) for r in runs if r["start"] and r["end"]],
                         since=min((r["start"] for r in runs if r["start"]), default=None))
        if use_logs else (None, 0),
        "commits": commits, "stat": (stat or [""])[0].strip() if stat else "",
        "tpp": h0_qbase.load_config(ctx).get("tokens_per_pct"),
        "has_handover": bool(handover),
    }


# ------------------------------------------------------------------ rendering


def esc(s):
    """The text HTML-escaped; None becomes ""."""
    return html.escape(str(s or ""), quote=True)


def inline(s):
    """Escaped markdown text as HTML: links reduced to their text, `code` and **bold** kept."""
    out = esc(s)
    out = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    return out


def inline_links(s, d, out_dir):
    """Escaped markdown text as HTML with its links kept, relative ones pointing from the page's folder;
    a link to any scheme but http(s), file or mailto (javascript:) is kept as its text only."""
    def a(m):
        """The <a> for one markdown link match."""
        target = html.unescape(m.group(2))
        scheme = URL_SCHEME.match(URL_IGNORED.sub("", target))
        if scheme and scheme.group(1).lower() not in LINK_SCHEMES:
            return m.group(1)
        if scheme:
            href = target
        else:
            path, _, frag = target.partition("#")
            href = os.path.relpath(os.path.join(d, path), out_dir) + (f"#{frag}" if frag else "")
        return f'<a href="{esc(href)}">{m.group(1)}</a>'
    out = esc(s)
    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", a, out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)


def status_line(g):
    """(the task's state in one line, its tone: ok, wait, bad or info) for the page's header."""
    L, it, qs = g["L"], g["task"], g["questions"]
    st, stage = it["status"], it["stage"]
    open_q = [q for q in qs if q["blocks"] == "yes" and not q["answered"]]
    prov = [q for q in qs if q["blocks"] == "provisional" and not q["answered"]]
    if st == "done":
        text, tone = L("st_done"), "ok"
    elif st == "blocked:failed":
        text, tone = L("st_failed"), "bad"
    elif st.startswith("blocked:") and (open_q or st == "blocked:question"):
        n = max(len(open_q), 1)
        text, tone = L("st_wait_q", n=n, q=L.plural(n, "q")), "wait"
    elif st.startswith("blocked:"):
        text, tone = L("st_blocked", why=st.split(":", 1)[1]), "bad"
    elif st == "waiting:maintainer":
        text, tone = L("st_maint"), "info"
    elif st == "waiting:user":
        if it["kind"] == "change" and stage == "handover":
            text = L("st_ready")
        elif it["kind"] == "feedback" and stage == "replies":
            text = L("st_replies")
        else:
            text = L("st_target", stage=L.stage(stage))
        tone = "ok"
    elif st == "running" and (it.get("lock") or {}).get("stage") == "handover" and g.get("has_handover"):
        text, tone = L("st_ready"), "ok"
    elif st == "running":
        lk = it.get("lock") or {}
        text, tone = L("st_running", stage=L.stage(lk.get("stage") or stage)), "info"
    elif stage == "none":
        text, tone = L("st_new"), "info"
    else:
        try:
            nxt = h0_tlife.next_stage(g["dir"], it)
        except Exception:
            nxt = None
        text, tone = L("st_paused", stage=L.stage(stage), next=L.stage(nxt) if nxt else "–"), "info"
    if prov:
        text += " · " + L("st_prov", n=len(prov), d=L.plural(len(prov), "d"))
        tone = "wait" if tone in ("ok", "info") else tone
    return text, tone


def img_tag(path, alt, budget):
    """The screenshot inlined as an <img> while the page's image budget lasts, else a file link."""
    size = os.path.getsize(path)
    if size > budget[0]:
        return f'<a href="file://{esc(path)}">{esc(os.path.basename(path))}</a>'
    budget[0] -= size
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    cls = "phone" if PHONE.search(path) else "desk"
    return f'<img class="{cls}" alt="{esc(alt)}" loading="lazy" src="data:image/png;base64,{data}">'


def sec_got(g, skip_summary=False):
    """The "what you got" section's HTML: summary, acceptance criteria, threads, open questions and screens."""
    L, out = g["L"], []
    if not skip_summary:
        out.append(f'<p class="summary">{inline(g["summary"]) if g["summary"] else esc(L("no_summary"))}</p>')
    if g["task"]["kind"] == "change":
        out.append(f'<h3>{esc(L("acs"))}</h3>')
        if g["acs"]:
            out.append('<ul class="acs">')
            for ac in g["acs"]:
                mark = {"done": "✓", "partial": "◐", "missing": "✗", "design": "◐"}.get(ac["status"], "–")
                text = ac["text"].rstrip(" ;")
                short = text if len(text) <= 240 else re.split(r"(?<=[.;])\s", text, maxsplit=1)[0].rstrip(" ;")
                body = inline(short)
                if short != text:
                    body += f'<details><summary>{esc(L("ac_more"))}</summary>{inline(text)}</details>'
                out.append(f'<li class="ac {ac["status"] or "unchecked"}"><span class="mark" aria-hidden="true">{mark}'
                           f'</span><div><b>{esc(ac["id"])}</b> '
                           + (f'<span class="muted">({esc(ac["label"])})</span> ' if ac["label"] else "")
                           + f'{body}</div></li>')
            out.append(f'</ul><p class="note">{esc(L("ac_legend"))}</p>')
        else:
            out.append(f'<p class="muted">{esc(L("ac_none"))}</p>')
    if g["threads"]:
        out.append(f'<h3>{esc(L("threads"))}</h3><ul class="lines">')
        out += [f'<li><b>{esc(t["id"])}</b> {inline(t["text"])}'
                + (f' <span class="tag">{esc(t["action"])}</span>' if t["action"] else "") + "</li>"
                for t in g["threads"]]
        out.append("</ul>")
    open_q = [q for q in g["questions"] if q["blocks"] == "yes" and not q["answered"]]
    if open_q:
        out.append(f'<h3>{esc(L("open_q"))}</h3><ul class="lines">')
        out += [f'<li>{inline(q["head"])} <span class="muted">({esc(q["id"])})</span></li>' for q in open_q]
        out.append("</ul>")
    if g["screens"]:
        budget = [IMAGE_BUDGET]
        out.append(f'<h3>{esc(L("screens"))}</h3>')
        for s in g["screens"]:
            out.append('<figure class="screen">')
            out.append(f'<figcaption><b>{esc(s["name"])}</b> <code>{esc(s["url"])}</code>'
                       + (f'<br><span class="reach muted">{esc(L("reach"))}: {inline(s["reach"])}</span>' if s["reach"] else "")
                       + "</figcaption>")
            if s["images"]:
                out.append('<div class="shots">' + "".join(img_tag(p, s["name"], budget) for p in s["images"]) + "</div>")
            out.append("</figure>")
    return "\n".join(out)


def step_name(text):
    """A step's first words as its name, at most 60 characters."""
    head = re.split(r"\s*[(:]|\.\s", re.sub(r"[*`]", "", text), maxsplit=1)[0].strip().rstrip(".")
    return head if len(head) <= 60 else head[:57].rsplit(" ", 1)[0] + "…"


def sec_next(g, out_dir):
    """The "Next steps" section's HTML: summary, the handover's steps left (with a command to ask for each), the
    manual test folded, and links to the handover and PR draft."""
    L, d = g["L"], g["dir"]
    short = g["task"].get("roadmap") or h0_qbase.short(g["task"])
    out = []
    if g["summary"]:
        out.append(f'<p class="summary">{inline(g["summary"])}</p>')
    _, left, _ = g["left"] or ("", [], "")
    if left:
        out.append('<ol class="steps">')
        for text, code in left:
            out.append(f"<li>{inline_links(text, d, out_dir)}"
                       + (f'<br><code class="ask">{esc(L("ask_cmd", id=short, step=step_name(text)))}</code>'
                          f'<br><span class="note">{esc(L("cmd_where"))}</span>'
                          if code else "") + "</li>")
        out.append("</ol>")
    intro, man, outro = g["manual"] or ("", [], "")
    if man:
        body = (f'<p class="muted">{inline_links(intro, d, out_dir)}</p>' if intro else "")
        body += "<ol>" + "".join(f"<li>{inline_links(t, d, out_dir)}</li>" for t, _ in man) + "</ol>"
        body += f'<p class="note">{inline_links(outro, d, out_dir)}</p>' if outro else ""
        out.append(f'<details class="manual"><summary>{esc(L("manual", n=len(man), st=L.plural(len(man), "st")))}'
                   f'</summary>{body}</details>')
    links = [f'<a href="{esc(os.path.relpath(os.path.join(d, "handover.md"), out_dir))}"><b>{esc(L("open_handover"))}</b></a>']
    if os.path.isfile(os.path.join(d, "pr-draft.md")):
        links.append(f'<a href="{esc(os.path.relpath(os.path.join(d, "pr-draft.md"), out_dir))}">{esc(L("pr_draft"))}</a>')
    out.append(f'<p class="note">{" · ".join(links)}</p>')
    return "\n".join(out)


def plain_items(rows, L, d, out_dir):
    """Handover items as an HTML list: each one's head, why and what to do, its technical side folded."""
    out = '<ul class="plain">'
    for f in rows:
        if not (f.get("why") or f.get("do")):
            out += f'<li>{inline_links(" ".join([f["head"], *f.get("rest", [])]), d, out_dir)}</li>'
            continue
        do = f.get("do") if f.get("do_kind") != "nothing" or len((f.get("do") or "").split()) > 1 else None
        why = " ".join(x.rstrip(".") + "." for x in (f.get("why"), do) if x)
        tech = f.get("tech") or " ".join(f.get("rest") or [])
        out += (f'<li><div class="what">{inline_links(f["head"], d, out_dir)}</div>'
                + (f'<div class="why">{inline_links(why, d, out_dir)}</div>' if why else "")
                + (f'<details class="more"><summary>{esc(L("tech_side"))}</summary>{inline_links(tech, d, out_dir)}</details>'
                   if tech else "") + "</li>")
    return out + "</ul>"


def group(title, body, open_=True, calm=False):
    """A titled group of items, open or folded; calm groups get a grey dot instead of an orange one."""
    dot = f'<span class="dot {"calm" if calm else "act"}"></span>'
    if open_:
        return f'<div class="grp">{dot}{esc(title)}</div>{body}'
    return f'<details class="grp-fold"><summary>{dot}{esc(title)}</summary>{body}</details>'


def sec_risks(g, out_dir):
    """The "Risks left" section's HTML: a verdict, then the risks to watch, to review, and the rest folded."""
    L, d, rows = g["L"], g["dir"], g["risks"] or []
    if not rows:
        return f'<p class="muted">{esc(L("none"))}</p>'
    if not any(f["do_kind"] for f in rows):
        return plain_items(rows, L, d, out_dir)
    watch = [f for f in rows if f["do_kind"] == "watch"]
    review = [f for f in rows if f["do_kind"] == "review"]
    rest = [f for f in rows if f not in watch and f not in review]
    verdict = " ".join([L("r_clear")] + ([L("r_w", n=len(watch))] if watch else []) + ([L("r_r", n=len(review))] if review else []))
    out = [f'<div class="verdict">{esc(verdict)}</div>']
    if watch:
        out.append(group(L("r_watch"), plain_items(watch, L, d, out_dir)))
    if review:
        out.append(group(L("r_review"), plain_items(review, L, d, out_dir)))
    if rest:
        out.append(group(L("r_nothing", n=len(rest)), plain_items(rest, L, d, out_dir), open_=False, calm=True))
    return "\n".join(out)


def sec_limits(g, out_dir):
    """The "Known limits" section's HTML: a verdict naming one-way changes, then the change's limits and the
    base branch's folded."""
    L, d, rows, base = g["L"], g["dir"], g["limits"] or [], g["base"]
    if not rows:
        return f'<p class="muted">{esc(L("none"))}</p>'
    if not any(f["from_kind"] for f in rows):
        return plain_items(rows, L, d, out_dir)
    mine = [f for f in rows if f["from_kind"] != "base"]
    theirs = [f for f in rows if f["from_kind"] == "base"]
    oneway = [f for f in rows if f["change_kind"] == "one-way"]
    verdict = (" ".join(L("l_oneway", what=f["head"]) for f in oneway) if oneway else L("l_noway"))
    verdict += " " + L("l_counts", a=len(mine), b=len(theirs), base=base)
    out = [f'<div class="verdict{" warn" if oneway else ""}">{esc(verdict)}</div>']
    if mine:
        out.append(group(L("l_change"), plain_items(mine, L, d, out_dir)))
    if theirs:
        out.append(group(L("l_base", base=base, n=len(theirs)), plain_items(theirs, L, d, out_dir), open_=False, calm=True))
    return "\n".join(out)


def lead_status(f, L):
    """One line on what became of a lead: used, rejected, or its rating while it waits."""
    why = (f["why"] or "").rstrip(".")
    if f["mark"] == "used":
        return L("lead_used", why=why) if why else L("lead_used_plain")
    if f["mark"] == "rejected":
        return L("lead_rejected", why=why or "–")
    r = f["rating"]
    if not r:
        return L("lead_unrated")
    if h0_mailbox.level(r) == "high":
        return L("lead_high", effect=r.get("effect") or r["damage"])
    return L("lead_stored", often=r["often"], damage=r["damage"])


def sec_leads(g):
    """((summary, body HTML), needs the user?) for the leads the task's runs sent; (None, False) without any."""
    L, leads = g["L"], [f for f in g["finds"] if f["kind"] == "lead"]
    if not leads:
        return None, False
    pending = [f for f in leads if f["mark"] not in ("used", "rejected")]
    high = [f for f in pending if h0_mailbox.level(f["rating"]) == "high"]
    unrated = [f for f in pending if not f["rating"]]
    leads = sorted(leads, key=lambda f: (f["mark"] in ("used", "rejected"), h0_mailbox.rank(f["rating"])))
    summary = L("leads_sum", n=len(leads)) + " · " + (L("leads_high", n=len(high)) if high else L("leads_calm"))
    body = '<ul class="plain">' + "".join(f'<li><div class="what">{inline(f["text"])}</div>'
                                         f'<div class="why">{inline(lead_status(f, L))}</div></li>' for f in leads) + "</ul>"
    return (summary, body), bool(high or unrated)


def sec_lessons(g):
    """((summary, body HTML), needs the user?) for the lessons and h0 notes the task's runs sent; (None, False)
    without any."""
    L, rows = g["L"], [f for f in g["finds"] if f["kind"] in ("lesson", "profile-fix", "h0")]
    if not rows:
        return None, False

    def status(f):
        """One line on what became of a lesson or h0 note."""
        why = (f["why"] or "").rstrip(".")
        if f["kind"] == "h0":
            return L("lesson_h0", why=why) if f["mark"] and why else L("lesson_h0_wait")
        if f["mark"] == "used":
            return L("lesson_ok")
        if f["mark"] == "rejected":
            return L("lesson_rejected", why=why or "–")
        return L("lesson_wait")

    own = [f for f in rows if f["kind"] != "h0"]
    waiting = [f for f in own if f["mark"] not in ("used", "rejected")]
    summary = L("lessons_sum", a=sum(1 for f in own if f["mark"] == "used"), w=len(waiting),
                r=sum(1 for f in own if f["mark"] == "rejected"))
    body = '<ul class="plain">' + "".join(f'<li><div class="what">{inline(f["text"])}</div>'
                                         f'<div class="why">{inline(status(f))}</div></li>' for f in rows) + "</ul>"
    return (summary, body), bool(waiting)


def sec_decisions(g):
    """(summary, body HTML, provisional answers open?) of the Decisions section: how often the user picked the
    recommendation, where they went against it, what the decider settled."""
    L, out = g["L"], []
    dec, qs = g["decisions"], g["questions"]
    user_q = [q for q in qs if q["by"] == "user"
              and not any(q["id"] and q["id"] in (x.get("question") or "") or q["head"] == x.get("question") for x in dec)]
    answers = [(x.get("recommended"), x.get("chosen"), x.get("question"), bool(x.get("blind")), x.get("note"))
               for x in dec] + [(q["rec"], q["answer"], q["head"], False, None) for q in user_q]
    decided = [q for q in qs if q["by"] == "decider"]
    summary = L("dec_sum_none", k=len(decided))
    if answers:
        same = [a for a in answers if h0_qquestions.letter(str(a[1] or "")) == h0_qquestions.letter(str(a[0] or ""))]
        summary = L("dec_sum", n=len(answers), m=len(same), k=len(decided))
        out.append(f"<p>{esc(L('you_answered', n=len(answers), q=L.plural(len(answers), 'q'), m=len(same), pct=L.pct(100 * len(same) / len(answers))))}</p>")
        blind = [a for a in answers if a[3]]
        if blind:
            bm = sum(1 for a in blind if a in same)
            out.append(f'<p class="muted">{esc(L("blind", n=len(blind), m=bm))}</p>')
        against = [a for a in answers if a not in same]
        if against:
            out.append(f'<h3>{esc(L("you_against"))}</h3><ul class="lines">')
            for rec, chosen, q, _, note in against:
                out.append(f"<li>{inline(q)} <span class=\"muted\">({esc(rec)} → {esc(chosen)})</span>"
                           + (f'<br><span class="muted">{inline(note)}</span>' if note else "") + "</li>")
            out.append("</ul>")
    else:
        out.append(f'<p class="muted">{esc(L("no_answers"))}</p>')
    out.append(f'<h3>{esc(L("decided", n=len(decided)))}</h3>')
    if decided:
        out.append('<ul class="lines">')
        for q in decided:
            flags = []
            if q["answer"] and q["answer"] != q["rec"]:
                flags.append(L("flag_against"))
            if q["conf"].startswith("low"):
                flags.append(L("flag_low"))
            elif q["conf"].startswith("medium"):
                flags.append(L("flag_med"))
            out.append(f'<li>{inline(q["head"])} <span class="muted">({esc(q["id"])})</span>'
                       + (f' <span class="tag warn">{esc(", ".join(flags))}</span>' if flags else "") + "</li>")
        out.append("</ul>")
    else:
        out.append(f'<p class="muted">{esc(L("decided_none"))}</p>')
    prov = [q for q in qs if q["blocks"] == "provisional" and not q["answered"]]
    if prov:
        out.append(f'<h3>{esc(L("prov"))}</h3><ul class="lines">')
        out += [f'<li>{inline(q["head"])} <span class="muted">({esc(q["id"])}, {esc(q["rec"])})</span></li>'
                for q in prov]
        out.append("</ul>")
    return summary, "\n".join(out), bool(prov)


def by_severity(tasks):
    """The findings sorted critical, major, then the rest."""
    return sorted(tasks, key=lambda f: SEVERITY.index(f["sev"].lower()) if f["sev"].lower() in SEVERITY else 2)


def finding_li(f, L):
    """A finding as an HTML list item with its severity chip."""
    sev = (f.get("sev") or "").strip()
    cls = sev.lower() if sev.lower() in SEVERITY else "minor"
    word = L.data["severity"].get(cls) or sev
    return f'<li><span class="sev {cls}">{esc(word or "–")}</span><span>{inline(f["text"])}</span></li>'


def distinct(rows, against=()):
    """The rows that aren't near-duplicates of an earlier row or of one in against."""
    out = []
    for f in rows:
        if any(h0_mailbox.similarity(f["text"], o["text"]) >= h0_mailbox.DUP_RATIO for o in [*out, *against]):
            continue
        out.append(f)
    return out


def sec_quality(g):
    """(summary, body HTML, decisions needed?) of the Quality section: what the self-check rounds found, fixed,
    left for later or need the user for, without repeats across rounds."""
    L, out = g["L"], []
    rounds, cps = g["rounds"], g["cps"]
    if not rounds:
        return L("no_review"), f'<p class="muted">{esc(L("no_review"))}</p>', False
    patch = distinct([f for r in rounds for f in r["patch"]])
    need = distinct([f for r in rounds for f in r["decision"]])
    later_rounds = {}
    for i, r in enumerate(rounds):
        for f in r["defer"]:
            fixed_after = [p for r2 in rounds[i + 1:] for p in r2["patch"]]
            later_rounds.setdefault(id(f), any(h0_mailbox.similarity(f["text"], p["text"]) >= 0.5 for p in fixed_after))
    defer_all = [f for r in rounds for f in r["defer"]]
    fixed_later = distinct([f for f in defer_all if later_rounds.get(id(f))], patch)
    defer = distinct([f for f in defer_all if not later_rounds.get(id(f))], [*patch, *fixed_later])
    dis = sum(r["dismissed"] for r in rounds)
    n_rev = len(rounds) + len(cps)
    fixed = sum(1 for f in patch if f.get("commit")) + len(fixed_later)
    summary = L("qual_sum", n=n_rev, rv=L.plural(n_rev, "rv"), found=len(patch) + len(defer) + len(need) + len(fixed_later),
                fixed=fixed, left=len(defer), dis=dis)
    for key, tasks in (("need", need), ("fixed", patch), ("fixed_later", fixed_later), ("left", defer)):
        if tasks:
            out.append(f'<h3>{esc(L(key))}</h3><ul class="findings">' + "".join(finding_li(f, L) for f in by_severity(tasks))
                       + "</ul>")
    if cps:
        out.append(f'<p class="muted">{esc(L("cp_line", n=sum(c["found"] for c in cps)))}</p>')
    return summary, "\n".join(out), bool(need)


def bar_chart(g):
    """Bars of usage tokens per stage (with minutes), as HTML."""
    L, runs = g["L"], g["runs"]
    groups = {}
    for r in runs:
        x = groups.setdefault(r["base"], {"tokens": 0, "minutes": 0.0, "known": 0, "n": 0, "bad": 0})
        x["minutes"] += r["minutes"] or 0
        x["n"] += 1
        x["bad"] += r["outcome"] in ("failed", "stopped")
        if r["tokens"] is not None:
            x["tokens"] += r["tokens"]
            x["known"] += 1
    top = max((x["tokens"] for x in groups.values()), default=0) or 1
    rows = []
    for base, x in groups.items():
        w = 100 * x["tokens"] / top
        label = f'{L.tokens(x["tokens"] if x["known"] else None)} · {L.minutes(x["minutes"])}'
        tip = f'{L.stage(base)}: {label}'
        rows.append(f'<div class="bar"><div class="bar-label"><span>{esc(L.stage(base))}</span>'
                    f'<span class="val">{label}</span></div>'
                    f'<svg viewBox="0 0 100 6" preserveAspectRatio="none" role="img" aria-label="{esc(tip)}">'
                    f'<title>{esc(tip)}</title><rect class="track" x="0" y="0" width="100" height="6"/>'
                    f'<rect class="fill" x="0" y="0" width="{max(w, 0.6):.2f}" height="6"/></svg></div>')
    return f'<figure class="chart"><figcaption>{esc(L("chart_tokens"))}</figcaption>{"".join(rows)}</figure>'


def ticks(t0, t1):
    """(timestamp, label) of evenly spaced clock ticks between t0 and t1, at most about 6; a new day gets its date."""
    span = max(t1 - t0, 60)
    step = next((s for s in (900, 1800, 3600, 7200, 10800, 21600, 43200, 86400) if span / s <= 6), 86400)
    start = datetime.datetime.fromtimestamp(t0)
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    t = midnight + datetime.timedelta(seconds=step * (int((start - midnight).total_seconds()) // step + 1))
    out, prev_day = [], start.date()
    while t.timestamp() < t1:
        label = t.strftime("%H:%M")
        if t.date() != prev_day:
            label = t.strftime("%d.%m ") + label
            prev_day = t.date()
        out.append((t.timestamp(), label))
        t += datetime.timedelta(seconds=step)
    return out


def timeline(g):
    """The task's runs and waits on a time axis as an SVG figure: automatic, interactive, waiting, failed; "" with
    nothing timed."""
    L, runs, wts, it = g["L"], g["runs"], g["waits"], g["task"]
    spans = [(r["start"], r["end"]) for r in runs if r["start"] and r["end"]]
    lk = it.get("lock") or {}
    live = parse_time(lk.get("since")) if it["status"] == "running" else None
    if live:
        spans.append((live, g["now"]))
    spans += [(w["start"], w["end"]) for w in wts]
    if not spans:
        return ""
    t0, t1 = min(s for s, _ in spans), max(e for _, e in spans)
    span = max(t1 - t0, 60)

    def x(t):
        """t as an x position on the 0-1000 axis."""
        return 1000 * (t - t0) / span

    lanes = {"auto": 4, "interactive": 30, "wait": 56}
    rects = []
    for r in runs:
        if not (r["start"] and r["end"]):
            continue
        cls = "bad" if r["outcome"] in ("failed", "stopped") else ("inter" if r["mode"] == "interactive" else "auto")
        y = lanes["interactive" if r["mode"] == "interactive" else "auto"]
        tip = f'{L.stage(r["stage"])} · {L.minutes(r["minutes"])} · {r["outcome"]}'
        rects.append(f'<rect class="{cls}" x="{x(r["start"]):.1f}" y="{y}" width="{max(x(r["end"]) - x(r["start"]), 2):.1f}"'
                     f' height="20"><title>{esc(tip)}</title></rect>')
    if live:
        tip = f'{L.stage(lk.get("stage") or it["stage"])} · {L("running_now")}'
        rects.append(f'<rect class="live" x="{x(live):.1f}" y="{lanes["auto"]}" width="{max(x(g["now"]) - x(live), 2):.1f}"'
                     f' height="20"><title>{esc(tip)}</title></rect>')
    for w in wts:
        tip = f'{L.span((w["end"] - w["start"]) / 60)} · {w["what"] or L.stage(w["stage"])}'
        rects.append(f'<rect class="wait" x="{x(w["start"]):.1f}" y="{lanes["wait"]}" width="{max(x(w["end"]) - x(w["start"]), 2):.1f}"'
                     f' height="20"><title>{esc(tip)}</title></rect>')
    grid = "".join(f'<line class="grid" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="0" y2="80"/>' for t, _ in ticks(t0, t1))
    labels = "".join(f'<span style="left:{x(t) / 10:.2f}%">{esc(lbl)}</span>' for t, lbl in ticks(t0, t1))
    legend = "".join(f'<span><i class="chip {c}"></i>{esc(L(k))}</span>'
                     for c, k in (("auto", "lane_auto"), ("inter", "lane_inter"), ("wait", "lane_wait"), ("bad", "lane_fail")))
    return (f'<figure class="chart timeline"><figcaption>{esc(L("timeline"))}</figcaption>'
            f'<div class="legend">{legend}</div>'
            f'<svg viewBox="0 0 1000 80" preserveAspectRatio="none" role="img" aria-label="{esc(L("timeline"))}">'
            f'<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<rect width="6" height="6" class="wait-bg"/><line x1="0" y1="0" x2="0" y2="6" class="wait-line"/></pattern></defs>'
            f'{grid}{"".join(rects)}</svg><div class="ticks">{labels}</div></figure>')


def covered(spans):
    """Seconds covered by the spans, overlaps counted once."""
    total, end = 0.0, None
    for a, b in sorted(spans):
        if end is None or a > end:
            total += b - a
            end = b
        elif b > end:
            total += b - end
            end = b
    return total


def sec_time(g):
    """The "Time" section's HTML: h0's, the user's and token totals, the calendar split into work, waiting and idle,
    and the per-stage charts folded."""
    L, runs = g["L"], g["runs"]
    if not runs:
        return f'<p class="muted">{esc(L("no_runs"))}</p>'
    known = [r for r in runs if r["tokens"] is not None]
    tokens = sum(r["tokens"] for r in known)
    minutes = sum(r["minutes"] or 0 for r in runs)
    um = [n["minutes"] for n in g["notes"] if isinstance(n.get("minutes"), (int, float))]
    you, sessions = g.get("you") or (None, 0)
    tiles = [(L.minutes(minutes), L("tot_h0"))]
    if you:
        tiles.append(("≈ " + L.minutes(you), L("tot_you_est", n=sessions, s=L.plural(sessions, "s"))))
    if um:
        tiles.append((L.minutes(sum(um)), L("tot_user")))
    if known:
        tiles.append((L.tokens(tokens), L("tot_tokens") + (" · " + L("tot_week", p=L.pct(tokens / g["tpp"]))
                                                           if g["tpp"] else "")))
    out = ['<div class="tiles">' + "".join(f'<div class="tile"><div class="big">{inline(v)}</div>'
                                           f'<div class="muted">{inline(k)}</div></div>' for v, k in tiles) + "</div>"]
    starts = [r["start"] for r in runs if r["start"]]
    ends = [r["end"] for r in runs if r["end"]]
    if starts and ends:
        wall = max(ends) - min(starts)
        work = covered([(r["start"], r["end"]) for r in runs if r["start"] and r["end"]])
        waited = covered([(w["start"], w["end"]) for w in g["waits"]])
        idle = max(wall - covered([(r["start"], r["end"]) for r in runs if r["start"] and r["end"]]
                                  + [(w["start"], w["end"]) for w in g["waits"]]), 0)
        fmt = "%d.%m %H:%M"
        a = datetime.datetime.fromtimestamp(min(starts)).strftime(fmt)
        b = datetime.datetime.fromtimestamp(max(ends)).strftime(fmt)
        out.append(f'<p class="cal-head"><b>{esc(L("cal", d=L.span(wall / 60)))}</b> <span class="muted">({a} → {b})</span></p>')
        if wall > 0:
            parts = [("w", work, "cal_work"), ("y", waited, "cal_wait"), ("q", idle, "cal_idle")]
            out.append('<div class="cal" role="img" aria-label="' + esc(L("cal", d=L.span(wall / 60))) + '">'
                       + "".join(f'<i class="{c}" style="width:{100 * v / wall:.1f}%"></i>' for c, v, _ in parts if v > 0)
                       + "</div>")
            out.append('<div class="legend">' + "".join(
                f'<span><i class="chip {c}"></i>{esc(L(k, d=L.span(v / 60)))}</span>' for c, v, k in parts if v >= 60) + "</div>")
    inner = [bar_chart(g), timeline(g)]
    est = [r for r in runs if r["est"]]
    if est:
        inner.append(f'<p class="note">{esc(L("est", n=len(est), t=len(runs)))}</p>')
    if len(known) < len(runs):
        inner.append(f'<p class="note">{esc(L("unknown", n=len(runs) - len(known)))}</p>')
    out.append(f'<details><summary>{esc(L("per_stage"))}</summary>{"".join(inner)}</details>')
    if not um and not you:
        short = g["task"].get("roadmap") or h0_qbase.short(g["task"])
        out.append(f'<p class="note">{inline(L("tot_user_none", id=short))}</p>')
    return "\n".join(out)


def capital(text):
    """The text with its first letter capitalised."""
    return text[:1].upper() + text[1:]


def sec_flow(g):
    """The "Where the flow stumbled" section's HTML: failed and stopped runs, waits, rewinds and changed provisional
    answers."""
    L, out = g["L"], []
    for r in g["runs"]:
        notes = capital(r["notes"])
        if r["outcome"] == "failed":
            out.append(L("f_failed", d=L.minutes(r["minutes"]), stage=L.stage(r["stage"]), notes=notes))
        elif r["outcome"] == "stopped":
            out.append(L("f_stopped", d=L.minutes(r["minutes"]), stage=L.stage(r["stage"]), notes=notes))
    for w in g["waits"]:
        d = L.span((w["end"] - w["start"]) / 60)
        if w["what"]:
            out.append(L("f_wait_now" if w["ongoing"] else "f_wait", d=d, what=w["what"]))
        else:
            out.append(L("f_wait_stage", d=d, stage=L.stage(w["stage"])))
    for h in g["rewinds"]:
        out.append(L("f_rewind", stage=L.stage(h["stage"]), notes=capital(h.get("notes") or "")))
    for q in g["questions"]:
        if q["blocks"] == "provisional" and q["answered"] and q["answer"] and q["answer"] != q["rec"]:
            out.append(L("f_prov", head=q["head"], a=q["rec"], b=q["answer"]))
    if not out:
        return f'<p class="muted">{esc(L("flow_none"))}</p>'
    return '<ul class="lines">' + "".join(f"<li>{inline(x.strip())}</li>" for x in out) + "</ul>"


def link(path, base):
    """A link to the file, relative to the page's folder."""
    rel = os.path.relpath(path, base)
    return f'<a href="{esc(rel)}">{esc(os.path.relpath(path, os.path.dirname(base)) if rel.startswith("..") else rel)}</a>'


def sec_tech(g, out_dir):
    """The "Technical details" section's HTML, folded: commits, test facts, stage runs, the task's files, run logs."""
    L, d, out = g["L"], g["dir"], []
    blk = []
    if g["commits"] is None:
        blk.append(f'<p class="muted">{esc(L("no_branch"))}</p>')
    else:
        blk.append(f"<p>{esc(g['stat'])}</p>" if g["stat"] else "")
        blk.append("<ul class=\"mono\">" + "".join(f"<li>{esc(c)}</li>" for c in g["commits"][:60]) + "</ul>")
    out.append(f"<details><summary>{esc(L('commits'))} ({len(g['commits'] or [])})</summary>{''.join(blk)}</details>")
    facts = [(r["name"], r["facts"]) for r in g["rounds"] if r["facts"]]
    if facts:
        out.append(f"<details><summary>{esc(L('tests'))}</summary><ul class=\"lines\">"
                   + "".join(f"<li><b>{esc(n)}</b> {inline(f)}</li>" for n, f in facts) + "</ul></details>")
    rows = []
    for r in g["runs"]:
        when = datetime.datetime.fromtimestamp(r["start"]).strftime("%Y-%m-%d %H:%M") if r["start"] else "?"
        tok = ("≈" if r["est"] else "") + L.tokens(r["tokens"])
        rows.append(f'<tr><td><code>{esc(r["stage"])}</code></td><td>{esc(r["mode"])}</td><td><code>{esc(r["run"])}</code></td>'
                    f'<td>{esc(when)}</td><td class="num">{L.minutes(r["minutes"])}</td><td class="num">{tok}</td>'
                    f'<td>{esc(r["outcome"])}</td><td class="notes">{inline(r["notes"])}</td></tr>')
    if rows:
        out.append(f"<details><summary>{esc(L('stages'))} ({len(rows)})</summary><div class=\"scroll\"><table>"
                   "<thead><tr><th>stage</th><th>mode</th><th>run</th><th>start</th><th>min</th><th>tokens</th>"
                   "<th>outcome</th><th>notes</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div></details>")
    names = ["task.md", "plan-brief.md", "plan.md", "plan-review.md", "decisions.md", "questions.md",
             "phase-notes.md", "ac-matrix.md", "ledger.md", "follow-ups.md", "proof.md", "pr-draft.md", "handover.md",
             "feedback.md", "replies.md", "findings.md", "research.md", "notes.jsonl", "decisions.jsonl", "task.json"]
    files = [os.path.join(d, n) for n in names if os.path.isfile(os.path.join(d, n))]
    files += sorted(glob.glob(os.path.join(d, "self-check", "*", "report.md")))
    out.append(f"<details><summary>{esc(L('files'))}</summary><ul class=\"mono\">"
               + "".join(f"<li>{link(p, out_dir)}</li>" for p in files) + "</ul></details>")
    logs = []
    for r in g["runs"]:
        rd = os.path.join(d, "runs", r["run"] or "")
        present = [n for n in ("run-log.md", "session.log", "cap.log", "result.json") if os.path.isfile(os.path.join(rd, n))]
        if r["run"] and present:
            logs.append(f"<li><code>{esc(r['stage'])}</code> " + " · ".join(link(os.path.join(rd, n), out_dir) for n in present)
                        + "</li>")
    if logs:
        out.append(f"<details><summary>{esc(L('logs'))}</summary><ul class=\"mono\">{''.join(logs)}</ul></details>")
    return "\n".join(out)


def fold(title, summary, body, opened=False):
    """A section folded under its title and summary, open when asked."""
    return (f'<section><details class="fold"{" open" if opened else ""}><summary><b>{esc(title)}</b>'
            f' <span class="muted">· {esc(summary)}</span></summary>{body}</details></section>')


def handover_sections(g, out_dir):
    """The handover's sections (next steps, risks, limits) when there is one, then leads and lessons, folded open when
    they need the user."""
    L, out = g["L"], []
    if g["has_handover"]:
        out.append(f'<section><h2>{esc(L("s_next"))}</h2>{sec_next(g, out_dir)}</section>')
        out.append(f'<section><h2>{esc(L("s_risks"))}</h2>{sec_risks(g, out_dir)}</section>')
        out.append(f'<section><h2>{esc(L("s_limits"))}</h2>{sec_limits(g, out_dir)}</section>')
    for title, (res, needs_you) in ((L("s_leads"), sec_leads(g)), (L("s_lessons"), sec_lessons(g))):
        if res:
            out.append(fold(title, res[0], res[1], opened=needs_you))
    return out


def next_step(g):
    """The user's next step on a handed-over task: test it, then make the PR (or merge, in a project without pull
    requests); bugs found send it back to fixing."""
    it = g["task"]
    tried = it.get("tested") or {}
    head = (it.get("resources") or {}).get("head_sha")
    if tried.get("result") == "bugs" and (not tried.get("head") or tried.get("head") == head):
        return "next_fix"
    if tried.get("result") != "works" or (tried.get("head") and head and tried["head"] != head):
        return "next_test"
    return "next_pr" if h0_tbase.uses_prs(g["ctx"]) else "next_merge"


def render(g, out_path):
    """The report as one self-contained HTML page; out_path only sets where its links point from."""
    L, it = g["L"], g["task"]
    text, tone = status_line(g)
    short = it.get("roadmap") or h0_qbase.short(it)
    when = datetime.datetime.fromtimestamp(g["now"]).strftime("%Y-%m-%d %H:%M")
    project = os.path.basename(os.path.dirname(os.path.realpath(g["ctx"])))
    out_dir = os.path.dirname(os.path.abspath(out_path))
    parts = [
        (f'<!doctype html><html lang="{L.code}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(L("title", id=short))}</title>{h0_page.style(CSS)}</head><body><i id="dark"></i><i id="light"></i><main>'),
        f'<header><div class="kicker">{esc(L("kicker"))} · {esc(project)} · {esc(short)}</div>'
        f'<h1>{inline(g["title"])}</h1><span class="pill {tone}">{esc(text)}</span>'
        + (f' <span class="pill info">{esc(L(next_step(g)))}</span>' if text == L("st_ready") and not it.get("pr") else "")
        + "</header>",
        *handover_sections(g, out_dir),
        f'<section><h2>{esc(L("s_got"))}</h2>{sec_got(g, skip_summary=g["has_handover"])}</section>',
        fold(L("s_dec"), *sec_decisions(g)),
        fold(L("s_qual"), *sec_quality(g)),
        f'<section><h2>{esc(L("s_time"))}</h2>{sec_time(g)}</section>',
        f'<section><h2>{esc(L("s_flow"))}</h2>{sec_flow(g)}</section>',
        f'<section class="tech"><h2>{esc(L("s_tech"))}</h2>{sec_tech(g, out_dir)}</section>',
        f'<footer>{esc(L("footer", path=g["dir"], when=when))}</footer></main></body></html>',
    ]
    return "\n".join(parts) + "\n"


def write_report(ctx, ref, out=None, now=None, use_logs=True):
    """Gathers the task found by ref, writes its report (to out, else <task dir>/report.html) and returns the path."""
    d, it = h0_qbase.find_task(ctx, ref)
    out = out or os.path.join(d, "report.html")
    g = gather(ctx, d, it, now=now, use_logs=use_logs)
    page = render(g, out)
    return h0_roadmap_map.write_file(out, page)


def main(argv):
    """The command line: writes the report and prints its path; exit 2 without a context, 4 for an unknown task."""
    p = argparse.ArgumentParser(prog="h0-report.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ctx")
    p.add_argument("task")
    p.add_argument("-o", "--out")
    p.add_argument("--no-session-logs", action="store_true", help="don't estimate missing token counts from session logs")
    a = p.parse_args(argv)
    ctx = a.ctx or h0_tbase.find_ctx()
    if not ctx or not os.path.isdir(ctx):
        print("no _h0_context here; pass --ctx", file=sys.stderr)
        return 2
    try:
        path = write_report(os.path.realpath(ctx), a.task, a.out, use_logs=not a.no_session_logs)
    except (h0_tbase.NotFound, h0_qbase.Refused) as e:
        print(e, file=sys.stderr)
        return 4
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
