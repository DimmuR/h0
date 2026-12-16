"""h0-inspect's run helpers: the report page, its checks, the share archive, and usage limits.

    python3 -I h0-inspect.py render <report-data.json> [-o <page.html>]
    python3 -I h0-inspect.py check <report-data.json>
    python3 -I h0-inspect.py share <report-data.json> [--page <page.html>] [-o <archive.zip>]
    python3 -I h0-inspect.py gate <run dir> <stage> [--reading <usage.json>]
    python3 -I h0-inspect.py agent <run dir> <stage> <agent> <tokens> [<minutes>]
    python3 -I h0-inspect.py notes <run dir>

render: one self-contained page (inline CSS, JS and screenshots, no external requests) from the
report data; writes the page, then lists what `check` finds and exits 1 when it finds anything.
check: what the page must not show (run codes, model and checker words, local paths, secret-like
text, cards without a title or Means line, broken {{ref:<slug>}} links).
share: a zip with the page, every test at its repository path and a README mapping tests to
items; refuses when the page, a test or the README holds a local path or a secret.
gate: reads usage (h0-usage.py --log, or --reading) before <stage>, appends it to
<run>/usage.jsonl and compares it with <run>/limits.json ({"weekly": 85, "models": {"Fable": 60}}).
Exit 0 go, 4 a limit is reached (start nothing new), 3 usage unknown (no reading, or no reading
for a model that has a limit).
agent: appends one agent's token count (from its completion notice) to <run>/agents.tsv.
notes: the usage table for notes.md: per stage the weekly and per-model % at its start, what it
used up to the next reading, and its agents' tokens.

Report data (JSON):
  meta: title, feature (the name in "Worse with <feature>"), branch, commit, checked (date),
    page_title?, intro? (text, `code` allowed), ref_url? ("https://github.com/<owner>/<repo>/issues/{n}": #1234 links),
    storage_key?, test_command? (README of the share), share_name?, forbidden? [regex, ...]
    (run codes the page must not show: area ids, row ids), local? [regex, ...] (stack or worktree
    names), actors? {code: [label, short]}, hards? {code: [label, short]},
    hosted? (the hosted service's name, impact legend), counts_note? (one sentence under the counts)
  severities: ["critical", "major", "minor", "nit"] (those present are shown)
  items, by_design: [{slug, short, title, severity, reach {actor_code, hard_code, path},
    who, where [..], expected, fix?, facts [..], tracked [{ref, url, text}], pre (older), worse?,
    reason? (by design), decision? (a question slug),
    proof {what, tests [{title, means, name, place, content | src, red | red_src}],
           logs [{title, means, excerpt | src}], shots [{title, means?, src}]},
    impact? {saas {applies, lose, count {kind, what?, query?, things?, unit? (of things, when no workspaces), workspaces?, users?, note?, as_of?}},
             self {applies, lose}}}]
    (impact: what is lost if the item is not fixed, per deployment. applies: yes | some | no | unknown.
     count.kind: happened (detected in our data) | exposed (could hit) | victims (attacker hurts everyone:
     `what` names them) | none (not countable). A count with a query but no as_of shows as pending.
     When any item has impact, the list gets SaaS and Self-hosted columns after the number.)
  decisions: [{slug, question, options [..], rec, items [slug], facts [..], logs [{label, excerpt}]}]
  leads: [{what, settle}]
Item and question numbers are assigned here (data order; items sorted by severity on the page).
Paths in src fields are relative to the data file's folder and must stay inside --root (default:
that folder); slugs are [A-Za-z0-9_-]+; a test's place/name is a relative repository path without
'..'. Anything else is refused: agents write this data. Text may use `code`, #1234 and
{{ref:<slug>}} (an item or question of the same page).
"""

import argparse
import base64
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import h0_page

HERE = Path(__file__).resolve().parent

SEV_LABEL = {"critical": "Critical", "major": "Major", "minor": "Minor", "nit": "Nit"}
SEV_RANK = {"critical": 0, "major": 1, "minor": 2, "nit": 3}
SEV_HELP = {"critical": "Data leaves or is lost with default settings", "major": "People hit it, or it breaks a promise of the feature",
            "minor": "Narrow or cosmetic", "nit": "Cleanup"}
ACTORS = {"outside": ["Anyone outside", "Outsider"], "member": ["Any member", "Member"], "builder": ["Builder or editor", "Builder"],
          "wsadmin": ["Admin", "Admin"], "operator": ["Instance admin / operator", "Operator"],
          "none": ["Not user-reachable", "No user path"], "unclear": ["unclear", "Unclear"]}
ACTOR_CLS = {"outside": "a-out", "member": "a-mem", "builder": "a-bld", "wsadmin": "a-adm", "operator": "a-ops", "none": "a-none", "unclear": "a-none"}
APPLIES = {"yes": "Affected", "some": "Some setups", "no": "Not affected", "unknown": "Unknown"}
APPLIES_HELP = {"yes": "Affected", "some": "Only some setups are affected", "no": "Not affected", "unknown": "Not known whether affected"}
COUNT_KINDS = {"happened": "Already happened", "exposed": "Exposed", "victims": "Victims", "none": "Not countable"}
HARDS = {"normal": ["Happens in normal use", "Normal use"], "easy": ["Easy", "Easy"], "knowhow": ["Needs know-how", "Know-how"],
         "unusual": ["Unusual setup", "Rare setup"], "unclear": ["unclear", "Unclear"]}

