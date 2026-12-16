---
name: h0-retro
description: "h0: the retro: gather what happened since the last one (finished tasks, notes, missed maintainer comments, pending lessons), group it into themes, the user picks 1-2, apply the accepted fixes. Use for retro, h0-retro, or asking what h0 learned or should change."
argument-hint: "[since <YYYY-MM-DD> | knowledge | reviewers [since <YYYY-MM-DD>]]"
---

# h0-retro

<!-- h0:load preamble -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules.
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

**Goal.** The next runs get better from what the finished ones taught, and the user spends
minutes deciding it. A retro worked when the user leaves with a few changes they agreed to,
each one they can name by what it buys them, and nothing they didn't agree to.

**Gather.** `python3 -I "$H0/scripts/h0_retro.py" gather "$CTX" --json` (read-only; since
`<ctx>/retro/last.json`, or `--since <date>`): the finished tasks and their numbers, notes,
maintainer comments on their PRs, overrides, pending approvals, follow-ups, lines to rate,
and the ranked candidates. A candidate is a lead, not a proposal: read what is behind it
(the task's `decisions.jsonl`, `questions.md`, self-check reports, the failed run's notes)
before you propose anything. The retro stands on what `<ctx>` holds, so any machine or
person reaches the same proposals. A session or run log this machine still has (Claude
Code transcripts, a run's `session.log`) may explain a lead in more detail; a proposal never
rests on it alone, and a missing one changes nothing. Maintainer comments not labelled yet are
labelled the h0-calibrate way (`bench.py collect` and `label` into `<ctx>/bench/reviews/`),
and the task's last self-check round scored as its `escapes` run, so "no stage caught it"
is a measured fact. No tracker: skip that part. What the gather can't know, ask first, in
one line: the user's minutes after each build and any bugs found later (record them with
`h0-queue.py note`). Review rules and lessons keep and drop themselves from data (a lesson on trial unused for 14 days goes out on its own); the retro only shows
`h0-rules.py report "$CTX"`'s entries on trial and the ones flagged `never fired` or
`unused` (they cost every review or stage that loads them), each with a keep-or-drop
recommendation. The helper library (`$H0/templates/helpers.md`): `h0-helpers.py audit`
(helpers runs still wrote themselves: a count above zero is a candidate), `unused`, and
`selftest` when a stack is up (a failing helper is fixed, not reported). `<ctx>/project/worth-calls.jsonl`, when it has lines: how often reviewers
found h0 doing too much (`did`, `not worth`) versus too little (`skipped`, `needed`), and in
what; a lean to one side is a candidate, one call is not.

**Knowledge only** (`/h0-retro knowledge`, "check knowledge", "clean up the lessons"): now,
due or not, the gather's `knowledge` (stale), `lessons_unused` and the contradiction read
(as below, even when not due), proposed and applied as "Where an accepted change goes" says;
nothing else, and `retro/last.json` is not moved.

**Reviewer conflicts** (`/h0-retro reviewers`, "where do reviewers disagree?", a report for a
team retro): asks from different reviewers (or a rule and a newer comment, or one reviewer
over time) on the same kind of change that can't both be followed, with the evidence, so the
team decides once. Steps:
1. `python3 -I "$H0/scripts/h0_reviewers.py" gather "$CTX" [--since <date>]` (no bench
   cases: say `/h0-calibrate` collects them, and stop).
2. Two subagents in parallel, one per part it wrote (`input-1.md`, `input-2.md`), each reading
   its part and the review rules it lists, returning items in the `findings.json` shape the
   script's docstring gives. Brief them: a conflict is two asks a change can't both satisfy;
   different emphasis, one reviewer catching a bug another missed, or a later fix are not;
   cite comment ids and copy the named reviewer's own exact words (the script drops what it
   can't find from that reviewer in that comment or its replies); written for
   the whole team, in the review comments' language, blame-free, consequence first; the
   question is one the team can answer; options real, no recommendation; `meanwhile` what
   h0 does until then (the newer ask, or asking in the PR).
3. Merge the two lists (one item per topic), write `findings.json` beside them, then
   `python3 -I "$H0/scripts/h0_reviewers.py" render <dir>`: give `report.html`'s absolute path
   in a code block and what it left out. Local only: never published, posted or sent.
4. When the user brings the team's answers: each becomes a rule (`h0-rules.py add`, the file
   for its topic; Source `team retro <date>`), and a superseded one is rewritten or removed
   (`h0-rules.py rewrite` / `remove`).

