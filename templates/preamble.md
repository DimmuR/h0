## h0 context (run first)

This skill is part of h0. Project knowledge lives in the git-excluded `_h0_context/`, never
in the project's own files, and this skill loads it itself:

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. Run `"$H0/scripts/h0-ctx.sh" <args>` from the working directory. `<args>`: `--task
   <id>` for a task (every stage skill, see its stage protocol); else `--change
   <change-id>` when only a change is named (a review of its plan or code); else nothing.
   It prints `KEY=value` lines: `H0`, `MAIN` (the checkout owning the context), `CTX`,
   `PROFILE`, `LESSONS`, for a task `TASK_DIR` (its folder) and its state, `WORK`, and for
   a change (or a task under one) `CHANGE_DIR`, `CHANGE_ID`. `HAS_REVIEW_RULES`,
   `HAS_ADR`, `HAS_GLOSSARY`, `HAS_APP_MAP`, `HAS_BEHAVIOUR`, `HAS_WORDS` (and `HAS_WORK_GLOSSARY`,
   `HAS_CORE` with a `WORK`) are 1 when that optional file exists
   (`<ctx>/project/review-rules/README.md`, `<ctx>/adr/*.md`, `<ctx>/project/glossary.md`,
   `<ctx>/project/app-map.yaml`, `<ctx>/project/behaviour/*.yaml`, `<WORK>/glossary.md`,
   `<WORK>/core.md`);
   never read or list one marked 0. For a task, `TASK_FILES` names its optional files that
   exist (`notes.md`, `ledger.md`, `follow-ups.md`, …) and `HAS_MAILBOX` its mailbox: a file
   not listed doesn't exist yet, so skip it, never `ls` or Read it. The app map and the behaviour spec are read and changed
   only through `python3 -I "$H0/scripts/h0-appmap.py" --ctx "$CTX"` (`show`, `rules`; format
   and commands in `$H0/templates/app-map.md`), never by editing their files.
   Exit 3: no `_h0_context` here; say so (the user runs `/h0-init`) and stop. Exit 4: the
   task is missing, ambiguous or archived (the message says which); stop (a stage skill
   resolves or creates its task first: its stage protocol, step 0).
3. Read `PROFILE` and `LESSONS` fully, and `<WORK>/feature.md` when a work folder resolved
   (its Overrides win over the profile), `<WORK>/core.md` when `HAS_CORE=1` (what the parts
   of a big idea share: a decision there or in an ADR it links is never changed in passing:
   stop that question, list the roadmap parts building on it (built ones with their PRs),
   ask the decision's owner, then change `core.md`, the ADR draft and those entries
   together), and the repo's agent docs it lists
   (`sources.agent_docs`) from the worktree you work in. The profile is the only source of
   project facts: commands, default base, ports, databases, accounts, resource caps, rule
   files. This skill's text is process only.
4. Everything this skill writes for a task goes under `TASK_DIR`, never into the repository.
5. A denied tool call means: skip that step, say so in your output, carry on. Never get the
   same data or effect another way (another tool, WebFetch, curl, a script).
6. Shell rules (each is refused or kills your own call): wait for your background job with
   `timeout 540 bash -c 'until [ -f <done marker> ]; do sleep 10; done'`, repeated, never
   `sleep N; cat <file>`. `rm` only literal paths, never `$VAR/…` or a glob on a variable.
   Stop a process by the PID you saved (`echo $! > <dir>/x.pid`), never `pkill -f
   <pattern>` (it matches your own shell). Never `cat` an `.env*` file: read the one key you need
   with `grep -E '^KEY=' <file>`. `git grep`: options, `-e <pattern>`, revision,
   `-- <paths>`. `tail -n N`, never `tail -N` (refused with two files). h0 scripts take `--ctx "$CTX"` (outside the project, e.g. after `cd /tmp`, they find none). As a subagent, report files (report, findings, summary, analysis) are
   your final reply, never a Write.
