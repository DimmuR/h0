## Task stages (shared protocol)

Every stage runs on a task: one piece of work whose state lives in its `task.json`
(`$H0/scripts/h0-task.py` owns it).

**Start**
0. The task is `task=<id>`. Given an issue number, a roadmap id (`T-02`), a change id or `pr<N>` instead, resolve it first: `python3 -I "$H0/scripts/h0-queue.py" resolve
   <ref>` prints the task id on its last line, creating the task when missing (show the
   lines before it), unless this skill's "Task stage" section creates it itself. Exit 1 or
   4: show its message and stop. Nothing given: interactive, ask which; auto, end failed.
1. Resolve with `"$H0/scripts/h0-ctx.sh" --task <id>` instead of the preamble's arguments.
   It adds `TASK_DIR`, `KIND`, `STAGE`, `STATUS`, `TARGET`, `LANE`, `WT`, `BRANCH`, `DB`;
   every `<task>/` path in this skill means `TASK_DIR/`.
2. Mode is `mode=` from the arguments, else interactive. Auto means nobody answers: never
   use AskUserQuestion. The stage is `stage=`, else the one this skill's "Task stage"
   section names.
3. With `run=<run>` the caller (the queue, h0-build) has run `h0-task.py start` and will
   run `end`: never call them. Without it, start the stage yourself:
   `RUN_DIR=$(python3 -I "$H0/scripts/h0-task.py" start <id> <stage> --mode <mode>)`.
   A refusal (blocked, already running, past this stage, needs not met) goes to the user as
   printed, with its way out (`h0-task.py rewind <id> <stage> --why …`, `unblock <id>`); never
   work around it. `RUN_DIR` (`TASK_DIR/runs/<run>/`) holds logs, attempts, `outbox/` and
   `result.json`, nothing the next stage reads.
4. Mailbox first: `python3 -I "$H0/scripts/h0-mailbox.py" read <id>` prints the notes other
   runs left for this task, one JSON entry a line. Use them as inbox entries. Before you
   end, mark each (`used` only when what the entry asks for is done, not only its symptom):
   `h0-mailbox.py mark <id> <entry id> used|rejected|carried --stage <stage>
   --run <run> [--why …]` (rejected needs a why; carried = for a later stage).
