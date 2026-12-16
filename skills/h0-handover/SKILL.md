---
name: h0-handover
description: "h0: write a task's handover.md: what is left before the PR is ready for review, the biggest risks and how to check them. Runs as the handover stage. Use when asked for a task's handover or what is left before review."
argument-hint: <task id> [task=<id>] [stage=handover] [run=<run>] [mode=auto|interactive]
---

# h0-handover

<!-- h0:load preamble stage-protocol -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/stage-protocol.md`: how a task stage starts, works and ends.
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

After a build the user wants to post the PR without redoing h0's work: they read what broke
and why this fix is right, look at the proof, check what they choose (often in VS Code),
then post everything with one go ("Ready to send": h0-desk's Send button, or `h0-post.py send` in a terminal). This skill writes that
answer and prepares everything to post (the bundle), from what the task already holds.
It runs nothing heavy: no tests, no stack, no edits to code; it writes only its own files
(`handover.md`, `post/`), and the one repo file below (the bundle: a missing changelog entry).

## Task stage

Stage: `handover` (kind change), class light. Done check (`h0-task.py end`): `handover.md`
has the six sections below (their headings must contain the words shown, in this order;
`## Screens` is optional),
every item under "Biggest risks" and "Known limitations" has the shape below and cites a
test, a probe or a `path:line`, and, for a GitHub project whose task has no PR yet, the
bundle in `post/` was prepared (`h0-post.py prepare` ran).

| reads in `TASK_DIR` | writes |
| --- | --- |
| `task.json` (`h0-task.py show <id>`), `$WORK/feature.md`, `task.md`, `checks/acceptance/` (`index.md`, the newest `results-*.md`), `plan-brief.md`, `plan.md`, `decisions.md`, `questions.md`, `phase-notes.md`, `ac-matrix.md`, `ledger.md`, the newest `self-check/r<N>/report.md` (and `dupes.md`, `test-audit.md`, `screens.md` next to it), `follow-ups.md`, `proof.md`, `pr-draft.md`, the mailbox; the branch diff | `TASK_DIR/handover.md`, `TASK_DIR/post/` (the bundle), then `TASK_DIR/report.html` (generated) |

The diff, read only: `git -C <MAIN> diff --stat <resources.base_sha> <resources.branch>`
and `git -C <MAIN> show <branch>:<path>` for the files you cite (never check anything out;
the worktree may be in use). Without a branch (`resources.branch` empty): end `failed`,
notes "nothing built yet".

