"""Commit a held preview: store the file, then write the import, its rows, the balance snapshots
and the account in one transaction. Everything the user decided is in the request; the parsed rows come
from the held preview, so what is stored is what the preview showed."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from app import storage
from app.header import Header
from app.narration import Narration, parse
from app.repo import accounts, parties, transactions
from app.repo import imports as imports_repo
from app.repo.accounts import Account
from app.repo.db import Connection, transaction
from app.repo.transactions import NewImport, NewTxn
from app.services import active_rules, preview
from app.services.preview import Held, PreviewError

# Run after a commit, with the connection and the new import's id. Each is safe to run again, logs its own failure
# instead of raising, and returns whether it finished: the import is recorded as finished only if all did.
POST_IMPORT_HOOKS: list[Callable[[Connection, int], bool]] = []
# Run after an undo (services/undo.py), with the connection and the undone import's id.
POST_UNDO_HOOKS: list[Callable[[Connection, int], bool]] = []

log = logging.getLogger(__name__)

_DEPOSIT_PARENTS = ("savings", "current")  # what a MOD deposit can be swept from


class CommitError(PreviewError):
    """A refusal or failure with a message for the user. `code` lets the UI react."""
    code = "invalid_account"


def _error(code: str, message: str) -> CommitError:
    e = CommitError(message)
    e.code = code
    return e


@dataclass(frozen=True)
class NewAccountRequest:
    kind: str  # savings | current | credit_card
    name: str


@dataclass(frozen=True)
class CommitRequest:
    token: str
    account_id: int | None = None  # an existing account, or ...
    new_account: NewAccountRequest | None = None  # ... the proposal the user confirmed (exactly one of the two)
    bank: str | None = None  # the user's override of the detected bank
    accept_breaks: bool = False  # "Import anyway" on a failed balance check
    expected_rows_new: int | None = None  # the count the user saw, to report a change
    skip_deposit: bool = False  # do not create or update the SBI MOD deposit account


@dataclass(frozen=True)
class CommitResult:
    import_id: int
    account_id: int
    account_created: bool
    deposit_account_id: int | None
    deposit_created: bool
    rows: int
    rows_new: int
    rows_duplicate: int
    counts_changed: bool  # rows_new differs from `expected_rows_new`, when one was given
    balance_check: str
    breaks_accepted: bool
    file_stored: bool  # False when the same file was already in the store
    holder_name_suggested: bool
    account_number_saved: bool  # the statement's number was added to an account that had none
    steps: str = "done"  # the steps after the import: done | running (in the background) | failed (they run again at the next start)


def _check_existing(conn: Connection, h: Held, bank: str, account_id: int) -> Account:
    account = accounts.get_account(conn, account_id)
    if account is None:
        raise _error("account_not_found", "That account does not exist.")
    if account.kind not in preview.STATEMENT_KINDS:
        raise _error("wrong_account_kind", "A statement cannot be imported into a cash or deposit account.")
    if (account.bank or "").casefold() != bank.casefold():
        raise _error("bank_mismatch", f"That account is at {account.bank or 'no bank'}, this statement is from {bank}.")
    if preview.different_number(account.account_no_masked, h.header.account_no_masked):
        raise _error("account_number_mismatch", "The account number on this statement is not that account's number.")
    return account


def _check_new(conn: Connection, h: Held, bank: str, new: NewAccountRequest) -> str:
    if new.kind not in preview.STATEMENT_KINDS:
        raise _error("invalid_account", "A new account for a statement must be savings, current or credit card.")
    name = " ".join(new.name.split())
    if not name:
        raise _error("invalid_account", "The new account needs a name.")
    masked = h.header.account_no_masked
    if any(a.kind in preview.STATEMENT_KINDS and (a.bank or "").casefold() == bank.casefold()
           and preview.same_number(a.account_no_masked, masked) for a in accounts.list_accounts(conn)):
        raise _error("account_exists", "An account with this number already exists. Choose it instead.")
    return name


def _txns(h: Held) -> list[tuple[NewTxn, Narration]]:
    """The rows with their flags and channel, and each narration read. No category yet: a rule may read the account, which a
    new account only has once the commit's transaction has made it."""
    out: list[tuple[NewTxn, Narration]] = []
    for t, flags in zip(h.txns, h.flags):
        n = parse(t.narration)
        out.append((replace(t, flags=flags, channel=n.channel), n))
    return out


