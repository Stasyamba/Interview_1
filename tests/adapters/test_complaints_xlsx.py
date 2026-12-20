"""adapters/complaints_xlsx.py — спека: «Входные данные: файл заявок» и «Ошибки уровня файла»."""
import openpyxl
import pytest

from dispute.adapters.complaints_xlsx import ComplaintsXlsx
from dispute.domain.complaint import REQUIRED_COLUMNS
from dispute.ports import InputFileError
from tests.builders import COMPLAINT, write_xlsx


def test_reads_first_sheet_with_any_column_order_and_extra_columns(tmp_path):
    header = ["extra", *reversed(COMPLAINT)]
    path = write_xlsx(tmp_path / "c.xlsx", header, ["x", *reversed(COMPLAINT.values())])
    wb = openpyxl.load_workbook(path)
    wb.create_sheet("second").append(["ignored"])
    wb.save(path)

    [row] = ComplaintsXlsx(path).read()
    assert row.values["complaint_id"] == "C1" and row.values["card_token"] == "CARD"


def test_blank_rows_are_skipped_but_row_numbers_are_kept(tmp_path):
    path = write_xlsx(tmp_path / "c.xlsx", COMPLAINT, COMPLAINT.values(), [None] * len(COMPLAINT),
                      COMPLAINT.values())
    assert [r.row for r in ComplaintsXlsx(path).read()] == [2, 4]


def test_header_names_are_trimmed_and_case_insensitive(tmp_path):
    path = write_xlsx(tmp_path / "c.xlsx", [f" {c.upper()} " for c in COMPLAINT], COMPLAINT.values())
    assert ComplaintsXlsx(path).read()[0].values["complaint_id"] == "C1"


class TestFileLevelErrors:
    """«Ошибки уровня файла»: запуск останавливается."""

    def test_not_xlsx(self, tmp_path):
        (tmp_path / "c.csv").write_text("complaint_id\n")
        with pytest.raises(InputFileError, match="не .xlsx"):
            ComplaintsXlsx(tmp_path / "c.csv")

    def test_unreadable_file(self, tmp_path):
        (tmp_path / "c.xlsx").write_text("not a zip")
        with pytest.raises(InputFileError, match="не читается"):
            ComplaintsXlsx(tmp_path / "c.xlsx")

    def test_missing_required_column(self, tmp_path):
        path = write_xlsx(tmp_path / "c.xlsx", [c for c in COMPLAINT if c != "currency"], ["x"] * 10)
        with pytest.raises(InputFileError, match="нет обязательных колонок: currency"):
            ComplaintsXlsx(path)

    def test_no_data_rows(self, tmp_path):
        path = write_xlsx(tmp_path / "c.xlsx", REQUIRED_COLUMNS)
        with pytest.raises(InputFileError, match="нет ни одной строки"):
            ComplaintsXlsx(path)