FORBIDDEN = re.compile(r"\b(?:Opus|Fable|Sonnet|Haiku|checker|validator|validated by|found independently|raised blind|wave \d)\b", re.IGNORECASE)
LOCAL = re.compile(r"/home/[\w.-]+|/Users/[\w.-]+|_h0_context|\bworktrees/")
SECRET = re.compile(r"AIza[0-9A-Za-z_-]{20,}|\bsk-[A-Za-z0-9]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|Bearer [A-Za-z0-9._-]{32,}")
DATA_URI = re.compile(r"\bdata:[\w.+-]+/[^\"')\s]+")
REF = re.compile(r"\{\{ref:([\w-]+)\}\}")
SLUG = re.compile(r"[A-Za-z0-9_-]+")
KEY = re.compile(r"[A-Za-z0-9:_-]+")
URL = re.compile(r"https?://[^\s\"'<>]+")
RAW_KEYS = ("content", "red", "excerpt")
SKIP_KEYS = ("src", "red_src", "src_ids", "src_id", "src_command", "select", "red_select")
CSS = """
:root{--crit:var(--bad);--major:var(--wait);--minor:var(--run);--nit:var(--idle);--orange:color-mix(in srgb,var(--bad) 50%,var(--wait))}
html{scroll-padding-top:20px}
body{line-height:1.55}
main{max-width:1180px;margin:0 auto;padding:24px 24px 120px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:21px;margin:40px 0 8px}h2 .n{color:var(--muted);font-weight:400;font-size:.8em}
a{color:var(--accent)}.meta{color:var(--muted)}.small{font-size:13.5px}
code{font:12.5px/1.45 var(--mono);background:var(--chip);padding:1px 4px;border-radius:4px;overflow-wrap:anywhere}
pre{margin:6px 0;background:var(--chip);border:1px solid var(--line);border-radius:6px;padding:8px 10px;overflow:auto;max-height:520px}
pre code{background:none;padding:0;white-space:pre;font-size:12px;overflow-wrap:normal}
pre.red{background:color-mix(in srgb,var(--bad) 9%,var(--panel))}
.tiles{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0 8px}
.tile{font:inherit;text-align:left;cursor:pointer;color:var(--fg);text-decoration:none;border:1px solid var(--line);border-top:4px solid var(--nit);border-radius:8px;padding:8px 14px;min-width:110px;background:var(--panel)}
.tile b{display:block;font-size:24px;line-height:1.2}.tile span{color:var(--muted);font-size:13px}
.tile:hover{border-color:var(--muted)}
.tile.sev-critical{border-top-color:var(--crit)}.tile.sev-major{border-top-color:var(--major)}.tile.sev-minor{border-top-color:var(--minor)}.tile.other{border-top-color:var(--line)}
.tile[aria-pressed="true"]{background:var(--fg);border-color:var(--fg)}.tile[aria-pressed="true"] b,.tile[aria-pressed="true"] span{color:var(--bg)}
.legend{font-size:12.5px;color:var(--muted);line-height:2.1;margin:4px 0 0}.legend .tag{margin-right:3px}
.tag{display:inline-block;font-size:12px;line-height:1.55;padding:0 7px;border:0;border-radius:999px;white-space:nowrap;text-decoration:none;font-weight:500}
.a-out{--t:var(--bad)}.a-mem{--t:var(--orange)}.a-bld{--t:var(--wait)}.a-adm{--t:var(--run)}.a-ops{--t:var(--idle)}
.c-hit{--t:var(--bad)}.c-exp{--t:var(--orange)}.c-all{--t:var(--info)}
.a-out,.a-mem,.a-bld,.a-adm,.a-ops,.c-hit,.c-exp,.c-all,.card-h .kind{background:color-mix(in srgb,var(--t) 16%,var(--panel));color:color-mix(in srgb,var(--t) 72%,var(--fg))}
.a-none{background:var(--chip);color:var(--muted)}
.tag.hard{border:1px solid var(--line);color:var(--muted);font-weight:400}
.tag.known{border:1px solid var(--accent);color:var(--accent)}
.tag.older{border:1px dashed var(--muted);color:var(--muted);font-weight:400}
.tag.worse{border:1px solid var(--major);color:color-mix(in srgb,var(--major) 72%,var(--fg));font-weight:500}
.row.worse p{border-left:3px solid var(--major);padding:2px 10px}
.tag.byd{background:var(--chip);color:var(--muted);font-weight:400}
ol.list{list-style:none;padding:0;margin:14px 0 0;border-top:1px solid var(--line)}
li.it{display:flex;gap:8px;align-items:flex-start;border-bottom:1px solid var(--line)}
li.it>details{flex:1;min-width:0}
li.it .tick{width:16px;height:16px;margin:11px 0 0 6px;flex:none;cursor:pointer}
li.it summary{list-style:none;display:flex;gap:10px;align-items:baseline;padding:8px 8px 8px 2px}
li.it summary::-webkit-details-marker{display:none}
li.it summary:hover{background:var(--chip)}
li.it details[open]>summary{background:var(--chip)}
li.it .num{color:var(--muted);font-variant-numeric:tabular-nums;min-width:1.9em;text-align:right;font-weight:600;flex:none}
li.it .dot{align-self:center}
li.sev-critical .dot{background:var(--crit)}li.sev-major .dot{background:var(--major)}li.sev-minor .dot{background:var(--minor)}
li.it .t{flex:1;min-width:0}
li.it .imp,.colhead .imp{flex:none;width:108px}.howto{font-size:12.5px;color:var(--muted);line-height:2;margin:10px 0 0;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel)}.howto p{margin:0}.howto b{color:var(--fg)}
.cnt{display:inline-block;font-size:12px;line-height:1.55;padding:0 7px;border-radius:4px;white-space:nowrap;font-weight:600;font-variant-numeric:tabular-nums;border:1px solid transparent}
.c-zero,.c-none,.c-no,.ap-no{color:var(--muted);font-weight:400}.c-none{border-color:var(--line)}.c-unk{color:var(--muted);font-weight:400;border:1px dashed var(--line)}.c-pend{color:var(--muted);font-weight:400;border:1px dashed var(--line)}
.ap-yes{border-color:var(--muted);color:var(--fg)}.ap-some{border:1px dashed var(--muted);color:var(--fg);font-weight:400}.ap-unknown{color:var(--muted);border:1px dashed var(--line)}
.colhead{display:flex;gap:10px;align-items:baseline;margin:14px 0 0;padding:0 8px 4px 0;font-size:12.5px;color:var(--muted);font-weight:600}
.colhead .tickpad{width:20px;flex:none}.colhead .num{min-width:1.9em;text-align:right;flex:none}.colhead .t{padding-left:20px}
.colhead+ol.list{margin-top:0}
.row.impact .side{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.row.impact .side+.side,.row.impact .cnt-line+.side{margin-top:6px}
.row.impact .who{font-weight:600;min-width:6.5em}.row.impact .side p{flex:1;min-width:14em}
.row.impact .cnt-line{margin:2px 0 0 calc(6.5em + 8px);font-size:13.5px;color:var(--muted)}.row.impact .cnt-line b{color:var(--fg)}
li.it .tags{display:flex;gap:5px;flex:none;flex-wrap:wrap;justify-content:flex-end;max-width:46%}
li.it.done .t{text-decoration:line-through;color:var(--muted)}li.it.done .tags{opacity:.5}
li.q summary{padding-left:8px}li.q .num{min-width:2.4em}
.body{padding:4px 12px 14px 44px;overflow-wrap:anywhere}
.full{font-weight:600;margin:4px 0 8px}
.row{display:grid;grid-template-columns:150px minmax(0,1fr);gap:12px;padding:5px 0;border-top:1px dashed var(--line)}
.row .lab{color:var(--muted);font-size:13px;padding-top:2px}
.row p{margin:0}.row ul{margin:0;padding-left:18px}.row li{margin:2px 0}
.row ul.where{list-style:none;padding:0}.row ul.where li{font:12.5px/1.5 var(--mono)}
.row ul.where code{background:none;padding:0}
.row.expected p{background:color-mix(in srgb,var(--good) 10%,var(--panel));border-left:3px solid var(--good);padding:4px 10px;border-radius:4px}
.row.proof .what{margin:0 0 4px}
.cards{margin-top:2px}
.card{border-top:1px solid var(--line);padding:9px 0 8px}
.card:first-child{border-top:none;padding-top:4px}
.card-h{display:flex;gap:10px;align-items:baseline}
.card-h .kind{flex:none;width:84px;text-align:center;font-size:11.5px;font-weight:600;letter-spacing:.02em;border-radius:4px;padding:1px 0;--t:var(--idle)}
.k-test .kind{--t:var(--good)}
.k-shot .kind{--t:var(--run)}
.card-h .ct{font-weight:600;min-width:0}
.card .means,.card details.sub,.card a.shot{margin:4px 0 0 94px}
.card .means span{color:var(--muted);font-size:13px;margin-right:4px}
.card details.sub>summary{font-size:13.5px;color:var(--muted);padding:1px 0}
.card details.sub>summary:hover{color:var(--fg)}
.card a.shot{display:block;margin-top:6px}
.card a.shot img{max-width:min(720px,100%);max-height:460px;border:1px solid var(--line);border-radius:6px;display:block;background:#fff}
details.proof-part{border-top:1px solid var(--line);padding:4px 0}
details.proof-part>summary{font-size:14px;padding:2px 0}
ul.opts{margin:4px 0;padding-left:20px}.rec{margin:6px 0}
.tw{overflow-x:auto}table.leads{width:100%}table.leads th,table.leads td{padding:6px 8px;font-size:14px}
table.leads th{font-size:13px}td.nw{white-space:nowrap;color:var(--muted)}
.hidden{display:none!important}
@media (max-width:760px){main{padding:16px 16px 80px}.card .means,.card details.sub,.card a.shot{margin-left:0}.card-h{flex-wrap:wrap}li.it summary{flex-wrap:wrap}li.it .tags{max-width:100%;justify-content:flex-start;padding-left:2.6em}li.it .imp,.colhead .imp{width:auto;min-width:52px}.colhead .t{display:none}li.it summary .t{flex:1 1 100%;padding-left:2.6em}.row.impact .cnt-line{margin-left:0}.body{padding-left:8px}.row{grid-template-columns:minmax(0,1fr);gap:2px}.tag{white-space:normal}table.leads td,table.leads th{word-break:break-word}}
"""
JS = r"""
(function(){
const K=__KEY__;
const get=k=>{try{return localStorage.getItem(K+k)}catch(e){return null}};
const set=(k,v)=>{try{if(v===null)localStorage.removeItem(K+k);else localStorage.setItem(K+k,v)}catch(e){}};
const rows=[...document.querySelectorAll('#items li.it')];
rows.forEach(li=>{const cb=li.querySelector('input.tick');if(!cb)return;const k=cb.dataset.k;
  if(get('done:'+k)==='1'){cb.checked=true;li.classList.add('done')}
  cb.addEventListener('change',()=>{set('done:'+k,cb.checked?'1':null);li.classList.toggle('done',cb.checked)})});
const tiles=[...document.querySelectorAll('button.tile')];
function apply(){const act=tiles.filter(t=>t.getAttribute('aria-pressed')==='true').map(t=>t.dataset.sev);let n=0;
  rows.forEach(li=>{const ok=!act.length||act.includes(li.dataset.sev);li.classList.toggle('hidden',!ok);if(ok)n++});
  document.getElementById('empty').classList.toggle('hidden',n>0)}
tiles.forEach(t=>t.addEventListener('click',()=>{t.setAttribute('aria-pressed',t.getAttribute('aria-pressed')==='true'?'false':'true');apply()}));
function reveal(){const id=decodeURIComponent(location.hash.slice(1));if(!id)return;const el=document.getElementById(id);if(!el)return;
  const li=el.closest('li.it');if(li&&li.classList.contains('hidden')){tiles.forEach(t=>t.setAttribute('aria-pressed','false'));apply()}
  if(el.tagName==='DETAILS')el.open=true;el.scrollIntoView()}
window.addEventListener('hashchange',reveal);apply();reveal();
})();
"""


