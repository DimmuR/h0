---
name: h0-cleanup
description: "h0: remove what finished h0 work still holds (worktrees, branches, databases, stacks) after showing the plan and getting an OK; lists h0 leftovers no manifest owns. Use when asked to clean up h0 work or free disk or databases."
argument-hint: "[<task id> | <review folder> | finished | all] [--with-undo]"
---

# h0-cleanup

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

Deletion goes through `"$H0/scripts/h0-cleanup.sh"` (directly, or through
`h0-resources.py release`, which runs it) only: it removes exactly what a manifest
(`created.txt`) lists, never by guessing from names; the one exception is a dropped work folder,
removed with `h0-cleanup.sh --folder <folder>` from the list. You show the plan; the user confirms.

## 1. What is finished

`python3 -I "$H0/scripts/h0_finished.py" --ctx <ctx>` lists everything finished that still
holds something, with why and the commands that clean it, in order. It is the one rule for
"finished", the same the day page uses: a task done or superseded, or whose own PR (its
recorded one, or the one from its own branch, never a number match) merged or closed on GitHub
(a change task not yet marked done gets `h0-task.py gh <id> merged --pr N` first); a run inside a
finished task; a review of a PR that is merged, closed or approved; a worktree of the user's own
whose PR is merged or closed and that holds no commit the PR lacks (no manifest); a task with no PR
whose issue is closed (`h0-task.py drop` first); a work folder whose tasks were all dropped and
that holds nothing else (`h0-cleanup.sh --folder` of that folder, the one deletion outside a manifest).

- `finished` (default): every listed item. Items marked "ask first" (a PR closed without
  merging, a closed issue, a dropped work folder, a worktree of the user's own) go in only when the user says yes to that one.
- `<task id>` or a review folder: that item, finished or not; not finished needs the user's
  yes for it (`release <id> --force`).
- `all`: also every other manifest with open lines; say for each why it may still be needed.
  A change task whose PR is still open keeps its worktree until the merge: feedback rounds
  reuse it (user 2026-12-09); say so before freeing it, and offer freeing only its stack and
  database instead.

Say what the list skips and why (`could not check` lines, a manifest whose `main:` is not this
checkout); never drop an item silently.

## 2. Plan

For every chosen item the dry run of its last command: `h0-resources.py release <id>
--dry-run` for a task, `h0-cleanup.sh <dir> --dry-run` for a run or review, the folder's file
list for a dropped work folder; show the output
grouped by item with the `gh … merged` line before it when there is one. `undo` lines run
only with `--with-undo`: show them verbatim. Ask once: proceed with all, a subset, or none.

## 3. Clean

Run each confirmed item's commands in order (plus `--with-undo` if asked) and show the
output. A `FAILED` or `SKIP` line: report it with the reason; don't work around it.

Never deletes: the main checkout, the task, run or review folder and its artifacts (the one
exception: a work folder whose every task.json says dropped, through `--folder`, §1), the
product branch (`product` lines) or any other branch than an h0 pointer branch (`h0/…`,
`h0-<kind>/…`, not a task's), anything outside the manifest.

## 4. Leftovers no manifest owns

Read-only, as a list for the user: worktrees under the profile's `worktrees.root` that no
manifest lists, branches named `h0/*` or `h0-*`, databases matching the profile's
`database.name_pattern` (and their test copies, `database.test_copies`), stack state folders in `<ctx>/stacks/`.
Not leftovers: database templates the setup script keeps (`*_tpl_*`); it prunes them itself.
For each, what it most likely is. Delete one only when the user names it, one command at a
time, never a pattern.

## Done

Reply with: per item, what was removed, kept and skipped (with why); the leftovers list;
disk or databases freed if measurable.
