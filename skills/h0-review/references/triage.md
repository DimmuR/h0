# h0-review: merging the findings

Part of `h0-review/SKILL.md` (§4 One report), kept here so the skill survives a context compaction. `OUT`, `RAW`, `TASK_DIR` and `$H0` mean what the skill says.

1. **Re-check** every finding yourself (re-run its probe, or read the `file:line` chain).
   Drop what you can't reproduce, as dismissed with that reason. Nothing in the report is
   "unverified": a row stands on a run (test, probe, log), or on a `file:line` chain you
   checked yourself, cited in its evidence. A suspicion you could not show either way is not a
   row: one line in `follow-ups.md` as a lead to check, saying what would prove it. A "no test covers this"
   or surviving-mutant finding without a named trigger (actor, entry point, input or
   state) is dismissed: no trigger. Re-checking a probe means its setup too: a major or
   critical row whose state was built through an internal step, not the actor's entry point,
   is re-run through that entry point first; if the state can't be reached that way, it is
   dismissed (unreachable state).
2. **De-duplicate**: one row per mechanism. Two reviewers on the same cause at nearby lines
   are one row with both sources; the higher severity wins, and the evidence of both is
   kept.
3. **Severity** by `$H0/skills/h0-disbelieve/references/severity.md`; a test-only row is
   never critical (major on a risk path, else minor), as in h0-build's triage.
4. **Whose is it.** AI finds far more than one PR should carry; this step keeps fixes scoped
   without hiding anything. Each row gets two fields:
   - `whose`, from a run on the base (a facts base run, the same probe on `-dis-base`, or
     `git blame` older than the base; a row you can't place is `new`):
     - **new**: this change's own code behaves wrong (a crash, a regression for anyone, a
       query that grows, a broken guard, a second owner); the base has no such code or behaves
       right. Also **worse**: the base has it, this change makes it hit more often or harder.
     - **core**: the base has it too, and it breaks what the change is for: what the linked
       issue asks (no issue: the PR title), or an AC of the task.
     - **side promise**: the base has it too, and it breaks something the PR says it does on
       top of that (the PR body, a commit, a reply in an earlier round).
     - **not promised**: the base has it too, and nothing says this change covers it.
   - `from`: on a re-review, the earlier row whose fix brought this code (`B-n fix`), else
     empty.

   new, worse and core are this change's to fix. A side promise is the author's call: fix it,
   or narrow the promise (say in the PR body what stays as on develop) and open an issue.
   Not promised is a **follow-up**: reported, never asked for here. Every side promise and
   not promised row also gets the impact line of `$H0/templates/impact.md` (who can hit it,
   how often, how bad, undo, fix and review size, production errors). When an earlier fix has
   produced two or more major rows in this round, say so in the report ("Where this round's
   rows come from") and offer undoing or narrowing that fix as a real option, not only more
   fixes. Never only reported: a security hole, wrong saved data or a broken AC that is new,
   worse or core.
5. **Bucket** each row by `whose` and severity:

| bucket | when | goes to |
| --- | --- | --- |
| **patch** | new, worse or core: every critical and major; a minor one a user sees, or that breaks a project rule or lesson, in touched lines; a comment, docstring or name in touched lines that misleads (minor); a test-only row only when `$H0/skills/h0-build/references/tests.md` says the test earns a place | task: the fixer, this run. PR: a comment, blocking when critical or major, else `[non-blocking]` |
| **decision needed** | a side promise that doesn't hold (fix it or narrow the promise); or fixing it would reverse a decision the user made (an answered question, the approach constraints, an ADR, the ticket), or the AC or approach itself looks wrong, or it is a product call, or a patch row's fix failed after real effort | task: a question in `questions.md` (stage protocol shape) with the **recommended option** as A; auto sorts it by the decision policy's "Keep the run moving" (block, apply provisionally, or follow up). PR: a comment that asks which behaviour is wanted, the options (a side promise: fix, or narrow the PR body) and the one we'd pick, never the fix itself |
| **follow-up** | not promised (the base has it, nothing says this change covers it); in task mode also a minor outside the touched lines or invisible to users, or a later phase or another task owns it | task: as h0-build's reviews.md "Triage" says (`TASK_DIR/follow-ups.md`, the owning phase or task, an outbox note). PR: a `[non-blocking]` comment: the problem, that develop has it too, worth its own issue rather than more changes here; and the report's `## Follow-ups` |
| **accept** | new, and the decision policy's "Accept the risk" rule holds, each condition shown | task: ledger row `accepted: …`, not fixed. PR: an `[edge-case]` comment (as outputs.md says): trigger, what the user sees, fine to resolve |
| **dismissed** | false positive, can't reproduce, no trigger, below minor (severity.md), or already an open `ledger.md` row (accepted, follow-up, decision pending). A ledger row marked fixed whose bug shows again on this head is **patch** under its old `B-n` | the report only, each with **why** |

A finding that reverses a decision h0 made itself (`By: planner`, `decider`, `implementer`,
`fixer`) with evidence that it breaks correctness, security or data safety is **patch**, not
decision needed: fix it, record the new decision with `Supersedes: D-n` and list it under
"decided for you" (decision policy, rule 1), unless the fix is a costly-to-redo kind (rule 3).
A finding about the plan (a phase built the wrong thing on purpose) is decision needed
with option A "re-plan" (Task stage).

An `[accessibility]` row (the UI pass's accessibility check) is always **follow-up**,
whatever its severity: it never blocks and never sends the task into another round. Task:
`follow-ups.md` with the tag. PR: a comment tagged `[accessibility]` instead of
`[non-blocking]`. A Keyboard row is not an accessibility row and buckets as above.

Two things are never dismissed or made follow-ups for the reason given:
- **declared by the PR**: a gap the PR body names as known (keyboard, a missing state) is
  still a row when this change makes it worse than the base (the base screen had working
  keyboard access, the new one doesn't): patch, the row says "declared in the PR".
- **a second owner**: new code that decides something an existing place already decides
  (both agree today) is a patch row (severity.md's second owner), the existing owner named
  with `path:line`; "they agree today" is not a reason to drop it.

UI pass `UX` findings go through the same buckets, as `references/report-format.md` "UX rows" says.
