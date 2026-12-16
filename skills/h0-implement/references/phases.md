# h0-implement: one plan phase per stage (full lane)

Part of `h0-implement/SKILL.md` ("Full lane"), kept here so the skill survives a context compaction. `$H0`, `TASK_DIR`, `RUN_DIR`, `WT`, `BRANCH` and `<id>` mean what the skill says; §-numbers are the skill's.

On lane `full` the task has a phased `plan.md` (h0-plan, checked by h0-plan-review) and each `implement:p<N>` stage builds one phase of it: its Changes, Tests, Checks and Manual. The plan says what to build; this skill decides only how, inside it. A change outside the feature only as `## Scope of the diff` allows, in its own commit `fix(<id>): <what> (along the way)`. In `plan.md` only the Progress boxes change.

N is `stage=`'s number, else the user's `phase N`, else the phase holding the first `- [ ]` of Progress. Done check: every Progress box of phase N reads `- [x] … — <sha>`, the sha is on the task's branch, and `result.json` reports no diff guard block.

| reads in `TASK_DIR` | writes |
| --- | --- |
| `plan.md`, `task.md`, `decisions.md`, `phase-notes.md`, the mailbox; the glossary (`<ctx>/project/glossary.md`, `<WORK>/glossary.md`); UI phases: the app map (`h0-appmap.py show`), the UX baseline | commits on `BRANCH` in `WT`; Progress ticks in `plan.md`; `phase-notes.md`; after a `[checkpoint]` phase `self-check/cp<N>/`, `ledger.md`, `follow-ups.md`; app map screens (through `h0-appmap.py set`) and glossary code names the phase settles; `RUN_DIR/partial-p<N>.patch` on failure; `decisions.md` (`By: implementer`) and `questions.md` for departures |

Interactive: one stop per phase before the commit (§5), one after a checkpoint review, and a departure that changes what was agreed (§7).

## Start, after §1's worktree and watchdog

1. **Plan.** Read `plan.md` once, whole. Old layout (`### Success Criteria` under a phase, `#### Automated` / `#### Manual` in Progress, an `## AC map`): say "this plan uses the old layout; re-plan it with /h0-plan" and stop; a task stage ends `failed` with it.
2. **What it rests on.** The criteria phase N proves, `decisions.md`, earlier phases' notes, the glossary, `$H0/skills/h0-build/references/tests.md`, and the files phase N's Changes name with their callers and tests, read whole. A UI phase also: the app map, the sibling screen `## Screens` names, the UX baseline (`ux.baseline`, else `$H0/templates/ux-baseline.md`).
3. **Where it stands.** Phase N's boxes all carry a sha: the phase is built; check the sha is on the branch, run the checkpoint review if it is a checkpoint with no `self-check/cp<N>/fixes.md`, else end `done`. Boxes ticked without a sha: an earlier run got that far (`git -C "$WT" status`, `diff`); check its work and go on from the first open box.
4. **Still true?** Hold the plan's `## Starting point` facts for this phase's files against the code (signatures, callers, seams) before writing anything; a difference goes to §7.
5. **Checks proven on base** (the first phase only, before any code, when `results-base.json` is missing): on the task's stack (`h0-resources.py ensure <id> --stack --slot-wait 600`), `h0-checks.py run <id> --url "$FE" --api "$BE" --base`. Each broken check is corrected now, as `$H0/templates/acceptance-checks.md` "A wrong check" says. No stack: `base proof skipped: <why>` in the notes, go on.

## Tests

Only the tests phase N's Tests name (new, extend or existing) and the main path of the criteria it proves, by `tests.md`, through the seams and helpers `## Test strategy` names:

- Expected values from the criterion, the map row or the fixture inputs, never from running the code. Extend an existing test before adding one.
- Red first for new behaviour: the test fails, for the reason the row's "Fails if" gives, before the code exists. One that passes early is rewritten.
- Break it once for High-impact rows and the always-tested paths (locks and commit order, permissions and tenant access, deletion, migrations, job commit and cancel): a red-first run counts; else, once green, weaken the guarded line, watch it go red, restore.
- Each red run (command, failing assertion) goes into the phase notes. No h0 ids (`R-2`, `AC-3`, `D-4`) in code, test names or comments.

## Code

- Phase N's Changes, with the names the plan spells out. A rule `## Rule owners` names is called through its owner, never copied.
- A glossary term takes its entry's code name and UI label, never an _Avoid_ word; a clash with an existing name is named otherwise, with why in the notes; an entry with `code: –` gets the name used.
- Changes that name app map screens set them in the same phase (`h0-appmap.py set <id> --by <task id> --json '{…}'`, as `$H0/templates/app-map.md` "Keeping it current" says), named in `notes`. A screen without the way in the plan promised isn't built: clicking to it from the start screen is one of the checks.

