"""The day's overview from h0_today as a day file plus one local page that shows it.

Each run builds the rows and merges them into the day's file, `<date>.json`, never replacing it:
a row seen earlier today and gone now is kept, marked completed (confirmed by the system) with
the time and what happened; a row that comes back is open again. A new day starts empty.

Three blocks come first, and a row never moves between them:
- Today's plan: the user's notes for today and the overdue ones;
- Reviews: one row per PR someone asked the user to review: to review, reviewing (h0's review
  runs), ready (h0's report is there; green to approve, red for changes), published (GitHub shows the review posted), merged or closed (the PR merged or closed since); asked again, the
  same row is to review again with the round under the word;
- My work: one row per item for its whole life: planned, in progress, test it, then make PR or merge (h0 tasks; make PR
  once built and handed over), then the PR:
  draft, in review, changes (a person's review that is not an approval), in progress (the user or
  h0 is answering it), approved; merged or closed once it leaves. The h0 tasks naming a PR are lines of its row.
A row's word is where the item stands, from GitHub when it has a PR; `turn` says who it waits for
(you, them, h0), rows waiting for the user come first, and one that came back to the user today
says so. Then per project: approvals, reminders, leads, security, cleanup, assigned issues.
A run without GitHub (`local`) rebuilds everything from the GitHub part the last full run left in
the day file, so both kinds of run draw the same page.

Files, in `<ctx>/today/` for one project (`~/.local/share/h0/today/` for every project):
`<date>.json` (the day), `<date>.js` (the same, as a script the page can load from disk),
`days.js` (the days there are) and `index.html`, the page. The page reloads the day's script
every 30 s, so a new run shows up in an open tab by itself; no server. Ticks live in the browser
(localStorage, per day): a ticked row can be unticked, a completed one can't.
"""
import datetime
import fcntl
import json
import os
import re

import h0_page
import h0_roadmap_map

COPY_ICON = ('<span class="ic" aria-hidden="true"><svg class="i-copy" viewBox="0 0 16 16" width="13" height="13"><rect x="5" y="5" width="9" height="9" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M11 5V3.5A1.5 1.5 0 0 0 9.5 2h-6A1.5 1.5 0 0 0 2 3.5v6A1.5 1.5 0 0 0 3.5 11H5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg><svg class="i-ok" viewBox="0 0 16 16" width="13" height="13"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2"/></svg></span>')
PAGES = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "h0", "today")
STAGES = {"refine": "refine (what to build)", "plan": "plan", "plan-check": "plan check", "implement": "building",
          "self-check": "self-review", "proof": "proof", "pr-draft": "PR draft", "handover": "handover",
          "snapshot": "reading the PR", "assess": "checking the comments", "decide": "checking and deciding the comments",
          "fix": "fixing", "replies": "replies", "review": "reviewing", "none": "not started"}


DONE = {"none": "New", "refine": "Refined", "plan": "Planned", "plan-check": "Plan checked", "implement": "Building",
        "self-check": "Reviewed", "proof": "Proven", "pr-draft": "PR drafted", "handover": "Built", "snapshot": "PR read",
        "assess": "Assessed", "decide": "Decided", "fix": "Fixed", "replies": "Replies drafted"}
PR_DOT = {"draft": "wait", "in review": "info", "changes": "bad", "approved": "good"}
URGENCY = ("bad", "good", "wait", "run", "info", "idle")
REVIEW_KEY = r"review:(.+)#(\d+)$"
REVIEW_ORDER = ("stopped", "ready", "to review", "queued", "reviewing")
VERDICT = {"APPROVED": ("good", "you approved"), "CHANGES_REQUESTED": ("bad", "you asked for changes")}
PR_END = {"MERGED": "merged", "CLOSED": "closed"}
SEV_DOT = {"critical": "crit", "major": "major", "minor": "minor"}
SEV_ORDER = {"damage": ("critical", "major", "minor"), "reach": ("user", "admin", "internal", "none"),
             "often": ("often", "sometimes", "rare")}
CATEGORIES = (("today", "Today's plan", "wait"), ("reviews", "Reviews", "wait"), ("mine", "My work", "info"),
              ("planned", "Reminders", "run"), ("leads", "Leads", "idle"), ("house", "Housekeeping", "good"))
SORTED = ("Reviews", "My work")
GONE = {"retro": "retro done", "pr": "PR merged or closed", "review": "review done", "note": "reminder done", "lead": "lead handled",
        "task": "task moved on", "approval": "decided", "approvals": "decided", "cleanup": "cleaned up",
        "sec": "fixed", "assigned": "issue closed or got a task", "gh": "closed"}
