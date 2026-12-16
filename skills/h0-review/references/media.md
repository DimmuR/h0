# Media for review comments (PR mode)

Goal: the PR author sees the problem without asking "where does this show?". Decide it yourself,
once the report's rows are final; nobody asks for it.

**Make one when** a patch or decision-needed row is something a person sees in the app (wrong
data on a page, a broken layout, a flow that ends wrong, a leak shown in the UI), whenever a
screenshot can be taken: text can point the reader to a different conclusion, a screenshot
or video shows exactly what happens. **Skip** only rows whose evidence is an API request and answer (the
log is the proof) or that nothing on screen shows.

**Which:** a screenshot when one state shows it (crop to the wrong part, the actor visible); a
video when it takes steps or time (a sequence, a race, a flow): one story per clip, at most
30 s, at most 3 videos per review (screenshots have no cap).

**How:** the same actor, data and steps as the row's evidence, ending on the wrong result on
screen. A stack: take a slot (`references/resources.md`), start it from the `-ui` worktree at
head, release the slot after. Record and take screenshots with the h0 recorder
(`$H0/skills/h0-video/SKILL.md`, its **On screen** rule included: the data in a posted comment reads
like a real person's work, never tool or test names). Two tries that don't show the problem: drop that clip.

**Where:** `OUT/media/<row id>-<slug>.png|mp4`. The row's evidence names the file, and under
that comment in `pr-comments.md` add `Attach: media/<file>` (GitHub takes it only by dragging
it into the comment; h0 never uploads). `Attach:` lines are for the user: a review built for the API
(`review.json`) leaves them out of the comment bodies and lists the files to add by hand. Not made (no stack, UI pass skipped, two failed
tries): one report line, `media: not made (<reason>)`.

Budget: about 10 minutes of machine time for all media of one review.