## Checks and manual boxes

Run phase N's Checks as written, and lint on the touched files, under §4. Tick a box (`- [ ]` → `- [x]`) once you saw its check pass.

**Manual boxes.** Do each yourself where a test client, a shell call or the task's stack reaches it; the stack only for a screen, once per phase (`h0-resources.py ensure <id> --stack --slot-wait 600`; `stack-stop <id>` after, also on failure; exit 3 is not run). Tick it with what you did and saw. The rest: interactive, the user at the stop; auto, ticked `(manual: not run)` and listed under "Manual checks left".

Commit message: `<type>(<id>): <phase title> (p<N>)`. Then append ` — <short sha>` to phase N's ticked boxes that have none; nothing to commit: ` — <HEAD short sha> (no diff)`.

## Checkpoint review

Only after a phase whose title ends in `[checkpoint]`, once its commit is made: a quick read-only look at phases 1..N against the plan while fixing is cheap. Folder: `TASK_DIR/self-check/cp<N>/`.

1. **Review**: h0-project-review `task=<id> depth=checkpoint phases=1..<N> base=<BASE_SHA> worktree=<WT> out=<folder> ids=<id>`, with the "checkpoint review" prompt of `$H0/skills/h0-build/references/prompts.md` (saved to `RUN_DIR/prompts/`), as one read-only subagent. Running as a subagent yourself (you can't start one): stop after the phase's commit, end `done` with notes `checkpoint review pending`, and the session that started you runs this section itself. Save the review as `report.md`.
2. **Triage** into `triage.md` by `$H0/skills/h0-build/references/reviews.md` "Triage", each claim checked in the code (a `needs run` row: run it; drop it when it passes): `patch` is fixed now (step 3); `follow-up` goes where its row says, `accept` to the ledger, `dismissed` stays in the report with a reason; `decision needed` is a `blocks: no` question, A keeping what the plan and the decisions say (the code keeps it meanwhile; self-check takes up the answer). Rows other than `dismissed` are confirmed bugs: each gets its `B-n` (the ledger's when it is known) and goes to `TASK_DIR/ledger.md`; a `dismissed` row keeps the reviewer's `P-n`. Interactive: show the verdict and one line per row, take `ok` or changes.
3. **Fix**: the `patch` rows by reviews.md "Fix" and §4, then phase N's Checks again; one commit `fix(<id>): Checkpoint <N> review fixes` by §5's rules; `fixes.md` (row, files, test, red run, pass counts). A fix that won't go green is reverted; its row becomes a question. Nothing to fix: `fixes.md` says so.
4. **Record**: a `Checkpoint:` line in the notes. Progress keeps the phase commit's sha.

Keep it cheap: the reviewer runs nothing and starts no subagents; fixes rerun only phase N's checks and the tests they touch. Past `deadline=` before it: outcome `stopped`, `partial: self-check/cp<N>/`; the next run of the stage does only this section.

## Phase notes

Append to `TASK_DIR/phase-notes.md` (read by the next phase, the reviews, proof and the handover):

```
## Phase 2: Download job and API — 3f2a9c1e

Changed: job type `download_user_template` attaches to a running job; registered in the frontend.
Departures: none | <where the code differs from the plan, why, D-id or Q-n>
Tests: `test_attaches_to_running_job` new (R-3), red first: `…::test_attaches_to_running_job` → second job started
Checks: `pytest tests/notes/test_export.py` 41 passed · backend lint clean
Manual: 2.3 two downloads 1 s apart → one job id in both
Manual checks left: none | <box>: <why not run>
Dirty paths left: none | <paths>
Checkpoint: cp2 Approve with fixes · 2 fixed (7b1d0e42), 1 follow-up, 0 asked
```

## When the plan doesn't fit

As §7, with the plan as what was agreed: interactive, A the adaptation or the re-plan when an agreement changes; auto, one that changes the criteria, `## Approach constraints` or a recorded decision is `blocks: yes`, A re-plan (`h0-task.py rewind <id> plan`), B the adaptation. Red checks: §8, the patch named `partial-p<N>.patch`.

## Finish

Interactive, the next step: `/h0-implement <id>` for the next phase ("go on" ends this stage and starts `implement:p<N+1>` here), after the last one `/h0-build <id>`, or `/h0-hub add <id>`. Auto `notes` add the checkpoint counts.
