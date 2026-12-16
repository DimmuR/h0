"""Reading and writing a task's questions.md: sections, fields, open questions and their options."""

import contextlib
import fcntl
import os
import re

import h0_roadmap
import h0_tbase
import h0_tlife
from h0_qbase import base_of, rel

OPTION = re.compile(r"^\s*- \*\*([A-Z])\*\*(?:\s*\(recommended\))?\s*:?\s*(.*)$", re.M)
LOCK = ".questions.lock"


@contextlib.contextmanager
def questions_locked(d):
    """Holds the task's questions.md lock for the block, so two writers never lose each other's edit."""
    with open(os.path.join(d, LOCK), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def write_question(d, text, qid):
    """Appends a question to the task's questions.md and blocks the task on it."""
    path = os.path.join(d, "questions.md")
    with questions_locked(d):
        old = h0_tbase.read(d, "questions.md") or ""
        if not os.path.exists(path):
            open(path, "a", encoding="utf-8").close()
        h0_roadmap.write_text(path, (old.rstrip("\n") + "\n" if old.strip() else "# Questions\n") + text)
    h0_tlife.block(d, "question", question=f"questions.md#{qid}")


def q_sections(text):
    """(heading, body) of each ## or ### section of questions.md text."""
    out = []
    for m in re.finditer(r"^(#{2,3}) ([^\n]*)\n(.*?)(?=^#{2,3} |\Z)", text or "", re.M | re.S):
        out.append((m.group(2).strip(), m.group(3).strip()))
    return out


def q_field(body, name):
    """The value of a `name:` line in a question's body, bold markers stripped; None when it has none."""
    m = re.search(rf"^\s*(?:- )?\**{name}\**:\s*\**([^\n]*)", body, re.M | re.I)
    return m.group(1).strip().strip("*").strip() if m else None


def letter(text):
    """The option letter an answer starts with, such as B in "(B) keep it"; None when it starts with none."""
    m = re.match(r"\(?([A-Z])\b", (text or "").strip())
    return m.group(1) if m else None


def blocking_questions(d, task):
    """(heading, body) of the unanswered `blocks: yes` questions; only the one the task is blocked on
    when it names one."""
    text = h0_tbase.read(d, "questions.md")
    secs = [(h, b) for h, b in q_sections(text)
            if re.search(r"blocks:\s*yes", b, re.I) and not h0_tbase.answered(b)]
    ref = ((task.get("block") or {}).get("question") or "")
    anchor = ref.partition("#")[2]
    if anchor:
        named = [(h, b) for h, b in secs if anchor.lower() in h.lower()]
        secs = named or secs
    return secs


def q_id(head):
    """The Q-<n> code at the start of a question heading, or None."""
    m = re.match(r"Q-(\d+)", head)
    return f"Q-{m.group(1)}" if m else None


def open_questions(d):
    """(id, title, body, kind) of each unanswered `blocks: yes` or `blocks: provisional` question."""
    out = []
    for head, body in q_sections(h0_tbase.read(d, "questions.md")):
        kind = (q_field(body, "blocks") or "").lower().split(" ")[0]
        if kind in ("yes", "provisional") and not h0_tbase.settled(body):
            out.append((q_id(head), head, body, kind))
    return out


def question_details(d):
    """Each unanswered blocking or provisional question of a task with its options, for a caller that
    offers the answer itself (h0-desk): id, title, blocks (yes|provisional), recommended, applied (the
    commit a provisional answer went in), options [{letter, text, recommended}]."""
    out = []
    for qid, head, body, kind in open_questions(d):
        rec = (q_field(body, "recommended") or "").strip()[:1].upper() or None
        opts = [{"letter": m.group(1), "text": m.group(2).strip(), "recommended": m.group(1) == rec}
                for m in OPTION.finditer(body)]
        out.append({"id": qid, "title": re.sub(r"^Q-\d+\s*", "", head).strip() or head, "blocks": kind,
                    "recommended": rec, "applied": q_field(body, "commit") if kind == "provisional" else None,
                    "options": opts})
    return out


def other_letters(body, rec):
    """The option letters of a question body other than the recommended one."""
    return [x for x in re.findall(r"^\s*- \*\*([A-Z])\*\*", body, re.M) if x != rec]


def q_head(ctx, d, head):
    """A question heading with its words first and its code after, linked to questions.md."""
    m = re.match(r"(Q-\d+)\s*[:.\-–—]?\s*(.*)", head)
    if not m:
        return head
    return f"{m.group(2) or m.group(1)} ([{m.group(1)}]({rel(ctx, os.path.join(d, 'questions.md'))}))"


def again(task, nxt):
    """Why the next stage runs again: `answer` when it stopped on a question since answered, `retry`
    when it failed or was stopped, else None."""
    last = (task.get("history") or [None])[-1]
    if not last or not nxt or base_of(last.get("stage") or "") != base_of(nxt):
        return None
    return {"blocked": "answer", "failed": "retry", "stopped": "retry"}.get(last.get("outcome"))
