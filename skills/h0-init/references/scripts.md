# Generated scripts

h0-init writes project scripts into `_h0_context/project/scripts/` only where a script makes
a step repeatable: giving a worktree its own environment and database, and running a dev
stack beside the developer's. Everything else stays prose in the profile. Each script is
written for this project from what detection found, then run once at init to prove it works.

## `worktree-setup` (profile `worktrees.setup`)

```
worktree-setup <worktree> <db> <run-id> [KEY=VALUE ...]
```

Does, in this order, and stops with exit 4 and the failing step's log tail on the first
failure:

1. Copy the main checkout's env file (profile `worktrees.env_file`) into the worktree, then
   append the overrides: the worktree's own database name, its own cache/queue index when the
   project uses one (pick one nobody uses), a run-specific temp/prefix dir, then every
   `KEY=VALUE` argument as given (the caller builds them, for example a feature flag from
   the profile's `feature_flags`; the script attaches no meaning to them).
2. Create the database `<db>` (refuse a name in `database.forbidden`; exit 4 if it exists).
3. Install dependencies the way the project does (real installs, no symlinked dependency
   folders shared with the main checkout).
4. Run the migrations.

Writes one log per step to `$H0_SETUP_LOGS` (default `<worktree>/.h0-setup-logs`). Heavy
steps run under `"$H0/scripts/cap.sh"` when `H0` is set and the platform has
`systemd_user`. Prints `KEY=value` lines for what it decided (database, cache index, …);
the cache index line is `CACHE_INDEX=<n>` so callers can log it for cleanup.

## `stack` (profile `stack.script`), only when the project has a runnable dev stack

| Call | Does | Prints / exits |
| --- | --- | --- |
| `start <worktree> <name>` | start (or reuse) the stack from the worktree on spare ports (`stack.spare_from`, then +10 until free), with its own database and cache index, memory-capped when the platform allows | `FE=`, `BE=`, `SHA=`; exit 3 not enough memory, 4 failed |
| `stop <name>` | stop it and undo its env changes | |
| `status <name>` | running or not, the recorded env, `PEAK=` when measurable | |
| `mem` | free memory check before a browser run | exit 3 when too little |
| `user <name> <email> <password> [display name]` | sign up through the app's API (ok if it exists) | an API token |

`<name>` is `[a-z0-9-]`. State and logs go to `_h0_context/stacks/<name>/` (the script's own
location tells it where `_h0_context` is). It never touches the developer's stack on
`stack.user_ports`, never restarts what it did not start.

## Out-of-repo tools (`tools`)

When the user wants a checker the repo doesn't have, install it under the profile's `tools`
(default `$CTX/tools/<name>/`), never as a project dependency, and point the profile's
commands at it. Check it once on the base in the scratch worktree (section 4).

dependency-cruiser for a JS/Vue frontend:

1. `mkdir -p $TOOLS/depcruise && cd $TOOLS/depcruise && npm init -y >/dev/null && npm i
   dependency-cruiser@18 @vue/compiler-sfc@<the project's vue version>
   typescript@<the project's version>` (installing the compilers next to it is what lets it
   parse `.vue` and `.ts`; a plain `npx depcruise` can't see the project's; v16 crashes on
   Node 24).
2. `$TOOLS/depcruise/resolve.cjs`: a resolve-only webpack config, so aliases resolve:
   `module.exports = { resolve: { extensions: ['.js','.ts','.vue','.json'], alias: {
   '<alias>': path.join(root, '<dir>'), … } } }` with `root` from `process.cwd()` and the
   aliases from the project's bundler config.
3. `$TOOLS/depcruise/config.cjs`: `forbidden` rules from the repo's stated layering (start
   with `no-circular` as `warn`), `options: { doNotFollow: { path: 'node_modules' },
   exclude: { path: 'node_modules|\\.spec\\.|__snapshots__' }, webpackConfig: { fileName:
   '<abs path to resolve.cjs>' } }`.
4. Profile: `guards.boundary_check: ["cd {WT}/<frontend dir> && {TOOLS}/depcruise/node_modules/.bin/depcruise
   --config {TOOLS}/depcruise/config.cjs --validate <src dirs>"]`, `guards.graph: "cd
   {WT}/<frontend dir> && {TOOLS}/depcruise/node_modules/.bin/depcruise --config
   {TOOLS}/depcruise/config.cjs --output-type json {PATHS}"`.

Python with import-linter but no install: `uv run --with import-linter lint-imports --config
<file>`. Elixir: `mix xref graph --format plain` for the graph; Boundary only when the repo
already depends on it.

## Portability

Write for `platform.os` and `platform.shell`, and keep to what that platform has.

| Need | Linux | macOS | Windows |
| --- | --- | --- | --- |
| Shell | bash | bash 3.2 or zsh: no `mapfile`, no `${x,,}`, no `readarray` | PowerShell 7 (`.ps1`), or bash if the user runs Git Bash / WSL (ask) |
| Resolve a path | `readlink -f` | `cd -P dir && pwd` (no `readlink -f` before macOS 12.3) | `Resolve-Path` |
| In-place edit | `sed -i` | `sed -i ''` | PowerShell `-replace` + `Set-Content` |
| Free memory | `/proc/meminfo` `MemAvailable` | `vm_stat` + `sysctl hw.memsize` | `Get-CimInstance Win32_OperatingSystem` |
| Port in use | `ss -ltnH` | `lsof -nP -iTCP:<port> -sTCP:LISTEN` | `Get-NetTCPConnection -State Listen` |
| Memory cap | `$H0/scripts/cap.sh` (systemd scope, hard) | `$H0/scripts/cap.sh` (soft cap: process group, polled) | none: run uncapped, say so |
| Background process group | `setsid` | `nohup` + `$!`, kill the recorded pids | `Start-Process`, record ids |

Rules:

- Prefer the project's own task runner (justfile, Makefile, package scripts, compose) over
  re-implementing what it does.
- Detect tools at the top (`command -v`) and exit 2 with a clear message when one is missing.
- No `sudo`, no global installs, no edits outside the worktree and `_h0_context`.
- Header comment: usage, env, exit codes, the platform it was generated for, and the profile
  date it was generated from.
