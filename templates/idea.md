# Idea

A part of a big piece of work whose acceptance criteria can't be written yet. It lives in
`<WORK>/tasks/<T-id>/idea.md`, beside its roadmap entry (`kind: idea`). Without it, a part
that isn't ready to build has no place for what is already known, and the next refine starts
from the title again.

**One home per fact.** The roadmap entry holds kind, parent, owner, deps, size, status, the
outcome line and 2-4 lines of scope and worries; `idea.md` holds the prose and never repeats those.
Decisions several parts share live in `<WORK>/core.md` (`$H0/templates/core.md`) and are
linked from here, not copied.

**Becoming a task.** When the "Why an idea" list is empty, the criteria can be written:
refine creates the task as usual (its folder is named by the change id), moves this file
into it beside `task.md`, and replaces that section with one line pointing at `task.md`; the
entry loses `kind: idea` and gets its `change_id`. A task that turns out bigger becomes an
idea the other way: `kind: idea` on its entry, the same T-id, `idea.md` in its task folder.

## Format

```
# <T-id>: <title>

## In practice
<what someone does and sees once it exists, 2-5 sentences, in the project's terms>

## Problems it solves
- <who has the problem, what it costs them today>

## Size
<small | medium | big>, <how many parts it likely splits into and why>

## Worries
- <what could go wrong for users or data, and what would show it>

## Tech and risks
<the few facts from the code that shape it: what it builds on, what it changes for others;
links to core.md decisions and ADRs>

## Why an idea, not a task
- <what is missing before acceptance criteria can be written: an answer, a design, a part
  that must exist first; each one names who or what settles it>
```