CACHED = ("review_requests", "my_prs", "my_reviews", "my_closed", "github")
PROJECT_CACHED = ("assigned", "cleanup", "security")
TASK_ENDS = ("pr_end", "issue_closed")
QUEUE_DOT = {"running": "run", "next": "idle", "waiting": "wait", "blocked": "bad"}
BLOCKED = {"blocked:question": "a question waits for your answer", "blocked:failed": "failed twice: retry it in the hub"}
CSS = """
.wrap { display: grid; grid-template-columns: 190px minmax(0, 900px) 280px; min-height: 100vh; }
aside { border-left: 1px solid var(--line); padding: 20px 16px 40px; min-width: 0; }
aside .qin { position: sticky; top: 20px; }
.qhead { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.qhead h2 { margin: 0; }
.qstate { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted);
  border: 1px solid var(--line); border-radius: 999px; padding: 1px 9px 1px 7px; }
.qstate .dot { width: 8px; height: 8px; margin-top: 0; }
.qstate.on { color: var(--run); border-color: var(--run); font-weight: 600; }
.qonce { margin: 6px 0 0; font-size: 12px; color: var(--muted); text-align: right; }
.qwhy { margin: 5px 0 0; font-size: 11.5px; line-height: 1.4; color: var(--muted); text-align: right; }
.qwhy.bad { color: var(--bad); }
.qstart { text-align: right; }
.qstart .cmd { margin-top: 4px; padding: 1px 5px 1px 7px; gap: 6px; }
.qstart .cmd code { font-size: 11.5px; }
.qstate.bad { color: var(--bad); border-color: var(--bad); }
aside h3 { display: flex; justify-content: space-between; align-items: baseline; margin: 18px 0 6px; font-size: 11px;
  font-weight: 600; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
aside h3 small { font-weight: 500; text-transform: none; letter-spacing: 0; font-size: 12px; font-variant-numeric: tabular-nums; }
aside ol { list-style: none; margin: 0; padding: 0; background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
  overflow: hidden; }
aside li { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 6px; padding: 8px 10px 9px;
  border-top: 1px solid var(--line); border-left: 3px solid transparent; }
aside li:first-child { border-top: 0; }
aside li.running { border-left-color: var(--run); }
aside li.blocked { border-left-color: var(--bad); }
.qn { color: var(--muted); font-size: 12px; font-variant-numeric: tabular-nums; padding-top: 1px; }
.qref { font: 600 12px/1.4 var(--mono); color: var(--muted); }
.qt { font-size: 13.5px; font-weight: 500; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.qline { font-size: 12px; margin-top: 3px; color: var(--muted); }
.qline.run { color: var(--run); font-weight: 600; } .qline.wait { color: var(--wait); } .qline.bad { color: var(--bad); }
aside .none { margin-top: 8px; }
.qempty { border: 1.5px dashed var(--idle); border-radius: 8px; padding: 14px 10px; text-align: center;
  color: var(--muted); font-size: 12px; margin-top: 8px; }
@media (max-width: 1100px) { .wrap { grid-template-columns: 190px minmax(0, 1fr); }
  aside { grid-column: 2; border-left: 0; border-top: 1px solid var(--line); padding: 16px 24px 40px; max-width: 900px; } }
nav { border-right: 1px solid var(--line); padding: 20px 12px; }
nav h3 { margin: 0 0 8px; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
nav ul { list-style: none; margin: 0; padding: 0; }
nav ul + h3 { margin-top: 18px; }
nav li a { display: block; padding: 3px 8px; border-radius: 6px; color: var(--fg); text-decoration: none; font-size: 13px; }
nav li.here a { background: var(--panel); border: 1px solid var(--line); font-weight: 600; }
main { padding: 20px 24px 60px; max-width: 900px; min-width: 0; }
header { position: sticky; top: 0; z-index: 5; background: var(--bg); margin: -20px -24px 0; padding: 16px 24px 10px;
  border-bottom: 1px solid var(--line); }
header .top { display: flex; align-items: baseline; gap: 16px; flex-wrap: wrap; }
section { scroll-margin-top: 110px; }
h1 { margin: 0; font-size: 20px; }
#count { color: var(--muted); font-size: 13px; }
.pills { margin-top: 10px; }
.pill.on { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
section.off { display: none; }
.prio { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; }
section { margin-top: 22px; }
h2 { display: flex; align-items: center; gap: 8px; font-size: 13px; text-transform: uppercase; letter-spacing: .06em;
  color: var(--muted); margin: 0 0 6px; }
h2 small { font-weight: 400; }
summary { list-style: none; }
summary::-webkit-details-marker { display: none; }
summary h2::after { content: "show"; font-size: 11px; text-transform: none; letter-spacing: 0; color: var(--accent); }
details[open] summary h2::after { content: "hide"; }
section ul { list-style: none; margin: 0; padding: 0; background: var(--panel); border: 1px solid var(--line);
  border-radius: 8px; }
section li { padding: 9px 12px; border-top: 1px solid var(--line); display: grid;
  grid-template-columns: 18px 10px 96px 84px minmax(0, 1fr); gap: 8px; align-items: start; }
.ref { display: flex; flex-direction: column; font-size: 13px; line-height: 1.3; padding-top: 1px; }
.ref b { font-weight: 600; font-variant-numeric: tabular-nums; }
.ref a { color: var(--fg); text-decoration: none; border-bottom: 1px solid var(--line); }
.ref i { font-style: normal; color: var(--muted); font-size: 12px; }
section li:first-child { border-top: 0; }
input[type=checkbox], .nobox { margin: 3px 0 0; width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
.dot { margin-top: 6px; }
h2 .dot { margin-top: 0; }
.word { margin-top: 2px; display: flex; flex-direction: column; }
.word i { font-style: normal; text-transform: none; letter-spacing: 0; color: var(--muted); font-weight: 500;
  font-size: 12px; font-variant-numeric: tabular-nums; }
.cmd { display: inline-flex; align-items: center; gap: 8px; margin-top: 5px; max-width: 100%; border: 1px solid var(--line);
  background: var(--chip); border-radius: 6px; padding: 2px 6px 2px 8px; cursor: pointer; color: var(--fg); font: inherit; }
.cmd code { font: 12.5px/1.5 var(--mono); overflow-wrap: anywhere; text-align: left; }
.ic { display: inline-flex; color: var(--muted); } .ic .i-ok { display: none; }
.ok .ic { color: var(--accent); } .ok .ic .i-copy { display: none; } .ok .ic .i-ok { display: inline; }
.cmd:hover { border-color: var(--accent); }
.idcopy { display: inline-flex; align-items: center; gap: 6px; width: max-content; border: 1px solid var(--line);
  background: var(--chip); border-radius: 6px; padding: 1px 6px; cursor: pointer; color: var(--fg); font: inherit;
  text-transform: none; letter-spacing: 0; }
.idcopy code { font: 600 12px/1.5 var(--mono); }

.idcopy:hover { border-color: var(--accent); }
.body { min-width: 0; }
.t { font-weight: 500; overflow-wrap: anywhere; }
.t a { color: var(--fg); text-decoration: none; border-bottom: 1px solid var(--line); }
.t a:hover { border-bottom-color: var(--fg); }
.s { color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
a.chip:hover { text-decoration: underline; }
li.done .t, li.done .s { text-decoration: line-through; color: var(--done); }
li.done .t a { color: var(--done); }
li.done .dot { opacity: .35; }
.none { color: var(--muted); margin: 0; font-size: 13px; }
.problems li { grid-template-columns: 1fr; }
@media (max-width: 640px) { .wrap { grid-template-columns: 1fr; } aside { grid-column: auto; padding: 16px; } nav { border-right: 0; border-bottom: 1px solid var(--line); }
  nav ul { display: flex; flex-wrap: wrap; gap: 4px; } main { padding: 16px; }
  header { margin: -16px -16px 0; padding: 12px 16px 8px; }
  section li { grid-template-columns: 18px 10px 64px minmax(0, 1fr); } .word { display: none; } }

li.completed .t, li.completed .s { text-decoration: line-through; color: var(--done); }
li.completed .t a { color: var(--done); }
li.completed .dot { opacity: .35; }
.gone { font-size: 12px; color: var(--good); margin-top: 2px; }
.part { display: flex; gap: 8px; align-items: baseline; margin-top: 2px; }
.part .src { font-size: 11px; font-weight: 600; color: var(--muted); min-width: 46px; }
.part .pw { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; min-width: 64px; }
.pw.bad { color: var(--bad); } .pw.wait { color: var(--wait); } .pw.run { color: var(--run); }
.pw.good { color: var(--good); } .pw.idle { color: var(--idle); } .pw.info { color: var(--info); }
.part a { color: var(--muted); }
.hist { margin-top: 4px; border-left: 2px solid var(--line); padding-left: 8px; font-size: 12px; color: var(--muted); }
.hist b { font-weight: 600; font-variant-numeric: tabular-nums; }
.hist summary { font-size: 11px; color: var(--accent); width: max-content; }
.hist summary::before { content: "▸ "; } .hist[open] summary::before { content: "▾ "; }
.hist:not([open]) { border-left-color: transparent; padding-left: 0; }
.gone.dropped { color: var(--muted); } .gone.back { color: var(--wait); }
li.completed .dot.verdict { opacity: 1; }
.turn li:not([data-turn="you"]), .turn li.completed { display: none; }
input[type=checkbox]:disabled { cursor: default; opacity: .8; }
#updated { color: var(--muted); font-size: 12px; }
#head { font-size: 16px; font-weight: 600; color: var(--muted); }
.dot.crit { background: var(--bad); } .dot.major { background: var(--wait); } .dot.minor { background: var(--run); } .dot.nit { background: var(--idle); }
.word.crit { color: var(--bad); } .word.major { color: var(--wait); } .word.minor { color: var(--run); } .word.nit { color: var(--idle); }
.later { margin-top: 8px; }
.later > summary { font-size: 12.5px; color: var(--accent); width: max-content; padding: 2px 0; }
.later > summary::before { content: "▸ "; } .later[open] > summary::before { content: "▾ "; }
.later > ul { margin-top: 6px; }
"""
APP = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>h0 daily routine</title>
<style>{{CSS}}</style></head>
<body><div class="wrap">
<nav><h3>Days</h3><ul id="days"></ul><h3 id="weeks-h" hidden>Week logs</h3><ul id="weeks"></ul><h3 id="links-h" hidden>Links</h3><ul id="links"></ul></nav>
<main><header><div class="top"><h1>h0 daily routine</h1><span id="head"></span><span id="count"></span><span id="updated"></span></div>
<div class="pills" id="pills"></div></header>
<div id="body"></div>
</main><aside id="queue"><div class="qin" id="qin"></div></aside></div>
<script>
const ICON = {{ICON}}, CATS = {{CATS}};
let day = null, doc = null, filter = "all", openDetails = {};
try { openDetails = JSON.parse(localStorage.getItem("h0-today-open") || "{}"); } catch (e) {}
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
const store = () => `h0-today:${doc ? doc.scope : ""}:${day}`;
function ticks() { try { return JSON.parse(localStorage.getItem(store()) || "{}"); } catch (e) { return {}; } }
function saveTicks(t) { try { localStorage.setItem(store(), JSON.stringify(t)); } catch (e) {} }
function load(src) { const s = document.createElement("script"); s.src = `${src}?t=${Date.now()}`; s.onload = s.onerror = () => s.remove(); document.head.appendChild(s); }
const link = (url, text) => url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${text}</a>` : text;
function hm(iso) { return iso ? iso.slice(11, 16) : ""; }
function item(r, t) {
  const dropped = r.status === "dropped", done = r.status === "completed" || dropped, checked = done || ( !!t[r.key] && (!r.sig || t[r.key + "#sig"] === r.sig || (!t[r.key + "#sig"] && !r.parts)));
  const box = r.check || done ? `<input type="checkbox" data-key="${esc(r.key)}" ${checked ? "checked" : ""} ${done ? "disabled title='confirmed by h0'" : ""} aria-label="done">` : '<span class="nobox"></span>';
  const word = esc(r.word) + (r.word_note ? `<i>${esc(r.word_note)}</i>` : "") + (r.word_sub ? `<button class="idcopy" type="button" title="copy" data-cmd="${esc(r.word_sub)}"><code>${esc(r.word_sub)}</code>${ICON}</button>` : "");
  const ref = `<span class="ref"><b>${link(r.ref_url, esc(r.ref))}</b><i>${esc(r.state)}</i></span>`;
  const chips = (r.chips || []).map(([c, u]) => u ? `<a class="chip" href="${esc(u)}" target="_blank" rel="noopener">${esc(c)}</a>` : `<span class="chip">${esc(c)}</span>`).join("");
  const cmd = r.cmd && !done ? `<button class="cmd" type="button" title="copy" data-cmd="${esc(r.cmd)}"><code>${esc(r.cmd)}</code>${ICON}</button>` : "";
  const gone = dropped ? `<div class="gone dropped">✕ dropped ${hm(r.completed_at)} · ${esc(r.completed_why)}</div>`
    : done ? `<div class="gone">✓ completed ${hm(r.completed_at)} · ${esc(r.completed_why)}</div>` : "";
  const cls = done ? "completed" : (checked ? "done" : "");
  return `<li class="${cls}" data-row="${esc(r.key)}" data-turn="${done ? "" : esc(r.turn || "")}">${box}<span class="dot ${r.dot}${r.verdict ? " verdict" : ""}"></span><span class="word ${r.dot}">${word}</span>${ref}`
    + `<div class="body"><div class="t">${link(r.url, esc(r.text))}</div>${r.sub ? `<div class="s">${esc(r.sub)}</div>` : ""}${parts(r)}${r.progress ? `<div class="gone">↗ ${esc(r.progress)}</div>` : ""}${r.back && !done ? `<div class="gone back">↩ back with you since ${hm(r.back)}</div>` : ""}${gone}${cmd}${hist(r)}`
    + (chips ? `<div class="chips">${chips}</div>` : "") + "</div></li>";
}
function parts(r) {
  return (r.parts || []).map(p => `<div class="part"><span class="src">${esc(p.src)}</span><span class="pw ${p.dot}">${esc(p.word)}</span><span class="s">${link(p.url, esc(p.text))}</span></div>`).join("");
}
function hist(r) {
  const h = r.history || []; if (!h.length) return "";
  const open = openDetails["hist:" + r.key] === true ? " open" : "";
  return `<details class="hist" data-hist="${esc(r.key)}"${open}><summary>history · ${h.length}, last ${hm(h[h.length - 1].at)}</summary>`
    + `${h.map(x => `<div><b>${hm(x.at)}</b> ${esc(x.text)}</div>`).join("")}</details>`;
}
function render() {
  const t = ticks();
  const where = `${doc.date} · ${doc.scope === "all" ? "all projects" : doc.scope}`;
  document.getElementById("head").textContent = where;
  document.title = `h0 daily routine · ${where}`;
  document.getElementById("updated").textContent = `updated ${hm(doc.updated)}` + (doc.github_updated && doc.github_updated !== doc.updated ? ` · GitHub ${hm(doc.github_updated)}` : "");
  const n = {}; let total = 0, done = 0, boxes = 0, yours = 0;
  for (const s of doc.sections) { const keys = s.keys.filter(k => !doc.rows[k].later); n[s.category] = (n[s.category] || 0) + keys.length; total += keys.length;
    for (const k of keys) { const r = doc.rows[k], gone = r.status === "completed" || r.status === "dropped"; if (r.turn === "you" && !gone) yours++; if (r.check || gone) { boxes++; if (gone || t[k]) done++; } } }
  document.getElementById("count").textContent = boxes ? `${done} of ${boxes} done` : "";
  document.getElementById("pills").innerHTML = `<button type="button" class="pill" data-cat="all">All <b>${total}</b></button>`
    + `<button type="button" class="pill" data-cat="turn"><span class="dot bad"></span>Your turn <b>${yours}</b></button>`
    + CATS.filter(([c]) => n[c]).map(([c, label, tone]) => `<button type="button" class="pill" data-cat="${c}"><span class="dot ${tone}"></span>${label} <b>${n[c]}</b></button>`).join("");
  let html = doc.priorities ? `<p class="prio"><b>Your priorities:</b> ${esc(doc.priorities)}</p>` : "";
  for (const s of doc.sections) {
    const all = s.keys.map(k => doc.rows[k]), rows = all.filter(r => !r.later), later = all.filter(r => r.later);
    const head = `<h2><span class="dot ${s.tone}"></span>${esc(s.title)} <small>${rows.length}</small></h2>`;
    const id = "later:" + (s.id || s.title), open = openDetails[id] === true ? " open" : "";
    const more = later.length ? `<details class="later" data-later="${esc(id)}"${open}><summary>${later.length} less urgent</summary><ul>${later.map(r => item(r, t)).join("")}</ul></details>` : "";
    const inner = (rows.length ? `<ul>${rows.map(r => item(r, t)).join("")}</ul>` : later.length ? "" : '<p class="none">nothing</p>') + more;
    html += `<section data-cat="${s.category}"><details data-sec data-id="${esc(s.id || s.title)}" data-default="${s.folded ? "" : "open"}"><summary>${head}</summary>${inner}</details></section>`;
  }
  if (doc.problems.length) html += `<section class="problems"><h2>Could not check</h2><ul>${doc.problems.map(p => `<li><div class="body"><div class="s">${esc(p)}</div></div></li>`).join("")}</ul></section>`;
  document.getElementById("body").innerHTML = html;
  queue();
  applyFilter();
}
function queue() {
  const q = doc.queue || [], many = q.length > 1;
  let html = '';
  if (!q.length) html += '<div class="qhead"><h2>Queue</h2><span class="qstate"><span class="dot good"></span>idle</span></div><div class="qempty">nothing queued</div>';
  for (const p of q) {
    html += `<div class="qhead"><h2>${many ? esc(p.project) + " queue" : "Queue"}</h2><span class="qstate${p.run.going ? " on" : p.run.broken ? " bad" : ""}"><span class="dot ${p.run.going ? "run" : p.run.broken ? "bad" : "good"}"></span>${esc(p.run.word)}</span></div>`;
    if (p.run.at_once) html += `<p class="qonce">${esc(p.run.at_once)}</p>`;
    const queued = p.groups.some(g => g.rows.some(r => r.state === "next"));
    if (p.run.why) html += `<p class="qwhy${p.run.broken ? " bad" : ""}">${esc(p.run.why)}</p>${queued && p.run.start ? `<div class="qstart"><button class="cmd" type="button" title="copy" data-cmd="${esc(p.run.start)}"><code>${esc(p.run.start)}</code>${ICON}</button></div>` : ""}`;
    for (const g of p.groups) {
      html += `<h3>${esc(g.title)}${g.rows.length ? `<small>${g.rows.length}</small>` : ""}</h3>`;
      if (!g.rows.length) { html += '<div class="qempty">empty</div>'; continue; }
      html += `<ol>${g.rows.map(r => `<li class="${r.state}" data-q="${esc(r.id)}"><span class="qn">${r.n}</span><div class="qb"><div class="qref">${esc(r.ref)}</div>${r.title ? `<div class="qt" title="${esc(r.title)}">${esc(r.title)}</div>` : ""}<div class="qline ${r.tone}">${esc(r.line)}</div></div></li>`).join("")}</ol>`;
    }
  }
  document.getElementById("qin").innerHTML = html;
}
function applyFilter() {
  for (const p of document.querySelectorAll(".pill")) p.classList.toggle("on", p.dataset.cat === filter);
  document.getElementById("body").classList.toggle("turn", filter === "turn");
  for (const sec of document.querySelectorAll("section[data-cat]")) {
    const mine = filter === "turn" ? !!sec.querySelector('li[data-turn="you"]') : sec.dataset.cat === filter;
    sec.classList.toggle("off", !(filter === "all" || mine));
    const d = sec.querySelector("details[data-sec]");
    if (d) d.open = filter !== "all" || (d.dataset.id in openDetails ? openDetails[d.dataset.id] : !!d.dataset.default);
  }
}
document.addEventListener("click", async e => {
  const pill = e.target.closest(".pill");
  if (pill) { filter = pill.dataset.cat; try { localStorage.setItem("h0-today:filter", filter); } catch (x) {} applyFilter(); return; }
  const c = e.target.closest("button.cmd, button.idcopy");
  if (c) {
    try { await navigator.clipboard.writeText(c.dataset.cmd); }
    catch (x) { const r = document.createRange(); r.selectNodeContents(c.querySelector("code") || c); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); }
    c.classList.add("ok"); setTimeout(() => c.classList.remove("ok"), 1500); return;
  }
  const a = e.target.closest("nav a[data-day]");
  if (a) { e.preventDefault(); location.hash = a.dataset.day; }
});
document.addEventListener("change", e => {
  const b = e.target.closest("input[data-key]"); if (!b || b.disabled) return;
  const t = ticks(), row = doc && doc.rows[b.dataset.key];
  if (b.checked) { t[b.dataset.key] = new Date().toISOString(); if (row && row.sig) t[b.dataset.key + "#sig"] = row.sig; }
  else { delete t[b.dataset.key]; delete t[b.dataset.key + "#sig"]; }
  saveTicks(t); render();
});
document.addEventListener("toggle", e => {
  const d = e.target; if (!d.matches) return;
  if (d.matches("details[data-later]")) { if (d.open) openDetails[d.dataset.later] = true; else delete openDetails[d.dataset.later]; }
  else if (d.matches("details[data-hist]")) { if (d.open) openDetails["hist:" + d.dataset.hist] = true; else delete openDetails["hist:" + d.dataset.hist]; }
  else if (d.matches("details[data-sec]") && filter === "all") openDetails[d.dataset.id] = d.open;
  else return;
  try { localStorage.setItem("h0-today-open", JSON.stringify(openDetails)); } catch (err) {}
}, true);
window.addEventListener("storage", e => { if (doc && e.key === store()) render(); });
window.H0_DAYS = (list, weeks, links) => {
  const short = d => `${+d.slice(8, 10)}.${d.slice(5, 7)}`;
  document.getElementById("links-h").hidden = !(links || []).length;
  document.getElementById("links").innerHTML = (links || []).map(l => `<li>${link(l.url, esc(l.title))}</li>`).join("");
  document.getElementById("weeks-h").hidden = !(weeks || []).length;
  document.getElementById("weeks").innerHTML = (weeks || []).map(w => `<li><a href="week-${w}.html">from ${short(w)}</a></li>`).join("");
  const want = location.hash.slice(1);
  const pick = list.includes(want) ? want : list[0];
  document.getElementById("days").innerHTML = list.map(d => `<li${d === pick ? ' class="here"' : ""}><a href="#${d}" data-day="${d}">${d}</a></li>`).join("");
  if (pick && pick !== day) { day = pick; doc = null; load(`${day}.js`); }
};
window.H0_DAY = d => { if (d.date !== day) return; if (doc && doc.updated === d.updated && JSON.stringify(doc.queue) === JSON.stringify(d.queue)) return; doc = d; render(); };
window.addEventListener("hashchange", () => load("days.js"));
try { filter = localStorage.getItem("h0-today:filter") || "all"; } catch (e) {}
load("days.js");
setInterval(() => { load("days.js"); if (day) load(`${day}.js`); }, 30000);
</script>
</body></html>
"""


def _done(stage):
    """The word for a task that finished this stage ("Refined"); an unknown stage capitalized."""
    base = (stage or "none").split(":", 1)[0]
    return DONE.get(base, base.capitalize())


def _short_date(iso):
    """An ISO date as "18.11"; "" when it isn't one."""
    try:
        d = datetime.date.fromisoformat(iso[:10])
    except (TypeError, ValueError):
        return ""
    return f"{d.day}.{d.month:02d}"


def _plain(text):
    """The text without markdown links (their words stay) and backticks."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text or "")
    return text.replace("`", "")