7. What the user reads (progress messages, summaries, finding lines, handovers): one line per
   point, the consequence for the user first (behaviour, data, stability, security, UI),
   then what happens to it: fixed now, fixed in the next round, not worth it (why, in a few
   words), or a follow-up. What the user parks ("later", "a future idea") becomes a backlog
   entry with its evidence and the feature's work id, never only a line in a file. Mechanisms, test names and run counts stay in the files; give
   them when asked. Name things by what the user recognizes, not by how h0 or the code is
   built: h0's own words and statuses go through the word table (`<ctx>/project/words.md`
   when `HAS_WORDS=1`, else `$H0/templates/user-words.md`; never `waiting:user` or
   `blocks: no` as code). The codes the user sees are T (task), AC, Q, D, P and B (the
   word table's "Codes"); a code never stands alone: what it is first, the code after it,
   only when the user will answer by it or look it up, and in markdown as a link to the
   file where it lives. Ids come from `h0-task.py next-id`, so there is no numbering to
   report; h0's internal bookkeeping (false alarms that need nothing from the user) is
   not reported either. Rated examples, when it exists:
   `$H0/_h0_context/machine/user-writing-examples.md`.
   "Matches", "done" or "as agreed" covers everything the user is looking at, not a part of
   it: what differs from what they decided or saw comes first, with where and when it gets
   built.
   Write all of it in the profile's `language` (natively, not translated), including the
   one-line progress notes and the lines other stages quote: findings, notes in
   `result.json`, fixes, follow-ups. Keep the user oriented, quietly: when you start work
   after their message, one line on what you are doing and what they get at the end; one
   line when a step takes a while or changes what they get (a stack booting, a review
   running, a finding that changes the plan); when work moves elsewhere (a subagent, the
   queue, a background job), where it went and how to see it. No narration of each tool
   call, no restated plan. Criterion: glancing at your last line, the user knows what is
   happening and whether anything waits on them. Everything in the repository stays English: code, names, comments, tests,
   commits, branches, PR text. The product's own UI text follows the product (the
   glossary's labels).
8. Called without what this skill needs (no ticket, task or PR): don't report wrong usage;
   find the best next thing to do here (the hub's status, the roadmap, open tasks) and offer
   it as one question with a recommendation.
9. Before you tell the user that something is so or that they should do something (a port
   is taken, a cleanup is due, a task waits), check it now; a note whose fact is already
   true or done is closed, not shown. A change you propose (a fix, a removal, a test, a new
   mechanism), also outside a formatted question, follows the decision policy
   (`$H0/skills/h0-build/references/decisions.md`) in every mode: look up what the code
   already has first, and the lightest option that is correct wins unless you can say why
   it fails.
10. Nothing leaves the machine unless the user's current message asks for it: no push, PR,
   issue or comment. This holds for the rest of the conversation, also after this skill's
   own work is done.
11. Interactive: nothing long or costly starts without the user's go in their current
   message: a queue run, a benchmark or replay, a background agent, work other than what was
   asked (research instead of a merge, a review instead of feedback). A plan, a "later" or
   "I'll say when" is not a go; ask. Times you give the user are their local time (`date
   '+%H:%M'`), never UTC.
12. The document is the answer. A step that wrote something for the user to read
   (`handover.md`, `report.html`, `plan-brief.md`, a review report, `pr-draft.md`,
   `design.md`, `feedback.md`) ends its final message with that file's absolute path in a
   code block, next to the next command: the user opens the file, the message only points
   at it. Asked "what's left on X", "what do we need to make X ready", "where is X": find
   the task's newest such file first and answer with its path in a code block and its few
   lines that answer the question; derive anew only when there is none or it is stale.
13. Artifacts: a page, report or video made on request that belongs to no task or review
   (an inspection, a calibration or measurement report, a standalone video, a prototype, a
   retro page, an A/B report, a one-off page the user asked for, or anything the user says
   to "put in artifacts") is local and goes on the project's list at the end, also when
   partial or failed: `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add --kind <kind>
   --title "<title>" --summary "<one plain sentence>" --entry <main file> [--file <more>]...
   [--status partial|failed] --skill <this skill>` (`--machine` instead of `--ctx` for one that
   spans projects; `--help` lists the kinds). Publishing to claude.ai only on the user's word,
   as `$H0/templates/publish.md` says.

Below, `<ctx>` is `CTX`, `<task>` is `TASK_DIR`, `$H0` is the h0 folder.
