"""Renaming and merging parties. A merge is how a missed match is fixed: the source's aliases, rows, UPI IDs and
recurring series go to the target, so later imports of any of its identities land there too. The source is kept,
hidden, with a record of what moved."""

from dataclasses import dataclass

from app.entities import Entities, active_entities, match_entity
from app.names import Candidate, how, suggest_pairs
from app.narration import Narration
from app.repo import links, parties
from app.repo.db import Connection, transaction
from app.repo.parties import Party, PartyStat, SharedSeries
from app.services.people import NAME_MAX, Reason


class PartyError(Exception):
    """The message is shown to the user; `code` lets the UI react and `status` is the HTTP status."""
    code = "bad_name"
    status = 400


class BadName(PartyError):
    code = "bad_name"


class UnknownParty(PartyError):
    code = "unknown_party"
    status = 404


class SelfParty(PartyError):
    code = "self_party"


class SameParty(PartyError):
    code = "same_party"


class PersonIntoOther(PartyError):
    code = "person_into_other"


class NameTaken(PartyError):
    code = "name_taken"
    status = 409


class SeriesClash(PartyError):
    code = "series_clash"
    status = 409


class MarkedAsYours(PartyError):
    code = "marked_as_yours"
    status = 409


class UnknownMerge(PartyError):
    code = "unknown_merge"
    status = 404


class MergeUndone(PartyError):
    code = "merge_undone"
    status = 409


class LaterMerge(PartyError):
    code = "later_merge"
    status = 409


class NotApart(PartyError):
    code = "not_apart"
    status = 404


@dataclass(frozen=True)
class Merged:
    stat: PartyStat  # the target, now holding everything
    merge_id: int


@dataclass(frozen=True)
class Moved:
    kind: str  # alias | payee_row | person_row | owner | series
    ref_id: int


@dataclass(frozen=True)
class Unmerged:
    source_id: int
    restored: int
    kept: list[Moved]  # changed since the merge, so left with the target


def listing(conn: Connection, kind: str | None = None, text: str | None = None) -> list[PartyStat]:
    return parties.party_stats(conn, kind, text=text)


def _get(conn: Connection, party_id: int) -> Party:
    p = parties.get_party(conn, party_id)
    if p is None:
        raise UnknownParty("That party no longer exists.")
    return p


def _stat(conn: Connection, party_id: int) -> PartyStat:
    return parties.party_stats(conn, party_id=party_id)[0]


def rename(conn: Connection, party_id: int, name: str) -> PartyStat:
    """A new display name. Aliases are untouched, so what the party is matched by does not change. Two persons
    cannot share a name (any case), because adding a person looks one up by name."""
    p = _get(conn, party_id)
    if p.kind == "self":
        raise SelfParty("Your own name comes from your statements; it is not renamed here.")
    name = " ".join(name.split())
    if not name:
        raise BadName("Type a name.")
    if len(name) > NAME_MAX:
        raise BadName(f"A name can be up to {NAME_MAX} characters.")
    with transaction(conn):
        if p.kind == "person" and parties.find_person_by_name_except(conn, name, party_id) is not None:
            raise NameTaken("Another person has that name. Merge them instead.")
        parties.rename_party(conn, party_id, name)
    return _stat(conn, party_id)


@dataclass(frozen=True)
class MergePreview:
    series_before: int  # recurring payments of the two payees now
    series_after: int  # and once merged: each one both have counts once
    shared: list[SharedSeries]


def _check_mergeable(conn: Connection, source_id: int, target_id: int) -> None:
    if source_id == target_id:
        raise SameParty("Choose a different party to merge into.")
    source, target = _get(conn, source_id), _get(conn, target_id)
    if "self" in (source.kind, target.kind):
        raise SelfParty("Your own party is not merged; link your own accounts as transfers instead.")
    if source.kind == "person" and target.kind != "person":
        raise PersonIntoOther("A person can only be merged into another person.")
    if links.is_marked_mine(conn, source_id) or links.is_marked_mine(conn, target_id):
        raise MarkedAsYours("A payee marked as yours is not merged. Undo the mark first.")


def _preview(conn: Connection, source_id: int, target_id: int) -> MergePreview:
    shared = parties.shared_series(conn, source_id, target_id)
    before = parties.count_series(conn, source_id) + parties.count_series(conn, target_id)
    return MergePreview(before, before - len(shared), shared)


