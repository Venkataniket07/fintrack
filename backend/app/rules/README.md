# backend/app/rules

The pure core of the rules engine: a condition language, rulesets, the facts of a row, and the engine that decides. No database, no HTTP. `repo/rules.py` stores and reads its rulesets, `services/rules_seed.py` fills a new database's first one from `categories.yaml`, `services/active_rules.py` runs the active one for every categorisation, and `services/rules_apply.py` runs a draft over stored rows for a preview, an apply and an undo. `categorize.py` keeps the legacy file loader and matcher only for the parity tests and the measure and review tools.

## Structure
| Module | Purpose |
|---|---|
| `dsl.py` | The condition tree (`all`, `any`, `not`, and tests over a field). `parse_condition(raw)` returns the validated tree or raises `ValidationError`; `directions(c)` says which sides of a row a condition can be true for |
| `ruleset.py` | `RuleCategory`, `Rule`, `RuleSet`: the categories and rules as one value, checked as a whole (unique keys, refs and priorities; every rule's category exists; the refund category is an income one). `checksum()` is the sha256 of the content, independent of the order rules are listed in |
| `facts.py` | `Facts` and `build_facts(narration, direction, amount_paise, account_id, txn_date, payee=)`: what a rule sees of a row |
| `engine.py` | `compile_rules(ruleset)` gives an `Engine`: `classify(facts)` is what the rules say, `propose(facts, key, source, confirmed_transfer=)` is the change a rules run would make |
| `legacy.py` | `ruleset_from_categories(cats)`: the parsed `categories.yaml` as a ruleset, for the parity tests and the later import |

## The language
A condition is a dict (stored as JSON). Combinators: `{"op": "all"|"any", "items": [...]}` and `{"op": "not", "item": ...}`.
A test names a `field` and an `op` with a `value` (`values` for `in`; `low` and `high` for `between`, both ends included).

| Field | Value | Operators |
|---|---|---|
| `subject` | text | `contains_word`, `contains_phrase`, `contains_substr`, `equals`, `starts_with`, `in` |
| `narration`, `payee` | text | the same |
| `amount` | integer paise, 0 to `MAX_PAISE` | `equals`, `in`, `gt`, `gte`, `lt`, `lte`, `between` |
| `date` | `YYYY-MM-DD`, a real day | the same |
| `direction` | `debit` or `credit` | `equals`, `in` |
| `channel` | one of `narration.CHANNELS` | `equals`, `in` |
| `account` | account id, 1 or more | `equals`, `in` |

No regular expressions, expressions or SQL, and no float: a rule can say only this. Depth is capped at 8, a tree at 1,000
parts, a list at 200 (`dsl.MAX_*`); the caps are checked without recursion, so a hostile tree is refused rather than run.

- Text values are stored the way `categorize.words` writes them (lower case, letters and digits, single spaces), and a row's text is
  compared in that form. `contains_word` takes one word and matches it as a whole word; `contains_phrase` matches whole words in order.
  `contains_substr` matches anywhere in the normalized text, so `zomato` matches `ZOMATOLIMITED`.
- A value a row does not have (no payee, no channel) satisfies no positive test, so `not` of one is true.
- `subject` is what the legacy engine matched on: on UPI, IMPS, NEFT and RTGS the counterparty's name and VPA handle, never the note;
  elsewhere the whole cleaned narration. It is built by `categorize._subject`, so the two engines cannot drift apart.
- `payee` is the name in the narration unless the caller passes the resolved one.

## What the engine does on its own
- **Priority.** The lowest `priority` that matches wins; priorities are unique, so the order never depends on how the rules are listed.
- **Manual rows.** `propose` never returns a change for a row whose source is `manual`.
- **Refunds.** A credit that no rule took gets the ruleset's `refund_category` if a rule flagged `refund_eligible` matches it as a debit
  (the direction replaced, everything else as it is). An eligible rule must be for an expense category and must be able to match a debit.
- **Confirmed transfers.** With `confirmed_transfer=True`, a result of none or `fund_transfers` becomes `self_transfer`, if the ruleset has
  that category; any other category is kept.
- The channel column is not the engine's: the caller still sets it from the parsed narration.

## From the legacy file
`ruleset_from_categories` writes one rule per category for its keywords (ref = the key, priority = position x 10, a one-word keyword is
`contains_word`, a longer one `contains_phrase`) and, for a category that takes whole channels, a second rule for them (`<key>.channel`,
the next priority when there are keywords too). The side a category's kind allows (income credit, expense debit) is an explicit
`direction` test. Only keyword rules of expense categories are `refund_eligible`, because the legacy fallback ignored channels.
A category with no keywords or channels (Self transfer, Refund) gets no rule.

## Tests and measurements
- `tests/core/test_rules_corpus.py` holds the engine to the recorded corpus (`tests/fixtures/rules_parity`) and, with hypothesis, to the
  legacy engine on generated narrations for both the frozen rules and the shipped `categories.yaml`.
- `test_rules_engine.py` checks the engine against a reference evaluator written apart from it, and that no tree proposes over a manual row.
- Speed (20,000 invented rows, shipped rules, parse excluded): 41 µs a row, against 20 µs for the legacy engine. Several keywords of one
  field in one `any` are checked in one pass; with one test per keyword it was 141 µs.

## Gotchas
- `facts.py` imports `categorize._subject` and `words`; they move here when the legacy engine goes.
- pydantic's `pattern` searches rather than matches, so the key and ref patterns carry `^` and `$`.
- A rule is not evaluated against a value it was not validated for: build facts with `build_facts`, which refuses an unknown direction.
