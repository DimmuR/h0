# h0-inspect: 7. The report page

Part of `h0-inspect/SKILL.md` (stage 7), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

Goal: one local page a team that never saw the run can act on: every problem in plain words
with who can trigger it, how hard, what should happen instead and the proof, nothing about
how the run worked.
The page is written for its readers, in the repository's language (English unless the user
says otherwise); what you tell the user stays in the profile's `language`.

**Data.** `RUN/report-data.json` in the shape of `$H0/scripts/h0_inspect.py`'s docstring,
written from the validated verdicts (validated severity and wording win over the checker's),
by you or one agent (model per `models=`, `report`) given this file. Per confirmed row:

- `short` (the row's line) and `title`: consequence first, plain words, sharp as proven.
- `reach`: `actor_code` (outside, member, builder, wsadmin, operator, none, unclear) and
  `hard_code` (normal, easy, knowhow, unusual, unclear) from what the proof did, plus `path`:
  one sentence, what someone clicks or sends ("API only; the UI refuses it" when so). Unclear
  over a guess. Labels for the project's roles go in `meta.actors`.
- `expected`: the behaviour that should happen instead; `fix` only when it is not obvious.
- `tracked` (known: ref, link, one line), `pre` (older than the feature), `worse` (known or
  older and the feature makes it hit more often or harder: "now also reachable by …", "now
  triggered by …", never a number nobody measured), `by_design` items with their `reason`.
- `proof`: `what` (one line), then cards, each one showing something the others don't:
  tests (title, Means: expected vs what happened at the commit, the failing lines, the test
  code, `place` + `name` = its repository path), outputs (title, Means, the excerpt that
  proves it: request and response, the leaking line), screenshots (title above, Means when
  the title isn't enough). Drop a card that repeats another (a raw log of the same failure).
- `facts`: further proven facts, provenance stripped ("also when the trash is emptied").
- `impact` (when the project has a hosted service and self-hosted installs; all items or
  none): per deployment `applies` (yes, some, no, unknown) and `lose`: one sentence, what is
  lost if it stays unfixed ("Nothing today" for test gaps). `applies: unknown` names who can
  settle it ("ask ops"). The hosted side adds `count`: `happened` (detectable in its data),
  `exposed` (could hit), `victims` (an attacker hurts every customer; `what` names them) or
  `none`, with `what` it counts and a `query` id. Write the read-only queries for the user
  to run (never run them yourself on production); fill `things`, `workspaces`, `users`,
  `note` and `as_of` from their output. Until then the column shows "pending". The page then
  gets hosted and self-hosted columns after the number and a "What we lose" row.
- Open questions (`decisions`): proven behaviour where the answer is a product choice: the
  question, options, "Recommendation", the items it concerns. Leads still open (`leads`):
  what was seen and what would settle it. A result only its author checked says so in `facts`.

**Never on the page**: row and area ids, known-list ids, model, checker or validator names,
"found independently", "validated by", directive labels ("fix before launch"), local paths,
stack or worktree names, secrets. `meta.forbidden` lists the run's codes as regexes
(`\b(?:engine|triggers)-\d+\b`, `\bK-\d+\b`), `meta.local` its stack and worktree names.

**Render.** `python3 -I "$H0/scripts/h0-inspect.py" render RUN/report-data.json` writes
`RUN/report.html` and prints a `CHECK:` line per problem; fix the data until none is left.
Open it headless at 1366 px light and dark (Playwright from the profile's browser settings,
under `$H0/scripts/cap.sh`), open two items with tests and screenshots, no JS errors;
screenshots to `RUN/page-shots/`. Give the user the page's absolute path.

**Share, only when the user asks**: `h0-inspect.py share RUN/report-data.json` writes
`RUN/share/<name>.zip` (the page, every test at its repository path, a README mapping tests
to items) and refuses when a local path or secret is in any of them. Nothing is uploaded.
