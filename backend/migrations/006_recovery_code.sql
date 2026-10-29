-- connect() wraps this file in one transaction and sets user_version = 6.

-- The optional recovery code: a second scrypt hash beside the password's, with its own salt and costs so a later
-- cost change for passwords still verifies a code made earlier. Only the hash is kept, never the code. All NULL
-- means the code is off, which is how every existing database starts.
ALTER TABLE app_auth ADD COLUMN recovery_hash TEXT CHECK (recovery_hash IS NULL OR length(recovery_hash) = 64);
ALTER TABLE app_auth ADD COLUMN recovery_salt TEXT CHECK (recovery_salt IS NULL OR length(recovery_salt) = 32);
ALTER TABLE app_auth ADD COLUMN recovery_scrypt_n INTEGER
    CHECK (recovery_scrypt_n IS NULL OR (typeof(recovery_scrypt_n) = 'integer' AND recovery_scrypt_n > 1));
ALTER TABLE app_auth ADD COLUMN recovery_scrypt_r INTEGER
    CHECK (recovery_scrypt_r IS NULL OR (typeof(recovery_scrypt_r) = 'integer' AND recovery_scrypt_r > 0));
ALTER TABLE app_auth ADD COLUMN recovery_scrypt_p INTEGER
    CHECK (recovery_scrypt_p IS NULL OR (typeof(recovery_scrypt_p) = 'integer' AND recovery_scrypt_p > 0));
-- SQLite cannot add a table-level CHECK later, so the last column carries the rule that the six are set together.
ALTER TABLE app_auth ADD COLUMN recovery_created_at TEXT
    CHECK ((recovery_created_at IS NULL) = (recovery_hash IS NULL)
           AND (recovery_salt IS NULL) = (recovery_hash IS NULL)
           AND (recovery_scrypt_n IS NULL) = (recovery_hash IS NULL)
           AND (recovery_scrypt_r IS NULL) = (recovery_hash IS NULL)
           AND (recovery_scrypt_p IS NULL) = (recovery_hash IS NULL)
           AND (recovery_created_at IS NULL OR recovery_created_at LIKE '____-__-__T__:__:__%'));
