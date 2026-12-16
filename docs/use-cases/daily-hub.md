# Your working day with /h0-hub

This page shows how to run a normal day with h0: see what waits for you, answer what runs
asked, approve what they proposed, keep reminders, and close work that merged. Use it once you
have a project set up ([getting started](../getting-started.md)) and a few tasks or PRs in flight.

`/h0-hub` is the front desk between builds. You talk to it in plain words; it runs h0's scripts
and answers in a few lines, what it means for you first. It never posts, pushes or starts a
refine on its own.

## 1. Start the day

In Claude Code, in your project's checkout:

```text
/h0-hub today
```

You get the day in your profile's language, most urgent first, one line each with the next
step, and one recommendation for where to start. Nothing is posted or started from here (task
states catch up with GitHub: PRs you opened, reviews you posted). Inside a project it covers that project only; `today all` covers every project under your
roots.

For the page instead of the chat, say "today page", or run it in a shell:

```bash
python3 -I "$H0"/scripts/h0-today.py --page --open
```

It prints the page's path (`<project>/_h0_context/today/index.html`; with `--all`,
`~/.local/share/h0/today/index.html`). Three blocks come first, and a row never moves between
them:

| Block | What is in it |
| --- | --- |
| Today's plan | your notes due today and the overdue ones |
| Reviews | one row per PR someone asked you to review: to review, reviewing (h0 is on it), ready (h0's report is there: read it, post), done once your review is on GitHub; asked again, the row is "to review" with the round |
| My work | one row per task or PR for its whole life: planned, in progress, then the PR's state on GitHub (draft, in review, changes, approved, merged, closed) |

Below them, per project: approvals, reminders, leads, a due retro, cleanup and assigned issues.
Rows that wait for you come first in their block; the "Your turn" pill shows only those.

- **Ticks** mean "did what it asks now". They live in that browser only; h0 never sees them. A
  tick re-opens when the row asks something new.
- **History**: each row keeps dated lines of its status changes, collapsed until you open them.
- The open page re-reads the day every 30 seconds. Once today's file exists, h0's own changes
  (a task saved, a note added, a cleanup) refresh the h0 rows by themselves; GitHub rows change
  on the next full run. Past days are in the sidebar.

The week: `h0-today.py --week` prints one line per PR for this week, rebuilt from GitHub
(`--week 2026-11-02` for another week, `--page --open` for its page). In the hub: "week".

Without `gh` logged in, or for a project with no tracker, the page shows h0's own state and one
"could not check" line, not an error.

## 2. What you say, what happens

| You say | What happens |
| --- | --- |
| "status" | blocked tasks with their question first, then running, ready for you, waiting; pending approvals; review rules and lessons that changed this week; a due retro; leftovers; the queue in one line |
| "continue 487" | picks a stopped task up here: its questions one at a time, or why a stage failed and whether a retry would help |
| "487 A", "487 ok", "487 Q-2 B", "487 use the old endpoint" | records your answer; the last blocking answer unblocks the task, then h0 asks whether to run the rest unattended, continue here, or later |
| "487 retry" | a failed task runs that stage again |
| "487 drop" | the task ends; its folder stays |
| "ok", "ok A-4aef A-3309", "A-4aef no: we deploy from main" | approve all, some, or decline one of the profile fixes and glossary terms runs proposed |
| "for later: try the bulk endpoint" | a reminder note (`N-…`), nothing else starts |
| "for 17.11: ask about the export limit", "for Monday: …" | the same, due that day (a date already past this year means next year) |
| "N-a1b2 for tomorrow", "move N-a1b2 to 18.11", "N-a1b2 for later" | moves a note to another day, or makes it undated |
| "what's for later?" | your notes, due ones first |
| "refine N-a1b2" | starts `/h0-refine` from that note; the note points to the new task |
| "leads" | what runs noticed outside their task, the serious ones first, each with one recommendation |
| "check L-1a2b" | a read-only look at one lead (below) |
| "470 merged" | closes the task on evidence and frees what it held (below) |
| "clean up" | `/h0-cleanup` (below) |
| "retro" | `/h0-retro`, see [learn from runs](learn-from-runs.md) |

Name tasks by issue or PR number; when one number matches two entries (a review of PR 601 and
task 601), the hub asks which. Queue words ("queue 512", "pause", "512 by 5:00") are in
[run overnight](run-overnight.md).

## 3. Answer blocked questions

When a task runs unattended and hits a decision only you can make, it stops and asks. "status"
shows each one with what is stuck, what it means for users or reviewers, the options with **A**
as the recommendation, and the answer form:

```text
487 can't ship yet: unblocking would make old content public again without the author's say.
  A (recommended) keep it hidden until the author confirms
  B make it public again
answer: 487 A
```

(example, shape from the hub's status rules)

A question the queue decided for you on its own is listed as "decided for you, confirm": what
was applied and in which commit. `560 ok` keeps it; `560 B` turns it into a redo the next run
does first.

## 4. Approvals

Profile fixes and glossary terms that runs propose change every later run, so they wait for your
word. Each shows under its id `A-<4 hex>`, the same id every time, with what would change and
where it came from. Lessons and review rules do not wait here: they go in on trial and data keeps
or removes them ([learn from runs](learn-from-runs.md)).

## 5. Leads

A [lead](../concepts.md#lead) (`L-<4 hex>`) is something a run noticed outside its task, not
verified. "leads" lists the high ones (critical, or major and reachable by a user or admin);
the rest are stored for a sweep ("all leads", "sweep leads"). Answer per id: `ticket`, `task`
(starts refine), `drop`, `later` or `remind <date>`.

"check L-1a2b" looks before you decide: it reads what the lead points at, checks it on your
base branch (already fixed? already an issue?), and answers with one recommendation: ticket,
task, bug (and how it was confirmed), drop or later. The evidence is saved to
`_h0_context/notes/lead-<id>.md`; nothing else changes until you answer.

## 6. Merged

"470 merged" never marks a task done on your word alone. h0 finds the merge first (the PR's
state on GitHub, or the merge commit on your base branch); not merged, or unclear, and it asks.
Then it marks the task done, folds lasting behaviour into the behaviour spec, frees the
worktree, database and stack (the branch stays), and asks roughly how long you spent after the
build and whether you found anything the review missed. Skipping is fine.

## 7. Cleanup

"clean up" (or `/h0-cleanup`) lists what finished work still holds: worktrees, branches,
databases, stacks of tasks done or merged, reviews of PRs merged, closed or approved. It shows a dry run
of every deletion and asks once: all, a subset, or none. It removes only what a run recorded as
its own. It never deletes your main checkout, the task or review folders and their files (but one:
a work folder whose every task you dropped, after your yes), your base or feature branches, or a
task's branch: the branches it deletes are h0's pointer branches (`h0/…`, `h0-<kind>/…`). Worktrees, `h0/*` branches and databases no record owns are listed, not
removed; one goes only when you name it.

## 8. Settings: today.yaml

Optional. Copy `templates/today.yaml` to `_h0_context/machine/today.yaml` in your h0 clone and keep
only what you change:

| Key | Default | Meaning |
| --- | --- | --- |
| `roots` | `~/workspace` | folders whose `*/_h0_context` are your projects |
| `exclude` | `[]` | project folder names to leave out |
| `repos` | `[]` | GitHub repos with no h0 project to watch (review requests, your PRs) |
| `undated` | `count` | undated notes as a number per project, or `list` |
| `priorities` | reviews first, then your PRs with changes or red CI, then what is due | your words; the hub ranks and words the day by them |
| `links` | `[]` | `title` and `url` pairs, shown under "Links" in the page's sidebar |
