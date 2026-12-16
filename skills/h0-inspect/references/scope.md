# h0-inspect: 1. Scope

Part of `h0-inspect/SKILL.md` (stage 1), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

Goal: the user and you agree on what is inspected, against which promises, by whom, and
where the run must stop, before anything starts. The user's time goes to the borders and the
limits; everything you can find out yourself, you find out first.

## Find it

- **PRs.** From the issue or epic (its sub-issues, linked and mentioned PRs:
  `gh issue view <n> --json body,title`, `gh api repos/<repo>/issues/<n>/sub_issues`), from the
  work folder's tasks (their `pr` in `task.json`), and `gh search prs "<feature words>" --repo
  <repo> --merged`. Merged ones only; list open ones apart (not inspected, may be known items).
- **Commit.** The profile's `default_base` tip now (`git -C <MAIN> fetch` then `rev-parse`):
  every worktree is detached there, and the report names it.
- **Contract.** What the feature promises, each claim with its source: the issue's acceptance
  and requirements, ADRs (`HAS_ADR`, the repo's `docs/decisions*`), PR bodies (`gh pr view <n>
  --json title,body`), user docs. This becomes the brief's contract section.
- **Known list** (`known.md`, kept from checkers): tracker items still open about the feature
  (the umbrella's unchecked items, open sub-issues, open PRs), earlier h0 reviews and work
  folders of it (`<ctx>/reviews/`, `<ctx>/work/`), PR review threads that deferred something.
  **Refresh every item against the reviewed commit**: a "draft" or "in review" PR may have
  merged before it (`gh pr view <n> --json state,mergedAt`); a merged one is no longer an open
  item. Each item: an id `K-n`, one line, its link, open or done at the commit.
- **Areas.** Cluster the PRs by what they change together (models, endpoints, tasks, screens),
  each area a slug (`engine`, `triggers`) with its PRs, the files their merges touched
  (`git show --name-only <merge>`), and a focus paragraph: the claims it carries and the
  risky spots you already see.
- **Lenses.** Cross-area checks from `references/lenses.md`, picked by what the feature does
  and by the project's worries (`<ctx>/project/worries.md` when it exists): a feature that
  calls an AI provider gets abuse; one with triggers or background work gets runaway and
  duplicate effects; screens get ui.
- **Size.** small: ≤5 PRs, one checker covering everything with the lenses inline; medium:
  2-4 area checkers, lenses folded into areas; big: area checkers plus lens checkers, run in
  waves (`references/hunt.md`). Say the size with the number of checkers and stacks, never a
  time or a cost.

`lenses=ui` (the hub's wrap-up): one area, the feature's screens, the ui lens only; the
known list and contract still apply; a stack is needed.

## Limits

Read usage now: `python3 -I "$H0/scripts/h0-usage.py"`. Show it as it is: weekly %, every
per-model weekly % (such as Fable), when each resets. Then ask, in the question format, for
the limits at which the run stops starting new stages: weekly X%, and per model for each model
a stage will use. Recommend values from what is left before each reset and what else the user
has this week (the hub's today, when it says); never as a cost of this run. Exit 3 (no
reading): say usage is unknown; the run will then stop before the deeper pass and wait.
Write `RUN/limits.json`: `{"weekly": 85, "models": {"Fable": 60}}`.

## Settle and write

Put to the user, in the question format, only what changes the run: areas and their borders
(an area to merge, split or drop), lenses, the models per stage when they want other than the
default, the limits. The real-model arm (a real AI provider for facts a stub can't give, such
as whether a model obeys an injected instruction) is off unless the user turns it on and names
the provider, host and model; its claims are validated like any other. Then write `RUN/`:

- `scope.md`: the feature, PRs with titles, commit, contract sources, areas, lenses, size,
  models, limits, the open PRs left out and why.
- `areas.md`: one section per area (slug, PRs, files, focus, lenses).
- `known.md`: the refreshed known list.
- `brief.md`: `$H0/skills/h0-inspect/templates/checker-brief.md` filled in (every `<…>`;
  the contract with its sources; paths absolute). Read it once as a checker would: nothing
  in it may name a known item, an earlier finding or a review.
- `created.txt`: the header `main: <MAIN>`.

The user says go: the run starts at §2 and goes on by itself.