Nothing blocks this stage. Auto: write it and end `done`. Interactive: show the draft, ask
once what to change (a `decisions.jsonl` line only if you offered a choice), apply it,
end. A missing input is a line in "What's left" (e.g. no `proof.md`: "no proof was
recorded; the PR has no video"), never a reason to stop. Lane `lean` (the default) has no
plan, proof or PR draft stage by design: not "left". Its media is what implement recorded
(`proof.md`, `proof/`) and the UI pass's screens; for a change a user sees, the files to
attach to the PR are listed in "What's left", and a UI change with neither is a line there
with the reason. A project whose workflow says `prs: false` has no PR and no bundle. The user's
next step: read "In plain words" and the proof, check what they want, then post with one go
(or, with no bundle, make the PR / merge by hand). A hand test is theirs to choose, not a
required step; the manual test script lists only what no machine could check.

Last, after `handover.md` is final: `python3 -I "$H0/scripts/h0-report.py" --ctx "$CTX" <id>`
writes `TASK_DIR/report.html`, the page on how the work went (what the user got,
decisions, review findings, time and tokens, where the flow stumbled), built from the task's
files and this handover; list it in `result.json` `artifacts.wrote`. A failure there is a
line in your notes, not a failed stage. Interactive: end by saying the page exists and that
it can be published as a private claude.ai page on request (the session does that with its
Artifact tool, only when asked; the script never publishes).

## How to write it

For the person who will post the PR: a developer who knows the project but not this
change. Rules, checked line by line before you end:

- **Consequence first, plain words.** "Clicking Hide on a notebook that people already
  copied hides it from them too", not "`NotebookHide` has no FK to copies". One idea
  a line.
- **Technical detail is offered, not dumped.** After a point, `Technical side:` and one
  line with `path:line` when it helps; longer detail goes in a `<details>` block under the
  section. The section opens with the plain lines.
- **Evidence or leave it out.** A risk or limitation ends with what shows it, written as
  `test <name>` (`test test_hide_reaches_copies`), `probe <file>` (a reviewer's
  probe or a proof file: `probe self-check/r1/facts.md`) or a `path:line`; the done check
  looks for exactly these. A worry nothing shows is not written. Empty section: one plain line `None found.`, not a
  bullet.
- No code (`D-12`, `B-3`, `Q-4`) without its meaning before it; each one links to the task
  file where it lives (`decisions.md`, `ledger.md`, `questions.md`).
- Short: the whole file reads in five minutes; longer detail goes in `<details>`.

## The six sections (Screens optional)

```
# Handover: <title>

<two lines: what this change does for the user, and its state: "Ready to send" / "Not
ready: one decision is open">

<only when the result differs from what the user decided or saw: read the design sources
in `task.md`'s Sources (`design/design.md` and its screenshots) and compare them with the
proof screenshots of the whole screen. "Not as you chose:" one line per difference: a part
not built (which work builds it, when) or something added, removed or moved (which
decision, its `questions.md` entry)>

## In plain words
## What's left before review
## Biggest risks
## Manual test script
## Screens                      (only when the UI pass made screenshots)
## Known limitations
## Tour: how it was built
```

**In plain words**, first, four to eight short lines for someone deciding in a minute
whether to post: what was broken or missing and who met it (for a bug: what the user saw);
how it is fixed now, from the user's side; why this fix is the right one (the root cause it
removes, not a symptom it hides); what was considered and rejected, and why (from
`task.md` "Approach constraints" and `decisions.md`); what the proof shows (a test name, a
video file). No codes without meaning, no file paths except one "Technical side:" line at
the end when it helps. The desk shows this section on top of the bundle.

