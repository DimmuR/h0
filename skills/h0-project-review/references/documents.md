# Document check and checkpoint depth

Read this when the review has documents to hold the code against: an h0 task resolved
(a task or change id), `depth=checkpoint`, or ADRs or a glossary exist (h0-ctx's
`HAS_ADR=1` or `HAS_GLOSSARY=1`, or the profile's `sources.adr`). The code is checked against
the documents, and the documents are checked against the code: a plan or ADR that no
longer says what was built is a finding too.

## Which documents

Documents a caller names in its prompt win over the defaults here. Read each one fully
once; skip what is missing and list it as skipped in the report. Open `<ctx>/adr/` only
with `HAS_ADR=1`, a glossary only with `HAS_GLOSSARY=1` / `HAS_WORK_GLOSSARY=1`.

| Document | Default place | Holds the code to |
| --- | --- | --- |
| Plan | `<task>/plan.md` | the planned changes of the phases in scope, and "Why this approach" |
| Decisions | the ledger the caller names (a build: its run's `decisions.md`), else `<WORK>/decisions.md` | each recorded choice the diff touches |
| ADRs | `<ctx>/adr/*.md`, and the folder in the profile's `sources.adr`, read in the reviewed checkout | accepted architecture decisions |
| Acceptance criteria | `AC-n` in `<task>/task.md` | what done means |
| Mailbox | the task's mailbox entries (`h0-mailbox.py read <task>`): open `blocker`, `must-do` and `promise` entries | what other work counts on |
| Limitations | `<WORK>/limitations.md` rows for this task, ledger rows with `limits:` | what the change is allowed not to do |
| Glossary | `<ctx>/project/glossary.md`, `<WORK>/glossary.md` (format: `$H0/templates/glossary.md`) | the words: UI labels, code names and what each quantity counts |

A plain PR with no h0 task has only the repo's ADRs, the project glossary and the PR
description with its linked issues (already the contract in step 1). Check those and
say the rest did not apply.

ADRs: list the folder, read titles and status, and open only those whose subject the
diff touches (the modules, models, endpoints or concepts they name). Accepted ADRs bind.
Proposed, rejected or superseded ones inform and never make a finding on their own.

## What to check

**Plan.** Work phase by phase, only the phases in scope (`phases=`, default all). A plan in
the old layout (`### Success Criteria`, Progress under `#### Automated` / `#### Manual`, an
`## AC map`; h0-plan's plan-format.md, "Old layout"): write "this plan uses the old layout;
re-plan it with /h0-plan" in the report's Documents line, list the plan as skipped and check
nothing against it.

- Map every planned change to the diff: present, missing, or built differently. Phases
  after the scope are not drift, and code that belongs to them is not unplanned.
- List every change no phase names (a file, a behaviour, a public name). Each one is
  explained by a D-id, a triaged review row in the ledger, or a plain consequence of a
  planned change (an import, a fixture). The rest is a finding: `unplanned`.
- A planned change built differently needs a recorded decision. With a D-id, it is
  fine; check that the code does what that row chose. Without one it is a finding:
  `unrecorded deviation`. Severity follows what the difference does, not that it
  differs. The fix options are to record the decision (when the new way is better) or
  bring the code back to the plan.
- **Risk and test map.** Each row's test exists and goes through the layer the row
  names; a row with no test is a gap, severity from the row's impact. A test the diff
  adds that no row, AC path or recorded decision explains is `unmapped test` (minor,
  candidate for removal). The same behaviour tested at two layers without a seam reason
  is `duplicate test` (minor).
- **Rule owners.** Each row's owner exists and every caller the row names calls it. A
  rule the diff decides in a second place (SQL and code, server and UI, bulk and single
  path, two handlers), or a rule with no row, is `second owner` (severity as severity.md
  says; when the two can give different answers to one input, name that input). Grep the feature area,
  base-branch code included.
- **Scope of the diff.** A refactor, fix along the way or sibling-path change in the diff
  that the table does not list, or that sits in a feature commit instead of its own, is
  `undeclared change` (minor; major when it changes behaviour outside the feature).
- The plan still describes what was built: Overview, risk and test map and phase text. The PR draft
  and the summaries are written from it, so a stale plan misleads them. Finding `plan out
  of date` (minor), naming the section and what it should say now.
- "Why this approach" still holds for the code as built: the approach built is the one
  chosen, the facts it cites are still true, and no "what would make us switch" condition
  has come true. A broken argument is a finding of at least major. A fix that would
  reverse a recorded decision is reported as such; triage decides who settles it.

**Decisions.** For each ledger row whose subject the diff touches, the code does what the
row chose; a row superseded by a later one is read through the later one. Code that does
another option is a finding: `breaks D-n`. A decision itself is not a finding unless it
breaks an AC, an accepted ADR or a non-tradeable rule (security, tenant isolation, data
safety, zero-downtime migrations, permissions); then report that conflict.

**ADRs.** Two different findings:

- `contradicts ADR`: the code goes against an accepted ADR and nothing records a choice
  to change it. At least major; critical when it touches data, security or a deployed
  contract.
- `ADR needs updating`: the change means to alter what an ADR states (a D-id, the plan or
  the ticket says so). Name the ADR file and section and what the new text must say. When
  the diff already edits a repo ADR, check that the new text matches the code. ADRs under
  `<ctx>/adr/` are never edited by a review; the update is a proposal for the caller.

**Acceptance criteria.** Each AC is `kept` (a test through the real entry point or a
traced path shows it), `broken`, `not yet` (its phase is after the scope) or
`unverified`. Broken is a finding, severity by what the user loses. Unverified at full
depth is an evidence gap (step 3); at checkpoint depth it is `needs run` when a run
would settle it.

**Glossary.** For each term the diff names in the UI or the code: a label or name that
differs from its entry, or is one of its _Avoid_ words, is `term drift` (minor; major when
users see two words for one thing, or one word for two). A quantity computed against its
entry (counts what the entry excludes, or gives another number for its example) is
`breaks glossary`, severity by what the user loses, like a broken AC. A new domain term
with no entry: `term missing` (minor), with the entry it needs.

**Inbox and limitations.** Each open blocker, must-do and promise entry is kept or
broken; a broken blocker is critical. Each recorded limitation still holds: the code neither
lifts it silently nor makes it worse. A new limit the code introduces that no document
records is a finding: `unrecorded limitation` (triage may accept it as a limit).

## Report additions

Add a **Documents** block after the risk map (full depth) or after Scope (checkpoint):

| Document | Status | Notes |
| --- | --- | --- |
| `plan.md` phases 1..2 | checked | 1 unplanned file, 0 deviations |
| `docs/decisions/008-price-alerts.md` | checked | §6 needs updating (R3) |
| mailbox | skipped | not in this task |

Then a short plan map: one line per planned change with present / missing / different,
and the list of unplanned changes with what explains each. Document findings go into the
normal findings list with the document's place next to the code's (`plan.md` Phase 2,
`ADR 008 §6`, `D-046`). The person-facing parts (problem statement, verdict, comments)
follow `$H0/skills/h0-build/references/writing.md`: say the reason, not the id, in
anything meant for the PR.

## Checkpoint depth

`depth=checkpoint` is the quick review h0-implement runs after it commits a checkpoint
phase. It is the document check above plus the code review that reading alone can do.

- **Scope**: plan phases `1..P` (`phases=`), commits `base..head`. Focus on the newest
  phase and how it meets the earlier ones; findings already in the caller's ledger or
  `known.md` are not reported again.
- **Code**: read only the checkout given (`worktree=`, the task's worktree at the
  checkpoint commit). Never edit, run or test in it.
- **Runs nothing**: no tests, no stack, no probes, no migrations. The implementers' check
  results (the caller names their logs) say what already ran. A finding that only a run
  can confirm is reported with `needs run`.
- **Covers**: the document check; the review-rules topics the router selects for the
  touched files (step 2, including the security and scale screen); the review
  principles. Skip PR-shaped work: no PR description, no ready-to-post comments, no
  `pr-comments.md`.
- **Report**: the shape in `$H0/skills/h0-build/references/findings.md` (verdict line,
  scope, what was checked, findings table, one block per finding), each finding a `P-n`
  from `h0-task.py next-id <task id> P`. Stay
  light: no subagents, one pass over the diff, a few minutes of work.

Full depth (the default) is everything in SKILL.md, the document check included, with
tests and probes as step 3 says.
