---
name: h0-prototype
description: "h0: show 2-3 real proposals before a UI or flow decision: variants on a throwaway route in the running app, or one local HTML walkthrough; rounds until the user picks. Local only. Use for prototype, mockups or options for a screen or flow."
argument-hint: "[<task | roadmap id | issue> | <what to shape, in words>]"
---

# h0-prototype

<!-- h0:load preamble -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules.
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

**Goal.** The user decides how a screen or a flow should look and work by seeing it, in
minutes, before anything is planned or built on a guess. It worked when the user can say
"this one, with that from the other" and the decision is written down where plan and the
reviews will hold the build to it.

**What is being decided, first.** One line, said to the user before any code: the question
the prototype answers. It sets the shape:
- how a screen or a flow looks and is laid out (where the list goes, what the start screen
  shows, how one gets from A to B) → variants in the real app;
- whether a model or a rule feels right (states, what is allowed when, what a number
  includes) → one HTML walkthrough of that logic;
- no app to host it yet (a concept) → self-contained local HTML screens.
Unclear which: ask, A the one that matches the code the work touches.

**Where it runs.**
- A task, a roadmap id or an issue: resolve it with `python3 -I "$H0/scripts/h0-queue.py"
  resolve <ref>` (the task id is its last line), then `"$H0/scripts/h0-ctx.sh" --task <id>`.
  Not while one of its stages runs elsewhere (the queue, another session); a call from the
  task's own refine or plan in this session is fine. Work in its worktree: `python3 -I
  "$H0/scripts/h0-resources.py" --ctx "$CTX" ensure <id> --stack` (prints `WT`, `FE`); the
  worktree must be clean; switch it to a new branch `proto/<id>` from its head. Results go
  to `TASK_DIR/design/`.
- Only a description: no task is made. A throwaway worktree of the default base on branch
  `proto/<date>-<slug>`, set up the way the profile sets up worktrees, its stack started
  with the profile's `stack.script start <wt> proto-<slug>`. Everything created is recorded
  in `<CTX>/prototypes/<date>-<slug>/created.txt` (`h0-cleanup.sh`'s manifest format, the
  branch as `product`) as it is created. Results go to that folder.
- Nothing given: suggest where seeing proposals helps most (preamble, step 8): work not
  yet built whose screens are new, change the start screen or a flow, and that has no
  design source yet; the roadmap's next UI task first.

**Variants in the app.** 2-3 that disagree about structure (layout, what comes first, the
main action), not colour or wording; each a fair shot at the question. Each is held to
what the work already knows: the app map (where the screen lives and how it is reached),
the UX baseline and the profile's `ux` lines, the sibling screen, the glossary's UI labels,
the design source and the task's `## Screens` when present. Use the app's own components,
layout and real data from the worktree's database; actions that would change data are
stubs. Put them on the screen they belong to, or on a throwaway route named as a prototype
when the screen doesn't exist yet, chosen by a URL parameter. A small floating switcher,
plainly not part of the design and shown only in development, moves between the variants on
that one page (a click or keys 1-3, same data, the scroll kept), so comparing takes a
keypress, not another tab. It shows each variant's letter and its one sentence, in the
user's language, on what it is good at.

**A logic walkthrough.** One HTML file, opened by double-click: the question at the top,
the current state as readable fields, a button per action, and a few guided scenarios (the
usual path, the awkward case, the thing that must not be allowed). The rules sit in one
plain script block that could later move into the code. Domain words from the glossary.

**Rounds.** Give one local URL (or the file path), open on variant A, and let the user
look in their own browser. Then one question in the shared question format
(`$H0/templates/question-format.md`): pick one, combine ("B with A's menu"), or change
something; A the variant you would pick and why. Rebuild what they asked and go again,
until they say it is settled. A question the prototype raises that is not about the look
(who may see it, what is stored) goes in the same format and is recorded, not built.
A screen the user shapes here is one unit: by default the task builds all of what they
chose on it. When a variant grows past the task (the rest of the screen, another screen),
say so in that round. Splitting it is the user's call, offered only with the in-between
screen shown as one more variant (what they will have after this task, with today's parts
around the new ones), and with when the rest lands; an in-between that reads as a
different or thinner screen than before is a reason not to split.

**Capture.** When settled, in the result folder:
- screenshots of the chosen variant (desktop width, and 375px unless `ux.phone` is `no`),
  taken with the h0 recorder (`$H0/skills/h0-video/SKILL.md`: `V.shot`, its **On screen**
  rule; the variants show data a real user of the product would have);
- `design.md`, short and in the user's language: the question, what was chosen and what
  was taken from the other variants, what was rejected and why, the open points, the
  screenshots, the `proto/` branch and commit. It says the screenshots fix layout,
  hierarchy and labels, not pixels;
- a task: `design/design.md` added to `task.md`'s `## Sources`, each settled screen
  decision as a `## Screens` line (`by user, prototype`) and a `decisions.md` block
  (`By: user`). From then on plan's `## Screens` and the UI pass validate against it like
  any design: a requirement to check, not to copy blindly. A description: refine finds it
  in `<CTX>/prototypes/` when the user turns it into work.
- the prototype code: committed on the `proto/` branch only, never on the task's branch or
  the default base; the task's worktree switched back to its own branch, clean.

**End.** Stop the stack (`h0-resources.py stack-stop <id>`; a description:
`h0-cleanup.sh <CTX>/prototypes/<date>-<slug>`, which removes the throwaway worktree and
stack and keeps the branch).

**Limits.** Interactive only (`mode=auto`: end, nothing to do). Local only: localhost and
local files; never the Artifact tool, an upload, a published page or a push. Throwaway:
no tests, no polish, nothing merged from it; the build writes the chosen design properly.

## Final message

First put the prototype on the project's artifacts (preamble rule 13): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add --kind prototype
--title "<what it shows>" --summary "<what was decided>" --entry <the walkthrough page, else design.md>
--skill h0-prototype` (`--task` when it was for one). Then a few plain lines in the user's language: what was decided, where the design source is,
the `proto/` branch, and the next step (`/h0-plan <task>`, or `/h0-refine` to turn a
description into work).