def _categorised(conn: Connection, rows: list[tuple[NewTxn, Narration]], account_id: int) -> list[NewTxn]:
    rules = active_rules.current(conn)
    out: list[NewTxn] = []
    for t, n in rows:
        key, source = rules.classify(n, t.direction, t.amount_paise, account_id, t.txn_date)
        out.append(replace(t, category_key=key, category_source=source))
    return out


def _new_import(h: Held, account_id: int, bank: str, source: str, confidence: int | None) -> NewImport:
    failed = h.balance.status == "fail"  # a failed check only gets here when the user accepted it
    return NewImport(
        account_id=account_id, bank=bank, bank_source=source, bank_confidence=confidence, file_name=h.file_name,
        file_hash=h.file_hash, file_type=h.file_type, balance_check=h.balance.status,
        balance_breaks=h.balance.problem_count if failed else 0,
        footer_opening_paise=h.footer.get("opening"), footer_debits_paise=h.footer.get("debits"),
        footer_credits_paise=h.footer.get("credits"), footer_closing_paise=h.footer.get("closing"),
        footer_dr_count=h.footer.get("dr_count"), footer_cr_count=h.footer.get("cr_count"),
        file_size=h.file_size, period_from=h.period_from, period_to=h.period_to, breaks_accepted=failed)


def _deposit(conn: Connection, account: Account, bank: str, header: Header, import_id: int) -> tuple[int | None, bool]:
    """The SBI MOD deposit under `account` and its dated balance. (id, created); (None, False) when the
    statement prints no MOD balance, the account cannot have a deposit, or it has several (the printed
    balance covers all of them, so it is recorded on none)."""
    if header.mod_balance_paise is None or header.mod_balance_date is None or account.kind not in _DEPOSIT_PARENTS:
        return None, False
    found = [a for a in accounts.list_accounts(conn) if a.kind == "deposit" and a.parent_account_id == account.id]
    if len(found) > 1:
        return None, False
    created = not found
    if created:
        p = preview.propose("deposit", bank, None, account.id, "MOD deposit")
        deposit = accounts.create_account(conn, parties.get_self_party(conn).id, "deposit", p.name, bank, None, account.id)
    else:
        deposit = found[0]
    accounts.add_snapshot(conn, deposit.id, header.mod_balance_date, header.mod_balance_paise, "statement_header", import_id)
    return deposit.id, created


def commit(conn: Connection, req: CommitRequest, owner: str | None = None, defer_steps: bool = False) -> CommitResult:
    """Import a held preview. The steps after it run here, unless `defer_steps`: then the caller runs them (see
    app.services.after_import) and the result says they are running."""
    h = preview.claim(req.token, owner)
    try:
        result = _commit(conn, h, req)
    except BaseException:
        preview.release(req.token)  # a refusal or a failed write: the user may choose again
        raise
    preview.discard(req.token)
    if defer_steps:
        return replace(result, steps="running")
    return replace(result, steps="done" if run_hooks(conn, result.import_id) else "failed")


def run_hooks(conn: Connection, import_id: int) -> bool:
    """Run every post-import hook, and record the import as finished only if they all did. A crash before the
    record, or a hook that failed, leaves the import for `finish_pending` at the next start."""
    done = all([hook(conn, import_id) for hook in POST_IMPORT_HOOKS])  # a list, so none is skipped after a failure
    if done:
        try:
            with transaction(conn):
                imports_repo.mark_hooks_done(conn, import_id)
        except Exception:
            log.exception("could not record that the hooks finished for import %s", import_id)
    return done


