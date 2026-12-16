# h0-inspect: lenses

Cross-area checks, picked at scope (`references/scope.md`) and named per area in `areas.md`.
Each lens is a question every checker it is given must answer for its area, with a proof or
an explicit "could not check because". The project's `worries.md` adds its own.

- **flag off / edition / no provider**: the feature switched off, the open-source edition
  without paid modules, no AI provider or mail configured, self-hosted defaults. Which
  endpoints, background jobs, realtime events and triggers still run, and what users see.
- **runaway**: loops (the feature's own effect triggers it again; two instances ping-pong),
  floods (bulk import, webhook burst, piled-up schedules), single-worker defaults where the
  feature's jobs starve the product's other jobs.
- **duplicate or lost effects**: a retry, reconnect, worker killed mid-step or an event
  delivered twice repeats an effect (mail sent twice, row changed twice) or loses one silently.
- **abuse**: content from outside (rows, comments, fetched pages, tool results, webhook
  bodies) steering an AI or a template; outbound requests to internal addresses (provider
  hosts, URLs, redirects); secrets in API responses, realtime, exports, logs, errors. Always
  on the main model.
- **access**: the lowest-privilege actor who reaches each action and each piece of data,
  through the UI, the API, realtime and background execution; roles on every edition.
- **scale**: real data sizes, many users, migrations on big tables, unbounded lists and
  batches, query counts that grow with N.
- **lifecycle**: copy, duplicate, export/import, templates, snapshots, trash/restore,
  permanent delete: does every piece of the feature's state follow, and nothing it must not.
- **code health**: dead or unused code (functions, endpoints, settings, flags, translations),
  duplicated logic that already disagrees, comments, docs and rules that contradict the code
  or each other, tests that assert nothing; guards no test protects (remove the guard, run
  the area's tests, still green: at most 10 removals per area, from one script, reverted).
- **ux gaps**: what a user runs into that nobody told them. List the feature's actions (each
  button, menu entry and endpoint that changes something) with what each changes and
  cascades to, whether it can be undone, whether the UI asks first, what the user sees after,
  and who else it affects. Flag: destructive or disabling with no confirmation and no way
  back; cascades the UI never mentions (deleting X switches off Y); server limits the UI
  never shows until hit; success with nothing visible; controls disabled or hidden with no
  reason; silent effects on other users; generic errors. Prove each flagged action on the
  stack: do it, screenshot, try to get it back.
- **ui**: below.

## ui

Every surface of the feature, not only those a recent diff touched: each page, modal, menu
and list, from the app map's screens of its tasks (`h0-appmap.py --ctx <ctx> show --task <id>`
when `HAS_APP_MAP=1`) and its design sources (the work folder's `design.md` and screens,
Figma links in the issue). On the inspection's stack, per surface and state, the standing
checks of `$H0/skills/h0-disbelieve-ui/SKILL.md` ("The checks", items 2 and 3: keyboard,
hit areas, state walk, design fidelity when a design exists, actors × states × entry points,
same menu everywhere, layout sweep with `$H0/templates/ui-sweep.js`, the app as a whole:
reachable, consistent with its sibling, empty/loading/error states, phone width per the
profile's `ux.phone`). Their method and severities apply; their setup and output do not: the
stack, users and output are the inspection's. Every problem is a row with a screenshot; the
checker's `handback.md` also lists the surfaces checked and those it could not open, with why.
