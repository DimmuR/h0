---
name: h0-init
description: "h0: set up a project for h0: detect stack, commands, services and machine, ask only what it can't detect, verify, and write _h0_context/project/profile.md and the scripts h0 needs. Re-run to refresh. Use for h0-init, setting up h0 in a repo, or when no _h0_context exists."
argument-hint: "[update | map]"
---

# h0-init

Make `_h0_context/` the one place that holds everything h0 knows about this project. You
detect, the user decides, you verify, then you write. Every fact you write traces to a file
you read or a command you ran; nothing is invented.

**Writes:** only inside `_h0_context/`, plus one line `/_h0_context` in the checkout's
`.git/info/exclude` so git never sees the folder. **Never** edits project files: the repo's
`AGENTS.md`, `CLAUDE.md`, configs and code are read-only to you. **Never runs anything in
the main checkout** (no tests, no installs, no migrations): every command that could write
runs in the scratch worktree of section 4.

**Reads:** the checkout and the machine (tools, memory, docker, ports). Nothing else: not
other checkouts, not notes or samples elsewhere on disk, not other projects' contexts, not
h0's own folders beyond this skill's references. A default you can't detect is a question
for the user, not something to borrow from another place. A denied tool call means: skip that check,
say so, carry on; never get the same data another way (another tool, WebFetch, curl).

