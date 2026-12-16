---
name: h0-project-review
description: "h0: review a PR, branch or h0 change the way the project's maintainers do, with the project's review rules, and check the code against its plan, decisions, ADRs and acceptance criteria. Use when asked to review against the project's rules, plan or ADRs."
argument-hint: <pr-url | pr-number | branch | task id | change-id> [task=<id>] [depth=full|checkpoint] [phases=1..P] [base=<ref>] [out=<dir>] [ids=<task id | folder>] [worktree=<path>] [facts=<dir>]
---

# Project Review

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

Produce an evidence-backed report whose findings can be pasted as line comments.
Explain issues and resolution criteria without applying implementation fixes unless
the user separately requests implementation. Never post to GitHub: the user's go posts a
walked review (`h0-post.py review`, `$H0/skills/h0-review/references/pr-end.md`).

Write the report and evidence to `out=` when a caller gives one, else
`<ctx>/reviews/<id>/` (`<id>` = `pr<N>` for PR N, the branch slug or the change id). Run as a
subagent (unattended, the caller asks for the reports as your reply): the report is your
final reply, never a written `report.md` (subagents can't write report files; the caller
saves it), within the caller's line budget, findings first; evidence is written to `out=`
as usual. Review worktrees go under
the profile's `worktrees.root`, each with its own database (profile `worktrees.setup`) and
pushes disabled (`"$H0/scripts/no-push.sh" <worktree>` right after creating it).

## Arguments

