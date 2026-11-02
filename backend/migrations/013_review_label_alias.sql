-- connect() wraps this file in one transaction and sets user_version = 13.

-- An answer can now be about a UPI ID (a party_alias) and not only about a pair of rows: 'own_vpa' is the user's yes
-- (the ID is theirs) or no (it is not, and is not asked again). An ID answer has alias_id and no rows, a pair answer has
-- both rows and no alias_id, and the CHECK keeps it that way. An ID answer goes with its alias, not with any row, so
-- undoing an import or an older statement arriving later neither drops nor repeats it. Existing answers are copied with
-- their ids; nothing points at this table, so it can be rebuilt.
CREATE TABLE review_label_new (
    id             INTEGER PRIMARY KEY,
    kind           TEXT NOT NULL CHECK (kind <> ''),
    debit_txn_id   INTEGER REFERENCES "transaction" (id) ON DELETE CASCADE,
    credit_txn_id  INTEGER REFERENCES "transaction" (id) ON DELETE CASCADE,
    alias_id       INTEGER REFERENCES party_alias (id) ON DELETE CASCADE,
    answer         TEXT NOT NULL CHECK (answer IN ('yes', 'no')),
    created_at     TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    CHECK ((debit_txn_id IS NOT NULL AND credit_txn_id IS NOT NULL AND alias_id IS NULL)
        OR (debit_txn_id IS NULL AND credit_txn_id IS NULL AND alias_id IS NOT NULL)),
    UNIQUE (kind, debit_txn_id, credit_txn_id)
);
INSERT INTO review_label_new (id, kind, debit_txn_id, credit_txn_id, answer, created_at)
    SELECT id, kind, debit_txn_id, credit_txn_id, answer, created_at FROM review_label;
DROP TABLE review_label;
ALTER TABLE review_label_new RENAME TO review_label;
CREATE INDEX review_label_credit ON review_label (credit_txn_id);
CREATE UNIQUE INDEX review_label_alias ON review_label (kind, alias_id) WHERE alias_id IS NOT NULL;
