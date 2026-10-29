-- connect() wraps this file in one transaction and sets user_version = 5.

-- Settings the person changes on the Settings page. A key with no row means the built-in default in app.config,
-- so a fresh database behaves as before and the table starts empty. Values are whole numbers (seconds).
CREATE TABLE app_setting (
    key    TEXT PRIMARY KEY CHECK (key <> ''),
    value  INTEGER NOT NULL
);
