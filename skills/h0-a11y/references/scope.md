# Scoping

Goal: a `scope.md` the user agrees to, so audits can run one flow at a time, by different
people or sessions, and add up to one report. The user may know nothing about the topic: teach
as you go (standards.md in plain words, a few sentences at a time, only what this decision
needs).

1. **Target.** Ask what the result is for (internal improvement, a customer's ACR request, a
   legal duty) and recommend: WCAG 2.2 AA as the target, EN 301 549 V4.1.1 (chapter 9 = WCAG 2.2)
   as the legal reference, its extras (11.8 authoring tools above all) only where they apply (standards.md), an ACR in the INT or EU edition only when someone asks for one.
   Write the choice and versions at the top of `scope.md`.
2. **Explore the product** (WCAG-EM step 2): the app's routes and navigation, the profile, the
   app map (`h0-appmap.py show --full`), the frontend's component folders. List:
   - **areas** the user names (e.g. "database", "core") as separate topics;
   - **flows**: what a user comes to do, start to end (sign up, create a table, edit cells,
     filter and sort, share a view, fill a public form). A complex product has many: split a
     big flow into steps, and a flow whose steps exceed about ten into sub-flows. Each flow:
     slug, title, area, steps, `public` (people outside the customer's company use it: shared
     views, public forms, published sites; these hurt the customer's own users and duties),
     `usage` (daily, weekly, rare);
   - **shared components** the flows lean on (modal, dropdown, context menu, date picker,
     grid, toast, form fields), each with its APG pattern when it has one. A fix there fixes
     every flow that uses it.
3. **Sample** (WCAG-EM step 3): every public flow, every daily flow, one flow per kind of
   screen (list, detail, form, settings, admin), and the flows that use the most shared
   components. Order: public and daily first, then by how many shared components a flow
   covers. Say what is left out and why (out of the sample is not "passes").
4. **Per flow, what applies.** Criteria that can't apply to a flow (no audio or video: 1.2.x;
   no time limits: 2.2.1) go in the flow's `not_applicable` with the reason, so the ACR says
   "Not Applicable" honestly.
5. **Show** the scope as a short table per area (flow, public, usage, steps, components) and
   ask once: right flows, right order, anything missing. Write `scope.md` with the answer.

Size note for the user: each flow audit is one session; the report adds up whatever has run.
