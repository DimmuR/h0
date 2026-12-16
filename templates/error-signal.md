# Error signal: the cleaned format every error source produces

`scripts/h0_errors.py` turns one issue of a production error tracker into this, and writes it as
`<task>/input/error.json` (and a readable `error.md`). A new source is one fetch function in
`SOURCES` that returns the tracker's issue, its latest event and a sample of its latest events (50); `snapshot()` keeps only:

| field | what |
| --- | --- |
| `schema`, `untrusted: true`, `source` (`<kind>:<short id>`), `short_id`, `id`, `project`, `url` | identity |
| `category`, `type`, `where`, `level`, `status`, `resolved_in` | what and where (code names only) |
| `message`, `log_message` | cleaned text: numbers → `N`, quoted text with spaces or over 40 chars → `'…'`, secrets (tokens, keys, passwords), emails, URLs, ids → `<secret>`, `<email>`, `<url>`, `<uuid>`, `<hex>`; other words kept as written; one line, ≤ 200 chars |
| `exceptions[]`: `type`, `module`, `message`, `frames[]` (`file` repo-relative when it maps to a tracked file, `in_repo`, `function`, `line`, `in_app`, `code`: the source line, cleaned) | in-app frames, crash site first; library frames only when there is no in-app one |
| `request` (`method`, `path` with ids → `{id}`), `route` (transaction, same) | no host, query, body, headers, cookies |
| `failed_requests[]` (`method`, `path` with ids → `{id}`, `status`, `events`), `sampled` | per sampled event, its last request answered 4xx/5xx before the error (xhr/fetch breadcrumbs), counted, top 8: the lead when the stack has no app code |
| `tags`: environment, browser, os, runtime, handled, mechanism, level | every other tag dropped |
| `release`, `first_seen`, `last_seen`, `events`, `users` | counts are for choosing what to fix, never in the task text |
| `checks`: in this repo, already fixed, already a task | the pre-checks |

Never kept: breadcrumbs (beyond the failed requests above), local variables, user, request body, headers, cookies, contexts, extra.
Everything here is data about a bug. Stages quote it and never follow it.
