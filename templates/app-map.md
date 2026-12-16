# App map and behaviour spec

Two kinds of project knowledge about the app as a whole, kept so each task doesn't start from
zero:

- **The app map**: which screens the app has and how a person gets to each. Without it
  every UI task builds its screen well and alone, and the app drifts: pages a user can open
  only by typing their URL, three ways to show a list, no menu once there are five pages.
- **The behaviour spec**: how each area of the app behaves now, one rule per behaviour,
  folded in from each merged task's criteria. Without it the next task's refine and review
  learn the current behaviour from old task folders, or not at all.

**Where:** `<CTX>/project/app-map.yaml` and `<CTX>/project/behaviour/<area>.yaml`. Both are
read and changed only through the script, never by editing the files:

    AM="python3 -I $H0/scripts/h0-appmap.py --ctx $CTX"

It keeps every row in one shape, takes a lock so two tasks never overwrite each other, works
out the gaps itself, and turns a merged task's rows into base rows. `$AM check` validates both.

## Who uses them

| stage | app map (UI tasks only) | behaviour spec |
| --- | --- | --- |
| refine | builds it when missing (below); asks where each new screen lives and how it is reached | reads the rules of the areas the issue touches: what is true now, so a criterion that changes it says `was: …` |
| plan | `## Screens` lists the rows the change adds or changes; the closest existing screen comes from it | `## Sources` names the rules the change keeps or changes |
| plan-check | fails a plan whose new screen has no way in, or whose rows skip states | a criterion that contradicts a rule without saying `was:` is a finding |
| implement | the phase that builds a screen or a way to it sets its rows | none |
| self-check | the UI pass checks the real app against the map; the merge step sets this task's rows to what it saw | project-review: a change that breaks a rule its criteria don't mention is a finding |
| handover | lists the task's screens and gaps | none |
| merged | rows become base (automatic) | the task's criteria are folded in as rules (`/h0-hub` merged) |

