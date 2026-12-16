# Impact of a problem the change didn't cause

For a review row or feedback thread whose `whose` is **side promise** or **not promised** (the base
has it too). Goal: the user and the author can decide whether it is worth its own issue, and how
urgent, without opening the code. Every field comes from the code path or a run, never guessed
upward; one you couldn't settle says `unknown` and what would settle it.

- **reach**: who can trigger it, from the entry point: `user`, `admin`, `internal` (jobs,
  management commands, another service) or `none`.
- **often**: `often`, `sometimes` or `rare`, with the condition ("every template over 100 files",
  "two tabs saving the same row").
- **effect**: what the person sees or loses when it happens, in plain words.
- **damage**: the severity (`$H0/skills/h0-disbelieve/references/severity.md`).
- **undo**: `easy`, `hard` or `impossible`: can the effect be reverted once it has happened
  (a retry, a support fix, lost data).
- **fix**: `small`, `medium` or `big`, by what any fix has to touch, never lines (no fix is
  designed here, and a line count suggests one): small, one place and nothing else changes;
  medium, a few places in one area, or tests for a path that has none; big, several areas, a
  data migration, a new mechanism, or a product decision first.
- **review**: `small`, `medium` or `big`, what reviewing that fix will need: small, reading the
  diff; medium, running it and trying a case or two by hand; big, production-size data,
  permissions, concurrency, several roles or a migration on real data.
- **production**: `python3 -I "$H0/scripts/h0-errors.py" --ctx "$CTX" search <repo path>
  [--function <name>]` on the file (and function) where it breaks (read-only). Keep only issues
  whose title and place match this mechanism (a busy file has unrelated errors): short id,
  events and users in 90 days, last seen, link. Else `none found in 90 days`, or `not checked:
  <why>` (no `errors:` block in the profile, no token, the tracker didn't answer).

In a report row: `reach · often · damage · undo · fix · review · production` on one line, the
effect in the row's own "what goes wrong". In a comment: one plain sentence, who can hit it, how
often, and what production shows ("any editor can hit it with two tabs open; Sentry has 31 events
from 12 users in 90 days").
