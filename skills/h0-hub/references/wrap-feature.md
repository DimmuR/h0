# h0-hub: 8. Wrap up a feature

Part of `h0-hub/SKILL.md` ("8. Wrap up a feature"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

"wrap up <feature>", or yes to the offer in §7: before a feature is called finished,
nothing the user parked or the tracker still holds open is lost, and the screens get one
look as a whole. "wrap up <feature> parked only" (or "what's left open", "without the
screens"): every step but the screens' look (3).

1. **Parked**: the backlog entries with this feature's work id
   (`h0-mailbox.py read backlog`), and the open lines of its tasks' `follow-ups.md`.
2. **Still open in the tracker**, when the profile has a `tracker`: read it fresh, never
   from the snapshots (they are as old as their `snapshot_taken`), reads only. The epic in
   `feature.md`'s `tracker:` and every ticket snapshotted in the feature's `sources/`: its open
   sub-issues (GitHub: `gh api repos/<repo>/issues/<n>/sub_issues`), the unchecked
   checklist items of its body (`- [ ]`), and the linked or mentioned tickets of its
   `## Linked` still open (`gh issue view <n> --json state,title,url`). A ticket one of the
   feature's tasks built and merged is not listed. The tracker failing: one line saying so,
   and the snapshots' open items marked "as of <date>".
   Then 1 and 2 together, one line each, consequence first, each with its link (the backlog
   entry or `follow-ups.md` line, the ticket's URL), in the question format: A a ticket for
   a parked item (its text drafted under `<WORK>/drafts/`, never posted) or, for a tracker
   item, a task now (`add <n>`); B drop (the why recorded; a tracker item the feature
   already did: the user closes it, with a comment drafted under `<WORK>/drafts/` when they
   want one); C keep for later. Mark the backlog entries as answered.
3. **The screens' look**, unless "parked only": `/h0-inspect <feature> lenses=ui` on the
   merged code (read `$H0/skills/h0-inspect/SKILL.md` and follow it; its scope step takes
   the feature from this work folder). Its problems go to the user like a review's, each
   with fix now (a new task), ticket or drop.
4. **Unfinished parts** (a work folder with a roadmap): every entry not done, dropped or
   archived, one line each (its state, what it would still give), in the question format
   with **no recommendation** (the owner's call): A move it to another idea
   (`$Q roadmap <work> --move <T-id> --to <idea work> [--parent <T-id>]`: new T-id there,
   `was:` the old one, its parts and task folders follow; deps and `stack_parent` links between
   what moves and what stays are dropped, each named in the dry run), B its own single work folder
   (`--move <T-id> --alone`), C backlog (a for-later note linking back, then `status:
   archived`), D drop (`status: dropped`, the why under `## Changes`), E archive with the rest
   (`status: archived`). Each move runs dry first, then `--apply`; a running or queued task is
   refused: say so.
5. Write `<WORK>/wrap-up.md`: what was parked and what the tracker still had open, what
   became of each (with its link), the unfinished parts and their answers, the screens'
   problems and the answers, with the inspection's report path (or "no screens' look: parked only"). Nothing is written to the tracker.
6. **Archive?** The last question, only here, after a wrap-up the owner started (never
   offered by a check or a status): yes →
   `$Q roadmap <work> --archive` (dry run, then `--apply`): `work/<w>/` moves to
   `archive/work/<w>/` and drops out of today, the queue and `roadmap`. A part only:
   `--archive <T-id>`. It refuses an unanswered unfinished part (back to 4) or a task still
   holding a worktree, database or stack (`/h0-cleanup` first).
