# h0-inspect: 3. Hunt per area

Part of `h0-inspect/SKILL.md` (stage 3), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

Goal: every area gets one blind checker that proves or clears each claim and risky spot of
its area, and leaves a re-runnable proof per problem.

- **Prompt.** Short: "You are the checker for area `<area>` of an h0 inspection. Read
  `RUN/brief.md` (all of it), your section of `RUN/areas.md` and `RUN/stacks.md`, then work
  as the brief says. Your worktree `<path>`, database `<db>`, stack `<name>`, stub lane
  `<area>`, output `RUN/candidates/<area>/`." Save it to `RUN/prompts/hunt-<area>.md` before
  launching. **Blind**: a prompt carries nothing from earlier results, other areas, the known
  list or another run of the same feature. Before each launch, read the saved prompt for any
  row id, known item or finding; one found means rewrite it, never launch it.
- **Launch.** `general-purpose` agents, model per `models=` (`hunt`), in the background,
  at most the profile's `resources.max_subagents` at once, in waves: the next area starts
  when one ends, a worktree is free and the stack script's `mem` check passes. Abuse lens on
  the main model.
- **Waiting.** On the agents' completion notices, or on a PID or a file a script writes when
  done (`while kill -0 <pid>`, `until [ -f <done> ]`); never `pgrep -f` or `pkill -f` (they
  match their own shell).
- **Each return.** Record its tokens (`h0-inspect.py agent RUN hunt <area> <tokens>
  <minutes>`). Save any `=== <file>` section of its reply into `RUN/candidates/<area>/`.
  Check its folder: `rows.md`, `leads.md`, `handback.md`, `facts.md`, `evidence/`, and its
  worktree clean (`git -C <wt> status --short`); a dirty one is restored before reuse.
- **A blocked agent** (refused by a safeguard, crashed, out of context): its partial
  `evidence/` stays; relaunch once with the same prompt plus "continue from your folder";
  the second failure is written into `notes.md` and the area's handback as not checked.

Done: every area returned (or is recorded as not checked, with why).