def finish_pending(conn: Connection) -> int:
    """At startup: run the hooks for each import whose last run did not finish. Returns how many it ran for."""
    pending = imports_repo.awaiting_hooks(conn)
    for import_id in pending:
        log.warning("import %s had not finished its after-import steps; running them now", import_id)
        run_hooks(conn, import_id)
    return len(pending)


@storage.access()
def _commit(conn: Connection, h: Held, req: CommitRequest) -> CommitResult:
    bank, source, confidence = preview.resolve_bank(h, req.bank)
    if bank is None:
        raise _error("bank_required", "Choose the bank this statement is from.")
    if (req.account_id is None) == (req.new_account is None):
        raise _error("account_required", "Choose an existing account or create a new one.")
    new_name: str | None = None
    if req.account_id is not None:
        _check_existing(conn, h, bank, req.account_id)
    elif req.new_account is not None:
        new_name = _check_new(conn, h, bank, req.new_account)
    if h.balance.status == "fail" and not req.accept_breaks:
        raise _error("balance_check_failed", "The balance check failed for this statement. Import anyway to keep it.")

    try:
        stored = storage.put(h.data)
    except storage.QuotaExceeded:
        raise _error("upload_quota_exceeded", "Stored statements have reached the storage limit. Delete stored statements in Settings > Backup & data, then try again.") from None
    except OSError:
        raise _error("storage_failed", "The statement file could not be saved.") from None
    try:
        result = _write(conn, h, req, bank, source, confidence, new_name)
    except BaseException:
        # only a file this commit created, and that no other import uses, is removed
        if stored.created and not transactions.active_imports_with_hash(conn, h.file_hash):
            storage.delete(stored.file_hash)
        raise
    return replace(result, file_stored=stored.created)


def _write(conn: Connection, h: Held, req: CommitRequest, bank: str, source: str, confidence: int | None,
           new_name: str | None) -> CommitResult:
    """One transaction: a failure anywhere leaves the database as it was."""
    parsed = _txns(h)  # parsing text is not done while the write lock is held
    with transaction(conn):
        created = req.account_id is None
        if req.account_id is not None:
            account = accounts.get_account(conn, req.account_id)
        elif req.new_account is not None:
            account = accounts.create_account(conn, parties.get_self_party(conn).id, req.new_account.kind,
                                              new_name or "", bank, h.header.account_no_masked)
        else:
            account = None
        assert account is not None  # commit() has checked that exactly one was given
        res = transactions.insert_import(conn, _new_import(h, account.id, bank, source, confidence),
                                         _categorised(conn, parsed, account.id))
        deposit_id, deposit_created = (None, False) if req.skip_deposit else _deposit(conn, account, bank, h.header, res.import_id)
        closing = h.footer.get("closing")
        if closing is not None:
            accounts.add_snapshot(conn, account.id, h.period_to, closing, "statement_footer", res.import_id)
        masked = h.header.account_no_masked
        number_saved = (not created and account.account_no_masked is None and masked is not None
                        and accounts.set_number_if_missing(conn, account.id, masked))
        suggested = bool(h.header.holder_name and h.header.holder_name.strip()
                         and accounts.suggest_holder_name(conn, account.id, h.header.holder_name))
    failed = h.balance.status == "fail"
    return CommitResult(
        import_id=res.import_id, account_id=account.id, account_created=created, deposit_account_id=deposit_id,
        deposit_created=deposit_created, rows=len(h.txns), rows_new=res.rows_new, rows_duplicate=res.rows_duplicate,
        counts_changed=req.expected_rows_new is not None and req.expected_rows_new != res.rows_new,
        balance_check=h.balance.status, breaks_accepted=failed, file_stored=False, holder_name_suggested=suggested,
        account_number_saved=number_saved)
