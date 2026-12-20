"""Параметры запуска (спека: «Параметры и допущения»)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType

RULES_VERSION = "1.0"
DEFAULT_REFUND_THRESHOLDS: Mapping[str, Decimal] = MappingProxyType(
    {"EUR": Decimal("100"), "USD": Decimal("100"), "GBP": Decimal("100")})


@dataclass(frozen=True)
class Settings:
    # Порог суммы по валюте: строго ниже → REFUND_RECOMMENDED; валюты нет в списке → EVIDENCE_REQUIRED
    refund_thresholds: Mapping[str, Decimal] = field(default_factory=lambda: DEFAULT_REFUND_THRESHOLDS)
    rules_version: str = RULES_VERSION
