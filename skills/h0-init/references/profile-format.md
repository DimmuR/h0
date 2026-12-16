# Profile format

The shape h0-init writes to `_h0_context/project/profile.md`. Every h0 skill reads that
file first. It holds everything that belongs to this project and this machine; skills hold only
process. Placeholders in values: `<MAIN>` = the main checkout, `<CTX>` = `_h0_context`,
`<H0>` = the h0 install, `<WT>` = a worktree, `<RUN>` = an unattended run's folder,
`<RUN_ID>`, `<NAME>`, `<ID>`, `<SLUG>`, `<TS>` as named in the key.

**Everything h0 uses is in `<CTX>` (`_h0_context`).** It is the only source of truth: the
profile, lessons, review rules, ADRs, work folders, their sources and every run. Paths here
point into `<CTX>`, or into the code checkout (`<MAIN>`, its worktrees) for tools such as
the e2e install. Nothing else is read.

```yaml
project: <name>
language: en                        # what h0 shows the user (questions, summaries, findings, handover,
                                    # reports): en, pl, ...; everything in the repo stays English
ships: [app]                        # what users get: app (a service or site people use), library
                                    # (a package others install), or both; seeds worries.md
platform:                           # the machine this profile was made on (h0-init detects it)
  os: linux                         # linux | macos | windows
  shell: bash                       # shell the generated scripts are written for
  docker: true                      # docker CLI usable without sudo
  systemd_user: true                # `systemd-run --user` works: hard memory caps (else cap.sh's soft cap)
tracker:
  kind: github                      # github | none
  repo: <owner>/<repo>              # gh api repos/<repo>/... for issues, PRs, comments
default_base: origin/main           # branch new work starts from

feature_flags:                      # how this project switches a feature flag on; empty = no flags
  env: ""                           # env key set in a worktree's env file
  format: ""                        # its value, e.g. "comma-separated flag names"

worktrees:
  root: ""                          # a folder on disk for worktrees, never a tmpfs like /tmp
  env_file: .env                    # copied from <MAIN> into each worktree, then overridden
  env_overrides: {}                 # KEY: value set in every worktree env (<DB>, <RUN_ID> allowed)
  setup: ""                         # command run in a new worktree: <cmd> <WT> <DB> <RUN_ID>
                                    # (env, database, dependencies, migrations)
  teardown_hint: ""                 # printed (never run) cleanup for a worktree's resources

cache:                              # optional: per-worktree cache/queue index (e.g. Redis db)
  flush: ""                         # command emptying one index, with {index}; cleanup runs it

database:
  create: ""                        # command: <cmd> <DB>
  drop: ""                          # command dropping <DB>; h0-cleanup runs it for the database
                                     # and its test copies
  name_pattern: "<project>_<SLUG>_<TS>"
  test_copies: ["test_<DB>", "test_<DB>_gw<N>"]   # names the test runner gives a run
                                    # database's copies; h0-cleanup drops them with it.
                                    # <DB minus "x"> = <DB> without its leading x; <N> = 0..31
  max_length: 63
  forbidden: []                     # databases never to use (the developer's own)

commands:
  install: ""
  migrate: ""
  test_backend: ""                  # takes test paths / node ids
  test_frontend: ""
  test_targeted: ""                 # a few test files or lines, fastest way: stop at the first
                                    # failure, no parallel start-up, reuse the test database
                                    # (mutant loops, red/green checks); empty = test_backend
  guard_env: []                     # KEY=VALUE per parallel guard run (guard_runs.py --env), {db}
                                    # and {slot} filled in: whatever gives each run its own test
                                    # database (e.g. DATABASE_URL=.../{db}_gw9{slot})
  full_check: ""                    # the whole suite plus format/compile checks, run when done
  lint_backend: ""                  # takes repo-root file paths, at each {files} or appended; guard an empty list
  lint_frontend: ""

facts_runs: []                      # review_prep.py facts-plan: the change's test files -> runs, first match wins:
                                    # {match: [<fnmatch globs, repo paths>], name, cmd: "<runner> {files}",
                                    #  rel: <dir the paths are relative to>, parse: pytest|vitest|jest|cargo|go|exunit|rc}
                                    # h0-init writes one entry per test runner (and one for tests that need special flags)

related_runs: []                    # related_checks.py, self-check's last round: tests of other code the change can break
                                    # {match: [<globs of changed source files>], name, cmd: "<runner> {files}", parse, rel,
                                    #  select: files (the runner finds their tests: `vitest related`, `jest --findRelatedTests`;
                                    #  paths: abs for absolute paths) | importers (Python: test files under `tests` that import
                                    #  a changed module, a deleted or renamed one by its old name too, module names from
                                    #  `roots`; over max_files, default 150, is skipped)}

test_layers:                        # which test layer plays each role of h0-build's
                                    # references/tests.md; one short line each, "" = none
  logic: ""                         # rules, access checks, state changes
  contract: ""                      # what a request or page answers (status, shape, auth)
  jobs: ""                          # background job lifecycle
  ui_state: ""                      # one test per state the user sees
  browser: ""                       # end-to-end tests in a real browser

stack:                              # optional: a dev stack a run can start beside the user's
  script: ""                        # <CTX>/project/scripts/<name>.sh, interface below
  user_ports: [3000, 8000]          # the developer's own stack: never touched
  spare_from: [3100, 8100]

accounts: []                        # [{email, password, name, role}] created in this order
                                    # on a fresh run database; the gotchas say how an admin
                                    # account gets its rights

review:
  hunter_min_lines: 400             # non-test lines changed from which h0-review adds a second blind disbelieve on one slice

resources:
  heavy_mem: 8G                     # cap.sh H0_CAP_MEM for every test/install/migrate run
  heavy_timeout: 1200               # cap.sh H0_CAP_TIMEOUT
  max_subagents: 2                  # running at once, in total
  stack_min_free_gb: 16             # free memory (GB) a stack needs to start: its measured peak plus watchdog_min_gb,
                                    # so tests aren't killed while it runs; below it ensure waits (--slot-wait)
  stack_mem: 12G                    # the stack's memory cap (H0_STACK_MEM), above its measured peak
  browser_min_free_gb: 6
  watchdog_pattern: "pytest|vitest|jest"   # test runners the watchdog may kill under memory (this project's: cargo test, go test, mix test, …)
                                    # pressure, and only inside worktrees.root
  watchdog_min_gb:                  # free memory (GB) below which the watchdog kills those runners; empty =
                                    # a quarter of the machine's memory, at most 10 (set it only when asked)

guards:                             # optional; read by scripts/diff_guard.py
  forbid_imports: []                # [{from: "<path glob>", except: "<glob>", to: "<module regex>",
                                    #   why: "..."}]: shared code that must not import a feature
  hot_paths: []                     # path globs of per-request / permission / auth code: a change
                                    # there needs a measured query count and timing
  test_budget: 1.5                  # added test lines per code line before the audit is asked for
  comment_baseline: null            # comment lines per added code line in this repo's own style;
                                    # default: measured from recent commits by other authors
  boundary_check: []                # commands run from <WT> that exit non-zero when a layering or
                                    # import rule breaks (import-linter, tach, dependency-cruiser
                                    # --validate, `mix compile` with Boundary); {TOOLS} and {WT} are
                                    # filled in. Run at plan time on the planned files, mid-phase
                                    # and by the commit hook
  graph: ""                         # one command printing the import graph of the paths given as
                                    # {PATHS} (JSON or text); the planner and the repo map read it
  precommit: []                     # the project's own pre-commit checks when no installed hook
                                    # runs them (e.g. `pre-commit run`, `just f fix`); empty = none

tools: <CTX>/tools                  # out-of-repo tools h0 installs for this project (a separate
                                    # node_modules or venv): nothing is added to the repo

map:                                # the cached repo map in <CTX>/project/map/ (h0-init builds it)
  window_months: 12                 # history window for territory and contributors
  exclude: []                       # path regexes left out (lockfiles, generated, locales)
  max_age_days: 14                  # a section older than this is rebuilt before use

scale:                              # production sizes: research, plans and reviews size bulk
                                    # work by these, never by the dev database
  tables: {}                        # table or model: rows, e.g. "templates: 200k total, 40k
                                    # in the largest workspace"; rough magnitudes are enough
  request_timeout: 30               # seconds a web request runs before the server kills it
  seed_max: 100000                  # most rows a review seeds into one table; beyond it,
                                    # measure smaller sizes and extrapolate

paths:
  frontend: []                      # globs: a diff touching these gets a UI review pass
  migrations: []                    # globs of ordered migration files
  e2e: ""                           # e2e test folder with page objects, if any

ux:                                 # read only for tasks that touch the UI (a paths.frontend path or
                                    # a criterion about a screen); backend-only tasks never see it
  baseline: default                 # default = <H0>/templates/ux-baseline.md; or a <CTX> path to the
                                    # project's own baseline, which replaces it
  conventions: []                   # the project's own UX rules, one line each, from its style guide
                                    # and maintainers' review comments ("money right-aligned, 2
                                    # decimals"); they win over the baseline
  phone: no                         # required | best-effort | no: must screens work at 375px
                                    # wide; h0-init asks; no = no phone checks or screenshots
                                    # design sources stay in sources.design (project-wide) and in
                                    # feature.md Overrides `design:` (per feature)

browser:
  node_path: ""                     # NODE_PATH with a Playwright install (main checkout's)
  executable: ""                    # system Chrome/Chromium
  hide_selectors: []                # dev overlays to hide in recordings
  # login: {path: /login, email: "input[type=email]", password: "input[type=password]"}
  #                                 # only when the sign-in page differs (h0-video signs in off camera)

sources:
  agent_docs: []                    # the repo's agent docs, paths relative to the checkout
                                    # (AGENTS.md, CLAUDE.md, nested ones): read from the
                                    # worktree being worked on, never edited by h0
  rule_files: []                    # <CTX> files every build and review reads (besides lessons)
  design: []                        # design sources in <CTX> (or Figma links)
  adr: ""                           # the repo's own ADR folder, relative to the checkout
                                    # (e.g. docs/decisions); read from the reviewed worktree,
                                    # never edited by h0; h0's own ADRs stay in <CTX>/adr/

tools_allowed: []                   # outside tools h0 may call for this project (e.g. figma:
                                    # read designs through the Figma tool); not listed = not
                                    # used, its data comes as files (exports, screenshots)

pr_remote: origin                   # remote of <MAIN> PRs are pushed to; "none" = this
                                    # checkout makes no PRs (a test fork)
pr_commits: keep                    # before review: keep the commits | squash: one commit per
                                    # PR, amended and force-pushed; h0-init asks. Review
                                    # rounds always add named fix commits on top
changelog: ""                       # how the project wants changelog entries
pr_style_reference: ""              # a PR body in <CTX> to match, if any
post:                               # the bundle the handover prepares and h0-desk sends
  issue: true                       # open an issue first; the PR closes it
  assignee: "@me"                   # who issue and PR are assigned to ("" = nobody)
  after_comments: []                # comments added to a new PR, e.g. ["/agentic_review"]
  labels: ""                        # hint for picking labels, e.g. "database 🗄️ for backend data"
  base: ""                          # PR base branch; empty = default_base without its remote
  changelog:                        # optional: a PR must add an entry; send fills in the issue number
    files: ""                       # glob of a new entry, e.g. "changelog/entries/unreleased/*/*.json"
    issue_key: issue_number         # the entry's issue field (JSON)
    prefix: ""                      # file name prefix once the number is known, e.g. "{issue}_"
```

