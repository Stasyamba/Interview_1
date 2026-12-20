"""Модуль adapters/complaints_xlsx.py — адаптер к входному файлу заявок.

Спека: «Входные данные: файл заявок» и «Ошибки уровня файла».
"""
import openpyxl
import pytest

from dispute.adapters.complaints_xlsx import ComplaintsXlsx
from dispute.domain.complaint import REQUIRED_COLUMNS
from dispute.ports import InputFileError
from tests.builders import COMPLAINT_DEFAULTS, write_xlsx

HEADER, VALUES = list(COMPLAINT_DEFAULTS), list(COMPLAINT_DEFAULTS.values())


def test_any_column_order_extra_columns_and_only_first_sheet(tmp_path):
    """«Порядок колонок любой, лишние колонки игнорируются»; «Система читает первый лист»."""
    # Дано: колонки в обратном порядке, лишняя колонка и второй лист
    path = write_xlsx(tmp_path / "c.xlsx", ["extra", *reversed(HEADER)], ["x", *reversed(VALUES)])
    wb = openpyxl.load_workbook(path)
    wb.create_sheet("второй").append(["не читается"])
    wb.save(path)

    # Когда: читаем файл
    [row] = ComplaintsXlsx(path).read()

    # Тогда: значения разложены по своим колонкам
    assert (row.values["complaint_id"], row.values["card_token"]) == ("C1", "CARD")


def test_blank_rows_are_skipped_and_row_numbers_kept(tmp_path):
    """«пустые строки пропускаются»; source_row — номер строки в файле."""
    # Дано: строки 2 и 4 с данными, строка 3 пустая
    path = write_xlsx(tmp_path / "c.xlsx", HEADER, VALUES, [None] * len(HEADER), VALUES)

    # Когда: читаем файл
    rows = ComplaintsXlsx(path).read()

    # Тогда: две строки, номера как в файле
    assert [r.row for r in rows] == [2, 4]


def test_header_is_trimmed_and_case_insensitive(tmp_path):
    # Дано: заголовки в верхнем регистре и с пробелами
    path = write_xlsx(tmp_path / "c.xlsx", [f" {c.upper()} " for c in HEADER], VALUES)

    # Когда: читаем файл
    [row] = ComplaintsXlsx(path).read()

    # Тогда: колонки распознаны
    assert row.values["complaint_id"] == "C1"


class TestFileLevelErrors:
    """«Ошибки уровня файла»: запуск останавливается, результат не формируется."""

    def test_not_xlsx(self, tmp_path):
        # Дано: файл заявок в CSV
        (tmp_path / "c.csv").write_text("complaint_id\n")

        # Когда / Тогда: ошибка «не .xlsx»
        with pytest.raises(InputFileError, match="не .xlsx"):
            ComplaintsXlsx(tmp_path / "c.csv")

    def test_unreadable_file(self, tmp_path):
        # Дано: файл с расширением .xlsx, но не Excel
        (tmp_path / "c.xlsx").write_text("not a zip")

        # Когда / Тогда: ошибка «не читается»
        with pytest.raises(InputFileError, match="не читается"):
            ComplaintsXlsx(tmp_path / "c.xlsx")

    def test_missing_required_column(self, tmp_path):
        # Дано: нет колонки currency
        path = write_xlsx(tmp_path / "c.xlsx", [c for c in HEADER if c != "currency"], ["x"] * 10)

        # Когда / Тогда: ошибка с именем колонки
        with pytest.raises(InputFileError, match="нет обязательных колонок: currency"):
            ComplaintsXlsx(path)

    def test_no_data_rows(self, tmp_path):
        # Дано: только заголовок
        path = write_xlsx(tmp_path / "c.xlsx", REQUIRED_COLUMNS)

        # Когда / Тогда: ошибка «нет ни одной строки»
        with pytest.raises(InputFileError, match="нет ни одной строки"):
            ComplaintsXlsx(path)
