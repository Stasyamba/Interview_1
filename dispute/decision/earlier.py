"""Что этапы 2 и 4 видят о заявках, обработанных раньше текущей (только чтение)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..domain.model import Decision


@dataclass(frozen=True)
class Earlier:
    by_complaint_id: Mapping[str, Decision]   # первая строка с этим complaint_id
    by_transaction: Mapping[str, Decision]    # первая заявка, однозначно сопоставленная с транзакцией
