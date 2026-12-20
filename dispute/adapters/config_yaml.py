"""Адаптер конфигурации: YAML → Settings. Без файла — значения по умолчанию из спеки."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import yaml

from ..domain.settings import RULES_VERSION, Settings


def load_settings(path: Path | None) -> Settings:
    if path is None:
        return Settings()
    cfg = yaml.safe_load(path.read_text()) or {}
    thresholds = cfg.get("refund_threshold")
    return Settings(
        # секция задана → заменяет дефолты целиком
        refund_thresholds=Settings().refund_thresholds if thresholds is None else
        {str(cur).upper(): Decimal(str(v)) for cur, v in thresholds.items()},
        rules_version=str(cfg.get("rules_version", RULES_VERSION)),
    )
