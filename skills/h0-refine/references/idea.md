# h0-refine: an idea

Part of `h0-refine/SKILL.md` (shape **idea**), kept here so the skill survives a context compaction. `$H0`, `<ctx>` and `<task>` mean what the skill says.

**Goal.** A big idea leaves this session as a roadmap of parts that are each good enough to
refine next: every part an idea (with what is still missing before its criteria can be
written) or a task, the shared core written down before the parts that depend on it, and one
next step. The user and h0 understand the idea the same way; the user decides, h0 proposes.
Interactive only: the queue never refines an idea (`h0-queue.py add` refuses one).

**Where it is written.** Every step writes as it goes, so a big idea can stop and continue
in another sitting; a rerun (`/h0-refine <work>` or `/h0-refine <T-id>`) reads `feature.md`,
`core.md`, the roadmap and each part's `idea.md` and continues at the first step not done.
Files as `references/write.md` (shape idea) says; `$H0/templates/idea.md` and
`$H0/templates/core.md` give their format.

## Steps

1. **Root or part.** A big idea with no work folder: a new root idea (the work folder id is
   a kebab slug of the idea, unique under `work/` and `archive/`): `work/<id>/feature.md`
   (`kind: feature`) holds the whole, `work/<id>/roadmap.md` every part. A ticket, if there
   is one, is snapshotted as SKILL.md step 1 says. A roadmap entry with `kind: idea`: its
   `idea.md`, its parent's `idea.md` and the root's `feature.md` and `core.md` first.
2. **Shared understanding.** Rounds in the question format until both describe it the same
   way: what it is in practice, for whom, the problems it solves, what is out, size. Facts
   come from the code, the sources and the project's `_h0_context`, never from the user; a
   question names a concrete example from the user's own data or app.
3. **Parts.** Propose the parts; per part: idea or task (can its criteria be written now?),
   its parent, its `owner` (who decides it), a one-line outcome, size, 2-4 lines of scope
   and worries. At most 3 levels
   (root, part, sub-part): a would-be 4th level becomes a sibling one level up or a root
   idea of its own; propose where, the user confirms. Ids from
   `h0-queue.py roadmap <work> --next-id`; check the shape with `h0-queue.py roadmap <work>
   --fix` (no `shape:` line). Each idea part gets its `idea.md` with its "Why an idea" list;
   each task part goes through SKILL.md steps 3-4 now or in a later refine.
4. **Core, the gate.** Two or more parts read or write the same new state: write `core.md`
   now, before the order. In existing code its first step reads the code the core changes
   (`/h0-research` when that takes more than a few reads). h0 fills its Scale (counts from
   the profile or the data, else marked estimate; every action touching many at once) and
   its Design source (the frames per part, what is not drawn); the user corrects. Each
   shared decision names its owner. A question no part in the next batch builds on may stay
   open (recommended then), logged with its owner and the first part that needs it; a
   decision someone else owns gets a short message drafted in `<WORK>/drafts/` with a named
   example, for the user to send before that part. Until the user says the core is settled,
   the parts that build on what is still open are neither ordered nor refined; say which.
5. **ADRs.** A decision that spans parts and needs the team (a data model, a public
   behaviour, a release rule): a draft in the profile's `sources.adr` folder, following its
   README and numbering (status as the README says, e.g. Proposed); direction only: problem,
   options, decision, consequences, no implementation. The user opens the PR; h0 never does.
   No ADR folder: suggest starting one in the repo; `<WORK>/decisions/` only when the user
   declines, never recommended. `core.md` links each ADR; a part's own decisions stay its
   `D-n`.
6. **Cross-cutting concerns, once per idea.** One question listing the profile's concerns
   that apply here (feature flag, migrations, permissions, security, docs, changelog,
   release): which apply and how. Each answer is a line in `feature.md` `concerns:` and in
   the parts it touches, or a part of its own ("before release"). A project-wide answer:
   offer to save it as a lesson so the next idea starts from it.
7. **Order.** `deps:` between the parts that are settled enough; which can start first and
   why (what it unblocks, what the user gets).
8. **Tickets.** The roadmap is the one list of h0 work; tickets are the team's view of it,
   optional per part. Asked once per idea, with **no recommendation** (the team's taste): A one
   ticket listing its items, B an umbrella ticket with some sub-tickets, C a ticket per
   part, D describe your own. Earlier ideas' answers (`tickets:` in other `feature.md`
   files, live or archived) are offered as options, and the profile's `tickets:` default
   (set by a retro) first; none is recommended. The answer
   goes to `feature.md` `tickets:`. Drafts, only for what the answer asks and never for a
   part still at idea level, go to `<WORK>/drafts/` (the umbrella once `core.md` is
   settled, linking the ADR), written from the roadmap, `idea.md`, `task.md` and `core.md`;
   nothing is posted.
9. **Next.** One command: the part to refine next and why (`/h0-refine <T-id>`), or the
   core question the user has to settle first.

## The roadmap and the tickets

The roadmap holds h0's facts about each part (kind, parent, owner, technical `deps:`, size,
status, outcome, scope lines); `idea.md` and `task.md` hold the prose and never repeat them;
`core.md` links each ADR, never copies it. Tickets don't mirror it: a part may have none, a
ticket may cover several parts (each entry's `issue:` links it), and the team may hang
business needs on a ticket that the roadmap doesn't know yet. When such a need reaches h0 (a
client needs an optional part for the release), the entry gets `required_by: <who, why,
date>`, never a technical dep it doesn't have; refine, `roadmap` and the order read it.
Everything a timeline needs (size, deps, `required_by`, the dated `## Changes` lines, each
task's stage dates) is in the roadmap and the tasks, so a timeline is derived, never kept by
hand.

## A part changes shape

- **Idea → task**: when its "Why an idea" list is empty, refine creates the task as usual
  (SKILL.md steps 3-4; the folder is named by the change id), moves `idea.md` beside
  `task.md`, replaces the list with a pointer to `task.md`, and the entry loses `kind: idea`
  and gets its `change_id`.
- **Task → idea**: the task turns out to hide parts or its criteria fall apart: `kind: idea`
  on the entry, the same T-id, `idea.md` with what is missing; the task, if any, is dropped
  with that why.

## Done

Instead of SKILL.md's Done: the work folder, the parts as a short tree (id, idea or task,
one line each), what the core settles or still holds open, ADR drafts and their paths,
concerns, the ticket answer and drafts, then the absolute path of `roadmap.md` in a code
block and the next command.
