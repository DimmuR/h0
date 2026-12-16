# h0-inspect: 5. Deeper pass and 6. Leads pass

Part of `h0-inspect/SKILL.md` (stages 5 and 6), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

## Deeper pass

Goal: more proven problems where the first hunt was thin or where a problem would hurt most,
without re-proving what is already proven.

1. **Gate.** `h0-inspect.py gate RUN deep`: exit 4 → §7; exit 3 (usage unknown) → stop here,
   show the candidate list below and wait for the user.
2. **Candidates**, ranked, each with why it is worth it (what could go wrong, who would hit
   it), what is already proven there, and a recommendation (run / skip, with the reason):
   - areas that came back thin for their size and risk (few confirmed rows, much code);
   - risky spots from the areas' `facts.md` that no row or lead covers;
   - leads that would be major or critical if true and that the leads pass alone can't settle
     (they need a stack, a race, a real setup).
   Write it to `RUN/deep/candidates.md`.
3. **Run** every recommended candidate, one agent each, model per `models=` (`deep`; abuse
   stays on the main model), `gate` before each start. Each gets `brief.md`, its area's
   section and `RUN/deep/<pass>/found.md`: one line per confirmed or known row of that area
   (consequence, id, where), and for a lead candidate the lead's text. The prompt says "a
   second pass: don't re-prove anything in found.md; a problem with the same cause cites its
   id and adds only what is new". Output `RUN/candidates/<area>-deep/` (same files).
4. **Validate** with the validate brief's "Second round" section (match each row against the
   confirmed rows: same, related or new).

The report lists what ran; `notes.md` also what was left (a limit, unknown usage).

## Leads pass

Goal: the "Suspected" list holds only what nobody could settle, each with the reason.

`gate RUN leads`, then one agent (model per `models=`, `leads`) with
`$H0/skills/h0-inspect/templates/leads-brief.md`, `RUN/leads/list.md` (every lead still open
after validation and the deeper pass, numbered, each with what would settle it) and a free
worktree. Its results are validated like the deeper pass, dismissals included (re-run the
command; "dismissal holds" or "dismissal wrong", then it is a row). A small last round for
leftovers only when one would settle something major. A result no validator saw is marked
"self-checked" in the report data.
