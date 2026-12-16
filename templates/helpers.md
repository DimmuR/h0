# Project helpers (h0)

Scripts that drive the app (acceptance checks, the UI pass, videos, proof, inspection) share
one library per project: `<ctx>/project/helpers/`. `README.md` is its index (one line per
helper: what it does, inputs, an example), `app.mjs` the helpers, `selftest.mjs` runs each
once against a stack. General browser code (launch, screenshot, the drawn cursor) is h0's
recorder, `$H0/scripts/video/lib.js`; the project library builds on it.

- **Read the index before writing a script**, and import what fits
  (`import * as app from '<ctx>/project/helpers/app.mjs'`). A run folder holds the run's
  own steps, never a copy of a helper.
- **Missing helper**: add it to `app.mjs` with its index line and a selftest line, in this
  run. No library yet: this run creates it, same shape.
- **Broken helper** (the app changed, a selector moved): fix it in the library in this run
  and rerun `selftest.mjs`; never work around it in the run folder. The next run gets the fix.
- A locked acceptance check keeps the helpers it was locked with until a wrong check is
  corrected (`templates/acceptance-checks.md` "A wrong check"); then it imports the library.

A task stage's done check fails while its run folder, `proof/` or `checks/` defines a shared
helper itself (a wrapper that calls the library's one is fine); outside a task stage (a PR
review's UI pass), `python3 -I "$H0/scripts/h0-helpers.py" check "$CTX" <out>` before
returning, exit 1 names each one to move. `… audit "$CTX"` counts helpers defined in run folders
instead (the number should stay at zero), `unused` lists helpers no run imported for 30
days, `selftest` runs the library against a stack. The retro shows all three.
