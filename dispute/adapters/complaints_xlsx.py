"""Адаптер входного файла заявок (.xlsx) → ComplaintSource."""
from __future__ import annotations

from pathlib import Path

from ..domain.model import COMPLAINT_REQUIRED, RawRow
from ..ports import InputFileError
from .xlsx_sheet import read_first_sheet


class ComplaintsXlsx:
    def __init__(self, path: Path):
        sheet = read_first_sheet(path, COMPLAINT_REQUIRED)
        if not sheet.rows:
            raise InputFileError([f"{sheet.name}: нет ни одной строки с данными"])
        self.name = sheet.name
        self._rows = sheet.rows

    def read(self) -> list[RawRow]:
        return list(self._rows)
