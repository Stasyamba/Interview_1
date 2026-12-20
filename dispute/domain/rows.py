"""Общие для заявок и транзакций типы: сырая строка файла и ссылка на транзакцию."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from .parsing import optional_text


@dataclass(frozen=True)
class RawRow:
    """Строка входного файла как есть: номер строки (заголовок = 1) и значения по колонкам."""
    row: int
    values: Mapping[str, object]

    @classmethod
    def of(cls, row: int, values: Mapping) -> RawRow:
        return cls(row, MappingProxyType(dict(values)))


class RefKind(StrEnum):
    """Признак, по которому заявка ссылается на транзакцию. Значение — имя колонки."""
    ID = "transaction_id"
    ARN = "acquirer_reference"


@dataclass(frozen=True)
class TxnRef:
    kind: RefKind
    value: str


def references(values: Mapping) -> tuple[TxnRef, ...]:
    """Заполненные ссылки строки в порядке приоритета: ID, затем ARN."""
    return tuple(TxnRef(kind, value) for kind in RefKind
                 if (value := optional_text(values.get(kind.value))))
