# h0-build: the full lane

Part of `h0-build/SKILL.md` ("Full lane, on request"), kept here so the skill survives a context compaction. `$H0`, `TASK_DIR`, `RUN_DIR` and `<id>` mean what the skill says.

A task runs it only when the user asked for it in words (`h0-task.py set <id> lane full --user`): a weaker model, or a change the user wants planned first. Its ladder: refine → plan → plan-check → implement one plan phase per stage → self-check rounds → proof → pr-draft → handover.

## The extra stages

| stage | skill | where it runs |
| --- | --- | --- |
| `plan` | `h0-plan` | this session |
| `plan-check` | `h0-plan-review` | this session |
| `implement:p<N>` | `h0-implement`, one plan phase each | a subagent; a `[checkpoint]` phase ends with `checkpoint review pending`: then run h0-implement's checkpoint review (its references/phases.md) here, with its own reviewer subagent |
| `self-check:r<N>` | `h0-review`; its last round adds the duplication sweep and the test audit | this session |
| `proof`, `pr-draft` | this skill, below | this session (proof's recorder and the PR writer are subagents) |

**Stale.** A plan edited after plan-check reruns plan-check only (`next` names it).

**Commits** on top of h0-build's rule 5: one per plan phase (`<type>(<id>): <phase title> (p<N>)`), one per checkpoint review (`fix(<id>): Checkpoint K review fixes`), one per change the plan's "Scope of the diff" marks along the way (`fix(<id>): <what> (along the way)`), one for the test audit's trims (`fix(<id>): Test audit trims`).

| stage | reads in `TASK_DIR` | writes | done check (`h0-task.py end`) |
| --- | --- | --- | --- |
| `proof` (heavy) | `task.md` (user-visible ACs), `checks/acceptance/` (run, never edited), `ac-matrix.md`, `phase-notes.md` (manual checks left), `plan.md` | `proof/` (videos, screenshots, curl transcripts, `proof/scripts/`), `proof.md`, `checks/acceptance/results-proof.*` (the runner's) | every AC line of `proof.md` links a file that exists, or says `unproven: <why>`; `checks/acceptance/index.md` covers every AC; `results-proof.json` ran the locked checks on the branch head, and each check passed or its AC has an `unproven:` line |
| `pr-draft` (light) | `task.md`, `plan-brief.md`, `plan.md`, `decisions.md`, `ac-matrix.md`, `proof.md`, `phase-notes.md`, `follow-ups.md`, the branch diff | `pr-draft.md` | ≤ 900 words outside `<details>`; a line starting `Closes #<issue>`; no `D-`/`R-` ids; the video it names exists |

## Proof

Recipe: [outputs.md "Proof"](outputs.md#proof) and the "proof" prompt, on the task's resources: `eval "$(python3 -I "$H0/scripts/h0-resources.py" ensure <id> --stack --slot-wait 1800)"` gives `WT`, `DB`, `FE`, `BE` (exit 3: no memory or no stack slot → every AC `unproven: no stack (<reason>)`, outcome done). `proof.md` sits in `TASK_DIR` and links `proof/<file>` (the map file → AC → what it shows → how it was made).

First, on that stack, the acceptance checks: `python3 -I "$H0/scripts/h0-checks.py" run <id> --url "$FE" --api "$BE"` (results `checks/acceptance/results-proof.md`); a passing check is its AC's evidence (`proof.md` links the results), a failing one is a finding like any behaviour that contradicts an AC (below); a wrong check is corrected as `acceptance-checks.md` "A wrong check" says. No stack: run it without `--url` and each checked AC is `unproven: no stack (<reason>)`. `python3 -I "$H0/scripts/h0-resources.py" stack-stop <id>` when done, also on failure.

A recorder that writes nothing new under `proof/` for 10 minutes is stopped and relaunched once with a narrower prompt; a second stall lists the remaining ACs as unproven.

**Skip** the recording (never the acceptance checks) when the change has nothing a user sees: no AC tagged user-visible in `task.md` and no changed path under the profile's `paths.frontend`. Then write `proof.md` with one line per AC: a passing check links its results, any other AC says `AC-n unproven: no user-visible change (<why>); covered by <test from ac-matrix.md>`, and `"skipped": "<why>"` in `result.json`; outcome done.

Nothing blocks proof (contract); behaviour that contradicts an AC while recording is written to `RUN_DIR/outbox/notes.jsonl` (`kind: inbox`, this task) and as an `unproven: contradicts the AC: <what was seen>` line, never fixed here: a rewind to `self-check` is the user's call (`blocks: no` question).

## PR draft

A subagent with the "pr-draft" prompt writes `TASK_DIR/pr-draft.md` in [outputs.md "PR draft"](outputs.md#pr-draft-pr-draftmd)'s shape, with two things the done check needs: the issue line starts with `Closes #<issue>.` (then `Part of #<epic>.`, the stack line, flag, migrations), and the video placeholder names the file by its task path (`<!-- drop proof/<file>.mp4 here -->`). Before ending, count the words outside `<details>` (`h0-task.py check <id> pr-draft` prints the same failures `end` would).
