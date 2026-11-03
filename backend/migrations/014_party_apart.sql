-- connect() wraps this file in one transaction and sets user_version = 14.

-- A pair of payees the user said are not one business ("Keep apart"), so the pair is not offered for a merge again.
-- The pair is stored once, the lower id first, so it does not matter which of the two was the source of the offer.
-- Deleting either payee drops the answer; taking the answer back (Undo) deletes the row.
CREATE TABLE party_apart (
    low_id      INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    high_id     INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    PRIMARY KEY (low_id, high_id),
    CHECK (low_id < high_id)
);
CREATE INDEX party_apart_high ON party_apart (high_id);
