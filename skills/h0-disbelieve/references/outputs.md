# Outputs

Hand back in `<out>` (as a subagent: see "Run as a subagent" in SKILL.md):

- `review-tests.patch` — the tests, additive only; `logs/red-head.txt`,
  `logs/green-fix.txt` (with the discarded fix's diff at the top), and the
  probe outputs under `probes/`.
- `report.md` — one sentence per finding — *when ⟨this happens⟩, ⟨the code
  does⟩; ⟨what persists⟩, and ⟨who⟩ is told* — with its fix pointing at a
  test; the comment ledger if this is a re-review; verdicts on the PR's own
  test plan; what you did not test; the "Unreachable survivors" lines; and a
  "Not checked" list: each item of `checks.md` that applied to this change but was
  skipped or cut short (an entry point not walked, a size not measured), with why, one line each.
- `pr-comments.md` — ready to post as **inline comments only** (no overall
  review body), one per finding, each headed by the line
  `### <path> L<line> (<id>)` (`L<a>-<b>` for a range), the line on the head
  commit inside a diff hunk; the body follows unquoted. h0-desk reads only this
  heading.
  Written for the PR author, not for you: plain prose, no bold kind labels,
  no `<details>` folds, no mutation names, no "red on head", and never
  refer to the review tests or a patch — the author doesn't have them.
  Order: behaviour problems first, then missing tests, then divergence and
  improvements. Each says what should be true, never how to get there: the
  problem (what goes wrong, for whom), its root cause (the mechanism at
  `path:line`, not where the symptom shows), why it belongs to this PR, what
  happens if it is left, and the expected behaviour, observable, so the author
  can check their own fix. One sentence may carry two of these. No `Potential
  fix`, no `suggestion` blocks, no code to paste: a ready fix gets applied as
  written to please the reviewer, without asking whether it hits the cause or
  what else it changes. Two shapes:

  Real behaviour problem (regression, wrong data, residual gap) — no tag;
  the discussion decides what blocks:

  ```
  The deadline doesn't cover the search scheduling step: if that step stalls
  on a lock, the task runs past the soft budget into the hard kill and the run
  lock stays held until TTL, the case this PR sets out to fix.

  The cause: after an account's bulk import commits,
  `SearchIndex.refresh_changed` lazy-loads `note.notebook` per note outside
  any transaction, so `_statement_deadline` never sees that query.

  Repro: after commit, another connection holds `LOCK TABLE notes_notebook
  IN ACCESS EXCLUSIVE MODE` for 8s; soft limit set to leave a 4s budget. The
  task finishes at 8.01s instead of stopping at the deadline.

  Expected: the task stops at the deadline whichever step it is in, and a test
  covers a lock held after commit.
  ```

  An edge case whose risk is accepted (h0-build's decision policy, "Accept the risk")
  starts with `[edge-case]` (a project's review rules may rename it): the trigger, what
  the user sees, what a fix would need, and that the thread can be resolved.
  Everything else — a reachable guard no test sees (say the trigger), divergence,
  improvement — starts with `[non-blocking]`. Unreachable survivors are never posted. Missing tests
  are a question, not a verdict:

  ```
  [non-blocking]
  Can we add a test case for the scenario when a stricter caller
  `statement_timeout` cancels a statement well before our deadline? The loop
  should re-raise and continue with the next workspace; removing the
  `deadline - now < 1` check keeps all tests green.
  ```

  Improvements and divergence: one statement, one evidence paragraph with
  the measured numbers, then `Expected: …`, what should hold instead.
