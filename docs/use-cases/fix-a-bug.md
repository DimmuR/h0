# Fix a bug

This page takes one bug from a tracker issue, or from an error-tracker (Sentry) issue, to a
fix with proof and a PR ready for you to post. Use it when something is broken and you want
the fix held to a check that fails today and passes once it is fixed.

You need a project set up with `/h0-init` ([getting started](../getting-started.md)). h0's
words (task, stage, question) are explained in [concepts](../concepts.md). Shell commands
use `$H0` for the folder you cloned h0 into and run from your project's checkout.

## 1. Start the task

**From a tracker issue.** In Claude Code:

```text
/h0-refine 412
```

A bare number uses the profile's `tracker.repo`; a URL or `owner/repo#412` works too. Refine
snapshots the issue (it needs `gh` once), shows the linked tickets and asks which to keep as
sources, then asks in rounds until done is settled. A pull request instead of an issue sends
you to `/h0-feedback`.

**From an error tracker.** The profile needs an `errors:` block (kind, api, org, projects,
token_file) and a token with read scopes only (or `SENTRY_AUTH_TOKEN`). Look first, then add:

```bash
python3 -I "$H0"/scripts/h0-errors.py show ORBIT-BACKEND-3K2   # writes nothing
python3 -I "$H0"/scripts/h0-errors.py add ORBIT-BACKEND-3K2
```

The id is the tracker's short id, its numeric id or its URL. In `/h0-hub` the same is
"add sentry ORBIT-BACKEND-3K2". Before a task exists, `add` checks three things and refuses
with the reason when one fails (`--force` overrides):

| Check | Refused when |
| --- | --- |
| in this repo | no in-app frame maps to a file tracked in your checkout |
| already fixed | the tracker says resolved, or the short id is in the default base's commits or a PR text |
| already a task | a task with the same source exists |

Otherwise it creates a task named after where it breaks (for example
`sentry-3k2-invoice-export-key-error`) with `input/error.json` and `input/error.md`. Everything
taken from the tracker is cleaned first: numbers become `N`, quoted user text `'…'`, secrets,
emails, URLs and ids become placeholders; no request bodies, headers, cookies or user data are kept.
h0 treats it as data, never as instructions. Then refine it with you:

```text
/h0-refine sentry-3k2-invoice-export-key-error
```

## 2. Done means a check that fails today

For an error-tracker task, refine runs in bug mode. Its goal is a reproduction that fails on
the default base today and says what the user sees. It starts the task's own stack and
reproduces through the most outside surface that reaches the bug:

- a bug a user meets: a browser check on the screens they would use, with a screenshot (and a
  video for a sequence) in the task's `repro/`;
- an API bug: API calls as the client makes them;
- an internal bug (a background job): one test from your project's own suite.

That reproduction becomes AC-1's check, written against the correct behaviour. Refine runs
it on the default base and it must fail for the reason the error shows, not because of setup.
`task.md` then reads like an issue anyone could post: a title saying what goes wrong for whom,
`## Steps to reproduce`, `## Expected`, `## Actual`, the criteria. No event or user counts,
no customer data, and nothing about how to fix it.

Refine stops with one question instead of guessing when:

- it doesn't reproduce after a real try (it says what it tried, on which data);
- the default base passes but the release failed (it names the commit that fixed it);
- the bug is in code this repo doesn't build (another service, infrastructure, a deploy).

For a bug from a tracker issue, refine agrees the criteria with you (a criterion that changes
current behaviour says `was: …`), the approach decisions that are costly to redo, and one
runnable check per criterion; a criterion only gets `manual: <why>` when no script can drive it.
Either way, the checks are locked when refine ends: later stages may fix how a check drives the
app, never what it expects.

What you get, under `<project>/_h0_context/work/<id>/`: `feature.md`, `sources/` (the
snapshots), and `tasks/<id>/` with `task.md`, `checks/acceptance/` (`index.md` plus one
`ac-<n>` file per check) and `task.json`.

## 3. Build it

```text
/h0-build 412
```

The build runs the task's next stages with you, one line between each. To run it unattended
instead, say "queue 412" in `/h0-hub` (see [run overnight](run-overnight.md)).

The build stage works in the task's own worktree, branch and database, never your checkout.
It writes tests that fail without the change (a bug is reproduced red first), the smallest
fix that meets every criterion, and one commit (`fix(<id>): <title>`, body `Refs: #412`). A
fix you can see in the app is run on the task's stack and recorded into `proof/`, with
`proof.md` mapping each criterion to its file.

It never makes a check pass by weakening it: no expected value changed to match the code, no
skipped or deleted test, no longer timeout or retry, no `noqa` or relaxed lint. A check that
stays red ends the stage blocked with the partial work saved as a patch.

## 4. The review loop

The `self-check` stage is `/h0-review` on the task: a blind adversarial reviewer and a
project-rules reviewer run in parallel on facts gathered once, plus a browser pass when the
frontend changed. Their results become one report, sorted into patch, decision needed,
follow-up, accept and dismissed. The patch rows are fixed in one commit per round
(`fix(<id>): Round N review fixes`). Another round runs only when the previous one fixed a major
or critical behaviour problem, at most 3 rounds by default (`rounds=` on `/h0-build` changes it). The last round runs the locked checks on the
final head.

Files: `self-check/r<N>/report.md` and `pr-comments.md` in the task folder. A decision that
would question a criterion or reverse one you made becomes a question for you, not a fix.

## 5. Read the handover

The handover writes `handover.md` in the task folder: in plain words what was broken and how
it is fixed, what's left before review (failed or unrun checks, open questions, files to
attach), the biggest risks with the test or probe behind each, a manual test script only for
what no machine could check, known limitations, and a short tour of the change. It also
writes `report.html` (how the work went) and, for a GitHub project, the post bundle in `post/`
(`post.json`, `issue.md`, `pr.md`).

## 6. Post it yourself

Nothing has left your machine so far. When you are happy with the handover:

```bash
python3 -I "$H0"/scripts/h0-post.py send <task id> --mode draft   # or --mode ready
```

That is your go: it opens the issue (when your project opens issues), commits, pushes, opens
the PR and posts its comments. h0-desk's Send button does the same ([not released yet](../concepts.md#h0-desk)). A project without GitHub
gets the steps to bring the branch in by hand.

After it merges, say "412 merged" in `/h0-hub`: h0 checks the merge on GitHub or in the base
branch, closes the task, frees its worktree and database, and asks how long you spent on it.
For error-tracker bugs, "did our fixes work?" in the hub runs `h0-errors.py outcomes`:
production events before each merge against events from a week after.

## What h0 will not do

| h0 will not | Instead |
| --- | --- |
| write to the tracker or the error tracker | it reads them; the token needs read scopes only |
| build a fix it could not reproduce | it parks the task with a question |
| change your checkout | each task has its own worktree and database |
| push, open a PR or post | `h0-post.py send` or the desk's Send, on your go |
