# Worries: the format, and h0's seed list

A project's worry profile, `<ctx>/project/worries.md`, says what can go wrong in this
project, where, and how hard it is to undo and fix, from its own history. `scripts/h0_worries.py build` writes a
proposal from several signals, never one alone: maintainers' labelled review comments (the
bench, `bench/reviews/cases/*/case.json`), fix and revert commits per area, the bugs the user
noted after builds (`h0-queue.py note … bugs=`), `lessons.md`, and the risk lines of
roadmaps, ADRs and tasks ("Ryzyko:", "Risk"), and traced production bugs (`bench/bugs/traced.json`: each
bug with the PR that caused it and its class; the project's bug classes become worries of
their own, fed by those bugs only). Recent signals weigh more. A project with
too little history starts from the seed list below, kept to what h0-init detects in the
repository. The user confirms or edits the proposal before it is written (h0-init, the
retro); it is never refreshed silently.

What reads it: the planner's pre-mortem. For each worry the task touches it asks two things
about this task: what users would see if it happened here, and what preventing it would cost.
With the worry's own `undo` and `fix` that gives one action per worry, written in the plan:

- **prevent** (a plan step or a test): the consequence is serious or hard to undo, and
  preventing it is reasonable;
- **watch** (a review check): easy to undo and easy to fix, so a reviewer catching it is
  enough;
- **accept** (one line why): preventing it would cost more than the bug.

The actions are per worry. They never change the task's lane, review rounds or acceptance
checks as a whole.

## An entry