**Talk: small, every few days.** First one question in the shared question format
(`$H0/templates/question-format.md`): the gather's `themes` (at most 5, strongest first),
each one line of what it costs the user now and what fixing it gets them, A the
recommended one; the user picks 1-2 ("1", "1 3"). The rest waits for the next retro, said in
one line, never pushed. Then, only for the picked themes, the proposals behind them, strongest
first, fewer when fewer are real. Each one says what the user gets ("night runs
stop asking about the base branch", "review will catch a missing permission check, which a
maintainer flagged twice"), the evidence in one line (which tasks, how often), and A as
"apply" with the exact change offered, not dumped. One word per proposal answers it: `1 ok,
2 no, 3 later`. The pending profile fixes come as one or two of these, grouped
by what they change. Write natively in the profile's `language`; consequence first, never counts or internals first
(`$H0/_h0_context/machine/user-writing-examples.md` when it exists shows what the user rated). Last,
and only if the user wants it (ask in one line: "rate a few lines h0 wrote?"): 3-5 lines
h0 wrote recently (the gather picks them) for a quick rating each: `great`, `ok`,
`unclear`, and a better wording when the user has one. This is the one place lines are rated.
Each rated line is a row added to `$H0/_h0_context/machine/user-writing-examples.md` (this machine's, never
in git; created with the header of `$H0/templates/user-writing-examples.md` when missing).
Ending the session (`h0_retro.py mark`) restarts the two days until the next offer, however
few themes were picked.
When `$H0/.claude/skills/h0-sweep` exists (the user maintains h0) and the newest `Sweep`
commit in `$H0` (`git -C "$H0" log -1 --format=%cs --grep Sweep`) is a month old or more,
say so in one line: "a consistency sweep is due: /h0-sweep in the h0 repo".

**Where an accepted change goes.** The deciding question is what it changes:
- The project's knowledge (a lesson, a profile line): applied in `<ctx>` the way `/h0-hub`
  §5 applies approvals, pending entries marked used, then `h0-rules.py ids` (a new or merged
  lesson gets its `LS-xxxx`; a merged one names the ids it replaces); a review rule through
  `h0-rules.py`.
- The worry profile, when the gather says a refresh changes it (or there is none yet): one
  proposal that says what changes for the next tasks ("tasks that touch amounts get a
  measurable bar and one more check in review: two bugs you found there"), the changes from
  `h0_worries.py changes` in plain words. Accepted: `python3 -I "$H0/scripts/h0_worries.py"
  build "$CTX" --write` (the user's `by: user` entries stay), the user's edits made in the
  file with `by: user`. Never refreshed without that word.
- Stale project knowledge (the gather's `knowledge`: a note naming a file or class gone from
  the code, a dead link, a near-duplicate): check each against the code first, then one
  proposal listing them, each with its keep / fix (the corrected line) / drop. Accepted:
  edited or removed in `<ctx>/project`; kept ones stay as they are.
- Unused lessons (the gather's `lessons_unused`: no stage listed them in `lessons_used` for 60
  days): one proposal listing them, each keep (still true, just rare: say why) or drop.
  Accepted drops are removed from `LESSONS`.
- Contradictions (the gather's `contradictions_due`): one subagent reads every file under
  `<ctx>/project` (not `profile.md`) side by side and returns the pairs that say opposite or
  incompatible things, each quoted with its file and heading; then one proposal per pair:
  keep which, or the merged text. Accepted: edited in `<ctx>/project`. After the read, even
  with no pair found: `python3 -I "$H0/scripts/h0_knowledge.py" checked "$CTX"`.
- h0 itself (the gather's `h0_notes`: what runs and the user noted about h0 in this project):
  one line each, consequence first; the user says which may leave the project. Accepted:
  `"$H0/scripts/h0-mailbox.py" --ctx "$CTX" export-h0 <ids>` writes `<ctx>/h0-notes/<date>.md`
  (give its absolute path; the user carries it to whoever maintains h0, nothing is sent);
  declined ones are marked `rejected --why`.
- A tickets default (the gather's `tickets`: two or more ideas chose the same answer and the
  profile has none): accepted, a `tickets: <answer>` line in the profile's yaml; refine then
  offers it first, still without recommending it.
- A rule a script can check (a pattern, a missing file, a field shape, a command order):
  a check, never another sentence. One the project's profile can carry (its guards,
  boundaries, hooks) is a profile fix; one in h0's scripts or hooks is a proposal (next).
- h0 itself (a skill, template, script, the decision policy): one proposal file,
  `$H0/_h0_context/proposals/retro-<project>-<date>.md` (h0's own folder, kept out of git), each change with its evidence and the
  evaluation-ladder level it needs. Written, not committed, never applied to h0 here.
- Declined: pending entries marked rejected with the user's why, so they stop coming back.
  `later`: left as they are.

**Close.** `<ctx>/retro/<date>.md` for the user, short and in their language: what was
agreed and where it went (files, the proposal file), what was declined and why, and what
moved since the last retro. Then `python3 -I "$H0/scripts/h0_retro.py" mark "$CTX" --file
retro/<date>.md`.

**Limits.** Interactive only (`mode=auto`: end, nothing to do). Nothing is applied without
the user's word. GitHub is read, never written; nothing is pushed. Every proposal names
evidence from this period; general advice is not a proposal.

## Final message

A page this run wrote for the user (the reviewers page, a knowledge report) goes on the project's
artifacts first (preamble rule 13): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add --kind retro --title "<what it is>" --summary "<one sentence>"
--entry <the page> --skill h0-retro`. Then a few plain lines in the user's language: what changed for the next runs, the commits, the
proposal file's path when there is one, and what stays pending. Anything said to wait on the
user (a review to submit, a PR to answer, a task to approve) comes from a live read in this
turn (`gh pr view`, `h0-queue.py status`, `task.json`), never from notes, the gather or
earlier sessions, which go stale within hours.
