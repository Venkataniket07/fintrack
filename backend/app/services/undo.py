"""Undo an import: its rows, unless another import carries them, and its snapshots go; the
record, marked undone, and the stored file stay."""

from dataclasses import dataclass

from app.repo import imports as repo
from app.repo.db import Connection, transaction
from app.services import active_rules, after_import, categories
from app.services.history import HistoryError, ImportNotFound


class UndoError(HistoryError):
    """The message is shown to the user; `code` lets the UI react."""
    code = "already_undone"


class AlreadyUndone(UndoError):
    code = "already_undone"


class ConfirmedLinks(UndoError):
    """Rows this undo would remove are in confirmed transfers. Unlinking them is the user's decision."""
    code = "confirmed_links"

    def __init__(self, message: str, links: int) -> None:
        super().__init__(message)
        self.links = links


class HandEditsWouldGo(UndoError):
    """Rows this undo would remove carry the user's own choices. Losing them needs a second confirm."""
    code = "hand_edits"


@dataclass(frozen=True)
class UndoResult:
    import_id: int
    rows_removed: int
    rows_kept: int  # rows another import still carries
    snapshots_removed: int
    confirmed_links_removed: int  # only with `unlink_transfers`
    other_links_removed: int  # suggested and rejected links on removed rows


@dataclass(frozen=True)
class UndoPreview:
    import_id: int
    manual_category_rows: int
    note_rows: int
    manual_person_rows: int
    rows_edited: int  # rows with a manual category, a note or a manual person
    rejected_pairs: int


def _edits_text(e: repo.HandEdits) -> str:
    parts = [f"{e.rows_edited} row{'s' if e.rows_edited != 1 else ''} you edited by hand" if e.rows_edited else "",
             f"{e.rejected_pairs} transfer pair{'s' if e.rejected_pairs != 1 else ''} you rejected" if e.rejected_pairs else ""]
    return f"Undoing this import loses {' and '.join(p for p in parts if p)}. Confirm to undo it anyway."


def undo_preview(conn: Connection, import_id: int) -> UndoPreview:
    """What an undo would drop of the user's own choices. Changes nothing."""
    record = repo.get_import(conn, import_id)
    if record is None:
        raise ImportNotFound("That import does not exist.")
    if record.status == "undone":
        raise AlreadyUndone("That import was already undone.")
    e = repo.own_hand_edits(conn, import_id)
    return UndoPreview(import_id, e.manual_category_rows, e.note_rows, e.manual_person_rows, e.rows_edited, e.rejected_pairs)


def undo(conn: Connection, import_id: int, unlink_transfers: bool = False, confirm_edits: bool = False) -> UndoResult:
    """Undo one import. Refused when a row it would remove is in a confirmed transfer, unless the caller
    passes `unlink_transfers`, which removes those links with the rows. A row a confirmed link keeps through
    another import is not removed, so it does not block. The post-undo hooks run afterwards, as a job when the
    `jobs_after_import` flag says so; run here, an exception from one is not caught and does not reverse the undo. Refused too when the rows carry a category, note or person
    the user set, or a rejected transfer pair, unless the caller passes `confirm_edits`."""
    with transaction(conn):
        record = repo.get_import(conn, import_id)
        if record is None:
            raise ImportNotFound("That import does not exist.")
        if record.status == "undone":
            raise AlreadyUndone("That import was already undone.")
        links = repo.own_confirmed_links(conn, import_id)
        if links and not unlink_transfers:
            raise ConfirmedLinks(
                f"{links} confirmed transfer{'s' if links != 1 else ''} use rows from this import. "
                "Unlink them to undo it.", links)
        edits = repo.own_hand_edits(conn, import_id)
        if (edits.rows_edited or edits.rejected_pairs) and not confirm_edits:
            raise HandEditsWouldGo(_edits_text(edits))
        counts = repo.undo_import(conn, import_id)
        categories.release_unlinked_transfers(conn, active_rules.current(conn))
    after_import.after_undo(conn, import_id)
    return UndoResult(import_id, counts.rows_removed, counts.rows_kept, counts.snapshots_removed,
                      counts.confirmed_links_removed, counts.other_links_removed)
