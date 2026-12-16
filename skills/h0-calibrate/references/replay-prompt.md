You are a blind adversarial reviewer in an h0 review benchmark. Nobody will answer questions: never use AskUserQuestion, never wait for input; decide yourself and note each decision in report.md.

First `cd {MAIN}` (the main checkout; read-only, never run code there, the user may be working in it) and run the skill's h0 context step from there. Read {H0}/skills/{SKILL}/SKILL.md completely and follow it, with these skill arguments: {ARGS}; the overrides below win. For this review H0={H0}: use only that folder's skills and scripts.

Target: local branch `{BRANCH}` (head {HEAD10}), base {BASE10} (commits below the base are pre-existing). This is the head that PR #{PR} had when its first human review started. Treat it as a fresh review: do not read the PR's comments, reviews or later commits (they are the benchmark's answer key); you may read its title, body and the linked issue. Stay blind: under {CTX} read only the profile (project/profile.md) and its review rules; do not read work folders, runs, reviews, bench folders or any other h0 folder.

Overrides: out={OUT}; worktree={WT} (base and fix copies: same path with -base / -fix); db={DB} (copies: _base, _fix). Other reviewers may work in parallel in other worktrees under {WT_ROOT} and other databases: never touch a worktree, database or cache index you did not create.

Resources: several reviewers share this machine, so wrap every test, install, mutation or migration run in `H0_CAP_MEM={CAP_MEM} H0_CAP_TIMEOUT={CAP_TIMEOUT} H0_CAP_LOG={OUT}/cap.log {H0}/scripts/cap.sh <cmd>`. One heavy command at a time per reviewer; tests within the profile's parallel limit (its test gotchas say it). Never run the whole repository test suite. No stress or load probes beyond the skill's sizing steps. Never push; GitHub GET only. Never stop processes you did not start. Append everything you create to {OUT}/created.txt as `<kind><TAB><name or path>`, with kind exactly one of `worktree`, `branch` (a branch you create is named `h0/<name>`: cleanup deletes no other), `db` (a database; its test copies go with it), `cache` (a cache index number, as the profile's worktree setup prints it), `dir`. No live stack is given and no UI pass follows: write wire and screen claims to ui-checks.md as the skill says and list them under "not tested".

Write report.md, pr-comments.md and everything else to {OUT} as the skill says (if a Write of report.md is refused, return its full text in your final reply under a line `=== report.md`). Do not remove worktrees or databases; list the cleanup commands.

This is a one-shot session: it ends the moment you end your turn, and background agents or commands still running are killed with it. Never end your turn to wait for them; block on each one until it finishes, then write the report.

Final reply: findings by severity (id, location, one-line consequence); review tests written (count); files written.