| Arg | Default | Meaning |
| --- | --- | --- |
| target (positional) | asked (interactive) | PR link or number, branch, or an h0 task or change id (its folder gives the documents; the code is the task's branch, else the current branch or the one named) |
| `task=` | from the target | An h0 task: `h0-ctx.sh --task <id>`; its `TASK_DIR` is the task for the documents |
| `depth=` | `full` | `full`: everything below, tests and probes included. `checkpoint`: plan phases in scope, read only, no runs ([references/documents.md](references/documents.md#checkpoint-depth)) |
| `phases=` | all | Plan phases in scope, `1..P` |
| `base=` | the PR's base, else the plan's `base` | Comparison base |
| `worktree=` | a new review worktree | An existing checkout at the reviewed head is used as is (read only); otherwise the review worktree is created there |
| `out=` | `<ctx>/reviews/<id>/` | Report and evidence |
| `ids=` | the task with `task=`, else `out=` | where finding ids (`P-n`) come from (`h0-task.py next-id`) |
| `facts=` | none | A facts folder (h0-review ran `disbelieve_facts.py` once for every reviewer): its `facts.md` holds the change's tests on head and base, diff_guard and the boundary rules. Read it instead of running those again; wait for `<dir>/facts.done` first |

**Documents.** Read [references/documents.md](references/documents.md) when a task
resolved, at `depth=checkpoint`, or when ADRs or a glossary exist (h0-ctx's `HAS_ADR=1`
or `HAS_GLOSSARY=1`, or the profile's `sources.adr`). It checks the code against the
plan, decisions, ADRs, glossary, acceptance criteria, inbox and limitations, and those
documents against the code. A plain PR in a project without ADRs or a glossary does not
need it.

## Modes

- **Interactive** (the user runs it): with no target, offer the current branch's PR, the
  newest `plan.md` under `<ctx>/work/` and the user's open PRs, with a recommendation.
  After the report, walk the findings one at a time: fix now (a fix the user asks for
  is allowed, as above), defer, reject, or record a lesson (`h0-rules.py add-lesson`, on
  trial) when the user picks it.
- **Unattended** (the caller's prompt says nobody answers, as h0-build's and h0-feedback's
  do): ask nothing, return the reports as the caller asks. Lessons go in the run's
  `outbox/notes.jsonl` (`kind: lesson`); delivery puts them in on trial.

Preserve the author's checkout and existing changes. Keep diagnostic scripts, test
additions, and instrumentation in a temporary directory or isolated review worktree;
do not commit them or leave them in the author's submission. Keep useful evidence
available to the author and report its location and reproduction command.

## Review principles

Use these invariants instead of accumulating a universal list of edge cases:

1. **Risk follows semantic reach, not diff size.** Trace every consumer of a
   shared registry, base class, setting, component, payload, or persisted shape.
2. **One concept has one owner and one snapshot.** Resolve mutable facts once and
   pass the same typed value through validation, authorization, accounting,
   execution, metadata, and serialization. Parallel implementations must delegate
   to one contract or prove they cannot drift.
3. **Correctness is a timeline.** Review creation, use, change, failure, retry,
   concurrency, restart, and removal rather than only the final saved state. Every
   derived value needs a producer, source inputs, invalidators, and consumers.
4. **Different meanings need different states.** Do not collapse missing, empty,
   false, zero, inherited, not loaded, invalid, skipped, partial, and failed when
   they cause different behaviour or recovery.
5. **Persistence creates a compatibility contract.** Anything users can save,
   reference, export, cache, or derive from needs a rollout and recovery story when
   its representation or semantics change.
6. **Judge actual effects, not configured intent or proxies.** Authorize before an
   effect, account for work actually attempted, clean up resources actually owned,
   and test the claimed outcome rather than a nearby count or callback.
7. **Assume hostile input and least authority.** A user must not read, alter,
   execute as, or consume resources belonging to a capability they do not have.
   No response, log, trace, event, or fallback may disclose protected context.
8. **Cost is per-unit work multiplied by real fan-out.** Evaluate realistic
   cardinality and concurrency, and bound the complete operation rather than one
   convenient phase.
9. **Tests are read too.** Each test needs a real trigger and one owner layer;
   overlap across layers, repeated setup and scenarios that cannot happen cost the
   reviewer time and protect nothing (`$H0/skills/h0-build/references/tests.md`).

## Workflow

### 1. Establish the contract

- Use the current worktree when it already matches the revision being reviewed.
  Otherwise create an isolated review worktree at that revision; never switch
  branches in the main clone or overwrite local changes.
- Read the PR description and every linked issue. Inspect the diff against its real
  base; for a stack, review only the layer against its parent, not the default base.
  Record the base ref, comparison base (merge-base), and head commit. Ensure source,
  diff, and test results refer to those revisions; disclose any local changes.
- With documents to check, read [references/documents.md](references/documents.md)
  now; at `depth=checkpoint` it replaces this step's PR parts with the plan's scope.
- For a re-review or comment-triage request, read
  [references/re-review.md](references/re-review.md) before inspecting findings.
- State in three sentences: the problem, intended behaviour, and approach.
- Before flagging a behaviour, tag it a requirement (ticket, ADR, recorded decision) or
  an implementation choice, and cite the source. A requirement is not a finding; when
  it looks wrong, ask a question that names its source.
- Identify the feature flag, affected products/layers, persisted contracts, trust
  boundaries, expected cardinalities, and every measurable claim.
- With `HAS_BEHAVIOUR=1`, read the rules of the areas the diff touches
  (`h0-appmap.py rules --area <a>`): a change that breaks a rule its criteria or PR text
  don't name as changed (`was: …`) is a finding.
- Build a semantic reach map for shared primitives. A one-line edit can require a
  wider review than a new isolated module.

Fetch missing refs before creating the isolated worktree. Do not run `gh pr checkout`
in the author's checkout; fetching a ref does not require switching that checkout.

### 2. Route to relevant topics

The project's ruleset lives in `<ctx>/project/review-rules/`. When h0-ctx printed
`HAS_REVIEW_RULES=1`, read its `README.md` (the router) and follow it: it names the topic references to load for which kinds of change.
Read every selected reference completely, and do not load unrelated references. Select
more than one when a change crosses concerns. Rules carry an id in their heading (`RR-xxxx`):
name it on every finding a rule backs (`Rule: RR-xxxx`; a lesson: `Lesson: LS-xxxx`), and end the report with `Rules
checked:` and the ids whose trigger matched the diff, found something or not. The rules are
judged by these two lists (`h0-rules.py`), so a rule you only skimmed is not listed. Also apply `<ctx>/project/lessons.md`: a
lesson is a rule; a lesson that contradicts a rule flags that rule for repair (say so in the
report). With `HAS_REVIEW_RULES=0`, don't look for the folder: review on the principles
above and the screen below, and say so in the report.

A topic reference may say it holds predictions (the project's review history) rather
than rules. At full depth, match the diff against it and report each match under
**Predicted comments** with its source thread and likelihood; it is a finding only when
a rule or lesson backs it. Drop predictions that go against a requirement (step 1).
Checkpoint depth skips predictions.

For any behavior-affecting change, including CSS or configuration, perform a quick
security and scale screen even when no reference was selected for it:

- Can a lower-privilege actor, crafted input, stale client, or alternate entry point
  reach a protected read or effect, or expose data in output or observability?
- What is the expected number of users, workspaces, rows, fields, elements, actions,
  events, or external calls, and does any cost multiply with it?

If either answer is non-trivial, load the corresponding reference.

At full depth, also run `python3 -I "$H0/scripts/diff_guard.py" <worktree> <base> --profile
<PROFILE>` (seconds; with `facts=`, read its rows in `facts.md` instead): check each `flag` row and the `stale-docs` and `hot-paths` candidates
against the code, and report the confirmed ones as findings with their rule. Then the
profile's `guards.boundary_check` commands from the worktree (if any): a break the diff
causes is a finding (major; the layer rule it breaks).

**Claims** (both depths). Check the change's own claims, as a table in the report
(claim | where | check | result):

1. List them: comments and docstrings the diff adds or touches, the PR body or draft,
   commit messages, DECISIONS / ADR / docs entries, recorded limits. Keep the ones a
   check can settle ("only X calls Y", "every path checks Z", "nothing else writes F",
   numbers).
2. Structural claims: `ast-grep run -p '<pattern>' -l <lang> <paths>` (when `ast-grep`
   or `sg` is installed; else grep) over the repo, base-branch code included. Numbers
   and behaviour: a probe (full depth) or `needs run` (checkpoint).
3. Confirm every zero with a plain `grep -rn` of the name.
4. A false claim is a finding at the severity of what it hides.

**One owner per rule.** Each rule the diff adds or changes (a limit, a permission, an
eligibility check, what an action writes) is decided in one place; grep the feature area,
base-branch code included, for a second implementation. Found: a finding, with the input
where the two disagree, or "can't disagree today"; severity as severity.md says.

### 3. Verify behaviour

At `depth=checkpoint`, skip the runs in this step: trace by reading and mark what only a
run can confirm `needs run`.

- Run the focused tests through the profile's `commands` (heavy runs under
  `"$H0/scripts/cap.sh"` with the profile's caps). With `facts=`, the change's own tests
  already ran on head and base: cite `facts.md` and run only tests it does not cover. Report the exact commands and
  outcomes; never imply a test ran when it did not.
- Run no mutants. In an h0 run, h0-disbelieve owns mutation and the fixer's red runs
  show each fix is guarded; a test gap you report names its trigger (actor, entry
  point, input or state).
- Trace the happy path end to end, then test the state transitions and attack/scale
  hypotheses selected by the topic references.
- When the diff changes what something means (a field's semantics, an ordering, a
  return value), grep for the old meaning in code, docstrings, comments and test
  asserts. Each leftover is a finding.
- Reproduce suspected bugs with a failing test, request, query plan, browser steps,
  or a traced call chain. A plausible concern without evidence is a question.
  Reduce the case to the smallest trigger that preserves the failure; record its
  prerequisites, expected result, and observed result.
- Compare the same reproduction or traced path against the recorded comparison
  base. Pre-existing bugs are recorded separately unless this layer worsens or newly
  exposes them, or they break what the change is for; describe that incremental impact. The default base is only
  supplementary context when it is not the reviewed layer's base.
- Verify PR claims using the actual effect. Performance claims need representative
  data; security claims need an adversarial path; UI claims need browser behaviour.

Follow the profile's test gotchas. Use the worktree's stack and ports for browser checks
(profile `stack.script`), never the developer's own.

### 4. Report

Read [report-template.md](report-template.md) only when writing the report (at
`depth=checkpoint`, the shape documents.md names instead). Order
findings by impact. Give each finding a stable `P-n` across review rounds (from
`h0-task.py next-id <ids> P`: `ids=` from the caller, else `out`), a precise
location, reproducible evidence, consequence, and how the author can verify
resolution. Include concise ready-to-post wording.

Omit suggested alternative directions by default. Include one only when the current
approach has substantial, demonstrated problems and a different approach would
materially reduce those problems or the complexity needed to solve them. Explain
the concrete benefit and relevant tradeoffs, including the cost of changing course.
Another valid implementation or a stylistic preference is not grounds for proposing
a redesign. Preserve a workable approach and focus feedback on the required outcome.

Severity: `$H0/skills/h0-disbelieve/references/severity.md`, the scale every h0 review
uses; merge impact is assessed separately.

Explain why a finding blocks merging or can wait. Missing access to a service,
representative data, or credentials is a review limitation, not proof of a defect.
For an acceptance-critical evidence gap, state the guarantee at risk and the exact
verification needed. Use **Incomplete** when unavailable evidence prevents a
defensible verdict; record other confirmed findings normally.

A feature flag is never a reason to defer a finding: flags are temporary, so code
behind one is held to the same bar. Broken code must not land alone; a suggested
stacked fix must state that the base cannot merge by itself.

A security finding is never dropped or downgraded for scope: it is fixed in this
change, or handed to the task that owns it with an acceptance criterion, only when nobody
can reach the hole before that task lands (its flag off, this PR not merged alone).

## Comment quality

Read `references/comment-quality.md` now and follow it (again after a compaction): how each finding and ready-to-post comment is written.

## Extend this skill

When adding or changing review rules (the project's `<ctx>/project/review-rules/`, or
this skill's process), read [references/maintaining.md](references/maintaining.md) for
ownership, evidence, exceptions, and behavioral validation. Ordinary PR reviews do not
need that guide.