def _stage(s):
    """A stage in the page's words, with its round when it has one."""
    s = s or "none"
    base = s.split(":", 1)[0]
    return STAGES.get(base, base) + (f" {s.split(':', 1)[1]}" if ":" in s else "")


def _local(iso):
    """A GitHub time (UTC) or a plain date as a local datetime, or None."""
    try:
        return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except (AttributeError, ValueError):
        return None


def _days(iso, today):
    """How long ago the time was, in days: "today", "1 day", "3 days"; "" without a time."""
    try:
        d = (datetime.date.fromisoformat(today) - _local(iso).date()).days
    except (AttributeError, TypeError, ValueError):
        return ""
    return "today" if d <= 0 else ("1 day" if d == 1 else f"{d} days")


def _for(iso, today):
    """"since today", "for 3 days"."""
    d = _days(iso, today)
    return "since today" if d == "today" else f"for {d}" if d else ""


def _ago(iso, today):
    """"today", "3 days ago"."""
    d = _days(iso, today)
    return d if d in ("today", "") else f"{d} ago"


def _at(iso, today):
    """"at 08:16" for a time today, "on 18.11" for another day, "" for none."""
    d = _local(iso)
    if not d:
        return ""
    return f"at {d:%H:%M}" if d.date().isoformat() == today else f"on {_short_date(d.date().isoformat())}"


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _round(n):
    """"2nd" and up for a round number; "" for the first."""
    return _ordinal(n) if (n or 1) > 1 else ""


