---
name: h0-calibrate
description: "h0: measure how much of what maintainers say in review h0 finds first: benchmark of reviewed PRs, replays, recall per version, one proposed fix per missed comment; also a look back over how h0 talked in recent sessions. Use for benchmarking reviews, comparing skill versions, or h0-calibrate."
argument-hint: "collect <pr>... | collect --search \"<gh query>\" | label | replay <version> [<pr>...] | score <version> [<pr>...] | report | misses <version> | escapes | sessions"
---

# h0-calibrate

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

The answer key is what the project's maintainers wrote in review. A reviewer version is
better when it finds more of their **substantive** (S) comments on the same commit, without
burying them in noise. Everything lives in `BENCH=<ctx>/bench/reviews/`; one case per PR
under `$BENCH/cases/<pr>/`. The deterministic parts are `"$H0/scripts/bench.py"`; read its
docstring once. Run every command from the main checkout. The repo slug comes from the
profile's tracker (`owner/repo`).

Model use is the cost here: label and score are one small call per case (sonnet), a replay
is a full reviewer run. Never replay a case that already has `runs/<version>/`, and tell the
user how many replays a step will start before starting more than three.

## Commands

**collect** `<pr>...` or `--search "<gh query>"` (e.g. `reviewed-by:<login> is:merged
updated:>=2026-10-01`, `--limit N`): `bench.py collect $BENCH <repo> …`. Others' PRs
reviewed by the same maintainers count as much as the user's own. Re-collecting keeps the
labels. Show the one line per case.

**label**: `bench.py label $BENCH [<pr>...]`. Then show the user the S comments of new cases
as a short table (id, where, gist) and ask for corrections only if they want to look;
a correction is `"by": "user"` in that comment's label in `case.json`. Labels are the answer
key, so a wrong S/m costs more than a wrong score.