```
## access: Someone sees or changes what isn't theirs
undo: hard: what was seen can't be unseen
fix: easy: a guard closes the hole
paths: `backend/src/app/api/**`, `**/permissions/**`
words: permission, access, owner, role, token, 403
seen: 14 review comments (9 in the last 90 days), 3 fix commits, 1 lesson
by: h0
evidence:
- "This lists notebooks of every workspace, not only the user's." (review #3312, alice, 2026-10-02, backend/src/app/api/views.py:41)
- "fix: hide private notebooks from non-members" (commit 1a2b3c4, 2026-09-10)
```

- `## <key>: <what can go wrong>`: the key is a short stable name (refreshes keep it, a
  task records it); the title is the consequence in plain words, for whom.
- `undo` and `fix`: `easy` or `hard`, then why: how hard it is to take back once it
  happened (released, seen, stored), and to repair afterwards.
- `paths`: where it lives, as path globs from the repository root.
- `words`: what signals it in a task's criteria or file names. A word of four letters or
  more also matches longer words that start with it (`migration` matches `migrations`).
- `seen`: what the build counted, so the entry can be argued with.
- `by`: `h0` (rebuilt on every refresh) or `user` (kept as it is). An entry you add or
  change says `by: user`.
- `evidence`: one or two lines with their source.

<!-- seed list: parsed by h0_worries.py; `kinds` are the bench label kinds a theme takes
over, `detect` a regular expression whose match in tracked source files (names or contents;
not docs, data files or CI config) shows the project has the thing, `for` what the project
must ship (the profile's `ships`: app, library; default app) for the theme to be seeded; a
theme with `for` and no `detect` is seeded by the profile alone. History brings any theme in,
whatever the project ships. -->

## access: Someone sees or changes what isn't theirs (permissions, other accounts, tokens)
for: app
undo: hard: what was seen can't be unseen
fix: easy: a guard closes the hole
kinds: security
paths: `**/permission*`, `**/auth/**`, `**/*policy*`, `**/allowlist*`
words: permission, access, authoriz, authent, owner, non-owner, member, role, admin, staff, tenant, token, secret, leak, private, anonymous, csrf, xss, injection, sso, oauth, api key, allowlist, 401, 403, uprawnie, dostęp, właściciel, hasło
detect: (?i)\b(permission|authorize|authenticat|login_required|has_perm|allowlist|Guardian|Pundit|policy)\b

## data-loss: Data is lost, overwritten or left half-written
for: app
undo: hard: lost data comes back only from backups
fix: hard: repairing data, per customer
kinds: data
words: delete, deletion, trash, purge, cascade, lost, data loss, overwrit, corrupt, rollback, orphan, integrity, backup, usuw, usunię, utrat, nadpis, kopia
detect: (?i)\b(on_delete|cascade|delete_all|\.delete\(|DELETE FROM|purge)\b

## migrations: A database migration breaks the deploy or locks a big table
for: app
undo: hard: a released migration is undone only by another migration
fix: hard: a blocked deploy or a data rewrite
paths: `**/migrations/**`, `**/migrate/**`
words: migration, migrate, schema, alter table, add column, backfill, zero-downtime, migracj, schemat
detect: (?i)(^|/)migrations?/

## numbers: Numbers people act on are wrong (amounts, totals, rounding, currency)
for: app
undo: hard: people already acted on the wrong numbers
fix: easy: correct the calculation; wrong stored values need a repair
words: amount, total, sum, balance, rounding, decimal, currency, price, fee, tax, interest, percent, exchange rate, profit, valuation, kwot, sald, walut, kurs, prowizj, podat, odsetk, cena, wartość, zysk
detect: (?i:\b(amount|balance|price|currency|kwota|saldo|cena)\b)|\bDecimal\b

## outside: An outside service fails, times out or answers badly (APIs, AI answers)
for: app
undo: easy: revert the change
fix: easy: retries, timeouts, a clearer message
words: webhook, timeout, retry, rate limit, third-party, external, outage, openai, anthropic, claude, llm, prompt, hallucinat, ai, scrap, zewnętrzn, źródł
detect: (?i)\b(openai|anthropic|claude|llm|requests\.(get|post)|httpx|HTTPoison|Finch|Req\.(get|post)|urllib\.request|webhook)\b

## concurrency: Two things at once collide (races, locks, a job run twice)
for: app
undo: easy: revert the change
fix: hard: races are hard to see and to reproduce
words: race, concurren, lock, deadlock, atomic, transaction, select_for_update, simultaneous, twice, idempoten, duplicate job, równoczes, blokad, transakcj
detect: (?i)\b(select_for_update|transaction\.atomic|advisory_lock|Repo\.transaction|FOR UPDATE|celery|Oban)\b

## performance: Slow or heavy at real data sizes (query counts, big tables, memory)
undo: easy: revert the change
fix: hard: often a different query shape or a cache
kinds: perf
words: slow, n+1, query count, queries, performance, perf, memory, pagination, paginat, large, thousand, 10k, 100k, wolno, wydajn

## screens: Screens confuse people or look unfinished (layout, states, wording, prototype look)
undo: easy: revert the change
fix: easy: a follow-up on the screen
kinds: ux
words: layout, button, modal, toast, dialog, empty state, loading, mobile, phone, responsive, figma, scss, wygląd, ekran, przycisk, widok, układ

## design: Maintainers ask for it built another way (wrong layer, a second copy of a rule)
undo: easy before others build on it, hard after
fix: hard: reworking the layer or merging the copies
kinds: design, duplication
words: layer, reuse, duplicat, abstraction, refactor, already exists, generic, warstw

## regressions: Something that worked breaks (a bug in a busy area)
undo: easy: revert the change
fix: easy: the bug is usually small once seen
kinds: bug
words: regression, broken, crash, exception, błąd, nie działa

## api-contract: Code that uses the library breaks or behaves differently after an upgrade (a function, option, default or output changed)
for: library
undo: hard: released behaviour is already in users' code and stored results
fix: easy: restore the old behaviour or add a deprecation path
words: public api, signature, breaking, backward, compat, deprecat, default, option, flag, argument, cli, output, rename, remove, kwarg

## release: A broken or wrong package version gets published (files missing, wrong version, bad metadata)
for: library
undo: hard: a published version can't be replaced, only followed by a new one
fix: easy: a corrected release
words: release, version, publish, pypi, npm, crates, hex, gem, changelog, tag, wheel, sdist, packaging, manifest, metadata, build
