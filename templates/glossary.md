# Glossary

The project's own words, each defined once and exactly, so a question, a criterion, a
screen label and a code name mean the same thing. Without it a stage asks about "the
account result" while nobody said whether it counts unrealized gains, dividends, fees or
tax, and the user, the plan and the code each pick their own answer.

**Where**
- `<CTX>/project/glossary.md`: terms the whole project shares.
- `<CTX>/work/<work>/glossary.md`: terms that exist only inside one feature work folder. The
  project file lists each one under `## Feature glossaries`, one line with what it covers.

A term lives in one file: the feature's when only that feature uses it, else the
project's.

**Owner: the user.** A term is written straight into the file only when the user settled it
in this session (an interactive refine or plan). A run without the user (auto, the queue)
proposes it instead: an outbox entry `{"kind": "term", "title": "<term>", "body": "<the
entry in the format below, and which glossary file>"}`, applied after the user's OK in
`/h0-hub` approvals. A feature that needs a project term with another meaning gets another word.

**Who uses it**

| stage | does |
| --- | --- |
| refine, plan | read both files for the task; build or extend them for the terms the task uses (below); ask a missing or open term's definition first (the question format); write each term they settle |
| plan-check | a domain term the criteria, `## Screens` or the phases use that is missing, open, or used against its entry: a finding |
| implement | names the code and labels the UI with the entry's code name and UI label |
| self-check (project-review) | a UI label or code name the diff gives a term that differs from its entry or is one of its _Avoid_ words: a finding |

## Format

```
# Glossary: <project or feature name>

<one or two sentences: what this context is>
UI language: <language of the labels users see> · Updated: <YYYY-MM-DD> by <task id>

## Feature glossaries
- [Portfolio](../work/portfolio/glossary.md): deposits, transactions, results

## Language

### Portfolio

**Account result** · UI: „Wynik konta” · code: `Portfolio.account_result/1`
What the whole account earned or lost so far: account value minus net deposits.
Includes: realized and unrealized gains, fees and transaction costs. Excludes: dividends
(not recorded yet), tax (none on this account type).
Example: deposited 10 000 zł, withdrew 2 000 zł → net deposits 8 000 zł; positions
7 500 zł + cash 900 zł = account value 8 400 zł → +400 zł, +5.0 % (400 / 8 000).
_Avoid_: profit, gain, zysk, P&L, return
Source: user, refine of T-02 (2026-11-14)

**Net deposits** · UI: „Wpłacono netto” · code: `Portfolio.net_deposits/1`
Money put into the account minus money taken out. Excludes: fees, buys, sells.
Example: deposits 10 000 zł, withdrawals 2 000 zł → 8 000 zł.
Source: code, `lib/app/portfolio.ex:88`
```

Per term:

- **Name**: the word the tasks and questions use, in their language. Bold, then the UI
  label as users see it (in the UI language; `UI: –` when no screen shows it) and the
  code name (`code: –` until code exists; the plan names it, implement fills it).
- **Definition**: what it is, one or two sentences. Not what it does, not how it is built.
- **Includes / Excludes**: the boundary cases a reader would otherwise guess: what counts
  and what doesn't, each excluded part with where it went when known.
- **Example**: for every quantity (money, counts, durations, dates, percentages): real
  numbers and the arithmetic, so two people can check they compute the same value. Other
  terms: one concrete instance, or none.
- **_Avoid_**: the other words for the same thing, in both languages. Pick one, be
  opinionated; a question, a criterion, a label or a name never uses an _Avoid_ word.
- **Source**: `user, <stage> of <task> (<date>)`, `decider, <stage> of <task>`, `ADR
  <file>`, `docs <path>`, `code <path:line>`, `UI <path:line>`.
- **Open**: `Open: <what is unclear>` when the sources disagree or leave a boundary
  unsaid. An open term is undefined for the question format: asked before it is used.

Only words this project gives its own meaning: its business objects, quantities, states
and roles. Never general programming terms (timeout, cache, migration) or a word used with
its dictionary meaning. Group terms under `###` headings when clusters appear.

## Building it (first need)

The first refine or plan that uses a domain term with no glossary creates the file; every
later one adds the terms it uses. Never a sweep of the whole project: only the terms the
ticket, the criteria and the screens of this task use. Facts first, from the strongest
source:

1. An accepted ADR's terms section, the repo's own glossary or domain docs (the profile's
   `sources.adr`, `sources.agent_docs`).
2. The code that holds or computes it: the model and its fields, the function and its
   formula (`path:line`). A quantity's definition and example follow what the code
   computes, checked by computing the example from it.
3. The UI strings: the label and its tooltip or help text (templates, translation files),
   which give the UI label and often the user's own words.

Sources that disagree (the ADR nets fees out, the code doesn't), one word the code uses
for two things, or a boundary none of them settles: write the entry with `Open:`. A
term with no source at all (the task introduces it) gets no entry until it is asked.
Then add one line to the run's `notes`: "glossary: N terms added, M open".

## Keeping it current

- Read both files at the start of refine, plan, plan-check, implement and the
  project-review. Re-read the file just before writing: other tasks may have written.
- Write a term when it is settled, with its source: the user's answer, the decider's
  choice, or what the code shows. A changed definition replaces the old text and adds
  `(was: <old definition>, until <date>)` to `Source`, so earlier plans can be read.
- A `Source: decider` entry is defined but unconfirmed: an interactive stage that uses it
  asks it once as a definition question, A the recorded definition.
- Edit only the terms this task uses; a term another task settled is changed only by a
  question that says so.
