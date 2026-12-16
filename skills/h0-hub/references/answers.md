# h0-hub: answers to blocked questions

Part of `h0-hub/SKILL.md` (§4), kept here so the skill survives a context compaction. `$Q`, `$TASK`
and `$H0` mean what the skill says.

## Pick up a stopped task: `continue <task>`

The day page's button and the notification give this command; the user never has to know the
task's id. Goal: the user understands what stopped and decides it here, in the conversation,
with room to ask anything first.

- **A question** (`blocked:question`, or a `blocks: yes` question in `questions.md`): one
  question at a time, in the shared question format (`$H0/templates/question-format.md`), the
  task named by its title and issue: what it is about, what happens today, each option with
  what it leads to, the recommendation with its why. Read what the question cites (the task's
  files, the code, the run's notes) so a follow-up gets a real answer, not a reread of the
  question. Then the user answers (a letter, `ok`, their own words) and it is recorded as
  below; then the next blocking question, if any.
- **A stage that failed twice** (`blocked:failed`): what failed, in plain words, from the last
  run's notes and log; whether a retry is likely to help (a flaky tool, a fixed cause) or the
  same thing would fail again; then `retry`, `drop`, or a fix first, with a recommendation.
- **Another stop**: the reason in plain words and what would unblock it.
- **A stage whose session ended** (the page says stopped: status `running`, its session gone or
  silent): what the run got done (its `runs/<run>/` folder, the notes and files it wrote), in
  plain words; then close it: `{"outcome": "stopped", "notes": "session ended"}` as the run's
  `result.json` (when it has none), then `$TASK end <id> <stage>`. Before running it again:
  `$TASK leftovers <id>` lists commands still running in its worktree (a test run or build the
  dead session left); name them and offer to stop them, so a rerun doesn't collide. Then
  offer to run that stage again here (the stage's skill on the task) or unattended (A/B/C as in
  "What next"). A session that is in fact still working (its files change): leave it.

A session still working on the task (the page says so): say it and change nothing.

## Recording the answer

- **`<task> [Q-<n>] ok | <letter> | <words>`**: `$Q answer <task> [Q-<n>] <the user's words>`.
  It writes the `Answer:` line and the agreement line, unblocks the task after its last
  blocking answer, and turns a provisional answer other than the recommendation into a redo
  the next run does first (revert its commit, apply the choice). Say what it printed. By
  hand, with no run coming: the question's `revert:` line, then apply the choice.
  When the chosen option drops the item (nothing to build: fixed elsewhere, issue closed, not
  wanted), drop it too, as below, so it doesn't run again.
- **What next**, once the last blocking answer (or a retry) unblocks the task: one question in
  the question format, never a bare shell command:
  - **A** run the rest unattended now: `$Q add <task>` (already queued: nothing to do); the
    queue picks it up when a slot of the project is free and stops when it reaches its target
    or a new question. The queue not serving this project: hub §2 step 1.
  - **B** continue here, together: `/h0-build <task>` (read its SKILL.md and follow it).
  - **C** later: `$Q when <task> --start <time>` (the user's time).

  Recommend A when the stages left need no decision from the user (implement, self-check,
  replies), B when the next one is a conversation (refine, decide).
- **`<task> retry`**: `$Q retry <id>` (a failed stage only; an open question is answered, not retried). **`<task> drop`**: `$TASK drop <id> --why "<the user's
  reason, or the issue closed>"`, then `$Q remove <id>`; the task is done and its folder stays.
