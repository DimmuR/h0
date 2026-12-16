# h0-review: Resources

Part of `h0-review/SKILL.md` ("Resources"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

- Task mode: `eval "$(python3 -I "$H0/scripts/h0-resources.py" ensure <id>)"` gives `WT`,
  `BRANCH`, `DB` (created on the first heavy stage, reused after). The fixer works there.
  Exit 1: end `failed` with its message in `notes`.
- Reviewer worktrees are this run's, never the task's: `<worktrees.root>/h0-<id>-r<N>-dis`,
  `-rpr`, `-ui` (PR mode: `review-<pr id>-dis`, …; a re-review in `r<K>/`:
  `review-<pr id>-r<K>-dis`, …, never an earlier round's worktree or database).
  `review_start.py` creates them (worktree, no-push, `worktrees.setup` on a database from
  `database.name_pattern`; `-ui` through `review_prep.py ui-stack` after a stack slot) and
  refuses one that exists (a worktree whose push no-push can't block is named in a todo line
  and gets no facts run), so never create them by hand. A worktree a reviewer adds later
  (`-dis-base`, at the base) is made the same way: `git -C <MAIN> worktree add --detach <path>
  <sha>`, `"$H0/scripts/no-push.sh" <path>`, `worktrees.setup <path> <db> <run id>`, and
  appended to `MAN`.
- **UI stacks are capped machine-wide**: `review_start.py` takes the slot
  (`review-<id>-r<N>-ui`, up to an hour's wait; none: `RAW/ui-stack.env` says `rc=no stack
  slot`, and the UI pass is "could not run: stack slots busy"). Release it (`python3 -I
  "$H0/scripts/h0-resources.py" slot release review-<id>-r<N>-ui`) as soon as the UI pass
  returns, also when it failed. Backend passes take no slot.
- End of the run: a run that finished (outcome `done`, both modes) removes what it created:
  `"$H0/scripts/h0-cleanup.sh" <dir of MAN>` (reviewer worktrees, databases, stacks, cache
  indexes; the evidence stays in `OUT` and `RAW`, and the task's own resources, in
  `TASK_DIR/created.txt`, stay until the task is done). Any other outcome keeps them for
  debugging and prints `h0-cleanup.sh <dir of MAN> --dry-run` in the report.
- The manifest `MAN` (`created.txt`) is what cleanup removes, line by line, so it holds only
  `<kind><TAB><value>` lines of the kinds `h0-cleanup.sh`'s header lists (`worktree <path>`,
  `branch <name>` (a pointer branch named `h0/…` or `h0-<kind>/…`; any other is refused), `db <name>`, `stack <name>`, `cache <index>`, `dir <path>`, `undo
  <command>` for anything else that must be stopped or removed, such as a stub process: `undo
  kill <pid>`). One tab, the kind alone before it. No test copy of a database (dropped with
  it), nothing inside a database, no notes: test users, seeded data, files in the run folder
  and remarks go into the report or `notes.md`, never here.
