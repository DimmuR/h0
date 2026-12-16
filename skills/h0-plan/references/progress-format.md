# `## Progress` in `plan.md`

The last section of every `plan.md` and the only record of how far the build got. h0-plan
writes it once; h0-implement ticks it; everyone else (h0-plan-review, h0-project-review,
h0-build, h0-feedback's small fix plans, `h0_tchecks.py` done checks) only reads it.
[plan-format.md](plan-format.md) shows it in a whole plan.

## Shape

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

- One `## Progress` heading, at the end of the plan.
- Under it one `### Phase N: <title>` per `## Phase N:` of the plan, same number and title,
  same order.
- One box per check and per manual check of that phase, numbered `<phase>.<n>` from 1 in
  the phase's order. Manual boxes start with `manual:`. No `####` subgroups: a Progress
  with `#### Automated` / `#### Manual` is the old layout ([plan-format.md](plan-format.md#old-layout)).
- Only headings and boxes: no prose, no nested boxes, no owners or estimates.

## Who changes it

- h0-plan writes every box open (`- [ ]`) and never touches the section again, except when
  the user changes the plan before any box is ticked.
- h0-implement flips a box to `- [x]` as soon as it saw that check pass (a manual box only
  with what it ran and saw), and appends ` — <short sha>` to the phase's ticked boxes once
  the phase is committed. Ticked without a sha in the middle of a phase is normal.
- A number is never reused and a title never rewritten. A check that changes gets a new box;
  the old one is struck through: `- [x] ~~2.2 old title~~ replaced by 2.4`.

## Reading it

- Next step: the first `- [ ]` line. Current phase: the `### Phase` heading above it, or the
  last phase when none is open.
- Done: no `- [ ]` left. Completion: ticked boxes over all boxes.
- Nothing else stores this state: no side file, no comment markers in the plan.
