"""«Контрольный пример»: результат на Fraud_Complaints.xlsx / PSP_Transactions.xlsx совпадает
с таблицей спеки строка в строку. Ожидания читаются из docs/spec.md."""
import re
from collections import Counter
from datetime import datetime

import pytest

from dispute.cli import run_files
from tests.builders import ROOT
from tests.spec.spec_tables import quoted, table, text

SECTION = "Контрольный пример"
ROWS = table(SECTION, "Заявка (строка)")


@pytest.fixture(scope="module")
def decisions(tmp_path_factory):
    _, report = run_files(ROOT / "Fraud_Complaints.xlsx", ROOT / "PSP_Transactions.xlsx",
                          tmp_path_factory.mktemp("out"), None, datetime(2026, 12, 18, 12, 0, 0))
    return {(d.source.values["complaint_id"], d.source.row): d for d in report.decisions}


def test_verdict_totals(decisions):
    """«должно получиться 7 заявок AUTO и 93 MANUAL»"""
    auto, manual = map(int, re.search(r"(\d+) заявок `AUTO` и (\d+) `MANUAL`", text(SECTION)).groups())
    assert Counter(d.verdict for d in decisions.values()) == {"AUTO": auto, "MANUAL": manual}


def test_main_flow_totals(decisions):
    """«25 REFUND_RECOMMENDED и 58 EVIDENCE_REQUIRED»"""
    refund, evidence = map(int, re.search(r"(\d+) `REFUND_RECOMMENDED` и (\d+) `EVIDENCE_REQUIRED`",
                                          text(SECTION)).groups())
    main_flow = Counter(d.codes[0] for d in decisions.values()
                        if d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]))
    assert main_flow == {"REFUND_RECOMMENDED": refund, "EVIDENCE_REQUIRED": evidence}


@pytest.mark.parametrize("row", ROWS, ids=[f'{r["Заявка (строка)"]} {r["Пояснение"]}'.strip() for r in ROWS])
def test_control_table_row(decisions, row):
    complaint_id, source_row = re.match(r"(\S+) \((\d+)\)", row["Заявка (строка)"]).groups()
    d = decisions[(complaint_id, int(source_row))]
    expected_links = re.findall(r"TXN-\d+", row["Связанные транзакции"])
    assert (d.verdict, d.codes, [link.transaction.label for link in d.links]) == \
        (quoted(row["Вердикт"])[0], quoted(row["Коды"]), expected_links)


def test_other_complaints_are_main_flow_matched_by_transaction_id(decisions):
    """«Остальные заявки основного потока сопоставляются по transaction_id»"""
    listed = {re.match(r"(\S+) \((\d+)\)", r["Заявка (строка)"]).groups() for r in ROWS}
    for (complaint_id, row), d in decisions.items():
        if (complaint_id, str(row)) in listed:
            continue
        assert d.match.method == "TRANSACTION_ID", row
        assert d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]), row
