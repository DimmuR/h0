# h0-hub: 9. Today

Part of `h0-hub/SKILL.md` ("9. Today"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

"today": what the user has to deal with today. Inside a project (or one of its worktrees) it covers
that project only: its tasks and notes and the PRs of its repo; from anywhere else, or "today all"
(`--all`), every project.

1. `python3 -I "$H0/scripts/h0-today.py" --json` (add `--all` for "today all") (it first brings task states up to date with GitHub; it remembers when the user last
   looked at each of their PRs, so "new comments" means new since then). It reads each
   project's profile `tracker`, so a project without GitHub only shows its h0 state, and the
   optional `$H0/_h0_context/machine/today.yaml` (`$H0/templates/today.yaml` shows the keys): roots,
   exclude, extra repos, undated notes as a count or a list, and the user's own
   `priorities`.
2. Tell it in the user's language, most urgent first, one line each with the next step: others
   waiting on the user (review requests, oldest first, whether h0 already reviewed it under
   `<ctx>/reviews/`, and when `round` is above 1 that it is a re-review); the user's PRs by `state` (changes, approved and draft are the
   user's turn, as is any with CI failed or a conflict; in review waits for the reviewer; `round`
   above 1 is a later round; changes → "add pr<N> feedback"); notes due today or overdue; questions blocking a task;
   work waiting for the user to read; approvals; what the queue did since yesterday. The user's
   `priorities` decide the order and what to stress when they say so. Then one
   recommendation for where to start. "could not check" lines are one line at the end.
3. Nothing is posted or started from here; only task states catch up with GitHub.
4. "today page", "today refresh": `h0-today.py --page` (+ `--all`) merges the day into its file
   (`<ctx>/today/<date>.json`; `~/.local/share/h0/today/` with `--all`) and prints the page's
   path (`index.html` there): give that absolute path in a code block and nothing else, no
   telling of the day; `--open` only when the user asks to open it. Re-running it the same day keeps what was resolved since as completed
   (confirmed, with the time and why) instead of dropping it; a new day starts empty; past days
   are in the page's sidebar. The open page re-reads the day every 30 s. Once today's file
   exists, every change to h0 state (a task saved, a mailbox write, a cleanup) refreshes the h0
   rows by itself (`h0_today_hook`, detached, no GitHub); GitHub rows change only on a full run. Ticks live in that
   browser only; h0 never sees them. Three blocks come first and a row never moves between them:
   **Today's plan** (the user's notes for today and the overdue ones), **Reviews** and **My work**;
   then per project approvals, reminders, leads, security, a due retro (`/h0-retro`), cleanup and
   assigned issues. A row's word is where the item stands, the small line under it the round ("2nd")
   or what h0 asks; rows waiting for the user come first in their block, the pill "Your turn" shows
   only those across the page, and one that came back to the user today says since when.
   - Reviews, one row per PR: "to review" (with `/h0-review <N>`), "reviewing" (h0's review runs,
     with the part), "ready" (h0's report is there, with the verdict and a link: read it, post),
     "done" once the request left and GitHub shows the user's review posted (the dot is the
     verdict; a request that left without one is dropped). Asked again, the same row is "to review"
     again with the round and what was pushed since; h0's report from the round before no longer
     counts as ready.
   - My work, one row per item for its whole life: an h0 task is "planned" (nothing run yet) or "in
     progress" (question, failed, make PR, your OK, running under the word); once it has a PR of
     the user's it is a line of that PR's row (its own `pr`, never a shared issue). The PR reads
     where it stands on GitHub: "draft", "in review" (waits for the reviewer), "changes" (a
     person's review that is not an approval; bots and the user's own replies don't count),
     "approved", then "merged" or "closed". Changes are the user's turn until they ask
     for the review again; while h0 or the user answers them the row reads "in progress". Red CI or
     a conflict make any state the user's turn.
   A run without GitHub (`h0_today_hook`, capped runs, the end of a review) redraws everything from
   what the last full run read there. A task h0 is moving shows how far it moved today ("moved
   today: refine → building"); its box is the user's "done with it for today" and a further stage
   doesn't untick it. A row's status changes are dated history lines under it (collapsed until
   opened); a tick means "did what it asks now" and re-opens only when it asks something new. Say the path, nothing else.
5. "week", "what did I do this week?": `h0-today.py --week [YYYY-MM-DD]` (+ `--all`; "week refresh":
   `--page`, its absolute path in a code block and nothing else, `--open` only when asked) prints the log of that week (this one by default), rebuilt from GitHub, nothing recorded
   day by day: a short summary (PRs reviewed and how, own PRs opened, asked, reviewed, merged, notes
   done), then one line per PR with each handover and its weekday ("asked for changes Tue, approved
   Thu · now merged"). Tell the summary and the lines that matter for the question (who asked "did you
   review X?" wants that line). Every full "today page" run also refreshes this week's page
   (`week-<monday>.html`), listed under "Week logs" in the day page's sidebar.
