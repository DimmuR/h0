# h0-refine: Approach

Part of `h0-refine/SKILL.md` ("Approach"), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

Gather the facts first; they are never asked:

- **Closest existing feature**: the one in the code that solves the same shape of problem
  (a secret link → public view sharing; an owner-only list → an existing filtered
  listing). Read its mechanism in the code and cite it (`path:line`): where the secret
  or state lives, the URL, the models. A "works like X" without a citation is a guess;
  don't use it. Run `/h0-research` when finding it takes more than a few reads.
- **Likely pushback**: `<ctx>/project/review-rules/` (its `README.md` routes to the
  topics, `maintainers.md` holds reviewers' patterns with threads), `<ctx>/project/lessons.md`,
  and review threads in the snapshotted PRs.
- **Design**: when a criterion is user-visible and the ticket, epic or feature names a
  design (a Figma link), check you can read it: the Figma tool when the profile's
  `tools_allowed` lists `figma`, else local exports. Neither:
  ask the user for the exports' path and record it in `feature.md` Overrides (`design:`,
  with which frame covers which screen when the user knows). A UI task whose design
  can't be read is not ready for the build. A design is a requirement to validate, not the
  source of truth ([Screens](../SKILL.md#screens)).

Then ask every decision of the costly-to-redo kinds the decision policy lists
(`$H0/skills/h0-build/references/decisions.md`, rule 3: a new model, table, field or
migration; a new URL, endpoint or response shape; a new global mechanism; a way of
differing from the closest feature; a criterion whose strictness alone drives a big part
of the code) that the task makes.

Two features each covering half of it are not a closest feature: pick the one that needs
the least new machinery for the whole task, and list what it lacks. Never pick it because
it fits the ADR or the criteria; those are what the approach question tests.

**Open with parity.** The first approach question puts the whole task as the closest
feature would do it, as one option: data, URL, where state lives, UI, and the list of
criteria (and ADR lines) it breaks, each with what it breaks. The other options are
departures from it, each naming what it adds over parity and which criterion it is for.
Smaller questions (field names, error codes) come after, inside the chosen approach.

Each question, in the question format, written for someone who hasn't read the code:

- the options in plain words: what the user sees, what is stored, what is new;
- per option, the size of the **whole task** if built that way (production lines),
  next to a merged change of similar shape (`git log --stat` of the closest feature's
  commits or a recent PR in the same area; cite it), and what undoing it later costs (a
  migration, a released URL). Not the size of one piece of it;
- the likely pushback: who, what, the rule or thread it comes from, and how likely
  (high / medium / low). A new table, migration or global mechanism that the closest
  feature doesn't need is **high**, whatever the ADR says. The closest feature's own
  mechanism repeated for this resource (its kind of field, URL, storage, request
  handling) is parity, not new: rate it **low** unless a review rule or thread objects to
  that mechanism itself;
- the recommendation: parity, unless parity breaks the decision policy's rule 1 (a recorded
  decision: an ADR line, an `Answer:`) or rule 2 (security, tenant isolation, data safety,
  correctness; `$H0/skills/h0-build/references/decisions.md`). Then A is the cheapest option
  that holds them and its `Recommended:` line names what parity breaks; parity stays an
  option, labelled as such. Otherwise a criterion or ADR line that only a departure meets
  doesn't make the departure the recommendation. It becomes the question: "keep AC-n
  (costs <size>, <pushback>) or relax it to parity?", with the relaxed wording ready.
  Criteria written before the approach was known often assume one; say so when it is
  likely. A relaxed criterion is rewritten in `AC-n` with the user's choice.

Criteria that assume a mechanism ("people who used the link" assumes a stored record of
them) are settled with the approach, not before it: in round 1, mark them `depends on
approach` instead of rewording them.

The answers go into `task.md` under `## Approach constraints` (step 4). The build ranks
them above ADR and ticket wording, and stops for the user when it meets a costly decision
they don't settle.
