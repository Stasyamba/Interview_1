"""Чтение первого листа xlsx: заголовки в первой строке, пустые строки пропускаются."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import openpyxl

from ..domain.rows import RawRow
from ..ports import InputFileError


@dataclass(frozen=True)
class Sheet:
    name: str
    header: tuple[str, ...]
    rows: tuple[RawRow, ...]


def read_first_sheet(path: Path, required_columns: list[str]) -> Sheet:
    if path.suffix.lower() != ".xlsx":
        raise InputFileError([f"{path.name}: не .xlsx файл"])
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 — любой сбой чтения = ошибка уровня файла
        raise InputFileError([f"{path.name}: файл не читается ({e})"]) from e
    try:
        rows = wb.worksheets[0].iter_rows(values_only=True)
        header = tuple(_column_name(h) for h in next(rows, None) or ())
        missing = [c for c in required_columns if c not in header]
        if missing:
            raise InputFileError([f"{path.name}: нет обязательных колонок: {', '.join(missing)}"])
        data = tuple(RawRow.of(i, {h: v for h, v in zip(header, values) if h})
                     for i, values in enumerate(rows, start=2) if not _is_blank(values))
    finally:
        wb.close()
    return Sheet(path.name, header, data)


def _column_name(value) -> str:
    return str(value).strip().lower() if value is not None else ""


def _is_blank(values) -> bool:
    return all(v is None or (isinstance(v, str) and not v.strip()) for v in values)
