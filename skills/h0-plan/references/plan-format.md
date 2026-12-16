# `plan.md` format

One plan per task, at `<task>/plan.md`. h0-plan writes it. These read it: h0-plan-review,
h0-implement (one phase at a time), h0-project-review (checkpoints and final rounds), `h0_tchecks.py` (done checks,
staleness), the PR draft and `handover.md`.

## Layout

```
---
change: <change id>
base: <sha the plan was written against>
date: <YYYY-MM-DD>
---

# <title>: plan

## Overview
## Sources
## Starting point
## Why this approach
## Decisions
## Not in this change
## Screens                       (only when the change touches the UI)
## Scope of the diff
## Rule owners
## Pre-mortem
## Test strategy
## Risk and test map
### Not tested
## Phase 1: <title> [checkpoint]
## Phase 2: <title>
## Risks
## Progress
```

| Section | Holds |
| --- | --- |
| Overview | At most 10 lines: the problem, what is true when the change is done, the approach. A reader who stops here knows what will be built. |
| Sources | Every file, doc, ticket and thread the planner read, one line each: what it is (path, with the commit for code or a dated document; `#n` for a ticket or PR thread) and what it gave the plan. Later stages and reviewers read this instead of rediscovering. See below. |
| Starting point | The facts the design rests on, each with `file:line` (from `research.md`, re-checked at `base`) and a label: `evidence` (file:line or command output), `inference` (and what it rests on) or `unknown` (what would settle it; one the approach depends on becomes a phase-1 probe). What exists and gets reused, what is missing. Then **Boundaries**: the profile's `guards.graph` and `guards.boundary_check` run on the files the plan will touch, the imports the plan adds across areas, any check that would break (none configured: say so). |
| Why this approach | The argument for the approach as a whole. Two or three real alternatives: the simplest one that could work, the one the ticket or a reviewer suggested (if any), and the chosen one. For each: what it takes and what it costs, against the same criteria (the ACs, fit with ADRs and existing patterns, reuse, risk, how hard it is to undo, size). Then why the chosen one wins, citing facts from Starting point and D-ids, and what would make us switch. A table for the comparison, a few lines for the verdict. |
| Decisions | One line per decision that shapes the plan: the D-id (or "plan" for one made here), the choice, why. Details stay in `decisions.md`. |
| Not in this change | What a reader might expect but is left out, each with the ticket or task that owns it, or "not planned". |
| Screens | Only when the change touches the UI: each new or changed screen, how a person reaches it, its states, its phone layout, the existing screen it matches, its design and any conflict with the app. See below. |
| Scope of the diff | Everything the diff will hold that is not the feature itself. See below. |
| Rule owners | One row per rule the change adds or changes (a limit, a permission, an eligibility check, what an action writes, a formula): `rule \| owner (one function or module) \| callers that must use it \| existing copies (grep, base branch included)`. Each rule and concept has one owner and one name. A second implementation (SQL and code, client and server, bulk and single) needs a recorded reason it can't call the owner; a parity test is not that reason. |
| Pre-mortem | The 2-3 likeliest reasons the change fails once shipped (a bug report, a revert, a maintainer's change request), each answered by a phase change or a map row. See below. |
| Test strategy | The seams the tests go through, agreed before the map, with what each catches and misses; class tables; shared helpers; the budget. See below. |
| Risk and test map | What can break, for whom, and the one test (or manual check) that would catch it. Every AC of the task appears in at least one row. See below. |
| Phase N | See below. |
| Risks | Optional. What could go wrong while building, with the fallback. |
| Progress | See below. The only place with checkboxes. |

## Sources

```
## Sources

- `task.md`, `sources/issue-3443.md`: the criteria, and the ticket's ask to reuse the export job
- `src/notes/jobs.py` @ 3f2a9c1: how a running job is reused (Starting point 2)
- `research.md` (2026-11-14, base 91df111): the callers of `import_notebook`
- PR #3460, review round 2: a maintainer asked for the export job instead of a new job type (D-3)
- `docs/decisions/0007-jobs.md`: job types own their cancel path
- `<ctx>/project/worries.md`: access and concurrency touched (pre-mortem rows 1-2)
```

- One line per source, in the order it matters to the plan. A file read only to rule
  something out stays too, with what it ruled out ("`views.py` @ 3f2a9c1: no second entry
  point").
- Code carries the commit it was read at; a document its date; a fact from it that the plan
  rests on also sits in Starting point with its `file:line`.
- Every source `task.md` lists, and every design, ADR or review thread that applies, is here
  or has a line saying why it doesn't apply.

## A phase

```
## Phase 2: Download job and API [checkpoint]

Goal: one sentence, what works after this phase that did not before.

Changes:
- `src/notes/jobs.py`: new job type `download_notebook`, attaches to a
  running job for the same version.
- `assets/js/jobs.js`: register the job type.

Tests:
- `test_download_job.py::test_attaches_to_running_job`: fails if a second job starts.

Checks:
- `pytest tests/notes/test_export.py`
- backend lint on touched files

Manual:
- Download a notebook twice quickly: one job runs, both downloads get the file (AC-3).
```

- **Title** names the outcome, not the files. `[checkpoint]` after the title marks a
  phase that gets a checkpoint review (h0-plan's rule says which: the last backend phase,
  the last phase, migrations, permissions, deletion, job commit or cancel paths).
- **Changes** by file or file group, specific enough that a reviewer can tell planned from
  unplanned. New names (functions, endpoints, job types) are spelled out.
- **Tests**: the map rows this phase proves, by test name, each marked new, extend or
  existing. A guard that a user, job or API call can reach has a test that fails without
  it; a guard nothing can reach is removed, not tested
  ([tests.md](../../h0-build/references/tests.md)).
- **Checks**: exact commands from the profile. **Manual**: what to do and what should
  happen, with the AC it proves. A phase may have no manual checks.
- Phases are ordered so each one leaves the code working and committed on its own.
- Plain bullets in phases: no checkboxes outside `## Progress`.

## Screens

Required when the change touches the UI: `task.md` has a `## Screens` section, or a file
the plan changes (or one of the task's `areas`) is under the profile's `paths.frontend`.
A backend-only plan has no such section.

```
## Screens

| Screen | New or changed | Reached by | States | Phone (375px) | Matches | Design |
| --- | --- | --- | --- | --- | --- | --- |
| Dashboard `/` | new, replaces Watchlist as the start screen (D-2) | start screen; menu: Dashboard | empty: "No deposits yet" + Add deposit · loading: skeleton cards · error: flash + retry, cards keep last values | cards stack in one column, chart full width | Watchlist (`home_live.ex`): same container, heading, card style | none: baseline |
| Watchlist `/watchlist` | changed: moves off `/`, `/` links to it | menu: Watchlist | as before | as before | itself | none |
| Add transaction (dialog on Ticker) | new | button "Add transaction" on Ticker | validation errors inline, input kept · pending: button disabled | dialog full screen | Settings form (`settings_live.ex`): labels, error placement | Figma "Txn form": its fee field is free text; Q-3 asks to keep a number field like Settings |

App map changes: add Dashboard (`/`, start screen, menu); Watchlist route `/` → `/watchlist`,
reached by menu; new header menu (Dashboard, Watchlist, Settings) closes the "no menu" gap.
Departures: none from the baseline; one from the design (Q-3).
The Phone column only when `ux.phone` is not `no`.
```

- One row per screen a person can land on, and per dialog or panel the change adds to one.
- **Reached by** names real ways in, as the app map writes them. `URL only` is allowed
  only as `URL only (deliberate: <why>, <D-id or Q-n>)`; the done check fails it without
  `deliberate`.
- **States**: what the screen shows when empty, loading, failing and pending, in the
  user's words; `–` only when the state can't happen (nothing loads). Each state that can
  break is a row of the risk and test map or a `Not tested` line.
- **Matches**: the sibling, the existing screen of the same kind it copies layout,
  components and wording from, with its file. A difference from it, from the baseline
  (`ux.baseline`) or from a convention is named under `Departures` with its reason.
- **Design**: the frame, or `none: baseline`. A frame that conflicts with the app, with
  itself or with the baseline is a question (the shared question format), never followed
  or changed silently; the row cites the question.
- **App map changes**: the screens (by id) of the app map (`h0-appmap.py show`) the change
  adds or changes; the phase that builds each names it in its Changes.

## Terms

The plan speaks the glossary (`<CTX>/project/glossary.md`, the feature's `glossary.md`,
format in `<H0>/templates/glossary.md`): the risk map's rows, `## Screens` (names, labels,
states) and the phases' new names use its terms, UI labels and code names, never an
_Avoid_ word. A term the plan introduces is settled as the question format's "Terms first" says
(interactive: asked, A the plan's definition; auto: `Source: decider`, policy rule 11),
then written. A term
used but missing is a plan-review finding at plan layer when its sources settle the
meaning, at intent layer when the meaning itself is open.

## Scope of the diff

```
## Scope of the diff

| Task | Kind | Status |
| --- | --- | --- |
| Extract `download_url()` from `DownloadLink.vue` into `utils/download.js` | refactor the feature needs | changed: the job toast reuses it (phase 3) |
| `.order_by()` dropped on the pk lookup in `jobs.get_job` | fix along the way | changed: same lines as phase 2, own commit |
| Export job's cancel path takes the same lock | sibling path | checked: already locks (`jobs.py:412`) |
| The public API's bulk import skips the new check | sibling path | reported: other-issues, not fixed here |
```

- One row per refactor, extraction, fix along the way, and sibling path. A sibling path
  is another place the rule this change enforces should hold: another entry point, a
  parallel type, the same pattern elsewhere.
- Status is `changed: <why now>, own commit` or `checked: <evidence>` or
  `reported: <where>`. A change outside the feature is made only for a reason a reviewer
  would accept (it blocks the feature, it is in lines the change touches anyway, a
  reviewer asked) and lands in its own commit, `fix(<change>): <what> (along the way)`.
- Nothing outside the feature changes without a row. Reviews flag an unlisted one.

## Pre-mortem

```
## Pre-mortem

| It shipped and failed because | Answered by |
| --- | --- |
| A maintainer asks for the existing export job instead of a new job type | Phase 2 extends the export job type (D-3) |
| Importing a big notebook times out in large workspaces | R-4: job test at 10k pages |
| A viewer still sees the import button and gets an error | Phase 3 hides it by role; R-2 |

### Worries

| Worry | If it happened here, users would see | Undo / fix | Prevent here costs | Action |
| --- | --- | --- | --- | --- |
| data-loss | an import over a half-written notebook leaves it empty | hard / hard | a transaction around the copy | prevent: Phase 2 wraps the copy; R-5 |
| screens | the import dialog is cut on phones | easy / easy | a phone-width check | watch: import dialog at 375 px, no clipped buttons |
| performance | a 50k-page notebook imports in minutes | easy / hard | a bulk insert rewrite, bigger than the task | accept: imports are rare and run as a job; #3512 owns bulk inserts |
| migrations | can't happen: no model change | | | |
```

- Imagine the change merged and then failed. The likeliest reasons come from the closest
  feature's bug history (`git log` on its files), the review rules and lessons, related PR
  feedback and the brief's watch-outs, not from a generic checklist.
- Each reason is answered by a phase change (named in that phase's Changes) or a map row
  (`R-n`, Source `pre-mortem`). A reason with neither is a plan bug, not a risk to list.
- A reason that only a change of agreed behaviour would answer goes back to the user as a
  question; its answer is a decision.
- `### Worries`: one row per worry `h0_worries.py match` returns for the files the plan
  touches and the task's ACs. Undo and fix come from `worries.md`; what users would see and the
  cost to prevent are this change's. Action: `prevent` names its phase step or `R-n`; `watch`
  is one concrete check a reviewer can run (where to look, what wrong looks like); `accept`
  says why in one line. A worry that can't happen here: "can't happen: <why>".

## Test strategy

```
## Test strategy

| Seam (public interface) | Catches | Misses |
| --- | --- | --- |
| API `POST /notebooks/<id>/import/` | who may import, error answers, the job starts | what the toast shows |
| Job `import_notebook` run | rollback, use count, retry | request access |
| Store `notebooks` actions | toast lifetime across workspace switches | server answers |

- Table: one parametrized access table (owner, member, outsider, anonymous → status) at the API seam.
- Helpers: `create_notebook` fixture (exists); new `import_and_wait()` in the test package's helpers.
- Budget: about 1x the added code lines.
```

- Seams first, then rows: each map row's Layer is one of these seams. A test at a seam not
  listed here needs the strategy changed first.
- Seams come from the profile's `test_layers` and `testing:` section and from how the
  closest feature is tested; tests assert business behaviour through the seam, with
  expected values from the ACs.
- A rule checked across states gets one class table, not a test per state
  ([tests.md](../../h0-build/references/tests.md)). Helpers and fixtures are named here
  once, existing ones first, so phases don't each grow their own.
- A task of a feature reuses the seams an earlier task of the feature agreed and says so.

## Risk and test map

```
## Risk and test map

| R | Risk (what breaks, for whom) | Source | Imp | Lik | Layer | Test | Fails if | AC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R-1 | A user without access to the notebook learns it exists from the import error | AC-3, abuse | H | M | API | new `test_import_no_access_404` | the error differs from "not found" | AC-1, AC-3 |
| R-2 | A failed import leaves a half-built notebook and still bumps the use count | AC-7, review of #3460 | H | M | job | extend `test_import_job_rollback` | count bumped before the commit point | AC-7 |
| R-3 | Progress toast vanishes while the sidebar shows another workspace | AC-15 | M | M | frontend unit | new `importToast.spec.js: stays while job runs` | toast tied to the selected workspace | AC-15 |

### Not tested

| What | Why | Revisit if |
| --- | --- | --- |
| Full import in a browser | R-1..R-3 are proven at API and store level; no state exists only in the page | the import gets an optimistic UI |
| Owner deactivated mid-import | unreachable: the membership check refuses first (`handler.py:88`) | that check moves |
```

- **Risk** in the user's or the data's words; the expected result comes from here, not
  from the code.
- **Source**: an AC, a promise or watch-out from the brief, a review thread, an ADR, a
  lesson, `pre-mortem`, "abuse" (an attacker row: needed when the change takes user input
  or checks access). No source, no row.
- **Imp / Lik**: H, M or L. Likelihood is High when the area changes often or broke
  before.
- **Layer**: one of the Test strategy seams, the cheapest that reaches the real path; a
  browser only when the row says why. **Test**: a real name, marked `new`, `extend <existing test>` or `existing`.
  **Fails if**: the defect that turns it red, which is also what "break it once" reverts.
- Rows, layers and budget follow [tests.md](../../h0-build/references/tests.md). Every
  AC is in a row; promises and watch-outs are rows or `Not tested` lines with a reason.
  `Not tested` past five lines means the task is too big or padded.

## Progress

```
## Progress

### Phase 1: Archive storage
- [x] 1.1 stamp tests pass — 3f2a9c1e
- [x] 1.2 backend lint clean — 3f2a9c1e

### Phase 2: Download job and API
- [x] 2.1 notebook and job tests pass
- [ ] 2.2 migration check clean
- [ ] 2.3 manual: two quick downloads share one job (AC-3)
```

- One box per item of the phase's **Checks** and **Manual**, numbered `<phase>.<n>`, in
  the same order. Manual items start with `manual:`.
- h0-implement ticks a box only after it saw the check pass; a manual item only with
  what ran and what was seen (the rest goes under "manual checks left" in `phase-notes.md`).
- When the phase is committed, its ticked boxes get ` — <short sha>`. A phase with nothing
  to commit leaves them without one.
- Nothing else stores state. The next step is the first `- [ ]`; the current phase is the
  heading above it; done means no `- [ ]` left.
- Box titles are not renamed after the plan is written; a changed check is a new box and
  the old one is struck through (`- [x] ~~2.2 old title~~ replaced by 2.4`).

## Layouts h0 refuses

A plan with `### Success Criteria` under a phase, Progress boxes grouped under
`#### Automated` / `#### Manual`, or an `## AC map` / `## AC traceability` is refused:
a reader that meets one says "this plan uses the old layout; re-plan it with
/h0-plan" and stops.
