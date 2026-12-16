---
name: h0-video
description: "h0: record videos and screenshots of the running app (gliding cursor, login off camera, realistic seeded data, 2x mp4) for proofs, reviews, bug repros and PRs. Use when asked to record a demo or PR video, or take screenshots of the app."
argument-hint: "[what to show] [account=email] [out=folder] [speed=2]"
---

# h0-video

<!-- h0:load preamble -->
## h0 context (run first)

This skill is part of h0. Its shared rules live in files, so they survive a context
compaction (a re-attached skill is cut short; these files are not):

1. `H0=$(cd -P "<this skill's base directory>/../.." && pwd)`. The base directory is given
   when the skill loads; if you were pointed at this file instead, it is the file's folder.
2. **Read in full now, and again after every context compaction** (a summary does not keep
   them), then follow them as if they were written here:
   - `$H0/templates/preamble.md`: loading the project (`h0-ctx.sh`), writing for the user, shell rules.
3. Always, even before those reads: nothing leaves the machine unless the user's current
   message asks for it (no push, PR, issue or comment); never `cat` an `.env*` file; a
   denied tool call means skip that step and say so, never get the same effect another way;
   project knowledge is written under `_h0_context`, never into the repository; the project's
   code runs in a worktree or a throwaway copy, never in the main checkout (it leaves build
   files there); what the user reads is in the profile's `language`, consequence first.
<!-- /h0:load -->

**Goal.** A video or screenshot that shows one story calmly, so a reviewer sees what the
change does without asking. It worked when someone who never heard of h0 watches it and
reads it as a person using the product.