def _row(key, dot, word, text, sub, url=None, chips=(), check=True, ref="", state="", cmd=None, word_sub="",
         turn=None, word_note=""):
    """A page row as the page reads it, every field present."""
    return {"key": key, "dot": dot, "word": word, "text": text, "sub": sub, "url": url, "chips": list(chips),
            "check": check, "ref": ref, "state": state, "cmd": cmd, "word_sub": word_sub, "turn": turn,
            "word_note": word_note}


def _task_ref(t):
    """The short reference shown for a task: its issue, its PR or its error's id; "" without any."""
    if t.get("issue"):
        return f"#{t['issue']}"
    if t.get("pr"):
        return f"PR #{t['pr']}"
    if t.get("source"):
        return t["source"]["id"].rsplit("-", 1)[-1]
    return ""


def _task_link(t):
    """Where a task's row links: its report, else its PR, else its issue."""
    return t.get("report") or t.get("pr_url") or t.get("issue_url")


def _source_line(src):
    """One sentence on the error a task came from: kind, where, events, last seen; "" without one."""
    if not src:
        return ""
    side = {"frontend": "frontend", "backend": "backend"}
    part = next((v for k, v in side.items() if k in (src.get("project") or "")), src.get("project") or "")
    bits = [f"{src.get('type') or 'error'} in the {part}".strip(), f"at {src['where']}" if src.get("where") else "",
            f"{src['events']} events" if src.get("events") else "",
            f"last {src['last_seen']}" if src.get("last_seen") else ""]
    return f"{src['name'].capitalize()} bug: " + ", ".join(b for b in bits if b) + ". "


def _task_chips(t, mine):
    """(label, url) chips of a task row: its error beside its issue or PR, its PR beside its issue, and its
    report when the row links elsewhere."""
    chips = []
    src = t.get("source")
    if src and (t.get("issue") or t.get("pr")):
        chips.append((f"{src['name']} {src['id'].rsplit('-', 1)[-1]}", src.get("url")))
    if t.get("pr") and t.get("issue"):
        chips.append((f"PR #{t['pr']}" + (" · yours" if t["pr"] in mine else ""), t.get("pr_url")))
    if t.get("report") and _task_link(t) != t.get("report"):
        chips.append(("report", t["report"]))
    return chips