**replay** `<version> [<pr>...]`: one reviewer run per case on the round-1 commit, blind
(ACs and the PR body only, never the maintainers' comments, labels or other versions' runs).
`<version>` is the run's name (`name=` in the rows file, else `<dis|review>-<model>-<effort>`); the h0 it tests is the row's `h0=<git ref>` (default the checkout's HEAD), pinned before the first run. Every replay,
one case or a night of them, goes through `"$H0/scripts/bench_replay.py"` (read its
docstring): one row per run (`<pr> <skill> <model> [cap]`; one case is a one-row file). It
pins h0, runs each replay as its own capped `claude -p` with the prompt in
`references/replay-prompt.md`, writes `stats.json` (minutes, usage tokens) and cleans up.
Several at once only within the profile's caps (`resources`). Start it in the background;
`--dry-run` first.

**score** `<version> [<pr>...]`: `bench.py score $BENCH <pr> $BENCH/cases/<pr>/runs/<version>
--name <version>` for each case that has the run. To score a review made elsewhere (an
earlier hand benchmark, a task's `self-check/r1/`), pass that folder and a version name. Scores are the scorer model's call: when two versions differ by one or two
comments, open those rows' `why` before calling it a difference.

**outcomes**: `bench.py outcomes $BENCH --me <login>` → `$BENCH/outcomes.md`, no model: review
rounds, changes requested, days to merge, first-round comments per PR and per 100 lines, the
share that changed code, later-round comments; h0 PRs (`$BENCH/h0-prs.txt`) vs the user's other
PRs vs everyone else. This is the headline number; recall below explains it.

**structural** / **families**: `bench.py structural $BENCH` (one sonnet call per case: is the
comment about the code's shape, its general rule, the tool kind that could catch it), then
`bench.py families $BENCH` (one call: group by rule) → `families.md`. The user checks the
families once; a family on 2+ PRs is a candidate deterministic check, the rest go to
`<ctx>/project/review-rules/`.

**report**: `bench.py report $BENCH [--name <version>]...` → `$BENCH/report.md`. Show the
totals table and the S rows where versions differ.

**escapes**: maintainers' S comments on h0's own PRs, the ones every h0 review round let
through. Collect the user's PRs that came from h0 tasks (`task.json` `pr`), label, then
score each against the task's last review round (`<task>/self-check/r<last>/`), named
`task-<task id>`. Every S MISS is an escape. Report the
count per PR next to the same count for other authors' PRs reviewed by the same people:
that ratio is the number this skill exists to move. h0-feedback's `assess` already does
the per-PR part on every feedback round (`escapes.md`, fixes to the mailbox); this command
back-fills PRs that had no feedback task and gives the ratio.

**misses** `<version>`: one subagent per S comment the version missed (MISS, and PARTIAL
when the user asks), at most 8 per call, sonnet, read-only. Each gets: the comment and its
replies, `git show <head>` of its file around the line, the review's report, and for an
h0 task the `transcripts.md` of its self-check stage's run folder (`runs/<run>/`; the
queue keeps each stage's transcript under `<ctx>/transcripts/`). It answers:

| Field | Content |
| --- | --- |
| cause | `no-rule` (nothing told the reviewer to look) · `not-run` (a rule existed; the transcript shows it was skipped) · `out-of-reach` (needed a live stack, UI, data or access the run did not have) · `dismissed` (the review saw it and argued it away) · `taste` (a preference no rule can predict) |
| evidence | the report line or transcript moment, quoted, or "none found" |
| fix | one change, in this order of preference: a deterministic check (`diff_guard`, a hook, the project's linter); a review-rule line in `<ctx>/project/review-rules/`; a lesson; a skill step; wider access (a stack, a fixture). `taste` gets none unless the same preference shows up in 2+ cases |
| test | which benchmark cases the fix should turn into HIT, and which current HITs it could break |

Write each answer as one JSON entry a line in `$BENCH/outbox/<version>-<date>/notes.jsonl`,
grouped by fix target, duplicates merged (the same fix for several comments is one entry
listing them): a lesson → `kind: lesson`; a review rule is not an entry: it goes in at
once, on trial (`h0-rules.py add`, the rule's Trigger, Failure, Verification, Exceptions,
Source lines; `--why` the comments it would have caught; the reviews then keep or remove
it), and a comment an existing rule should have caught is `h0-rules.py miss` (first miss:
`rewrite` it sharper); a deterministic
check, a skill step or wider access → `kind: note` (the backlog: work on h0 or the
project's tooling). `title` says the fix, `body` the cause, evidence and test fields above,
`topic` a short key per fix. Then deliver it as a run end does:
`python3 -I "$H0/scripts/h0-mailbox.py" deliver $BENCH/outbox/<version>-<date> --task bench
--run <version>-<date>`. Lessons go in on trial at delivery, and a fix counts as working only after a
new version's replay moves those cases (and drops no HIT).

**sessions**: how h0 talked to the user in live sessions on this machine, to improve h0
itself. It belongs to no project: it runs from any folder, also one without `_h0_context`
(h0-ctx's exit 3 does not stop this command; skip the profile), and talks in the language
the user writes in. `python3 -I "$H0/scripts/h0_sessions.py" gather` (since the last sweep; `--since
<date>`, `--json`): the sessions with an `/h0-*` command, the lines h0 wrote there that
carry its own words or English inside a Polish text or bare ids, what the user said when
confused or correcting, and tool errors from those and the unattended runs. Machine-local:
no session folder, or none since the last sweep, is an empty result, not an error. Flags are
leads: read each line with what came before and drop the false ones. Rating lines is not
done here: it is the retro's optional last step. A pattern behind several lines, a repeated confusion or a tool error that keeps coming back
is one entry in `$H0/_h0_context/proposals/sessions-<date>.md` with its evidence (project, date, the
line), never applied here. Then `h0_sessions.py mark`.

## Final message

A command that wrote a report (`report`, a replay's summary) puts it on the project's artifacts
first (preamble rule 13): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add --kind calibration --title "<what was compared>" --summary
"<recall per version in a few words>" --entry <the report> --skill h0-calibrate`. Per command, a few lines: cases touched, S recall per version (from the report), model
calls made, and the next command to run. Never paste the per-comment matrix; give its path.