## Generated scripts

Interfaces and portability rules: [scripts.md](scripts.md). `stack.script` (when set) is
called as:

| Call | Does | Prints / exits |
| --- | --- | --- |
| `start <worktree> <name>` | start (or reuse) a capped stack from the worktree on spare ports | `FE=`, `BE=`, `SHA=`; exit 3 not enough memory, 4 failed |
| `stop <name>` | stop it, undo its env changes | |
| `status <name>` | running or not, recorded env | |
| `mem` | free memory check before a browser run | exit 3 when too little |
| `user <name> <email> <password> [display name]` | sign up (ok if it exists) | an API token |

## Project rules

The repo's agent docs (`sources.agent_docs`) are the base rules. Read them from the worktree
being worked on, so they match that commit; h0 never edits them. This section holds only
what h0 adds on top: rules the docs don't state, and corrections where they are stale. On a
conflict this section and `lessons.md` win, and the conflict is named here.

## Test and tooling gotchas

Things that make commands fail or lie (argument splitting, flags migration tests need, lint
invocations that silently skip files).

## Detection record

What h0-init detected, from which file, and what the user answered: one line each. A re-run
of h0-init compares against it.

## UX: baseline, conventions, app map

For tasks that touch the UI only. The rules that judge a screen, strongest first: the
`ux.conventions` lines, the review rules and lessons; the feature's designs, validated
(a design that is inconsistent with the app, contradicts itself or is plainly bad UX is a
question, never copied silently and never silently changed); the closest existing screen;
the baseline (`ux.baseline`, h0's `templates/ux-baseline.md` by default). h0-init writes
`ux.conventions` only from what the repo states (a style guide, the agent docs) and asks
for `phone` when the frontend shows no answer (no responsive classes or media queries:
ask). The app map (`<CTX>/project/app-map.yaml`, through `h0-appmap.py`; format and build steps in
`<H0>/templates/app-map.md`) is not built at init: the first UI task builds it. The behaviour
spec (`<CTX>/project/behaviour/`) starts empty and grows as tasks merge.

## Glossary

The project's domain terms live in `<CTX>/project/glossary.md` (a feature's own in
`<CTX>/work/<work>/glossary.md`; format and build steps in `<H0>/templates/glossary.md`).
Not built at init: the first refine or plan that uses a domain term builds it, for the
terms it uses. The UI language it records comes from the conventions here.

## Review rules

`<CTX>/project/review-rules/README.md` routes h0-project-review to this project's topic
references. Without it, h0-project-review reviews on its principles alone. h0-project-review
also holds the code against the ADRs in `<CTX>/adr/` and in `sources.adr`.
