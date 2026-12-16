# h0's words and what the user reads

h0's internal words, statuses and fields, and the plain English the user reads instead.
The plain words are chosen to translate directly; a project whose `language` is not
English keeps its own translation in `<ctx>/project/words.md` (written at `/h0-init`,
confirmed by the user), and that file wins. The h0 word stays in files and commands. A
status is never shown as code.

| h0 word | say instead |
| --- | --- |
| task, change, work folder | task (or its story: "ticker analysis") |
| feature (work id with a roadmap) | feature |
| stage | step |
| lane, risk level | (not said: the size, small, medium or big, and what makes it risky; for the lane, how it's checked: "quick: one review, then you try it" or "full: plan, reviews, video, PR draft") |
| refine | refining the task |
| grill round, frontier | questions for you |
| plan-check | plan review |
| implement phase | build step |
| self-check r1, r2 | first review, second review |
| triage | sorting the findings |
| fixer | fixes |
| proof | proof (video, screenshots) |
| handover | handover |
| pipeline, all stages | all steps |
| decider | h0 decided |
| outbox, project mailbox | waiting for your OK in the hub |
| mailbox (task) | notes for the task |
| backlog, follow-up | for later |
| worktree | separate copy of the repository |
| stack, stack slot | the running app; waiting for a free slot to run the app |
| stale | out of date |
| `waiting:user` | waits for you |
| `blocked:question` | paused: waits for your answer |
| `blocked:failed` | paused: a step failed |
| `running` | in progress |
| `ready` | ready to start |
| `needs-triage` | waits for a first look |
| `done` | done |
| `blocks: yes` | stops the work |
| `blocks: no` | doesn't stop the work |
| `blocks: provisional` | built on the recommendation; confirm or change |

## Codes

The only codes the user sees, each after the words that say what it is ("the export
times out on big tables (B-3)"), and in markdown a link to the file where it lives.

| code | is | lives in |
| --- | --- | --- |
| T-nn | a task of a feature (a roadmap entry) | `work/<w>/roadmap.md` |
| AC-n | an acceptance criterion | the task's `task.md` |
| Q-n | a question for the user | the task's `questions.md` |
| D-n | a decision | the task's `decisions.md` |
| P-n | a problem a reviewer raised, not confirmed yet | the review's report |
| B-n | a confirmed bug: critical, major, minor or nit | the task's `ledger.md`, the round's `report.md` |

Other ids (risk rows `R-n`, inbox `I-n`, threads `thread-n`, probes `probe-n`) stay in
the files.
