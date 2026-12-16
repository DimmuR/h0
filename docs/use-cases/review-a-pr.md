# Review a PR

This page shows how to review someone else's pull request (or your own branch) with h0: you get
one report where every problem has a proof, sorted by what to do with it, and comments drafted
for the author. Use it when a review lands on you, or before you ask others to review your branch.

h0 never posts the review unless you [switched sending on](run-overnight.md#sending-by-itself-off-by-default) for queued reviews. It writes the report and the comments; you read them, change what
you want, and post.

**A review runs the PR's code.** Its tests and the reviewers' probes run on your machine with your
account: your files, SSH keys and `gh` login are within reach of anything the PR adds. There is no
sandbox, only a memory cap. So for a PR from a fork or by an author outside your project's
`team` (OWNER, MEMBER, COLLABORATOR unless `workflow.yaml` says otherwise), `/h0-review` stops
before running anything and asks; read the diff before you say yes. The queue never starts such a
review by itself; one you queue by hand runs without asking again, so h0 asks when you queue it,
and the queue runs only the commit you read: if the author pushed since, it stops and tells you.

## 1. Start the review

In Claude Code, in your project's checkout:

```text
/h0-review 412
```

The target can be a PR number, a PR URL or a branch name. For a PR, h0 reviews the PR's head as
it is on the remote, against the PR's base. For a branch, it reviews your **local** branch,
unpushed commits included; uncommitted changes can't be reviewed, so h0 stops and asks you to
commit first (a WIP commit is fine).

Options you may want:

| option | what it does |
| --- | --- |
| `ui=yes` | run the UI pass on any diff, not only frontend ones |
| `ui=no` | skip the UI pass |
| `out=<dir>` | write the report somewhere other than the default folder |

## 2. What runs

The review works in its own worktrees, each with its own database, so your checkout and your
running app are not touched. Pushing from those worktrees is disabled.

1. **Facts, once.** The change's tests run on the head and on the base, plus h0's diff checks.
   Every reviewer reads these results instead of running them again. They are counts, not
   verdicts: a green run clears nothing.
2. **Two reviewers in parallel:**
   - **disbelieve**, blind and adversarial. It reads the PR, the issue and the code, but nothing
     anyone decided about the change. It lists what could be wrong, then tries to prove each
     point with a test, a probe or by removing a guard and seeing whether any test notices.
   - **project review**, the way your project's maintainers review: your project's review
     rules and lessons ([review rules](../concepts.md#review-rule)), the PR's own claims checked
     against the code, and a quick security and scale screen.
   On a PR, a duplication sweep also looks for code that repeats what the project already has.
   When the change touches one of the project's recorded worries, two read-only checks look at
   those too.
3. **The UI pass**, when the diff touches the frontend and your profile has a stack script. It
   starts its own copy of the app and a headless Chrome, then checks the browser claims
   disbelieve left for it, plus keyboard use, states (empty, error, loading), phone width,
   design fidelity when a design exists, and whether a new page can be reached at all. It also
   runs an accessibility check on new or changed screens; those rows never block. When the pass
   is skipped or can't run, the report header says why.

## 3. Read the report

Everything lands in `<project>/_h0_context/reviews/pr412/` (a later review of the same PR goes
into `r2/`, `r3/` …):

| file | what it is |
| --- | --- |
| `report.md` | the verdict and every row, sorted |
| `pr-comments.md` | the review summary comment and the inline comments, ready to post |
| `media/` | screenshots and short clips for rows you can see in the app |

The reviewers' raw evidence (test logs, probes, scripts) sits beside them.

`report.md` starts with the verdict (**Approve**, **Request changes** or **Comment**) and one line
per reason, then a one-line review summary comment written in your voice. Then every row, each
re-checked by h0 itself before it got in, in one of these buckets:

| bucket | means | the comment |
| --- | --- | --- |
| Patch | this change's own problem: it should be fixed in this PR | blocking when critical or major, else `[non-blocking]` |
| Decision needed | a product call, or the PR promises something the code doesn't hold | asks which behaviour is wanted, with the options and the one h0 would pick |
| Follow-ups | the base already has it and nothing says this PR covers it | `[non-blocking]`: worth its own issue |
| Accept | an edge case whose risk is reasonable to accept | `[edge-case]`: the trigger, what the user sees, fine to resolve |
| Dismissed | false positive, can't reproduce, no real trigger | not posted; the report says why |
| Not checked | what a reviewer skipped or cut short | not posted |

Each comment says what goes wrong and for whom, the cause at `path:line`, why it belongs to
this PR, and the expected behaviour, so the author can check their own fix. It never hands over
a ready-made patch.

For rows you can see in the app, h0 adds a screenshot, or a short clip (at most 30 seconds)
when it takes steps to show. The comment gets an `Attach: media/<file>` line; GitHub only
takes files dragged into the comment, so you attach them by hand.

## 4. Walk it and post

In an interactive review, h0 then walks the Patch and Decision needed rows with you one at a
time: keep, reword or drop. It updates both files and the verdict to what is left.

When you are happy, say so in the same chat:

```text
post 412 as a pending review
```

Only then does it go to GitHub, as a pending review you submit yourself: h0 runs
`h0-post.py review 412 --mode draft` (`--mode ready` submits it with the verdict). It refuses
when the PR moved past the reviewed head or you already have a pending review there. The `Attach:` files
are still yours to drag in.

## Review later, from the queue

Reviews can wait for a free slot instead of running now. Tell the hub:

| you say in `/h0-hub` | what happens |
| --- | --- |
| "review 412" | the review runs now, in this chat |
| "queue review 412", "review 412 later" | added to the review queue; nothing starts now |
| "prioritize review of 412" | moves it to the top of the review queue |

A queued review runs unattended: it asks nothing, and anything that needs you becomes a
Decision needed row. The report lands in the same `reviews/pr412/` folder and the hub's today
page shows it as ready. When you then run `/h0-review 412` and the PR's head hasn't moved, h0
offers to walk the existing report with you instead of reviewing again. If the head moved, it
reviews again into the next round folder.

See [run overnight](run-overnight.md) for the queue's times and limits.

## Run one reviewer alone

Each reviewer is also its own command:

| command | use it for |
| --- | --- |
| `/h0-disbelieve 412` | the blind, adversarial review only. Writes `report.md`, `pr-comments.md`, the review tests as `review-tests.patch`, logs and probes into `_h0_context/reviews/pr412/`; for UI changes also `ui-checks.md`. `mutants=<n>` caps the guard removals. It removes its worktree and database when done |
| `/h0-disbelieve-ui 412` | the UI pass, after disbelieve left `ui-checks.md`. Needs your profile's stack script, or `url=` and `api=` for an app someone else runs; `design=<file or Figma URL>` adds design checks; `keep=yes` leaves the stack running. Adds a "UI pass" section to `report.md` and its comments to `pr-comments.md` |
| `/h0-project-review 412` | the project-rules review only. Without review rules in your project it reviews on general principles and says so. Afterwards it walks the findings with you: fix now, defer, reject, or record a [lesson](../concepts.md#lesson) |

`/h0-review` is the usual choice: it runs the facts once for all of them and merges their rows
into one report.

## What h0 will not do

- post, approve or push anything without your message asking for it;
- run a fork's or an outside author's PR without asking you first;
- review uncommitted changes;
- touch your checkout or your running app;
- put a row in the report that it couldn't reproduce.
