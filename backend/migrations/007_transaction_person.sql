-- connect() wraps this file in one transaction and sets user_version = 7.

-- The person a row was with, apart from its payee (party_id). manual: the user chose it, and a manual row with no
-- person_id is a choice of nobody; link: it came from a confirmed link of the payee to a person. All NULL means
-- nobody has said, which is how every existing row starts. Columns only: moving the earlier hand-set persons
-- over is a separate step.
ALTER TABLE "transaction" ADD COLUMN person_id INTEGER REFERENCES party (id) ON DELETE SET NULL;
-- SQLite cannot add a table-level CHECK later, so this column carries the rule that a person has a source.
ALTER TABLE "transaction" ADD COLUMN person_source TEXT
    CHECK ((person_source IS NULL OR person_source IN ('manual', 'link')) AND (person_id IS NULL OR person_source IS NOT NULL));
CREATE INDEX IF NOT EXISTS transaction_person ON "transaction" (person_id);
