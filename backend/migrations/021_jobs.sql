-- connect() wraps this file in one transaction and sets user_version = 21.

-- A queue of background work kept in the database, so a stop or a crash loses nothing. Tables only: nothing enqueues
-- or reads them until the workers are switched on, so the app behaves as before with this migration.

-- One piece of work. `state`: queued (waiting, or waiting out a retry until `run_after`), running (held under a lease),
-- succeeded, cancelled and dead (gave up) are final. A worker holds a running job with a lease: `lease_token` goes up
-- by one at every claim and is the fencing token, so a worker that lost its lease cannot write for the job any more.
-- `attempts` is counted at the claim, so a job that kills its process cannot be retried for ever. `checkpoint` is what
-- a handler needs to carry on after its last committed chunk. `last_error` is the kind of failure, never its text.
-- Times are ISO 8601 UTC text in one fixed form, so they compare as text.
CREATE TABLE job (
    id                INTEGER PRIMARY KEY,
    job_type          TEXT NOT NULL CHECK (length(job_type) BETWEEN 1 AND 64),
    state             TEXT NOT NULL CHECK (state IN ('queued', 'running', 'succeeded', 'cancelled', 'dead')),
    payload           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload) AND json_type(payload) = 'object'),
    checkpoint        TEXT CHECK (checkpoint IS NULL OR json_valid(checkpoint)),
    priority          INTEGER NOT NULL DEFAULT 0 CHECK (typeof(priority) = 'integer'),
    run_after         TEXT NOT NULL CHECK (run_after LIKE '____-__-__T__:__:__%'),
    attempts          INTEGER NOT NULL DEFAULT 0 CHECK (typeof(attempts) = 'integer' AND attempts >= 0),
    max_attempts      INTEGER NOT NULL DEFAULT 3 CHECK (typeof(max_attempts) = 'integer' AND max_attempts >= 1),
    idempotency_key   TEXT CHECK (idempotency_key IS NULL OR length(idempotency_key) BETWEEN 1 AND 200),
    lease_owner       TEXT CHECK (lease_owner IS NULL OR length(lease_owner) BETWEEN 1 AND 200),
    lease_token       INTEGER NOT NULL DEFAULT 0 CHECK (typeof(lease_token) = 'integer' AND lease_token >= 0),
    lease_expires_at  TEXT CHECK (lease_expires_at IS NULL OR lease_expires_at LIKE '____-__-__T__:__:__%'),
    heartbeat_at      TEXT CHECK (heartbeat_at IS NULL OR heartbeat_at LIKE '____-__-__T__:__:__%'),
    cancel_requested  INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0, 1)),
    last_error        TEXT CHECK (last_error IS NULL OR length(last_error) <= 200),
    created_at        TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    started_at        TEXT CHECK (started_at IS NULL OR started_at LIKE '____-__-__T__:__:__%'),
    finished_at       TEXT CHECK (finished_at IS NULL OR finished_at LIKE '____-__-__T__:__:__%'),
    CHECK (attempts <= max_attempts),
    CHECK ((state = 'running') = (lease_owner IS NOT NULL)),
    CHECK ((state = 'running') = (lease_expires_at IS NOT NULL)),
    CHECK ((state IN ('succeeded', 'cancelled', 'dead')) = (finished_at IS NOT NULL)),
    CHECK (cancel_requested = 0 OR state IN ('running', 'cancelled'))
);
-- What a worker looks for: the next waiting job that is due.
CREATE INDEX job_claim ON job (priority DESC, run_after, id) WHERE state = 'queued';
-- A key names one piece of work while it is waiting or running, so a double click or a second tick adds nothing.
CREATE UNIQUE INDEX job_one_per_key ON job (idempotency_key)
    WHERE idempotency_key IS NOT NULL AND state IN ('queued', 'running');
CREATE INDEX job_state ON job (state, id);

-- Every change of state, with the attempt it happened in: the history a Jobs page shows and a test can replay.
CREATE TABLE job_event (
    id          INTEGER PRIMARY KEY,
    job_id      INTEGER NOT NULL REFERENCES job (id) ON DELETE CASCADE,
    at          TEXT NOT NULL CHECK (at LIKE '____-__-__T__:__:__%'),
    event       TEXT NOT NULL CHECK (length(event) BETWEEN 1 AND 40),
    from_state  TEXT CHECK (from_state IS NULL OR from_state IN ('queued', 'running', 'succeeded', 'cancelled', 'dead')),
    to_state    TEXT NOT NULL CHECK (to_state IN ('queued', 'running', 'succeeded', 'cancelled', 'dead')),
    attempt     INTEGER NOT NULL CHECK (typeof(attempt) = 'integer' AND attempt >= 0),
    detail      TEXT CHECK (detail IS NULL OR length(detail) <= 200)
);
CREATE INDEX job_event_job ON job_event (job_id, id);
