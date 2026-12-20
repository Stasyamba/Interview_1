"""Справочники кода совпадают с таблицами спеки (docs/spec.md).

Таблицы читаются из спеки: поменяли требование — тест упадёт, пока код не догонит.
"""
import re
from decimal import Decimal

import pytest

from dispute.adapters.report_xlsx import VERDICT_COLUMNS
from dispute.domain import complaint, transaction
from dispute.domain.model import LinkRole, MatchMethod
from dispute.domain.reasons import CATALOG, Code, Impact
from dispute.domain.settings import DEFAULT_REFUND_THRESHOLDS, RULES_VERSION
from tests.spec.spec_tables import quoted, table, text

IMPACT_WORDS = {"`MANUAL`": Impact.MANUAL, "`AUTO`": Impact.AUTO, "закрывающий": Impact.CLOSING,
                "ручной": Impact.MANUAL}


class TestInputFiles:
    """«Входные данные: файл заявок» и «Входные данные: файл транзакций»."""

    @pytest.mark.parametrize("section, module", [
        ("Входные данные: файл заявок", complaint),
        ("Входные данные: файл транзакций", transaction),
    ], ids=["файл заявок", "файл транзакций"])
    def test_columns_and_required_columns(self, section, module):
        rows = table(section, "Колонка")
        assert module.COLUMNS == tuple(quoted(r["Колонка"])[0] for r in rows)
        assert set(module.REQUIRED_COLUMNS) == {quoted(r["Колонка"])[0] for r in rows if r["Обязательна"] == "да"}

    def test_complaint_reason_values(self):
        rows = table("Входные данные: файл заявок", "Значение")
        assert {quoted(r["Значение"])[0] for r in rows} == set(complaint.ComplaintReason)

    def test_transaction_statuses(self):
        rows = table("Входные данные: файл транзакций", "Статус")
        assert {quoted(r["Статус"])[0] for r in rows} == set(transaction.TxnStatus)


class TestReasonCatalog:
    """«Справочник причин»: коды, влияние на вердикт, тексты для оператора."""

    ROWS = table("Справочник причин", "Код")

    def test_declared_number_of_codes(self):
        declared = int(re.search(r"Всего (\d+) код", text("Справочник причин")).group(1))
        assert declared == len(self.ROWS) == len(Code)

    @pytest.mark.parametrize("row", ROWS, ids=[quoted(r["Код"])[0] for r in ROWS])
    def test_code_impact_and_text(self, row):
        code = Code(quoted(row["Код"])[0])
        impact, template = CATALOG[code]
        assert impact is IMPACT_WORDS[row["Влияние на вердикт"]]
        # подстановки в спеке по-русски ({поля}), в коде — по-английски ({fields}): сравниваем текст без них
        assert _without_placeholders(template) == _without_placeholders(row["Текст для оператора"])


class TestStageTables:
    """Коды и типы в таблицах этапов совпадают со справочником."""

    @pytest.mark.parametrize("section, first_header, code_col, impact_col", [
        ("Этапы 1–2", "Условие", "Код", "Вердикт"),
        ("Этап 3", "Результат поиска", "Код", "Вердикт"),
        ("Этапы 4–5", "Проверка", "Код", "Тип"),
    ], ids=["этап 2: дедупликация", "этап 3.3: по атрибутам", "этап 5: проверки"])
    def test_stage_table_codes(self, section, first_header, code_col, impact_col):
        for row in table(section, first_header):
            if row[impact_col] not in IMPACT_WORDS:   # строка без кода: «сопоставлено, дальше по этапам»
                continue
            for code in quoted(row[code_col]):
                assert CATALOG[Code(code)][0] is IMPACT_WORDS[row[impact_col]], code


class TestOutputFile:
    """«Выходные данные: файл результата»."""

    def test_verdicts_sheet_columns(self):
        rows = table("Выходные данные", "Колонка")
        assert VERDICT_COLUMNS == [name for r in rows for name in quoted(r["Колонка"])]

    def test_match_methods(self):
        [row] = [r for r in table("Выходные данные", "Колонка") if r["Колонка"] == "`match_method`"]
        assert set(quoted(row["Содержимое"])) == set(MatchMethod)

    def test_link_roles(self):
        rows = table("Выходные данные", "`link_role`")
        assert [quoted(r["`link_role`"])[0] for r in rows] == list(LinkRole)


class TestParameters:
    """«Параметры и допущения»: значения по умолчанию."""

    ROWS = {quoted(r["Параметр"])[0]: r["Значение по умолчанию"] for r in table("Параметры", "Параметр")}

    def test_refund_thresholds(self):
        spec = {k.removeprefix("refund_threshold."): Decimal(v)
                for k, v in self.ROWS.items() if k.startswith("refund_threshold.")}
        assert dict(DEFAULT_REFUND_THRESHOLDS) == spec

    def test_rules_version(self):
        assert RULES_VERSION == self.ROWS["rules_version"]


def _without_placeholders(s: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", s)