def _n(n, one, many=None):
    """The count with the word in the right number: "1 bug", "3 bugs"."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _being_fixed(t):
    """A task blocked after two failed tries while a session is still changing its files."""
    return bool(t.get("failed") and t.get("active_at"))


def _h0_line(t, mine):
    """(dot, what h0 asks or does, the sentence, a command, whose turn) for a task."""
    g, src = t["group"], _source_line(t.get("source"))
    if t.get("issue_closed"):
        c = t["issue_closed"]
        how = {"completed": " as completed", "not_planned": " as not planned", "duplicate": " as a duplicate"}.get(c["reason"], "")
        return ("good", "issue closed", f"Issue #{t['issue']} was closed{how} {c['at']}".rstrip()
                + "; nothing to build, drop the task.", f"{t['id']} drop", "you")
    if t.get("pr_end"):
        e = t["pr_end"]
        if e["state"] == "merged":
            return ("good", "", f"PR #{t.get('pr')} merged {e['at']}".rstrip()
                    + "; tell the hub, so h0 closes the task and frees what it holds.", f"{t.get('change') or t['id']} merged", "you")
        return ("idle", "", f"PR #{t.get('pr')} was closed without merging {e['at']}".rstrip() + "; drop the task.",
                f"{t['id']} drop", "you")
    if g == "blocked":
        qs = t.get("questions") or []
        if qs:
            at = "" if (t.get("stage") or "none") == "none" else f" at {_stage(t.get('stage'))}"
            return ("bad", "question", f"{_n(len(qs), 'question')}{at}: {qs[0]}" + (" …" if len(qs) > 1 else ""),
                    f"/h0-hub continue {t['id']}", "you")
        if t.get("failed"):
            f = t["failed"]
            sub = f"{_stage(f.get('stage'))} failed twice: {f.get('why') or 'see its run'}"
            if t.get("active_at"):
                return ("run", "working", f"{sub}. A session is still working on it (last change {t['active_at']}).",
                        None, "h0")
            return "bad", "failed", sub + ".", f"/h0-hub continue {t['id']}", "you"
        why = t.get("block") or t["status"].split(":", 1)[-1]
        return "bad", "blocked", f"stopped at {_stage(t.get('stage'))}: {why}", f"/h0-hub continue {t['id']}", "you"
    if g == "test":
        tried = t.get("tested") or {}
        if tried.get("result") == "bugs":
            n = tried.get("bugs") or 0
            sub = (f"You found {_n(n, 'bug')}" + (f": {tried['text']}" if tried.get("text") else "") +
                   ". Fix them (or queue a fix), then test again.")
            return "bad", _n(n, "bug"), sub, f"/h0-hub {t['id']} works", "you"
        sub = (_plain(t.get("ready") or "Built and checked.") +
               " Try it with the handover's test script, then say how it went.")
        return "wait", "", sub, f"/h0-hub {t['id']} works", "you"
    if g == "send" and t.get("kind") == "feedback":
        sub = (f"Fixes and replies for PR #{t.get('pr')} are prepared: open it in h0-desk, check what "
               "you want, then push with a pending review or post.")
        return "wait", "", sub, None, "you"
    if g == "send":
        return ("wait", "", _plain(t.get("ready") or "Built and checked.")
                + " Everything to post is prepared: check it in h0-desk (or h0-post.py show), then Post (h0-post.py send).", None, "you")
    if g == "pr-ready":
        steps = t.get("steps") or 0
        return ("wait", _n(steps, "step") + " left" if steps else "", "Tested: it works. "
                + _plain(t.get("ready") or "Send it: h0-post.py send, as a draft PR or ready.")
                + (f" {_n(steps, 'step')} left before review." if steps else ""), None, "you")
    if g == "merge-ready":
        return ("wait", "", f"You tested it: it works. Merge {t.get('branch') or 'its branch'} when you're ready.",
                f"/h0-hub {t['id']} merged", "you")
    if g == "pr-open":
        sub = f"Your PR #{t.get('pr')} is open; when it merges, tell the hub \"{t['id']} merged\"."
        return "info", "PR open", sub, None, "them"
    if g == "replies":
        whose = "your PR" if t.get("pr") in mine else "the PR"
        return ("wait", "replies ready", f"Reply drafts for {whose} #{t.get('pr')} are ready to read and post.",
                f"/h0-hub replies {t['id']}", "you")
    if g == "your-ok":
        return "wait", "your OK", f"Waiting for your OK at {_stage(t.get('stage'))}.", None, "you"
    if g == "running" and t.get("stopped"):
        s, stg = t["stopped"], _stage(t.get("lock_stage") or t.get("stage"))
        at = f" (last change {s['at']})" if s.get("at") else ""
        if s.get("result") in ("done", "blocked"):
            who = "queue run" if s.get("mode") == "auto" else "session"
            sub = f"{_cap(stg)} finished, but its {who} ended before recording it{at}; continue records it."
        elif s["how"] == "gone":
            who = "queue run" if s.get("mode") == "auto" else "session"
            sub = f"The {who} running {stg} has ended{at}; nothing is working on it."
        else:
            sub = f"No change in {stg} since {s['at']}; its session has likely ended."
        return "bad", "stopped", sub, f"/h0-hub continue {t['id']}", "you"
    if g == "running" and t.get("quiet"):
        q, stg = t["quiet"], _stage(t.get("lock_stage") or t.get("stage"))
        if q.get("mode") == "auto":
            return "wait", "quiet", f"No change in {stg} since {q['at']}; the queue stage may be stuck.", None, "h0"
        return ("wait", "quiet", f"No change in {stg} since {q['at']}; it may be waiting for you in its session.",
                None, "you")
    if g == "running":
        return "run", "running", src + f"Running {_stage(t.get('lock_stage') or t.get('stage'))} now.", None, "h0"
    nxt = f"Next: {_stage(t['next'])}" if t.get("next") else "Nothing left before its target"
    last = t.get("last") or {}
    if last.get("outcome") == "stopped" and "signal" in (last.get("notes") or ""):
        at = _hm(last.get("end"))
        src += f"The queue was stopped during {_stage(last.get('stage'))}{' at ' + at if at else ''}; it starts over. "
    if t.get("in_queue") and t.get("next"):
        why = t.get("queue_why") or ""
        why = why.removeprefix("slot: ")
        tail = f"; {why}" if why.startswith("waits") else f" (waits: {why})" if why else ""
        return "idle", "queued", src + f"{nxt}{tail}.", None, "h0"
    return "idle", "", src + f"{nxt}.", f"/h0-build {t['id']}", "you"


def task_row(name, t, mine, steps=None):
    """An h0 task as a work item: planned (nothing run yet), in progress, or in review once its PR is
    open; under the word what h0 asks or does (question, failed, test it, make PR or merge, your OK, running)."""
    dot, note, sub, cmd, turn = _h0_line(t, mine)
    st, g = t.get("status") or "", t["group"]
    own = (steps or {}).get(g) or {}
    stage = ((t.get("lock_stage") if st == "running" else None) or t.get("stage") or "none").split(":", 1)[0]
    word = (t.get("pr_end") or {}).get("state") or (
        "in review" if g == "pr-open" else "closed" if t.get("issue_closed")
        else "test it" if g == "test" else "ready to send" if g == "send" else "make PR" if g == "pr-ready" else "merge" if g == "merge-ready"
        else "planned" if g == "queued" and stage == "none"
        else "queued" if note == "queued" else "in progress")
    if own and not t.get("pr_end") and not t.get("issue_closed"):
        if g in ("replies", "your-ok"):
            note = own.get("word") or note
        else:
            word = own.get("word") or word
        turn = own.get("turn") or turn
        if own.get("cmd") is not None:
            cmd = own["cmd"].format(id=t["id"]) if own["cmd"] else None
    row = _row(f"task:{name}:{t['id']}", "idle" if word == "planned" else dot, word,
               t.get("summary") or t.get("title") or t["id"], sub, t.get("pr_url") if g == "pr-open" else _task_link(t),
               _task_chips(t, mine), cmd=cmd, turn=turn, word_note="" if word == "queued" else note)
    state = f"In {_stage(stage).split(' (')[0]}" if (st.startswith("blocked") or st == "running") and stage != "none" \
        else _done(t.get("stage"))
    # for a program that offers the answer or a retry itself (h0-desk): the open questions with
    # their options, and why the last stage failed
    row.update(questions=t.get("question_list") or [], failed=t.get("failed"))
    row.update(ref=_task_ref(t), state=state, stage_now=t.get("stage") or "none", pr_num=t.get("pr"), group=g,
               task=t["id"], moving=(g in ("running", "queued") and not t.get("stopped")) or (g == "blocked" and _being_fixed(t)),
               ref_url=t.get("issue_url") if t.get("issue") else (t.get("pr_url") or (t.get("source") or {}).get("url")))
    return row


def _names(who):
    """"A and B", or "A and 2 more" from three names on."""
    return " and ".join(who) if len(who) < 3 else f"{who[0]} and {len(who) - 1} more"


def _pr_text(p, today):
    """The PR's line: where its review stands and since when, then CI, conflict, bot flags and new comments."""
    state, who, since = p.get("state") or "in review", _names(p.get("who") or []), p.get("since")
    if state == "draft":
        text = f"draft {_for(since, today)}"
    elif state == "changes":
        text = f"reviewed by {who} {_ago(since, today)}".rstrip() + ", not approved" \
            + (", you pushed since" if p.get("pushed") else "")
    elif state == "approved":
        text = f"approved by {who} {_ago(since, today)}"
    else:
        text = f"waiting for {who or 'a review'} {_for(since, today)}"
    bits = [text.rstrip()]
    if p["ci_failed"]:
        bits.append(f"CI failed: {', '.join(p['ci_failed'][:3])}")
    elif p["ci_running"]:
        bits.append("CI running")
    if p["mergeable"] == "CONFLICTING":
        bits.append("merge conflict")
    bots = sorted({a["who"] for a in p.get("asks") or [] if a["bot"]})
    if bots:
        bits.append(f"{' and '.join(bots)} flagged something")
    if p["new_comments"]:
        n = p["new_comments"]
        bits.append(f"{n} {'' if p['first_look'] else 'new '}comment{'' if n == 1 else 's'}")
    return ", ".join(bits)


def _asked(p):
    """Whether something on the PR still needs addressing: an ask newer than the user's last word."""
    return bool(p.get("asks"))


def pr_row(p, today, watched=()):
    """One of the user's PRs, by where it stands on GitHub: draft, in review (waits for the reviewer),
    changes (a person's review that is not an approval: the user's turn until they ask again),
    approved. Only a PR in review with green CI, no conflict and nothing to address waits on others
    (the user, 2026-12-14: not green, not theirs); a draft blocks no one, so it stays the user's
    (`draft` on the row: Ship, not Unblock, until it is ready for review). Red or running CI, a
    conflict or anything still to address (h0_today.asks_of: comments of others or a trusted bot's
    findings since the user's last word or push, whatever the review state) make any of them the
    user's turn; what is still to address carries the feedback command in an h0 project."""
    key, ref = f"pr:{p['repo']}#{p['number']}", f"PR #{p['number']}"
    if p.get("error"):
        return _row(key, "info", "unknown", p["title"], f"could not read: {p['error']}", p.get("url"), ref=ref)
    state = p.get("state") or "in review"
    broken = bool(p["ci_failed"]) or p["mergeable"] == "CONFLICTING"
    asked = _asked(p)
    waits = state == "in review" and not p["ci_running"]
    row = _row(key, "bad" if broken else PR_DOT[state], state, p["title"], _pr_text(p, today), p.get("url"), ref=ref,
               turn="them" if waits and not broken and not asked else "you", word_note=_round(p.get("round")),
               cmd=f"/h0-feedback {p['number']}" if asked and p["repo"] in watched else None)
    return dict(row, draft=True) if state == "draft" else row


def fold_pr(row, tasks, p):
    """The PR's row with the h0 tasks that name it (its own `pr`, never a shared issue) as lines of
    it. The word stays GitHub's, except that changes being answered (an h0 task works on them, or
    the user pushed since the review) read "in progress". An h0 line that asks something makes it
    the user's turn; reply drafts stop asking once the PR is no longer in changes on GitHub."""
    state = p.get("state") or "in review"
    after = {"approved": "approved", "draft": "a draft"}.get(state, "in review again")
    lines = [dict(r, dot="good", word_note="posted", turn=None, cmd=None,
                  sub=f"The PR is {after} on GitHub, so the reply drafts count as posted.")
             if r["group"] == "replies" and state != "changes" else r for r in tasks]
    asks = [r for r in lines if r["turn"] == "you" and r["dot"] in ("bad", "wait")]
    busy = [r for r in lines if r["group"] != "pr-open" and r["word_note"] != "posted"]
    word, dot, turn = row["word"], row["dot"], row["turn"]
    if (state == "changes" or _asked(p)) and not p.get("error") and (busy or p.get("pushed")):
        broken = bool(p["ci_failed"]) or p["mergeable"] == "CONFLICTING"
        running = any(r["turn"] == "h0" for r in busy) and not asks and not broken
        word, dot, turn = "in progress", "bad" if broken else "run" if running else "wait", "h0" if running else "you"
    if asks:
        dot, turn = min([dot, *(r["dot"] for r in asks)], key=URGENCY.index), "you"
    if not lines:
        return dict(row, word=word, dot=dot, turn=turn)
    lead = asks[0] if asks else next((r for r in lines if r.get("cmd")), None)
    parts = [{"src": "GitHub", "word": row["word"], "dot": row["dot"], "text": row["sub"]}]
    parts += [{"src": "h0", "word": r["word_note"] or "next", "dot": r["dot"], "text": r["sub"], "url": r.get("url"),
               "task": r["task"], "group": r["group"]} for r in lines]
    return dict(row, word=word, dot=dot, turn=turn, sub="", parts=parts,
                cmd=lead["cmd"] if lead and lead.get("cmd") else None if busy else row["cmd"],
                state=next((r["state"] for r in busy + lines if r.get("state")), row["state"]),
                chips=list(dict.fromkeys(tuple(c) for r in lines for c in r.get("chips") or []))[:6],
                folded=[r["key"] for r in lines])


def _work_order(r):
    """Sort key of a work row: the user's turn, h0's turn, planned, the rest; then by how urgent its dot is."""
    tier = 2 if r["word"] == "planned" else {"you": 0, "h0": 1}.get(r.get("turn"), 3)
    return tier, URGENCY.index(r["dot"])