def esc(s):
    return html.escape(s or "", quote=True)


def load(path, root=None):
    """The report data, checked: agents write it, so slugs, file paths and test places are untrusted."""
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("meta", {})
    for key in ("items", "by_design", "decisions", "leads"):
        data.setdefault(key, [])
    data.setdefault("severities", list(SEV_LABEL))
    for n, d in enumerate(data["decisions"], 1):
        d["n"] = n
        d.setdefault("slug", f"question-{n}")
    for n, i in enumerate(data["items"] + data["by_design"], 1):
        i["n"] = n
    check_slugs(data)
    resolve_files(data, path.parent.resolve(), Path(root).resolve() if root else path.parent.resolve())
    return data


def check_slugs(data):
    """Exits refused on a bad slug, severity, storage_key, share_name or test path anywhere in the data."""
    def need(value, what):
        """Exits refused when the value is not a slug."""
        if not isinstance(value, str) or not SLUG.fullmatch(value):
            raise SystemExit(f"refused: {what} {value!r} is not a slug ([A-Za-z0-9_-]+)")

    key = data["meta"].get("storage_key")
    if key is not None and not (isinstance(key, str) and KEY.fullmatch(key)):
        raise SystemExit(f"refused: storage_key {key!r} must match [A-Za-z0-9:_-]+")
    for item in data["items"] + data["by_design"]:
        need(item.get("slug"), "item slug")
        if item.get("severity") not in SEV_RANK:
            raise SystemExit(f"refused: severity {item.get('severity')!r} of {item['slug']} (one of {', '.join(SEV_RANK)})")
        if item.get("decision"):
            need(item["decision"], f"question of {item['slug']}")
        for t in (item.get("proof") or {}).get("tests") or []:
            test_path(t)
    for d in data["decisions"]:
        need(d["slug"], "question slug")
        for s in d.get("items") or []:
            need(s, f"item of {d['slug']}")
    if data["meta"].get("share_name"):
        need(data["meta"]["share_name"], "share_name")


def test_path(t):
    """<place>/<name> of a test in the repository: relative, without '..', as the share archive stores it."""
    place, name = str(t.get("place") or ""), str(t.get("name") or "")
    rel = place.rstrip("/") + "/" + name if place else name
    parts = rel.split("/")
    if not name or "/" in name or rel.startswith("/") or "\\" in rel or any(p in ("", ".", "..") for p in parts):
        raise SystemExit(f"refused: test path {rel!r} must be relative, inside the repository, without '..'")
    return rel


def inside(base, root, rel):
    """The resolved path of rel under base; exits refused when it lies outside root."""
    p = (base / rel).resolve()
    if not p.is_relative_to(root):
        raise SystemExit(f"refused: {rel} is outside {root} (pass the run folder as --root)")
    return p


def read_text(base, root, rel):
    """A file's text, read only when it lies inside root."""
    with inside(base, root, rel).open(encoding="utf-8", errors="replace") as f:
        return f.read()


