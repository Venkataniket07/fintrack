-- connect() wraps this file in one transaction and sets user_version = 16.

-- A row in a confirmed transfer is categorised Self transfer, so the transactions list and the Untagged filter agree
-- with the transaction popup. Rows already confirmed before this change get it here; the rules and the Transfers page
-- keep it up to date from now on. A category the user chose, and a rule category other than Fund transfers (such as
-- Auto sweep), stay as they are.
UPDATE "transaction"
SET category_key = 'self_transfer', category_source = 'rule'
WHERE category_source <> 'manual'
  AND (category_key IS NULL OR category_key = 'fund_transfers')
  AND EXISTS (SELECT 1 FROM transfer_link l
              WHERE l.status = 'confirmed'
                AND "transaction".id IN (l.debit_txn_id, l.credit_txn_id));
