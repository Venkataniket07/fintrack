-- connect() wraps this file in one transaction and sets user_version = 4.

-- The user's answer on a pair of rows the app asked about, kept as an answer key to measure the suggestions
-- against. 'missed_transfer': the debit and the credit are (yes) or are not (no) one movement of the user's own
-- money. A skipped pair has no row. The repo checks the kind's name, so a new kind needs no table change.
-- Cascade: undoing an import takes the rows, and an answer about a row that is gone means nothing.
CREATE TABLE review_label (
    id             INTEGER PRIMARY KEY,
    kind           TEXT NOT NULL CHECK (kind <> ''),
    debit_txn_id   INTEGER NOT NULL REFERENCES "transaction" (id) ON DELETE CASCADE,
    credit_txn_id  INTEGER NOT NULL REFERENCES "transaction" (id) ON DELETE CASCADE,
    answer         TEXT NOT NULL CHECK (answer IN ('yes', 'no')),
    created_at     TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    UNIQUE (kind, debit_txn_id, credit_txn_id)
);
CREATE INDEX review_label_credit ON review_label (credit_txn_id);
