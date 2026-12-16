---
name: h0-refine
description: "h0: turn a tracker issue or a big idea into buildable h0 work: snapshot it, settle what done means and the costly-to-redo decisions with the user, then create the work folder and task. Fresh work only. Use to start or refine work on an issue or add a ticket to h0."
argument-hint: "[<issue URL | owner/repo#n | #n | roadmap id | an idea in words>] [related: #a #b …] [any notes]"
---

# h0-refine

<!-- h0:load preamble stage-protocol question-format -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/stage-protocol.md`: how a task stage starts, works and ends;
   - `$H0/templates/question-format.md`: how decisions are put to the user (before the first question).
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

Make one issue ready for `/h0-build`. Everything the build needs ends up in `<ctx>`: the
ticket and the related tickets as snapshots, what "done" means, the approach decisions
that would be costly to redo, and the ids. You read and propose, the user decides, then
you write. Never write to the tracker.

The build runs unattended and its decider settles whatever is still open. So any choice a
maintainer could reject, forcing a redo, is settled here, with the user, before any code
exists.

Shapes of work folder:

- **single**: a small change or a bug, one task. `work/<id>/feature.md` carries `issue:`
  and `change_id:`; no roadmap.
- **feature**: a larger piece of work cut into tasks (often an epic). `work/<id>/roadmap.md`
  lists the tasks and is their ID authority.
- **idea**: something whose acceptance criteria can't be written yet: a big idea in words
  (no ticket needed), or a roadmap entry with `kind: idea`. Read `references/idea.md` now
  and follow it instead of steps 1-3 (again after a compaction).

## Task stage

Stage: `refine` (kind change). Done check (`h0-task.py end`): `task.md` has at least one
`AC-n`, a `## Approach constraints` and a `## Sources` section whose paths exist,
`checks/acceptance/index.md` has a line for every `AC-n` naming a check file that exists or
`manual: <why>`, `lane` is set, and `questions.md` has no unanswered `blocks: yes` question.
On `done`, `end` locks `checks/acceptance/`: from then on a change needs a relock, by the user
or by a stage with proof that the check expects no less (`$H0/templates/acceptance-checks.md`).

