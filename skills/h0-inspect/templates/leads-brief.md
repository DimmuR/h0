# Leads pass (h0-inspect)

Read `RUN/brief.md`: its rules 1 and 3-10 bind you (blind rule 2 too, except that you read
`RUN/leads/list.md`). Your worktree `<path>`, database `<db>`, stub lane `leads`, output
`RUN/candidates/leads/`.

Each lead in `RUN/leads/list.md` gets one of three answers, with the evidence standard of the
brief:

- **proven**: it is a row in `rows.md`, in the brief's row format;
- **dismissed**: `### L-<n> dismissed`, the command you ran and the output that shows it does
  not happen;
- **couldn't settle because …**: what you tried, what is missing (a key, a network, a real
  provider, a size you can't build here).

Settle the cheapest first, then the ones that would be major or critical if true. A lead that
needs another to be settled first says so. `handback.md` last: the count of each answer.
