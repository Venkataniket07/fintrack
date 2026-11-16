-- The transfer matcher looks for a row's partner by amount and a three-day window; without this the lookup scans
-- every row.
CREATE INDEX IF NOT EXISTS transaction_amount_date ON "transaction" (amount_paise, txn_date);