def resolve_files(data, base, root):
    """Reads every test, red output and log excerpt from its src file into the data, and resolves screenshot
    paths; each file must lie inside root."""
    for item in data["items"] + data["by_design"]:
        proof = item.setdefault("proof", {})
        for t in proof.setdefault("tests", []):
            if "content" not in t and t.get("src"):
                t["content"] = read_text(base, root, t["src"])
            if "red" not in t and t.get("red_src"):
                t["red"] = read_text(base, root, t["red_src"])
        for lg in proof.setdefault("logs", []):
            if "excerpt" not in lg and lg.get("src"):
                lg["excerpt"] = read_text(base, root, lg["src"])
        for sh in proof.setdefault("shots", []):
            if sh.get("src"):
                sh["src"] = str(inside(base, root, sh["src"]))


def problems(data):
    """What the page must not show or lacks: local details, secrets, run codes and checker words, bad refs,
    duplicate slugs, cards without a title or Means line, incomplete impact. Empty when clean."""
    meta = data["meta"]
    extra = [re.compile(rx) for rx in meta.get("forbidden") or []]
    local = [LOCAL] + [re.compile(rx) for rx in meta.get("local") or []]
    slugs = {i["slug"] for i in data["items"] + data["by_design"]} | {d["slug"] for d in data["decisions"]}
    found = []

    def text(s, path, raw):
        """Records what one string must not hold; a raw string (test code, output) is checked for local details
        and secrets only."""
        for rx in local:
            for m in rx.finditer(s):
                found.append(f"local detail {m.group(0)!r} in {path}")
        for m in SECRET.finditer(s):
            found.append(f"secret-like {m.group(0)[:10]}… in {path}")
        if raw:
            return
        for rx in [FORBIDDEN] + extra:
            for m in rx.finditer(s):
                found.append(f"code/word {m.group(0)!r} in {path}: …{s[max(0, m.start() - 40):m.end() + 40]}…")
        for m in REF.finditer(s):
            if m.group(1) not in slugs:
                found.append(f"bad ref {m.group(1)} in {path}")

    def walk(o, path, raw=False):
        """Checks every string in the data, skipping the keys the page never shows."""
        if isinstance(o, dict):
            for k, v in o.items():
                if k in SKIP_KEYS or (k in ("forbidden", "local") and path == "data.meta"):
                    continue
                walk(v, f"{path}.{k}", raw or k in RAW_KEYS)
        elif isinstance(o, list):
            for n, v in enumerate(o):
                walk(v, f"{path}[{n}]", raw)
        elif isinstance(o, str):
            text(o, path, raw)

    walk(data, "data")
    seen = set()
    for item in data["items"] + data["by_design"]:
        if item["slug"] in seen:
            found.append(f"duplicate slug {item['slug']}")
        seen.add(item["slug"])
        if item.get("severity") not in SEV_RANK:
            found.append(f"unknown severity {item.get('severity')!r} in {item['slug']}")
        for key, kind in (("tests", "test"), ("logs", "output"), ("shots", "screenshot")):
            for c in item["proof"].get(key, []):
                if not c.get("title"):
                    found.append(f"{kind} card without a title in {item['slug']}")
                if kind != "screenshot" and not c.get("means"):
                    found.append(f"{kind} card without a Means line in {item['slug']}")
        imp = item.get("impact")
        if imp is not None:
            for side in ("saas", "self"):
                part = imp.get(side) if isinstance(imp, dict) else None
                if not isinstance(part, dict) or part.get("applies") not in APPLIES or not part.get("lose"):
                    found.append(f"impact.{side} of {item['slug']} needs applies ({'/'.join(APPLIES)}) and lose")
            count = (imp.get("saas") or {}).get("count") if isinstance(imp, dict) else None
            if count is not None and (not isinstance(count, dict) or count.get("kind") not in COUNT_KINDS
                                      or (count["kind"] != "none" and not count.get("what"))):
                found.append(f"impact.saas.count of {item['slug']} needs kind ({'/'.join(COUNT_KINDS)}) and what")
        if any(i.get("impact") for i in data["items"]) and not item.get("impact") and item in data["items"]:
            found.append(f"no impact in {item['slug']} while other items have one")
        if item.get("decision") and item["decision"] not in slugs:
            found.append(f"unknown question {item['decision']} in {item['slug']}")
    return found


