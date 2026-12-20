"""adapters/report_xlsx.py — спека: «Выходные данные: файл результата»."""
from datetime import datetime

import openpyxl
import pytest

from dispute.adapters.report_xlsx import VERDICT_COLUMNS, ReportXlsx
from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.domain.settings import Settings
from dispute.ports import RunReport
from tests.builders import complaint_row, decide, txn

RUN_TIME = datetime(2026, 12, 18, 12, 30, 5)


@pytest.fixture(scope="module")
def workbook(tmp_path_factory):
    transactions = (txn(status="PENDING"), txn(row=3, transaction_id="T2", acquirer_reference="ARN2"))
    rows = (
        complaint_row(row=2, reason="FRAUD_SUSPECTED"),                                     # 2 кода, сопоставлена
        complaint_row(row=3, complaint_id="C2", transaction_id=None, acquirer_reference=None,
                      disputed_amount=50),                                              # NO_EXACT_MATCH
        complaint_row(row=4, complaint_id="C3", transaction_id="T2", acquirer_reference="ARN2"),  # основной поток
    )
    report = RunReport(RUN_TIME, Settings(), "complaints.xlsx", len(rows),
                       InMemoryTransactions(transactions, name="txns.xlsx"),
                       decide(*rows, txns=transactions))
    path = ReportXlsx(tmp_path_factory.mktemp("out")).write(report)
    return path, openpyxl.load_workbook(path)


def verdicts(workbook) -> list[dict]:
    rows = list(workbook[1]["Verdicts"].iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:]]


def test_file_name_has_run_time_in_utc(workbook):
    assert workbook[0].name == "dispute_verdicts_20261218_123005.xlsx"


def test_three_sheets_with_frozen_header_and_autofilter(workbook):
    wb = workbook[1]
    assert wb.sheetnames == ["Verdicts", "Linked_Transactions", "Run_Info"]
    for sheet in wb.worksheets:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref


class TestVerdictsSheet:
    def test_one_row_per_input_row_in_file_order(self, workbook):
        assert list(next(workbook[1]["Verdicts"].iter_rows(values_only=True))) == VERDICT_COLUMNS
        assert [v["source_row"] for v in verdicts(workbook)] == [2, 3, 4]

    def test_several_values_in_cell_separated_by_semicolon_texts_by_newline(self, workbook):
        v = verdicts(workbook)[0]
        assert v["reason_codes"] == "UNCONFIRMED_FRAUD; TXN_PENDING"
        assert v["reason_text"].count("\n") == 1

    def test_transaction_fields_only_for_unambiguous_match(self, workbook):
        matched, unmatched, _ = verdicts(workbook)
        assert (matched["match_method"], matched["txn_status"]) == ("TRANSACTION_ID", "PENDING")
        assert (unmatched["match_method"], unmatched["txn_status"]) == ("NONE", None)
        assert unmatched["linked_transaction_ids"] == "T1; T2"

    def test_refund_threshold_only_for_main_flow(self, workbook):
        assert [v["refund_threshold"] for v in verdicts(workbook)] == [None, None, 100]


def test_linked_transactions_one_row_per_pair_with_original_columns(workbook):
    rows = list(workbook[1]["Linked_Transactions"].iter_rows(values_only=True))
    assert rows[0][:4] == ("source_row", "complaint_id", "link_role", "transaction_id")
    assert [(r[0], r[2], r[3]) for r in rows[1:]] == [
        (2, "REFERENCED_BY_ID", "T1"),
        (3, "CANDIDATE", "T1"), (3, "CANDIDATE", "T2"),
        (4, "REFERENCED_BY_ID", "T2"),
    ]


def test_run_info(workbook):
    info = dict(workbook[1]["Run_Info"].iter_rows(min_row=2, values_only=True))
    assert info["run_time_utc"] == "2026-12-18 12:30:05"
    assert (info["complaints_file"], info["complaints_rows"]) == ("complaints.xlsx", 3)
    assert (info["transactions_file"], info["transactions_rows"]) == ("txns.xlsx", 2)
    assert info["rules_version"] == "1.0" and info["refund_threshold.EUR"] == 100
    assert (info["verdict.AUTO"], info["verdict.MANUAL"]) == (0, 3)
    assert info["code.NO_EXACT_MATCH"] == 1