def merge_preview(conn: Connection, source_id: int, target_id: int) -> MergePreview:
    """What a merge would do to the recurring payments, without doing it. Refuses what the merge refuses."""
    _check_mergeable(conn, source_id, target_id)
    return _preview(conn, source_id, target_id)


def merge(conn: Connection, source_id: int, target_id: int, accept_shared_series: bool = False) -> Merged:
    """Move the source's aliases, rows, UPI IDs and recurring series to the target and hide the source. The target
    keeps its own name and kind. The user takes no part (own money is linked through transfers), and a person is not
    folded into a merchant or institution, which would take them off the People list. When both have the same
    recurring payment the two become one, and only on `accept_shared_series`; until then SeriesClash says how many
    there would be."""
    with transaction(conn):
        _check_mergeable(conn, source_id, target_id)
        p = _preview(conn, source_id, target_id)
        if p.shared and not accept_shared_series:
            raise SeriesClash(f"Both have the same recurring payment: {p.series_before} recurring payments would "
                              f"become {p.series_after}. Merge anyway?")
        merge_id = parties.move_party(conn, source_id, target_id)
        parties.mark_merged(conn, source_id, target_id)
    return Merged(_stat(conn, target_id), merge_id)


# How sure each reason makes the app, 0 to 100. Mine, not measured: the offers are never applied by themselves, so the
# number only orders the user's attention.
BUSINESS_POINTS = 80
NAME_POINTS = {"same": 70, "reordered": 55, "initials": 50, "typo": 40}
NAME_REASON = {
    "same": "The names are the same once case, spaces and titles are ignored",
    "reordered": "The same words in another order",
    "initials": "One name has an initial where the other has the whole word",
    "typo": "The names differ by one letter",
}


@dataclass(frozen=True)
class SameBusiness:
    business_key: str
    business_name: str
    source: PartyStat  # would be merged into the target
    target: PartyStat

    @property
    def reasons(self) -> list[Reason]:
        return [Reason(BUSINESS_POINTS, f"Both are old payees of {self.business_name}")]

    @property
    def score(self) -> int:
        return sum(r.points for r in self.reasons)


def _business_keys(conn: Connection, party_id: int, known: Entities) -> set[str]:
    """The businesses a payee's UPI IDs and names point at, each alias judged on its own as a new row would be."""
    keys: set[str] = set()
    for a in parties.list_aliases(conn, party_id):
        if a.kind not in ("vpa", "name"):
            continue
        n = Narration(None, a.value if a.kind == "name" else None, a.value if a.kind == "vpa" else None, None, "")
        if (m := match_entity(n, known)) is not None:
            keys.add(m.entity.key)
    return keys


def same_business_suggestions(conn: Connection) -> list[SameBusiness]:
    """Payees that belong to one known business but were made apart, each offered for a merge into one target: the
    business's own payee when it has one, else the payee with the most rows (the older on a tie). A pair the user kept
    apart is not offered. Writes nothing and merges nothing; the user's yes is `merge`. A payee whose names and UPI IDs point at two businesses is left out,
    as is a person, since a merge never takes a person into a shop."""
    return _business_offers(conn)[0]


def _business_offers(conn: Connection) -> tuple[list[SameBusiness], dict[int, str]]:
    """The offers, and the business of every payee in a group of two or more, a pair kept apart included."""
    known = active_entities()
    if not known.items:
        return [], {}
    payees = {p.id: p for kind in ("merchant", "institution") for p in parties.party_stats(conn, kind)}
    groups: dict[str, dict[int, PartyStat]] = {}
    for p in payees.values():
        keys = _business_keys(conn, p.id, known)
        if len(keys) == 1:
            groups.setdefault(next(iter(keys)), {})[p.id] = p
    apart = parties.apart_pairs(conn)
    found: list[SameBusiness] = []
    members: dict[int, str] = {}
    for e in known.items:
        group = groups.get(e.key, {})
        holder = parties.find_party_by_entity_key(conn, e.key)
        if holder is not None and holder.id in payees and not _business_keys(conn, holder.id, known) - {e.key}:
            group[holder.id] = payees[holder.id]
        if len(group) < 2:
            continue
        members.update({pid: e.key for pid in group})
        target = payees[holder.id] if holder is not None and holder.id in group else min(
            group.values(), key=lambda p: (-p.count, p.id))
        found += [SameBusiness(e.key, e.name, p, target)
                  for p in sorted(group.values(), key=lambda p: (p.name.lower(), p.id))
                  if p.id != target.id and (min(p.id, target.id), max(p.id, target.id)) not in apart]
    return found, members