**What's left before review**, in the order the user does them, each with the exact
command or file. First the acceptance checks, from the newest results
(`checks/acceptance/results-proof.md`, else the last self-check round's): one line per
check that failed, errored or never ran, its criterion in plain words and what the app did,
then one line "<n> of <m> criteria checked against the running app pass; <k> are checked
by hand (below)", linking the results; no results at all is the first line ("the
acceptance checks never ran: `h0-checks.py run <id>` on a running stack"). Checks h0
corrected (`task.json` `acceptance`, `by: h0 (…)`, and its history): one line each, what was
wrong and its `proof` file, so the user can look. Then open questions (`questions.md`, blocking first; `blocks: no` ones the
decider settled with low confidence or against the recommendation, "built on A; say if you
want B"); decision-needed rows of the last self-check; manual checks nobody could run
(`phase-notes.md` "manual checks left", `unproven:` lines of `proof.md`); the video to
drop into the PR (`pr-draft.md`'s placeholder); a parent PR that moved or is unmerged
(`task.json` `parent`, `h0-task.py stale`); mailbox entries left `carried`. Then, with a bundle, one line: "Ready to send: one go posts
the issue and the PR: Send in h0-desk, or `h0-post.py send <id> --mode draft|ready` (full path in the message)" (or the problems `h0-post.py prepare` printed);
without one (no GitHub tracker, `pr_remote: none`), how to bring it in, as outputs.md
"Bring it in" says (`$H0/skills/h0-build/references/outputs.md`). Nothing is ever pushed or
posted from here.

**Biggest risks**: at most five, worst first. The reader decides from them what to watch
and what to look at in review, so each is an item in this shape (the report page groups by
`Do`, and the done check reads the lines; keep the keys in English):

```
- **<what could go wrong, for whom, in plain words>**
  Why: <one sentence: how likely, who can hit it, how bad, how hard to undo>
  Do: watch <what> | review <what> | optional: <what> | nothing
  Rating: who user|admin|internal|none · often often|sometimes|rare · damage critical|major|minor · undo easy|hard|impossible
  Technical side: <test, probe or path:line>
```

The rating uses the leads' words (`$H0/skills/h0-disbelieve/references/severity.md` for
damage). `Do` follows from it: one that leads would call high (critical, or major and a user
or admin can reach it) is at least `review`; something only a first real run shows (CI on
another browser, a real service) is `watch`; the rest `nothing`. Where to look: `risk.why`
in `task.json`, risk paths the diff touches (h0-build's tests.md "Always tested":
permissions, deletion, migrations, locks, job commit and cancel), patch rows fixed on those
paths and their tests, `ac-matrix.md` rows that are `partial` or `not tested by design`,
follow-up rows of the self-check, decisions with low confidence, `areas` shared with other
open tasks (`h0-task.py list`).

**Manual test script**: only what no machine could check: the criteria
`checks/acceptance/index.md` marks `manual:` and the `unproven:` lines of `proof.md`. None
left: the section is one line, "None: every criterion is checked by a machine" with the
results file and the proof video, if any. Otherwise numbered steps someone runs on a local
stack in a few minutes: how to start it
(`h0-resources.py ensure <id> --stack` prints the URLs, or the profile's stack script
from the task's worktree), which account (the profile's
`accounts`, the demo one unless an AC needs an admin), then per step **what to click** and
**what should happen**. Cover only what the checks above leave open. When a stand-in
answers instead of a real service on that stack (a fake AI, mail, payments), the script
says so before the first step and at each step it affects, and how to switch to the real
one. A path nobody has run against the real service is checked before merging, on a stack
the user controls, never left as "the first real run after merge". Sources:
`proof.md`, the PR draft's "Worth checking by hand", the plan's manual rows,
`phase-notes.md`. End with one line on what the automated tests already cover.

**Screens**, only for a task whose last self-check has `screens.md`: one line per new
or changed page, how a person gets there ("menu → Dashboard"), and links to its
screenshots at full width and, with `ux.phone` not `no`, at 375px (`self-check/r<N>/screens/…`). Then one line on the
app map (`h0-appmap.py show --task <id>`): the screens this task added or changed, and any
gap left (a page reachable only by URL, deliberately). No `screens.md`: leave the section out.

**Known limitations**: what the change does not do or does only partly: out of scope
(`task.md`, with its ticket), ACs `unproven` or `partial`, follow-up rows (pre-existing
issues it leaves alone), `blocks: no` decisions built on the recommendation. The reader asks
"should I worry, and can it change later?", so each is an item:

```
- **<what the user can't do or will see, in plain words>**
  Why: <one sentence: who meets it, how often, why it is so (decided, out of scope)>
  From: this change | base
  Change later: easy | hard | one-way door
  Do: <nothing | optional: what | handled: where (a ticket, a comment)>
  Technical side: <test, probe or path:line; decision or ticket>
```

`From: base` when it is already so on the base branch (not caused here). `Change later`:
a one-way door is what stays once released (stored data, a public URL or API, a promise to
users); say which in `Why`.

**Tour: how it was built**: three to seven bullets, the main pieces in the order a
request goes through them, each "what it does for the user → where it lives
(`path`)", then why this approach and not the obvious alternative (`task.md`
"Approach constraints", `plan-brief.md`), in one or two lines. End with "Want the
technical detail? `plan.md` (phases), `decisions.md`, `self-check/r<N>/report.md`."

## The post bundle

For a GitHub project (`tracker.kind: github`, workflow `prs` not false) whose task has no
PR yet: read `references/post.md` now and follow it (again after a compaction). It writes
`post/post.json`, `post/issue.md` and `post/pr.md`, then runs
`python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" prepare <id>`. When it says the change adds
no changelog entry and the profile's `changelog` rule wants one, add it yourself (the rule's
command, run in the task's worktree, message in the PR's words; the issue number stays empty,
send fills it), commit only that file (`chore(<id>): changelog entry`, the hook runs) and
prepare again: a missing entry blocked most sends in the week of 2026-12-07. Problems it
still prints are a line each in "What's left", not a failed stage; the desk shows the bundle as not ready until
they are gone. Never push, open or comment anything yourself: the user's go does (h0-desk's Send or `h0-post.py send`).
