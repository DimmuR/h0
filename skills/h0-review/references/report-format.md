# h0-review: the report

Part of `h0-review/SKILL.md` (§4 One report), kept here so the skill survives a context compaction. `OUT`, `RAW` and `<IDS>` mean what the skill says.

UX rows (UI pass `UX` findings), bucketed like the rest: a new screen nobody can reach, a
missing empty or error state, a broken phone layout, a needless difference from the
sibling are **patch** when this change adds them; when the screen follows a design or a
recorded decision (the plan's `## Screens`, `decisions.md`) they are **decision needed**,
the recommended fix as A; when the gap was there before (the screen is `base` in the app
map and the change didn't touch it) **follow-up**; a page the map marks `URL only
(deliberate: …)` is **dismissed** for reachability.

`OUT/report.md`:

```
# Review of <target>: <one line verdict>

Head <sha> on base <sha> · reviewers: disbelieve, project-review, UI pass (<ran | skipped: why | could not run: why>)
Facts: <head runs pass/fail counts, base runs, guard rows> (RAW/facts/facts.md)

## Verdict
**<Approve | Request changes | Comment>**
- <why, one line per blocker: what a user would hit, in plain words, its row id>
- <what holds: what was checked and works, one line>
- <what's left that doesn't block, one line, or none>

## Review summary comment
<one line, ready to paste as the review's top comment>

## Where this round's rows come from
<re-review only, when rows have a `from`: each earlier fix and the rows it brought, one line
each; when one fix brought two or more majors, say that undoing or narrowing it is an option>

## Comments to post
<N> inline comments in [pr-comments.md](pr-comments.md), blocking first:
- `<short path>` L<line>: <what goes wrong, a few words> (<row id>)<, blocking | , your call | , non-blocking | , non-blocking, own issue>

## Patch
| id | severity | whose | from | location | what goes wrong, for whom | sources | evidence | commit |
## Decision needed
| id | severity | whose | from | location | what goes wrong | options, the recommended one first | question |
## Follow-ups
| id | severity | from | location | what goes wrong | evidence the base has it | impact | where it went |
## Accept (edge case, risk accepted)
| id | location | trigger | what the user sees | what a fix would need |
## Dismissed
| id | location | claim | why dismissed |
## Not checked
<each check a reviewer skipped or cut short, one line each>
## Round <N−1> rows
<round ≥ 2 only: every row round N−1 reported, one line each, `- <id> (<a few words>): <fixed | still open | own issue #n | dismissed | …>. <how this round knows>`; h0-desk shows it next to the user's earlier comments>
```

Ids: a reviewer's finding is a problem, `P-n`. A row that stays in patch, decision needed,
follow-up or accept is a confirmed bug, `B-n` with its severity: the ledger row's id when `ledger.md` has
the same mechanism, else a new one from `h0-task.py next-id <IDS> B`. A dismissed row keeps
its `P-n`. So the same bug keeps its id across rounds, and nobody renumbers.
Rows lead with what goes wrong, in plain words ("a second click starts a second export"),
the mechanism after. An empty bucket says `none`. In task mode the `commit` column is
filled by the fixer (a short sha on `BRANCH`); PR mode leaves it out.

Other opening notes (the round's depth, the actor, media) go above `## Verdict`. The verdict follows the rows: request changes when a patch or decision-needed row blocks
(critical or major); a side-promise decision or a follow-up never blocks on its own. Approve when nothing open blocks, comment when only questions are open.
The review summary comment is in the user's voice: `<ctx>/project/review-voice.md` holds their posted
review bodies; without it, read the user's last 10 non-empty review bodies on the project's
repo (`gh search prs --repo <repo> --reviewed-by @me`, then each PR's reviews) and save them
there first. It names the author when the user does, says what works, the blockers in a few
words, the author's calls (fix or narrow) when there are any, and "details inline" / "the rest is non-blocking"; approving with nothing open: the
user's usual short approval. Task mode leaves both sections out (the fixer posts nothing). No comments: `## Comments to post` says `none`.

`OUT/pr-comments.md`: the inline comments, in h0-disbelieve's `references/outputs.md` shape
(each headed `### <path> L<line> (B-n)` on the head, the body unquoted; problem, cause, why here, if left, expected behaviour; never the fix), for every patch,
decision-needed, follow-up and accept row still open after this run (fixed patch rows are not
posted), blocking first, then the author's calls, then non-blocking, follow-ups last. Tags: none
on a blocking row, `[non-blocking]` on a minor patch row and on a follow-up, `[accessibility]`
on an accessibility row, `[edge-case]` on accept. A side-promise comment says the base has it too and gives both options (fix it, or the
PR body says it stays as on develop and it gets its own issue) with the one we'd pick. A
side-promise or follow-up comment adds the impact sentence of `$H0/templates/impact.md`.
A follow-up says develop has it too and that it is worth its own issue rather than more changes
here; one in a file the diff doesn't touch (no line to anchor it) is a sentence in the review
summary comment instead, and `## Comments to post` says so; the reviewers' own `pr-comments.md` are the
source of the wording. In PR mode it starts with the same `## Review summary comment` section, then `## Inline
comments`, so the file holds everything to post. Nothing open: that section, then `No comments.`.
