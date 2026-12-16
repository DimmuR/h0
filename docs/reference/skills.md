# Skills

Every h0 skill in one place: what it does, what you type, when to use it, what it writes and
where it stops. Use this page to look up a skill you saw in a use-case page, or to find the
right one for a job.

All skills run in Claude Code as `/h0-<name>`. Each one also reads plain words, so
`/h0-hub what's waiting for me` works as well as `/h0-hub status`. Files land in your
project's `_h0_context/` ([the context folder](context-folder.md)), never in the repository,
except the code and commits a build makes in the task's own worktree.

Rules every skill keeps:

- Nothing leaves the machine unless your current message asks for it: no push, PR, issue or
  comment. Reviews and replies are drafts; you post them. The one exception is the queue, once
  you [switch sending on](../use-cases/run-overnight.md#sending-by-itself-off-by-default) for a project.
- Code is changed only in the task's own worktree, on its own branch, never in your checkout.
- What you read (questions, summaries, findings, handovers) is in the profile's `language`;
  what goes into the repository (code, commits, PR text) stays English. Pages h0's scripts
  make (task reports, roadmap maps) take their words from `templates/lang/<code>.json`
  (English and Polish today; a new language is one file, see `scripts/h0_lang.py`).

## At a glance

| Skill | Use it to | Use case |
| --- | --- | --- |
| [`/h0-init`](#h0-init) | set up or refresh a project | [getting started](../getting-started.md) |
| [`/h0-refine`](#h0-refine) | turn an issue or idea into a task with agreed criteria and checks | [fix a bug](../use-cases/fix-a-bug.md), [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-prototype`](#h0-prototype) | see 2-3 versions of a screen before deciding | [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-build`](#h0-build) | run a task's stages up to a target, with you, or hand it to the queue | [fix a bug](../use-cases/fix-a-bug.md), [build a feature](../use-cases/build-a-feature.md), [run overnight](../use-cases/run-overnight.md) |
| [`/h0-implement`](#h0-implement) | build the whole change in one session | [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-review`](#h0-review) | review a PR, a branch or a task | [review a PR](../use-cases/review-a-pr.md) |
| [`/h0-handover`](#h0-handover) | say what is left before review, the risks, a manual test script | [fix a bug](../use-cases/fix-a-bug.md), [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-feedback`](#h0-feedback) | answer review comments on your PR | [answer review feedback](../use-cases/answer-review-feedback.md) |
| [`/h0-hub`](#h0-hub) | everything between builds: status, answers, queue, today, notes | [daily hub](../use-cases/daily-hub.md), [run overnight](../use-cases/run-overnight.md) |
| [`/h0-research`](#h0-research) | find out what is true in the code before designing | [fix a bug](../use-cases/fix-a-bug.md), [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-video`](#h0-video) | record a PR video or screenshots of the running app | [build a feature](../use-cases/build-a-feature.md), [review a PR](../use-cases/review-a-pr.md) |
| [`/h0-inspect`](#h0-inspect) | check a merged feature for launch problems | [launch check](../use-cases/launch-check.md) |
| [`/h0-a11y`](#h0-a11y) | accessibility, one flow at a time | [launch check](../use-cases/launch-check.md) |
| [`/h0-cleanup`](#h0-cleanup) | remove worktrees, databases and stacks finished work still holds | [daily hub](../use-cases/daily-hub.md) |
| [`/h0-retro`](#h0-retro) | turn what finished work taught into changes you accept | [learn from runs](../use-cases/learn-from-runs.md) |
| [`/h0-calibrate`](#h0-calibrate) (experimental) | measure how much of what maintainers say h0's review finds first | [learn from runs](../use-cases/learn-from-runs.md) |
| [`/h0-plan`](#h0-plan), [`/h0-plan-review`](#h0-plan-review) | full lane only: a phased plan and its check | [build a feature](../use-cases/build-a-feature.md) |
| [`/h0-disbelieve`](#h0-disbelieve), [`/h0-disbelieve-ui`](#h0-disbelieve-ui), [`/h0-project-review`](#h0-project-review) | the reviewers on their own | [review a PR](../use-cases/review-a-pr.md) |

Arguments in `[brackets]` are optional. Several skills also take `task=`, `stage=`, `run=`,
`mode=auto` and `deadline=`: the queue and `/h0-build` set those when they run a skill as a
[stage](../concepts.md#stage). You don't type them.

## Set up

### h0-init

Sets up a project for h0: detects the stack, commands, services and machine, asks only what
it can't detect, checks every command in a scratch worktree, then writes `_h0_context/`.

```text
/h0-init            first run, or a fresh start
/h0-init update     refresh: compare with what it found last time
/h0-init map        build or refresh the repo map only
```

- **When:** once per project per machine (the profile describes this machine), and again
  after the stack or the machine changes.
- **Asks you:** one numbered round of questions for what detection could not settle: base
  branch, where worktrees go, a database per worktree, a dev stack per run, memory caps,
  test accounts, the language you read h0 in, and similar. `ok` accepts its recommendations.
- **Writes:** `project/profile.md`, `project/scripts/` (worktree setup, dev stack),
  `project/lessons.md`, `project/worries.md` (after your OK), `project/map/`, and
  `project/words.md` when the language is not English; one line `/_h0_context` in
  `.git/info/exclude`. Last, it adds the project to this machine's queue.
- **Never:** edits project files (`AGENTS.md`, `CLAUDE.md`, configs, code) or runs anything
  in your main checkout. Installs and tests run in the scratch worktree, which it removes.

## Plan the work

### h0-refine

Turns a tracker issue, a roadmap entry or an idea in words into a task the build can run
without you: snapshots of the ticket and related tickets, numbered acceptance criteria
(`AC-1`, `AC-2`, ...), the approach decisions that are costly to redo, and a runnable check
per criterion.

```text
/h0-refine 305
/h0-refine https://github.com/acme/orbit/issues/305 related: #303 #304
/h0-refine T-03
/h0-refine export a workspace as a zip
/h0-refine                      suggests what to refine next
```

- **When:** before any build of new work. For a PR with review comments use
  [`/h0-feedback`](#h0-feedback) instead.
- **Asks you:** rounds of numbered questions until nothing is open: what done means, the
  shape of the work, the approach, the screens. Facts come from the snapshots and the code,
  never from you. A ticket that can't have criteria yet becomes an idea.
- **Writes:** `work/<work>/feature.md` (and `roadmap.md` for a feature), `sources/` with the
  ticket snapshots, the task folder with `task.md`, `checks/acceptance/` (one check per
  criterion, locked when refine ends), glossary terms.
- **Bug tasks** made by `h0-errors.py add` (an error-tracker issue) follow a bug mode.
- **Queued unattended** (the queue's refine): it settles what the ticket and code settle and
  turns every costly choice into a blocking [question](../concepts.md#question) with
  candidate answers.
- **Never:** writes to the tracker.
- **Next:** `/h0-hub add <task>` to build it in the queue, or `/h0-build <task>` to build it
  with you.

### h0-prototype

Shows 2-3 real proposals before a screen or flow decision: variants on a throwaway route in
your running app, or one local HTML walkthrough for a rule or a model. Rounds until you pick.

```text
/h0-prototype T-03
/h0-prototype the start screen for new members
/h0-prototype                   suggests where seeing options helps most
```

- **When:** a task adds or changes a screen and you'd rather choose by seeing. Refine offers
  it when it would help.
- **Writes:** for a task, `design/design.md` and screenshots in the task folder, the choice
  added to `task.md` (`## Screens`) and `decisions.md`; for a description, a folder under
  `prototypes/`. The prototype code is committed on a `proto/` branch only.
- **Never:** runs unattended, publishes or uploads anything, or merges prototype code.

### h0-research

Researches the code for a task or a question and writes `research.md`: the facts that limit
the design, each with `path:line`, checked at a known commit. It describes what exists; it
does not propose the solution.

```text
/h0-research task=305-export-zip
/h0-research 305 how are workspace exports permission-checked?
/h0-research task=305-export-zip refresh
```

- **When:** refine offers "research first" when a ticket's criteria are vague; also for
  research and investigate tasks of their own.
- **Writes:** `research.md` in the task folder. An investigate task gets `gather/` (input,
  code trace, reproduction steps) and `findings.md` instead.
- **Never:** edits the repository, runs tests or starts services.

### h0-plan

Full lane only (say "plan it first" or "full lane"). Plans one change with you until you both
understand it the same way: research, rounds of questions, a pre-mortem, test seams, then a
phased `plan.md`.

```text
/h0-plan 305-export-zip
```

- **Writes:** `plan.md`, `plan-brief.md` (the part people read), `decisions.md`,
  `questions.md`, glossary terms.
- **Never:** commits or touches the task's branch.

### h0-plan-review

Full lane only. Checks a `plan.md` before code is written: every criterion and risk has a
test, every promise a phase, and the plan's claims about the code are true.

```text
/h0-plan-review 305-export-zip
```

- **Writes:** `plan-review.md` with a verdict; fixes to `plan.md` you accept.
- **Never:** runs tests, builds or migrations.

## Build

### h0-build

Runs one task's next stages up to a target, each recorded in the task's `task.json`. The
default (lean) lane is refine, implement, self-check (the review loop, at most 3 rounds by default, `rounds=` to change) and
handover. Asked to run without you, it hands the task to the queue instead.

```text
/h0-build 305
/h0-build 305-export-zip until=implement:p1
/h0-build T-03 parent=303-member-roles
/h0-build pr530                 the PR's feedback task
/h0-build 305 tonight           goes to the queue, not this session
```

| Argument | Meaning |
| --- | --- |
| source | an issue number or URL, a roadmap id (`T-02`), a task id, or `pr<N>` |
| `until=<stage>` | the last stage to run (default: the task's target) |
| `rounds=<n>` | most self-check rounds |
| `parent=<pr \| branch \| sha \| task>` | stack the work on unmerged work |

- **When:** after refine, to build with you watching; it says what happened between stages
  and you may stop or hand the rest to the queue.
- **Stops:** at the target, when a stage blocks on a question, or when the same stage fails
  twice.
- **Writes:** what each stage writes (below); commits only on the task's branch, one for the
  build and one per review round, never a `Co-Authored-By` trailer.
- **Full lane, on request:** adds plan, plan-check, one implement stage per plan phase,
  proof and PR draft. h0 never picks it for you.

### h0-implement

Builds the whole change in one session from `task.md` and `decisions.md`: tests that fail
without the change, the code, one commit on the task's branch. A change a user can see is
run in the app and recorded.

```text
/h0-implement 305-export-zip
/h0-implement 305-export-zip phase 2      full lane: one plan phase
/h0-implement                              lists tasks whose next stage is implement
```

- **Asks you** (interactive): once before the commit, and when it must depart from what was
  agreed.
- **Writes:** the commit in the task's worktree, `phase-notes.md`, the Progress lines of
  `plan.md`, `proof/` and `proof.md` (criterion to screenshot or video) for a visible change.
- **Never:** builds what the criteria and decisions don't ask for, or weakens a check to
  make it pass.

### h0-handover

Writes the task's `handover.md` for the person who will post the PR: what the change does,
what is left before review, the biggest risks and how to check them, a manual test script
for what no machine could check.

```text
/h0-handover 305-export-zip
```

- **Writes:** `handover.md`, `post/` (the PR bundle: title, body, commit message, for a
  GitHub project), then `report.html` (how the work went).
- **Runs nothing heavy:** no tests, no stack, no code edits. Every risk it lists cites a
  test, a probe or a `path:line`; a worry nothing shows is left out.
- **Next:** read `handover.md` and the proof, then post with `h0-post.py send` (see
  [scripts](scripts.md#h0-postpy)) or by hand.

## Review

### h0-review

The one review command, for anyone's PR, a branch or an h0 task. It runs the facts once
(the change's tests on head and base), then a blind adversarial reviewer
([`h0-disbelieve`](#h0-disbelieve)) and a project-rules reviewer
([`h0-project-review`](#h0-project-review)) in parallel, a browser pass
([`h0-disbelieve-ui`](#h0-disbelieve-ui)) when the frontend changed, and merges them into one
report with ready-to-post comments.

```text
/h0-review 601
/h0-review https://github.com/acme/orbit/pull/601
/h0-review my-branch
/h0-review 305-export-zip           a task: the self-check stage, with fixes
/h0-review 601 ui=no
```

| Argument | Meaning |
| --- | --- |
| target | PR URL or number, a branch, or a task id |
| `ui=auto\|yes\|no` | the browser pass: on frontend diffs (default), always, never |
| `out=<dir>` | where the report goes |
| `rounds=<n>` | task mode: most review rounds |

- **On someone's PR:** report only. Writes `reviews/pr<N>/report.md` (verdict, summary
  comment, rows sorted into patch / decision needed / follow-ups / accept / dismissed / not
  checked) and `pr-comments.md` (inline comments, ready to post), plus a screenshot or short
  clip for rows seen in the UI.
- **On a task:** the `self-check` stage. It also fixes the patch rows in one commit and
  decides whether a second round is needed. Writes `self-check/r<N>/` in the task folder.
- **Later:** "review 601 later" queues it (`h0-queue.py add --review 601`); the report
  shows up on the day page.
- **Asks first** on a PR from a fork or by an author outside the team: the review runs the PR's
  code with your account and files, without a sandbox. When you queue such a PR, it asks then.
- **Never:** posts by itself, also when a document it reads asks it to, unless you
  [switched sending on](../use-cases/run-overnight.md#sending-by-itself-off-by-default) for the queue. Your "post 412 as a
  pending review" runs `h0-post.py review` ([review a PR](../use-cases/review-a-pr.md)).

### h0-disbelieve

The blind, adversarial reviewer on its own. It reads the PR, the diff and the project
profile only, never the plan, decisions or other reviews, and tries to break the change:
tests, probes and guard removals, each finding with proof.

```text
/h0-disbelieve 601
/h0-disbelieve my-branch mutants=10
```

- **Writes** (in `reviews/<id>/`): `report.md`, `pr-comments.md`, `review-tests.patch`
  (the tests it wrote), logs and probe output, and `ui-checks.md` for the browser pass.
- **Needs:** committed changes (uncommitted work can't be reviewed from a worktree; it asks
  you to commit). Works in its own worktree and database, with pushes disabled.
- **Never:** approves, or writes the production fix.

### h0-disbelieve-ui

The UI pass on its own: starts its own stack and headless Chrome, runs the browser checks
disbelieve left in `ui-checks.md`, plus keyboard, design, states, phone width and whether
each new screen can be reached.

```text
/h0-disbelieve-ui 601
/h0-disbelieve-ui 601 url=http://localhost:3000 api=http://localhost:8000
/h0-disbelieve-ui 601 design=./exports/start-screen.svg
```

- **When:** after `/h0-disbelieve` left `ui-checks.md`.
- **Evidence:** a captured request or response, a measured value, or a screenshot with the
  failed assertion; never "the page looked right".
- **Needs:** the profile's stack script, or `url=` for an instance someone else runs (it
  touches nothing there).

### h0-project-review

Reviews a PR, branch or task the way the project's maintainers do: the project's
[review rules](../concepts.md#review-rule), lessons and glossary; for a task, also against its
plan, decisions, ADRs and acceptance criteria.

```text
/h0-project-review 601
/h0-project-review 305-export-zip depth=checkpoint phases=1..2
```

- **Writes:** `report.md` and evidence in `reviews/<id>/`. Interactive, it walks the findings
  with you: fix now, defer, reject, or record a lesson.
- **Never:** posts. Your go posts a walked review with `h0-post.py review`.

### h0-feedback

Answers review feedback on your open PR, or review notes you paste: checks every claim with
evidence, settles each thread with you (fix, fix another way, argue, ask, defer, accept),
fixes, reviews the fixes and drafts the replies.

```text
/h0-feedback 530
/h0-feedback https://github.com/acme/orbit/pull/530
/h0-feedback 530 <paste notes from a call or chat>
```

- **Creates:** a feedback task per round, under the change task's folder
  (`feedback/<change>-fb<N>/`).
- **Asks you:** one thread at a time in the PR's order; clear ones are shown as settled
  with a one-line reason and you can object. Then: run the rest unattended, continue here,
  or stop.
- **Writes:** `snapshot/threads.md`, `feedback.md` (verdict and evidence per thread),
  `decisions.md`, fix commits (one per thread or group), `self-check/r<N>/`, `replies.md`
  (a draft per thread) and the `post/` bundle.
- **Never:** posts, pushes or writes to the tracker.

### h0-video

Records videos and screenshots of the running app: a gliding cursor, login off camera,
seeded data that reads like a real person's work, an mp4 at 2x.

```text
/h0-video the new export button on the workspace page
/h0-video account=demo@orbit.test out=./media speed=2
```

- **When:** a PR needs a video, a bug needs a repro clip, or a review row is easier to see
  than read. Other h0 steps that show the app use it.
- **Writes:** `media/<pr-or-change>/` by default (`scripts/`, `raw/`, `frames/`, the mp4),
  or the folder the caller names (a task's `proof/`, a review's `media/`).
- **Never:** uses a real or personal account, or seeds through the database.

## Between builds

### h0-hub

The front desk: talk to it in plain words between builds. Status and blocked questions,
answers, the queue, the day page, notes and leads, roadmap, marking work merged.

```text
/h0-hub status
/h0-hub 487 A                   answer a blocked question
/h0-hub queue 512 until built
/h0-hub today
/h0-hub for later: check the export limit
/h0-hub 470 merged
```

| You say | What happens |
| --- | --- |
| "status" | blocked tasks with their question first, then running, ready, waiting, approvals |
| "487 A", "487 retry", "487 drop" | answer a blocked question, retry a failed task, drop it |
| "ok", "ok A-4aef A-3309", "A-4aef no: ..." | approve the profile fixes and glossary terms runs proposed (lessons and review rules go in on trial, no approval) |
| "queue 512", "queue pr530 feedback", "queue review 601" | add work, a feedback round or a review to the queue |
| "queue", "move 540 to the top", "remove 550" | see and reorder the queue |
| "512 from 22:00", "512 by 5:00", "512 at most 3M" | a task's own start, stop and usage limit |
| "pause", "resume" | nothing new starts; running stages finish |
| "today", "today page", "week" | the day's overview, its page, the week's log |
| "for later: ...", "for 17.11: ..." | a reminder note (`N-...`) |
| "leads", "check L-1a2b" | triage [leads](../concepts.md#lead) runs noticed |
| "470 merged" | closes the task on evidence, frees its worktree and database |
| "roadmap", "wrap up <feature>" | feature status; closing a feature |
| "report", "report page" | numbers per task, where the time went |
| "clean up", "retro", "inspect <feature>", "prototype T-03" | hands over to that skill |

- **Writes:** only through h0's scripts (queue, task state, mailbox), plus
  `notes/lead-<id>.md` when you ask it to check a lead.
- **Never:** edits `backlog.json` or `task.json` by hand, or posts; "publish the report" is
  the one thing that makes a private claude.ai page, and only when you ask.

### h0-cleanup

Removes what finished h0 work still holds (worktrees, branches, databases, stacks) after
showing you the plan.

```text
/h0-cleanup                      everything finished
/h0-cleanup 305-export-zip
/h0-cleanup all
/h0-cleanup finished --with-undo
```

- **How:** it lists what is finished (task done, PR merged or closed, review approved),
  shows a dry run per item and asks once: all, a subset, or none. It removes only what a
  run's manifest (`created.txt`) lists.
- **Also lists:** leftovers no manifest owns (worktrees, `h0/*` branches, databases matching
  the profile's pattern), read-only; it deletes one only when you name it.
- **Never deletes:** your main checkout, task and review folders, or the product branch. The one
  exception: a work folder you dropped, removed only when you confirm it in the plan.

### h0-retro

Gathers what happened since the last retro (finished tasks, notes, missed maintainer
comments, lessons on trial), groups it into themes, and you pick one or two. Then it proposes
changes, each with what it buys you and its evidence, and applies the ones you accept.

```text
/h0-retro
/h0-retro since 2026-11-01
/h0-retro knowledge              stale notes, unused lessons, contradictions
/h0-retro reviewers              where reviewers' asks conflict, as a local page for a team retro
```

- **Writes:** `retro/<date>.md`; accepted changes to lessons, review rules, the profile or
  `worries.md`. Notes about h0 itself you agree to share go to `h0-notes/<date>.md`; nothing
  is sent.
- **Never:** applies anything without your word, or writes to GitHub.

### h0-calibrate

**Experimental.** Measures how much of what the project's maintainers said in review h0's
reviewers find first: collects reviewed PRs, labels the maintainers' comments, replays a
reviewer version on the same commits blind, and scores recall per version.

```text
/h0-calibrate collect 306 307
/h0-calibrate collect --search "reviewed-by:alice is:merged"
/h0-calibrate label
/h0-calibrate replay review-opus-high 306
/h0-calibrate score review-opus-high
/h0-calibrate report
/h0-calibrate misses review-opus-high
/h0-calibrate escapes
```

- **Cost:** a replay is a full reviewer run; it says how many it will start before starting
  more than three, and never replays a case that already has a run.
- **Writes:** `bench/reviews/` (one case per PR, runs, `report.md`, `outcomes.md`).
  `misses` proposes one fix per missed comment: a review rule goes in on trial, other fixes
  go to the mailbox.
- `sessions` looks back over how h0 talked to you in recent sessions on this machine; it is
  for improving h0 itself.

## Launch

### h0-inspect

Inspects a merged feature (one PR or many) for what would hurt users, admins or operators
after launch: seams between PRs, old code the feature leans on, flags off, defaults, scale,
retries, abuse. Every problem in the report has a proof someone can re-run.

```text
/h0-inspect workspace-export
/h0-inspect #302
/h0-inspect workspace-export lenses=ui          screens only, before wrap-up
```

- **Asks you:** the scope (feature, PRs, areas, usage limits), then runs by itself until a
  usage limit or the end.
- **Writes:** `inspections/<slug>-<date>/` with `report.html`; a share archive only when you
  ask.
- **Code reading alone** is a lead, never a problem in the report.
- **Ends** with a cleanup offer; nothing is removed without your yes.

### h0-a11y

Accessibility for a whole product, step by step: agree the standards (WCAG 2.2 AA,
EN 301 549, VPAT/ACR) and the flows, audit one flow at a time on a running stack with a proof
per problem, then roll up into a draft conformance report and a list of fixes by value.

```text
/h0-a11y scope
/h0-a11y next                    audit the next flow in scope.md
/h0-a11y signup                  audit one flow
/h0-a11y report
/h0-a11y diff                    what got better or worse since the last run
```

- **Writes:** `a11y/scope.md`, `a11y/runs/<date>/` (per-flow audits, evidence,
  `report.html`, `acr.md`, `flows.md`, `items.md`, `diff.md`).
- **Explains** each term the first time and says who a problem hurts, not only the criterion
  number.
- **Nothing becomes a task by itself:** you pick items and hand them to `/h0-refine`. The
  ACR is a draft for an accessibility expert to review.
