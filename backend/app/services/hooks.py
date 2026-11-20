"""The steps that run after an import and after an undo, and the order they run in.

The party step must come first: a recurring series needs each row's party, and a UPI ID is found through its
payee's alias. No other step reads another's result, so the rest of the order is only a convention."""

from app.services import counterparties, imports, links, recurring, transfers


def install() -> None:
    """Set the hook lists on `imports`. Safe to call again; it replaces the lists' contents."""
    imports.POST_IMPORT_HOOKS[:] = [
        counterparties.after_import, links.after_import, transfers.after_import, recurring.after_import]
    imports.POST_UNDO_HOOKS[:] = [transfers.after_undo, recurring.after_undo]
