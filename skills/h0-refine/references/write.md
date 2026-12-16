# h0-refine: 4. Write

Part of `h0-refine/SKILL.md` ("4. Write"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

All under `<ctx>`:

- **single**: `work/<id>/feature.md` with frontmatter `id`, `kind` (`small` | `bug`),
  `issue: <n>`, `change_id: <change id>`, `status: in-progress`, `created`, `updated`,
  `tracker: <issue URL>`, then a one-line purpose and an empty `## Overrides` YAML block.
- **idea** (`references/idea.md`): a new root idea's work folder as **feature**, its
  `feature.md` holding the whole, plus `tickets:` (the ticket answer for this idea) and
  `concerns:` (one line per cross-cutting concern and how it is handled). A part that is an
  idea: its roadmap entry with `kind: idea`, `parent:`, no `change_id`, and
  `tasks/<T-id>/idea.md` (`$H0/templates/idea.md`); shared decisions in `work/<id>/core.md`
  (`$H0/templates/core.md`).
- **feature**: a new `work/<id>/feature.md` (as above, `kind: feature`, no `issue` or
  `change_id`; `tracker:` the epic) and `work/<id>/roadmap.md` when the work folder is new;
  then the roadmap entry appended under a `### <id>: <title>` heading (yaml: `id`, `kind:
  foundation` for groundwork or `idea`, `parent` for a part of an idea, `change_id`, `issue`, `outcome`, `deps`, `stack_parent`,
  `status: todo`, `size: small|medium|big`, `owner` (who decides it), `required_by` (only when
  a business need makes an optional part required: who, why, date), then 2–4 lines of scope and risks) and a dated line under `## Changes`. Refining a roadmap entry, write or update its
  `story:`: one sentence, what the user gets, consequence first, in the project's language.
- The task: its folder and `task.md` from `"$H0/scripts/h0-ctx.sh" --create <change id>
  --work <work id> --title "<issue title>"`, and its `task.json` (as below).
- `tasks/<change id>/task.md`: outcome (one paragraph), acceptance criteria `AC-n` as
  agreed (source: the ticket, research, or the user, said per criterion), out of scope
  (with the owning ticket), dependencies and stack parent, `## Approach constraints` (one
  line per settled approach decision: the decision, the choice, why, and the closest
  feature's mechanism with `path:line`; `None: <why>` when the task makes no costly
  decision), and `## Sources`: one line per
  snapshot this task uses (`sources/issue-3443.md`, …). That list, not the folder, says
  which tickets belong to this task: a feature's `sources/` holds every task's tickets.
  A UI task adds the design frames it uses there too.
- `## Screens`, only for a task that adds or changes a screen: one line per screen
  (`<name> (<route>): new | changed · reached by <way in> · start screen yes/no · phone
  <need> · sibling <screen>`), then one line per UX decision and design conflict settled
  (the choice and who settled it). Its presence is what makes the plan write its own
  `## Screens` and the reviews check the app as a whole.
- `tasks/<change id>/checks/acceptance/`: `index.md` and one `ac-<n>.<ext>` per checked
  criterion, as [Acceptance checks](../SKILL.md#acceptance-checks) agreed. Then
  `python3 -I "$H0/scripts/h0-checks.py" lint <change id>` prints nothing; fix what it
  prints. A criterion reworded later in refine gets its check rewritten with it.
- Inbox entries, only when a related ticket says something this task (or another) must
  honour (a promise, a dependency on its behaviour, a known limit): one
  `RUN_DIR/outbox/notes.jsonl` entry each (`kind: inbox`, `task` the target, the ticket and
  the text in `body`), delivered to the target's mailbox at run end.
- The glossary: each term settled here, with its source, as `$H0/templates/glossary.md`
  says (a new `<WORK>/glossary.md` gets its line in the project file).
- The snapshots: move `<ctx>/logs/refine-<n>/*` into `work/<id>/sources/` (replace older
  snapshots of the same numbers).

Then check: `"$H0/scripts/h0-ctx.sh" --issue <n>` resolves to the new task.
