# Check a feature before launch

This page shows two checks for a feature that is merged but not launched yet: `/h0-inspect`
looks for what would hurt users, admins or operators after launch, and `/h0-a11y` checks
whether people with disabilities can use the product. Use them when the PRs are in and you are
about to switch the feature on or hand it to customers.

Both work on merged code and a running copy of the app, prove every problem, and keep their
reports local. Nothing is posted or pushed.

## Inspect a merged feature

An inspection checks the code as it is now on your default branch, not a diff: the seams
between PRs, old code the feature leans on, and launch conditions (flag off, defaults, scale,
retries, abuse). Code reading alone is a lead, never a problem: every problem in the report has
a proof someone else can re-run (a failing test, a repro on a running stack with its output,
or a screenshot).

### 1. Agree the scope

```text
/h0-inspect <feature | #issue | PR list | work folder>
```

h0 finds the feature's merged PRs (open ones are listed apart, not inspected), the commit to
inspect (your default branch's tip), what the feature promises and where it says so, and what
is already known to be open. Then it proposes:

- **areas**: the PRs grouped by what they change together, one blind checker per area;
- **lenses**: checks across areas, picked by what the feature does: flag off or no provider,
  runaway loops, duplicate or lost effects, abuse (injected content, outbound requests,
  secrets), access, scale, lifecycle (copy, export, trash, delete), code health, UX gaps, and
  the UI;
- **size**: small, medium or big, said as the number of checkers and stacks;
- **limits**: your current usage, and the weekly % at which the run stops starting new stages.

You settle the borders and limits. `models=<stage>:<model>,…` picks a model per stage (`hunt`,
`validate`, `deep`, `leads`, `report`) when you want other than the main one. Once you say go,
it runs on its own.

### 2. What runs

1. **Setup**: a worktree and database per checker, the stacks the areas need, and a stub AI
   provider and mail catcher when the feature needs them.
2. **Hunt**: one blind checker per area. It sees the feature's promises and its area, never the
   known list or earlier results.
3. **Validate**: someone who didn't write a row re-runs its proof from the evidence alone,
   removes duplicates, marks what was already known, older than the feature, or made worse by
   it, and sets the final severity. A row nobody else could re-run is marked "self-checked
   only".
4. **Deeper pass** where the first hunt came back thin or where a problem would hurt most.
5. **Leads pass**: every open lead is proven, dismissed with the command and its output, or
   marked "couldn't settle because …".
6. **Report**.

Before each stage the run checks usage against your limits. At a limit it starts nothing new,
lets running checkers finish and writes the report with what ran. When usage can't be read, it
stops before the deeper pass and waits for you.

### 3. What you get

Everything is in `_h0_context/inspections/<feature slug>-<YYYY-MM-DD>/`. The page to open is
`report.html`: every problem in plain words, who can trigger it and how hard, what should
happen instead, and its proof cards (tests, outputs, screenshots), plus open questions that
are product choices and leads still open. It shows nothing about how the run worked.

At the end h0 offers to clean up the worktrees, databases and stacks it created; nothing is
removed without your yes. A shareable zip (the page plus every test at its repository path) is
made only when you ask for it.

### Screens only

```text
/h0-inspect <feature> lenses=ui
```

One area, the feature's screens, the UI lens only: every page, modal, menu and list of the
feature, with keyboard, states, phone width, design fidelity and whether each screen can be
reached. The hub runs it when you wrap up a feature ("wrap up <feature>" in `/h0-hub`). It
needs a stack.

## Check accessibility

`/h0-a11y` makes a product accessible step by step: a scope you agree to, one flow audited at a
time, a list of fixes ordered by value, and a draft conformance report (ACR). It explains each
term the first time it comes up, so you don't need to know the field.

Before the first audit, install axe-core once, outside your project:

```bash
mkdir -p <project>/_h0_context/tools/axe && cd <project>/_h0_context/tools/axe
npm init -y && npm i axe-core
```

### Steps

| command | what it does |
| --- | --- |
| `/h0-a11y scope` (or `/h0-a11y` the first time) | agrees the target (recommended: WCAG 2.2 AA, EN 301 549 as the legal reference) and the flows: what a user comes to do, start to end, with which are public and how often they're used. Public and daily flows come first. Writes `_h0_context/a11y/scope.md` |
| `/h0-a11y next` or `/h0-a11y <flow>` | audits one flow on a running stack: axe in each open state, keyboard only, the accessibility tree, the shared components against their ARIA pattern, 200% zoom and 320 px width, forced colours, target size, forms and errors. One session per flow |
| `/h0-a11y report` | rolls up whatever has been audited |
| `/h0-a11y diff` | compares a re-check after fixes with the earlier run |

Every finding says who it stops ("a keyboard-only user can't open the row's menu"), carries a
proof (axe output, a key log, a tree snapshot, a screenshot), says how it was verified, and
gets a severity (blocker, serious, moderate, minor) and an effort (small, medium, big). The
same broken component in five flows is one finding with one key.

### What you get

Each audit writes `_h0_context/a11y/runs/<YYYY-MM-DD>/flows/<flow>.json` and its evidence. The
roll-up writes, in the same run folder:

| file | answers |
| --- | --- |
| `report.html` | the page to open: fixes with proof, flows, the ACR draft |
| `items.md` | what to do next: one row per fix, best value for the effort first; shared components usually lead |
| `flows.md` | where users get stuck first: flows by impact |
| `acr.md` | per criterion: Supports, Partially Supports, Does Not Support, Not Applicable, or Not Evaluated (not audited yet) |
| `diff.md` | after a re-check: fixed, new, better, worse |

The ACR is a draft: an accessibility expert reviews it before any customer sees it.

### From fixes to work

Nothing becomes a task by itself. Pick items from `items.md` and hand them to `/h0-refine`: one
item as a change, or several around one component as a feature
([build a feature](build-a-feature.md)). When the fixes are merged, ask for a re-check: a new
run date starts, and `/h0-a11y diff` shows what got better or worse. A fix only counts for
flows the new run checked.

The UI pass of every [PR review](review-a-pr.md) also runs an accessibility check on the screens
a change adds or touches, so fixed screens don't slide back.

## What h0 will not do

- report a problem from code reading alone;
- post, publish or upload a report;
- give out the ACR as final;
- turn findings into tasks without you picking them.
