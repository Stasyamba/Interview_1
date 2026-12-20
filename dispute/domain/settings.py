"""Параметры запуска (спека: «Параметры и допущения»)."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

RULES_VERSION = "1.0"


def _default_thresholds() -> dict[str, Decimal]:
    return {"EUR": Decimal("100"), "USD": Decimal("100"), "GBP": Decimal("100")}


@dataclass(frozen=True)
class Settings:
    refund_thresholds: dict[str, Decimal] = field(default_factory=_default_thresholds)
    rules_version: str = RULES_VERSION

    def threshold_for(self, currency: str) -> Decimal | None:
        return self.refund_thresholds.get(currency)
