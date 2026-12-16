# h0-plan: 7. Write

Part of `h0-plan/SKILL.md` ("7. Write"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

`<task>/plan.md` exactly as `references/plan-format.md`, with `## Progress` as
`references/progress-format.md` (every box open). Then `<task>/plan-brief.md`, at most 60
lines, written for someone who wasn't in the conversation, consequence first:

```
# <title>: plan brief

Plan: `plan.md` · Criteria: `task.md`

## What changes for the user
<2-4 lines: what someone can do or see afterwards, and why it was asked for; new screens:
where they are and how people get there>

## Agreed
- <decision in plain words> (<who settled it: you, the ticket, an earlier decision, the conventions>)

## Not in this change
- <what a reader might expect, and where it went>

## How it could fail, and what the plan does
- <pre-mortem reason> → <the phase step or the test>

## How it is tested
- <seam: what it proves>
- the acceptance checks: <n> of <m> criteria, run against the app (fixed at refine)

## Phases
- <n. outcome [checkpoint]>, about <production lines>

## Still open
- <decisions taken without the user that they may want to see, low-confidence ones first; or "Nothing">
```

Check before finishing: `## Sources` lists everything read (the task's own sources among
them, or why one doesn't apply), every `## Phase N` has its `### Phase N` in Progress with one box
per check and manual check, no checkbox outside Progress, every `AC-n` in the map, every
pre-mortem reason answered, for a UI change every new screen with a way in, and every
domain term, UI label and new name as the glossary gives it.
