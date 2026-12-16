# Core

What two or more parts of a big idea share: the new state they read or write, the one base
flow, how the work is released, and the decisions behind them. It lives in
`<WORK>/core.md`, written right after the parts list and before their order. Without it each
part decides the shared model on its own, and the second part rebuilds what the first got
wrong (it happened: a shared notes file had to be written by hand after two parts).

**The gate.** Until the user settles it, the parts that touch the core are neither ordered
nor refined. In existing code, its first step reads the code the core changes. A question
may stay open when its owner and the first part that needs it are logged under Open: then
the gate holds only the parts that build on it, and the rest go ahead.

**Every decision has an owner**: the user, or a named person, team or repository outside
(a manager, another team, a SaaS repo). Before the first part that builds on a decision
someone else owns, refine drafts a short message to that owner with a named example from
the user's app (`<WORK>/drafts/`); the user sends it.

**Changing a decision.** Never in passing (a refine, plan or feedback answer): the question
stops, the roadmap parts building on it are listed (built ones with their PRs), its owner is
asked, and the change lands here, in the ADR draft and in those entries together, with a
dated line under the decision.

**Scale is filled by h0, not asked.** The realistic count of each new record and state (from
the profile, else marked `estimate`) and every action that touches many at once (a setting
switched, a bulk change, a periodic job, a copy per edit) with where it runs; the user
corrects numbers. (It happened: switching a setting off over 200 000 records took ~40 min
and failed until redesigned.)

**Design source.** Where the screens are drawn and what is not drawn; each part's refine
reads its frames from there, and a screen or state not drawn is a question in that part (or
a prototype).

**Decisions for the team are ADRs.** A decision that spans parts and needs the team's
agreement is drafted in the project's ADR folder (profile `sources.adr`, following its README
and numbering); this file links it and never copies it. A part's own decisions stay in its
task (`D-n`).

## Format

```
# Core: <idea title>

Written <date> with <the user>. Settled: <yes | no: what is open>.

## New state
- <record or field>: <what it means, who writes it, who reads it>

## Scale
- <record or state>: <realistic count> (<profile | estimate>)
- <action touching many: switch, bulk change, periodic job, copy per edit>: <how many at
  once, where it runs (request, job, migration)>

## Design source
<file or page, its frames per part; not drawn: screens and states with no design>

## The base flow
<the one path every part builds on, in steps; "never add a second path that …">

## Release
<behind a flag or not, migrations, what ships together, what must not ship alone>

## Shared decisions
1. <decision>: <why> (<ADR link, or "this file only">). Owner: <who>.
   Changed <date>: <from → to, why, parts affected>

## Open
- <question>: owner <who>, needed by <first part that builds on it>; blocks <those parts>
```