class Page:
    """The report page built from checked data: items sorted by severity and numbered, with questions and leads."""
    def __init__(self, data, out):
        """Numbers the items in page order (by severity, then data order) and indexes items and questions by slug."""
        self.d = data
        self.meta = data["meta"]
        self.cache = Path(out).parent / ".img-cache"
        self.feature = self.meta.get("feature") or "this feature"
        self.actors = {**ACTORS, **(self.meta.get("actors") or {})}
        self.hards = {**HARDS, **(self.meta.get("hards") or {})}
        for b in data["by_design"]:
            b["by_design"] = True
        self.list = sorted(data["items"] + data["by_design"], key=lambda i: (SEV_RANK[i["severity"]], i["n"]))
        for n, i in enumerate(self.list, 1):
            i["n"] = n
        self.by_slug = {i["slug"]: i for i in self.list}
        self.dec_by_slug = {d["slug"]: d for d in data["decisions"]}
        self.has_impact = any(i.get("impact") for i in self.list)

    def ref_link(self, slug):
        """A link to an item or question of the page by slug; exits on an unknown slug."""
        if slug in self.by_slug:
            i = self.by_slug[slug]
            return f'<a class="ref" href="#{esc(slug)}">#{esc(str(i["n"]))} {esc(i["short"])}</a>'
        if slug in self.dec_by_slug:
            return f'<a class="ref" href="#{esc(slug)}">open question Q{esc(str(self.dec_by_slug[slug]["n"]))}</a>'
        raise SystemExit(f"unknown ref {slug}")

    def fmt(self, s):
        """Escaped text with {{ref:<slug>}} links, `code` and #1234 issue links turned into HTML."""
        s = esc(s)
        s = REF.sub(lambda m: self.ref_link(m.group(1)), s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        url = self.meta.get("ref_url")
        if url:
            s = re.sub(r"(?<![\w/])#(\d{4})\b", lambda m: f'<a{href(url.format(n=m.group(1)))}>#{m.group(1)}</a>', s)
        return s

    def img_uri(self, src, width=1400):
        """A screenshot as a data URI: resized to JPEG with ImageMagick when it is installed (cached beside the page),
        the file as it is otherwise."""
        p = Path(src)
        if not shutil.which("magick"):
            kind = "png" if p.suffix.lower() == ".png" else "jpeg"
            return f"data:image/{kind};base64," + base64.b64encode(p.read_bytes()).decode()
        self.cache.mkdir(exist_ok=True)
        key = hashlib.sha1(f"{p}:{p.stat().st_mtime}:{width}".encode()).hexdigest()[:16]
        out = self.cache / f"{key}.jpg"
        if not out.exists():
            subprocess.run(["magick", str(p), "-resize", f"{width}x>", "-strip", "-quality", "78", "-background", "white",
                            "-flatten", str(out)], check=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()

    def tag(self, label, cls, title=""):
        """A tag chip with an optional hover title."""
        t = f' title="{esc(title)}"' if title else ""
        return f'<span class="tag {cls}"{t}>{esc(label)}</span>'

    def actor(self, code):
        """(label, short label, CSS class) of who can trigger an item."""
        label, short = self.actors.get(code) or self.actors["unclear"]
        return label, short, ACTOR_CLS.get(code, "a-none")

    def row_tags(self, i):
        """The tag chips of an item's row: who, how hard, known issues, older, worse now, by design."""
        r = i["reach"]
        label, short, cls = self.actor(r.get("actor_code") or "unclear")
        out = [self.tag(short, "actor " + cls, "Who can trigger it: " + label)]
        hard = r.get("hard_code")
        if hard and hard in self.hards:
            out.append(self.tag(self.hards[hard][1], "hard", "How hard: " + self.hards[hard][0]))
        for t in i.get("tracked") or []:
            out.append(f'<a class="tag known"{href(t.get("url"))} title="{esc(t["text"])}">Known {esc(t["ref"])}</a>')
        if i.get("pre"):
            out.append(self.tag("Older", "older", f"Existed before {self.feature}"))
        if i.get("worse"):
            out.append(self.tag("Worse now", "worse", f"Known or older, but {self.feature} makes it hit more often or harder"))
        if i.get("by_design"):
            out.append(self.tag("By design", "byd", "The maintainers chose this on purpose"))
        return "".join(out)

    def card(self, kind, cls, title, means, body):
        """One proof card: its kind, title, Means line and body."""
        m = f'<p class="means"><span>Means</span> {self.fmt(means)}</p>' if means else ""
        return (f'<div class="card {cls}"><div class="card-h"><span class="kind">{kind}</span>'
                f'<span class="ct">{self.fmt(title)}</span></div>{m}{body}</div>')

    def proof_html(self, i):
        """An item's proof: test, output and screenshot cards."""
        p = i["proof"]
        branch = esc(self.meta.get("branch") or "the reviewed commit")
        cards = []
        for t in p.get("tests", []):
            body = ""
            if t.get("red"):
                body += f'<details class="sub"><summary>Failing output on <code>{branch}</code></summary>{pre(t["red"], "red")}</details>'
            body += (f'<details class="sub"><summary>Test code <code>{esc(t.get("name"))}</code> ({len(t["content"].splitlines())} lines)'
                     f'</summary>{pre(t["content"], "src")}</details>')
            cards.append(self.card("Test", "k-test", t["title"], t.get("means"), body))
        for lg in p.get("logs", []):
            n = len(lg["excerpt"].splitlines())
            body = f'<details class="sub"><summary>Output ({n} line{"s" if n != 1 else ""})</summary>{pre(lg["excerpt"])}</details>'
            cards.append(self.card("Output", "k-out", lg["title"], lg.get("means"), body))
        for sh in p.get("shots", []):
            uri = self.img_uri(sh["src"])
            body = f'<a class="shot" href="{uri}" target="_blank" rel="noopener"><img loading="lazy" src="{uri}" alt="{esc(sh["title"])}"></a>'
            cards.append(self.card("Screenshot", "k-shot", sh["title"], sh.get("means"), body))
        what = f'<p class="what">{self.fmt(p["what"])}</p>' if p.get("what") else ""
        return f'<div class="row proof"><span class="lab">Proof</span><div>{what}<div class="cards">{"".join(cards)}</div></div></div>'

    @staticmethod
    def count_numbers(c):
        """A count's things, workspaces and users, in words."""
        def n(v, word):
            return f"{v} {word}{'' if v == 1 else 's'}"
        parts = [str(c.get("things", 0))]
        if c.get("workspaces") is not None:
            parts.append(n(c["workspaces"], "workspace"))
        if c.get("users") is not None:
            parts.append(n(c["users"], "user"))
        return " · ".join(parts)

    def impact_cells(self, i):
        """The On SaaS and Self-hosted cells of an item's row; empty when no item of the page has impact."""
        if not self.has_impact:
            return ""
        imp = i.get("impact")
        if not imp:
            return '<span class="imp"></span><span class="imp"></span>'
        saas, own = imp["saas"], imp["self"]
        c = saas.get("count") or {"kind": "none"}
        kind = c["kind"]
        if saas["applies"] == "no":
            label, cls, title = "Not affected", "c-no", "SaaS: " + saas["lose"]
        elif saas["applies"] == "unknown":
            label, cls, title = "Unknown", "c-unk", "Whether SaaS is affected is not known: " + saas["lose"]
        elif kind == "victims":
            label, cls, title = "All customers", "c-all", f"An attacker hurts every customer: {c.get('what', '')}"
        elif kind == "none":
            label, cls, title = "Affected", "c-none", "Affected, but our data cannot show where"
        elif not c.get("as_of"):
            label = "Hit ?" if kind == "happened" else "Could hit ?"
            cls, title = "c-pend", f"Query not run yet: {c['what']}"
        else:
            n = c["workspaces"] if c.get("workspaces") is not None else c.get("things", 0)
            unit = " ws" if c.get("workspaces") is not None else (f" {c['unit']}" if c.get("unit") else "")
            if not c.get("things"):
                label, cls = ("Not seen" if kind == "happened" else "None exposed"), "c-zero"
            elif kind == "happened":
                label, cls = f"Hit {n}{unit}", "c-hit"
            else:
                label, cls = f"Could hit {n}{unit}", "c-exp"
            title = f"{COUNT_KINDS[kind]}: {c['what']}: {self.count_numbers(c)}, as of {c['as_of']}"
        return (f'<span class="imp"><span class="cnt {cls}" title="{esc(title)}">{esc(label)}</span></span>'
                f'<span class="imp"><span class="cnt ap-{esc(own["applies"])}" title="Self-hosted: {esc(APPLIES_HELP[own["applies"]])}">'
                f'{esc(APPLIES[own["applies"]])}</span></span>')

    def impact_row(self, i):
        """The What we lose block of an item's body: each deployment's loss and the SaaS count; empty without impact."""
        imp = i.get("impact")
        if not imp:
            return ""
        fmt, saas, own = self.fmt, imp["saas"], imp["self"]
        c = saas.get("count") or {"kind": "none"}
        if c["kind"] == "victims":
            line = f"Victims: {fmt(c.get('what'))}."
        elif c["kind"] == "none":
            line = "Our data cannot show where it happened."
        elif not c.get("as_of"):
            line = f"Not counted yet (production query not run): {fmt(c['what'])}."
        else:
            note = f" ({fmt(c['note'])})" if c.get("note") else ""
            line = f"{COUNT_KINDS[c['kind']]}: {fmt(c['what'])}: <b>{esc(self.count_numbers(c))}</b>{note}, as of {esc(c['as_of'])}."
        count = f'<p class="cnt-line">{line}</p>' if saas["applies"] != "no" else ""

        def side(name, part):
            """One deployment's applies badge and what it loses."""
            a = part["applies"]
            return (f'<div class="side"><span class="who">{name}</span><span class="cnt ap-{esc(a)}" title="{esc(APPLIES_HELP[a])}">'
                    f'{esc(APPLIES_HELP[a])}</span><p>{fmt(part["lose"])}</p></div>')
        return (f'<div class="row impact"><span class="lab">What we lose</span><div>{side("SaaS", saas)}{count}'
                f'{side("Self-hosted", own)}</div></div>')

    def item_html(self, i):
        """One item as a list row that expands to its details and proof."""
        fmt = self.fmt
        r = i["reach"]
        rows = [f'<p class="full">{fmt(i["title"])}</p>', self.impact_row(i),
                f'<div class="row"><span class="lab">How someone gets there</span><p>{fmt(r.get("path"))}</p></div>']
        if i.get("by_design") and i.get("reason"):
            rows.append(f'<div class="row"><span class="lab">Why it stays</span><p>{fmt(i["reason"])}</p></div>')
        if i.get("who"):
            rows.append(f'<div class="row"><span class="lab">Who, when</span><p>{fmt(i["who"])}</p></div>')
        if i.get("expected"):
            rows.append(f'<div class="row expected"><span class="lab">Expected</span><p>{fmt(i["expected"])}</p></div>')
        if i.get("fix"):
            rows.append(f'<div class="row"><span class="lab">Possible fix</span><p>{fmt(i["fix"])}</p></div>')
        if i.get("facts"):
            rows.append('<div class="row"><span class="lab">Also</span><ul>' + "".join(f"<li>{fmt(f)}</li>" for f in i["facts"]) + "</ul></div>")
        if i.get("worse"):
            rows.append(f'<div class="row worse"><span class="lab">Worse with {esc(self.feature)}</span><p>{fmt(i["worse"])}</p></div>')
        if i.get("tracked"):
            rows.append('<div class="row"><span class="lab">Known</span><ul>'
                        + "".join(f'<li><a{href(t.get("url"))}>{esc(t["ref"])}</a>: {fmt(t["text"])}</li>' for t in i["tracked"]) + "</ul></div>")
        if i.get("decision"):
            rows.append(f'<div class="row"><span class="lab">Open question</span><p>{self.ref_link(i["decision"])}: '
                        f'{fmt(self.dec_by_slug[i["decision"]]["question"])}</p></div>')
        if i.get("where"):
            rows.append('<div class="row"><span class="lab">Where</span><ul class="where">' + "".join(f"<li>{fmt(w)}</li>" for w in i["where"]) + "</ul></div>")
        rows.append(self.proof_html(i))
        sev = i["severity"]
        return (
            f'<li class="it sev-{sev}" data-sev="{sev}"><input class="tick" type="checkbox" data-k="{esc(i["slug"])}" '
            f'title="Tick when handled (kept in this browser only)" aria-label="Handled">'
            f'<details id="{esc(i["slug"])}"><summary><span class="num">{esc(str(i["n"]))}</span>{self.impact_cells(i)}<span class="dot" title="{SEV_LABEL[sev]}"></span>'
            f'<span class="t">{esc(i["short"])}</span><span class="tags">{self.row_tags(i)}</span></summary>'
            f'<div class="body">{"".join(rows)}</div></details></li>'
        )

    def html(self):
        """The whole page: header with counts and legend, items, open questions and suspected leads."""
        d, meta, fmt = self.d, self.meta, self.fmt
        sevs = [s for s in d["severities"] if any(i["severity"] == s for i in self.list)]
        counts = {s: sum(1 for i in self.list if i["severity"] == s) for s in sevs}
        tiles = "".join(f'<button class="tile sev-{s}" data-sev="{s}" aria-pressed="false" title="{SEV_HELP[s]}. Click to show only these.">'
                        f'<b>{counts[s]}</b><span>{SEV_LABEL[s]}</span></button>' for s in sevs)
        tiles += (f'<a class="tile other" href="#questions"><b>{len(d["decisions"])}</b><span>Open questions</span></a>'
                  f'<a class="tile other" href="#suspected"><b>{len(d["leads"])}</b><span>Suspected</span></a>')
        decs = []
        for q in d["decisions"]:
            links = ", ".join(self.ref_link(s) for s in q.get("items") or [])
            facts = "".join(f"<li>{fmt(f)}</li>" for f in q.get("facts") or [])
            logs = "".join(f'<details class="proof-part"><summary><b>Output</b>: {esc(lg["label"])}</summary>{pre(lg["excerpt"])}</details>'
                           for lg in q.get("logs") or [])
            body = (f'<ul class="opts">{"".join(f"<li>{fmt(o)}</li>" for o in q["options"])}</ul>'
                    f'<p class="rec"><b>Recommendation:</b> {fmt(q["rec"])}</p>'
                    + (f'<p class="small">Items: {links}</p>' if links else "")
                    + (f'<div class="small"><b>What was shown</b><ul>{facts}</ul></div>' if facts else "")
                    + logs)
            decs.append(f'<li class="it q"><details id="{esc(q["slug"])}"><summary><span class="num">Q{esc(str(q["n"]))}</span>'
                        f'<span class="t">{fmt(q["question"])}</span></summary><div class="body">{body}</div></details></li>')
        leads = "".join(f'<tr><td class="nw">{n}</td><td>{fmt(ld["what"])}</td><td>{fmt(ld["settle"])}</td></tr>'
                        for n, ld in enumerate(d["leads"], 1))
        pre_n = sum(1 for i in self.list if i.get("pre"))
        legend = ('<p class="legend">'
                  + "".join(self.tag(self.actor(k)[1], "actor " + self.actor(k)[2]) for k in self.actors if k != "unclear")
                  + ' who can trigger it &nbsp;·&nbsp; ' + "".join(self.tag(v[1], "hard") for k, v in self.hards.items() if k != "unclear")
                  + ' how hard &nbsp;·&nbsp; ' + '<span class="tag known">Known #…</span> already in an open issue'
                  + f' &nbsp;·&nbsp; {self.tag("Older", "older")} existed before {esc(self.feature)} ({pre_n})'
                  + f' &nbsp;·&nbsp; {self.tag("Worse now", "worse")} known or older, but {esc(self.feature)} makes it hit more often or harder'
                  + f' &nbsp;·&nbsp; {self.tag("By design", "byd")} chosen on purpose, worth a second look</p>')
        branch, commit = esc(meta.get("branch") or ""), esc(meta.get("commit") or "")
        colhead = ""
        if self.has_impact:
            dates = sorted({i["impact"]["saas"].get("count", {}).get("as_of") for i in self.list if i.get("impact")} - {None})
            colhead = ('<div class="colhead"><span class="tickpad"></span><span class="num">#</span>'
                       '<span class="imp">On SaaS</span><span class="imp">Self-hosted</span><span class="t">Problem</span></div>')
            hosted = esc(meta.get("hosted") or "the hosted service")
            counted = (f"Counts are from production data as of {esc(dates[-1])}. {fmt(meta.get('counts_note') or '')}"
                       if dates else "<b>?</b> the production count has not been run yet.")
            legend += (f'<div class="howto"><p><b>On SaaS</b> ({hosted}): '
                       '<span class="cnt c-hit">Hit 3 ws</span> already happened in 3 workspaces · '
                       '<span class="cnt c-exp">Could hit 3 ws</span> 3 workspaces use the affected setup, no harm seen · '
                       '<span class="cnt c-all">All customers</span> an attacker can hurt every customer · '
                       '<span class="cnt c-none">Affected</span> applies, but our data cannot show where · '
                       f'<span class="cnt c-no">Not affected</span> does not apply on {hosted} · '
                       '<span class="cnt c-unk">Unknown</span> ops must confirm. '
                       f'{counted}</p>'
                       '<p><b>Self-hosted</b>: <span class="cnt ap-yes">Affected</span> every install · '
                       '<span class="cnt ap-some">Some setups</span> only with a given setting, source or licence · '
                       '<span class="cnt ap-no">Not affected</span> no install. '
                       'Open a row for <b>What we lose</b> on each side.</p></div>')
        intro = fmt(meta.get("intro") or (f"Each problem was reproduced on `{meta.get('branch') or ''}`, by a failing test or on a running "
                                          "copy of the app. Open a row for its proof."))
        title = meta.get("title") or f"{self.feature}: issues found"
        key = meta.get("storage_key") or re.sub(r"[^a-z0-9]+", "-", f"{title} {meta.get('checked', '')}".lower()).strip("-") + ":"
        if not KEY.fullmatch(key):
            raise SystemExit(f"refused: storage_key {key!r} must match [A-Za-z0-9:_-]+")
        js = JS.replace("__KEY__", json.dumps(key).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(meta.get("page_title") or title)}</title>
{h0_page.style(CSS)}</head><body><main>
<header class="top"><h1>{esc(title)}</h1>
<p class="meta"><code>{branch}</code> at <code>{commit}</code> · checked {esc(meta.get("checked") or "")} · {len(self.list)} problems</p>
<p>{intro}</p><div class="tiles">{tiles}</div>{legend}</header>
<section id="items">{colhead}<ol class="list">{"".join(self.item_html(i) for i in self.list)}</ol>
<p id="empty" class="muted hidden">Nothing matches.</p></section>
<section id="questions"><h2>Open questions <span class="n">{len(d["decisions"])}</span></h2>
<p class="muted">Proven behaviour where the right answer is a product choice.</p><ol class="list">{"".join(decs)}</ol></section>
<section id="suspected"><h2>Suspected, not proven <span class="n">{len(d["leads"])}</span></h2>
<p class="muted">Seen or reasoned about, not reproduced. Each says what would settle it.</p>
<div class="tw"><table class="leads"><thead><tr><th>#</th><th>What</th><th>What would settle it</th></tr></thead><tbody>{leads}</tbody></table></div></section>
</main>
<script>{js}</script></body></html>"""


def href(url):
    """An ` href="..."` attribute for an allowed URL; empty for anything else."""
    return f' href="{esc(url)}"' if isinstance(url, str) and URL.fullmatch(url) else ""


def pre(text, cls=""):
    return f'<pre class="{cls}"><code>{esc(text)}</code></pre>'


def write_atomic(path, text):
    """Writes a text file atomically: a temp file beside it, then a rename."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def render(data_path, out=None, root=None):
    """Writes the page (report.html beside the data by default) and prints what `check` finds; returns 1 when
    it finds anything."""
    data = load(data_path, root)
    out = Path(out) if out else Path(data_path).parent / "report.html"
    found = problems(data)
    page = Page(data, out).html()
    write_atomic(out, page)
    print(f"wrote {out}: {len(page) / 1e6:.2f} MB, {len(data['items']) + len(data['by_design'])} problems")
    for p in found:
        print("CHECK:", p)
    return 1 if found else 0


def check(data_path, root=None):
    """Prints what the page must not show; returns 1 when anything is found."""
    found = problems(load(data_path, root))
    for p in found:
        print("CHECK:", p)
    print("clean" if not found else f"{len(found)} problems")
    return 1 if found else 0


def share(data_path, page=None, out=None, root=None):
    """Writes a zip with the page, every test at its repository path and a README mapping tests to items;
    refuses (returns 1) when any of them holds a local detail or a secret."""
    data = load(data_path, root)
    meta = data["meta"]
    page = Path(page) if page else Path(data_path).parent / "report.html"
    with page.open(encoding="utf-8") as f:
        page_html = f.read()
    stamp = meta.get("checked") or datetime.date.today().isoformat()
    name = meta.get("share_name") or re.sub(r"[^a-z0-9]+", "-", f"{meta.get('feature') or 'feature'} issues {stamp}".lower()).strip("-")
    files = {}
    for item in sorted(data["items"] + data["by_design"], key=lambda i: (SEV_RANK[i["severity"]], i["n"])):
        for t in item["proof"]["tests"]:
            path = test_path(t)
            prev = files.get(path)
            if prev is not None and prev[0] != t["content"]:
                raise SystemExit(f"two different files for {path}")
            files.setdefault(path, (t["content"], []))[1].append(item["short"])
    lines = [f"# {meta.get('title') or name} ({stamp})", "",
             f"`{page.name}` is the report: open it in a browser (works offline). Each row expands to its proof.", "",
             f"`tests/` holds every test from the report at its place in the repository. They fail on `{meta.get('branch', '')}` at "
             f"`{meta.get('commit', '')}` and show the problem; they are not fixes. Copy a file into a checkout of that commit and run it"
             + (f" with `{meta['test_command']}`." if meta.get("test_command") else " with the project's test command."), "",
             "| Test | Report item |", "|---|---|"]
    lines += [f"| `{p}` | {'; '.join(refs)} |" for p, (_, refs) in sorted(files.items())]
    readme = "\n".join(lines) + "\n"
    local = [LOCAL, SECRET] + [re.compile(rx) for rx in meta.get("local") or []]
    texts = {page.name: DATA_URI.sub("", page_html), "README.md": readme}
    texts.update({p: c for p, (c, _) in files.items()})
    for where, text in texts.items():
        for rx in local:
            m = rx.search(text)
            if m:
                print(f"refused: local detail {m.group(0)[:20]!r} in {where}", file=sys.stderr)
                return 1
    out = Path(out) if out else Path(data_path).parent / "share" / f"{name}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{name}/{page.name}", page_html)
        z.writestr(f"{name}/README.md", readme)
        for p, (content, _) in sorted(files.items()):
            z.writestr(f"{name}/tests/{p}", content)
    os.replace(tmp, out)
    print(f"wrote {out} ({out.stat().st_size / 1e6:.2f} MB): report, README, {len(files)} tests")
    return 0


def read_usage(reading_file=None):
    """The usage reading from a file, or from `h0-usage.py --log`; None when it cannot be read."""
    if reading_file:
        with open(reading_file, encoding="utf-8") as f:
            return json.load(f)
    r = subprocess.run([sys.executable, "-I", str(HERE / "h0-usage.py"), "--log"], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def gate(run, stage, reading_file=None):
    """Compares usage with the run's limits.json before a stage and logs the reading to usage.jsonl; returns
    0 go, 4 a limit is reached, 3 usage unknown."""
    run = Path(run)
    limits = {}
    if (run / "limits.json").exists():
        with (run / "limits.json").open(encoding="utf-8") as f:
            limits = json.load(f)
    reading = read_usage(reading_file)
    verdict, why = "go", []
    if not reading:
        verdict, why = "unknown", ["no usage reading"]
    else:
        checks = []
        if limits.get("weekly") is not None:
            checks.append(("weekly", (reading.get("weekly") or {}).get("percent"), limits["weekly"]))
        for model, limit in (limits.get("models") or {}).items():
            checks.append((model, ((reading.get("models") or {}).get(model) or {}).get("percent"), limit))
        for name, now, limit in checks:
            if now is None:
                verdict = "unknown" if verdict == "go" else verdict
                why.append(f"no reading for {name}")
            elif now >= limit:
                verdict = "stop"
                why.append(f"{name} {now}% ≥ limit {limit}%")
    append_jsonl(run / "usage.jsonl", {"stage": stage, "at": datetime.datetime.now().isoformat(timespec="seconds"),
                                       "reading": reading, "verdict": verdict, "why": why})
    shown = "unknown" if not reading else ", ".join(
        [f"weekly {(reading.get('weekly') or {}).get('percent')}%"]
        + [f"{m} {v.get('percent')}%" for m, v in (reading.get("models") or {}).items()])
    print(f"{verdict}: {stage}; usage {shown}" + (f" ({'; '.join(why)})" if why else ""))
    return {"go": 0, "stop": 4, "unknown": 3}[verdict]


def agent(run, stage, name, tokens, minutes=None):
    """Appends one agent's token count to the run's agents.tsv."""
    path = Path(run) / "agents.tsv"
    if not path.exists():
        with path.open("w", encoding="utf-8") as f:
            f.write("stage\tagent\ttokens\tminutes\n")
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{stage}\t{name}\t{int(tokens)}\t{minutes or ''}\n")
    return 0


def notes(run):
    """Prints the usage table for notes.md: per stage the weekly and per-model % at its start, what it used up to
    the next reading, and its agents' tokens."""
    run = Path(run)
    rows = []
    if (run / "usage.jsonl").exists():
        with (run / "usage.jsonl").open(encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
    tokens = {}
    if (run / "agents.tsv").exists():
        with (run / "agents.tsv").open(encoding="utf-8") as f:
            for line in f.read().splitlines()[1:]:
                parts = line.split("\t")
                if len(parts) >= 3 and parts[2].isdigit():
                    n, total = tokens.get(parts[0], (0, 0))
                    tokens[parts[0]] = (n + 1, total + int(parts[2]))
    models = sorted({m for r in rows for m in ((r.get("reading") or {}).get("models") or {})})

    def pct(r, model=None):
        """The weekly %, or one model's %, of a reading; None when it lacks it."""
        rd = (r or {}).get("reading") or {}
        v = ((rd.get("models") or {}).get(model) or {}) if model else (rd.get("weekly") or {})
        return v.get("percent")

    def delta(a, b):
        """The change between two readings, or `unknown`."""
        return "unknown" if a is None or b is None else f"{b - a:+g}"

    head = ["stage", "weekly at start", "weekly used"] + [f"{m} at start / used" for m in models] + ["agents", "agent tokens"]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for n, r in enumerate(rows):
        nxt = rows[n + 1] if n + 1 < len(rows) else None
        cells = [r["stage"], "unknown" if pct(r) is None else f"{pct(r)}%", delta(pct(r), pct(nxt)) if nxt else "(last reading)"]
        cells += [f"{'unknown' if pct(r, m) is None else str(pct(r, m)) + '%'} / {delta(pct(r, m), pct(nxt, m)) if nxt else '-'}" for m in models]
        n_agents, total = tokens.pop(r["stage"], (0, 0))
        cells += [str(n_agents), f"{total:,}"]
        out.append("| " + " | ".join(cells) + " |")
    for stage, (n_agents, total) in tokens.items():
        out.append("| " + " | ".join([stage, "no reading", "unknown"] + ["-"] * len(models) + [str(n_agents), f"{total:,}"]) + " |")
    print("\n".join(out))
    print("\nOther sessions on the same plan count in these % too; tokens are the agents' own counts.")
    return 0


def main(argv):
    """Runs one command; returns its exit code."""
    ap = argparse.ArgumentParser(prog="h0-inspect.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    root_help = "evidence files must lie inside it (default: the data file's folder)"
    p = sub.add_parser("render")
    p.add_argument("data")
    p.add_argument("-o", "--out")
    p.add_argument("--root", help=root_help)
    p = sub.add_parser("check")
    p.add_argument("data")
    p.add_argument("--root", help=root_help)
    p = sub.add_parser("share")
    p.add_argument("data")
    p.add_argument("--page")
    p.add_argument("-o", "--out")
    p.add_argument("--root", help=root_help)
    p = sub.add_parser("gate")
    p.add_argument("run")
    p.add_argument("stage")
    p.add_argument("--reading", help="a usage reading as h0-usage.py prints it, instead of running it")
    p = sub.add_parser("agent")
    p.add_argument("run")
    p.add_argument("stage")
    p.add_argument("name")
    p.add_argument("tokens", type=int)
    p.add_argument("minutes", nargs="?")
    sub.add_parser("notes").add_argument("run")
    a = ap.parse_args(argv)
    if a.cmd == "render":
        return render(a.data, a.out, a.root)
    if a.cmd == "check":
        return check(a.data, a.root)
    if a.cmd == "share":
        return share(a.data, a.page, a.out, a.root)
    if a.cmd == "gate":
        return gate(a.run, a.stage, a.reading)
    if a.cmd == "agent":
        return agent(a.run, a.stage, a.name, a.tokens, a.minutes)
    return notes(a.run)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
