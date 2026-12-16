## Question format (shared)

How every h0 stage puts decisions to a person (refine, plan, feedback decide). Facts are
never asked: read the code, the snapshots, the research, run a probe, or send a subagent.

**Who decides what.** The user decides business logic, flows, behaviour and approach: what
happens when, for whom, what is out of scope, which trade-off. Technical choices (where code
lives, function or class, test layer, names) come from the profile (its `testing:` section
too), the lessons and the repo's own patterns: decide them and cite the source. One reaches
the user only when those sources conflict or say nothing, and then asked by its consequence.

**Grilling, in rounds.** Keep the open decisions as a tree: each with the decisions it
depends on. The frontier is every open decision whose prerequisites are settled. A round is
2-6 frontier questions that share a topic (one is fine when only one is open), the costliest
to get wrong first: impact (what a wrong answer costs to redo, who notices) × uncertainty
(how little the sources settle it). After the answers, recompute the frontier: an answer can
open new questions, close others or make one moot; a question that depends on another one
still open waits for a later round. No fixed count: stop when nothing open would change what
gets built. Then say in a few lines what is agreed and ask whether anything is missing
before acting on it. Ask as a plain message, not AskUserQuestion.

**Terms first.** Questions, criteria and screens use the glossary's terms only
(`<ctx>/project/glossary.md`, the feature's `glossary.md`; `$H0/templates/glossary.md`).
A question that needs a domain term the glossary lacks or marks `Open:` waits for its
definition: that goes first in the round, in the same shape, A the recommended definition
(includes, excludes, an example in numbers for a quantity). The answer goes into the
glossary; one that differs from A reopens the round's questions it changes.

**One question**

```
**2. <what is being decided, in plain words>**
<why it matters: what the user or a reviewer sees either way; one or two lines>
- **A** (recommended) <the option, complete: names, numbers, limits> → <what it leads to>
- **B** <option> → <what it leads to>
Recommended: A, because <one sentence>.
Technical side: say `tech 2`.
```

- The recommendation comes from the same decision policy in every mode
  (`$H0/skills/h0-build/references/decisions.md`, its rules): interactive shows it to the
  user, auto takes it. So the agreement log compares the user with exactly what the decider
  would have done.
- A is the recommendation, complete enough that "ok" settles it with nothing added, and
  the `Recommended:` line gives the reason in one sentence (the deciding trade-off, not a
  summary of the options). It shows the check behind it: what A reuses (`path:line`), or
  "nothing like it found" with where you looked; and when a lighter option exists and A
  isn't it, why the lighter one isn't enough. Most reversed recommendations were heavier
  than needed or never looked at what the code already has.
- Each option says what it leads to: the size of the work built that way, what
  the user sees, what undoing it later costs (a migration, a released URL), and the likely
  pushback (who, from which rule or thread, how likely). An option that moves part of what
  the user is shaping to other work says when they will see it, in roadmap terms ("T-10,
  the last part, after T-04…T-07"), and what they see until then ("the ticker screen stays
  as it is today").
- The question stands alone: a reader who sees only it can answer.
- **Size, never time.** Work is small (one file, tens of lines), medium (a few files, up to a
  few hundred lines) or big (many files, a new mechanism, a migration), with lines and files when
  counted or trialled. Never hours or days: nobody can rely on them.
- **Show it on an example.** When the options differ in what someone sees and following that
  difference needs the mechanism, show one small scene with named data ("table People: Alice,
  Bob, Carol; view *In only* hides Carol"): what happens today, then what each option does to
  that scene. A table when the options behave differently per case (options × cases). The
  example may be longer than the rest of the question; the criterion is that the user can
  answer without asking what it means.
- **How often, how bad.** An option that leaves a problem in place (defer, argue, the narrower
  fix) says when the problem hits ("every time X and Y", "only after Z") and the worst outcome
  in each area that applies: data, security, usability, performance. Probe past the example
  the problem came with (the opposite filter, a public link, the second path); say what is
  probed and what is inferred. The recommendation weighs it.
- **Proven or estimated.** Every effect, size and risk an option states is marked by how it is
  known: trialled or probed (with the result), read from the code, or estimated. The
  recommended option is trialled whenever a throwaway trial can settle it.
- Consequence first, plain words: "an empty form loses the draft on Submit", not
  "`validate()` returns early". The technical side (mechanism, `path:line`, code names) is
  offered, not shown; give it on `tech <n>`, unasked only when the question can't be
  understood without it.

**Answers** come as one line: `1 A, 2 B, 3 ok`. `ok` takes the recommendation (alone, for the
whole round); free text is fine; `tech 2` shows that technical side and keeps the round
open. An unclear answer, or one that reverses a recorded decision: say so in one line, ask
again.

**Anchoring guard.** A shown recommendation pulls answers toward it and makes the agreement
log look better than it is. For about one question in five (pick at random), and for every
question when the user says `blind`: shuffle the letters, mark none recommended, take the
answer, then say what you would have recommended. `ok` doesn't apply to a blind question.

**Recording.**
- Interactive: every answer is one `decisions.jsonl` line as the stage protocol says
  (letters as shown), with `"blind": true` when asked blind. An answer that shapes the work
  is also a `decisions.md` block, `By: user`.
- Auto: nobody answers. The decider rule takes the recommended option under
  `$H0/skills/h0-build/references/decisions.md`; each question goes to `questions.md` in the
  stage protocol's shape (same title, options, A recommended), `Answer: A (decider)`. A
  needs-user question (that policy's costly-to-redo kinds, or what the skill's Task stage
  says blocks) gets `blocks: yes` and an empty `Answer:`; finish what doesn't depend on it.
  When undoing it is cheap, that policy's "Keep the run moving" applies (`blocks: provisional`).
