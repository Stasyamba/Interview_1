"""Справочники в коде совпадают с таблицами спеки.

Дано в каждом тесте: таблица, прочитанная из docs/spec.md. Поменяли требование — тест упадёт,
пока код не догонит.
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

# Как спека пишет влияние кода на вердикт
IMPACT_IN_SPEC = {"`MANUAL`": Impact.MANUAL, "ручной": Impact.MANUAL,
                  "`AUTO`": Impact.AUTO, "закрывающий": Impact.CLOSING}


class TestInputFiles:
    """«Входные данные: файл заявок» и «Входные данные: файл транзакций»."""

    @pytest.mark.parametrize("section, module", [
        ("Входные данные: файл заявок", complaint),
        ("Входные данные: файл транзакций", transaction),
    ], ids=["файл заявок", "файл транзакций"])
    def test_columns_and_which_are_required(self, section, module):
        # Дано: таблица колонок
        rows = table(section, "Колонка")

        # Тогда: те же колонки в том же порядке, те же обязательные
        assert module.COLUMNS == tuple(quoted(r["Колонка"])[0] for r in rows)
        assert set(module.REQUIRED_COLUMNS) == {quoted(r["Колонка"])[0] for r in rows if r["Обязательна"] == "да"}

    def test_complaint_reason_values(self):
        # Дано: таблица значений reason
        rows = table("Входные данные: файл заявок", "Значение")

        # Тогда: те же значения
        assert {quoted(r["Значение"])[0] for r in rows} == set(complaint.ComplaintReason)

    def test_transaction_statuses(self):
        # Дано: таблица статусов
        rows = table("Входные данные: файл транзакций", "Статус")

        # Тогда: те же статусы
        assert {quoted(r["Статус"])[0] for r in rows} == set(transaction.TxnStatus)


class TestReasonCatalog:
    """«Справочник причин»."""

    ROWS = table("Справочник причин", "Код")

    def test_number_of_codes(self):
        # Дано: «Всего 22 кода» и сама таблица
        declared = int(re.search(r"Всего (\d+) код", text("Справочник причин")).group(1))

        # Тогда: в таблице и в коде столько же
        assert declared == len(self.ROWS) == len(Code)

    @pytest.mark.parametrize("row", ROWS, ids=[quoted(r["Код"])[0] for r in ROWS])
    def test_impact_and_operator_text_of_code(self, row):
        # Дано: строка справочника
        code = Code(quoted(row["Код"])[0])

        # Когда: берём код из справочника в коде
        impact, template = CATALOG[code]

        # Тогда: то же влияние на вердикт и тот же текст
        # (подстановки в спеке по-русски — {поля}, в коде по-английски — {fields}: их не сравниваем)
        assert impact is IMPACT_IN_SPEC[row["Влияние на вердикт"]]
        assert _without_placeholders(template) == _without_placeholders(row["Текст для оператора"])


@pytest.mark.parametrize("section, first_header, impact_column", [
    ("Этапы 1–2", "Условие", "Вердикт"),
    ("Этап 3", "Результат поиска", "Вердикт"),
    ("Этапы 4–5", "Проверка", "Тип"),
], ids=["этап 2: дедупликация", "этап 3.3: по атрибутам", "этап 5: проверки"])
def test_codes_in_stage_tables_match_catalog(section, first_header, impact_column):
    # Дано: таблица этапа (строки без кода — «сопоставлено, дальше по этапам» — пропускаем)
    rows = [r for r in table(section, first_header) if r[impact_column] in IMPACT_IN_SPEC]

    # Тогда: у каждого кода то же влияние, что в справочнике
    for row in rows:
        for code in quoted(row["Код"]):
            assert CATALOG[Code(code)][0] is IMPACT_IN_SPEC[row[impact_column]], code


class TestOutputFile:
    """«Выходные данные: файл результата»."""

    def test_verdicts_sheet_columns(self):
        # Дано: таблица колонок листа Verdicts
        rows = table("Выходные данные", "Колонка")

        # Тогда: те же колонки в том же порядке
        assert VERDICT_COLUMNS == [name for r in rows for name in quoted(r["Колонка"])]

    def test_match_method_values(self):
        # Дано: описание колонки match_method
        [row] = [r for r in table("Выходные данные", "Колонка") if r["Колонка"] == "`match_method`"]

        # Тогда: те же значения
        assert set(quoted(row["Содержимое"])) == set(MatchMethod)

    def test_link_roles(self):
        # Дано: таблица link_role
        rows = table("Выходные данные", "`link_role`")

        # Тогда: те же роли в том же порядке
        assert [quoted(r["`link_role`"])[0] for r in rows] == list(LinkRole)


class TestParameters:
    """«Параметры и допущения»: значения по умолчанию."""

    DEFAULTS = {quoted(r["Параметр"])[0]: r["Значение по умолчанию"] for r in table("Параметры", "Параметр")}

    def test_refund_thresholds(self):
        # Дано: refund_threshold.<валюта> из таблицы параметров
        in_spec = {name.removeprefix("refund_threshold."): Decimal(value)
                   for name, value in self.DEFAULTS.items() if name.startswith("refund_threshold.")}

        # Тогда: те же пороги по умолчанию
        assert dict(DEFAULT_REFUND_THRESHOLDS) == in_spec

    def test_rules_version(self):
        # Тогда: та же версия правил
        assert RULES_VERSION == self.DEFAULTS["rules_version"]


def _without_placeholders(s: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", s)
