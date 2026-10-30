-- connect() wraps this file in one transaction and sets user_version = 12.

-- A recurring series a merge folded into another one: both payees had the same payment, and the merge keeps one. The
-- dropped series stays here, hidden, with the series it was folded into, so Undo can bring it back. NULL for every
-- series that stands on its own. No ON DELETE: a series that others were folded into is not deleted while they are.
ALTER TABLE recurring_series ADD COLUMN dropped_into_id INTEGER REFERENCES recurring_series (id)
    CHECK (dropped_into_id IS NULL OR dropped_into_id <> id);
CREATE INDEX recurring_series_dropped ON recurring_series (dropped_into_id) WHERE dropped_into_id IS NOT NULL;
