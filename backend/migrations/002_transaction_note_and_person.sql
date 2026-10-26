-- Phase 9R (task R.3): a note the user types on a row, and who set the row's party.
-- connect() wraps this file in one transaction and sets user_version = 2.

-- Free text, 1 to 500 characters; NULL when there is none. Rules never read it.
ALTER TABLE "transaction" ADD COLUMN note TEXT CHECK (note IS NULL OR length(note) BETWEEN 1 AND 500);

-- 'manual': the user chose the person (or chose none, with party_id NULL); a later automatic fill never
-- replaces it. 'auto': filled from an alias (phase 10). NULL: nobody has set the party yet.
ALTER TABLE "transaction" ADD COLUMN party_source TEXT CHECK (party_source IS NULL OR party_source IN ('auto', 'manual'));