def work_rows(g, today):
    """Everything the user works on, one row per item for its whole life: an h0 task until it has a
    PR of the user's, then that PR with the task as a line of it. What waits for the user comes
    first, then what h0 is running, what is planned, and last what waits for someone else."""
    prs = {f"{p['repo']}#{p['number']}": p for p in g.get("my_prs") or []}
    mine = {p["number"] for p in prs.values()}
    watched = {p.get("repo") for p in g["projects"]}
    by_pr, loose = {}, []
    for proj in g["projects"]:
        for t in proj.get("tasks") or []:
            pr = f"{proj.get('repo')}#{t.get('pr')}"
            (by_pr.setdefault(pr, []) if pr in prs and not prs[pr].get("error") else loose).append(
                task_row(proj["name"], t, mine, proj.get("steps")))
    rows = [fold_pr(pr_row(p, today, watched), by_pr.get(k, []), p) for k, p in prs.items()]
    return sorted(rows + loose, key=_work_order)


def review_row(r, today):
    """A review someone asked of the user, one row per PR. Asked again after a review of theirs it
    is to review again: the round under the word, what was pushed since."""
    rnd = r.get("round") or 1
    if rnd > 1:
        new = _n(r["new_commits"], "new commit") if r.get("new_commits") else "a force-push" if r.get("force_pushed") else ""
        sub = f"by {r['author']}, asked again {_ago(r.get('asked_at') or r['created'], today)}, " \
              + f"{new + ' since ' if new else ''}your review {_at(r.get('reviewed_at'), today)}".rstrip()
    else:
        sub = f"by {r['author']}, waiting {_for(r['created'], today)}"
    row = _row(f"review:{r['repo']}#{r['number']}", "wait", "to review", r["title"],
               sub + ("" if r["watched"] else f" · {r['repo']}, no h0 project"),
               r["url"], ref=f"PR #{r['number']}", state=_short_date(r["created"]), turn="you", word_note=_round(rnd),
               cmd=f"/h0-review {r['number']}" if r["watched"] else None)
    row.update(round=rnd, reviewed_at=r.get("reviewed_at"))
    return row


def review_part(row, g):
    """A review request with an h0 review of that PR: a GitHub line and an h0 line, its word where
    the review stands: queued (its review task waits for the queue), reviewing (h0's review runs, with
    the part), ready (h0's report is there:
    read it, post; green when it recommends approving, red when it asks for changes). A report older than the review the user already posted belongs to the round
    before and doesn't count."""
    m = re.match(REVIEW_KEY, row["key"])
    st = None
    for p in g.get("projects") or []:
        if m and p.get("repo") == m.group(1):
            st = (p.get("reviews") or {}).get(int(m.group(2))) or (p.get("reviews") or {}).get(m.group(2))
    posted = _local(row.get("reviewed_at"))
    if st and st["state"] not in ("running", "stopped") and posted and st.get("mtime") and st["mtime"] < posted.timestamp():
        st = None
    if not st:
        return row
    gh = {"src": "GitHub", "word": row["word"], "dot": "wait", "text": row["sub"]}
    cmd = None
    if st["state"] == "running":
        h0 = {"src": "h0", "word": "reviewing", "dot": "run",
              "text": f"Review running{': ' + st['part'] if st.get('part') else ''} (last change {st['at']})."}
        word, dot, turn = "reviewing", "run", "h0"
    elif st["state"] == "queued":
        h0 = {"src": "h0", "word": "queued", "dot": "idle",
              "text": "Review queued: it runs at the next queue run."}
        word, dot, turn = "queued", "idle", "h0"
    elif st["state"] == "stopped":
        h0 = {"src": "h0", "word": "stopped", "dot": "bad",
              "text": f"The review's session ended before its report (last change {st['at']}); run the review again."}
        word, dot, turn, cmd = "stopped", "bad", "you", f"/h0-review {m.group(2)}"
    else:
        dot = {"approve": "good", "changes": "bad"}.get(st.get("lean"), "wait")
        h0 = {"src": "h0", "word": "ready", "dot": dot, "url": "file://" + st["report"],
              "text": f"Review done {st['at']}" + (f": {st['verdict']}" if st.get("verdict") else "")
                      + ". Read the report, post the comments."}
        word, turn = "ready", "you"
    return dict(row, word=word, dot=dot, turn=turn, sub="", cmd=cmd, parts=[gh, h0], review_dir=st["dir"])


def _left(r, now, **kw):
    """A row that left, with what happened; one completed by an earlier run keeps its time."""
    was_done = r.get("status") == "completed"
    return dict(r, turn=None, cmd=None, back=None, completed_at=r.get("completed_at") if was_done else now, **kw)


def review_gone(r, posted, now):
    """A review request that left GitHub: done, with the verdict as its dot, when the user posted a
    review since the row's round began (`posted`: {"owner/repo#N": {"at", "state"}}); dropped when
    they didn't (withdrawn, merged, closed); without that list (GitHub not read) completed as
    before, and said done by a later run that has it."""
    m = re.match(REVIEW_KEY, r["key"])
    was_done = r.get("status") == "completed"
    if posted is None or not m:
        return r if was_done else _left(r, now, status="completed", completed_why=gone_why(r["key"]))
    last = posted.get(f"{m.group(1)}#{m.group(2)}") or {}
    if not last.get("at") or last["at"] <= (r.get("reviewed_at") or ""):
        return r if was_done else _left(r, now, status="dropped", completed_why="no longer waiting for your review")
    dot, said = VERDICT.get(last.get("state"), ("idle", "you commented"))
    when = _at(last["at"], now[:10])
    why = f"{said} {when}".rstrip()
    return _left(r, now, status="completed", word=PR_END.get(last.get("pr"), "published"), dot=dot, verdict=True, completed_why=why,
                 word_note=" · ".join(x for x in (_round(r.get("round")), when.split(" ", 1)[-1]) if x),
                 history=[*(r.get("history") or []), {"at": now, "text": f"published · {why}"}])


def review_merged(r, posted, now):
    """A published review whose PR has merged or closed since: the word turns merged or closed, its
    verdict dot stays."""
    m = re.match(REVIEW_KEY, r["key"])
    last = (posted or {}).get(f"{m.group(1)}#{m.group(2)}") if m else None
    word = PR_END.get((last or {}).get("pr"))
    if not word:
        return r
    return dict(r, word=word, history=[*(r.get("history") or []), {"at": now, "text": word}])


def pr_gone(r, closed, now):
    """One of the user's PRs that is no longer open: merged or closed, as GitHub says
    (`closed`: {"owner/repo#N": "merged" | "closed"}); completed as before when GitHub can't say."""
    m = re.match(r"pr:(.+#\d+)$", r["key"])
    how = (closed or {}).get(m.group(1)) if m else None
    if how == "merged":
        return _left(r, now, status="completed", word="merged", word_note="", dot="good", completed_why="merged")
    if how == "closed":
        return _left(r, now, status="dropped", word="closed", word_note="", dot="idle",
                     completed_why="closed without merging")
    return r if r.get("status") == "completed" else _left(r, now, status="completed", completed_why=gone_why(r["key"]))


