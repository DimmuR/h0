"""What stages cost: usual cost from measured runs, stage budgets, the task's usage limit, expected usage, run caps."""

import contextlib
import os
import re

import h0_tbase
from h0_qbase import DEFAULT_CONFIG, base_of, fmt_tokens, jsonl, model_of, p75, stage_conf
from h0_qquestions import letter, q_field, q_sections, write_question

BUDGET_Q = "This stage reached its token budget"
LIMIT_Q = "This task reached its usage limit"


def comparable(cfg, rows, kind, base, lane):
    """The runs a stage is compared with: same kind and stage, the same model and lane when there are enough
    (lanes compared as the ladder runs them, so an old or missing lane counts as lean)."""
    mine = [r for r in rows if r.get("kind") == kind and base_of(r.get("stage", "")) == base]
    model = model_of(cfg, kind, base)
    same = [r for r in mine if r.get("model", DEFAULT_CONFIG["model"]) == model]
    mine = same if len(same) >= cfg["min_samples"] else mine
    want = h0_tbase.norm_lane(kind, lane)
    laned = [r for r in mine if h0_tbase.norm_lane(kind, r.get("lane")) == want]
    return laned if len(laned) >= cfg["min_samples"] else mine


def usual_cost(cfg, rows, task, ladder):
    """Per stage of the ladder, what one run of it usually uses: {"tokens": p75, "samples": n} from other
    tasks' finished runs, or None until min_samples runs have a token count."""
    others = [r for r in rows if r.get("task") != task["id"] and r.get("outcome") == "done" and r.get("tokens")]
    out = {}
    for base in ladder:
        use = comparable(cfg, others, task["kind"], base, task.get("lane"))
        out[base] = ({"tokens": p75([r["tokens"] for r in use]), "samples": len(use)}
                     if len(use) >= cfg["min_samples"] else None)
    return out


def estimate(cfg, rows, kind, base, lane):
    """(minutes, tokens, source) one run of the stage usually takes: the p75 of comparable runs, or the
    stage's configured defaults (source "default") until there are min_samples of them."""
    conf = stage_conf(cfg, kind, base)
    use = comparable(cfg, rows, kind, base, lane)
    if len(use) < cfg["min_samples"]:
        return conf["minutes"], conf["tokens"], "default"
    toks = [r["tokens"] for r in use if r.get("tokens")]
    tokens = p75(toks) if len(toks) >= cfg["min_samples"] else conf["tokens"]
    return p75([r["minutes"] for r in use]), tokens, f"p75 of {len(use)}"


def since_rewind(task, base):
    """When the task last went back to or before this stage (its runs before that don't count), else ""."""
    kind, at = task["kind"], ""
    for h in task.get("history") or []:
        if h.get("outcome") == "rewound":
            with contextlib.suppress(h0_tbase.Refused, ValueError):
                if h0_tbase.order(kind, h["stage"])[0] <= h0_tbase.order_list(kind).index(base):
                    at = max(at, h.get("start") or "")
    return at


def usual_stage(cfg, rows, task, base):
    """What the whole stage (all its runs) usually costs one task: {"tokens": p75, "samples": tasks} over
    other tasks that finished it (same model and lane when there are enough), or None until min_samples."""
    others = [r for r in rows if r.get("task") and r.get("task") != task["id"]]
    use = comparable(cfg, others, task["kind"], base, task.get("lane"))
    finished = {r["task"] for r in use if r.get("outcome") == "done"}
    totals = {}
    for r in use:
        if r["task"] in finished:
            totals[r["task"]] = totals.get(r["task"], 0) + (r.get("tokens") or 0)
    vals = [v for v in totals.values() if v]
    return {"tokens": p75(vals), "samples": len(vals)} if len(vals) >= cfg["min_samples"] else None


def budget_raises(d, base):
    """Tokens the user added to this stage's budget: each budget question for it answered B."""
    total = 0
    for head, body in q_sections(h0_tbase.read(d, "questions.md")):
        add = q_field(body, "raise")
        if (BUDGET_Q in head and q_field(body, "budget-stage") == base and add and add.isdigit()
                and letter(q_field(body, "answer") or "") == "B"):
            total += int(add)
    return total


