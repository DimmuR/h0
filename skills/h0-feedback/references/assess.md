# h0-feedback: 2. Assess

Part of `h0-feedback/SKILL.md` ("2. Assess"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

The assessor (lean: the `decide` session itself; full: one subagent, h0-build's COMMON block,
role "assessor"), following h0-disbelieve's evidence
rules (`$H0/skills/h0-disbelieve/references/stance.md`) (a command and its output; a test red on `HEAD_SHA` and green with a discarded fix;
the code read is not evidence for behaviour). Input: the PR snapshot (all review threads,
review bodies with asks, conversation comments), `task.md`, the worktree.

For each **open** thread (and each ask in a review body), one row in `TASK_DIR/feedback.md`.
A review body or comment that asks nothing ("Works great. Let's merge.", thanks, praise) is no
row; one with a nit or a question is. **Nothing to answer** (no row left, no red CI): write no
rows, and `decide` writes `decisions.md` as one line, at its start, `NOTHING TO ANSWER: <why, one
sentence>`, `questions.md` "None this round", and ends `done`: the round closes there, with no
fix, self-check, replies or post bundle, and the PR stays as GitHub has it (approved: ready to
merge). The row format:

`thread-n | reviewer | where (path:line) | claim, in one sentence | verdict (valid / invalid /
partly / question / taste) | evidence (probe or test path, output) | whose | from | impact | class |
shapes | fit | history | proposed action | trial | size`

- `whose` and `from`: exactly as h0-review's `references/triage.md` step 4 defines them (new
  or worse, core, side promise, not promised; the earlier fix that brought the code), from a
  run on the PR's base, not from the reviewer's words. They set the recommended action:
  new, worse or core → FIX or FIX-OTHER (ARGUE only when the claim is false); side promise →
  FIX, or DEFER and narrow the promise (the PR body line that changes, the issue to open);
  not promised → DEFER (develop has it too; FIX only when the user picks it and its trial is
  small). A `from` fix that drew two or more major threads this round is named, with undoing
  or narrowing it as an option.
- `impact`: how often it hits (the conditions, not "rare") and the worst outcome per area
  (data, security, usability, performance), probed past the reviewer's example: the opposite
  case, the other copy or entry path, what else relies on the broken thing (a filter, a public
  link). The reviewer's "non-blocking" or "pre-existing" is not an impact. A side promise
  or not promised row adds the impact line of `$H0/templates/impact.md`.
- `class`: the rule or pattern this thread is one instance of, and every other instance:
  grep (or ast-grep) the feature area, base-branch code included. The reviewer's examples
  are a sample, not the list. A class whose instances are input shapes no list can close
  (h0-build's decisions.md rule 5, "Open class") is marked `open class`: its `shapes` are
  the three ways that rule names, and decide asks the user, never settles it alone.
- `shapes`: at least 2 code shapes for the fix, one that removes the construct the reviewer
  objected to (not only its symptom), each with its rough size. ARGUE only when no shape
  removes the objection.
- `fit`: would the asked fix import feature code into shared/core code, put a call in the
  wrong layer, add a second copy of a rule, or cost more than the risk (likelihood ×
  impact)? Any yes → FIX-OTHER (the shape that avoids it), ARGUE or a question for the user, never FIX
  as asked.
- `trial`: the proposed shape of a behaviour fix applied and discarded: red on `HEAD_SHA`,
  green with it, the suites it touches, its size in lines (measured, not guessed), and the
  cases it was run on. Not trialled: say why and mark its size as an estimate.
- `history`: for a thread asking to merge or remove duplicates or a mechanism, `git log -L`
  / `git blame` on both sides and the ADRs: why it is there, what fails without it, and the
  project's existing mechanism that covers that (grep for it).

Proposed actions: **FIX** (as asked), **FIX-OTHER** (a different fix, which), **ARGUE**
(counter-evidence), **ASK** (what to ask the reviewer), **DEFER** (to which ticket),
**ACCEPT** (no code, no ticket: the decision policy's "Accept the risk" rule, its conditions
in `impact` and `shapes`; a reviewer's edge-case label is checked, not trusted). Every
risk a row names comes with the shape that removes it, or `no code removes it: <why>`.
"Explain it in the reply" is never a proposed action. Related
threads are grouped (`thread-3, thread-7: same root cause`). **Resolved** threads: one line each,
whether the fix still holds on `HEAD_SHA` (a regression is an open row).

## Escapes (after the rows)

Every reviewer comment h0's own review let through teaches it, with no one to remember a
calibration and no approval to wait for: review rules go in and out on data. Skip this, with
one line in `escapes.md` saying why, when the change had no h0 review (no `self-check/` in
`CHANGE_DIR` or its earlier feedback tasks).

Rows with verdict `valid` or `partly` are the candidates. One subagent (as
`$H0/skills/h0-calibrate/SKILL.md` **misses** says: model, read-only, at most 8 threads
a call) gets those rows with their threads, the h0 reviews the reviewer saw the result of
(the `ledger.md` and the last round's `pr-comments.md` and triage of the change and of its
earlier feedback tasks) and `<ctx>/project/review-rules/`. Per thread: `caught` (naming
the row, nothing more), or escaped with the **misses** fields (cause, evidence, fix, test)
and, when a rule's trigger or a lesson covers it, that rule's or lesson's id. A reviewer weighing a
choice h0 made on purpose and probed (worth it here or not) is `taste`: normal review, no
rule, no miss; the same call can go the other way on the next PR. It is still a data point
for h0's sense of what is worth doing: one line in `<ctx>/project/worth-calls.jsonl`,
`{"date", "pr", "thread", "what", "h0": "did|skipped", "reviewer": "not worth|needed"}`
(h0 built more than the reviewer wanted, or left out what they wanted).

Then, in this session (`$R` = `python3 -I "$H0/scripts/h0-rules.py"`, source
`pr<n> thread-<n> (<feedback id>)`):
- a rule or lesson covered it: `$R miss "$CTX" RR-xxxx|LS-xxxx`; on its first miss, `$R rewrite`
  it so it would have caught this (same shape); the second removes it;
- a new review-rule fix: `$R add "$CTX"` on trial, into the topic file the router would load
  for such a diff, `--why` the threads it would have caught;
- a lesson, check, skill step or access: `RUN_DIR/outbox/notes.jsonl` as **misses** says.

Write `TASK_DIR/escapes.md`: one line per candidate (`thread-n | caught (row) / escaped |
cause | what changed: RR-xxxx added / rewritten / removed, or the outbox entry`).
