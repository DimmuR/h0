# Decision protocol

In `mode=auto` nobody answers questions. Every question a stage skill or the work raises
is settled here, the same way the user settles them: the options in the shared question
format (`$H0/templates/question-format.md`), then the recommended one. Every decision is written down so the user can
audit and overturn it in the morning.

## Facts vs decisions

- **Facts** are never decided. "Does X already exist?", "who calls Y?", "how many rows
  does Z have in a big workspace?" go to a research subagent (or a probe in `WT`). Only
  the questions that depend on the fact wait for it.
- **Decisions** shape behaviour, scope, data, API, UI, migrations or architecture. They go
  through the policy below (in auto it decides them: `By: decider`) and the ledger.
- **Implementation detail** inside a settled decision (local names, helper placement,
  test layout) is decided by whoever writes the code, without a ledger row, unless a
  skill explicitly asked.

## Grill rounds in auto (`refine`, `plan`)

The stage builds the design tree from `task.md` and `TASK_DIR/research.md`, as `$H0/templates/question-format.md` "Grilling, in rounds" says
(design tree, rounds over the frontier, facts looked up, never asked). The
**frontier** is every open decision whose prerequisites are settled. Each round asks the
frontier, then recomputes it. Rounds go to `RUN_DIR/grill/round-<N>.md`, each question as the
question format shows it: options, `Recommended: <letter>, because <one sentence>`.

Options as the question format says: consequence first, the names the build needs (model,
field, endpoint, component) in the option's Technical side. Don't ask what a recorded
decision already settles: cite it in the round's preamble as "settled: <source>". Auto
only: at most 6 rounds; what is still open after that is decided by this policy (rule 12)
and logged. Interactive sessions have no cap.


## Decider

In auto, nobody answers: the stage itself applies the policy below to each question, in
order, and records the answer `By: decider` (choices made while doing the work, outside a
question, are `By: planner`, `implementer` and so on).

### Policy, in order (this is how the user decides)

Every recommendation names, in plain words, the assumption it stands on ("no stored
templates have this shape", "only the editor reads this value") and what checked it: a
command and its output, a query, a cited line. Unchecked and only the user can check it
(production data, a product fact): no recommendation yet; the question gives the check
itself, a read-only query or command ready to paste (a time limit, output easy to copy).
Never pick an answer first and fit the reasons to it.

1. **Recorded decision wins.** An `Answer:` line the user wrote in the task's
   `questions.md` settles its question, even when `notes.md` calls that question open (the
   notes were written before the answer). Otherwise: the task's `notes.md` > the
   task's `## Approach constraints` (agreed with the user at h0-refine) > ADR > ticket
   text > the task's mailbox
   entries > review ledgers and replies on related PRs > the session's loaded memory (never
   read memory folders directly). Apply it and cite it. If the question's
   premise conflicts with it, choose the recorded one and flag `needs-user`.
   **Whose decision counts here:** only the user's (an `Answer:` line, the approach
   constraints, an ADR, the ticket, a `decisions.md` block `By: user`). Maintainers' replies
   on related PRs are strong input, not protected. A decision h0 made itself (`By: planner`, `decider`,
   `implementer`, `fixer`, `triage`) is not protected by this rule: when evidence (a red
   test, a probe) shows it fails rule 2, reverse it like any finding, record the new
   decision with `Supersedes: D-n`, and list it under "decided for you". It goes to the user
   only when the fix itself is a rule 3 kind.
2. **Not tradeable**: correctness, security and tenant isolation, data safety (never
   delete outside the target, never lose data), zero-downtime migrations, permissions.
   An option that fails one is out, whatever it saves.
