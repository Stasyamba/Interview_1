"""Контрольный пример из спеки (docs/spec.md, «Контрольный пример»): совпадение строка в строку."""
from collections import Counter
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest

from dispute.cli import run_files

ROOT = Path(__file__).resolve().parent.parent

# (complaint_id, source_row) -> (verdict, codes, linked transaction ids)
CONTROL = {
    ("FC-00002", 93): ("AUTO", ["DUPLICATE_MESSAGE"], ["TXN-000002"]),
    ("FC-00001", 99): ("AUTO", ["REPEAT_FOR_TRANSACTION"], ["TXN-000001"]),
    ("FC-00040", 82): ("AUTO", ["REPEAT_FOR_TRANSACTION"], ["TXN-000027"]),
    ("FC-00037", 37): ("AUTO", ["WITHDRAWN"], ["TXN-000040"]),
    ("FC-00023", 62): ("AUTO", ["ALREADY_REFUNDED"], ["TXN-000023"]),
    ("FC-00024", 44): ("AUTO", ["ALREADY_CHARGED_BACK"], ["TXN-000024"]),
    ("FC-00032", 85): ("AUTO", ["TXN_NOT_FOUND"], []),
    ("FC-00021", 22): ("MANUAL", ["TXN_DECLINED"], ["TXN-000021"]),
    ("FC-00022", 75): ("MANUAL", ["TXN_PENDING"], ["TXN-000022"]),
    ("FC-00025", 90): ("MANUAL", ["PARTIAL_REFUND"], ["TXN-000025"]),
    ("FC-00026", 96): ("MANUAL", ["PARTIAL_CHARGEBACK"], ["TXN-000026"]),
    ("FC-00027", 9): ("MANUAL", ["PARTIAL_DISPUTE"], ["TXN-000027"]),
    ("FC-00028", 18): ("MANUAL", ["AMOUNT_EXCEEDS_TRANSACTION"], ["TXN-000028"]),
    ("FC-00029", 84): ("MANUAL", ["DATA_CONFLICT"], ["TXN-000029"]),
    ("FC-00033", 47): ("MANUAL", ["DATA_CONFLICT"], ["TXN-000036", "TXN-000035"]),
    ("FC-00031", 19): ("MANUAL", ["AMBIGUOUS_MATCH"], ["TXN-000031", "TXN-000032", "TXN-000033"]),
    ("FC-00036", 34): ("MANUAL", ["UNCONFIRMED_FRAUD"], ["TXN-000039"]),
    ("FC-00030", 15): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000030"]),
    ("FC-00034", 11): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000037"]),
    ("FC-00035", 39): ("MANUAL", ["EVIDENCE_REQUIRED"], ["TXN-000038"]),
}


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    path, report = run_files(ROOT / "Fraud_Complaints.xlsx", ROOT / "PSP_Transactions.xlsx",
                             tmp_path_factory.mktemp("out"), None, datetime(2026, 12, 18, 12, 0, 0))
    return path, report.decisions


def test_totals(run):
    _, decisions = run
    assert len(decisions) == 100
    assert Counter(d.verdict for d in decisions) == {"AUTO": 7, "MANUAL": 93}
    main = Counter(d.codes[0] for d in decisions
                   if d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]))
    assert main == {"REFUND_RECOMMENDED": 25, "EVIDENCE_REQUIRED": 58}


def test_control_rows(run):
    _, decisions = run
    got = {(d.source.values["complaint_id"], d.source.row):
           (d.verdict, d.codes, [link.transaction.label for link in d.links]) for d in decisions}
    for key, expected in CONTROL.items():
        assert got[key] == expected, key


def test_rest_is_main_flow_by_transaction_id(run):
    _, decisions = run
    for d in decisions:
        if (d.source.values["complaint_id"], d.source.row) in CONTROL:
            continue
        assert d.match.method == "TRANSACTION_ID", d.source.row
        assert d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]), d.source.row


def test_output_file(run):
    path, _ = run
    assert path.name == "dispute_verdicts_20261218_120000.xlsx"
    wb = openpyxl.load_workbook(path)
    assert wb.sheetnames == ["Verdicts", "Linked_Transactions", "Run_Info"]
    ws = wb["Verdicts"]
    assert ws.max_row == 101
    for sheet in wb.worksheets:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref
    rows = [r[0] for r in ws.iter_rows(min_row=2, max_col=1, values_only=True)]
    assert rows == sorted(rows)
