---
name: h0-a11y
description: "h0: accessibility for a whole product, step by step: scope the standards (WCAG 2.2 AA, EN 301 549, VPAT/ACR) and the product's flows with the user, audit one flow at a time on a running stack with a proof per problem, then roll up into a draft conformance report (ACR), flows by impact and a list of fixes by value; re-runs show what got better or worse. Use for accessibility, a11y, WCAG, EN 301 549, VPAT or ACR work, or h0-a11y."
argument-hint: "[scope | <flow slug> | next | report | diff]"
---

# h0-a11y

<!-- h0:load preamble question-format -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/question-format.md`: how decisions are put to the user (before the first question).
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

A company gets accessible step by step, not as one huge project: a scope it agrees to, audits
one flow at a time, a list of fixes ordered by value that feeds normal h0 work, and a draft
report management can use or not. Most users of this skill know little about accessibility:
explain every term the first time it comes up, in plain words, and say who a problem hurts
("a keyboard-only user can't open the row"), never only the criterion number.

Three rules hold everywhere:

- **Criteria are provided, never guessed.** Every criterion id and name comes from
  `references/criteria.md` (generated from GSA OpenACR data). A problem you can't map to a
  criterion there is still a finding, with criteria `[]` noted as "best practice".
- **Proof per finding, and how it was verified**: `axe` (the rule fired), `keyboard` (the
  key log shows it), `tree` (the accessibility tree shows it; what a screen reader would say
  is inferred), `screen-reader` (real speech captured), `reading` (code only: a lead, not a
  finding, unless nothing else can show it). The report says which.
- **Flows, not code paths.** A finding is seen in a flow step and fixed in a component. The
  same broken component in five flows is one item with one stable `key`.

## The folder

`A11Y` = `<ctx>/a11y/`:

| file | what |
| --- | --- |
| `scope.md` | standards and versions, areas, flows (slug, steps, public, usage), shared components, the sample, what is out; the user agreed to it |
| `runs/<YYYY-MM-DD>/flows/<flow>.json` | one flow's audit (`references/findings.md`) |
| `runs/<date>/evidence/<flow>/` | screenshots, clips, axe output, key logs, tree snapshots |
| `runs/<date>/report.html`, `acr.md`, `flows.md`, `items.md`, `rollup.json`, `diff.md` | written by the script, never by hand |
| `created.txt` | stacks, users, databases created, in `h0-cleanup.sh` format |

## What to do

Pick by `$ARGUMENTS` and what `A11Y` holds:

1. **No `scope.md`, or `scope`: scoping, with the user.** Read `references/standards.md` and
   `references/scope.md` now and follow them. Done when `scope.md` is written and the user
   said it's right.
2. **A flow slug, or `next` (or no argument with a scope): audit one flow.** Read
   `references/audit.md` and `references/findings.md` now and follow them. `next` = the first
   flow in `scope.md`'s order with no file in the latest run. Done when
   `python3 -I "$H0/scripts/h0-a11y.py" check <run>` prints `ok`, then roll up (3) and tell
   the user what this flow showed.
3. **`report`: roll up.** `python3 -I "$H0/scripts/h0-a11y.py" rollup <run>` writes
   `report.html` (the page the user opens: fixes with proof, flows, the ACR draft), and the same
   as text: `acr.md` (per criterion), `flows.md` (per flow, by impact) and `items.md` (one row
   per fix, best value first). Read `references/outputs.md` now for what each means and what to tell the
   user. A run may hold only some flows: unchecked criteria show "Not Evaluated".
4. **`diff`: since the last run.** `python3 -I "$H0/scripts/h0-a11y.py" diff <older run>
   <newer run>` writes `diff.md`: fixed, new, better, worse, criteria that changed. A fix
   counts only when the newer run checked one of its criteria again in a flow it was in.

A new run date starts when the user asks for a re-check after fixes; flows audited on later
days of the same campaign go into the current run.

## From items to work

`items.md` is the list. Nothing becomes a task by itself: when the user picks items, hand
them to `/h0-refine` (one item as a change, or several around one component or journey as a
roadmap), with the item's key, evidence paths and criteria. Each fixed journey later gets the
review's accessibility check on its screens, so it doesn't slide back.

## Done

After a roll-up, put it on the project's artifacts (preamble rule 13): `--kind a11y --title
"Accessibility: <areas>" --summary "<who can't finish what, in one sentence>" --entry
<run>/report.html --file <run>/items.md --file <run>/acr.md --skill h0-a11y` (`--status partial` while scope flows are still unaudited). Then tell the user, consequence first: what a user with a disability can't do today in the flows
checked (worst first), how many items and which three give the most for the least effort,
what wasn't checked and why, and the path of `report.html`. Offer
`/h0-cleanup <run>` when the stack was started here. Nothing is posted or published; the ACR is
a draft that an accessibility expert reviews before any customer sees it.