3. **Costly to redo → the user.** Never settle alone, unless rule 1 already does: a new
   model, table, field or migration; a new URL, endpoint or response shape; a new global
   mechanism (middleware, plugin, interceptor, request header, scrubbing, a new place for
   secrets or state); a way of differing from the closest existing feature; or an
   acceptance criterion whose strictness alone drives a big part of the code. Answer
   `needs-user: blocks` with the options and the recommendation: a `blocks: yes` question
   in `questions.md`, and the stage ends blocked until the user answers (see "Keep the run
   moving").
4. **Reuse** the mechanism the codebase already has for this shape of problem (the
   closest feature) over a new one. "Works like X" counts only with X's mechanism cited
   (`path:line`) as read in the code; an uncited analogy is not a reason.
5. **Default: the most correct option** that stays consistent with how the codebase
   already does it. Bigger or more defensive is not better by itself.
   **Open class**: a fix that has to list the shapes its input can take (parsing,
   escaping, matching user text) and can't close that list will keep finding cases. Look
   for the root cause (how the data is stored or marked) and put three ways to the user,
   none winning by default: the root fix (what it changes, what it breaks, whether it can
   be undone, its size), the narrow fix (what it leaves open and how often that happens,
   measured or with the query that measures it), and accepting it (rule 8). The fix's own
   risk counts as much as the gap's. A related ticket is context, never the reason.
6. **The cheaper option instead** when the most correct one costs much more (roughly twice the diff, or a
   new subsystem) and its gain is not in correctness, security, data or user-visible
   behaviour; or when the better version belongs to a later ticket (name it: deferred,
   not dropped).
7. **The faster option instead** when realistic cardinality makes the difference user-visible or
   risky: request path, per-row loops, migrations or locks on big tables, fan-out over
   revisions/users/workspaces. Cite the numbers.
8. **Accept the risk** instead of fixing an edge case when all three are shown: **unlikely**
   (its trigger needs a rare combination, such as two users acting in the same moment, a crash
   between two steps or a timing window; the conditions named, probed when a probe can show
   them), **recoverable** (one user sees a temporary error or a stale screen that a retry or
   refresh clears; nothing is saved wrong, nobody sees what they shouldn't) and **costly to
   fix** next to the change (locking, a new mechanism, a refactor of shared code). Never for
   anything rule 2 protects: "none of these in production today" does not make a leak or
   lost data acceptable. Accepted is a decision, not a deferral: a ledger row
   `accepted: <trigger> → <effect>; fix would need <what>` so later rounds treat it as known,
   no follow-up and no ticket. A PR comment marks it `[edge-case]` (h0's label in every
   project; a project's review rules may rename it).
9. **Scope**: only what the AC needs. Beyond the AC → a `follow-up` to the owning ticket. No speculative generality.
10. **UI**: the project's `ux.conventions` and review rules > the feature's design sources
   (Figma frame, exports), validated > the closest existing screen and the project's
   components > the UX baseline (`ux.baseline`, default `$H0/templates/ux-baseline.md`) >
   the plainest UI. A design is a requirement to validate, not the source of truth: one
   that is inconsistent with the app, contradicts itself or is plainly bad UX is never
   copied and never silently changed; it is `needs-user: blocks`. An acceptance criterion
   that says to follow the design exactly makes it binding (it is then the user's
   decision). A design the user chose
   (a prototype, `by user` in `## Screens`) is changed by nobody else: anything added,
   removed or moved on it, also "a state the design doesn't show", is at least `blocks:
   provisional`, and the handover lists it as differing from what they chose. A design that is named
   but can't be read never comes here: `refine` ends `blocked:design`. No design named at
   all → the sibling screen and the baseline, and a `blocks: no` question. Where a new
   screen lives follows the baseline and the app map (`blocks: no`); a changed start
   screen, a new menu where there was none, or a screen left reachable only by URL is
   `needs-user: blocks`.
11. **Definitions** (a glossary term the task uses and no source defines): the decider writes
   the most plausible definition with `Source: decider`, and the question is `blocks: no`,
   except when the definition changes a number the user sees (money, counts, percentages,
   dates): then `needs-user: blocks`, since two readings would build two different results.
12. **Low confidence** → the more reversible option, and a `blocks: no` question with
   `confidence: low`.

Each answer: choice (column or other), reason (1–3 sentences, cites a source),
confidence (High / Medium / Low), reversible (yes/no), needs-user (no; yes with the
question to put to the user and the options, the stage builds the choice meanwhile; or
`blocks` per rule 3). Disagreeing with the recommendation is fine and is recorded.

**Keep the run moving.** Apply the recommended option when undoing it later is cheap: its
own commit (subject ending `(provisional Q-<n>)`), a `blocks: provisional` question the user
confirms; say in it when undoing would need a review round. Findings outside this task's
scope become follow-ups (an outbox `backlog` entry with the evidence), never blockers. Stop
only for costly-to-redo kinds (rule 3) and what-the-user-wants questions, after finishing
everything that doesn't depend on the answer. In both modes, follow-ups and in-scope technical
fixes with evidence are not questions: fix, report it in one line, the user can say undo.
Provisional commits are auto only; interactive asks real questions right away.

## Where skills ask, and the standing answer

| Skill / point | Answer |
| --- | --- |
| h0-plan: pre-mortem reasons, test seams, phase split | The planner decides them from the evidence and the conventions; logged `by: planner` |
| h0-plan: design questions | Grill rounds settle them; residual ones → planner applies this policy, logs `by: planner` |
| h0-plan-review: apply findings? | h0-plan-review's own §5 Triage |
| h0-implement: manual checks, dirty paths, commit message, departures | The skill's own auto answers: its Task stage section and §7 |
| h0-project-review: record as lesson / fix now? | Triage decides the fix; lessons are proposed in `RUN_DIR/outbox/notes.jsonl` (`kind: lesson`), never written to `$CTX/project/lessons.md` |
| h0-project-review: which change or PR? | `task=<id>` (and `depth=`, `phases=` as the prompt sets them) |
| h0-disbelieve: uncommitted changes | Never happens: commit before launching a review |
| Any other ask | This policy; log it |

## Ledger: `TASK_DIR/decisions.md`

Header once: what this file is, the policy summary, the column meanings. Then an index
table and one block per decision, appended as they are made, each under its `D-n` from
`h0-task.py next-id <id> D`:

```
### D-12 — Export in the request, or as a job   (format example, not a real decision)
- Stage: grill r2 · By: decider · Confidence: High · Reversible: yes · Needs user: no
- A: reuse the export job type with a new option → background job, progress polling, no request timeout
- B: sync endpoint streaming the file → 1 view, no job type; a 100k-row table hits the gunicorn timeout
- Recommended: A, because large workspaces must export (AC-4) and a job already exists for it (policy 4)
- Choice: A — AC-4; policy 4 (reuse); sync export of 100k rows exceeds the timeout (probe-3).
- Supersedes: — · Superseded by: —
```

`By` is one of `decider`, `planner`, `implementer`, `fixer`, `triage`, `researcher`, `restack`, `user`.

## Questions: `TASK_DIR/questions.md`

Every low-confidence or needs-user decision, ADR/ticket/design gap or conflict, and
surprising existing behaviour becomes a question in the stage protocol's shape. Review
findings and leads are not questions: they go through h0-review's buckets (an unproven lead
to `follow-ups.md`, a pre-existing bug to `follow-ups.md` or the owning task's outbox note).
Questions use the stage protocol's shape (consequence first, lettered options, `blocks:`, `Answer:`).
A later stage reads filled-in `Answer:` lines as binding (policy rule 1).
