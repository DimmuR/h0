---
name: h0-inspect
description: "h0: inspect a merged feature (one PR or many) for what would hurt users, admins or operators after launch, with a proof per problem and one local report page; also the screens-only look before wrap-up. Use for inspect <feature> or 'is it ready for launch'."
argument-hint: "<feature | #issue | PR list | work folder | path> [lenses=<lens,…> | lenses=ui] [models=<stage>:<model>,…]"
---

# h0-inspect

<!-- h0:load preamble question-format -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules;
   - `$H0/templates/question-format.md`: how decisions are put to the user (before the first question).
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

An inspection checks merged code as it is now, not a diff: seams between PRs, old code the
feature leans on, launch conditions (flag off, defaults, scale, retries, abuse). Every problem
in the report has a proof someone else can re-run: a failing test, a repro on a running stack
with its output, or a screenshot. Code reading alone is a lead, never a problem.

You are the orchestrator. The user is with you for the scope (§1); from the go on, the run goes
on by itself and stops only at a usage limit, at unknown usage before the deeper pass, or at
the end. Nothing is posted or pushed; the report stays local.

## The run folder

`RUN` = `<ctx>/inspections/<slug>-<YYYY-MM-DD>/`, the record after any compaction:

| file | what | who reads it |
| --- | --- | --- |
| `scope.md` | what the user agreed: feature, PRs, commit, contract sources, areas, lenses, size, limits, models | you |
| `brief.md` | the shared checker brief (from `$H0/skills/h0-inspect/templates/checker-brief.md`) | every agent |
| `areas.md` | per area: PRs, files, focus, lenses | every agent |
| `known.md` | the known list | validators and you only; checkers never |
| `limits.json`, `usage.jsonl`, `agents.tsv`, `notes.md` | limits, usage readings, agent tokens, the run's numbers | you |
| `created.txt` | everything created, in `h0-cleanup.sh` format | cleanup |
| `stacks.md`, `stub/` | URLs, accounts, recipe; stub AI provider and its lanes | every agent |
| `candidates/<area>/` | `facts.md`, `rows.md`, `leads.md`, `handback.md`, `evidence/` | checkers write; validators read |
| `validated/<group>.md` | verdicts | validators write |
| `deep/`, `leads/list.md`, `prompts/` | deeper-pass candidates and found-lists, the open leads, every prompt as sent | you |
| `report-data.json`, `report.html`, `share/` | the report | the user |

Agents write only names the harness lets a subagent write: `rows.md`, `leads.md`, `facts.md`,
`handback.md`, `validated/<group>.md` (`findings.md`, `report.md` and `summary.md` are refused).
When a write is refused anyway, the agent returns that file's full content in its final reply
under a line `=== <file name>`, and you save that section from its reply.

## Stages

Before every stage from §2 on: `python3 -I "$H0/scripts/h0-inspect.py" gate RUN <stage>`
(reads usage, logs it, compares with `limits.json`). Exit 4: a limit is reached: start nothing
new, let running agents finish, then go to §7 with what ran, and say which limit stopped it
and the usage at the stop. Exit 3 (usage unknown): carry on, except before §5, where you stop
and wait for the user. After each agent returns, `h0-inspect.py agent RUN <stage> <agent>
<tokens> [<minutes>]` with the token count from its completion notice. Within the limits,
never ask "continue?".

1. **Scope, with the user.** Read `references/scope.md` now and follow it. Done when
   `scope.md`, `brief.md`, `areas.md`, `known.md` and `limits.json` are written and the user
   said go.
2. **Setup.** Read `references/setup.md` now and follow it. Done when every checker has a
   worktree and database, the stacks the areas need are up, the stub and mail catcher run
   when the feature needs them, `stacks.md` says how to use them, and every created thing is
   a line in `created.txt`.
3. **Hunt per area, blind.** Read `references/hunt.md` now and follow it. Done when every
   area's checker returned and its folder holds `facts.md`, `rows.md`, `leads.md` and
   `handback.md` (or the saved `===` sections).
4. **Validate.** Read `references/validate.md` now and follow it. Done when every row and
   lead of every area has a verdict in `validated/`.
5. **Deeper pass.** Read `references/deeper.md` now and follow it (§ Deeper pass). Done when
   every recommended candidate ran and was validated, or a limit stopped it.
6. **Leads pass.** Same file, § Leads pass. Done when every lead still open is proven,
   dismissed with the command and its output, or "couldn't settle because …", and validated
   (or marked self-checked).
7. **Report.** Read `references/page.md` now and follow it. Done when `report.html`
   renders with no `CHECK:` line and the user has its path.
8. **Notes.** `h0-inspect.py notes RUN` into `notes.md` (per stage: weekly and per-model %
   at its start and used, agents and tokens), plus recall against the known list when
   `known.md` lists items (known items the blind checkers found / known items in scope, from
   the validators' `known` verdicts), what a limit left undone, and what to change next time.
   Unknown stays unknown; never in the report.
9. **Cleanup offer.** Show `"$H0/scripts/h0-cleanup.sh" RUN --dry-run` and offer
   `/h0-cleanup RUN` (stubs, forwarders and containers are `undo` lines: `--with-undo`).
   Nothing is removed without the user's yes; stack slots are released
   (`h0-resources.py slot release <holder>`) once their stacks are stopped.

## Models

Default: every stage runs on the main model. `models=` sets one per stage (`hunt`,
`validate`, `deep`, `leads`, `report`), passed as the Agent tool's `model`. The abuse lens
(injection, outbound requests, secrets) stays on the main model in every stage.

## Done

First put the report on the project's artifacts (preamble rule 13): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add --kind inspection
--title "<feature> issues" --summary "<n problems, the worst in a few words>" --entry <run folder>/report.html
--skill h0-inspect` (`--status partial` when a limit left areas unchecked). Then tell the user, consequence first: how many problems by severity, the worst ones in one line
each, the open questions, what a limit left undone (and the usage then), the report's path,
and the cleanup offer. The share archive (§7) only when they ask.
