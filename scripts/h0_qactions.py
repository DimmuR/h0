"""The user's answers to the queue: answer a question, retry, tested, note."""

import datetime
import fcntl
import json
import os
import re

import h0_roadmap
import h0_tbase
import h0_tlife
from h0_qbase import Refused, find_task, fmt_tokens, load_config, samples, short, ts
from h0_qcost import BUDGET_Q, LIMIT_Q, estimate
from h0_qquestions import OPTION, letter, open_questions, q_field, questions_locked
from h0_qview import cause


def retry(ctx, ref):
    """Starts a stopped task again: one whose stage failed twice. A task stopped at a limit or on a question
    is refused, naming what it waits for."""
    d, it = find_task(ctx, ref)
    st = it["status"]
    if st == "blocked:failed":
        h0_tlife.unblock(d)
        return it
    c = cause(d, it)
    raise Refused(f"{it['id']} is {st}, not failed" + (f": {c['text']} ({c['action']} it)" if c and c.get("action") else ""))


def note(ctx, ref, words):
    """Appends {at, minutes, bugs, text} to the task's notes.jsonl: what the user spent and found after the build."""
    d, it = find_task(ctx, ref)
    rec = {"at": ts(), "minutes": None, "bugs": None, "text": None}
    text = []
    for w in words:
        m = re.fullmatch(r"(minutes|bugs)=(\d+(?:\.\d+)?)", w)
        if m:
            n = float(m.group(2))
            rec[m.group(1)] = int(n) if n.is_integer() else n
        elif w.startswith("text="):
            text.append(w[5:])
        else:
            text.append(w)
    rec["text"] = " ".join(text).strip() or None
    if rec["minutes"] is None and rec["bugs"] is None and rec["text"] is None:
        raise Refused("note needs minutes=N, bugs=N or some text")
    with open(os.path.join(d, "notes.jsonl"), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return it, rec


def tested(ctx, ref, words):
    """The user tried the built task: `works [text]` or `bugs <n> [text]` (also `minutes=N`). Recorded on the task
    (`tested`, what the day page's "test it" step reads) and in notes.jsonl (for `report`). Returns (task, record,
    what comes next: "make PR" in a project with pull requests, "merge" without, "fix" after bugs)."""
    d, it = find_task(ctx, ref)
    words = list(words)
    if not words or words[0].lower() not in ("works", "ok", "bugs"):
        raise Refused("tested needs `works [text]` or `bugs <n> [text]`")
    head = words.pop(0).lower()
    bugs = 0
    if head == "bugs":
        if not words or not words[0].isdigit():
            raise Refused("tested bugs needs how many: `bugs 2 <what>`")
        bugs = int(words.pop(0))
    minutes = None
    rest = []
    for w in words:
        m = re.fullmatch(r"minutes=(\d+(?:\.\d+)?)", w)
        if m:
            minutes = float(m.group(1))
            minutes = int(minutes) if minutes.is_integer() else minutes
        else:
            rest.append(w)
    text = " ".join(rest).strip() or None
    rec = {"at": ts(), "result": "bugs" if bugs else "works", "bugs": bugs, "text": text,
           "stage": it.get("stage"), "head": (it.get("resources") or {}).get("head_sha")}
    h0_tlife.set_field(d, "tested", rec, user=True)
    note(ctx, it["id"], [f"bugs={bugs}"] + ([f"minutes={minutes}"] if minutes is not None else [])
         + ([f"text=tested: {text}"] if text else ["tested"]))
    nxt = "fix" if bugs else ("make PR" if h0_tbase.uses_prs(ctx) else "merge")
    return it, rec, nxt


def answer(ctx, ref, words, today=None):
    """Writes the user's answer to one open question of a task; returns (task, question id, lines to say)."""
    d, it = find_task(ctx, ref)
    words = list(words)
    want = None
    if words and re.fullmatch(r"(?i)q-?\d+", words[0]):
        want = "Q-" + re.sub(r"\D", "", words.pop(0))
    if not words:
        raise Refused("answer needs ok, a letter or some words")
    opened = open_questions(d)
    pick = [q for q in opened if q[0] == want] if want else opened
    if len(pick) != 1:
        ids = ", ".join(q[0] or q[1] for q in opened) or "none"
        raise Refused(f"{'no open question ' + want if want else 'name the question'} (open: {ids})")
    qid, head, body, kind = pick[0]
    rec = letter(q_field(body, "recommended")) or "A"
    token, rest = words[0], " ".join(words[1:])
    options = {m.group(1) for m in OPTION.finditer(body)}
    picked = token.upper() if re.fullmatch(r"[A-Za-z]", token) and (not options or token.upper() in options) else None
    choice = rec if token.lower() == "ok" else picked
    stamp = f"(user, {today or datetime.date.today().isoformat()})"
    text = f"{choice} {stamp}" + (f" {rest}" if rest else "") if choice else f"other: {' '.join(words)} {stamp}"
    say = [f"{short(it)} {qid}: {choice or 'other'}"]
    if kind == "provisional" and choice != rec:
        sha = q_field(body, "commit")
        h0_tlife.add_redo(d, qid, choice or f"other: {' '.join(words)}", sha)
        text += f"; redo: the next run reverts {sha or 'its commit'} and applies it"
        say.append(f"the next run reverts {sha or 'the provisional commit'} and applies {choice or 'your answer'} first")
    elif kind == "provisional":
        say.append("kept as built")
    path = os.path.join(d, "questions.md")
    with questions_locked(d):
        with open(path, encoding="utf-8") as f:
            full = f.read()
        m = next(m for m in re.finditer(r"^#{2,3} ([^\n]*)\n(.*?)(?=^#{2,3} |\Z)", full, re.M | re.S)
                 if m.group(1).strip() == head and not h0_tbase.settled(m.group(2)))
        sec = m.group(2)
        sec, n = re.subn(r"^Answer:.*$" if kind == "provisional" else r"^Answer:[ \t]*$", lambda _: f"Answer: {text}",
                         sec, count=1, flags=re.M)
        if not n:
            sec = sec.rstrip("\n") + f"\nAnswer: {text}\n" + ("\n" if m.end() < len(full) else "")
        if q_field(body, "escalation") == "lean" and choice in ("A", "B") and not q_field(body, "raise"):
            cfg = load_config(ctx)
            extra = estimate(cfg, samples(ctx), it["kind"], "self-check", "full")[1]
            sec = re.sub(r"^Answer:", f"raise: {extra}\nAnswer:", sec, count=1, flags=re.M)
            say.append(f"its usage limit grows by {fmt_tokens(extra)} tokens for the deeper review")
        h0_roadmap.write_text(path, full[:m.start(2)] + sec + full[m.end(2):])
    rec_line = {"stage": (q_field(body, "stage") or "").split(",")[0] or None, "category": "other",
                "recommended": rec, "chosen": choice or "other", "question": head, "run": None, "at": ts()}
    with open(os.path.join(d, "decisions.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec_line, ensure_ascii=False) + "\n")
    if (BUDGET_Q in head or LIMIT_Q in head) and choice != "B":
        say.append("stays paused: /h0-build it to go on with you, or `h0-queue remove` it")
    elif kind == "yes" and it["status"] == "blocked:question" and \
            not any(k == "yes" for *_, k in open_questions(d)):
        h0_tlife.unblock(d)
        say.append("unblocked; its stage reruns with the answer at the next run")
    return it, qid, say
