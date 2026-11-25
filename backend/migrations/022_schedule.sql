-- connect() wraps this file in one transaction and sets user_version = 22.

-- Work that repeats. A tick of the job workers looks for a schedule whose `next_run_at` has passed, adds a job for it and
-- moves `next_run_at` to the next slot, in one transaction, so a slot is neither run twice nor lost. A table only: it
-- starts empty, and the app adds its own schedules (by `name`) when a kind of job that has a handler wants one.
-- `kind` interval: a slot every `interval_seconds` from `next_run_at`. `kind` daily_at: a slot at `daily_at` (HH:MM,
-- UTC) every day. `catch_up` is what to do with slots that passed while the app was not running: skip them, run once
-- for all of them, or run the latest `catch_up_limit` of them. Times are ISO 8601 UTC text in one fixed form.
CREATE TABLE schedule (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 64),
    job_type         TEXT NOT NULL CHECK (length(job_type) BETWEEN 1 AND 64),
    payload          TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload) AND json_type(payload) = 'object'),
    kind             TEXT NOT NULL CHECK (kind IN ('interval', 'daily_at')),
    interval_seconds INTEGER CHECK (interval_seconds IS NULL OR (typeof(interval_seconds) = 'integer' AND interval_seconds >= 1)),
    daily_at         TEXT CHECK (daily_at IS NULL OR (daily_at GLOB '[0-2][0-9]:[0-5][0-9]' AND daily_at < '24:00')),
    catch_up         TEXT NOT NULL DEFAULT 'run_once' CHECK (catch_up IN ('skip', 'run_once', 'run_bounded')),
    catch_up_limit   INTEGER NOT NULL DEFAULT 3 CHECK (typeof(catch_up_limit) = 'integer' AND catch_up_limit >= 1),
    enabled          INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    next_run_at      TEXT NOT NULL CHECK (next_run_at LIKE '____-__-__T__:__:__%'),
    last_run_at      TEXT CHECK (last_run_at IS NULL OR last_run_at LIKE '____-__-__T__:__:__%'),
    created_at       TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    CHECK ((kind = 'interval') = (interval_seconds IS NOT NULL)),
    CHECK ((kind = 'daily_at') = (daily_at IS NOT NULL))
);
CREATE INDEX schedule_due ON schedule (next_run_at) WHERE enabled = 1;
