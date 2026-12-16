# How h0 gets better on your project

This page explains how h0 learns from its own runs on your project, and what you decide in it.
Read it when a run proposed a lesson, a status line says a review rule was removed, or you want
to know whether h0's reviews catch what your maintainers catch.

Project knowledge lives in `<project>/_h0_context/project/`, plain files you can read and edit:

| File | What it holds | Who reads it |
| --- | --- | --- |
| `lessons.md` | lessons (`LS-<4 hex>`): rules learned from past runs | every stage that loads lessons |
| `review-rules/<topic>.md` | review rules (`RR-<4 hex>`): how this project's maintainers review, each with a trigger | the project-rules reviewer in `/h0-review` |
| `worries.md` | what tends to go wrong here, where, how hard to undo and fix | `/h0-review` (the worries the diff touches), the plan's pre-mortem on the full lane |
| `removed.md` | rules and lessons the data removed, with the date and why | you |
| `rules-log.jsonl` | every add, use, miss and removal | `h0-rules.py` |

## Lessons and review rules: in on trial, out on data

There is no approval queue for lessons and review rules. They go in on trial by themselves and
the data keeps or removes them. You are told, not asked.

**How they come in**

- A run writes a lesson into its outbox. When the run ends, the lesson goes into `lessons.md` at
  once, on trial, with a new `LS-` id. A lesson that repeats one already there adds weight to it
  instead.
- When a maintainer's comment on your PR is something h0's review let through (an escape,
  found by `/h0-feedback`), h0 adds a review rule that would have caught it, on trial, or records
  a miss against the rule or lesson that should have caught it.
- `/h0-calibrate misses` does the same for comments a replayed reviewer missed (below).
- A team's answer from `/h0-retro reviewers` becomes a rule.

**How they go out.** After each review and each miss, `scripts/h0-rules.py` removes on its own:

- a noisy entry: 3 or more of its review rows dismissed in triage, and more dismissed than kept;
- an entry that missed twice since it was added or last rewritten (after the first miss it is
  rewritten sharper);
- a lesson still on trial that no stage used within 14 days of being added (a run that proposes
  it again, before or after its removal, starts a fresh 14-day trial).

Removed entries move to `removed.md` with the date and why. Older entries that never fired or
were never used are not removed for that alone; the retro shows them with a keep-or-drop
recommendation.

**What you see.** "status" in `/h0-hub` lists each rule or lesson added, rewritten or removed
this week, by id: what it changes for the next runs and why. Nothing to answer. To undo a
removal, say "bring back RR-1a2b" (or an `LS-` id).

In a shell:

```bash
python3 -I "$H0"/scripts/h0-rules.py recent <project>/_h0_context   # this week's changes
python3 -I "$H0"/scripts/h0-rules.py report <project>/_h0_context   # every entry and its data
```

Profile fixes and glossary terms are different: they change every later run, so they wait for
your word in the hub (`ok`, `ok A-4aef`, `A-4aef no: …`; see [daily hub](daily-hub.md#4-approvals)).

## Worries: what goes wrong here

`worries.md` is built from your project's own history: maintainers' labelled review comments,
fix and revert commits of the last year, bugs you noted after builds, lessons, and risk lines in
roadmaps, ADRs and tasks. Recent signals weigh more. A project with little history starts from
h0's seed list, kept to what the repository has (migrations, access code, outside calls, money
fields).

1. `/h0-init` shows the proposed list (each worry, how hard to undo and fix, where it lives, its
   strongest evidence) and asks what is missing or wrong. Your words become entries marked
   `by: user`. It writes the file only on your OK.
2. When a change touches a worry, `/h0-review` checks it against them: the project-rules
   reviewer sees the touched worries, and in round 1 two extra read-only reviewers check the
   change against them.
3. On the full lane, the plan's pre-mortem picks one action per touched worry: prevent (a step
   or a test), watch (a review check) or accept (one line why).
4. A refresh happens only through the retro or a re-run of `/h0-init`, on your OK; your
   `by: user` entries are kept.

## Leads

Runs note what they see outside their task as [leads](../concepts.md#lead) (`L-<4 hex>`),
unverified. Triage them in the hub: "leads", "check L-1a2b", then `ticket`, `task`, `drop`,
`later` or `remind <date>` ([daily hub](daily-hub.md#5-leads)). Unrated leads count toward the
next retro.

## /h0-retro: pick 1-2 changes

The hub's status says when a retro is due (two days since the last one and something waits:
finished tasks, approvals, notes about h0, unrated leads). Say "retro", or run:

```text
/h0-retro
```

1. It gathers what happened since the last retro: finished tasks and their numbers, your notes,
   maintainer comments on their PRs, answers that went against the recommendation, pending
   approvals and leads. Before it asks, it may ask you in one line how long you spent after each
   build and whether you found bugs later.
2. One question: up to 5 themes, strongest first, each with what it costs you now and what
   fixing it gets you. You pick 1-2 ("1", "1 3"); the rest waits for the next retro.
3. For the picked themes only, the proposals behind them, each with what you get, its evidence
   (which tasks, how often) and the exact change. Answer one word each: `1 ok, 2 no, 3 later`.
4. Accepted changes go where they belong: a lesson or profile line into `_h0_context`, a review
   rule through `h0-rules.py`, a worries refresh, stale or contradictory notes fixed. A change
   to h0 itself is written as a proposal file for whoever maintains h0, never applied from the
   retro. Declined ones are marked so they stop coming back.
5. It writes `_h0_context/retro/<date>.md`: what was agreed, where it went, what was declined.

Two narrower runs: `/h0-retro knowledge` (stale notes, unused lessons, contradictions) and
`/h0-retro reviewers` (a local page of places where reviewers ask for things that can't both be
done, for the team to decide once).

The retro is interactive only and applies nothing without your word. It reads GitHub, never
writes to it.

## /h0-calibrate: does review find what maintainers find? (experimental)

`/h0-calibrate` is a review benchmark. The answer key is what your maintainers wrote in review
on real PRs. Everything lives in `_h0_context/bench/reviews/`, one case per PR.

1. `/h0-calibrate collect 812 815 830`, or `collect --search "<gh query>"`: fetch reviewed PRs.
2. `/h0-calibrate label`: each maintainer comment is labelled substantive (S) or minor; you may
   correct the labels, since they are the answer key.
3. `/h0-calibrate replay <version>`: h0's reviewer runs blind on each PR's first-round commit
   (no maintainer comments, no labels). Each replay is a full reviewer run; it says how many it
   will start before starting more than three, and never replays a case that already has that
   version.
4. `/h0-calibrate score <version>`, then `report`: recall of S comments per version (hit,
   partial, miss), written to `report.md`.
5. `/h0-calibrate misses <version>`: per missed comment, the cause (no rule, rule not run, out of
   reach, dismissed, taste) and one fix. A review rule goes in on trial at once; a lesson goes in
   at delivery; a check or tooling change becomes a note. A fix counts only after a new
   version's replay turns those cases into hits without losing any.

`/h0-calibrate escapes` scores maintainers' comments on your own h0-built PRs against the task's
last review round. `/h0-calibrate outcomes` compares review rounds and comments on h0 PRs with
your other PRs and everyone else's, with no model calls.

Labels and scores are a model's call: when two versions differ by one or two comments, read
those rows before calling it a difference.
