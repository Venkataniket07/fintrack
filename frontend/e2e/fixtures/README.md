# Invented fixture statements

Three CSV statements (HDFC savings, SBI savings, Indian Bank current; 154 rows, May to November 2026)
that give every screen something to show. Every name, amount and date is invented: holders are
`SAMPLE USER`, merchants and people carry `DEMO`, accounts are `XXXXXXXX0001` to `0003`, and the
12-digit numbers are counters (`000000000039`), not bank references. Nothing comes from a real
statement or database. Public merchant words such as `NOBROKER` appear only because the default
rules match them. Layout and totals: `docs/ui-redesign/evidence/P0/fixture-spec.md` (local).

- `expected.json` holds the figures the loaded app must show (integer paise, row counts, filter counts,
  monthly series, recurring series, transfers). They were typed in from the spec, not computed from the
  CSVs, so `node e2e/seed.mjs <baseUrl> --self-check` compares two independent sources.
- Load into a fresh scratch server (`e2e/server.py`, with `FINTRACK_BREACH_CHECK=off` so setting the
  password makes no online lookup): `node e2e/seed.mjs <baseUrl> [--password <pw>] --self-check`.
  `--check-only` reads an already loaded server again. Seeding refuses a server that already has accounts.
- To change the data, edit the CSV rows and the matching constants in `expected.json` together, re-add
  the totals by hand, then run the self-check. A mismatch means one of them is wrong; do not copy the
  app's figures into `expected.json` without working the arithmetic out.
- Recurring states (`due`, `upcoming`, `missed`) and `next_due` depend on the server's clock, so the seed
  does not assert them and visual tests must mask that text. Dates, amounts, scores and totals do not depend on it.
