# h0-hub: send a feedback round's replies (`replies <task>`)

Part of `h0-hub/SKILL.md`, kept here so the skill survives a context compaction. `$Q`, `$TASK`, `$H0`,
`$CTX` mean what the skill says. The day page's button for a round whose replies are ready gives
this command.

Goal: the user goes from "drafts ready" to "pushed and answered" in one conversation, deciding each
step, and nothing reaches GitHub without their word in this conversation (that word is the
"current message asks for it" the preamble needs). The round's bundle (`TASK_DIR/post/`, written by
h0-feedback) is the one way out: `h0-post.py send` pushes and posts it; never `git push`, `gh api`
or `gh pr comment` by hand.

1. **Read** the task's `replies.md` and `python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" show <task>`
   (its problems and warnings), and check the PR live (`gh pr view`: head, state, review decision).
   A head that moved since the round started, or a PR merged or closed: say so first; send refuses
   a moved head.
2. **Before you post**, item by item in its order, each as one short line with its recommendation
   (keep or drop a file, mention or not, the stale PR body, an outdated earlier comment), the
   user's `ok` taking all recommendations at once. A drop changes the worktree, so do it only now.
3. **Replies**, one thread at a time in the reviewer's order: the draft as it will be posted, the
   user answers `ok`, their edit, or `skip`. Write their wording into `post/post.json` (an edit
   into the reply's `body`, a skip moves it to `skips` with why), then `h0-post.py check <task>`
   until it exits 0. The summary (the review's body) the same way.
4. **Send** on one word for all of them, with the choice: **draft** (push, then a pending review
   the user submits on GitHub) or **ready** (push, the review posted as a comment):
   `python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" send <task> --mode draft|ready`. Say what it
   printed, with links; a failure: what failed and what it means. A second send resumes after the
   last done step, so retry only on the user's word.
5. **After:** offer to ask the reviewer to look again (`gh pr edit <pr> --add-reviewer <login>`),
   on the user's word.

A project without a bundle (not on GitHub): `replies.md`'s `## Before you post` holds the bring-in
commands and the drafts; show them, the user runs and posts them.