def stage_budget(ctx, cfg, task, base, rows=None, d=None):
    """{"usual": usual_stage or None, "spent": tokens of this stage since the last rewind to it,
    "budget": where it stops (None until measured), "left", "raised": tokens the user allowed on top}."""
    rows = rows if rows is not None else jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    d = d or h0_tbase.task_dir(ctx, task["id"])
    after = since_rewind(task, base)
    spent = sum(r.get("tokens") or 0 for r in rows if r.get("task") == task["id"]
                and base_of(r.get("stage", "")) == base and (r.get("start") or "") >= after)
    u = usual_stage(cfg, rows, task, base)
    raised = budget_raises(d, base)
    if not u:
        return {"usual": None, "spent": spent, "budget": None, "left": None, "raised": raised}
    budget = int(max(cfg["stage_ratio"] * u["tokens"], u["tokens"] + cfg["stage_min_extra"])) + raised
    return {"usual": u, "spent": spent, "budget": budget, "left": budget - spent, "raised": raised}


def budget_pause(ctx, cfg, d, task, stage, run=None):
    """Blocks the task with a question when its stage used its budget; returns the question id or None."""
    base = base_of(stage)
    if any(BUDGET_Q in h and not h0_tbase.answered(b) for h, b in q_sections(h0_tbase.read(d, "questions.md"))):
        return None
    b = stage_budget(ctx, cfg, task, base, d=d)
    if b["budget"] is None or b["left"] > 0:
        return None
    u = b["usual"]
    qid = h0_tbase.next_id(d, "Q")
    x = b["spent"] / u["tokens"]
    text = (f"\n## {qid} {BUDGET_Q}: {base} used {fmt_tokens(b['spent'])}, {x:.1f}× what it usually takes\n\n"
            f"blocks: yes\nrecommended: A\nconfidence: medium\nstage: {stage}" + (f", run {run}" if run else "") +
            f"\nbudget-stage: {base}\nraise: {u['tokens']}\n\n"
            f"In this task {base} used {fmt_tokens(b['spent'])} tokens; a whole {base} usually takes "
            f"{fmt_tokens(u['tokens'])} (p75 of {u['samples']} other {task['kind']} tasks), so the queue stops it at "
            f"{fmt_tokens(b['budget'])}. A stage this far past usual is often fixing its own fixes: look before it "
            f"spends more.\n\n"
            f"- **A** (recommended): stop here and look (its report, ledger, questions) → the queue leaves it; "
            f"/h0-build it with you, or `h0-queue remove` it\n"
            f"- **B**: allow {fmt_tokens(u['tokens'])} more for {base} → it runs again\n\nAnswer:\n")
    write_question(d, text, qid)
    return qid


def week_pct(tokens, cfg):
    """" ≈ 1.6% of the weekly limit" when this machine has a measured `tokens_per_pct`, else "":
    how many tokens make 1% depends on the model and the plan, so h0 never assumes one."""
    tpp = cfg.get("tokens_per_pct")
    return f" ≈ {tokens / tpp:.1f}% of the weekly limit" if tpp and tokens is not None else ""


def cap_tokens(run_dir):
    """(final tokens, last tokens-used reading) from a run's cap.log; None for what the log doesn't hold."""
    final = used = None
    path = os.path.join(run_dir, "cap.log")
    if os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                if "final in" in ln:
                    nums = dict(re.findall(r"(in|write|out) (\d+)", ln))
                    final = sum(int(nums.get(k, 0)) for k in ("in", "write", "out"))
                m = re.search(r"used (\d+) of", ln)
                if m:
                    used = int(m.group(1))
    return final, used


def limit_raises(d):
    """Tokens the user added to the task's limit: each answered "raise" (B) of a limit question, and a
    lean escalation answered A or B (a full review, or the full lane) adds what it says it adds."""
    total = 0
    for head, body in q_sections(h0_tbase.read(d, "questions.md")):
        if not h0_tbase.answered(body):
            continue
        ans = letter(q_field(body, "answer") or "")
        add = q_field(body, "raise")
        if add and add.isdigit() and ((LIMIT_Q in head and ans == "B") or
                                       (q_field(body, "escalation") == "lean" and ans in ("A", "B"))):
            total += int(add)
    return total


def task_spent(ctx, task_id, rows=None, since=None):
    """Tokens the task's runs used; with `since` (the task's created time), only its own runs, not those of an
    earlier task that had the same id."""
    rows = rows if rows is not None else jsonl(os.path.join(ctx, "metrics", "stage-runs.jsonl"))
    return sum(r.get("tokens") or 0 for r in rows
               if r.get("task") == task_id and (r.get("start") or "") >= (since or "")[:19])


