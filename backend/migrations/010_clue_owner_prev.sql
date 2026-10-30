-- connect() wraps this file in one transaction and sets user_version = 10.

-- The owner a UPI ID had before a later save took it over, so Undo can give it back. One entry per takeover:
-- (owner_party_id, save_id, created_at) is the owner that was replaced and taken_by_save_id is the save that replaced
-- it. Undoing the taker puts the entry back into clue_owner; undoing the replaced owner's own save while a taker holds
-- the ID drops the entry, so an undone link never comes back. Entries go with the clue, person or either save.
CREATE TABLE clue_owner_prev (
    id               INTEGER PRIMARY KEY,
    alias_id         INTEGER NOT NULL REFERENCES party_alias (id) ON DELETE CASCADE,
    owner_party_id   INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    save_id          INTEGER NOT NULL REFERENCES link_save (id) ON DELETE CASCADE,
    taken_by_save_id INTEGER NOT NULL REFERENCES link_save (id) ON DELETE CASCADE,
    created_at       TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    UNIQUE (alias_id, taken_by_save_id)
);
CREATE INDEX clue_owner_prev_save ON clue_owner_prev (save_id);
