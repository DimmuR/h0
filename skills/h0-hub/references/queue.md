# h0-hub: 2. The queue, times and limits

Part of `h0-hub/SKILL.md` ("2. The queue, times and limits"), kept here so the skill survives a context compaction. `$H0`, `$Q` and `$CTX` mean what the skill says.

The queue runs always, one per machine (`h0-service.py status`): it starts a task when a slot of
its project is free, its own start time has come, and the provider's weekly usage is under the
threshold. A task stops starting new stages at its own stop time (a running stage finishes).

1. Not serving this project (`$Q list` says why): never run → `"$H0/scripts/h0-service.py" install`
   (once per machine; say it starts at login and comes back after a crash), then `$Q projects add
   "$(dirname "$CTX")"`; paused → `$Q resume`; crashed → `h0-service.py status`, its log, then
   `h0-service.py restart`.
2. Approvals first: pending ones (§5) change how stages work only once accepted. More than 3
   pending: say so and offer them.
3. Times and limits come from the user's words only: none said, none set (no stop by
   default; each stage still stops at 2× its usual cost). Before setting a stop, say what the task's next
   stages usually take (`$Q list` shows each task's expected usage; "not measured yet" is said
   as that, never guessed) and that a running stage finishes after the stop.

The queue reads every stage skill by path from the h0 checkout the service runs (not through
`~/.claude/skills`). When `$H0` is another checkout (a worktree, a branch), say which h0 runs.
