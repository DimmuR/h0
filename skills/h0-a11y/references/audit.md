# Audit one flow

Goal: every A and AA criterion that applies to this flow is either checked (with what was
done) or a finding (with proof), and the result is `flows/<flow>.json` that passes `check`.

## Setup

- A stack and browser exactly as h0-disbelieve-ui's "Before running anything" says (stack
  `start <main checkout or worktree> a11y-<flow>`, memory checks, users
  `a11y-<role>@example.test`, the project's Playwright, one browser at a time through
  `cap.sh`), recorded in `A11Y/created.txt`. The commit audited is the run's: write its SHA
  into the flow file.
- axe-core lives outside the project: `$TOOLS/axe/` (profile `tools`, default
  `<ctx>/tools/`), installed once with `npm init -y && npm i axe-core`. Inject it with
  `page.addScriptTag({ path: '<$TOOLS>/axe/node_modules/axe-core/axe.min.js' })`, then
  `axe.run(<scope>, { runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa'] })`.
- Seed data a real person would have (h0-video's **On screen**): empty tables hide most
  problems of a grid.

## Per step of the flow

1. **axe** in each open state (menus, modals, dropdowns, edit mode, errors shown), scoped to
   what the step shows. Save the JSON. A violation is a finding; `incomplete` results are
   leads you check by hand.
2. **Keyboard only** from the step's start: Tab/Shift+Tab, Enter/Space, Esc, arrow keys where
   the APG pattern says. Log `document.activeElement` (tag, role, name) after every key.
   Can the step be finished without a mouse? Focus visible each time (2.4.7) and not hidden
   behind a sticky bar (2.4.11)? No trap (2.1.2)? After a modal closes, focus back on its
   opener? Order follows the screen (2.4.3)?
3. **Accessibility tree** (`page.locator(...).ariaSnapshot()`): each control has a role and a
   name that says what it does (4.1.2, 2.5.3), state is exposed (expanded, selected,
   checked), a grid exposes rows, columns and headers (1.3.1), status messages are announced
   (4.1.3, an `aria-live` region or `role=status`).
4. **Against the APG pattern** for each shared component on the step: the keys and roles the
   pattern requires; a missing one is a finding on the component, not on the flow.
5. **Visual**: zoom to 200% and a 320 px wide viewport (1.4.4, 1.4.10: nothing lost, no
   two-way scrolling except data tables and grids), text spacing override (1.4.12), forced
   colors / high contrast (`page.emulateMedia({ forcedColors: 'active' })`), non-text contrast
   of borders and icons (1.4.11), target size at least 24 px (2.5.8), drag operations have a
   single-pointer alternative (2.5.7), hover content dismissable and hoverable (1.4.13).
6. **Forms and errors**: labels (3.3.2), errors named in text and tied to the field (3.3.1,
   3.3.3), nothing re-asked that was entered before (3.3.7), login without a cognitive test
   (3.3.8).
7. **Authoring tools (EN 301 549 11.8)**, only on flows where users build what other people
   use (an app or site builder, a form builder, a dashboard) and on content the product
   ships (templates): 11.8.2 the builder lets the author make conforming output (alt text
   field for images, heading levels, labels for inputs, link text) and its defaults conform
   (default theme contrast, focus ring); 11.8.3 accessibility information survives copy,
   duplicate, import and export; 11.8.4 if it has an accessibility checker, it helps repair;
   11.8.5 the product's own templates, as published, conform. A failure is a finding with
   the EN id in `criteria` (with the WCAG id when the output fails one).

Stop a step early when a blocker makes the rest unreachable by keyboard: record the blocker,
check the rest with the mouse so its other problems still show, and mark those findings as
found after the blocker.

## Judging

- **Severity** by what it does to a person: **blocker** = they cannot finish the step (no
  keyboard way, unnamed control a screen reader can't identify, focus lost or trapped);
  **serious** = they finish with great effort or miss important information (error not
  announced, focus invisible, contrast far below); **moderate** = harder or confusing but
  doable; **minor** = annoyance, polish.
- **Effort**: small (a label, an attribute, a colour token), medium (a component's keyboard
  handling, focus management in one place), big (a component rebuilt to its APG pattern, a
  new interaction for drag-only actions). Size only, never time.
- **Design call** (`design`): would the fix change what people see or how something
  works, so product or design must decide before it is built? **likely** = new or moved UI
  (a "show as table" toggle, move buttons instead of drag, a narrow-screen layout), a changed
  key or click behaviour people already use, brand or default-theme colours; **maybe** = a
  visible but small choice (focus ring style, a darker shade of a palette token, underlined
  links, where focus lands after an action, a new toast); **none** = invisible to sighted
  mouse users (roles, names, labels, lang, alt, live regions, a link turned into a button
  that looks the same). Say why in `design_why`.
- One finding per fix: the same component problem seen at three steps is one finding with the
  steps listed, and the same `key` it has in every other flow (`<component>:<criterion>:<what>`,
  lowercase, stable across runs).

Then write `flows/<flow>.json` (`findings.md`), run `check`, and roll up.
