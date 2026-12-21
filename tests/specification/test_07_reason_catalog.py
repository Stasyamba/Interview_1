"""Спецификация, раздел «Справочник причин».

Весь справочник — domain/reasons.py: Code (коды), CATALOG (влияние на вердикт и текст для оператора),
Finding.text (подстановка значений в текст).
"""
import re

import pytest

from dispute.domain import reasons
from dispute.domain.reasons import CATALOG, Code, Finding, Impact
from tests import spec_marks as spec
from tests.spec_tables import quoted, table, text

pytestmark = spec.section("Справочник причин")

# Как спека пишет влияние кода на вердикт
IMPACT_IN_SPEC = {"`MANUAL`": Impact.MANUAL, "ручной": Impact.MANUAL,
                  "`AUTO`": Impact.AUTO, "закрывающий": Impact.CLOSING}
CATALOG_ROWS = table("Справочник причин", "Код")


@spec.item("Коды, влияние на вердикт и тексты", implemented_by=[reasons, Finding.text.fget])
class TestCatalog:
    """Таблица справочника: код, влияние на вердикт, текст для оператора."""

    def test_number_of_codes(self):
        """«Всего N кодов» в спеке — столько же в таблице и в коде"""
        # Дано: заявленное число кодов
        declared = int(re.search(r"Всего (\d+) код", text("Справочник причин")).group(1))

        # Тогда: в таблице и в коде столько же
        assert declared == len(CATALOG_ROWS) == len(Code)

    @pytest.mark.parametrize("row", CATALOG_ROWS, ids=[quoted(r["Код"])[0] for r in CATALOG_ROWS])
    def test_code(self, row):
        """влияние на вердикт и текст для оператора — как в справочнике"""
        # Дано: строка справочника
        impact, template = CATALOG[Code(quoted(row["Код"])[0])]

        # Тогда: то же влияние и тот же текст (подстановки в спеке по-русски, в коде по-английски — их не сравниваем)
        assert impact is IMPACT_IN_SPEC[row["Влияние на вердикт"]]
        assert _without_placeholders(template) == _without_placeholders(row["Текст для оператора"])


@spec.item("Коды в таблицах этапов совпадают со справочником", implemented_by=[reasons])
@pytest.mark.parametrize("section, first_header, impact_column", [
    ("Этапы 1–2", "Условие", "Вердикт"),
    ("Этап 3", "Результат поиска", "Вердикт"),
    ("Этапы 4–5", "Проверка", "Тип"),
], ids=["этап 2: дедупликация", "этап 3.3: по атрибутам", "этап 5: проверки"])
def test_codes_in_stage_tables(section, first_header, impact_column):
    """у кода в таблице этапа то же влияние, что в справочнике"""
    # Дано: таблица этапа (строки без кода — «сопоставлено, дальше по этапам» — пропускаем)
    rows = [r for r in table(section, first_header) if r[impact_column] in IMPACT_IN_SPEC]

    # Тогда: влияние каждого кода совпадает со справочником
    for row in rows:
        for code in quoted(row["Код"]):
            assert CATALOG[Code(code)][0] is IMPACT_IN_SPEC[row[impact_column]], code


def _without_placeholders(s: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", s)