**On screen.** Everything on screen should read like a real person's work in that product:
names, texts and numbers a user of this product would type, fitting the feature (a team's
"Customer feedback" table with "Ana Kowalska" and "Spring campaign", not "h0 page", "test
row 1", "proof recorded", "Lorem ipsum" or an id). It holds for videos and screenshots, for
data seeded now and data reused from earlier (the acceptance checks name theirs after the
run, so rename what the camera will see). The recorder reads the visible text at every
pause, screenshot and the last frame, and a take or screenshot that shows tool or test
words fails with the words it found. `V.config({ allow: [...] })` is only for text the
product itself shows (a sample notebook literally called "Proof of purchase"), never for seeded data.

Generic helpers are in `$H0/scripts/video/`; logging in and seeding the project's data use
the project's helper library (`$H0/templates/helpers.md`):

| File | Use |
| --- | --- |
| `preflight.sh <web> <api\|-> <node_path> [chrome]` | Chrome, ffmpeg (and Playwright's wrapper), Playwright, jq, the stack answering. |
| `lib.js` | `config`, `authState`, `start`, `open`, `glide`, `tap`, `type`, `pause`, `shot`, `finish`, `log`, `checkScreen`. |
| `api-token.sh <token-url> <email> <password>` | A token for seeding through the product's API. |
| `convert.sh in.webm out.mp4 [speed=2] [trim=2]` | mp4 at speed plus `-1x.mp4`, first seconds cut. |
| `frames.sh video dir [n=8]` | Evenly spaced stills and the last frame, to check a take. |
| `ffmpeg-wrapper.sh` | Stand-in for Playwright's bundled ffmpeg where it segfaults. |

Worked example (a PR in a web app with a REST API): `references/example-flow.js`, `references/example-seed.sh`.

## 1. What to show

From the caller (a stage names the flows and the output folder), the session (branch,
acceptance criteria, what was just built) or the arguments. Ask only for what is missing and
can't be found: the feature or page, the steps, the account, the data it needs. Write the
story in 2-4 steps before coding ("open X from the list, do Y in its detail view, see it back
on the list"). One combined take unless asked for more.

## 2. Setup

The profile's `browser` lines: `node_path` (Playwright), `executable` (Chrome), `hide_selectors`
(dev overlays), optional `login` (`path`, `email`, `password` selectors; default `/login` and
the email and password inputs). The stack: the caller's `FE`/`BE`, else the task's
(`h0-resources.py ensure <id> --stack`), else ask the user; never stop or restart a stack you
didn't start. Record against the code being shown: the stack runs from that branch or worktree.

```bash
"$H0/scripts/video/preflight.sh" "$FE" "$BE" <browser.node_path> <browser.executable>
```

Fix every FAIL. Output folder: the caller's (`TASK_DIR/proof/`, a review's `OUT/media/`),
else `<CTX>/media/<pr-or-change>/`. Layout: `scripts/seed.sh`, `scripts/flow.js`, `raw/*.webm`,
`frames/`, `*.mp4`.

## 3. Account and data

- The profile's `accounts`: the one meant for demos, else a non-admin; the admin only when
  the story needs one. Never a real or personal account.
- Seed through the product's API or UI as that account (`api-token.sh` with its login
  endpoint, then `curl` + `jq`; never the database), in `scripts/seed.sh`. Wait for jobs to
  finish. Names, descriptions and rows follow **On screen**; the data is what the viewer reads.
- A flow that deletes or changes data reseeds before every take.

## 4. Selectors

Read the components the change touched, or probe without recording
(`V.start({ record: false, state })` then `V.shot(page, 'probe')`) and look at the image.
Prefer `:visible` locators where the app keeps hidden copies of menus and modals.

## 5. The flow

`scripts/flow.js`, from `references/example-flow.js`:

```js
const V = require(process.env.H0 + '/scripts/video/lib.js')
V.config({ out: __dirname + '/..', web: FE, api: BE, chrome: EXECUTABLE, hide: HIDE_SELECTORS })
const state = await V.authState(email, password)   // off camera
const s = await V.start({ state, watch: '/api/<feature>' })
await V.open(s.page, '/dashboard')                 // calm start, cursor centred
await V.tap(s.page, locator)                       // every click: glide + visible press
await V.type(s.page, input, 'Spring campaign')     // readable pace, natural text
await V.pause(s.page, 2000)                        // let the result sink in
V.log('state', ...)                                // log what proves the story happened
await V.finish(s, '<name>')                        // -> raw/<name>.webm, fails on unnatural text, keeps no new file
```

Style:
- The cursor is the recorder's arrow and always glides to its target (`tap`, `glide`); never
  `locator.click()` in a take.
- No login on camera: `authState`, then `start({ state })`.
- Start on a calm page for ~1.5 s; pause ~1.5-2.5 s after each visible change and before a
  confirm click; hover an item before acting on it when it helps the eye.
- One story in a logical order, no dead time, no errors or devtools on screen.

**Screenshots** go through the same recorder, also when no video is made:
`V.start({ record: false, viewport })`, then `V.shot(page, name, { file, fullPage })` (375 px
wide for phone shots). A screenshot showing tool or test words throws and is not saved.

## 6. Record, convert, check

```bash
cd <out> && scripts/seed.sh
H0="$H0" NODE_PATH=<browser.node_path> node scripts/flow.js
"$H0/scripts/video/convert.sh" raw/<name>.webm <name>.mp4 2
"$H0/scripts/video/frames.sh" <name>.mp4 frames/<name> 8
```

Read the stills before showing anything: the arrow is visible and points at what is clicked,
the end state is right (and in the flow's log), no error toast, no blank start (raise `trim`),
text readable, every name natural. Re-record on any miss; a re-take moves the previous mp4
to `<name>.old.mp4` first. Name files after the flow (`delete-from-your-templates.mp4`).

## 7. Hand over

The 2x mp4 path (and the 1x copy), its length and size, and a caption: one or two sentences
naming what is clicked and the state it ends in. A stage records the same in its own file
(`proof.md`, the review report). Run on its own (no task stage, no review): put the video on
the project's artifacts (preamble rule 13): `python3 -I "$H0/scripts/h0-artifacts.py" --ctx "$CTX" add
--kind video --title "<what it shows>" --summary "<the caption>" --entry <the 2x mp4> --file <the 1x copy>
--skill h0-video`. A task's proof video or a review's media stays with them.

## 8. Upload (only when the user says so)

Uploading changes a live PR body: prepare it and stop. A request to record, or approving the
video, is not a go.

1. `gh pr view <N> --json body -q .body > <out>/body-before.md`.
2. `<out>/body.md`: the live body with the caption and an `![](./<name>.mp4)` line where the
   video goes; replacing a video swaps only its `https://github.com/user-attachments/assets/...`
   line. Keep the mp4 next to `body.md`.
3. Show the `diff -u body-before.md body.md`, the mp4, its length and size, and the command,
   not run: `cd <out> && gh pr edit <N> --body-file body.md --attach ./<name>.mp4`
   (`--attach` needs gh ≥ 2.103; one per video).
4. On the go: fetch the body again; changed since `body-before.md` → rebuild and show the diff
   again; else run it, then `gh pr view <N> --json body -q .body | grep user-attachments`
   and give the new asset URL.

Older gh or a failing `pr edit`: say so and leave the upload to the user (dragging the file
into the PR body); never upload another way.

## Gotchas

- Headless video has no real cursor: the arrow is drawn by `lib.js` and follows
  `page.mouse`, so only mouse moves show.
- Playwright's bundled ffmpeg can segfault: preflight prints the wrapper fix (it also raises
  the bitrate).
- The first ~2 s of a recording are a blank page: `convert.sh` cuts them.
- A take needs a long Bash timeout (2-5 min).
