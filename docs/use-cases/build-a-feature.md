# Build a feature

This page takes a bigger change, an epic or an idea you can only describe in words, from a
first conversation to merged parts. Use it when the work is too big for one PR: h0 cuts it
into tasks on a roadmap, you see screens before they are built, and each task is built,
reviewed and handed over on its own.

You need a project set up with `/h0-init` ([getting started](../getting-started.md)). A single
task follows the same build and review steps as [fixing a bug](fix-a-bug.md); this page covers
what is different for a feature.

## 1. Refine the whole first

```text
/h0-refine 380                                       # an epic issue
/h0-refine "members can share notebooks"            # or an idea in words, no ticket needed
```

Refine settles the shape with you. The test is whether the acceptance criteria can be written
now: no, it is an **idea**; yes, it is a task, either on its own or as a part of a feature.
For an idea, refine works with you until you both describe it the same way, then:

1. **Parts.** It proposes the parts, each an idea (with what is still missing) or a task, with
   an owner, a one-line outcome, a size (small, medium, big) and its worries. At most three
   levels deep.
2. **Core.** When two or more parts read or write the same new state, the shared decisions go
   into `core.md` first. Parts that build on what is still open there are neither ordered nor
   refined until you say the core is settled.
3. **ADRs.** A decision that spans parts and needs the team is drafted in your repo's ADR
   folder. You open that PR; h0 never does.
4. **Concerns, once.** Feature flag, migrations, permissions, docs, changelog, release: which
   apply and how.
5. **Order.** Dependencies between parts, and which can start first.
6. **Tickets.** Asked once, with no recommendation, since it is your team's taste: one ticket,
   an umbrella with sub-tickets, a ticket per part, or your own way. Drafts go to `drafts/`;
   nothing is posted.

Every step is written as it goes, so you can stop and continue later with
`/h0-refine <work id>` or `/h0-refine T-03`. It ends with one next command.

What you get under `<project>/_h0_context/work/<work id>/`:

```text
feature.md      the whole: purpose, concerns, the ticket answer
roadmap.md      one entry per part, the list of h0 work for this feature
core.md         shared decisions and who owns each
glossary.md     the feature's own terms
sources/        snapshots of the tickets
drafts/         ticket and message drafts, never posted
tasks/T-03/idea.md          a part that is still an idea
tasks/<change id>/task.md   a part that is a task
```

A roadmap entry looks like this (example):

````markdown
### T-02: Share a notebook with the workspace

```yaml
id: T-02
parent: T-01
change_id: 402-share-notebook
deps: [T-01]
status: todo
size: medium
story: Members find shared notebooks in the notebook list, ready to use.
```
````

## 2. Refine each part

```text
/h0-refine T-02
```

The same rounds as for any task: criteria (`AC-1…`), approach decisions that are costly to
redo, and one runnable check per criterion, locked when refine ends. Every change task gets
the lean lane. A part that adds or changes a screen also gets a `## Screens` section: one line
per screen with how a person reaches it.

## 3. See the screens before they are built

```text
/h0-prototype T-02
```

Or "prototype T-02" in `/h0-hub`, or `/h0-prototype` with words when there is no task yet.
It first says the one question the prototype answers, then shows one of:

- 2-3 variants that differ in structure, in your running app, in the task's worktree on a
  `proto/<id>` branch, with real data and a small switcher (keys 1-3) on the page;
- one local HTML walkthrough, when the question is whether a rule or a model feels right.

You pick, combine ("B with A's menu") or change, round after round. When it is settled it
writes `design/design.md` with screenshots (desktop and 375px wide), adds `## Screens` lines
marked `by user, prototype` and the decisions to the task. From then on the build and the
reviews hold the code to what you chose; anything added, removed or moved on it comes back to
you as a question. Prototype code stays on the `proto/` branch. It is local only: localhost
and local files, never published, and never run from the queue.

## 4. Build the tasks one by one

```text
/h0-build T-02          # with you
```

Or "queue T-02" in `/h0-hub` to run it unattended (see [run overnight](run-overnight.md)). A
roadmap entry with no `change_id` yet gets one from its outcome, written back to the roadmap.
A task that waits for another is built after it; work that must sit on an unmerged branch
takes `parent=<PR or branch>`.

Each task runs refine, build, the review loop and the handover, as in [fixing a
bug](fix-a-bug.md). You post each PR yourself.

## 5. The full lane, only when you ask

Say "plan it first" or "full lane" for a task. h0 never picks it for risk or size. The task's
ladder becomes:

| Stage | What it does |
| --- | --- |
| plan (`/h0-plan`) | research, rounds of questions, a pre-mortem, test seams, then a phased `plan.md` |
| plan-check (`/h0-plan-review`) | every criterion and risk has a test, every promise a phase, the plan fits the decisions and the code |
| implement, one stage per phase | `/h0-implement <task> phase N`, one commit per phase, checkpoint reviews where the plan marks them |
| self-check | the review loop; its last round adds a duplication sweep and a test audit |
| proof | the locked checks on a running stack, plus screenshots and videos in `proof/` |
| pr-draft | `pr-draft.md`, starting with `Closes #<issue>` |
| handover | as in the lean lane |

## 6. Follow the roadmap

In `/h0-hub`:

| You say | What happens |
| --- | --- |
| "roadmap" | every feature: what waits on you, what can start next, what waits for what |
| "roadmap" plus a feature's name | that feature's entries with their live state ("PR #402 in review") |
| "T-02 merged" | checks the merge, closes the task, frees its worktree and database |
| "wrap up \<feature\>" | parked items, what the tracker still holds open, the screens' look, unfinished parts |

The roadmap page (`roadmap.html` in the work folder) comes from
`h0-queue.py roadmap <work> --map`; it stays local unless you ask to publish it.

When a task merges, h0 also updates what it knows about your app: the screens the task added
to the app map become part of the base map, and each lasting behaviour from its criteria is
folded into the behaviour spec for its area (`h0-appmap.py rules` shows it). Later refines
read it, so a criterion that changes how an area behaves says what it was before.

## 7. Wrap up

"wrap up \<feature\>" walks you through what would otherwise be lost: notes you parked,
tracker items still open, a look at the feature's screens as a whole (`/h0-inspect <feature>
lenses=ui`), and every part not done (move it, give it its own work folder, keep it for later,
drop it, or archive it). There is no recommendation on unfinished parts: they are the owner's
call. It writes `wrap-up.md` and asks last whether to archive the work folder. Nothing is
written to the tracker.
