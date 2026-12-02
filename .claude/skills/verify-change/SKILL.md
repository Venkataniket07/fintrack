---
name: verify-change
description: Use when a FinTrack step is about to be called done. The checks to run, in order, and what to report.
---

# Verify a FinTrack change

1. Tests first existed: the new behaviour has a test that failed before the change.
2. Run the area: `.\tasks.ps1 test-backend <core|importers|fuzz|repo|api|tools>` for the touched layers, and `.\tasks.ps1 test-impact <changed files>`.
3. Pyright on the changed files (`.venv\Scripts\python.exe -m pyright <files>`); zero errors and warnings.
4. Frontend changes: `.\tasks.ps1 test-frontend <name>`, then `npm run build` and `npm run test:e2e` in `frontend/` (Node 24).
5. Run the full `.\tasks.ps1 test-backend` before a cutover or a migration, and read the whole result.
6. A migration: test it on a synthetic database at the previous version with rows, and on an empty one. Update `repo/erase.py` and `repo/backup.py` table lists.
7. Update the module README and CHANGELOG in the same commit. No comments that narrate the change.
8. One commit, no Co-Authored-By line. Never push without the owner's go-ahead.
9. Report what ran and what did not, including failures, with the output.
