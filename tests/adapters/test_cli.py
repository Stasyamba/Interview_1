"""Модуль cli.py.

Спека: «Ошибки уровня файла» — «запуск останавливается и результат не формируется. Система выдаёт список ошибок».
"""
import pytest

from dispute.cli import main, now_utc, run_files
from dispute.domain.complaint import REQUIRED_COLUMNS as COMPLAINT_COLUMNS
from dispute.domain.transaction import REQUIRED_COLUMNS as TRANSACTION_COLUMNS
from dispute.ports import InputFileError
from tests.builders import ROOT, write_xlsx


def test_errors_in_both_files_are_reported_together(tmp_path):
    # Дано: в файле заявок нет строк, в файле транзакций повторяется T1
    complaints = write_xlsx(tmp_path / "c.xlsx", COMPLAINT_COLUMNS)
    txns = write_xlsx(tmp_path / "t.xlsx", TRANSACTION_COLUMNS, ["T1"], ["T1"])

    # Когда: запускаем обработку
    with pytest.raises(InputFileError) as error:
        run_files(complaints, txns, tmp_path, None, now_utc())

    # Тогда: обе ошибки в одном списке, файл результата не создан
    assert "нет ни одной строки" in error.value.errors[0]
    assert "T1 повторяется" in error.value.errors[1]
    assert not list(tmp_path.glob("dispute_verdicts_*"))


def test_file_error_gives_exit_code_2_and_list_in_stderr(tmp_path, capsys):
    # Дано: оба входных файла — не xlsx
    args = ["--complaints", "README.md", "--transactions", "README.md", "--out-dir", str(tmp_path)]

    # Когда: запускаем CLI
    exit_code = main(args)

    # Тогда: код 2, обе ошибки в stderr
    err = capsys.readouterr().err
    assert exit_code == 2
    assert "результат не сформирован" in err and err.count("не .xlsx") == 2


def test_successful_run_writes_result_and_prints_totals(tmp_path, capsys):
    # Дано: контрольные файлы из репозитория
    args = ["--complaints", str(ROOT / "Fraud_Complaints.xlsx"),
            "--transactions", str(ROOT / "PSP_Transactions.xlsx"), "--out-dir", str(tmp_path)]

    # Когда: запускаем CLI
    exit_code = main(args)

    # Тогда: код 0, один файл результата, итоги в stdout
    assert exit_code == 0
    assert len(list(tmp_path.glob("dispute_verdicts_*.xlsx"))) == 1
    assert "AUTO=7 MANUAL=93" in capsys.readouterr().out
