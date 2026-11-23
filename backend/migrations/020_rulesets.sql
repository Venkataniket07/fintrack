-- connect() wraps this file in one transaction and sets user_version = 20.

-- Category rules as versioned snapshots. Tables only: nothing is imported and nothing reads them until the rules engine
-- is switched on, so the categories in force do not change with this migration.

-- One snapshot of the categories and rules. Only a draft is edited; an active or retired ruleset is never changed, so a
-- run's result can be explained and replayed. `version` is the number people see (v7), counted up from the highest one kept;
-- `parent_version` is the one a draft was copied from (no foreign key: the parent may be pruned). `revision` counts a
-- draft's edits, so two edits at once cannot both win. `checksum` is the sha256 of the snapshot's content;
-- `source_sha256` is the sha256 of the categories.yaml a `seed` snapshot was read from.
CREATE TABLE ruleset (
    id               INTEGER PRIMARY KEY,
    version          INTEGER NOT NULL UNIQUE CHECK (typeof(version) = 'integer' AND version >= 1),
    parent_version   INTEGER CHECK (parent_version IS NULL OR (typeof(parent_version) = 'integer' AND parent_version >= 1
                                                               AND parent_version < version)),
    state            TEXT NOT NULL CHECK (state IN ('draft', 'active', 'retired')),
    source           TEXT NOT NULL CHECK (source IN ('seed', 'user', 'ai')),
    source_sha256    TEXT CHECK (source_sha256 IS NULL OR length(source_sha256) = 64),
    revision         INTEGER NOT NULL DEFAULT 1 CHECK (typeof(revision) = 'integer' AND revision >= 1),
    refund_category  TEXT,  -- a credit that no rule takes but a refund-eligible rule would take as a debit gets this
    checksum         TEXT NOT NULL CHECK (length(checksum) = 64),
    note             TEXT,
    created_at       TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    activated_at     TEXT CHECK (activated_at IS NULL OR activated_at LIKE '____-__-__T__:__:__%'),
    retired_at       TEXT CHECK (retired_at IS NULL OR retired_at LIKE '____-__-__T__:__:__%'),
    CHECK ((state = 'draft') = (activated_at IS NULL)),
    CHECK ((state = 'retired') = (retired_at IS NOT NULL)),
    CHECK (source_sha256 IS NULL OR source = 'seed'),
    -- one of the snapshot's own categories; checked when the transaction ends, as a snapshot is written whole
    FOREIGN KEY (id, refund_category) REFERENCES ruleset_category (ruleset_id, key) DEFERRABLE INITIALLY DEFERRED
);
-- Exactly one active ruleset at a time.
CREATE UNIQUE INDEX ruleset_one_active ON ruleset (state) WHERE state = 'active';

-- The categories of a snapshot, in the order they are shown. `kind` and `exclude_from_spend` decide which side of the
-- reports a row is on, as they do in categories.yaml.
CREATE TABLE ruleset_category (
    ruleset_id          INTEGER NOT NULL REFERENCES ruleset (id) ON DELETE CASCADE,
    key                 TEXT NOT NULL CHECK (key GLOB '[a-z]*' AND key NOT GLOB '*[^a-z0-9_]*'),
    label               TEXT NOT NULL CHECK (trim(label) <> ''),
    kind                TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer', 'investment')),
    exclude_from_spend  INTEGER NOT NULL DEFAULT 0 CHECK (exclude_from_spend IN (0, 1)),
    position            INTEGER NOT NULL CHECK (typeof(position) = 'integer' AND position >= 0),
    PRIMARY KEY (ruleset_id, key),
    UNIQUE (ruleset_id, position)
);

