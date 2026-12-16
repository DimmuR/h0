# h0-feedback: 5. Replies

Part of `h0-feedback/SKILL.md` ("5. Replies"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

Before the replies and before handing back (again after any hand edit, by anyone): run
`python3 -I "$H0/scripts/diff_guard.py" <worktree> <base> --reviewed <the branch head when
the last self-check round ended, its own fix commits included; no self-check (the round
committed nothing): `HEAD_SHA`> --profile $PROFILE`. An
`unreviewed` flag (commits made after that, by hand) means a review round on them first;
other flags are fixed or answered in `replies.md`'s `## Before you post`.

- **Unrequested files**: list every file in `HEAD_SHA..HEAD` (and in the PR itself) that is
  not code a thread or the ticket asked for (docs, agent or tooling files, translations,
  test plans, generated files) as a "drop or mention" decision in `## Before you post`, with the
  recommendation. Also `git diff --shortstat` per kind (prod / tests / docs / tooling),
  base..HEAD against the PR head: flag growth over 10% or tests above prod.
- `TASK_DIR/replies.md`: one draft per thread, ready to paste, per `$H0/skills/h0-build/references/writing.md`, in h0-disbelieve's comment style
  (`$H0/skills/h0-disbelieve/references/outputs.md`)
  (plain prose, no labels): FIX → the root cause found (when it is not the symptom the reviewer named), what
  changed, where, the commit SHA, the test that covers it; ARGUE → the counterargument with the evidence (command and result); ASK → the
  question; DEFER → why, with the evidence from `whose` (develop does the same, the repro;
  not part of the issue; the PR body line narrowed) and the ticket or that it is worth its own issue; ACCEPT → agreed, in one or two sentences: the trigger,
  what the user sees, why a fix costs more than it saves, and that the thread can be resolved.
  Resolved threads that still hold: none.
- **Bots get no reply.** A bot's thread or comment (any `[bot]` login, or a bot the
  project's `workflow.yaml` trusts) goes in `skips` with why "a bot: answered by <sha>" or
  "a bot: not changing, <the evidence in one line>"; the fix commit, named for what it fixes,
  is the answer. A reply to a person is in the user's own voice
  (`$CTX/project/review-voice.md` when present): plain, friendly, no ceremony.
- **The bundle**, for a GitHub project (`tracker.kind: github`): `TASK_DIR/post/post.json`
  is what h0-desk shows and the user's one go posts (`$H0/scripts/h0_post_fb.py` docstring):
  `{"schema": 1, "kind": "feedback", "summary", "replies": [{"thread",
  "body"}], "skips": [{"thread", "why"}], "pr_body": false}`. Every `thread-n` of
  `feedback.md` is in `replies` (a GitHub thread from `snapshot/threads.md`) or in `skips`
  (a bot, answered in the summary, a duplicate, nothing to say; with why). The round's commits
  are pushed as they are; a reply names the sha of the commit that fixed its thread.
  `summary` is the review's body for the people: what this round changed, one line per
  commit, "details inline" when there are thread replies; nothing addressed to a bot. A stale
  PR body: write the new one to `post/pr.md` and set `"pr_body": true`. Then run
  `python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" prepare <task>`; it attaches each reply's
  GitHub thread and keeps your drafts for the edits log. Problems it prints go in `## Before
  you post`. The round is then "ready to send" with two actions (h0-desk's buttons, or `h0-post.py send <id>
  --mode draft|ready`): push and a pending review the user submits on GitHub, or push and post. Never push or post yourself.
- With a bundle, `## Before you post` has no bring-in commands (the go pushes). Without one,
  it holds how to bring it in (not run): the fix commits as they are on top of the PR head,
  `git push <pr_remote> <run branch>:<pr branch>`.
  Stacked children (`gh pr list --base <pr head branch>`): the restack command per child,
  not run.

Final message: `h0-task.py show <id>`, the stages run with their outcomes, and the path of
`replies.md` (or the blocking question).
