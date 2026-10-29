-- connect() wraps this file in one transaction and sets user_version = 8.

-- The known business (entities.yaml key) a payee stands for, so one business is one payee however many UPI IDs it
-- pays from. NULL for every payee made before and for every payee that is not a listed business.
ALTER TABLE party ADD COLUMN entity_key TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS party_entity_key ON party (entity_key) WHERE entity_key IS NOT NULL;
