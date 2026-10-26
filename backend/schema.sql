-- FinTrack v2 schema, version 1. Applied once to an empty fintrack_v2.db (user_version = 0);
-- later changes go in migrations/002_*.sql. connect() sets PRAGMA foreign_keys=ON and WAL first.
--
-- Portability: only INTEGER and TEXT columns (money in integer paise, ISO dates as TEXT),
-- ON CONFLICT DO NOTHING (never INSERT OR IGNORE), partial unique indexes (SQLite and Postgres).
-- The one non-portable construct is CHECK (typeof(x) = 'integer'): SQLite's type affinity would
-- otherwise store 12.5 or '12.5' in an INTEGER column without error. Drop those checks on a move.
-- "transaction" and "import" are keywords, so they are always double-quoted.
-- Timestamps (created_at, decided_at) have no DEFAULT: the repo writes ISO 8601 UTC text.

BEGIN;

-- People and organisations: the user (exactly one 'self'), other people, merchants, banks.
CREATE TABLE IF NOT EXISTS party (
    id    INTEGER PRIMARY KEY,
    kind  TEXT NOT NULL CHECK (kind IN ('self', 'person', 'merchant', 'institution')),
    name  TEXT NOT NULL CHECK (length(name) > 0)
);
-- At most one self party.
CREATE UNIQUE INDEX IF NOT EXISTS party_one_self ON party (kind) WHERE kind = 'self';

-- Stable identities of a party, in trust order: vpa, then account_no (masked), then name (cleaned).
-- One value of a kind points at one party.
CREATE TABLE IF NOT EXISTS party_alias (
    id        INTEGER PRIMARY KEY,
    party_id  INTEGER NOT NULL REFERENCES party (id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('vpa', 'account_no', 'name')),
    value     TEXT NOT NULL CHECK (length(value) > 0),  -- normalised by the repo before insert
    source    TEXT NOT NULL CHECK (source IN ('auto', 'manual')),
    UNIQUE (kind, value)
);
CREATE INDEX IF NOT EXISTS party_alias_party ON party_alias (party_id);

-- An account the user holds. No balance column: balances are observed in account_snapshot,
-- or read from transaction.balance_paise, never stored here.
CREATE TABLE IF NOT EXISTS account (
    id                 INTEGER PRIMARY KEY,
    owner_party_id     INTEGER NOT NULL REFERENCES party (id) ON DELETE RESTRICT,
    kind               TEXT NOT NULL CHECK (kind IN ('savings', 'current', 'deposit', 'cash', 'credit_card')),
    bank               TEXT,  -- profile name (hdfc, indian_bank, sbi, ...); NULL for cash
    name               TEXT NOT NULL CHECK (length(name) > 0),
    account_no_masked  TEXT,
    -- e.g. an SBI auto-sweep (MOD) deposit points at the savings account it sweeps from
    parent_account_id  INTEGER REFERENCES account (id) ON DELETE RESTRICT,
    -- The holder name the account's first import printed, offered as the user's own-name alias.
    -- 'suggested' until the user decides; only 'confirmed' writes a name alias on the self party, and
    -- 'rejected' is kept so the name is not offered again. Both are NULL until an import offers one.
    holder_name        TEXT CHECK (holder_name IS NULL OR length(trim(holder_name)) > 0),
    holder_name_status TEXT CHECK (holder_name_status IN ('suggested', 'confirmed', 'rejected')),
    CHECK (parent_account_id IS NULL OR parent_account_id <> id),
    CHECK ((holder_name IS NULL) = (holder_name_status IS NULL))
);

