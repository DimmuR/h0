# Standards in plain words

Facts as of 2026-12-14. Before scoping, check whether they still hold (the EN 301 549 citation
date moves): open EUR-Lex for Implementing Decision (EU) 2018/2048 (CELEX 32018D2048, it needs a
browser) and read "Modified by": on 2026-12-14 the only change is 2021/1339 (V3.2.1). A newer
amending decision naming V4.1.1 means the citation happened; correct this file then.

- **WCAG** (Web Content Accessibility Guidelines, W3C) is the core: testable success criteria
  in levels A, AA, AAA. Laws and buyers ask for **level AA**, which means every A and AA
  criterion. **WCAG 2.2** (2023, also ISO/IEC 40500:2025) contains all of 2.1 plus six A/AA
  criteria (focus not obscured, dragging alternative, target size, consistent help, redundant
  entry, accessible authentication) and drops 4.1.1 Parsing. Meeting 2.2 AA meets 2.1 AA.
- **EN 301 549** is the European standard behind the EU laws (Web Accessibility Directive for
  the public sector, European Accessibility Act since June 2025 for many products and
  services). Its web chapter (9) is WCAG AA itself. V4.1.1 (published 2026-09-02) points to
  WCAG 2.2 and is the version to target; V3.2.1 (2021, WCAG 2.1) stays the version cited in the
  Official Journal until V4.1.1 is (no date confirmed: guides name 2026-12-16 or 2027-01-22).
  For the web chapter, meeting V4.1.1 meets V3.2.1 (WCAG 2.2 AA covers 2.1 AA). Beyond WCAG a web product can be asked for chapter 4 (functional performance:
  usable without vision, with limited vision, without hearing, with limited reach…), chapter 5
  (generic, e.g. activation of accessibility features), chapter 11 (software; 11.7 user
  preferences, 11.8 authoring tools apply to a product where users create content) and chapter
  12 (documentation and support). Chapters 6, 7, 8, 13 cover voice, video players, hardware,
  relay services: out unless the product has them.
- **Section 508** is the US federal equivalent; its web part is WCAG 2.0 AA.
- **VPAT** (Voluntary Product Accessibility Template, ITI) is not a standard: it is the form
  a vendor fills in. The filled form is an **ACR** (Accessibility Conformance Report). Editions:
  WCAG, 508, EU (EN 301 549), INT (all three). Per criterion it says one of: Supports,
  Partially Supports, Does Not Support, Not Applicable (Not Evaluated only for AAA), with
  remarks. Buyers, especially public sector and large companies, ask for it in procurement.
- **Not law, but the method**: WCAG-EM (W3C) for evaluating a whole site or app (scope,
  explore, sample, evaluate, report), the ACT rules (W3C test procedures per criterion) and
  the ARIA Authoring Practices Guide (APG: how a grid, combobox, dialog, menu, tabs or tree
  must behave with keyboard and screen reader).

What an automated checker can show: roughly a third of WCAG problems (missing names,
contrast, invalid ARIA). The rest needs a person or an agent acting like one: keyboard walks,
focus order, what is announced, whether errors are understandable.