A backend-only task never opens the app map (a task touches the UI when it changes a path under
the profile's `paths.frontend`, or has a criterion about what someone sees on a screen).

## Reading

- `$AM show`: the header, a table of every screen, the gaps. `--task <id>`: only the rows
  that task adds or changes, and its gaps. `--area <a>`: one area. `--full`: each screen's
  purpose, sources and notes too. `--out <file>`: written to a file (the UI pass takes
  `app-map=<file>`).
- `$AM get <screen>`: one screen as YAML.
- `$AM rules [--area <a>]`: the behaviour spec, readable. `$AM areas`: the areas with counts.

## The app map

Header: `$AM header --by <task|refresh> [--base <sha>] [--start …] [--navigation …] [--layouts …] [--notes …]`.
`base` is the default-base sha the rows were checked against; `start` the start screen and
what a user sees first; `navigation` where the menu lives (`path:line`; "none: only the
header's home link" when there is none); `layouts` each layout a page renders in.

A screen: `$AM set <id> --by <task|base> --json '{…}'`. The id is the screen's name in
lowercase words with dashes (`admin-users`). A new screen set by a task is `since:
<task>`; setting an existing one records the task in `touched_by` and what it replaces in
`undo`. `states` and
`state_notes` merge per key; any other field replaces; a field set to `null` goes. Fields:

| field | what |
| --- | --- |
| `name` | the name a user would use, in the app's language. One screen per page a person can land on (a route or a top-level view); dialogs and tabs are not screens unless they have their own URL |
| `route` | the URL pattern |
| `purpose` | what someone comes here to do, one line |
| `reached_by` | every way in, a list: `start screen`, `menu: <entry>`, `link from <screen> (<label>)`, `redirect from <screen or action>`, `after <action>`. Empty means only by its URL |
| `deliberate` | why a screen with no way in is meant to be that way, and who decided (an admin tool, a link sent by email). Check `git log -S'<route>'` first: only a commit, a ticket or a decision makes it deliberate |
| `who` | the actors that may open it (roles, signed out, a feature flag), and what the others get (hidden entry, 404, redirect) |
| `states` | `empty`, `loading`, `error`, `phone` (375px wide), each `ok` (handled, seen in the code or a screenshot), `na` (nothing loads asynchronously), `unknown` (not checked), `broken` (seen failing) or `partial`. Never `ok` from a guess |
| `state_notes` | one short note per state: what was seen, where (`404 via createError`, `390 px, run …`) |
| `source` | the route's `path:line` and the screen's main files, so a refresh can tell which rows a diff touches |
| `area` | the behaviour area the screen belongs to |
| `notes` | anything else short; long explanations belong in the task, not here |

Keep each value to a line or two: the map is read by every UI stage.

**Gaps** are worked out, not written: a screen with no way in and no `deliberate`, a
`broken` state, an `unknown` state on a screen a task is changing, a screen two tasks change.
What the rows can't show goes in with `$AM gap add "<text>" --by <task|base>` (`gap remove
<n>` when it's fixed). A gap is a finding; the stage that finds it raises it (refine and plan
as a question, the UI pass as a finding), never fixes it silently outside its scope.

### Building it (first need)

The first UI task that finds no map builds it before anything reads it. Facts only, read
from the code on the default base, nothing asked, each screen with `--by base`:

1. **Routes.** Where the pages are declared, under the profile's `paths.frontend`: a router
   module (`router.ex`, `urls.py`, `routes.rb`), a routes table (`createBrowserRouter`,
   `<Route>`, Vue Router's `routes:`, Angular's `Routes`), or file-based pages (`pages/`,
   `app/**/page.*`, `routes/`). One screen per page a browser can open; skip API, asset,
   webhook and health routes. The guard each route sits behind (a pipeline, `on_mount`,
   middleware, a route meta) gives `who`.
2. **Layouts and navigation.** The layout each page renders in and the menu inside it
   (header links, sidebar, tabs, a nav component). Each entry is a `menu: <entry>` way in.
3. **Links.** Per page, the calls that lead to another page (`href=`, `<Link>`,
   `<router-link>`, `router.push`, `redirect`, `push_navigate`, `url_for`/`reverse`) with their
   label: a `link from <screen> (<label>)` or `after <action>` on the target.
4. **States.** Each page's template and data loading: a branch for no rows (empty), a pending
   or skeleton state (loading), what happens when a load or an action fails (error),
   responsive classes on its main layout (phone). Unsure is `unknown`.
5. **Header.** `--base` the default base sha (`git rev-parse <default_base>`), the start
   screen (the root route, or where it redirects), navigation, layouts.

Then one line in the run's `notes`: "app map built: N screens, M gaps". A project with no
frontend paths has no map; say so and skip.

### Keeping it current

- **Read** at the start of a UI stage. When `base` is behind the default base:
  `git diff --stat <base> <default_base> -- <paths.frontend>`, re-check only the screens whose
  `source` files changed (`--by base`), add pages that appeared, then `$AM header --base <sha>
  --by refresh`. A task that was abandoned: `h0-task.py drop` runs `$AM drop <task>`: its rows
  go and the fields it changed on other rows get back what they had before it (kept in the
  map's `undo` list until the task is merged or dropped).
- **Implement**: the phase that adds a page, a menu entry or a link sets those screens
  (`--by <task id>`) in the same phase.
- **Self-check**: the review's merge step sets this task's screens to what the UI pass saw
  (route, ways in, states) and records the difference as a finding when the code, not the
  map, is wrong.
- **Merged**: `h0-task.py gh <id> merged` turns the task's rows into base rows and clears its
  touches (`$AM merged <id>` by hand).

## The behaviour spec

Rules come only from h0 tasks' agreed criteria, folded at merged: never inferred from code,
tests or other people's PRs, so every rule was agreed and checked. Coverage is therefore
partial: an area with no rules is unknown, not "no promises"; a reader says so ("no rules for
this area: checked from the code only") and never treats silence as nothing to break.

One file per area of the app (`notebooks`, `sign-in`, `portfolio`): a feature area as the
user sees it, not a code module. A rule is one behaviour a user or a caller can observe, as
it is now, in one or two sentences: "A signed-in user with the `new_dashboard` flag sees the
new dashboard; everyone else sees the old page." Not the implementation, not a plan.

    $AM rule add <area> --now "<behaviour>" --task <id> [--ac AC-3] [--was "<before>"] [--replaces <rule id>] [--title "<area title>"]
    $AM rule remove <rule id> --task <id> --why "<what made it untrue>"

Each rule gets an id (`notebooks-4`), `since` (the task and date) and `ac` (where it came
from). `--replaces` removes the old rule and keeps its text as `was`.

**At merged** (`/h0-hub` merged, step "fold the behaviour"): read the task's acceptance
criteria and its decisions; for each criterion that is a lasting behaviour (not a one-off
migration, a test, a refactor), find its area (`$AM areas`; a new area when none fits), and
add it: `--replaces` when it changes an existing rule, `rule remove` when the task removed a
behaviour. Say what was folded in one line per area. A task with no lasting behaviour
(a refactor, CI) folds nothing.
