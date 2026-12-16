# h0-inspect: 2. Setup

Part of `h0-inspect/SKILL.md` (stage 2), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `RUN` mean what the skill says.

Goal: each checker works in isolation (its own worktree, database, users), the shared
services it needs are up, and everything created can be removed by `/h0-cleanup` from
`RUN/created.txt` alone.

**The manifest first, always.** Append each line to `RUN/created.txt` the moment the thing
exists, never afterwards: `<kind><TAB><value>`, the kinds of `$H0/scripts/h0-cleanup.sh`'s
header only (`worktree <path>`, `db <name>`, `stack <name>`, `cache <index>`, `dir <path>`,
`undo <command>`). A process (stub, forwarder) is `undo kill <pid>`; a container is
`undo docker rm -f <name>`. No notes, users or data in it: those go in `stacks.md`.

- **Worktrees and databases**, one per checker (validators reuse them later): `git -C <MAIN>
  worktree add --detach <worktrees.root>/insp-<slug>-<n> <commit>`, then
  `"$H0/scripts/no-push.sh" <path>`, then the profile's `worktrees.setup <path> <db> <run id>`
  with a database named by `database.name_pattern`. Run setups one at a time under `$H0/scripts/cap.sh`;
  a setup that fails is retried once, then its area waits for a free worktree.
- **Stacks**, when an area needs the running app (screens, wire, triggers, mail): the
  profile's `stack.script start <worktree> insp-<slug>-<n>` (`H0=$H0` in its environment),
  each after `python3 -I "$H0/scripts/h0-resources.py" slot acquire insp-<slug>-<n> --wait 3600
  --ttl 43200` (machine-wide stack slots). A slot still busy after the wait, or a start that
  exits 3 (not enough memory), means fewer stacks: checkers share one, each in its own users
  and data. One stack
  that someone may stop or restart (the runaway lens kills workers) is that checker's alone.
  The stack runs from its own worktree, which nobody edits (hot reload).
- **Stub AI provider**, when the feature calls one: copy
  `$H0/skills/h0-inspect/templates/stub_ai.py` to `RUN/stub/`, start it on a free port
  (`python3 -I RUN/stub/stub_ai.py <port> RUN/stub/lanes &`, save its PID), `undo kill <pid>`.
  One lane per checker, named after its area. No real provider is called unless the user
  turned the real-model arm on at scope (provider, host and model from them).
- **Mail catcher**, when the feature sends mail: the profile's, else a Mailpit container
  (`docker run -d --name h0-insp-<slug>-mail -p <smtp>:1025 -p <ui>:8025 axllent/mailpit`),
  `undo docker rm -f …`. When the stack sends to a fixed port, bridge it with
  `templates/forward.py <that port> <catcher's smtp port>` (PID → `undo kill`).
- **`stacks.md`**: per stack its frontend and backend URLs, worktree, who uses it and who may
  restart it; the seeded accounts; how a checker makes its own users (the profile's
  gotchas: signup, admin grant) with emails `<area>-<role>@example.test`; the stub's URL and
  how to point the app's provider at a lane; the mail catcher's URL. Then one line: the first
  checker that gets the feature working end to end through the stub appends the exact calls
  under `## Recipe` (short), and every checker reads it before building its own setup.
  Logins, seeding and browser steps come from the project's helper library
  (`$H0/templates/helpers.md`); a helper a checker needs and lacks is added there.

Before the hunt, check each piece once yourself (the stack answers, the stub answers a
request on a test lane, the catcher lists messages); a piece that does not work is fixed or
dropped now, and the areas that needed it say so in their brief section.
