# h0-project-review: Comment quality

Part of `h0-project-review/SKILL.md` ("Comment quality"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

- One ask per comment, short.
- State the consequence and evidence, not merely the rule.
- Bugs include a repro or traced path.
- Say the problem, its root cause (not where the symptom shows), why it belongs to this
  PR, what happens if it is left, and the expected behaviour, observable. Never how to
  fix it: no suggestion blocks, no code to paste. A ready fix gets applied as written to
  please the reviewer, without asking whether it hits the cause or what else it changes;
  the fix is the author's. Link long logs or repro artifacts instead of expanding the comment.
- Prefixes as h0-disbelieve's `references/outputs.md` says: `[non-blocking]` for optional
  feedback, `[edge-case]` for an accepted edge case (a project's review rules may rename it);
  anything below minor (`h0-disbelieve/references/severity.md`) is not a finding.
- Keep optional feedback proportionate to the verified risk; do not manufacture
  findings or pad a clean review with small stuff.

Stop and correct the review if a finding lacks evidence, a pre-existing bug is
attributed to this layer without incremental impact, or the report says something
passed without the command having run.
