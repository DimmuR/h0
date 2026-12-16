# h0-disbelieve-ui: the app as a whole

Part of `h0-disbelieve-ui/SKILL.md` ("The checks", check 3), kept here so the skill stays under its size limit.

3. **The app as a whole**, when a surface is a page or changes the
navigation (a route, a menu, a layout). The rules: the profile's
`ux.conventions`, then `ux.baseline` (default
`$H0/templates/ux-baseline.md`; a `<CTX>` file the profile names there
counts as named by your caller), and `ux.phone`. Findings are labelled
`UX`, consequence first ("the scanner can only be opened by typing its
address"); a design that breaks one of these rules is reported as that
conflict, never as a fidelity Δ to fix.

**Reachable.** From the start screen, click through the menu and the
links (no typed URLs) breadth-first, at most three clicks deep, logging
each page reached and the path to it. A new page not reached: major,
unless the app map's row says `URL only (deliberate: …)`. A new page
reached only through an unrelated screen, or a menu whose active entry
doesn't follow the page: major. Evidence: the click log, a screenshot
of the start screen with its ways out.

**Consistent with its sibling.** The sibling is the existing page of the
same kind (list, detail, form, dashboard) the Surfaces list names, else
the closest one in the app map. Open both at the same width and compare:
container width, heading level and text pattern, where the primary
action sits, the components used for the same job (table, form field,
button, empty state), how numbers and dates are written, the browser tab
title. Evidence: both screenshots and a table aspect | sibling | new.
A difference the user feels (another table, another date format, the
main action elsewhere): major; a smaller difference is minor only when you can
say what it costs the user, else drop it (severity.md).

**States and phone.** On each new or changed page: empty (a fresh
workspace or filter to nothing), loading (throttle the first request to
2s), error (fail it, as in check 2), each with what the user sees. Then
at 375px: `document.documentElement.scrollWidth > innerWidth` (a
horizontal page scroll), the primary action visible without horizontal
scrolling, tap targets of the primary actions under 44px. A missing
empty or error state, or a broken phone layout when `ux.phone` is
`required`: major; `best-effort`: minor; `no`: skip phone. Evidence: one
screenshot per state and width, saved under `<out>/ui/app/`.

**App map.** With `app-map=`: every new page has a row, and its route,
ways in and states match what you saw. A missing or wrong row: minor, with
the corrected values in the finding (the caller sets them through the script). Without
`app-map=`: say "no app map given" and report the ways in you found.
