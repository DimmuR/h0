# Outputs

What the proof, pr-draft and handover stages write, and the outbox every stage writes.
Every file a person reads follows [writing.md](writing.md): lead with the answer, headings
as the reader's questions, tables and diagrams instead of long paragraphs, plain words, no
internal ids.

## Proof

Final code only. The task's stack runs from `WT` (`h0-resources.py ensure <id> --stack`
gives `FE`/`BE`, database `DB`). The acceptance checks run first on that stack
(`h0-checks.py run <id> --url $FE --api $BE`, `$H0/templates/acceptance-checks.md`): what
they prove needs no second recording; the recording shows what a person sees. Accounts: the profile's `accounts` (record videos
with a non-admin one, the one meant for demos if the profile marks one; use the admin
account only when an AC needs an admin), plus
whatever second user an AC needs.

Every video and screenshot is made with the h0 recorder: read `$H0/skills/h0-video/SKILL.md`
and follow it (its arrow cursor, login off camera, convert and frame checks). Its **On
screen** rule holds for all proof media: seed the flows' data with a script in
`proof/scripts/` whose names and texts read like a real person's work in the product; data
the acceptance checks made carries run names, so it is renamed or seeded anew before the
camera sees it. A take the recorder refuses is fixed and recorded again, never kept.

Per user-visible AC or main flow: one video (≤ 90 s at 1x), plus screenshots of the key
states (before, confirmation, after, the refused case). Negative cases that only show as
an API response (another user refused, flag off) get a curl transcript
(`proof/<ac>-<slug>.txt`: command, status, body). `proof.md` table: file → AC →
what it shows → how it was produced. Name files after the flow
(`delete-from-your-templates.mp4`), not after timestamps. When `task.md`'s Sources name a
design with screenshots, also a full-page screenshot of each screen it shows, at the
design's widths, named `<screen>-full-<width>.png`: the handover compares those with the
design.

## PR draft (`pr-draft.md`)

Written by a subagent per [writing.md](writing.md). The reviewer gets what the feature
does, media where seeing it settles a question, and what only a person can check; edge cases
they read in the code. Short: a reviewer gets the point in a minute or two; the stage's check refuses more than
900 words outside the `<details>` block. Shape (the feature's or
profile's `pr_style_reference`, if set, wins on wording and order):

1. `# <type>: <short title>` (Conventional Commit style, lowercase after the colon).
2. One line: `Closes #<n>. Part of #<epic>. Stacked on #<parent PR>.` (if parent), then
   feature flag, migrations by number, changelog per the feature/profile rule.
3. Two or three sentences: what the feature does, from the user's side. No heading.
4. `## What changes`: 3–6 plain bullets about behaviour, in the user's words. At most
   one bullet on the mechanism, when a reviewer needs it to read the diff ("no new
   table: the secret is on the notebook, like a shared folder's"). No file paths or
   function names.
5. Media only where a reviewer has to see it to judge: a new or changed screen, a flow, a
   visual bug before and after. Then a bold caption saying what it shows and what to notice,
   and `<!-- drop <file>.mp4 here -->` (the user uploads it; GitHub needs a manual drag). A
   video when it takes steps (the one proof video of the main flow; the others stay in
   `proof/`, listed in `handover.md`), else a screenshot. A video that shows almost nothing
   (a backend change, a toast) is left out. No visible change: no media.
6. `## Worth checking by hand`: at most 3 numbered scenarios a reviewer runs on a local
   stack. Only what automated tests can't show: a second user or browser, signed-out flows,
   timing, real SSO or storage, looks against the design. Hold each candidate against the
   tests first: one a named test already covers is dropped. Nothing left: the section is one line, `Tested: <what the
   automated tests cover>`. Each scenario is the cheapest way to check one claim of the PR:
   a **bold title** naming the claim; the setup to copy (flag, account, the data to create,
   as a command or a few clicks); the fewest steps from a fresh stack (a direct URL over
   menus, a one-line `curl` when the claim is about the API); then the one thing to look at,
   said so it is plainly right or wrong, with a screenshot of the expected result when that
   is quicker than words. Reuse the proof stage's setup and steps.
7. `## Out of scope`: one bullet per item with its ticket (`→ #3322`), and known limits
   in one line each. Leave the section out when empty. When a design or prototype the PR
   links shows more than it builds, the PR's first lines also say which parts are not in it.
8. `<details><summary>Why this approach</summary>` … `</details>`: only when the issue, a
   thread or an earlier review named another approach, or the user asks. Then one line for the chosen approach and its reason, and
   one line per alternative raised (`**Not <alternative>:** <why>`), at most three, from the
   task's `## Approach constraints` first, then the plan. No table, never a D-id.

No checklist, no "Where to focus", no call trees or diagrams (in the PR draft this overrides writing.md), no recap.
A decision a reviewer would question goes in item 8 when item 8 is there, else as a known
limit in item 7.

## Outbox

A stage writes only its task's files and its run folder. Everything meant for another
task or for the project goes to `RUN_DIR/outbox/notes.jsonl`, one JSON object a line
(the stage protocol's shape: `kind`, `task`, `title`, `body`, optional `topic`):

| kind | for | delivered to |
| --- | --- | --- |
| `inbox` | a fact or promise another task (or a later stage of this one) must use: `follow-up` rows for another ticket of the same work folder, amendments a later task needs | `mailbox/<task>.jsonl`; that task's next stage reads it first |
| `follow-up`, `note` | real minor bugs left for later, notes for another team's PR or untracked work | the named task's mailbox, else `mailbox/backlog.jsonl` (`needs-triage` in the queue list) |
| `lesson` | a rule for `$CTX/project/lessons.md` (Context, Problem, Rule, Applies to in the body) | `lessons.md` at delivery, on trial (`LS-xxxx`, or support for the lesson it repeats); the data keeps or removes it (`h0-rules.py`) |
| `profile-fix` | a correction to `$CTX/project/profile.md` or `$WORK/feature.md` (today, why it is wrong, the proposed text) | `mailbox/project.jsonl`, approved in `/h0-hub` |

Every entry names its source (a D-id, triage row or AC) in its body. Delivery is a script
at run end (`h0-mailbox.py deliver`, run by the queue or by `h0-task.py end`'s caller),
never the model; nothing waits in a folder for the user to remember.

## Bring it in

A GitHub project gets no commands: the handover prepares the bundle (`post/`) and the
user's go (h0-desk's Send, or `h0-post.py send <id> --mode draft|ready`) pushes and opens the issue and PR. A project with `pr_remote: none` (a test checkout) gets no push or PR commands: only the
branch and head SHA. Any other project without a GitHub tracker gets exact commands, not run, in a
scratch worktree of `$MAIN`, as the profile's `pr_commits` says.
`squash`: one commit per PR,
`git switch -C <pr-branch> <BRANCH> && git reset --soft <base_sha> && git commit -m "<feature subject>"`,
then tests, then the push the user runs themselves
(`git push --force-with-lease=<pr-branch>:<expected-sha> <pr_remote> <pr-branch>`).
`keep` (the default): the commits as they are, `git push <pr_remote> <BRANCH>:<pr-branch>`; opening
the review request is the user's, on their host. If the parent moved since the last restack, say so and give the
next step (`/h0-build <id>`: its start gate creates the restack task the change waits for).
