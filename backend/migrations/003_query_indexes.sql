-- Phase 13 (task 13.4): indexes the 500,000-row load test showed were missing.
-- connect() wraps this file in one transaction and sets user_version = 3.

-- Lists and report periods read rows by date across all accounts; without this each page sorted every row.
CREATE INDEX IF NOT EXISTS transaction_date ON "transaction" (txn_date);

-- People & payees sums each party's debits and credits. With direction and amount in the index it never reads
-- the table. A lookup by party_id alone uses it too, so the plain party_id index is dropped.
CREATE INDEX IF NOT EXISTS transaction_party_amount ON "transaction" (party_id, direction, amount_paise);
DROP INDEX IF EXISTS transaction_party;
