# UX baseline (h0's default)

What a person expects from a good, efficient tool, for screens nobody designed in detail.
Read only for tasks that touch the UI. Each rule: what to do → what the user gets, or
loses without it. The tags name the usability heuristic it comes from (Nielsen's ten:
H1 status visible, H2 the user's words, H3 control and undo, H4 consistency, H5 error
prevention, H6 recognition over recall, H7 efficiency, H8 minimal, H9 error recovery;
WCAG 2.2 AA for keyboard and labels). Colours, themes, fonts and branding are out of scope.

## Which rule wins

1. The project's own conventions: the profile's `ux.conventions`, the review rules
   (`<CTX>/project/review-rules/`), maintainers' review comments, the lessons.
2. The feature's design sources and strict UI requirements, **validated** (below).
3. The closest existing screen of the same kind (the sibling): match it.
4. This baseline.

**Designs are requirements to validate, not the source of truth.** A Figma frame or a
strict UI requirement is followed, unless it is inconsistent with the rest of the app,
contradicts itself, or is plainly bad UX (a rule below broken with a consequence a user
would feel). Then it is raised as a question in the shared question format, consequence
first, the recommendation first: never silently deviate, never blindly copy.

## Navigation and where new screens go

- Every screen is reachable by clicking from the start screen → nobody has to know a URL
  (H6). A page with no way in is a finding unless the app map says it is deliberate.
- A new top-level task (a thing people come to the app to do) gets a menu entry; a screen
  about one thing (an entity's detail, its settings) is linked from where that thing is
  listed → people find it where they would look (H4, H6).
- No menu and a third top-level screen arriving → propose one (a question, not a silent
  add) → the start page stops being a list of links.
- The current place is visible: the active menu entry, a page heading that matches the
  entry, the browser tab title → people know where they are (H1).
- Every sub-screen has a way back that is not the browser's Back (a back link or
  breadcrumb) → no dead ends (H3).
- The URL holds what the user chose (selected item, tab, filters, page) → reload, Back
  and a shared link land on the same view (H3, H7).
- Changing the start screen is a product decision: asked, never a side effect.

## Consistency with the rest of the app

- Match the sibling screen: same layout and width, heading level, where the primary
  action sits, the same components for the same job → the app feels like one tool (H4).
- One name per thing across screens, menus, buttons and messages, in the app's language
  → people don't wonder whether two words mean two things (H2, H4).
- Numbers, dates, money and units in the format the app already uses (decimal separator,
  currency position, time zone) → values compare at a glance (H4).
- No new pattern (a second kind of table, a new modal style) where one exists; a reason
  in the plan if a new one is needed (H4).

## Lists, detail, forms

- A list says how many there are, and sorts by what people scan for first; past about
  50 rows it pages or filters → the list stays usable as data grows (H7, H8).
- A row leads to its detail by clicking its name; row actions sit in the same place on
  every list (H4, H6).
- A form has visible labels (not placeholder-only), marks required fields, and keeps what
  was typed when it fails → nobody retypes a form (H5, H9).
- Errors show next to the field, in words that say how to fix it ("Enter an amount above
  0"), not codes (H9).
- One primary action per form or screen, visually first; Enter submits a single-line
  form (H7, H8).
- Defaults and remembered choices save typing (today's date, the last account used) (H7).

## Empty, loading, error

- Empty: says what is missing and offers the action that fills it ("No transactions yet.
  Add the first one") → a new user knows what to do (H1, H6).
- Loading: anything slower than about half a second shows progress, and the layout does
  not jump when data arrives (H1).
- Error: says what happened and what to do next (retry, fix the input, come back later),
  keeps the rest of the page working, and nothing the user did is lost silently (H9).
- Partial or stale data says so (as of when, from which source) (H1).

## Actions and feedback

- After every action the user sees its result within about a second: the row appears,
  a confirmation, or progress for a longer job (H1).
- A button is inert while its request is pending → no double submit, no duplicate rows
  (H5).
- Destructive actions name what will be lost and ask to confirm, or offer undo; never a
  one-click irreversible loss (H3, H5). An action that is costly to undo counts as
  destructive: it loses an approval or a review, cuts other people off, or needs an admin
  to restore; its confirmation says that cost.
- A toast says what happened in its message, not only in its title; a title-only toast
  uses the app's title-only style (H1).
- A success message about a result the user takes elsewhere (a download, an export, a
  copied link) says what to do next with it (H6).
- Bulk or long actions show progress and can be cancelled where the job allows it (H3).

## Phone width

Only when the profile's `ux.phone` is `required` or `best-effort`.

- At 375px: no horizontal page scroll; wide tables scroll inside their own box or
  collapse into cards; the primary action stays visible → the screen works on a phone.
- Tap targets at least 24px, 44px for primary actions, with room between them (WCAG 2.5.8)
  → fewer mis-taps.
- Inputs use the right keyboard (`type=number|email|date`, `inputmode`) (H7).

## Keyboard and labels

- Everything clickable is reachable with Tab in reading order and works with Enter or
  Space; focus is visible → keyboard users and fast users can work (WCAG 2.1.1, 2.4.7).
- Esc closes a dialog or menu and focus returns to what opened it (WCAG 2.4.3).
- Every input has a label, every icon-only button an accessible name, every image that
  carries meaning alt text → screen readers and tests can name them (WCAG 1.1.1, 4.1.2).
- Status messages (saved, failed) are announced (`aria-live`) (WCAG 4.1.3).
