"""The files of a task folder in plain words: one list for every page that shows them (day page, h0-desk).

describe(rel) → {"name", "words", "group", "kind"} for a path relative to the task folder, or None for
h0's own bookkeeping (task.json, ids.json, logs, decisions.jsonl). Groups, in reading order: read (open
it first), what (what and how), checks (checks and reviews), later (left for later), proof.
"""

import os
import re

GROUPS = ("read", "what", "checks", "later", "proof")

FILES = (
    ("handover.md", "Handover", "What's left before review", "read", "handover"),
    ("replies.md", "Replies", "Reply drafts for the reviewer", "read", "replies"),
    ("pr-body-new.md", "New PR description", "New PR description", "read", "pr"),
    ("pr-draft.md", "PR draft", "PR description", "read", "pr"),
    ("report.html", "Report", "The task's report page", "read", "report"),
    ("findings.md", "Findings", "What the investigation found", "read", "findings"),
    ("task.md", "Task", "What done means", "what", "task"),
    ("plan-brief.md", "Plan in short", "The plan in short", "what", "plan"),
    ("plan.md", "Plan", "The plan", "what", "plan"),
    ("design/design.md", "Design", "The chosen design", "what", "design"),
    ("decisions.md", "Decisions", "Decisions and who made them", "what", "decisions"),
    ("research.md", "Research", "What research found", "what", "research"),
    ("questions.md", "Questions", "Questions and answers", "what", "questions"),
    ("phase-notes.md", "Build notes", "Notes from building", "what", "notes"),
    ("feedback.md", "Feedback", "The reviewer's threads", "what", "feedback"),
    ("frame.md", "Threads", "What each thread asks", "what", "feedback"),
    ("fix-notes.md", "Fix notes", "What the fix changed", "what", "notes"),
    ("plan-review.md", "Plan check", "What the plan check found", "checks", "checks"),
    ("ac-matrix.md", "Acceptance criteria", "Each criterion and its check", "checks", "checks"),
    ("ledger.md", "Ledger", "Review findings and what happened to them", "checks", "checks"),
    ("escapes.md", "Escapes", "What the reviews missed", "checks", "checks"),
    ("follow-ups.md", "Follow-ups", "Left for later", "later", "later"),
    ("proof.md", "Proof", "What the proof shows", "proof", "proof"),
)
BY_REL = {f[0]: f for f in FILES}
ROUND_FILES = {"report": ("Review", "What the {where} review found"),
               "pr-comments": ("Comments", "Review comments of {where}, ready to post"),
               "fixes": ("Fixes", "What {where} fixed"), "facts": ("Facts", "The tests and checks {where} ran"),
               "test-audit": ("Test audit", "Whether the tests of {where} prove the change"),
               "test-audit-fixes": ("Test audit fixes", "What the test audit of {where} fixed"),
               "dupes": ("Duplicates", "Code {where} found duplicated"), "triage": ("Triage", "How {where} sorted its findings"),
               "notes": ("Notes", "Notes from {where}")}
MEDIA = (".mp4", ".webm", ".png", ".jpg", ".jpeg", ".gif")
QUIET = re.compile(r"(^|/)(task\.json|ids\.json|created\.txt|decisions\.jsonl|notes\.jsonl|cap\.log)$|\.log$|^runs/|^logs/")


def describe(rel):
    """{name, words, group, kind} of a path relative to the task folder; None for h0's own bookkeeping files."""
    rel = rel.replace(os.sep, "/").removeprefix("./")
    if QUIET.search(rel):
        return None
    f = BY_REL.get(rel)
    if f:
        return {"name": f[1], "words": f[2], "group": f[3], "kind": f[4]}
    m = re.fullmatch(r"self-check/r(\d+)/report\.md", rel)
    if m:
        return {"name": f"Review, round {m.group(1)}", "words": f"What review round {m.group(1)} found",
                "group": "checks", "kind": "review"}
    m = re.fullmatch(r"self-check/(r|cp)(\d+)/([\w-]+)\.md", rel)
    if m and m.group(3) in ROUND_FILES:
        n = m.group(2)
        where = f"round {n}" if m.group(1) == "r" else f"checkpoint {n}"
        name, words = ROUND_FILES[m.group(3)]
        return {"name": f"{name}, {where}", "words": words.format(where=where), "group": "checks", "kind": "review"}
    if rel.lower().endswith(MEDIA):
        return {"name": os.path.basename(rel), "words": "Proof video" if rel.lower().endswith((".mp4", ".webm"))
                else "Screenshot", "group": "proof", "kind": "media"}
    if rel.endswith((".md", ".html")):
        return {"name": os.path.basename(rel), "words": None, "group": "other", "kind": "other"}
    return None


def in_nested_task(d, rel):
    """True when rel (relative to task folder d) lies inside another task's folder nested in d."""
    parts = rel.replace(os.sep, "/").split("/")[:-1]
    return any(os.path.isfile(os.path.join(d, *parts[:i], "task.json")) for i in range(1, len(parts) + 1))


def task_files(d):
    """Every described file of the task folder that exists: [{rel, path, name, words, group, kind}], in
    the list's order, then review rounds, then proof media, then other pages. A subfolder holding its own
    task.json (a feedback or restack task) belongs to that task and is left out."""
    out, seen = [], set()
    for rel, *_ in FILES:
        if os.path.isfile(os.path.join(d, rel)):
            out.append({"rel": rel, "path": os.path.join(d, rel), **describe(rel)})
            seen.add(rel)
    rest = []
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in ("runs", "logs", "checks", "__pycache__", "node_modules")
                   and not os.path.isfile(os.path.join(root, x, "task.json"))]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), d).replace(os.sep, "/")
            info = None if rel in seen else describe(rel)
            if info:
                rest.append({"rel": rel, "path": os.path.join(d, rel), **info})
    order = {"checks": 0, "proof": 1, "other": 2}
    rest.sort(key=lambda x: (order.get(x["group"], 3), [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", x["rel"])]))
    return out + rest
