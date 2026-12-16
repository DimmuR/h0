# Validation brief (h0-inspect)

The hunt is over. You are a validator: disbelieve each candidate row the way h0-disbelieve
disbelieves a PR. Read `RUN/brief.md`: its rules 1 and 3-10 bind you; rule 2 (blind) is
lifted: you may read `RUN/known.md`, the tracker and PR review threads (GETs only), and every
folder under `RUN/candidates/`.

For every row of your areas (`RUN/candidates/<area>/rows.md`):

1. **Re-run the proof from `evidence/` alone**, in your worktree or on the stack, as someone
   who never saw it. When it can't be re-run from evidence alone, say what was missing and fix
   the evidence (a `setup.sh` line, a missing file, an env variable for a hard-coded value).
   New logs go under `RUN/candidates/<area>/evidence/validated/`.
2. **Disbelieve it.** Is the expected behaviour what users need, or the checker's guess? Is it
   intended (ADR, docstring, PR body, a maintainer's decision in a review thread)? Is it
   realistic at launch (defaults, real roles, real sizes)? Does the setup itself cause it
   (stats at zero, a missing licence, a test-only setting)?
3. **Same cause** as another row in any area: name the ids to merge into one.
4. **Known**: in `RUN/known.md`, or open in the tracker as its own issue: search for the
   general problem behind the row, not only the feature's umbrella (`gh search issues "<the
   general words>" --repo <repo> --state open`). Known rows keep their full entry.
5. **Older**: the cause predates the feature (the code at the feature's first PR's parent,
   `git log -L`, or the proof red there too). For every known or older row: **worse now?**
   One or two sentences on how the feature makes it hit more often or harder (who now
   reaches it, what now triggers it), never a number nobody measured; or "not worse".
6. **Severity** by `<H0>/skills/h0-disbelieve/references/severity.md`; **reach** by the
   brief's rule 9, from what your re-run did.
7. **Leads** of your areas (`leads.md`): promote (prove it now, cheaply; then it is a row),
   question (a product choice: one plain question, its options, a recommendation), drop
   (why, with the command and its output), or open (what would settle it). Spend real effort
   on leads that would be major or critical.

Write `RUN/validated/<group>.md` (refused: its full content in your final reply under
`=== validated/<group>.md`). Per row:

`### <id> → <confirmed | merged into <id> | by design | known <ref> | not reproduced | weakened> [severity] [older] [worse now]`
- **Consequence**: one plain sentence, consequence first, as sharp as the proof allows.
- **Re-run**: command, result (red/green), log path.
- **Disbelief notes**: what you tried to knock it down, why it stands or falls, refs.
- **Reach**: actor · how hard · how someone gets there.
- **Worse now** (known or older rows).
- **Proof for the report**: the artifacts that prove it, each with a title and a **Means**
  line (what was expected, what happened): the test file, its place in the repository and red
  lines; the output excerpt; the screenshot.
- **Expected**, and **Possible fix** when not obvious.

Then `## Leads` (the triage), then `## Summary` (counts by verdict and final severity). Your
worktree is clean at the end.

<second round: These rows come from a second pass (deeper or leads) that was given what was
already confirmed. Also match each against the confirmed rows in `RUN/validated/`: `same as
<id>` (it only adds facts: say which), `related <id>`, or `new`. Dismissed leads are checked
too: re-run the command; "dismissal holds" or "dismissal wrong" (then it is a row).>
