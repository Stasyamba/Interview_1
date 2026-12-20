"""cli.py — спека: «Ошибки уровня файла» (результат не формируется, выдаётся список ошибок)."""
import pytest

from dispute.cli import main, now_utc, run_files
from dispute.domain.complaint import REQUIRED_COLUMNS as COMPLAINT_REQUIRED
from dispute.domain.transaction import REQUIRED_COLUMNS as TXN_REQUIRED
from dispute.ports import InputFileError
from tests.builders import ROOT, write_xlsx


def test_errors_of_both_files_are_reported_together(tmp_path):
    complaints = write_xlsx(tmp_path / "c.xlsx", COMPLAINT_REQUIRED)                      # нет строк
    txns = write_xlsx(tmp_path / "t.xlsx", TXN_REQUIRED, ["T1"], ["T1"])                  # дубль ID
    with pytest.raises(InputFileError) as e:
        run_files(complaints, txns, tmp_path, None, now_utc())
    assert [("нет ни одной строки" in e.value.errors[0]), ("T1 повторяется" in e.value.errors[1])] == [True, True]
    assert not list(tmp_path.glob("dispute_verdicts_*"))


def test_file_error_exit_code_2_and_list_in_stderr(tmp_path, capsys):
    assert main(["--complaints", "README.md", "--transactions", "README.md", "--out-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "результат не сформирован" in err and err.count("не .xlsx") == 2


def test_success_writes_result_and_prints_totals(tmp_path, capsys):
    code = main(["--complaints", str(ROOT / "Fraud_Complaints.xlsx"),
                 "--transactions", str(ROOT / "PSP_Transactions.xlsx"), "--out-dir", str(tmp_path)])
    assert code == 0 and len(list(tmp_path.glob("dispute_verdicts_*.xlsx"))) == 1
    assert "AUTO=7 MANUAL=93" in capsys.readouterr().out
