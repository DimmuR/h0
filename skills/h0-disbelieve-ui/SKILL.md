---
name: h0-disbelieve-ui
description: "h0: the UI pass of a review: runs its own stack and headless Chrome for the browser checks disbelieve left in ui-checks.md, plus keyboard, design, states, phone width and reachability. Use after disbelieve left ui-checks.md, or when asked for a UI pass."
argument-hint: <review id> [out=<dir>] [ids=<task id | folder>] [worktree=<path>] [url=<frontend> api=<backend>] [design=<path|figma url>]… [app-map=<path>] [keep=yes]
---

# Disbelieve — UI pass

<!-- h0:preamble-blind -->
## h0 context (run first, blind)

This skill is part of h0. It reads project facts from the git-excluded `_h0_context/` but
stays blind to everything decided about the change:

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. Run `"$H0/scripts/h0-ctx.sh"` (no arguments) from the working directory. It prints
   `KEY=value` lines: `H0`, `MAIN`, `CTX`, `PROFILE`, and `HAS_<FILE>=0|1` for optional
   project files (`HAS_REVIEW_RULES`, `HAS_APP_MAP`, …): never read one marked 0. Exit 3: no `_h0_context` here (`/h0-init` creates it); use the
   repository's own conventions (justfile, CI config) and say so in the report.
3. Read `PROFILE` only: default base, worktree root, env file, database commands and
   forbidden databases, test commands and gotchas, stack script, browser settings,
   resource caps. Do **not** read `LESSONS`, work folders, tasks, runs, decisions or any
   other file under `CTX`, except files your caller names explicitly: blindness is the
   point of this review.
4. A denied tool call means: skip that step, say so in the report, carry on. Never get the
   same data or effect another way (another tool, WebFetch, curl, a script).
5. Shell rules (each is refused or kills your own call): wait for your background job with
   `timeout 540 bash -c 'until [ -f <done marker> ]; do sleep 10; done'`, repeated, never
   `sleep N; cat <file>`. `rm` only literal paths, never `$VAR/…` or a glob on a variable.
   Stop a process by the PID you saved (`echo $! > <dir>/x.pid`), never `pkill -f
   <pattern>` (it matches your own shell). Never `cat` an `.env*` file: read the one key you need
   with `grep -E '^KEY=' <file>`. `git grep`: options, `-e <pattern>`, revision,
   `-- <paths>`. `tail -n N`, never `tail -N` (refused with two files). As a subagent, report files (report, findings, summary, analysis) are
   your final reply, never a Write.