-- One confirmed import of one statement file (parse and preview write nothing). Undo removes its
-- rows and snapshots and sets status = 'undone'; the row stays so a change in totals can be
-- explained. file_hash is not unique: re-importing a file is allowed and yields only duplicates.
-- Passwords are never stored.
CREATE TABLE IF NOT EXISTS "import" (
    id                    INTEGER PRIMARY KEY,
    account_id            INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    bank                  TEXT NOT NULL,  -- profile name, or 'generic'
    bank_source           TEXT NOT NULL CHECK (bank_source IN ('detected', 'user')),
    bank_confidence       INTEGER CHECK (bank_confidence IS NULL OR (typeof(bank_confidence) = 'integer' AND bank_confidence BETWEEN 0 AND 100)),
    file_name             TEXT NOT NULL,
    file_hash             TEXT NOT NULL CHECK (length(file_hash) = 64),  -- dedupe.file_hash (sha256 hex)
    file_type             TEXT NOT NULL CHECK (file_type IN ('pdf', 'xlsx', 'xls', 'csv')),
    rows_new              INTEGER NOT NULL CHECK (typeof(rows_new) = 'integer' AND rows_new >= 0),
    rows_duplicate        INTEGER NOT NULL CHECK (typeof(rows_duplicate) = 'integer' AND rows_duplicate >= 0),
    balance_check         TEXT NOT NULL CHECK (balance_check IN ('pass', 'fail', 'not_run')),
    balance_breaks        INTEGER NOT NULL CHECK (typeof(balance_breaks) = 'integer' AND balance_breaks >= 0),
    -- footer figures the bank printed, kept for the preview; NULL when the statement has none
    footer_opening_paise  INTEGER CHECK (footer_opening_paise IS NULL OR typeof(footer_opening_paise) = 'integer'),
    footer_debits_paise   INTEGER CHECK (footer_debits_paise IS NULL OR (typeof(footer_debits_paise) = 'integer' AND footer_debits_paise >= 0)),
    footer_credits_paise  INTEGER CHECK (footer_credits_paise IS NULL OR (typeof(footer_credits_paise) = 'integer' AND footer_credits_paise >= 0)),
    footer_closing_paise  INTEGER CHECK (footer_closing_paise IS NULL OR typeof(footer_closing_paise) = 'integer'),
    footer_dr_count       INTEGER CHECK (footer_dr_count IS NULL OR (typeof(footer_dr_count) = 'integer' AND footer_dr_count >= 0)),
    footer_cr_count       INTEGER CHECK (footer_cr_count IS NULL OR (typeof(footer_cr_count) = 'integer' AND footer_cr_count >= 0)),
    -- the stored original file (uploads/<file_hash>): its size, and when the user deleted it (rows stay)
    file_size             INTEGER CHECK (file_size IS NULL OR (typeof(file_size) = 'integer' AND file_size >= 0)),
    file_deleted_at       TEXT CHECK (file_deleted_at IS NULL OR file_deleted_at LIKE '____-__-__T__:__:__%'),
    -- statement period: the printed one, else first and last row date; NULL for both when unknown
    period_from           TEXT CHECK (period_from IS NULL OR (period_from LIKE '____-__-__' AND length(period_from) = 10)),
    period_to             TEXT CHECK (period_to IS NULL OR (period_to LIKE '____-__-__' AND length(period_to) = 10)),
    -- the user chose "Import anyway" on a failed balance check
    breaks_accepted       INTEGER NOT NULL DEFAULT 0 CHECK (typeof(breaks_accepted) = 'integer' AND breaks_accepted IN (0, 1)),
    status                TEXT NOT NULL CHECK (status IN ('active', 'undone')),
    created_at            TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    undone_at             TEXT CHECK (undone_at IS NULL OR undone_at LIKE '____-__-__T__:__:__%'),
    CHECK ((status = 'active' AND undone_at IS NULL) OR (status = 'undone' AND undone_at IS NOT NULL)),
    CHECK (balance_check <> 'pass' OR balance_breaks = 0),
    CHECK (balance_check <> 'fail' OR balance_breaks > 0),
    CHECK ((period_from IS NULL) = (period_to IS NULL)),
    CHECK (period_from IS NULL OR period_from <= period_to),
    CHECK (breaks_accepted = 0 OR balance_check = 'fail')
);
CREATE INDEX IF NOT EXISTS import_file_hash ON "import" (file_hash);