def sections(g):
    """[(title, tone, rows, folded)] in the order the page shows them."""
    today = g["date"]
    plan = []
    for pr in g["projects"]:
        for n in pr["due_notes"]:
            late = n["due"] < today
            plan.append(_row(f"note:{pr['name']}:{n['id']}", "bad" if late else "wait", "overdue" if late else "today",
                             n["title"], f"Your reminder ({pr['name']}).", ref=_short_date(n["due"]),
                             word_sub=f"N-{n['id'][:4]}", turn="you"))
    out = [("Today's plan", "wait", plan, False)]
    if g.get("github", True):
        reviews = [review_part(review_row(r, today), g) for r in g["review_requests"]]
        out.append(("Reviews", "wait", sorted(reviews, key=lambda r: REVIEW_ORDER.index(r["word"])), False))
    out.append(("My work", "info", work_rows(g, today), False))
    for pr in g["projects"]:
        name = pr["name"]
        appr = pr.get("approval_list") or []
        if appr or pr.get("approvals"):
            rows = [_row(f"approval:{name}:{a['id']}", "wait", a.get("kind") or "proposal", a["title"],
                         (a.get("why") or "") + (f" Proposed by {a['also'] + 1} runs." if a.get("also") else ""),
                         check=True, turn="you") for a in appr]
            if not rows:
                rows = [_row(f"approvals:{name}", "wait", "approve", f"{pr['approvals']} approvals waiting", "",
                             cmd="/h0-hub", turn="you")]
            out.append((f"{name}: approvals (say OK or no in /h0-hub)", "wait", rows, False))
        rem = [_row(f"note:{name}:{n['id']}", "info", "coming", n["title"], "Your reminder.",
                    ref=_short_date(n["due"]), word_sub=f"N-{n['id'][:4]}") for n in pr.get("upcoming_notes") or []]
        rem += [_row(f"note:{name}:{n['id']}", "idle", "later", n["title"], "Your note, no date.",
                     word_sub=f"N-{n['id'][:4]}")
                for n in pr.get("reminders_undated") or pr.get("undated_list") or []]
        if rem:
            out.append((f"{name}: your reminders", "info", rem, False))
        leads = sorted(pr.get("lead_list") or [], key=_lead_order)
        fu = [_row(f"lead:{name}:{n['id']}", SEV_DOT.get((n.get("rating") or {}).get("damage"), "nit"),
                   (n.get("rating") or {}).get("damage") or "not rated", n["title"],
                   (n.get("rating") or {}).get("effect")
                   or ("" if (n.get("why") or "")[:40] == (n["title"] or "")[:40] else n.get("why") or ""),
                   chips=[(f"mentions #{r}", f"https://github.com/{pr['repo']}/issues/{r}" if pr.get("repo") else None)
                          for r in n.get("refs") or [] if r != n.get("found_in")],
                   ref=f"#{n['found_in']}" if n.get("found_in") else "", state="found in" if n.get("found_in") else "",
                   word_note=(n.get("rating") or {}).get("reach") or "", word_sub=f"L-{n['id'][:4]}")
              for n in leads]
        for r, n in zip(fu, leads, strict=False):
            if n.get("level") in ("stored", "unrated"):
                r["later"] = True
        unrated = sum(1 for n in leads if n.get("level") == "unrated")
        if unrated:
            fu.append(_row(f"lead-rate:{name}", "", "", f"{unrated} lead{'s' if unrated != 1 else ''} not rated yet",
                           "Rating shows which ones users can hit.", cmd="/h0-hub rate leads", check=False))
        if fu or pr.get("leads"):
            out.append((f"{name}: leads from runs: check, then ticket, task, bug or drop", "idle", fu, False))
        fx = [_row(f"h0fix:{name}:{n['id']}", "idle", "h0", n["title"], n.get("why") or "")
              for n in pr.get("h0_fix_list") or []]
        if fx:
            out.append((f"{name}: h0 fixes (for an h0 session)", "idle", fx, True))
        sec = pr.get("security") or {}
        dots = {"critical": "bad", "high": "bad", "medium": "wait", "low": "idle"}
        srows = [_row(f"sec:{name}:{g['package']}:{g['fix']}", dots.get(g["worst"], "idle"), g["worst"],
                      f"{g['package']} → {g['fix'] or 'no fix yet'}",
                      f"Fixes {_n(len(g['alerts']), 'alert')} ("
                      + ", ".join(f"{n} {v}" for v, n in g["counts"].items()) + ")"
                      + (f", {g['new']} new this week" if g["new"] else "") + f" · {g['manifest']}. "
                      + g["alerts"][0]["summary"], g["url"])
                 for g in sec.get("upgrades") or []]
        if srows:
            out.append((f"{name}: security ({sec['total']} dependency alerts, {sec['new']} new this week)", "idle",
                        srows, True))
        if pr.get("retro"):
            out.append((f"{name}: retro", "wait", [
                _row(f"retro:{name}", "wait", "retro", f"Retro due: {pr['retro']}",
                     "The next runs learn from them: lessons and fixes to approve. One short session.", cmd="/h0-retro",
                     turn="you")],
                False))
        clean = [_row(f"cleanup:{name}:{c['name']}", "good", "clean", c.get("title") or c["name"],
                      ("Dropped, nothing built" if c.get("kind") == "folder" else "Done") + f": {c['why']}."
                      + (f" Holds {c['holds']}." if c.get("holds") else ""), c.get("url"),
                      ref=f"PR #{c['pr']}" if c.get("pr") else "", cmd=c["how"])
                 for c in pr.get("cleanup") or []]
        if clean:
            out.append((f"{name}: cleanup (finished work still on disk)", "good", clean, False))
        assigned = [_row(f"assigned:{name}:{i['number']}", "idle", "assigned", i["title"],
                         f"Assigned to you, no h0 task; updated {_days(i['updated'], today)} ago.".replace(
                             "today ago", "today"), i["url"], ref=f"#{i['number']}", state=_short_date(i["updated"]))
                    for i in pr.get("assigned") or []]
        if assigned:
            out.append((f"{name}: issues assigned to you without an h0 task", "idle", assigned, True))
    return out


def _lead_order(n):
    """High leads first, then the less urgent (stored), then the unrated; worse damage, wider reach,
    more often first within each."""
    r = n.get("rating") or {}
    tier = {"stored": 1, "unrated": 2}.get(n.get("level"), 0)
    return (tier, *(v.index(r[k]) if r.get(k) in v else len(v) for k, v in SEV_ORDER.items()))


def category(title):
    """Which filter a section belongs to, from its title."""
    t = title.lower()
    if t.startswith("today"):
        return "today"
    if t.startswith("reviews"):
        return "reviews"
    if "leads" in t:
        return "leads"
    if any(w in t for w in ("security", "cleanup", "assigned to you", "retro")):
        return "house"
    if "reminders" in t:
        return "planned"
    return "mine"


def gone_why(key):
    """Why a row that left the page is gone, by the kind in its key."""
    return GONE.get(key.split(":", 1)[0], "no longer open")


def _github(g):
    """What a full run read from GitHub, kept in the day file for the runs without GitHub."""
    return {**{k: g.get(k) for k in CACHED},
            "projects": {p["name"]: {**{k: p.get(k) for k in PROJECT_CACHED},
                                     "task_ends": {t["id"]: {k: t[k] for k in TASK_ENDS if t.get(k)}
                                                   for t in p.get("tasks") or [] if any(t.get(k) for k in TASK_ENDS)}}
                         for p in g.get("projects") or []}}


def _with_github(g, cache):
    """A run without GitHub, completed with what the last full run read there (its tasks linked to
    those PRs again), so it draws the same rows a full run would."""
    import h0_today
    g = dict(g, **{k: cache.get(k) for k in CACHED})
    g["projects"] = [dict(p, **(cache.get("projects") or {}).get(p["name"], {})) for p in g.get("projects") or []]
    for p in g["projects"]:
        p["cleanup"] = h0_today.recheck_cleanup(p.get("cleanup"))
        ends = p.pop("task_ends", None) or {}
        p["tasks"] = [dict(t, **ends.get(t.get("id"), {})) for t in p.get("tasks") or []]
    h0_today.link_open_prs(g)
    return g


def _hm(iso):
    """The HH:MM in a time string; "" without one."""
    m = re.search(r"\d{2}:\d{2}", iso or "")
    return m.group(0) if m else ""


def _cap(text):
    return text[:1].upper() + text[1:] if text else text


def _queue_line(r):
    """A queue row's status line: its running stage, what is next, why it is blocked, or why it waits."""
    state, why = r.get("state"), r.get("why") or ""
    if state == "running":
        since = _hm(r.get("since"))
        return _cap(" ".join(x for x in (_stage(r.get("stage")), f"since {since}" if since else "") if x))
    if state == "next":
        line = f"Next: {_stage(r.get('next'))}" if r.get("next") else "Next"
        extra = {"answer": "continues with your answer", "retry": "tries again"}.get(r.get("again"))
        return f"{line} · {extra}" if extra else line
    if state == "blocked":
        return "Blocked: " + BLOCKED.get(why, why.replace("blocked:", ""))
    if why.startswith("slot:"):
        return "Waits for a free slot"
    if why.startswith("memory:"):
        return "Waits for memory: " + why.split(":", 1)[1].strip()
    if why.startswith("clock:"):
        return "Doesn't fit before the run ends"
    if why.startswith("budget:"):
        return "Over the run's budget"
    if why.startswith("areas overlap running "):
        return f"Waits for {why.split('running ', 1)[1]} (same files)"
    if why == "not in --only":
        return "Not in this run"
    return _cap(why)


def _queue_run(run, idle=None):
    """A project's run as the queue column shows it: running with its slots, or idle, paused, stopped or
    crashed and why."""
    if not run:
        idle = idle or {}
        broken = idle.get("kind") == "crashed"
        word = {"paused": "paused", "crashed": "crashed", "stopped": "stopped"}.get(idle.get("kind"), "idle")
        return {"going": False, "word": word, "at_once": "", "broken": broken,
                "why": idle.get("text") or "", "start": idle.get("start") or ""}
    lim = run.get("limits") or {}
    rv, wk = lim.get("review", 1), lim.get("work", 1)
    return {"going": True, "word": "running",
            "at_once": f"{rv} review{'s' if rv != 1 else ''} · {wk} work at once"}


def queue_doc(g):
    """The queue column: per project with a queue, the going run and the reviews and work still to run.
    Current state only: each run of the page replaces it."""
    out = []
    for p in g.get("projects") or []:
        q = p.get("queue")
        if not q:
            continue
        groups = []
        for key, title in (("review", "Reviews"), ("work", "Work")):
            rows = [{"n": i, "id": r.get("id"), "ref": r.get("ref") or r.get("id"), "title": r.get("title") or "",
                     "state": r.get("state"), "tone": QUEUE_DOT.get(r.get("state"), "idle"), "line": _queue_line(r)}
                    for i, r in enumerate(q.get(key) or [], 1)]
            groups.append({"title": title, "rows": rows})
        out.append({"project": p.get("name"), "run": _queue_run(q.get("run"), q.get("idle")), "groups": groups})
    return out


