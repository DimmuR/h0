# Flow file

`runs/<date>/flows/<flow>.json`, checked by `h0-a11y.py check <run>`:

```json
{
  "flow": "transactions-edit-cells",
  "title": "Edit cells in the transactions table",
  "area": "portfolio",
  "public": false,
  "usage": "daily",
  "sha": "<commit audited>",
  "steps": ["open the transactions table", "move to a cell", "edit and save", "undo"],
  "checked": ["1.1.1", "1.3.1", "1.4.3", "2.1.1", "2.1.2", "2.4.3", "2.4.7", "4.1.2"],
  "not_applicable": {"1.2.1": "no audio or video", "2.2.1": "no time limits"},
  "not_checked": {"1.4.12": "text spacing script failed on the canvas cells"},
  "findings": [
    {
      "key": "grid-cell:2.1.1:no-keyboard-edit",
      "step": 3,
      "component": "grid cell",
      "criteria": ["2.1.1"],
      "severity": "blocker",
      "who": "keyboard-only and screen-reader users",
      "summary": "A cell can't be edited without a mouse: Enter does nothing, double-click is the only way.",
      "verified": "keyboard",
      "proof": ["evidence/transactions-edit-cells/step3-keys.log", "evidence/transactions-edit-cells/step3.png"],
      "effort": "medium",
      "fix": "Enter or F2 opens the editor, Esc cancels, as the APG grid pattern says.",
      "design": "likely",
      "design_why": "changes how Enter and Tab behave in the grid, which power users rely on"
    }
  ]
}
```

- `checked`: criteria tested in this flow that passed or failed. A criterion named in a
  finding counts as checked anyway. `not_applicable` and `not_checked` give a reason each;
  `not_checked` is never "Supports".
- `usage`: daily, weekly, rare. `severity`: blocker, serious, moderate, minor. `effort`:
  small, medium, big. `verified`: axe, keyboard, tree, screen-reader, reading.
- `who` and `summary` are plain words a product manager understands; the criterion number is
  in `criteria`, not in the sentence.
- `proof` paths are relative to the run folder and exist.
- `design`: how likely the fix needs a product/design decision before anyone codes it,
  because users would see or feel a change: `likely`, `maybe` or `none`; `design_why` (a few
  plain words) is required for `likely` and `maybe`. The item takes the highest value seen.
