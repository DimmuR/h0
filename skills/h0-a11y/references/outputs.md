# What the roll-up says

`report.html` shows all of it on one page (fixes with proof first, then flows, then the ACR
draft); the `.md` files are the same as text.

- **`acr.md`**: one row per WCAG 2.2 A/AA criterion (plus the EN 301 549 criteria some flow
  checked), with the VPAT term:
  - Supports: checked in at least one flow, no finding anywhere;
  - Partially Supports: findings in some flows and passes in others, or only moderate/minor
    findings;
  - Does Not Support: a blocker or serious finding and no flow where it passes;
  - Not Applicable: only `not_applicable` reasons;
  - Not Evaluated: no flow checked it yet (a real VPAT allows this for AAA only, so the draft
    isn't ready to give out while any A/AA row says it).
  Remarks name the flows and how each finding was verified. It is a draft: say so every time,
  and that an accessibility expert reviews it before a customer sees it. Turning it into the
  official VPAT form (ITI's template, the edition scope.md chose) is a copy job once the rows
  are final.
- **`flows.md`**: flows by impact (severity × usage, doubled for public flows), with counts
  per severity and effort points. The question it answers: where do users get stuck first.
- **`items.md`**: one row per fix (the finding `key`), with every flow it shows in, the worst
  severity, effort and a fix hint, ordered by impact divided by effort. The question it
  answers: what to do next. The top rows are usually shared components.
- **`diff.md`** (after a re-run): fixed, new, better, worse, criteria whose status changed.

When telling the user, lead with people, not numbers: "A keyboard-only user can't edit a cell
or open a row's menu; screen-reader users hear 'button' for twelve unnamed icons", then the
three items with the most value for the least effort, then what wasn't checked yet.
