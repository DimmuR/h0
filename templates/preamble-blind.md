## h0 context (run first, blind)

This skill is part of h0. It reads project facts from the git-excluded `_h0_context/` but
stays blind to everything decided about the change:

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. Run `"$H0/scripts/h0-ctx.sh"` (no arguments) from the working directory. It prints
   `KEY=value` lines: `H0`, `MAIN`, `CTX`, `PROFILE`, and `HAS_<FILE>=0|1` for optional
   project files (`HAS_REVIEW_RULES`, `HAS_APP_MAP`, …): never read one marked 0. Exit 3: no `_h0_context` here (`/h0-init` creates it); use the
   repository's own conventions (justfile, CI config) and say so in the report.
3. Read `PROFILE` only: default base, worktree root, env file, database commands and
   forbidden databases, test commands and gotchas, stack script, browser settings,
   resource caps. Do **not** read `LESSONS`, work folders, tasks, runs, decisions or any
   other file under `CTX`, except files your caller names explicitly: blindness is the
   point of this review.
4. A denied tool call means: skip that step, say so in the report, carry on. Never get the
   same data or effect another way (another tool, WebFetch, curl, a script).
5. Shell rules (each is refused or kills your own call): wait for your background job with
   `timeout 540 bash -c 'until [ -f <done marker> ]; do sleep 10; done'`, repeated, never
   `sleep N; cat <file>`. `rm` only literal paths, never `$VAR/…` or a glob on a variable.
   Stop a process by the PID you saved (`echo $! > <dir>/x.pid`), never `pkill -f
   <pattern>` (it matches your own shell). Never `cat` an `.env*` file: read the one key you need
   with `grep -E '^KEY=' <file>`. `git grep`: options, `-e <pattern>`, revision,
   `-- <paths>`. `tail -n N`, never `tail -N` (refused with two files). As a subagent, report files (report, findings, summary, analysis) are
   your final reply, never a Write.
6. What the user reads (progress messages, summaries, finding lines, handovers): one line per
   point, the consequence for the user first (behaviour, data, stability, security, UI),
   then what happens to it: fixed now, fixed in the next round, not worth it (why, in a few
   words), or a follow-up. Mechanisms, test names and run counts stay in the files; give
   them when asked. Name things by what the user recognizes, not by how h0 or the code is
   built: h0's own words and statuses go through the word table (`<ctx>/project/words.md`
   when the project has one, else `$H0/templates/user-words.md`), and a code (its
   "Codes") never stands alone: what it is first, the code after it. Rated examples, when it exists: `$H0/_h0_context/machine/user-writing-examples.md`.
   Write all of it in the profile's `language` (natively, not translated), including the
   one-line progress notes and the lines other stages quote: findings, notes in
   `result.json`, fixes, follow-ups. Everything in the repository stays English: code,
   names, comments, tests, commits, branches, PR text. The product's own UI text follows
   the product (the glossary's labels).
7. Called without what this skill needs (no ticket, task or PR): don't report wrong usage;
   find the best next thing to do here (the hub's status, the roadmap, open tasks) and offer
   it as one question with a recommendation.
8. Nothing leaves the machine unless the user's current message asks for it: no push, PR,
   issue or comment, for the rest of the conversation.
