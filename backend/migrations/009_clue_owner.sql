-- connect() wraps this file in one transaction and sets user_version = 9.

-- One save on the link screen, kept so one Undo can take back exactly what it set. 'link': the ticked rows were given
-- owner_party_id as their person. 'mine': payee_id was marked as the user's own and owner_party_id is the self party.
-- Undo sets undone_at and removes what the save set; the entry stays. Deleting a person takes their saves with them.
-- payee_id is NULL once the payee is gone: the entry is history by then.
CREATE TABLE link_save (
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('link', 'mine')),
    owner_party_id  INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    payee_id        INTEGER REFERENCES party (id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    undone_at       TEXT CHECK (undone_at IS NULL OR undone_at LIKE '____-__-__T__:__:__%')
);

-- Who a UPI ID belongs to: a person, or the user. The clue is the payee's vpa alias, so the payee on a row never
-- changes and a payee that already holds the ID is not in the way. One owner per ID. The repo allows vpa aliases
-- only (account numbers are masked and names are shared) and an owner of kind person or self.
CREATE TABLE clue_owner (
    id              INTEGER PRIMARY KEY,
    alias_id        INTEGER NOT NULL UNIQUE REFERENCES party_alias (id) ON DELETE CASCADE,
    owner_party_id  INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    save_id         INTEGER NOT NULL REFERENCES link_save (id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%')
);
CREATE INDEX clue_owner_owner ON clue_owner (owner_party_id);
CREATE INDEX clue_owner_save ON clue_owner (save_id);

-- A row a save gave a person, with the person it had before (NULL for nobody), so Undo can put it back. A row can be
-- in several saves over time. Cascade: an undone import takes its rows, and a save that is gone has nothing to undo.
CREATE TABLE link_save_row (
    save_id         INTEGER NOT NULL REFERENCES link_save (id) ON DELETE CASCADE,
    txn_id          INTEGER NOT NULL REFERENCES "transaction" (id) ON DELETE CASCADE,
    prev_person_id  INTEGER REFERENCES party (id) ON DELETE SET NULL,
    PRIMARY KEY (save_id, txn_id)
);
CREATE INDEX link_save_row_txn ON link_save_row (txn_id);
