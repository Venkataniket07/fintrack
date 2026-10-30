-- connect() wraps this file in one transaction and sets user_version = 11.

-- The payee this one was merged into. A merged payee is kept, not deleted, so the merge can be undone; NULL for every
-- payee made before and for every payee that stands on its own. No ON DELETE: a payee others were merged into is not
-- deleted until those merges are gone.
ALTER TABLE party ADD COLUMN merged_into_id INTEGER REFERENCES party (id) CHECK (merged_into_id IS NULL OR merged_into_id <> id);

-- One merge, kept so Undo can move back what it moved. undone_at is set by Undo; the entry stays.
CREATE TABLE party_merge (
    id          INTEGER PRIMARY KEY,
    source_id   INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    target_id   INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    undone_at   TEXT CHECK (undone_at IS NULL OR undone_at LIKE '____-__-__T__:__:__%'),
    CHECK (source_id <> target_id)
);
-- A payee is merged into one other at a time; once that merge is undone it can be merged again.
CREATE UNIQUE INDEX party_merge_one_active ON party_merge (source_id) WHERE undone_at IS NULL;
CREATE INDEX party_merge_target ON party_merge (target_id);

-- What a merge moved from the source to the target: a clue (alias), a row by its payee or by its person, a clue owner
-- (by its alias id) or a recurring series. ref_id points into the table the kind names; it has no foreign key because
-- the row it names may be gone by the time of an Undo, which then leaves it out.
CREATE TABLE party_merge_item (
    merge_id  INTEGER NOT NULL REFERENCES party_merge (id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('alias', 'payee_row', 'person_row', 'owner', 'series')),
    ref_id    INTEGER NOT NULL,
    PRIMARY KEY (merge_id, kind, ref_id)
);
