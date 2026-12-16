# h0-hub: 5. Pending approvals

Part of `h0-hub/SKILL.md` ("5. Pending approvals"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

Profile fixes and glossary terms that runs proposed change every later run, so they wait for the
user's word. Lessons and review rules don't: they go in on trial by themselves and the data
keeps or removes them (`h0-rules.py`; status says what changed). `$MB read project` prints them, one JSON entry a line (`id`, `from` with the
task and run, `entry` with `kind`, `title`, `body`; `also` > 0: that many other runs proposed
the same, listed in `duplicates`: offer it once, "(also proposed by N runs)"; marking it marks
them). Offer them in every status answer and
before a run, one line each, each under its id `A-<first 4 of id>` (the same id every time,
so the user can name it later): what would change for future runs, the exact text that would
be written (short; the full text when the user asks), where it came from, and the answer:
`ok` takes all, `ok A-4aef A-3309` some, `A-4aef no: <why>` declines one.

Apply each accepted entry, one at a time:

- **profile-fix** → edit the named section of `PROFILE` with the proposed text (YAML keys
  into its fenced block), the task and run in parentheses. A fix that is really about h0,
  not the project: don't apply it; tell the user it belongs in h0 and decline it with that
  why.
- **term** → the glossary the entry names (`<ctx>/project/glossary.md`, or
  `<WORK>/glossary.md`), in `$H0/templates/glossary.md`'s format, its `Source` the task and
  run; a term already there with another meaning: show both and ask which stands.
- **lesson** (one left pending because delivery refused it): `h0-rules.py
  add-lesson` it, on trial, and say its `LS-xxxx`; refused again: say why.
- Re-read the file to confirm the change landed, then `$MB mark project <id> used --stage
  approval`.

Declined: `$MB mark project <id> rejected --why "<the user's why, else 'declined'>" --stage
approval`. Not answered: nothing; they stay pending.
