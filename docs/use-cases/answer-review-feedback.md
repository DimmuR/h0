# Answer review feedback

This page shows how to answer review comments on your PR with h0: every comment is checked with
evidence, you decide together what to do with each one, h0 makes the fixes and drafts the
replies, and you post. Use it when a PR got comments or changes were requested.

h0 never pushes or posts here unless you [switched sending on](run-overnight.md#sending-by-itself-off-by-default) for feedback.
Fix commits stay local and replies are drafts until you send them.

## 1. Start a round

In Claude Code, in your project's checkout:

```text
/h0-feedback 412
```

The target can be a PR number, a URL, `owner/repo#412` or a task id. Feedback that came from a
call, a chat or an email can be pasted after the target; it is saved word for word, with who
said it and when, and handled like a PR comment.

Each round of feedback is its own [task](../concepts.md#task), `<change>-fb<N>`, filed under the
change task the PR belongs to
(`_h0_context/work/<work>/tasks/<change>/feedback/<change>-fb<N>/`). It works on its own
branch from the PR's head as it is on GitHub, in the change's worktree when that is idle.

## 2. What happens, stage by stage

| stage | what you get |
| --- | --- |
| snapshot | the PR, its issue and every open thread in `snapshot/`; `snapshot/threads.md` lists one line per thread (`thread-1`, `thread-2`, …) with the reviewer, `path:line` and the ask in one sentence. A failing CI job on the PR head counts as a thread too |
| decide | every claim checked, then settled with you (below). When nothing asks anything (an approval that only says "Works great. Let's merge."), decide writes `NOTHING TO ANSWER: <why>` in `decisions.md` and the round ends done there: no fix, no replies, and the PR shows as approved. While `threads.md` lists an open thread, that line is refused: each open thread needs its row |
| fix | the agreed changes, one commit per thread or group of threads |
| self-check | an h0 review of the round's own commits (skipped when the round committed nothing) |
| replies | `replies.md`: what to check before posting, and a draft reply per thread |

### Checking each claim

Before asking you anything, h0 checks every thread itself and writes one row per thread to
`feedback.md`, with the evidence in `evidence/thread-<n>.*`:

- **verdict**: valid, invalid, partly, a question, or taste;
- **whose**: does the base have it too, and does it break what the PR is for, something the PR
  promises on top, or nothing it promised;
- **impact**: how often it hits and the worst outcome, probed past the reviewer's example;
- **other instances**: the same pattern elsewhere in the feature area, not only where the
  reviewer pointed;
- **fix shapes**: at least two, one that removes what the reviewer objected to; the proposed
  one is tried and thrown away, with a test that fails without it.

### Deciding with you

h0 then goes through the threads one at a time, in the PR's order. For each it shows the
reviewer's words, whose it is with the evidence, what the code does today and where it came
from, then the options with a recommendation:

| decision | means |
| --- | --- |
| FIX | fix it as asked |
| FIX-OTHER | fix it a different way, named |
| ARGUE | answer with counter-evidence (a command and its output) |
| ASK | ask the reviewer a question |
| DEFER | not in this PR: the issue it belongs to |
| ACCEPT | no code, no issue: the risk is accepted, with the reasons shown |

A thread with only one sensible answer is shown as settled, with a one-line reason, and h0
moves on without waiting; you can object at any time. Threads with the same cause are settled
together. Your answers go to `decisions.md`, and the agreed set to `frame.md`. Before the
summary, h0 checks the set the way the reviewer will: where the outcome differs from what the
reviewer expected, the reply must say so.

When every thread has a decision, h0 offers to run the rest (fix, self-check, replies)
unattended in the queue, to continue in the chat, or to stop there.

### Fix and self-check

Each commit is named for what it fixes, in your project's commit style, with no task ids: the
commits are pushed as they are and are the answer a bot reviewer gets. A behaviour fix that
earns a test gets one that fails without the fix. The self-check reviews only this round's
commits, as [review a PR](review-a-pr.md) describes, and fixes what it finds.

## 3. Read the drafts

`replies.md` starts with `## Before you post`: flags from h0's diff checks, files nobody asked
for (docs, tooling, generated files) with a drop-or-mention recommendation, and how much the
PR grew. Then one `### thread-n` section per thread, ready to paste:

- FIX: the root cause found, what changed, where, the commit, the test that covers it;
- ARGUE: the counter-argument with the command and its result;
- ASK, DEFER, ACCEPT: the question, the reason with its evidence, or the accepted risk.

Bots get no reply: the fix commit is the answer. Replies to people are written in your voice.

## 4. You post

For a GitHub project the round also prepares a bundle in `post/`. From your project's checkout:

```bash
python3 -I "$H0"/scripts/h0-post.py send <task> --mode draft
```

`--mode draft` pushes the round's commits and opens a pending review (the summary as its body,
each reply in its thread) that you submit on GitHub. `--mode ready` pushes and submits the same
review as a comment. It refuses when the PR's head moved since the round started, when you
already have a pending review on that PR, and inside a queue stage.

To go through it in the chat instead, tell the hub `replies <task>`: it shows each
before-you-post item and each reply, takes your `ok`, edit or `skip`, and runs the same `send` only on
your word.

## Queue it instead

| you say in `/h0-hub` | what happens |
| --- | --- |
| "queue pr412 feedback" | a feedback round in the queue, run up to the replies |

A queued round decides on its own, but stops with a question for you when an answer would
reverse the PR's approach, needs a product or architecture call, changes the task, is hard to
undo (a migration, a public API shape, security wording), or needs a large fix. The hub refuses
when the PR has nothing new to answer (it waits on its reviewers; add `--force` to queue it
anyway) or is merged or closed.

To have only the snapshot ready and decide yourself in the morning:

```bash
python3 -I "$H0"/scripts/h0-queue.py add --pr 412 --target snapshot
```

## What h0 will not do

- push, post or resolve threads without your go;
- reply to bots;
- decide alone, in an unattended round, anything on the list above;
- take facts from you that a probe can check.
