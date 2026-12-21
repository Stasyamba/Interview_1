"""Спецификация, раздел «Входные данные: файл заявок».

Файл читает адаптер входного файла заявок (adapters/complaints_xlsx.py поверх adapters/xlsx_sheet.py);
состав колонок и разбор строки — domain/complaint.py. Что бывает с пустыми и неверными полями —
в разделе «Этапы 1–2», файл test_04_stage_1_validation.py.
"""
import openpyxl

from dispute.adapters.complaints_xlsx import ComplaintsXlsx
from dispute.adapters.xlsx_sheet import read_first_sheet
from dispute.domain import complaint
from tests import spec_marks as spec
from tests.builders import COMPLAINT_DEFAULTS, write_xlsx
from tests.spec_tables import quoted, table

pytestmark = spec.section("Входные данные: файл заявок")

HEADER, VALUES = list(COMPLAINT_DEFAULTS), list(COMPLAINT_DEFAULTS.values())


@spec.item("Колонки файла заявок", implemented_by=[complaint])
class TestColumns:
    """Таблица колонок: имя, формат, обязательность. Таблица значений reason."""

    def test_columns_and_required_columns(self):
        """колонки и обязательные колонки — как в таблице спеки"""
        # Дано: таблица колонок из спеки
        rows = table("Входные данные: файл заявок", "Колонка")

        # Тогда: в коде те же колонки в том же порядке и те же обязательные
        assert complaint.COLUMNS == tuple(quoted(r["Колонка"])[0] for r in rows)
        assert set(complaint.REQUIRED_COLUMNS) == {quoted(r["Колонка"])[0] for r in rows if r["Обязательна"] == "да"}

    def test_reason_values(self):
        """значения reason — как в таблице спеки"""
        # Дано: таблица значений reason из спеки
        rows = table("Входные данные: файл заявок", "Значение")

        # Тогда: в коде те же значения
        assert {quoted(r["Значение"])[0] for r in rows} == set(complaint.ComplaintReason)


@spec.item("Чтение файла", implemented_by=[ComplaintsXlsx, read_first_sheet])
class TestReading:
    """«Система читает первый лист, в первой строке — заголовки с именами колонок из таблицы ниже.
    Порядок колонок любой, лишние колонки игнорируются, пустые строки пропускаются.»"""

    def test_first_sheet_any_column_order_extra_columns_ignored(self, tmp_path):
        """читается первый лист; порядок колонок любой; лишние колонки не мешают"""
        # Дано: колонки в обратном порядке, лишняя колонка и второй лист
        path = write_xlsx(tmp_path / "c.xlsx", ["extra", *reversed(HEADER)], ["x", *reversed(VALUES)])
        wb = openpyxl.load_workbook(path)
        wb.create_sheet("второй").append(["не читается"])
        wb.save(path)

        # Когда: читаем файл
        [row] = ComplaintsXlsx(path).read()

        # Тогда: значения разложены по своим колонкам
        assert (row.values["complaint_id"], row.values["card_token"]) == ("C1", "CARD")

    def test_blank_rows_are_skipped(self, tmp_path):
        """пустые строки пропускаются, номера строк остаются как в файле"""
        # Дано: данные в строках 2 и 4, строка 3 пустая
        path = write_xlsx(tmp_path / "c.xlsx", HEADER, VALUES, [None] * len(HEADER), VALUES)

        # Когда: читаем файл
        rows = ComplaintsXlsx(path).read()

        # Тогда: две строки с номерами 2 и 4 (это source_row в результате)
        assert [r.row for r in rows] == [2, 4]