def day_doc(g, prev=None, now=None):
    """The day file: the sections and rows of `g`, merged into `prev` (the same day's file so far).
    With `g["local"]` (no GitHub was asked) the GitHub part comes from `prev`."""
    local = bool(g.get("local"))
    now = now or datetime.datetime.now().isoformat(timespec="minutes")
    prev = prev if prev and prev.get("date") == g["date"] else {}
    if local:
        g = _with_github(g, prev.get("github") or {})
    else:
        g = dict(g, **{k: (prev.get("github") or {}).get(k) or [] for k in g.get("unread") or ()})
    old_rows, old_secs = prev.get("rows") or {}, prev.get("sections") or []
    closed = {k: v for p in g.get("projects") or [] for k, v in (p.get("closed") or {}).items()}
    rows, secs = {}, []
    for title, tone, srows, folded in sections(g):
        for r in srows:
            was = old_rows.get(r["key"]) or {}
            row = rows[r["key"]] = dict(r, status="open", first_seen=was.get("first_seen") or now)
            if r.get("turn") == "you" and (was.get("back") or was.get("turn") == "them"
                                           or was.get("status") in ("completed", "dropped")):
                row["back"] = was.get("back") or now
            _history(row, was, now)
            if "stage_now" in r:
                _moved(row, was)
        secs.append({"id": section_id(title), "title": title, "tone": tone, "folded": folded,
                     "category": category(title), "keys": [r["key"] for r in srows]})
    folded = {k for r in rows.values() for k in r.get("folded") or ()}
    waiting = {f"lead:{p.get('name')}:{n['id']}" for p in g.get("projects") or [] for n in p.get("lead_list") or []}
    for key, r in old_rows.items():
        if key in rows or key in folded:
            continue
        if key in waiting or key.startswith(("lead-rest:", "lead-rate:", "lead-all:")):
            continue
        if key.startswith("review:") and r.get("word") == "done":
            r = dict(r, word="published")
        if key.startswith("review:") and r.get("word") == "published":
            rows[key] = review_merged(r, g.get("my_reviews"), now)
            continue
        settled = r.get("status") == "dropped" or r.get("word") in ("done", "published", "merged", "closed")
        if key.startswith("review:") and not settled:
            rows[key] = review_gone(r, g.get("my_reviews"), now)
            continue
        if key.startswith("pr:") and not settled:
            rows[key] = pr_gone(r, g.get("my_closed"), now)
            continue
        info = closed.get(key)
        if info:
            rows[key] = dict(r, status="completed" if info["how"] == "done" else "dropped",
                             completed_at=r.get("completed_at") or now,
                             completed_why=info["why"] or ("done" if info["how"] == "done" else "dropped"),
                             **({"word": info["word"], "word_note": "", "dot": "good" if info["how"] == "done" else "idle",
                                 "sub": (lambda w: w[:1].upper() + w[1:])(info["why"] or info["word"]) + ".", "cmd": None}
                                if info.get("word") else {}))
            continue
        rows[key] = dict(r, status=r.get("status") if r.get("status") in ("completed", "dropped") else "completed",
                         completed_at=r.get("completed_at") or now,
                         completed_why=r.get("completed_why") or gone_why(key))
    cur_ids = [x["id"] for x in secs]
    by_id = {s["id"]: s for s in secs}
    for old in old_secs:
        done = [k for k in old["keys"] if rows.get(k, {}).get("status") in ("completed", "dropped")]
        if not done:
            continue
        sid = section_id(old["title"])
        sec = by_id.get(sid)
        if sec is None:
            title = next((o["title"] for o in old_secs if section_id(o["title"]) == sid
                          and any(rows.get(k, {}).get("status") == "open" for k in o["keys"])), old["title"])
            sec = {k: old[k] for k in ("tone", "folded", "category")} | {"title": title, "id": sid, "keys": []}
            secs.append(sec)
            by_id[sid] = sec
        elif sid not in cur_ids and any(rows.get(k, {}).get("status") == "open" for k in old["keys"]):
            sec["title"] = old["title"]
        current = list(sec["keys"])
        if sid in SORTED:
            sec["keys"] = current + [k for k in done if k not in current]
        else:
            order = [k for k in old["keys"] if k in current or k in done]
            sec["keys"] = order + [k for k in current if k not in order]
    order = merge_order(list(dict.fromkeys(section_id(o["title"]) for o in old_secs)), cur_ids)
    secs.sort(key=lambda x: order.index(x["id"]) if x["id"] in order else len(order))
    return {"schema": 1, "date": g["date"], "scope": g.get("scope"), "updated": now,
            "github_updated": prev.get("github_updated") if local else now,
            "priorities": g.get("priorities") or "",
            "problems": (prev.get("problems") or []) if local else (g.get("problems") or []), "sections": secs,
            "rows": rows, "github": prev.get("github") if local else _github(g), "queue": queue_doc(g)}


def _moved(row, was):
    """A task h0 is moving (running, or next in line): it shows how far it moved today (`progress`),
    and its box is the user's "done with it for today", which a further stage doesn't re-open (only
    a new ask does: its row then reads something else)."""
    row["stage_seen"] = was.get("stage_seen") or row["stage_now"]
    if not row.get("moving"):
        return
    row["sig"] = "in-progress"
    if row["stage_now"] != row["stage_seen"]:
        short = lambda st: re.sub(r" \([^)]*\)", "", _stage(st))  # noqa: E731
        row["progress"] = f"moved today: {short(row['stage_seen'])} → {short(row['stage_now'])}"


def _said(r):
    """The row's word with its note, as the user reads them."""
    return " ".join(x for x in (r.get("word"), r.get("word_note")) if x)


def _sig(r):
    """What the row asks of the user: its word, what is under it (the round, what h0 asks) and each
    source's word, not counts or wording, so a tick re-opens only for a new ask."""
    return "|".join([_said(r)] + [f"{p['src']}:{p['word']}" for p in r.get("parts") or ()])


def _history(row, was, now):
    """Status changes of a row through the day, one dated line each (`history`); `sig` lets the page
    re-open a tick once the row asks something new."""
    row["sig"] = row["seen"] = _sig(row)
    hist = list(was.get("history") or [])
    if was.get("seen", was.get("sig")) and was.get("seen", was.get("sig")) != row["seen"]:
        before = {p["src"] + p.get("task", ""): (p["word"], p["text"]) for p in was.get("parts") or ()}
        lines = [f"{p['src']}: {p['word']} · {p['text']}" for p in row.get("parts") or ()
                 if before.get(p["src"] + p.get("task", "")) != (p["word"], p["text"])]
        hist += [{"at": now, "text": t} for t in lines or [f"{_said(row)} · {row.get('sub') or ''}".rstrip(" ·")]]
    row["history"] = hist


def section_id(title):
    """A section's identity through the day: its title without the parenthesised counts or hint,
    so "security (18 alerts)" and "security (8 alerts)" stay one section."""
    return re.sub(r"\s*\(.*\)\s*$", "", title)


def merge_order(before, now):
    """One order holding both title lists, each keeping its own order (a title only in `before`
    stays where it was among the others)."""
    out, i = [], 0
    for t in before:
        if t in now:
            while i < len(now) and now[i] != t:
                if now[i] not in out and now[i] not in before:
                    out.append(now[i])
                i += 1
        if t not in out:
            out.append(t)
    out += [t for t in now if t not in out]
    return out


def folder_for(g, ctx=None):
    """Where the day page goes: the project's today/ for a one-project run, else the shared pages folder."""
    if ctx and g.get("scope") != "all":
        return os.path.join(ctx, "today")
    return PAGES


def write(g, folder=None, now=None):
    """Merge `g` into the day's file and write the page; returns the page's path."""
    folder = folder or PAGES
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, ".lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return _write(g, folder, now)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _write(g, folder, now):
    """Merges the run into the day's JSON and its .js copy, then rewrites the index; the page's path.
    A run without GitHub writes nothing until a full run has written the day."""
    path = os.path.join(folder, f"{g['date']}.json")
    try:
        with open(path, encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, ValueError):
        prev = None
    if g.get("local") and not (prev and prev.get("github")):
        return os.path.join(folder, "index.html")
    doc = day_doc(g, prev, now)
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    h0_roadmap_map.write_file(path, text + "\n")
    h0_roadmap_map.write_file(os.path.join(folder, f"{g['date']}.js"), f"H0_DAY({text});\n")
    return write_index(folder)


def links(config=None):
    """The page's sidebar links: the user's `links` in <h0>/_h0_context/machine/today.yaml, a list of
    {title, url}; anything else is left out."""
    import h0_today
    raw = h0_today.load_config(config or h0_today.CONFIG).get("links") or []
    return [{"title": str(x["title"]), "url": str(x["url"])} for x in raw if isinstance(x, dict)
                  and x.get("title") and re.match(r"(https?|file)://", str(x.get("url") or ""))]


def write_index(folder, config=None):
    """The page and its list of days, week logs and links (`days.js`); returns the page's path."""
    names = os.listdir(folder)
    days = sorted((n[:-5] for n in names if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", n)), reverse=True)
    weeks = sorted((n[5:-5] for n in names if re.fullmatch(r"week-\d{4}-\d{2}-\d{2}\.html", n)), reverse=True)
    h0_roadmap_map.write_file(os.path.join(folder, "days.js"),
                              f"H0_DAYS({json.dumps(days)}, {json.dumps(weeks)}, {json.dumps(links(config))});\n")
    page = os.path.join(folder, "index.html")
    h0_roadmap_map.write_file(page, APP.replace("{{CSS}}", h0_page.css(CSS)).replace("{{ICON}}", json.dumps(COPY_ICON))
                              .replace("{{CATS}}", json.dumps(CATEGORIES)))
    return page


