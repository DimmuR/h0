# h0-build: Parent and restack

Part of `h0-build/SKILL.md` ("Parent and restack"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

The task's `parent` (a PR, branch, SHA or task id) is where its branch sits;
`resources.base_sha` is the commit below the branch. Everything below it is pre-existing
for reviews unless this change worsens or exposes it. The start gate notices a moved
parent and creates a restack task that the change `needs`; in a queue run, parents are
local task heads (SHAs), never remote branches.

The `restack` stage, in the change task's `WT` with a clean tree:

1. `git branch h0/<id>-pre-restack-<n> <BRANCH>` (backup).
2. `git rebase --onto <new-sha> <base_sha> <BRANCH>`. On conflict: resolve keeping both
   sides' intent; never drop the parent's changes; log each resolution in `decisions.md`
   (`by: restack`). If it can't be resolved sensibly: `git rebase --abort`, keep the old
   base, outcome blocked with reason `conflict`.
3. Migrations (profile `paths.migrations`): if the parent added migrations in the same app
   or module, follow the profile's restack gotcha (renumber after the parent's leaf, fix
   dependencies, merge rather than add where the project rules say so). Run the profile's
   `migrate` command on `DB` under `$CAP` (recreate it if a renumbered migration was
   already applied).
4. With the task's stack running: restart it from `WT`. Rerun the touched-area tests (rule
   4). Fix fallout in a `fix(<id>): Restack on <parent-sha>` commit.
5. Record the new base (`h0-task.py set <change id> resources.base_sha <new-sha>`), rerun
   the hook install with it (`install_hooks.py install <WT> --base <new-sha> --profile
   $PROFILE`), and write `TASK_DIR/range-diff.md` (`git range-diff
   <old-base>..<backup> <new-base>..<BRANCH>` with a short summary). `result.json` carries
   `"parent_head": "<new-sha>"`.

The next `self-check` round focuses on the restack delta first.
