"""Адаптер конфигурации: YAML → Settings. Без файла — значения по умолчанию из спеки."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import yaml

from ..domain.settings import DEFAULT_REFUND_THRESHOLDS, RULES_VERSION, Settings


def load_settings(path: Path | None) -> Settings:
    cfg = yaml.safe_load(path.read_text()) or {} if path else {}
    thresholds = cfg.get("refund_threshold")
    return Settings(
        # секция задана → заменяет дефолты целиком
        refund_thresholds=DEFAULT_REFUND_THRESHOLDS if thresholds is None else
        MappingProxyType({str(cur).upper(): Decimal(str(v)) for cur, v in thresholds.items()}),
        rules_version=str(cfg.get("rules_version", RULES_VERSION)),
    )
