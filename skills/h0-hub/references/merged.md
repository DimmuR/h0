# h0-hub: 7. Merged

Part of `h0-hub/SKILL.md` ("7. Merged"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

"3472 merged", "T-02 merged": the work left h0's hands. Close it on evidence, free what it
held, and ask what only the user knows.

1. The task id behind the user's name (`$TASK gh` takes ids only): `$Q list` or `$Q status`
   name the change task of an issue, `$Q roadmap <work>` the one behind a roadmap id. None:
   h0 never built it; say so and stop.
2. Find the merge; never mark one on the user's word alone, since `done` releases the
   worktree and database. With a PR (`$TASK get <id> pr`) and a GitHub tracker: read its
   state (`gh pr view <N> --json state,mergedAt,mergeCommit`, a read). Without a tracker or
   a PR: the merge or squash commit on the profile's `default_base` (`git -C "$MAIN" log
   <default_base>`, fetched first when it is a remote ref): the task's branch tip
   (`resources.branch`) already in it, or a commit naming its change id or issue, or one
   carrying the branch's changes. Not merged, or several candidates: say
   what you found and ask; mark nothing.
3. `$TASK gh <id> merged --pr <N>` or `$TASK gh <id> merged --commit <sha>`: the task is
   done, its roadmap entry follows and its app map rows become base rows.
4. **Fold the behaviour.** Read the task's criteria (`task.md`) and decisions, and fold each
   lasting behaviour into the behaviour spec as `$H0/templates/app-map.md` "At merged" says
   (`h0-appmap.py rule add|remove`). Say what was folded, one line per area, or "nothing to
   fold" for a refactor, a test or CI change.
5. `python3 -I "$H0/scripts/h0-resources.py" --ctx "$CTX" release <id>`: the worktree,
   database and stack go, the branch stays. Say in one line what was freed. A worktree holding
   uncommitted work is kept (`SKIP: keep worktree`, its files listed): show the files, the user decides.
6. One plain question, in the user's language: roughly how long they spent on it after the
   build (testing, small fixes), and whether they found anything the review missed. A rough
   answer is enough, skipping is fine. Already said when they tested it (`task.json` `tested`): ask
   only what's missing. Record what they say with `$Q note <id> minutes=<N>
   [bugs=<N>] [<what they found>]`; that feeds `report` and the retro. Skipped: nothing.
7. When this was the last open task of a feature's roadmap, offer the wrap-up (§8) in one
   line.