-- The rules of a snapshot: when `when_json` (the condition tree of app/rules/dsl.py) is true of a row, the row gets
-- `category_key`. Lowest `priority` is tried first. `ref` names the rule across versions; `id` is this snapshot's copy,
-- which a run's change log points at.
CREATE TABLE ruleset_rule (
    id               INTEGER PRIMARY KEY,
    ruleset_id       INTEGER NOT NULL REFERENCES ruleset (id) ON DELETE CASCADE,
    ref              TEXT NOT NULL CHECK (length(ref) BETWEEN 1 AND 64),
    priority         INTEGER NOT NULL CHECK (typeof(priority) = 'integer' AND priority BETWEEN 1 AND 1000000),
    category_key     TEXT NOT NULL,
    when_json        TEXT NOT NULL CHECK (json_valid(when_json) AND json_type(when_json) = 'object'),
    refund_eligible  INTEGER NOT NULL DEFAULT 0 CHECK (refund_eligible IN (0, 1)),
    UNIQUE (ruleset_id, ref),
    UNIQUE (ruleset_id, priority),
    -- a snapshot is written whole, rules and categories in any order, and checked when the transaction ends
    FOREIGN KEY (ruleset_id, category_key) REFERENCES ruleset_category (ruleset_id, key) DEFERRABLE INITIALLY DEFERRED
);
-- One pass of the rules over stored rows. A `dry_run` stores what an apply would change (a preview, nothing written to
-- the rows); an `apply` writes it in chunks and can be resumed from `cursor_txn_id`; an `undo` reverses an apply.
-- `ruleset_id` is the snapshot the run evaluates; `from_ruleset_id` is the one that was active when it began (a dry run
-- compares against it, an undo can put it back). An apply follows the `dry_run_id` it was approved from. A run with
-- `active_slot` = 1 is pending or running and is the only one: two applies cannot be in flight at once.
CREATE TABLE rule_run (
    id               INTEGER PRIMARY KEY,
    kind             TEXT NOT NULL CHECK (kind IN ('dry_run', 'apply', 'undo')),
    state            TEXT NOT NULL CHECK (state IN ('pending', 'running', 'completed', 'failed', 'cancelled', 'undone',
                                                    'partially_undone')),
    ruleset_id       INTEGER NOT NULL REFERENCES ruleset (id) ON DELETE RESTRICT,
    from_ruleset_id  INTEGER REFERENCES ruleset (id) ON DELETE RESTRICT,
    dry_run_id       INTEGER REFERENCES rule_run (id) ON DELETE RESTRICT,
    undoes_run_id    INTEGER REFERENCES rule_run (id) ON DELETE RESTRICT,
    cursor_txn_id    INTEGER CHECK (cursor_txn_id IS NULL OR (typeof(cursor_txn_id) = 'integer' AND cursor_txn_id >= 0)),
    aggregate_only   INTEGER NOT NULL DEFAULT 0 CHECK (aggregate_only IN (0, 1)),  -- a preview too large to keep row by row
    rows_seen        INTEGER NOT NULL DEFAULT 0 CHECK (typeof(rows_seen) = 'integer' AND rows_seen >= 0),
    rows_changed     INTEGER NOT NULL DEFAULT 0 CHECK (typeof(rows_changed) = 'integer' AND rows_changed >= 0),
    skipped_manual   INTEGER NOT NULL DEFAULT 0 CHECK (typeof(skipped_manual) = 'integer' AND skipped_manual >= 0),
    stale            INTEGER NOT NULL DEFAULT 0 CHECK (typeof(stale) = 'integer' AND stale >= 0),  -- changed since the preview
    summary_json     TEXT CHECK (summary_json IS NULL OR json_valid(summary_json)),
    error            TEXT,
    active_slot      INTEGER CHECK (active_slot IS NULL OR active_slot = 1),
    created_at       TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    started_at       TEXT CHECK (started_at IS NULL OR started_at LIKE '____-__-__T__:__:__%'),
    finished_at      TEXT CHECK (finished_at IS NULL OR finished_at LIKE '____-__-__T__:__:__%'),
    expires_at       TEXT CHECK (expires_at IS NULL OR expires_at LIKE '____-__-__T__:__:__%'),  -- a preview is good until then
    CHECK ((kind = 'undo') = (undoes_run_id IS NOT NULL)),
    CHECK (dry_run_id IS NULL OR kind = 'apply'),
    CHECK (expires_at IS NULL OR kind = 'dry_run'),
    CHECK (state NOT IN ('undone', 'partially_undone') OR kind = 'apply'),
    CHECK (COALESCE(active_slot, 0) = (kind <> 'dry_run' AND state IN ('pending', 'running')))
);
CREATE UNIQUE INDEX rule_run_one_active ON rule_run (active_slot) WHERE active_slot IS NOT NULL;

-- What a run changed (apply, undo) or would change (dry run), row by row: the category and source before and after, and
-- the rule that decided it (none when the engine's own refund or confirmed-transfer behaviour did). Undo and apply's
-- stale check read it; it is pruned for old runs. A row that is deleted takes its entries with it.
CREATE TABLE rule_run_change (
    run_id         INTEGER NOT NULL REFERENCES rule_run (id) ON DELETE CASCADE,
    txn_id         INTEGER NOT NULL REFERENCES "transaction" (id) ON DELETE CASCADE,
    before_key     TEXT,
    before_source  TEXT NOT NULL CHECK (before_source IN ('none', 'rule')),  -- a manual row is never changed
    after_key      TEXT,
    after_source   TEXT NOT NULL CHECK (after_source IN ('none', 'rule')),
    rule_id        INTEGER REFERENCES ruleset_rule (id) ON DELETE RESTRICT,
    via            TEXT NOT NULL CHECK (via IN ('rule', 'refund', 'confirmed_transfer', 'none')),
    PRIMARY KEY (run_id, txn_id),
    CHECK ((before_source = 'none') = (before_key IS NULL)),
    CHECK ((after_source = 'none') = (after_key IS NULL)),
    CHECK (rule_id IS NULL OR via IN ('rule', 'refund')),
    CHECK (before_key IS NOT after_key OR before_source <> after_source)
);
CREATE INDEX rule_run_change_txn ON rule_run_change (txn_id);
