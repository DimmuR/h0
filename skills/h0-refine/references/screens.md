# h0-refine: Screens

Part of `h0-refine/SKILL.md` ("Screens"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

Only for a task that adds or changes a screen; a backend-only task skips this. Facts
first, never asked:

- **The app map** (`h0-appmap.py show`): read it; missing, build it as
  `$H0/templates/app-map.md` says (from the code on the default base); behind the base,
  refresh it as that file says.
- **The rules a screen is held to**: the profile's `ux.conventions`, the review rules and
  lessons about UI, the baseline (`ux.baseline`, default `$H0/templates/ux-baseline.md`),
  `ux.phone`.
- **The sibling**: the existing screen closest to each new one in kind (a list, a detail,
  a form, a dashboard) and in place, from the map; cite its file.
- **A prototype already made** from a description, in `<ctx>/prototypes/*/design.md`, about
  these screens: offer it as the design source; taken, copy its folder into the task's
  `design/` and list `design/design.md` under `## Sources`.
- **Designs**, when any: the frames the task uses, read. Designs and strict UI
  requirements are requirements to validate, not the source of truth: follow them,
  unless they are inconsistent with the rest of the app, contradict themselves, or are
  plainly bad UX (a baseline rule broken with a consequence a user feels); then that is a
  question below, consequence first, the recommendation first. Never silently deviate,
  never blindly copy.

Then ask, in the question format, each real UX decision the task makes that the ticket,
the design or a recorded decision doesn't settle (category `ui` in `decisions.jsonl`):

- **where each new screen lives and how a person reaches it**: a menu entry, a link from
  which screen, both; A follows the baseline and the map. A screen reached only by URL is
  an option only with the reason it is deliberate;
- **the start screen**, when the task could change what people see first;
- **a menu**, when the map says the app has none and this task adds a third top-level
  screen (the map's Gaps);
- **phone**, only when `ux.phone` is not `no`: what the screen must do at 375px when it is
  `best-effort`, or when the screen is wide by nature (a big table, a chart);
- **each design-vs-app conflict**: "the frame shows a new kind of table; the other lists
  use the shared one: A keep the shared table (consistent, no new component), B build the
  frame's (matches the design, one more pattern to maintain)";
- **a gap the map shows on a screen the task touches** (an unreachable page, a missing
  state): fix it here or leave it, with its owner.
- **see it first**, when the task adds a screen, changes the start screen or changes a
  flow and has no design source: "want to see 2-3 proposals in the app before deciding?"
  Recommended yes for those, no for a small change to one screen. Yes: the screen
  questions it would answer wait; once the task exists (ids settled) and before the
  acceptance checks (question 8), run `/h0-prototype <task>` in this session (read
  `$H0/skills/h0-prototype/SKILL.md` and follow it), and its answers complete `## Screens`.
  No: `## Screens` gets a line `proposals: declined by user (<date>)`, so plan doesn't ask
  again.

What the user is not asked: anything the baseline, the conventions or the sibling already
settle (labels on inputs, an empty state, a confirm on delete); those are built that way
and named in one line of the closing summary, so the user can object.

The answers go into `task.md` under `## Screens` (step 4).