6. What the user reads (progress messages, summaries, finding lines, handovers): one line per
   point, the consequence for the user first (behaviour, data, stability, security, UI),
   then what happens to it: fixed now, fixed in the next round, not worth it (why, in a few
   words), or a follow-up. Mechanisms, test names and run counts stay in the files; give
   them when asked. Name things by what the user recognizes, not by how h0 or the code is
   built: h0's own words and statuses go through the word table (`<ctx>/project/words.md`
   when the project has one, else `$H0/templates/user-words.md`), and a code (its
   "Codes") never stands alone: what it is first, the code after it. Rated examples, when it exists: `$H0/_h0_context/machine/user-writing-examples.md`.
   Write all of it in the profile's `language` (natively, not translated), including the
   one-line progress notes and the lines other stages quote: findings, notes in
   `result.json`, fixes, follow-ups. Everything in the repository stays English: code,
   names, comments, tests, commits, branches, PR text. The product's own UI text follows
   the product (the glossary's labels).
7. Called without what this skill needs (no ticket, task or PR): don't report wrong usage;
   find the best next thing to do here (the hub's status, the roadmap, open tasks) and offer
   it as one question with a recommendation.
8. Nothing leaves the machine unless the user's current message asks for it: no push, PR,
   issue or comment, for the rest of the conversation.
<!-- /h0:preamble-blind -->

Review: `$ARGUMENTS`. `<stack>` below is the profile's `stack.script`, always
run with `H0=$H0` in its environment (its interface:
`$H0/skills/h0-init/references/scripts.md`). No stack script and no `url=`: mark every check "could not run:
no stack" and stop.

| Arg | Default | Meaning |
| --- | --- | --- |
| review id | required | the first pass's id |
| `out=` | `<CTX>/reviews/<id>/` | the first pass's output directory (callers that redirected it pass it here) |
| `ids=` | `out=` | where finding ids (`P-n`) come from: a task id, or a folder (`h0-task.py next-id`) |
| `worktree=` | `<profile worktrees.root>/review-<id>` | the checkout the stack runs from |
| `url=`, `api=` | none | use an instance someone else runs instead of starting one |
| `design=` | none | design sources: Figma URLs, or local exports (SVG preferred, PNG) |
| `app-map=` | none | the project's app map, rendered to a file by the caller (`h0-appmap.py show --full --out <file>`): project facts, not decisions about this change, so reading it keeps you blind; its rows marked with this change's task are claims to check |
| `keep=yes` | no | leave the stack running at the end |

Inputs: `<out>/ui-checks.md` (claims to check, and the list of new or changed
surfaces), the draft specs in `<out>/e2e/`, the commit recorded in
`<out>/report.md` (or the head the caller names, when the first pass's report is not
saved yet).

**Run as a subagent** (a caller gives `out=` and asks for the reports as your reply, such
as h0-build): the "UI pass" section and the `pr-comments.md` additions below are your
final reply, under `=== <filename>` lines, within the caller's line budget; never try to
write `report.md` or `pr-comments.md` yourself. The other files are written as usual.

## Before running anything

- **Commit.** `git -C <worktree> rev-parse HEAD` must equal the SHA in
  `report.md` (or the head the caller names), and `git -C <worktree> status --short` must be empty. If not,
  stop and say so — results against another commit are not evidence for this
  review.
- **Stack.** Unless `url=` is given, start one:
  `<stack> start <worktree> dui-<id>`
  (`<id>` lowercased, `[a-z0-9-]` only). It checks free memory first
  (`resources.stack_min_free_gb`), takes free ports from `stack.spare_from`,
  migrates the worktree's own database and runs the whole stack in one
  memory-capped scope, so the developer's stack on `stack.user_ports` keeps
  running untouched. It prints `FE=`, `BE=`, `SHA=`.
  Exit 3 (not enough memory) or 4 (did not come up, logs path printed): mark
  every check "could not run" with that reason, finish, and stop there.
  With `url=`: the instance is someone else's — confirm its checkout's HEAD
  equals the reviewed SHA, touch nothing that exists, and never restart it.
- **Memory.** Before each browser launch run `<stack> mem`
  (`resources.browser_min_free_gb` free); on exit 3 wait a minute and retry
  twice, then mark the check "could not run: memory". One browser at a time,
  launched through `"$H0/scripts/cap.sh"`. No load or stress probes.
- **Users and data.** Create every user the checks need with
  `<stack> user dui-<id> <email> <password>` (prints a token for API
  seeding), emails `dui-<role>@example.test`. A check that needs an admin
  uses `dui-staff@example.test`, given its rights the way the profile's
  gotchas say (on this review's own database only). Seed through the API with
  those tokens. Each check gets its own
  workspace; nothing existing is read or changed.
- **Browser.** The Playwright library from the profile's
  `browser.node_path` (`NODE_PATH=<it> node <script>`; never run anything
  else from the main checkout), the profile's `browser.executable` (else
  `which google-chrome chromium`), headless, one script per check under
  `<out>/ui/`, built on the project's helper library (`$H0/templates/helpers.md`: read
  its index first; a missing or broken helper is added or fixed there, in this run; before
  returning, `python3 -I "$H0/scripts/h0-helpers.py" check <ctx> <out>` prints any it re-wrote). Translate the first pass's draft specs into these scripts; run
  a spec with `npx playwright test` only when it needs the e2e fixtures,
  from `<worktree>/<paths.e2e>` with the environment the profile's gotchas
  name for pointing e2e tests at a stack.
- **Runs cost minutes, so rerun only what failed.** A script with many steps takes a step
  filter (`--only 53,61`) and writes each step's result as it goes; after a fix to the
  script, rerun the failed steps, not the whole script (one 74-step script rerun whole five
  times took 37 of a pass's 56 minutes). Short waits: `page.setDefaultTimeout(5000)` and
  10 s for a navigation, so a wrong selector fails in seconds, not 30.
- **Capture** in every script: each request and response (method, URL,
  status, payload, response body for API calls) via `page.on('request')` /
  `page.on('response')`, console errors, and a screenshot per step that
  matters, all saved under `<out>/ui/<check>/`. Screenshots through the h0
  recorder (`V.shot`, `$H0/skills/h0-video/SKILL.md` **On screen**): seeded data
  reads like a real person's work.

## What convinces me, and nothing else

The captured request or response, a measured value, or a screenshot with the
assertion that failed — never "the page looked right". A check passes when
the observed payload, measurement or screen matches the stated behaviour; it
is a finding when it doesn't, and then the first line says what the user sees
and what was actually sent.

There is one instance, so there is no base comparison here. Each check
reports actual versus stated; if the first pass recorded what base did,
compare against that text and say it is a text comparison.

## The checks

A 375px step runs only when `ux.phone` is `required` or `best-effort`, and only for what
the width can change: layout, overflow, what is visible or reachable, tap targets. A check of
what the app sends or stores (a request payload, an event, saved data) runs at one width:
the same code sends the same thing at 375px. When a phone step runs, it runs in the same
script as the desktop one, in a second browser context at the same time, not as a second run.

**One page per kind.** A claim about "every page" (a route guard, a layout, an event sent on
each page) is checked on one page of each kind the app has (list, detail, form, settings,
admin, public) plus every page the diff names; the other pages of a kind go in the report's
"Not checked" list with the reason.

1. **Every entry of `ui-checks.md`**, as written there.
2. **Standing checks, on every new or changed surface** — each control,
   menu, modal, form and page the diff adds or changes (the first pass lists
   them; add any it missed from the diff's components and templates).

   **Keyboard.** Tab reaches it; Enter/Space activates it; Esc closes an
   overlay and focus returns to its opener; while disabled or pending it is
   inert to the keyboard (native `disabled` or `tabindex=-1`, not only
   `pointer-events`); the app's global shortcuts behave with the overlay
   open, hidden and closed. Evidence: a log of `document.activeElement`
   (tag, text, role, aria-label) after each keystroke, and a screenshot at
   the step that fails. A gap the PR body declares is still reported, marked
   `declared`, with what the base did there (the merge decides, not you).

   **Accessibility (never blocks).** In each open state of each new or changed surface:
   axe-core scoped to the surface (`$H0/skills/h0-a11y/references/audit.md` § Setup says how
   to get and run it; not installed: "could not run: axe not installed", with that command),
   each control's role and name in its `ariaSnapshot()`, focus visible on every focused
   element, targets at least 24 px. Only what this change adds or makes worse than the base;
   what the base already had is one line "the base has N more". Each row names who it stops
   ("screen-reader users hear only 'button'"), the criterion id from
   `$H0/skills/h0-a11y/references/criteria.md`, and the axe rule or snapshot as evidence, and
   is tagged `[accessibility]`. Keyboard rows stay under Keyboard above, as before.

   **Hit areas and short screens.** A control hidden until hover or focus
   (opacity 0, visibility) must not take clicks or taps while hidden:
   `document.elementFromPoint` at its spot, and a tap with touch emulation,
   show what receives it. Every overlay the surface opens (dropdown, menu,
   popover) opened inside its real scrolling container at a short viewport
   (1280×600) and at 375px: cut off or clipped by the container is a finding;
   compare with how the sibling's overlays handle the same container.

   **State walk in forms and modals.** For each selector or toggle the diff
   adds or changes (a workspace, an application, a filter, a mode), change it
   and record what the rest of the form keeps, resets or selects by itself.
   A choice that silently jumps to "everything", keeps values that no longer
   apply, or differs from the sibling form is a finding. Evidence: the form's
   values before and after, a screenshot of each.

   **Design fidelity**, when a design exists: `design=` args, else Figma
   links in the PR body, the linked issue or the plan. Read the frame's
   numbers (the Figma tool's `get_metadata` / `get_design_context` only when the profile's
   `tools_allowed` lists `figma`;
   a local SVG's element boxes; a PNG measured at its export scale). Render
   at the frame's width, at 375px, and with classic scrollbars; measure with
   `getBoundingClientRect` and computed style — container width, paddings,
   gaps, column count, font size — and check every text clamp
   (`scrollHeight > clientHeight`) over **all** real content the layout
   shows, not a sample. Evidence: a table element | design px | actual px |
   Δ, plus every clipped item. A Δ above 2px or clipped text is a finding
   unless the PR or plan records the deviation. No design: say so, skip.

   **Actors × states × entry points.** Build the matrix from the branches
   the diff adds in the UI (permission, flag, state and empty checks in the
   changed components) — typically 4–8 cells: actors (anonymous, fresh user
   without a workspace, member without the permission, owner, staff), states
   (empty, flag off, the async job finished / failed / cancelled on every
   surface that shows it), and each entry point (navigation, direct URL,
   reload, Back). Per cell: count the requests an action sends (and at ~50
   items when the surface lists things: fan-out is a finding); make each
   request fail alone once (`page.route` → 500) and record what the user
   sees and what persisted; hold each mutating request pending, then close
   and reopen, switch entity, resubmit. Evidence: the request log (count,
   max in flight) and a screenshot per cell.

   **Same menu everywhere.** For each entity the diff touches, list the actions
   each actor gets in every place its menu or buttons open (the row's ⋮, the
   details view's ⋮, a standalone page, a context menu). An action the same
   actor gets in one place and not in another is a finding, unless the PR or a
   decision says why. Evidence: the table actor × place × actions.

   **Layout sweep.** In each open state of each new or changed surface, run
   `$H0/templates/ui-sweep.js` (`page.evaluate`) with classic scrollbars
   (Chromium launched with `ignoreDefaultArgs: ["--hide-scrollbars"]`) at the
   design's width, 1280×600 and 375px: a scrollbar inside a small container, a
   double border at the end of a list, text cut off without an ellipsis. Its
   rows are leads; each one you keep says what the user sees.

3. **The app as a whole**, when a surface is a page or changes the navigation (a route, a
   menu, a layout): read `references/app-as-a-whole.md` now and follow it (reachable,
   consistent with its sibling, states and phone, app map).

## Finish

- Append to `<out>/report.md` (as a subagent: return it, above) a "UI pass"
  section: the stack (URL, SHA, how started), then one line per check — done / finding / could not run (why) —
  with the artifact path. For check 3 add a "Screens" list: one line per new
  or changed page (name, route, how it was reached, its screenshot paths at
  full width and 375px) and the app map rows as observed.
- Each finding is a `P-n` from `python3 -I "$H0/scripts/h0-task.py" next-id <ids> P` (`ids=`
  from the caller, else `<out>`), like the first pass's.
- Add findings to `<out>/pr-comments.md` in h0-disbelieve's `references/outputs.md`
  shape: plain prose, consequence first, steps a person can follow to see it, nothing the
  author doesn't have (no scripts, no patch), `[non-blocking]` where outputs.md says.
- Mark each entry of `ui-checks.md` in place.
- Unless `keep=yes`: `<stack> stop dui-<id>`. Print the database's drop
  command (profile `database.drop`); don't run it.