def limit_left(ctx, cfg, task):
    """Tokens the task may still use under its explicit limit (never below 0), else None (no explicit limit)."""
    lim = (task.get("limit") or {}).get("tokens")
    if not lim:
        return None
    d = h0_tbase.task_dir(ctx, task["id"])
    return max(0, lim + limit_raises(d) - task_spent(ctx, task["id"], since=task.get("created")))


def limit_pause(ctx, cfg, d, task, stage, run):
    """Blocks the task with a question when it reached its set limit (or its stage its budget); returns
    (question id, "set" | "stage") or (None, None)."""
    left = limit_left(ctx, cfg, task) if (task.get("limit") or {}).get("tokens") else None
    if left is not None and left <= 0:
        if any(LIMIT_Q in h and not h0_tbase.answered(b) for h, b in q_sections(h0_tbase.read(d, "questions.md"))):
            return None, None
        lim = task["limit"]["tokens"] + limit_raises(d)
        spent = task_spent(ctx, task["id"], since=task.get("created"))
        raise_by = max(lim // 2, 500_000)
        qid = h0_tbase.next_id(d, "Q")
        text = (f"\n## {qid} {LIMIT_Q}: {fmt_tokens(spent)} of {fmt_tokens(lim)} tokens\n\n"
                f"blocks: yes\nrecommended: A\nconfidence: medium\nstage: {stage}" + (f", run {run}" if run else "") +
                f"\nraise: {raise_by}\n\n"
                f"Up to {stage} it used {fmt_tokens(spent)} tokens, its limit is {fmt_tokens(lim)}.\n\n"
                f"- **A** (recommended): stop here and look (its report, ledger, questions) → the queue leaves it\n"
                f"- **B**: raise the limit by {fmt_tokens(raise_by)} → the next stage runs\n\nAnswer:\n")
        write_question(d, text, qid)
        return qid, "set"
    qid = budget_pause(ctx, cfg, d, task, stage, run)
    return (qid, "stage") if qid else (None, None)


def expected_usage(ctx, cfg, task, rows):
    """What the task's remaining stages usually use, from measured runs only: {"tokens": sum of the
    measured ones, "unmeasured": [stages with too few runs to say]}."""
    d = h0_tbase.task_dir(ctx, task["id"])
    try:
        nxt = h0_tbase.next_stages(task, d)
    except h0_tbase.Refused:
        return {"tokens": 0, "unmeasured": []}
    if not nxt:
        return {"tokens": 0, "unmeasured": []}
    kind = task["kind"]
    rungs = list(h0_tbase.task_ladder(task, d))
    first = base_of(nxt[0])
    target = base_of(task.get("target") or rungs[-1])
    if first not in rungs:
        return {"tokens": 0, "unmeasured": []}
    end = rungs.index(target) if target in rungs else len(rungs) - 1
    tokens, unmeasured = 0, []
    for base in rungs[rungs.index(first):end + 1]:
        _m, tok, src = estimate(cfg, rows, kind, base, task.get("lane"))
        if src == "default":
            unmeasured.append(base)
        else:
            tokens += tok
    return {"tokens": tokens, "unmeasured": unmeasured}


def usage_text(cfg, exp):
    """One line for the expected usage of a task's remaining stages, with the weekly share when measured."""
    if not exp["tokens"] and exp["unmeasured"]:
        return "usage not measured yet"
    tpp = cfg.get("tokens_per_pct")
    pct = f" ≈ {exp['tokens'] / tpp:.1f}% of the week" if tpp else ""
    more = f" + {len(exp['unmeasured'])} stages not measured yet" if exp["unmeasured"] else ""
    return f"~{fmt_tokens(exp['tokens'])} tokens{pct}{more}"


def run_cap(ctx, cfg, task, stage, d=None):
    """The token cap a run of this stage starts with: what is left of the stage's budget, else the config's
    per-run cap until the stage is measured; never more than what is left of the task's limit."""
    b = stage_budget(ctx, cfg, task, base_of(stage), d=d)
    cap = b["left"] if b["budget"] is not None else stage_conf(cfg, task["kind"], base_of(stage))["cap"] + b["raised"]
    left = limit_left(ctx, cfg, task)
    if left is not None:
        cap = min(cap, left)
    return max(1, cap)
