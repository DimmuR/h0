# h0-inspect: 4. Validate

Part of `h0-inspect/SKILL.md` (stage 4), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

Goal: nothing reaches the report on a checker's word. Each row is re-proven from its
`evidence/` alone by someone who did not write it, disbelieved, de-duplicated, marked known,
older and worse now, and given its final severity and reach; each lead is triaged.

- **Groups.** 2-3 areas per validator, related areas together (so same-cause rows meet);
  each on a worktree a checker used (clean, reset to the commit) and the same stacks.
- **Prompt.** "You are validator `<group>` of an h0 inspection. Read
  `$H0/skills/h0-inspect/templates/validate-brief.md` and follow it, with RUN = `<RUN>`,
  your areas `<areas>`, worktree `<path>`, database `<db>`, output
  `RUN/validated/<group>.md`." Saved to `RUN/prompts/validate-<group>.md`. Model per
  `models=` (`validate`). The validator may read `known.md`; checkers never.
- **Each return.** Tokens (`h0-inspect.py agent RUN validate <group> …`), `===` sections
  saved, the worktree clean.
- **After all.** Read every `validated/*.md` yourself: a row merged into another needs that
  other row confirmed; two validators who disagree on one cause or severity are settled by
  you from the evidence (re-run it), and the reason goes into `notes.md`. A row no validator
  could re-run is "self-checked only" and the report says so.

The same brief validates the deeper and leads passes (`references/deeper.md`), with its
"Second round" section.
