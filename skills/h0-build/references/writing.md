# Writing for people

Everything h0 writes for a person follows this: `handover.md`, `pr-draft.md`,
`replies.md`, `questions.md`, `findings.md`, the queue's run summary, outbox notes, and the
closing message of an interactive skill. Files only agents read (`task.json`, prompts,
ledgers, logs) don't need it.

The model is a PR description where a reader gets the point from the first line, and
every section answers one question they would ask.

## The reader

Someone smart who did not follow the work: a reviewer, a product owner, you next week.
They scan before they read. Write so the first line of each section is enough to decide
whether to read the rest.

## Shape

- **Lead with the answer.** The first sentence says what this is or what happened, in
  plain words ("This PR adds 'Copy to workspace': pick a workspace, and the app copies the
  notebook into it."). Status facts (ticket, flag, migration) go in one line above it.
- **Headings are the reader's questions**: "What the user does", "Who can copy which
  version", "Worth checking by hand". Not "Overview", "Details", "Implementation".
- **Pick the form the content has:**
  - a flow, a sequence, steps that branch → a diagram (mermaid flowchart or
    sequenceDiagram);
  - who × what, before × after, case × result → a table;
  - parallel facts → bullets starting with a **bold label:** then one or two sentences;
  - things to check in order → a numbered list, each item a **bold claim.** plus the
    why, with the code name in parentheses at the end (`(prepare_values)`);
  - one fact → a sentence.
- **Short everything.** Short sentences and paragraphs; a section that runs past a screen is split or cut.
- **Videos and screenshots** get a caption that says what they show and what to notice
  ("Collapse the sidebar mid-copy: the progress moves to a toast").

## Words

- **The user's words first, code names second.** "The copy runs in the background",
  then `(CopyNotebookJob)` if a reviewer needs it.
- **Concrete over abstract:** numbers, names, what is seen on screen, the error the user
  gets. "Gets the same 404 as for an unknown id", not "access is restricted".
- **No internal ids for outsiders.** D-ids, F-ids, run ids and file paths under
  `_h0_context` stay in h0's own files. Outside, say the reason ("the archive is built on
  first download, so nothing is stored that may never be used").
- **Say what changed and why it matters**, not how hard it was or what was tried first.
- **No filler:** no "this document describes", no recap at the end, no "it is important
  to note".
- **Uncertain is fine, vague is not:** "not tested with S3 storage" beats "may need more
  testing".

## Check before handing over

1. Does the first line say what this is?
2. Would a reader who stops after the first section know enough to act?
3. Is there a paragraph that should be a table, list or diagram?
4. Is there any sentence a reader outside h0 can't understand (ids, h0 terms, jargon)?
5. Can a section go without losing anything the reader needs?