-- One statement row. Amount is positive paise plus a direction, so a row with both a debit and
-- a credit (F1 phantom credit) cannot be stored.
CREATE TABLE IF NOT EXISTS "transaction" (
    id               INTEGER PRIMARY KEY,
    account_id       INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    txn_date         TEXT NOT NULL CHECK (txn_date LIKE '____-__-__' AND length(txn_date) = 10),
    direction        TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount_paise     INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise > 0),
    balance_paise    INTEGER CHECK (balance_paise IS NULL OR typeof(balance_paise) = 'integer'),  -- running balance; some statements have none
    narration        TEXT NOT NULL,
    ref_no           TEXT,
    channel          TEXT,  -- UPI, IMPS, NEFT, NACH, ATM, CDM, ...; set by the categoriser
    party_id         INTEGER REFERENCES party (id) ON DELETE SET NULL,  -- counterparty or merchant
    -- row flags from checks.row_flags (balance-break, long-narration, header-text), comma-separated, no
    -- spaces; NULL when none. The repo layer checks the names; this only refuses an empty or ragged list.
    flags            TEXT CHECK (flags IS NULL OR (flags <> '' AND flags NOT LIKE '% %' AND flags NOT LIKE ',%'
                                                   AND flags NOT LIKE '%,' AND flags NOT LIKE '%,,%')),
    category_key     TEXT,  -- a key in categories.yaml
    category_source  TEXT NOT NULL CHECK (category_source IN ('none', 'rule', 'manual')),  -- re-categorising never touches 'manual'
    -- dedupe.dedupe_key(): sha1 of date, debit, credit, balance (narration only without a balance)
    -- and the occurrence counter. Stored whole so a NULL balance cannot slip past UNIQUE.
    dedupe_key       TEXT NOT NULL CHECK (length(dedupe_key) = 40),
    created_at       TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    CHECK ((category_source = 'none' AND category_key IS NULL) OR (category_source <> 'none' AND category_key IS NOT NULL)),
    UNIQUE (account_id, dedupe_key),
    -- targets for the composite foreign keys in transfer_link and recurring_series_txn
    UNIQUE (id, account_id, direction),
    UNIQUE (id, account_id, direction, amount_paise)
);
CREATE INDEX IF NOT EXISTS transaction_account_date ON "transaction" (account_id, txn_date);
CREATE INDEX IF NOT EXISTS transaction_party ON "transaction" (party_id);

-- Which imports carry which rows. A row seen in a PDF and a spreadsheet of one period belongs
-- to both imports; undoing one keeps it (see repo undo SQL). RESTRICT on import: an import that
-- still carries rows cannot be deleted outright, so no transaction is left without an import.
CREATE TABLE IF NOT EXISTS import_transaction (
    import_id       INTEGER NOT NULL REFERENCES "import" (id) ON DELETE RESTRICT,
    transaction_id  INTEGER NOT NULL REFERENCES "transaction" (id) ON DELETE CASCADE,
    PRIMARY KEY (import_id, transaction_id)
);
CREATE INDEX IF NOT EXISTS import_transaction_txn ON import_transaction (transaction_id);

