-- connect() wraps this file in one transaction and sets user_version = 15.

-- When transfers were last searched for, so the Transfers page can say "Last checked 26 Oct". One row, written by every
-- search (the button, and the one that follows an import), whether or not it found anything.
-- The stamp now lives in app_setting (repo/transfers.py), so nothing reads or writes this table. It stays because a
-- database that already ran this file would otherwise be newer than the app, and the app refuses to open that.
CREATE TABLE transfer_check (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    checked_at  TEXT NOT NULL CHECK (checked_at LIKE '____-__-__T__:__:__%')
);