5. Read `TASK_DIR/notes.md` when `TASK_FILES` lists it (the user's notes; only an answered question outranks them) and
   the answered questions in `TASK_DIR/questions.md` (binding). A stage that writes code
   first does the `redo:` rows `h0-task.py show <id>` lists (provisional answers the user
   changed: revert, apply the choice, rerun its tests, `h0-task.py redone <id> Q-<n> --commit <sha>`).

**Work.** Read and write task-level files as the "Task stage" section lists. Every new
decision (`D-`), question (`Q-`), confirmed bug (`B-`) and review problem (`P-`) takes its
id from `python3 -I "$H0/scripts/h0-task.py" next-id <id> D|Q|B|P`, never from counting:
parallel writers then never collide and ids are never renumbered. Notes for
another task, lessons and profile fixes go to `RUN_DIR/outbox/notes.jsonl`, one JSON object
a line: `{"kind": "inbox|follow-up|note|lesson|profile-fix|term|backlog", "task": "<target id,
omit when none>", "title": "…", "body": "…"}`. Something spotted outside the task (a bug
elsewhere, a race, a missing ticket) is a **lead** (`"type": "lead"`): the user checks it later.
It carries a `rating` so the few that matter stand out: `{"reach": "user|admin|internal|none",
"often": "often|sometimes|rare", "effect": "<what the user sees or loses when it happens>",
"damage": "critical|major|minor", "undo": "easy|hard|impossible", "why": "<the code fact>"}`;
damage by `$H0/skills/h0-disbelieve/references/severity.md`, reach from the code path (who
can trigger it), never guessed upward.
A note about h0 itself (its scripts, skills, runner, hooks) is `"type": "h0"`, so it waits for an
h0 session instead. `h0-task.py set <id> lane|risk.level|areas …`
may raise the lane and the risk and add areas; never lower them, never edit `task.json`.
After refine, `checks/acceptance/` (the acceptance checks, `$H0/templates/acceptance-checks.md`)
is read and run; `end` refuses a stage that changed it without a relock and blocks the task.
A check that is broken in how it drives the app is corrected in the run, as
`$H0/templates/acceptance-checks.md` "A wrong check" says (a fresh agent confirms it expects
no less, then `relock-checks --proof`); one that would have to expect less is a question for
the user (`blocks: yes`).

**Questions**
- Interactive: ask the user as this skill says. Log each answer as one line appended to
  `TASK_DIR/decisions.jsonl` (the agreement log: it shows where auto can be trusted):
  `{"stage": "<stage>", "category": "data|api|global|departure|scope|behaviour|ui|tests|other",
  "recommended": "A", "chosen": "B", "blind": false, "question": "<title>", "run": "<run>", "at": "<ISO time>"}`.
- Auto: the decider rule answers with the recommended option, under the policy in
  `$H0/skills/h0-build/references/decisions.md`. A question is **needs user** when that
  policy sends it to the user (a new model, URL or response shape, a global mechanism, a
  departure from the closest feature, a premise that contradicts a decision the user made) or
  this skill's "Task stage" section says it blocks. Needs user: `blocks: yes`, finish what
  does not depend on it, end blocked, unless that policy's "Keep the run moving" makes it
  `blocks: provisional` or a follow-up. Any other: `blocks: no`, `Answer: A (decider)`, go on.

Every question you would have asked goes into `TASK_DIR/questions.md` (auto) as its own
section, its id from `next-id <id> Q`; answered sections are never edited:

```
## Q-<n> <what happens, for whom, in plain words>

blocks: yes
recommended: A
confidence: high | medium | low
stage: <stage>, run <run>

<what is stuck and what that means for the user or the reviewer; one idea a line>

- **A** (recommended): <option> → <what it leads to>
- **B**: <option> → <what it leads to>

Technical side: <a line or two with path:line, only when it helps to decide>
Answer:
```

Consequence first: "Hiding a notebook hides it from people who already copied it",
not "NotebookHide has no FK to copies". Option A is the recommendation, complete enough
that "A" settles it. A blocking question keeps `Answer:` empty for the user; a provisional
one too, with `commit: <sha>` and `revert: git -C <WT> revert --no-edit <sha>` under `blocks:`
(never `Answer: A (provisional, auto)`: only the user's answer settles it).

**End.** Write `RUN_DIR/result.json`:

```json
{"outcome": "done | blocked | failed | stopped", "reason": "question | design | conflict | failed | needs",
 "question": "questions.md#Q-<n>", "partial": "<task paths with the unfinished work>",
 "notes": "<one line>", "artifacts": {"read": ["task.md"], "wrote": ["plan.md"]},
 "lessons_used": ["<LS-xxxx of each LESSONS entry that changed what you did>"]}
```

`lessons_used` is `[]` when none did: a lesson on trial that no stage lists within 14 days
goes out on its own; the retro proposes dropping an older one no stage used for 60 days. A problem a lesson says how to avoid happened anyway: `python3 -I
"$H0/scripts/h0-rules.py" miss "$CTX" LS-xxxx --why "<what happened>" --source "<task> <stage>"`,
and on its first miss `rewrite` it so it would have prevented this; the second removes it.
A lesson in the outbox goes into lessons.md on trial at delivery, no approval: write it so
it stands alone (Context, Problem, Rule, Applies to); one about h0 itself is a note
(`"type": "h0"`), never a lesson.

`reason`, `question` and `partial` only when blocked; each, and `notes`, is one string, never a list. `artifacts` paths are relative to
`TASK_DIR` and name every task file you changed, also outside the stage's usual outputs.
Every task-file write of the stage happens before `end`, the ledger blocks its subagents
reported in `decisions.md` included: a write after `end` makes the stage look stale.
Write `done` only when the section's done check holds: run `python3 -I "$H0/scripts/h0-task.py" check <id> <stage>`
first (no state change) and fix what it lists. `end` with a failing check counts as a failed try, and two in a row
block the task. A `failed` that another try cannot change (the PR is merged or closed, the input is gone) adds `"retry": false`:
the task blocks at once instead of running the stage again. Past `deadline=`: stop at the next
safe point, outcome `stopped`, `partial` says where. Without `run=`, then run
`python3 -I "$H0/scripts/h0-task.py" end <id> <stage>` (it runs the done check and moves the
stage; show its output) and, when `RUN_DIR/outbox/` exists,
`python3 -I "$H0/scripts/h0-mailbox.py" deliver "$RUN_DIR/outbox"`.