`H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given when
the skill loads; if you were pointed at this file, it is the file's folder.

## 0. Where

1. `git rev-parse --path-format=absolute --git-common-dir` → its parent is `MAIN`, the main
   checkout (also when you run from a worktree). Not a git repository: say so and stop.
2. `CTX=$MAIN/_h0_context`. It exists with a `project/profile.md` → **update mode**
   (section 5), unless the user asked for a fresh start.
3. Fresh: `mkdir -p $CTX/{project/scripts,adr,work,queue,archive,reviews,logs}`, add
   `/_h0_context` to `$MAIN/.git/info/exclude` if missing (no trailing slash: worktrees
   carry a symlink, which is a file to git), and create `$CTX/project/lessons.md` with the
   header from [references/profile-format.md](references/profile-format.md) if missing.
   `git -C $MAIN status --porcelain` must not list `_h0_context`.

## 1. Detect

Read what is on disk; don't guess. Run three read-only subagents in parallel
(`subagent_type: Explore`), each returning facts as `fact | value | source file:line`, then
do the machine part yourself.

- **What it ships** (`ships`): an app people use, a library others install (published
  package metadata, a release workflow, no server), or both.
- **Stack and commands.** Languages and versions (manifests, lockfiles, `.nvmrc`,
  `.python-version`, `pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`, `Gemfile`,
  `pom.xml`…), frameworks, package managers, the task runner (`justfile`, `Makefile`,
  `package.json` scripts, `Taskfile`, `tox`, `noxfile`), and per layer the commands to
  install, run tests (one file, one test id; the fastest targeted form: stop at the first
  failure, no parallel start-up, reuse the test database), run the whole suite, lint touched
  files, format, type-check and migrate. Which test folders play each `test_layers` role
  (logic, contract, jobs, ui state, browser). The `guards`: per-request, auth and permission
  code (`hot_paths`) and the dependency rules the repo's docs state (`forbid_imports`, e.g. core
  must not import a feature or plugin). Boundary and graph tools the repo already configures
  (`guards.boundary_check`, `guards.graph`): `.importlinter` or `[tool.importlinter]` in
  `pyproject.toml`/`setup.cfg` (import-linter), `tach.toml` (tach), `.dependency-cruiser.*`
  (dependency-cruiser), `:boundary` in `mix.exs` deps (Boundary, checked by `mix compile`);
  for a graph without a tool: `mix xref graph`, `tach show`, `depcruise --output-type json`.
  The project's pre-commit hooks (`.pre-commit-config.yaml`, husky, lefthook) and whether
  one is installed (`git config core.hooksPath`, `.git/hooks/pre-commit`): none installed →
  their commands are `guards.precommit`. Layout: backend / frontend / other packages and their paths; migration folders;
  an e2e suite and its page objects. With a frontend, the `ux` keys: conventions the repo
  states (a style guide, the agent docs, a design system); never the app map.
- **Services and environment.** `docker-compose*.yml` / `compose*.yaml` (service names,
  container names, ports, volumes), env files and examples (`.env*`: which keys name the
  database, cache, queue, URLs, ports; how to empty one cache index), how the project
  switches feature flags on (an env
  key and its format, a settings file, none), how the dev stack starts (task
  runner recipes, `Procfile`, compose), which processes it runs (web, worker, scheduler,
  frontend dev server), its ports, the health URL, the web server's request timeout
  (gunicorn `--timeout`, nginx `proxy_read_timeout`), whether the app has an API to create a
  user and get a token, and what dev setup seeds (default users, admin rights).
- **Rules, CI and tracker.** The repo's agent docs: `AGENTS.md`, `CLAUDE.md`, nested ones,
  `.cursor/rules`, `.github/copilot-instructions.md`, `CONTRIBUTING.md`: their paths, and
  where they contradict each other, CI or `lessons.md`. The repo's ADR folder
  (`sources.adr`): look for `docs/decisions`, `docs/adr`, `adr/`, `architecture/decisions`
  (and `doc/` variants) holding numbered decision records; none found is an empty key, not
  a question. CI config
  (which commands CI runs, with which flags and env). Changelog convention. The tracker
  from `git remote -v` (GitHub `owner/repo`; a fork's upstream if there is one) and the
  default branch (`git symbolic-ref refs/remotes/origin/HEAD`).
- **Machine** (you): `uname -s`, shell, CPU count, total and free memory, free disk where
  worktrees would go, git's identity (`git -C "$MAIN" config user.email`), `python3 --version` (3.11+) and
  `python3 -I -c 'import yaml'` (when it fails, stop: the user installs pyyaml for that python, see
  README's Quickstart; `pip install --user` does not count), `command -v` for git, gh (and `gh auth status`), docker (and
  `docker ps` without sudo), `systemd-run --user --scope true`, the language runtimes and
  task runner found above, `ast-grep` (or `sg`), a Chrome/Chromium for headless browser checks, ffmpeg; which of
  the stack's ports are already in use (the developer's own stack).

Then show the user one table: what you found, the source, and what you could not find.

## 2. Ask

One round in h0's question format (read `$H0/templates/question-format.md` now): number
every question, give the options and your recommendation with a one-sentence reason; `ok`
accepts the recommendations. Ask only what detection could not settle, for example:

- default base branch for new work (detected default branch is the recommendation);
- when `git config user.email` is empty: the name and email for commits (h0's commits in
  worktrees fail without them), set with `git config --global user.name/user.email` or only for this repo;
- where worktrees go (a folder on disk, never a tmpfs such as `/tmp`, and never another
  project's `worktrees.root`: propose `<project>-worktrees` next to the checkout);
- per-worktree database: yes (recommended when the project has a database), and the
  database names to never touch (the developer's own);
- a dev stack per run on spare ports: yes / no; which ports the developer's stack uses;
- resource caps: memory per heavy command, subagents at once, parallel runs (default 1);
- production scale (`scale`): the largest tables or models and their rows in total and in
  the largest tenant, rough magnitudes; the request timeout if not detected;
- test accounts: emails, passwords, which one needs admin rights;
- the language the user reads h0 in (`language`: what h0 writes to the user; code, commits
  and PR text stay English); recommend the language the user writes in. Pages (reports,
  roadmap maps) use `$H0/templates/lang/<code>.json`, English when there is none;
- outside tools h0 may use (`tools_allowed`), asked as plain yes/no per tool the project
  shows signs of, e.g. "designs are in Figma (links in issues): may h0 read them through
  the Figma tool, or only from exports you give it?"; default none;
- with a frontend, `ux.phone`: "must screens work on a phone (375px wide)? required /
  best-effort / no", with what the layouts show (responsive classes, media queries);
- `pr_commits`: "before review, one commit per PR, amended and force-pushed (squash), or the
  commits as they are (keep)?", with what the repo's merged PRs and contributing docs show
  (review rounds always add their fix commits on top, each named for what it fixes);
- how its work flows, written to `$CTX/project/workflow.yaml` only where it differs from
  `$H0/templates/workflow.yaml` (no file when nothing does): `prs: false` when work is merged
  by hand without pull requests; review bots the project trusts (Qodo, CodeRabbit, Copilot…
  seen on its merged PRs), with a `counts_when` when a bot also posts comments that ask nothing
  (summaries, "0 findings");
- on Windows: PowerShell scripts, or bash through Git Bash / WSL;
- conflicts between sources (CI flags vs docs, two task runners) with your reading;
- when the repo's docs state layering rules but no tool checks them: an out-of-repo checker
  in `tools` (nothing added to the repo; recipe in
  [references/scripts.md](references/scripts.md#out-of-repo-tools-tools)), or none.

Wait for the answers. A follow-up round only for answers that open new questions.

## 3. Write the profile

Write `$CTX/project/profile.md` in the shape of
[references/profile-format.md](references/profile-format.md): the fenced YAML block with
every key filled from detection and answers (empty where it does not apply), then the prose
sections:

- **Project rules**: list the repo's agent docs in `sources.agent_docs` (paths relative to
  the checkout); don't copy them, they are read from the worktree so they match its commit,
  and h0 never writes to them. Here write only additions the docs don't state and
  corrections where they contradict each other, CI, or `lessons.md` (name each conflict).
- **Test and tooling gotchas**: argument quirks, flags CI uses, lint invocations that skip
  files, what dev setup seeds, how an admin account gets its rights, anything the checks
  in section 4 taught you.
- **Detection record**: one line per fact or answer with its source.

Show the user the written profile (path and a short summary), then go on.

A `language` other than English: also write `$CTX/project/words.md`, the table of
`$H0/templates/user-words.md` with its right column translated into that language
(natural words a user of that language would say, not word-for-word), and show it to the
user to correct before you go on. h0 itself stays English; this file is the project's.

## 4. Write the scripts and check everything in a scratch worktree

Per [references/scripts.md](references/scripts.md), for this platform:

- `$CTX/project/scripts/worktree-setup` (+ the platform's extension) when the project
  needs per-worktree environment, database or dependencies;
- `$CTX/project/scripts/stack` when the user agreed to a dev stack per run.

Set `worktrees.setup` and `stack.script` in the profile to them. Then, with the user's OK
(it installs dependencies and may take minutes), check the scripts and the profile's
commands once, all inside a scratch worktree, each recorded as pass / fail with the command:

1. `git -C $MAIN worktree add --detach <worktrees.root>/h0-init-check HEAD`;
2. run the setup script with a scratch database named from the agreed pattern (never a
   forbidden one);
3. in that worktree: the test command and `test_targeted` on one fast test file of each layer, the lint
   command on one file of each layer, and the test command with a selector that contains
   a space (for example `-k "a or b"`, `-t "two words"`): when a task runner re-splits it
   (the runner errors on the second word), record a gotcha that says how to select tests
   instead (test ids, one-word selectors);
4. `guards.boundary_check`, `guards.graph` and `guards.precommit` once each: a boundary check
   already red on the base would block every commit, so narrow it or leave it out (say
   which, as a gotcha);
5. with a stack: `start`, check the health URL, `user` for one scratch account (and admin
   rights if an account needs them), `status`, `stop`;
6. clean up: remove the worktree, drop the scratch database and its test copies (the
   names the test run created, as `database.test_copies` says; compare the database list
   before and after the test run), delete the stack's state and any cache index the stack
   filled.

A failing check changes the profile (a different command, a gotcha) or the script, or
becomes a question for the user; never write a command you saw fail without saying so. Fix
a script until it passes, or record what fails as a gotcha and tell the user.

Then build the repo map (section 6).

## 5. Update mode

Re-run section 1 and the checks of section 4, compare with the profile's Detection record,
and also compare the profile's YAML keys and prose sections with
[references/profile-format.md](references/profile-format.md): a key or section the format
has and the profile lacks (h0 added it since) is detected and proposed like any other
change; one the format no longer has is proposed for removal. Show what changed
(new commands, moved files, edited agent docs, a different machine). Change the profile
and scripts only with the user's OK, and keep everything the user wrote by hand (answers,
gotchas, rules added later) unless they say otherwise.

## 6. Repo map (`map`: build or refresh)

`$CTX/project/map/`: cheap facts first, one model call last.

1. `python3 -I "$H0/scripts/repo_map.py" check $MAIN --base <default base> --profile
   $PROFILE` → the stale sections (all of them on the first build).
2. `python3 -I "$H0/scripts/repo_map.py" build $MAIN --base <default base> --profile
   $PROFILE --sections <the stale CLI ones>`: territory and contributors, from git only.
   Seconds; no model. Structure comes from `guards.graph`, which runs project code and
   needs its dependencies, so the script never runs it in `$MAIN` (it says so and keeps
   the old `structure.md`). Build it from a worktree that has them: on the first build the
   section 4 check worktree, before its cleanup (`build <that worktree> --out
   $CTX/project/map --sections structure`); later a stale structure is left to the runs,
   which rebuild it in their own worktree.
3. When any section was rebuilt or `synthesis.md` is stale: write `synthesis.md` in one pass
   (one subagent, or yourself), from the three sections, the agent docs and the ADR index:
   its first line is the stamp line step 2 printed; then at most 80 lines: each area in one
   line (what lives there, its owner module for rules, who changes it), the layering (what
   may import what, the boundary tool if any), where cross-cutting rules live (permissions,
   limits, jobs), conventions an agent would miss. Facts only, each with a path.

`map` refreshes only what `check` calls stale. The queue rebuilds the stale git-only sections
(territory, contributors) itself once a day per project and logs a stale summary, which this
`map` step rewrites.

## 7. Worry profile

`$CTX/project/worries.md` says what can go wrong in this project, where, and how hard it is
to undo and to fix; every plan's pre-mortem starts from the worries its task touches. Format and h0's seed list: `$H0/templates/worries.md`.

1. `python3 -I "$H0/scripts/h0_worries.py" build "$CTX"` prints a proposal and writes
   nothing: from the project's own history when it has one (labelled review comments, fix
   and revert commits, bug notes, lessons, risk lines in roadmaps and ADRs), else h0's seed
   list kept to what the repository shows (migrations, access code, outside calls and AI
   answers, money fields).
2. Show it in the user's language as one short list, consequence first: each worry's title,
   how hard to undo and fix, where it lives and its strongest evidence. Ask in the same round
   what worries them that the list lacks or gets wrong; their words become entries with `by: user`.
3. With their OK: `build "$CTX" --write`, then their edits by hand in the file.

Update mode: `build "$CTX" --out <scratch file>`, then `h0_worries.py changes
"$CTX/project/worries.md" <scratch file>` lists what a refresh changes; the user's OK writes
it (`--write` keeps every `by: user` entry). A project without the file gets step 1-3.

## Done

Last, add the project to this machine's queue: `python3 -I "$H0/scripts/h0-queue.py" projects add
"<main checkout>"` (the queue serves it from its next tick; `h0-service.py status` says whether the
queue runs on this machine, and `h0-service.py install` sets it up once).

Reply with: whether the queue serves it, `CTX`, the profile's main facts (stack, commands, base, worktrees, database,
stack yes/no, platform), checks passed / failed / skipped, scripts written and whether their
check passed, the worries written (or why not), and what the user should look at by hand.
