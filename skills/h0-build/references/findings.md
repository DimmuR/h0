# Findings shape

One shape for h0-project-review at `depth=checkpoint` (h0-plan-review, h0-disbelieve and
full-depth h0-project-review use their own templates, which carry the same fields). Triage ([reviews.md](reviews.md#triage--triagemd)) reads them all the same way.

## Report

```
# <Plan | Checkpoint K> review: <change id>

Verdict: <Approve | Approve with fixes | Rework | Incomplete> · <one line why>
Scope: <what was reviewed: plan at <sha>, phases 1..P at <sha>, snapshot or worktree>
Checked: <commands run with results, or "no runs (snapshot)">
Documents: <checkpoint: each document checked or skipped, the plan map and unplanned
changes, as h0-project-review's references/documents.md describes>

## Findings

| Id | Severity | Location | Finding | Needs run |
| --- | --- | --- | --- | --- |
| P-7 | major | `job_types.py:88` | second click starts a second job | no |

### P-7: second click starts a second job

- Evidence: what was read or run, and what it showed (command and output, or `file:line`
  and the path traced).
- Consequence: what goes wrong for whom, and when.
- Fix: the simplest correct shape that resolves it (not the smallest diff); options when there is a real choice
  (options, with the recommendation and its one-sentence reason).
- Resolved when: the observable check (a test that fails today, a command, a line in
  the plan).
```

## Rules

- **Id**: `P-n` (a problem, not confirmed yet), from `h0-task.py next-id <task id> P`
  (the caller names the task, or the folder outside a task). A finding that is the same as
  an earlier one keeps its id; triage gives a confirmed one its `B-n`.
- **Severity**: critical / major / minor (`$H0/skills/h0-disbelieve/references/severity.md`).
  Severity is the consequence, not the effort to fix.
- **Evidence or nothing**: a finding without evidence is a question; put it under
  `## Questions` with what would settle it.
- **Needs run**: `yes` when only running something can confirm it (snapshot reviews run
  nothing); the fixer runs it first and drops the row when it passes.
- **No fixes applied**: reviewers report; triage decides and a fixer changes code or plan.
- **Clean is a result**: no findings → say so in the verdict line; never pad with small stuff (severity.md: below minor is not a finding).