-- Money moving between two own accounts. Two-sided: a debit row paired with a credit row in
-- another account. One-sided: a row on one side and only an account on the other (an SBI sweep
-- into the MOD deposit, which has no statement rows; cash). The composite foreign keys make each
-- leg the right direction, in the named account, for exactly amount_paise; a NULL txn id skips them.
-- Never auto-confirmed. Rejected links are kept so they are not suggested again.
CREATE TABLE IF NOT EXISTS transfer_link (
    id                 INTEGER PRIMARY KEY,
    amount_paise       INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise > 0),
    debit_account_id   INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    debit_txn_id       INTEGER,
    debit_direction    TEXT NOT NULL DEFAULT 'debit' CHECK (debit_direction = 'debit'),
    credit_account_id  INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    credit_txn_id      INTEGER,
    credit_direction   TEXT NOT NULL DEFAULT 'credit' CHECK (credit_direction = 'credit'),
    status             TEXT NOT NULL CHECK (status IN ('suggested', 'confirmed', 'rejected')),
    source             TEXT NOT NULL CHECK (source IN ('matcher', 'manual')),
    score              INTEGER CHECK (score IS NULL OR (typeof(score) = 'integer' AND score BETWEEN 0 AND 100)),
    created_at         TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    decided_at         TEXT CHECK (decided_at IS NULL OR decided_at LIKE '____-__-__T__:__:__%'),
    CHECK (debit_txn_id IS NOT NULL OR credit_txn_id IS NOT NULL),
    CHECK (debit_account_id <> credit_account_id),
    CHECK ((status = 'suggested' AND decided_at IS NULL) OR (status <> 'suggested' AND decided_at IS NOT NULL)),
    -- RESTRICT: undoing an import never silently drops a link; the repo removes unconfirmed links
    -- first and a confirmed one blocks the undo.
    FOREIGN KEY (debit_txn_id, debit_account_id, debit_direction, amount_paise)
        REFERENCES "transaction" (id, account_id, direction, amount_paise) ON DELETE RESTRICT,
    FOREIGN KEY (credit_txn_id, credit_account_id, credit_direction, amount_paise)
        REFERENCES "transaction" (id, account_id, direction, amount_paise) ON DELETE RESTRICT
);
-- A row is in at most one live (suggested or confirmed) link.
CREATE UNIQUE INDEX IF NOT EXISTS transfer_link_live_debit ON transfer_link (debit_txn_id)
    WHERE status IN ('suggested', 'confirmed');
CREATE UNIQUE INDEX IF NOT EXISTS transfer_link_live_credit ON transfer_link (credit_txn_id)
    WHERE status IN ('suggested', 'confirmed');
CREATE INDEX IF NOT EXISTS transfer_link_debit_txn ON transfer_link (debit_txn_id);
CREATE INDEX IF NOT EXISTS transfer_link_credit_txn ON transfer_link (credit_txn_id);

-- A recurring payment or receipt with one counterparty on one account. Never auto-confirmed;
-- dismissed series are kept so they are not suggested again.
-- due_day: day of month for fixed-day payments (loan EMI, SIP, subscription, salary); 29-31 fall on the
-- month's last day in shorter months, and a weekend or holiday may move a payment up to 3 days later.
-- NULL when the day varies within the period (rent, insurance).
CREATE TABLE IF NOT EXISTS recurring_series (
    id                     INTEGER PRIMARY KEY,
    account_id             INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    party_id               INTEGER NOT NULL REFERENCES party (id) ON DELETE RESTRICT,
    direction              TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    cadence                TEXT NOT NULL CHECK (cadence IN ('weekly', 'monthly', 'quarterly', 'half_yearly', 'yearly')),
    due_day                INTEGER CHECK (due_day IS NULL OR (typeof(due_day) = 'integer' AND due_day BETWEEN 1 AND 31
                                          AND cadence <> 'weekly')),
    expected_amount_paise  INTEGER NOT NULL CHECK (typeof(expected_amount_paise) = 'integer' AND expected_amount_paise > 0),
    status                 TEXT NOT NULL CHECK (status IN ('suggested', 'confirmed', 'dismissed')),
    created_at             TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    decided_at             TEXT CHECK (decided_at IS NULL OR decided_at LIKE '____-__-__T__:__:__%'),
    CHECK ((status = 'suggested' AND decided_at IS NULL) OR (status <> 'suggested' AND decided_at IS NOT NULL)),
    UNIQUE (account_id, party_id, direction, cadence, expected_amount_paise),
    UNIQUE (id, account_id, direction)  -- target for recurring_series_txn
);

