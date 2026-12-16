# Lines the user rated (what reads well, what doesn't)

An example of the format, with made-up lines. Your real file is
`$H0/_h0_context/machine/user-writing-examples.md`: it stays on this machine (never in git) and
`/h0-retro` adds a row each time you rate a line h0 wrote. h0 reads it as the target, not as templates.

| Line h0 wrote | User | Why | Better |
| --- | --- | --- | --- |
| "Saving the form twice keeps only the last change, so nobody loses a draft." | great | says what the user gets | — |
| "Q-4 has `blocks: no`, status `waiting:user`, logged as D-12." | weird | h0's ids and status fields instead of what was decided | "One question waits for you (Q-4); it doesn't hold up the work." |
| "The retry wrapper now catches the timeout before the pool releases the connection." | too technical | the mechanism instead of the effect | "A slow network no longer makes the export fail halfway; it tries again." |
