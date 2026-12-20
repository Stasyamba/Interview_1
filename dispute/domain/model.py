"""Решение по заявке и то, из чего оно состоит. Все типы неизменяемые."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .complaint import ValidComplaint, complaint_id_of
from .reasons import Finding, Impact
from .rows import RawRow
from .transaction import Transaction


class Verdict(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class MatchMethod(StrEnum):
    TRANSACTION_ID = "TRANSACTION_ID"
    ARN = "ARN"
    ATTRIBUTES = "ATTRIBUTES"
    NONE = "NONE"


class LinkRole(StrEnum):
    REFERENCED_BY_ID = "REFERENCED_BY_ID"
    REFERENCED_BY_ARN = "REFERENCED_BY_ARN"
    MATCHED_BY_ATTRIBUTES = "MATCHED_BY_ATTRIBUTES"
    CANDIDATE = "CANDIDATE"


@dataclass(frozen=True)
class Link:
    role: LinkRole
    transaction: Transaction


def with_links(links: tuple[Link, ...], role: LinkRole, transactions: Iterable[Transaction]) -> tuple[Link, ...]:
    """Добавляет транзакции с ролью (внутри роли — по transaction_id), уже привязанные пропускает."""
    seen = {link.transaction.key for link in links}
    new = []
    for t in sorted(transactions, key=lambda t: (t.label, t.source.row)):
        if t.key not in seen:
            new.append(Link(role, t))
            seen.add(t.key)
    return links + tuple(new)


@dataclass(frozen=True)
class Match:
    """Итог этапа 3: заявка однозначно сопоставлена с транзакцией."""
    complaint: ValidComplaint
    transaction: Transaction
    method: MatchMethod
    links: tuple[Link, ...]


@dataclass(frozen=True)
class Unmatched:
    method: MatchMethod = MatchMethod.NONE


UNMATCHED = Unmatched()


@dataclass(frozen=True)
class Related:
    """Первая заявка — для дублей и повторов."""
    complaint_id: str
    row: int

    @classmethod
    def to(cls, source: RawRow) -> Related:
        return cls(complaint_id_of(source), source.row)


@dataclass(frozen=True)
class Unrelated:
    pass


UNRELATED = Unrelated()


@dataclass(frozen=True)
class Decision:
    """Решение по одной строке файла заявок."""
    source: RawRow
    findings: tuple[Finding, ...]
    links: tuple[Link, ...] = ()
    match: Match | Unmatched = UNMATCHED
    related: Related | Unrelated = UNRELATED

    @classmethod
    def for_match(cls, match: Match, *findings: Finding, related: Related | Unrelated = UNRELATED) -> Decision:
        return cls(match.complaint.source, findings, match.links, match, related)

    @property
    def verdict(self) -> Verdict:
        """Хоть один ручной код → MANUAL; иначе (только AUTO или закрывающие) → AUTO."""
        if any(f.impact is Impact.MANUAL for f in self.findings):
            return Verdict.MANUAL
        return Verdict.AUTO

    @property
    def codes(self) -> list[str]:
        return [f.code.value for f in self.findings]

    @property
    def texts(self) -> list[str]:
        return [f.text for f in self.findings]
