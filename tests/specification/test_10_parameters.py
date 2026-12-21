"""Спецификация, раздел «Параметры и допущения».

Значения по умолчанию — domain/settings.py; из YAML их читает adapters/config_yaml.py;
порог применяет decision/assessment.main_flow (раздел «Этапы 4–5»).
"""
from datetime import datetime
from decimal import Decimal

import openpyxl

from dispute.adapters.config_yaml import load_settings
from dispute.cli import run_files
from dispute.decision import processor
from dispute.domain import settings as settings_module
from dispute.domain.settings import DEFAULT_REFUND_THRESHOLDS, RULES_VERSION
from tests import spec_marks as spec
from tests.builders import ROOT, a_complaint, a_transaction, process_complaints
from tests.spec_tables import quoted, table

pytestmark = spec.section("Параметры и допущения")

DEFAULTS = {quoted(r["Параметр"])[0]: r["Значение по умолчанию"] for r in table("Параметры", "Параметр")}


@spec.item("Параметры по умолчанию", implemented_by=[settings_module, load_settings])
class TestDefaults:
    """Таблица параметров. «Пороги задаются отдельно для каждой валюты.»"""

    def test_refund_thresholds(self):
        """refund_threshold.<валюта> — как в таблице"""
        in_spec = {name.removeprefix("refund_threshold."): Decimal(value)
                   for name, value in DEFAULTS.items() if name.startswith("refund_threshold.")}
        assert dict(DEFAULT_REFUND_THRESHOLDS) == in_spec

    def test_rules_version(self):
        """rules_version — как в таблице"""
        assert RULES_VERSION == DEFAULTS["rules_version"]

    def test_without_config_defaults_are_used(self):
        """без файла настроек действуют значения по умолчанию"""
        assert load_settings(None).refund_thresholds == DEFAULT_REFUND_THRESHOLDS

    def test_config_replaces_thresholds(self, tmp_path):
        """секция порогов в config.yaml заменяет значения по умолчанию целиком"""
        # Дано: в конфиге порог только для USD и своя версия правил
        config = tmp_path / "c.yaml"
        config.write_text("rules_version: '2.0'\nrefund_threshold:\n  usd: 50\n")

        # Когда: загружаем настройки
        settings = load_settings(config)

        # Тогда: остался только USD, версия из файла
        assert dict(settings.refund_thresholds) == {"USD": Decimal(50)}
        assert settings.rules_version == "2.0"

    def test_example_config_matches_defaults(self):
        """config.example.yaml совпадает со значениями по умолчанию"""
        assert load_settings(ROOT / "config.example.yaml") == load_settings(None)


@spec.item("Допущения", implemented_by=[processor.process, run_files])
class TestAssumptions:
    """«Повторный запуск с теми же файлами даёт тот же результат. Заявки из разных запусков не связываются.
    card_scheme на вердикт не влияет.»"""

    def test_same_files_give_same_result(self, tmp_path):
        """повторный запуск с теми же файлами даёт тот же результат"""
        # Когда: дважды обрабатываем контрольные файлы
        paths = [run_files(ROOT / "Fraud_Complaints.xlsx", ROOT / "PSP_Transactions.xlsx", tmp_path / str(i),
                           None, datetime(2026, 12, 18, 12, 0, 0))[0] for i in (1, 2)]

        # Тогда: листы решений и привязок совпадают ячейка в ячейку
        a, b = (openpyxl.load_workbook(p) for p in paths)
        for sheet in ("Verdicts", "Linked_Transactions"):
            assert list(a[sheet].values) == list(b[sheet].values)

    def test_complaints_from_different_runs_are_not_linked(self):
        """дубли и повторы ищутся только внутри одного файла заявок"""
        # Дано: та же заявка в двух отдельных запусках
        first_run = process_complaints(a_complaint(), known_transactions=(a_transaction("T1"),))
        second_run = process_complaints(a_complaint(), known_transactions=(a_transaction("T1"),))

        # Тогда: во втором запуске она не дубль и не повтор
        assert first_run[0].codes == second_run[0].codes == ["EVIDENCE_REQUIRED"]

    def test_card_scheme_does_not_affect_verdict(self):
        """card_scheme на вердикт не влияет: правила одинаковы для Visa и Mastercard"""
        # Когда: одна и та же заявка на транзакцию Visa и на транзакцию Mastercard
        visa, mastercard = (process_complaints(a_complaint(), known_transactions=(a_transaction("T1", card_scheme=s),))[0]
                            for s in ("VISA", "MASTERCARD"))

        # Тогда: одинаковые коды и вердикт
        assert (visa.codes, visa.verdict) == (mastercard.codes, mastercard.verdict)
