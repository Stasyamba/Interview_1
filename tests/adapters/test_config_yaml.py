"""adapters/config_yaml.py — спека: «Параметры и допущения» (пороги по валютам, версия правил)."""
from decimal import Decimal

from dispute.adapters.config_yaml import load_settings
from tests.builders import ROOT


def test_without_config_defaults_from_spec():
    s = load_settings(None)
    assert dict(s.refund_thresholds) == {"EUR": 100, "USD": 100, "GBP": 100} and s.rules_version == "1.0"


def test_config_section_replaces_defaults_entirely(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("rules_version: '2.0'\nrefund_threshold:\n  usd: 50\n")
    s = load_settings(cfg)
    assert dict(s.refund_thresholds) == {"USD": Decimal(50)} and s.rules_version == "2.0"


def test_example_config_matches_defaults():
    assert load_settings(ROOT / "config.example.yaml") == load_settings(None)
