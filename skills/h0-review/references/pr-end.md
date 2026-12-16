# PR mode: the end, and the queue's review stage

Part of `h0-review/SKILL.md` (PR mode). `$H0`, `$CTX`, `OUT` mean what the skill says.

## The end

Once `report.md`, `pr-comments.md` and the media are written: `"$H0/scripts/h0-cleanup.sh"
"$OUT"` (Resources: a finished review removes what it created; a later round sets up its
own). Then print the verdict with its why (the `## Verdict` bullets), the review summary comment, the bucket
counts and the paths of `report.md` and `pr-comments.md`, then
`python3 -I "$H0/scripts/h0_today_hook.py" "$OUT"` (refreshes today's page; does nothing
without one). Interactive: walk the patch and decision-needed rows one at a time (keep,
reword, drop), then update both files, the verdict, the review summary comment and the comments list to what is left,
and add a last line `walked: <YYYY-MM-DD>` to `report.md`. A lesson the user wants goes to `LESSONS` only with their OK.
End with the next step, what the user nearly always does: `post <N> as a pending review`
(the review summary comment and the comments; the `Attach:` files they drag in by hand). It
is posted only when their message asks for it, and only by
`python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" review <N> --mode draft` (`--mode ready` when they
ask to submit it; `--out` for a folder other than the newest under `reviews/pr<N>/`): it posts
`report.md`'s verdict and `pr-comments.md`, and refuses a PR that moved past the reviewed head.

## A report the queue already wrote

Started by hand on a PR whose newest report (`<ctx>/reviews/pr<N>/report.md`, or its newest
`r<K>/report.md`) has no `walked:` line and whose `Head <sha>` is the PR's head now: say so
in one line (when it ran, the verdict) and offer **A** walk it now (recommended: the review
is done, only your pass is missing) or **B** review again. A: the walk above, nothing rerun.
The head moved since: say so and review again, into the next round folder.

## The queue's `review` stage

A `review` task (`review-<N>`, added with `h0-queue.py add --review <N>`) has one stage,
`review`, started by the queue with `task= stage=review run= mode=auto`. Review its `pr` in
PR mode, never asking: `OUT` is `<ctx>/reviews/pr<N>/`, or when that already has a
`report.md`, `<ctx>/reviews/pr<N>/r<K>/` with the next free K from 2. Everything else is PR
mode as written, without the walk; `review_start.py` gets `--agreed-head <agreed_head>` when the
task has one (the user queued a fork's or outsider's PR by hand at that head, after h0 said its
code runs here; a full commit id, run only when the PR's head is exactly it), never `--outside-ok`; its exit 3 is `failed` with its line. `result.json`: `{"outcome": "done", "out":
"<OUT relative to CTX>", "notes": "<verdict line>"}`. Done check (`h0-task.py end`):
`report.md` and `pr-comments.md` in `out`. Nothing here blocks: a row that needs the user is
a decision-needed row for the walk. A review that could not run (no PR, memory): `failed`
with the reason.

Last, after the report and comments are written: `python3 -I "$H0/scripts/h0-runstate.py" end OUT`.
