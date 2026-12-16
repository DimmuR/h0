# Roadmap: recipe sharing

IDs follow the recipe sharing plan (S-09 = #3250, S-11 = #3323, S-04 = #3245). #3323
is built as two PRs, S-11a and S-11b. The plan and the tickets are not edited for this
work (user, 2026-10-28); tickets are reshaped later from what the builds show.

Build order (night queue 2026-10-28): S-09 → S-11a → S-11b → S-04. S-11a stacks on S-09,
S-11b on S-11a, S-04 on S-09.

### S-09: Make a recipe public or private, with a Community recipes listing

```yaml
id: S-09
change_id: 3250-make-recipe-public
issue: 3250
outcome: cooks make a recipe public at once (review off behaviour) or private again; everyone browses public recipes
deps: []
stack_parent: null
status: done
est_days: 3
owner: me
```

Make public is instant in this slice; the review setting is read only from S-11b on. Adds
the minimal "Community recipes" listing (#1446 puts it on #3250's checkbox). Risk: the listing
is the biggest part; split it into its own slice later if it turns out big.

### S-11a: Admin Recipes page and rejecting a public recipe

```yaml
id: S-11a
change_id: 3323-admin-reject-recipe
issue: 3323
outcome: site admins see every recipe and its state, reject a public one with a reason, and approve a resubmitted or rejected one
deps: [S-09]
stack_parent: S-09
status: done
est_days: 2
owner: me
```

Minimal page only; #3322 (next week) extends it with tabs, search, preview, print and delete.
Approve and resubmit land here, not in S-11b: a rejected recipe becomes public only through
an approval whatever the setting (#3323), so reject without approve would strand it.

### S-11b: Review of public recipes

```yaml
id: S-11b
change_id: 3323-recipe-review
issue: 3323
outcome: with review on, making public and editing a public recipe wait for a site admin's approval
deps: [S-11a]
stack_parent: S-11a
status: done
est_days: 3
owner: me
```

Adds the setting toggle and what it switches on: make public goes to pending, edits of an
approved recipe go to review while the approved version stays listed, and switching it
off approves pending versions.

### S-04: Share a recipe with a private link

```yaml
id: S-04
change_id: 3245-recipe-private-link
issue: 3245
outcome: cooks share a recipe with signed-in users through a secret, rotatable link
deps: [S-09]
stack_parent: S-09
status: done
est_days: 3
owner: me
```

Optional for the night queue. Takes over "people who opened the private link keep access after
make private" from #3250.

### S-10: Admin Recipes page

```yaml
id: S-10
change_id: 3322-admin-recipes-page
issue: 3322
outcome: site admins search the Recipes page, act on each row from a menu (print, copy link, view, unlist, approve after all, delete), see an In review badge in the sidebar, and open and print any recipe in every state (ADR 004 §2)
deps: [S-11a, S-04]
stack_parent: S-04
status: done
est_days: 2.75
owner: me
```

Extends the S-11a page (#3549) to the admin mockups 12–19, stacked on S-04's branch
`3245-recipe-private-link` (#3611). Hidden tab and Hide action stay with #3324, Reported
with #3325. Risks: admin access in `can_open` is opt-in per single-recipe caller, never in lists or
the permission object; UI must match the mockups; tests lean.

### S-12: Hide a recipe

```yaml
id: S-12
change_id: 3324-hide-recipe
issue: 3324
outcome: site admins hide any recipe with a reason (hidden from all but its cook and admins) and unhide it, which leaves it private
deps: [S-10]
stack_parent: S-10
status: done
est_days: 1.75
owner: me
```

Parity with admin Reject/Unlist (#3549): `hide/` and `unhide/` admin URLs, logged admin
actions, Hidden tab + Hide/Unhide menu items, a hide variant of the reject dialog. Unhide
reuses the make-private effect (unlist + withdraw review). Adds the missing hidden guard in
`set_visibility`. Risks: ADR §3 wording (unhide → private), verb URLs if #3549 gets
pushback. S-23 keeps the cook's ask-for-review.

### S-23: Way back for a hidden recipe

```yaml
id: S-23
change_id: 3666-ask-to-unhide
issue: 3666
outcome: the cook fixes a hidden recipe and saving tells admins (mockup 21); admins see "Edited since hidden" (mockup 23) and keep it hidden or unhide it, which restores the state before the hide on the version they saw (mockup 24)
deps: [S-12]
stack_parent: S-12
status: in-progress
est_days: 1
owner: me
```

Mockup 21/23/24 flow, zero storage: the badge is "latest version newer than `hidden_at`";
Change hide reason moves `hidden_at` (reverses S-12 AC-2). Unhide changes from #3661's
"always private" to restore: unchanged → exactly as before; changed + was listed → latest
listed via `approve_versions`; review-off pending approved as the sweep would. `hide/` and
`unhide/` pin `version_id`. Risks: reverses #3661's PR-body reasoning (answer: badge + pin).

## Changes

- 2026-10-28: roadmap created with the user; #3323 split into S-11a/S-11b (two PRs, one issue);
  the Community recipes listing moved into S-09; private-link access after make private moved
  from #3250 to S-04; switching review off approves pending recipes (user decision).
  Approve and resubmit moved from S-11b to S-11a (needed once reject exists; decided while
  preparing the queue, flagged to the user).
- 2026-10-28: choosing "public" while creating (#1446 decision 6) moved back into S-09 as
  AC-11 (user: it is only the make-public shortcut through the same submit path).
- 2026-11-05: S-10 (#3322) added with the user: stacked on S-04's branch; mockups 12–19
  win except the Review button (user, 2026-11-04); Hidden/Reported tabs moved to #3324/#3325;
  private recipes stay unlisted but admins open them (ADR 004 §2, every state).
- 2026-11-05: S-12 (#3324) added with the user: stacked on S-10; unhide pulled in from S-23
  and always leaves the recipe private (simplest first); hidden guard added to
  `set_visibility`; no "Edit hide reason" UI; a hidden recipe's cook can't print it (mockup 11 overruled).
- 2026-11-11: S-23 (#3666) added with the user: mockup 21/23/24 flow instead of a stored
  ask-to-unhide request (design C dropped, no migration); Unhide restores the state before
  the hide on the pinned latest version (mockup 24), reversing #3661's "always private" in
  this PR (#3661 ships private as the safe interim); re-hide resets `hidden_at`.
- 2026-11-14: statuses synced with GitHub: S-09 #3546, S-11a + S-11b #3549, S-04 #3611, S-10 #3654, S-12 #3661 merged → done; S-23 #3696 open → in-progress.