| what this skill settles | where it goes for a task |
| --- | --- |
| step 4's `task.md` | `TASK_DIR/task.md`, same sections |
| how each AC is checked ([Acceptance checks](#acceptance-checks)) | `TASK_DIR/checks/acceptance/` (`index.md`, `ac-<n>.<ext>`) |
| how deep it goes | `h0-task.py set <id> lane lean`, always: refine → build in one session → review loop → handover. Full only when the user asks for it in words, whatever the risk. No lane question |
| where it lives (closest feature, the code the criteria touch) | `h0-task.py set <id> areas <path prefixes>` |
| a permission, migration, data deletion or public URL in reach | `h0-task.py set <id> risk.level medium\|high --why "<what>"` |
| dependencies and stack parent (step 3, point 5) | also `h0-task.py set <id> needs <task ids>` and `parent <task id>` |
| terms the criteria and questions use (step 3) | `<ctx>/project/glossary.md`, or `<WORK>/glossary.md` for a feature's own terms (`$H0/templates/glossary.md`) |
| inbox entries (step 4), for this task or another | `RUN_DIR/outbox/notes.jsonl`, kind `inbox`, `task` the target; delivered to its mailbox at run end |

What goes into `task.json` (lane, risk level, areas) is h0's bookkeeping: the user hears
the size (small, medium, big, as the question format says) and what makes it risky ("big;
risky because of 2 migrations and calls to outside sites"), never the field names or values.

**New task, interactive:** this skill creates the task itself (protocol step 0 does not
resolve an issue that has no task yet): settle the shape and ids first (steps 1-3), then
after `h0-ctx.sh --create`, `h0-task.py create <change id> --kind change --issue <n> --title
"<title>" --work <work id>`, then start `refine` as the protocol says. In step 1, a task
whose `issue` is this ticket counts as set up too
(`grep -l '"issue": <n>,' "$CTX"/work/*/tasks/*/task.json`). An existing task with no
`task.json` gets it from `h0-queue.py resolve <change id>` first.

**A bug signal** (the task's `task.json` has `source`, made by `h0-errors.py add`):
follow `$H0/skills/h0-refine/references/bug-mode.md` instead of steps 1-3, interactive or auto.

**Auto (an unrefined ticket from the queue).** `h0-queue.py add <ticket>` made
the task at stage `none`; its id and folder are fixed, never rename them. Settle what the
ticket and the code settle, and turn everything costly into a blocking question with
candidate answers:

1. Snapshot (step 1; `gh` failing ends the stage `failed`). Related tickets: keep the ones
   step 2 recommends and name them in the result's `notes` (one string).
2. Shape single; kind `bug` when the ticket reports broken behaviour, else `small`. An
   existing feature work folder that seems to cover it: a `blocks: no` question (the task
   stays single).
3. What done means: criteria the ticket states become `AC-n` (source: ticket). A bug's
   expected behaviour stated in the ticket, checked against the current behaviour in the
   code (`/h0-research` for the task when that takes more than a few reads), becomes `AC-n`
   too, in the glossary's terms (a missing definition: the decider's, `Source: decider`);
   one that changes current behaviour says `was: …` (step 1 of the interactive flow).
   Missing, vague or contradicting criteria: one blocking question whose options are
   candidate sets of criteria, A the narrowest that does what the ticket asks.
4. Approach: gather the facts as [Approach](references/approach.md) says. Each decision of the kinds it
   lists is its own blocking question, A chosen as Approach says (parity, unless it breaks a
   decision the user made or the not-tradeable rules; then parity stays a labelled option), every option with the
   task's size, the cost to undo and the likely pushback. None: `None: <why>`.
5. A user-visible criterion whose named design can't be read: blocking question, result
   reason `design`. Screens ([Screens](references/screens.md)): the facts as there; each question goes
   to the decider, A per the baseline and the map. Blocking (`blocks: yes`): a changed
   start screen, a new menu where the app has none, a screen kept reachable only by URL,
   and a design-vs-app conflict; the rest `blocks: no`. Seeing proposals first is never run
   in auto: when interactive refine would offer it ([Screens](references/screens.md)), a `blocks: no`
   question suggests `/h0-prototype <task>`.
6. The checks of the settled criteria ([Acceptance checks](#acceptance-checks)), written
   without asking; a criterion still waiting for an answer gets its check on the rerun.
7. Write step 4 anyway, so the partial work has a known place: `feature.md`, `task.md`
   with what is settled (each open decision as `open: questions.md#Q-<n>` under
   `## Approach constraints`), lane, areas and risk. Result `done` when nothing blocks,
   else `blocked` with the first blocking question and `partial: task.md`. A rerun after
   the answers reads them and completes `task.md` and the checks.

In auto the Done reply is the result's `notes`; no next command.

## 1. The issue

- No argument: suggest what to refine next. Read `python3 -I "$H0/scripts/h0-queue.py" roadmap`
  (all features): the entries that can start now, in roadmap order, ideas whose "Why an
  idea" list (`idea.md`) looks answerable now, plus tickets assigned to the user that have no
  task yet when the project has a tracker. Ask one question in the
  question format: the 2-4 best candidates by their story, the recommended one first with one
  sentence why (what it unblocks, what the user gets). Then go on with the chosen one.
- Parse the argument: a URL or `owner/repo#n` names the repo; a bare number uses the
  profile's `tracker.repo`. A pull request: point the user to `/h0-feedback <PR>` and stop.
- Already set up (`"$H0/scripts/h0-ctx.sh" --issue <n>` resolves): say where (work folder,
  task, its runs) and ask what the user wants: refresh its snapshots, change what was
  agreed (step 3), or nothing. Don't create a second one.
- Snapshot it: `"$H0/scripts/issue-snapshot.sh" <repo> <n> --out <ctx>/logs/refine-<n>/`.
  `gh` unavailable: stop and say so (refine needs the tracker once).

## 2. Related tickets

The snapshot's `## Linked` list names the parent, sub-issues, mentioned tickets,
cross-references and PRs. Show it, one line each with its title (a quick
`gh issue view <n> --json title,state` per item), and what the user's instruction already
names (`related: #a #b`, or tickets mentioned in their words). Ask which to keep as sources:
recommend the parent epic, tickets this one needs or is blocked by, and open PRs touching
the same thing; not every mention. Snapshot the chosen ones into the same folder.

If the user names tickets that aren't linked, take them too: they know dependencies the
tracker doesn't record.

## 3. Grill until it's clear

Rounds in the question format above, until nothing is open. Facts come from the
snapshots or the code, never from the user.

First read the glossary (`<ctx>/project/glossary.md`, `<WORK>/glossary.md`); when it is
missing or lacks the domain terms the ticket and the criteria use, build or extend it for
those terms as `$H0/templates/glossary.md` says. The criteria are written in its terms.

What has to be settled:

1. **What done means.** The ticket's acceptance criteria, if it has clear ones. If it has
   none, or they are vague or contradict each other, offer:
   - **research first**: settle the shape and ids (2-4) and create the task, then run
     `/h0-research <change id>` on the question (current behaviour, where it lives, what's
     affected) and propose acceptance criteria from what it found;
   - **ask**: put concrete candidate criteria to the user (the behaviour in plain words,
     each testable), including what is out of scope.

   A criterion about a state that no code on the base can produce yet (another ticket
   creates it): ask whether to build it now; keep only the read-side safety (never list
   or expose that state) and move the rest to the ticket that creates it; or drop it.
   Record the choice on the criterion. When moved: a line under out of scope with that
   ticket, and a `promise` entry in its task's inbox when it has a task.

   The agreed criteria, numbered `AC-1…`, go into the task's `task.md` (step 4). They
   don't replace the ticket; they record what this build is held to. A criterion that
   changes how the app behaves now (the area's rules, `h0-appmap.py rules --area <a>` with
   `HAS_BEHAVIOUR=1`, else the code) says so: `was: <the old behaviour> (<rule id>)`.
2. **Shape**: idea, single (its own work folder) or a task of a feature. The test for idea:
   can its acceptance criteria be written now? No → idea (`references/idea.md`); yes → a
   task, confirmed with the user; when they disagree, ask "what would the criteria be?" or
   "why is it an idea?". Otherwise recommend single unless
   the issue belongs to a larger piece of work the user is cutting into tasks, or an
   existing feature work folder already covers it (a `<ctx>/work/*/feature.md` whose
   `tracker:` is the parent epic, or whose roadmap lists a related ticket).
3. **Kind**: `small` or `bug` (a bug is reproduced first) for single; `feature` for a task.
4. **Ids**: the change id is `<ticket id>-<short kebab slug of the outcome>`: the issue
   number for GitHub (`3443-bank-feed-unique-id`), another tracker's key lowercased
   (`abc-123-…`); just the slug when there is no ticket. Unique across `<ctx>/work/*/tasks/`
   and `<ctx>/archive/`, assigned once, never renamed. The work folder id: for single, the
   change id; for a new feature work folder, a kebab slug of the epic;
   and for a feature task the roadmap id: `T-NN` from `h0-queue.py roadmap <work> --next-id`,
   never renumbered or reused; groundwork the user does not see in the app (a decision,
   a skeleton, hardening) gets `kind: foundation`.
5. **Dependencies**: tickets it needs first, and the branch to build on when it must stack
   on unmerged work (`stack_parent`).
6. **Approach**: the decisions that are costly to redo or easy to get wrong for a
   reviewer, as in [Approach](references/approach.md) below. Ask them right after the criteria that
   don't depend on them; the criteria that do are settled together with the approach.
7. **Screens**, only when the task adds or changes a screen (a criterion about what someone
   sees, or code under the profile's `paths.frontend`): as in [Screens](references/screens.md) below.
8. **How each criterion is checked**, once 1, 6 and 7 are settled: as in
   [Acceptance checks](#acceptance-checks) below.
9. Anything else the snapshots can't settle: a ticket that is really several, conflicting
   statements, a promise a related ticket makes about this one.

### Approach

Read `references/approach.md` now and follow it (again after a compaction): how to settle the costly-to-redo decisions: the facts to gather, parity with the closest feature as A, size, cost to undo, pushback.

### Screens

Read `references/screens.md` now and follow it (again after a compaction): for a task that adds or changes a screen: the facts, the UX baseline, which screen questions block, when to offer a prototype.

### Acceptance checks

Once the criteria, the approach and the screens are settled, each criterion a machine can
check gets a runnable check, so "done" is decided by something the builder neither writes
nor can change (`$H0/templates/acceptance-checks.md`): an API criterion as curl calls against the running
app, a UI criterion as a Playwright script on the routes and labels of `## Screens`, a
command-line one as a call of the app's own command. Each goes through the public surface
only, with what it needs from the environment the runner sets, and is written against the
agreed behaviour (the URL and response shape the approach settled, the glossary's terms),
never against code: today they fail, which is expected (a criterion the base already meets
is marked `holds today`). Never guess how the app drives: read every selector, route, field
and error code from the base code (an error's value, not its constant name) or `## Screens`,
and wait for what the expectation reads, never a quiet network. The self-check runs them on
the change each round (the full lane also proves them on base before any code). Manual is the exception (most tasks have none): every hand check is
time the user spends after the build. A criterion is `manual: <why>` only when no script
can check it: a real outside service with no stand-in, a physical device, taste. A second
user, a signed-out visitor, a race, a job, a UI flow, a phone width are not reasons: a
script drives them (API calls, a second account, the browser). A criterion whose look
matters (a new screen) stays a machine check plus a proof video the build records
(`manual: video` only when nothing can assert it), so the user watches instead of clicking.

Interactive: show one plain line per criterion, in the project's language, saying how it
will be checked ("AC-2: a second member asks for the export and is refused"), the manual
ones with why, and take corrections. Say once that later h0 may fix how a check drives the
app, never what it expects.

## 4. Write

Read `references/write.md` now and follow it (again after a compaction): the files refine writes (feature.md, roadmap entry, task.md sections, Screens, acceptance checks, inbox, glossary, snapshots).

## Done

Reply with: work folder (new or existing) and shape, kind, change id (and roadmap id),
acceptance criteria count and where they came from, how many are checked by a machine and
which are manual (and why), approach constraints (one line each)
and the design source, the screens and how each is reached (UI tasks), the glossary terms
added or changed, related tickets snapshotted, dependencies, inbox entries, and the
next command: `/h0-hub add <task id>` (the queue builds it unattended, what the user
nearly always does), or `/h0-build <task id>` to build it together now (add
`parent=<PR or branch>` for stacked work).
