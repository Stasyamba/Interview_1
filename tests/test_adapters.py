"""Адаптеры: ошибки уровня файла и конфигурация."""
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from dispute.adapters.config_yaml import load_settings
from dispute.cli import main, now_utc, run_files
from dispute.domain.complaint import REQUIRED_COLUMNS as COMPLAINT_REQUIRED
from dispute.domain.transaction import REQUIRED_COLUMNS as TXN_REQUIRED
from dispute.ports import InputFileError

ROOT = Path(__file__).resolve().parent.parent


def xlsx(path: Path, header, *rows) -> Path:
    wb = openpyxl.Workbook()
    wb.active.append(header)
    for r in rows:
        wb.active.append(r)
    wb.save(path)
    return path


def test_errors_from_both_files_are_collected(tmp_path):
    complaints = xlsx(tmp_path / "c.xlsx", COMPLAINT_REQUIRED)                     # нет строк
    txns = xlsx(tmp_path / "t.xlsx", TXN_REQUIRED, ["T1"], ["T1"])                 # дубль ID
    with pytest.raises(InputFileError) as e:
        run_files(complaints, txns, tmp_path, None, now_utc())
    assert len(e.value.errors) == 2
    assert "нет ни одной строки" in e.value.errors[0]
    assert "T1 повторяется" in e.value.errors[1]


def test_missing_column_and_not_xlsx(tmp_path):
    complaints = xlsx(tmp_path / "c.xlsx", ["complaint_id"], ["C1"])
    with pytest.raises(InputFileError) as e:
        run_files(complaints, ROOT / "README.md", tmp_path, None, now_utc())
    assert "нет обязательных колонок" in e.value.errors[0]
    assert "не .xlsx" in e.value.errors[1]


def test_cli_exit_code_on_file_error(tmp_path, capsys):
    assert main(["--complaints", "README.md", "--transactions", "README.md"]) == 2
    assert "результат не сформирован" in capsys.readouterr().err


def test_config_replaces_thresholds(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("rules_version: '2.0'\nrefund_threshold:\n  usd: 50\n")
    s = load_settings(cfg)
    assert s.refund_thresholds == {"USD": Decimal(50)} and s.rules_version == "2.0"
    assert load_settings(None).refund_thresholds["EUR"] == Decimal(100)
