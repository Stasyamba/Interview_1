"""Модуль adapters/config_yaml.py.

Спека: «Параметры и допущения» — пороги по валютам и версия правил.
"""
from decimal import Decimal

from dispute.adapters.config_yaml import load_settings
from tests.builders import ROOT


def test_without_config_defaults_from_spec_are_used():
    # Дано: конфиг не передан
    # Когда: загружаем настройки
    settings = load_settings(None)

    # Тогда: порог 100 для EUR, USD, GBP и версия 1.0
    assert dict(settings.refund_thresholds) == {"EUR": 100, "USD": 100, "GBP": 100}
    assert settings.rules_version == "1.0"


def test_threshold_section_in_config_replaces_defaults_entirely(tmp_path):
    # Дано: в конфиге порог только для USD
    config = tmp_path / "c.yaml"
    config.write_text("rules_version: '2.0'\nrefund_threshold:\n  usd: 50\n")

    # Когда: загружаем настройки
    settings = load_settings(config)

    # Тогда: остался только USD, версия из файла
    assert dict(settings.refund_thresholds) == {"USD": Decimal(50)}
    assert settings.rules_version == "2.0"


def test_example_config_matches_defaults():
    # Дано / Когда: загружаем config.example.yaml из репозитория
    # Тогда: он совпадает с настройками по умолчанию
    assert load_settings(ROOT / "config.example.yaml") == load_settings(None)
