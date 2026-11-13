-- connect() wraps this file in one transaction and sets user_version = 17.

-- When the steps that follow an import (payees, transfer suggestions, recurring, people) finished for it. NULL means they
-- have not, so the app runs them at its next start. Imports made before this are taken as finished.
ALTER TABLE "import" ADD COLUMN hooks_done_at TEXT CHECK (hooks_done_at IS NULL OR hooks_done_at LIKE '____-__-__T__:__:__%');
UPDATE "import" SET hooks_done_at = created_at;