@dataclass(frozen=True)
class SimilarName:
    level: int  # 1 the same name after cleaning; 2 reordered, initials or a typo
    source: PartyStat  # would be merged into the target
    target: PartyStat

    @property
    def reasons(self) -> list[Reason]:
        rule = how(self.source.name, self.target.name) or "same"
        return [Reason(NAME_POINTS[rule], NAME_REASON[rule])]

    @property
    def score(self) -> int:
        return sum(r.points for r in self.reasons)


def similar_name_suggestions(conn: Connection, one_business: dict[int, str] | None = None) -> list[SimilarName]:
    """Payees of one kind (people, shops or banks) whose names fit, each pair offered for a merge into the one with
    more rows (the older on a tie). Left out: a pair the user kept apart, your own party and payees marked as yours,
    and two payees of one known business, which the business offers cover. Writes nothing and merges nothing; the
    user's yes is `merge`. `one_business` is the second part of `_business_offers` when the caller has it."""
    if one_business is None:
        one_business = _business_offers(conn)[1]
    stats = {p.id: p for p in parties.party_stats(conn)}
    apart = parties.apart_pairs(conn)
    found: list[SimilarName] = []
    for pair in suggest_pairs([Candidate(p.id, p.kind, p.name) for p in stats.values()]):
        low, high = stats[pair.low_id], stats[pair.high_id]
        key = one_business.get(low.id)
        if (low.id, high.id) in apart or (key is not None and key == one_business.get(high.id)):
            continue
        source, target = (low, high) if (-low.count, low.id) > (-high.count, high.id) else (high, low)
        found.append(SimilarName(pair.level, source, target))
    return found


def offers_waiting(conn: Connection) -> int:
    """How many merge offers wait for the user: by business and by name. For the sidebar count."""
    business, one_business = _business_offers(conn)
    return len(business) + len(similar_name_suggestions(conn, one_business))


def mark_offers_checked(conn: Connection) -> str:
    """Note that the user pressed Find matches. The offers themselves are worked out on every read."""
    with transaction(conn):
        return parties.set_offers_checked(conn)


def offers_last_checked(conn: Connection) -> str | None:
    return parties.offers_last_checked(conn)


def keep_apart(conn: Connection, party_id: int, other_id: int) -> None:
    """The user's answer "these are not one business" on an offer. Only the offer is hidden: the two can still be merged
    by hand. Refuses what a merge refuses (the same payee twice, an unknown or merged one, your own party, a payee
    marked as yours). Saying it again changes nothing."""
    with transaction(conn):
        _check_mergeable(conn, party_id, other_id)
        parties.keep_apart(conn, party_id, other_id)


def undo_keep_apart(conn: Connection, party_id: int, other_id: int) -> None:
    """Take the answer back, so the pair can be offered again."""
    with transaction(conn):
        if not parties.undo_keep_apart(conn, party_id, other_id):
            raise NotApart("These two were not kept apart.")


def undo_merge(conn: Connection, merge_id: int) -> Unmerged:
    """Show the source again and move back what the merge moved and is still with the target. A thing changed since
    (a row given to someone else, a UPI ID another save took over) stays and is listed. A merge whose target was
    itself merged since is undone after that one, so the chain unwinds in order."""
    with transaction(conn):
        m = parties.get_merge(conn, merge_id)
        if m is None:
            raise UnknownMerge("That merge is not in the log.")
        if m.undone:
            raise MergeUndone("That merge was already undone.")
        if parties.has_later_merge(conn, m.target_id):
            raise LaterMerge("The payee it was merged into has been merged too. Undo that merge first.")
        if m.source_kind == "person" and parties.find_person_by_name_except(conn, m.source_name, m.source_id):
            raise NameTaken("Another person now has that name. Rename them first.")
        restored, kept = parties.restore_moved(conn, m)
        parties.finish_merge(conn, m)
    return Unmerged(m.source_id, restored, [Moved(k, r) for k, r in kept])
