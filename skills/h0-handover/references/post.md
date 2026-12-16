# The post bundle

Everything the user's one go posts (h0-desk's Send button, or `h0-post.py send <id> --mode draft|ready`), written so they can send it as it is. The go
(`h0-post.py send`) pushes the branch (squashed per the profile's `pr_commits`), opens the
issue, opens the PR (draft or ready, the user picks), assigns, labels and adds the profile's
after-comments (e.g. `/agentic_review`). You write the texts and choices; the script does the
rest. Wording rules: the profile's language for GitHub text (often English even when the user
reads Polish), `$H0/skills/h0-build/references/writing.md`, and `$WORK/feature.md` first: a
feature that says neutral wording (security fixes) keeps issue, PR and commit text neutral.

## Files in `TASK_DIR/post/`

**`post.json`**:

```json
{"schema": 1,
 "pr_branch": "<short slug, e.g. csv-import-one-row-per-key>",
 "commit_message": "<PR title>\n\n<one to three lines: what changes and why>",
 "issue": {"title": "<the problem in the user's words>", "labels": ["<label>"]},
 "pr": {"title": "<type>: <what changes, lowercase after the colon>", "labels": ["<label>"]}}
```

- `pr_branch`: the task id without an `h0/` prefix, issue number or date, at most ~50
  characters; it must not exist on the remote (`git ls-remote <pr_remote> refs/heads/<name>`
  answers nothing).
- `issue`: `null` when the profile's `post.issue` is false or the task already has an issue
  (`task.json` `issue`): then `pr.md` says `Closes #<that number>.` instead of `{issue}`.
- Labels: the repo's own names, exactly (`gh label list -R <tracker.repo> --limit 200 --json
  name,description`), picked by the area the diff touches (the profile's `post.labels` hint
  first, then the labels the user's recent PRs on the same area carry:
  `gh pr list -R <repo> --author @me --state all --limit 20 --json labels,files`). Usually
  one; never invent one.
- `commit_message` (squash projects): the PR title, a blank line, at most three plain lines.

**`issue.md`**: what is wrong from the user's side, for a maintainer who has not seen the
task: what happens, who meets it, how to see it (shortest steps or the error from Sentry,
the source in `task.json` `source`), what should happen instead. No fix, no file paths
unless the issue is about code. Under 200 words.

**`pr.md`**: the PR body, as `$H0/skills/h0-build/references/outputs.md` "PR draft" says
(the profile's `pr_style_reference` wins on wording and order), with these changes:
- the first line closes the issue: `Closes #{issue}.` (`{issue}` stays as written; the go
  puts the new issue's number there);
- media: the proof files the user drags in after posting are named in the caption with
  `<!-- drop <file> here -->`, as outputs.md says;
- the changelog line follows the profile's `changelog` rule (committed by implement; one
  missing is the first item of what is left; say nothing when the rule says no entry).

## Then

`python3 -I "$H0/scripts/h0-post.py" --ctx "$CTX" prepare <id>` fills in the rest from the
profile and keeps your drafts, so the edits log can tell later what the user changed before
sending. It prints the problems still in the way (e.g. an open blocking question, a missing
title); fix what is yours to fix, list the rest in "What's left". `h0-post.py show <id>`
prints what the desk will show.