-- Occurrences of a series. A row is in at most one series, in the series' account and direction.
CREATE TABLE IF NOT EXISTS recurring_series_txn (
    transaction_id  INTEGER PRIMARY KEY,
    series_id       INTEGER NOT NULL,
    account_id      INTEGER NOT NULL,
    direction       TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    FOREIGN KEY (series_id, account_id, direction)
        REFERENCES recurring_series (id, account_id, direction) ON DELETE CASCADE,
    FOREIGN KEY (transaction_id, account_id, direction)
        REFERENCES "transaction" (id, account_id, direction) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS recurring_series_txn_series ON recurring_series_txn (series_id);

-- A balance observed on a date (statement header such as SBI "MOD Bal", statement footer, or
-- typed by the user). Observed, never computed: the MOD deposit's balance exists only here.
CREATE TABLE IF NOT EXISTS account_snapshot (
    id             INTEGER PRIMARY KEY,
    account_id     INTEGER NOT NULL REFERENCES account (id) ON DELETE RESTRICT,
    import_id      INTEGER REFERENCES "import" (id) ON DELETE RESTRICT,  -- NULL when manual; undo deletes these
    snapshot_date  TEXT NOT NULL CHECK (snapshot_date LIKE '____-__-__' AND length(snapshot_date) = 10),
    balance_paise  INTEGER NOT NULL CHECK (typeof(balance_paise) = 'integer'),
    source         TEXT NOT NULL CHECK (source IN ('statement_header', 'statement_footer', 'manual')),
    created_at     TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    CHECK ((source = 'manual' AND import_id IS NULL) OR (source <> 'manual' AND import_id IS NOT NULL)),
    UNIQUE (account_id, snapshot_date, source)
);

-- The one app password (task 4.1): a single row, written by setup. Only the scrypt hash, its salt
-- and its cost are stored (hex), never the password. The failed-login count and the wait it set
-- are kept here so a restart does not reset them.
CREATE TABLE IF NOT EXISTS app_auth (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    scrypt_hash   TEXT NOT NULL CHECK (length(scrypt_hash) = 64),
    salt          TEXT NOT NULL CHECK (length(salt) = 32),
    scrypt_n      INTEGER NOT NULL CHECK (typeof(scrypt_n) = 'integer' AND scrypt_n > 1),
    scrypt_r      INTEGER NOT NULL CHECK (typeof(scrypt_r) = 'integer' AND scrypt_r > 0),
    scrypt_p      INTEGER NOT NULL CHECK (typeof(scrypt_p) = 'integer' AND scrypt_p > 0),
    failed_count  INTEGER NOT NULL CHECK (typeof(failed_count) = 'integer' AND failed_count >= 0),
    locked_until  TEXT CHECK (locked_until IS NULL OR locked_until LIKE '____-__-__T__:__:__%'),
    created_at    TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    changed_at    TEXT NOT NULL CHECK (changed_at LIKE '____-__-__T__:__:__%')
);

-- A logged-in browser. Only the sha256 of its cookie token is stored. It ends at expires_at
-- (the absolute limit) or when last_seen_at is older than the idle limit (both in app.config).
CREATE TABLE IF NOT EXISTS session (
    id            INTEGER PRIMARY KEY,
    token_hash    TEXT NOT NULL UNIQUE CHECK (length(token_hash) = 64),
    created_at    TEXT NOT NULL CHECK (created_at LIKE '____-__-__T__:__:__%'),
    last_seen_at  TEXT NOT NULL CHECK (last_seen_at LIKE '____-__-__T__:__:__%'),
    expires_at    TEXT NOT NULL CHECK (expires_at LIKE '____-__-__T__:__:__%')
);

-- The one self party. Its name is set from the statement holder in phase 3.
INSERT INTO party (kind, name) VALUES ('self', 'Self') ON CONFLICT DO NOTHING;

PRAGMA user_version = 1;

COMMIT;
