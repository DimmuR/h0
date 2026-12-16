# h0-hub: status in plain words

Part of `h0-hub/SKILL.md` (§3), kept here so the skill survives a context compaction. `$Q`, `$TASK`, `$H0`, `$CTX` mean what the skill says.

Run `$Q status` (and `$Q list` for why tasks wait). Answer in this order, one or two lines
a task, consequence first, no field names or raw script output:

1. **Blocked, answer these first.** Per blocked task, open its question: `TASK_DIR` from
   `"$H0/scripts/h0-ctx.sh" --task <id>`, the `Q-<n>` that `$TASK get <id> block.question`
   names in `questions.md`, else its open `blocks: yes` sections. Say what is stuck and what
   that means for the user or the reviewer ("3324 can't ship: unblocking would make old
   content public again without the author's say"), the options with **A** the
   recommendation, and the answer form (`3324 A`). `blocked:failed`: what failed (the last
   history notes, `$TASK show <id>`), the partial work's place, `3324 retry` or `3324 drop`.
   **Decided for you, confirm:** the open `blocks: provisional` questions (`confirm:` in
   `$Q status`): what was applied, in which commit, and the answer form (`3646 ok`, `3646 B`).
2. **Running:** what it is doing and what comes next ("3570 is being built, since 14:10;
   then the self-review").
3. **Ready for you:** tasks at their target: what it does for the user, the biggest risk,
   the file to read as its absolute path in a code block (`report.html` first when there
   is one, then `handover.md`, `pr-draft.md`, `feedback.md`, `findings.md`). Say once that the report can be published
   as a private claude.ai page if they ask.
4. **Waiting:** what each waits for ("3646 starts once 3570 reaches its handover"; "PR 3696
   feedback is read; checking and deciding the comments is yours: `/h0-feedback 3696`").
5. **Pending approvals** (§5), always, even when nothing else changed. A note about the
   machine's state (ports, worktrees, stacks, a status to fix) is checked first (`git worktree
   list`, the port, the task); one already true or done is marked used, not shown.
6. **Rules and lessons changed** (`python3 -I "$H0/scripts/h0-rules.py" recent "$CTX"`): one
   line per review rule or lesson added, rewritten or removed this week, by its id: what it
   changes for the next runs and why (the comment it would have caught, the problem that
   came back, the data that removed it). Nothing to answer; "bring back RR-xxxx" (or LS-xxxx)
   moves its section from `$CTX/project/removed.md` back, by hand, into the file its `Removed
   <date> from <file>` line names (h0-rules.py has no command for it).
7. **Retro due**: when status ends with the retro line, say it in one line, what the next
   runs gain first; "retro" or "ok" starts `/h0-retro`.
8. **Leftovers**: when status has the leftovers line, one line on what it costs (disk,
   databases, memory for running dev stacks) and "clean up" to see and remove them, which
   starts `/h0-cleanup` (it shows the plan and waits for the user's OK).
9. Last, the queue in one line: serving, or why not (paused since when and why, stopped,
   crashed) with the one line that starts it; and what today's stages used (with the % of the
   week only when the project has a measured `tokens_per_pct`).
