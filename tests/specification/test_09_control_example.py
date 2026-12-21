"""Спецификация, раздел «Контрольный пример». Ожидания читаются из docs/spec.md.

Весь путь от файлов до решений: cli.run_files → адаптеры входных файлов → app.run → decision/processor.

Дано (общее для раздела): Fraud_Complaints.xlsx (100 заявок) и PSP_Transactions.xlsx (500 транзакций),
порог 100 в каждой валюте. Когда: обрабатываем их целиком, как CLI.
"""
import re
from collections import Counter
from datetime import datetime

import pytest

from dispute.app import run
from dispute.cli import run_files
from dispute.decision.processor import process
from tests import spec_marks as spec
from tests.builders import ROOT
from tests.spec_tables import quoted, table, text

SECTION = "Контрольный пример"
EXPECTED_ROWS = table(SECTION, "Заявка (строка)")

pytestmark = [spec.section(SECTION), spec.item("Тестовые файлы", implemented_by=[run_files, run, process])]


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
    """«на основной поток приходится 83: 25 REFUND_RECOMMENDED и 58 EVIDENCE_REQUIRED»"""
    refund, evidence = map(int, re.search(r"(\d+) `REFUND_RECOMMENDED` и (\d+) `EVIDENCE_REQUIRED`",
                                          text(SECTION)).groups())
    main_flow = Counter(d.codes[0] for d in decisions.values()
                        if d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]))
    assert main_flow == {"REFUND_RECOMMENDED": refund, "EVIDENCE_REQUIRED": evidence}


@pytest.mark.parametrize("expected", EXPECTED_ROWS,
                         ids=[f'{r["Заявка (строка)"]} {r["Пояснение"]}'.strip() for r in EXPECTED_ROWS])
def test_control_table_row(decisions, expected):
    """строка таблицы: вердикт, коды и связанные транзакции"""
    # Дано: строка таблицы контрольного примера
    complaint_id, row = re.match(r"(\S+) \((\d+)\)", expected["Заявка (строка)"]).groups()

    # Когда: берём решение по этой заявке
    decision = decisions[(complaint_id, int(row))]

    # Тогда: всё как в таблице
    assert decision.verdict == quoted(expected["Вердикт"])[0]
    assert decision.codes == quoted(expected["Коды"])
    assert [link.transaction.label for link in decision.links] == \
        re.findall(r"TXN-\d+", expected["Связанные транзакции"])


def test_all_other_complaints_are_main_flow_by_transaction_id(decisions):
    """остальные сопоставляются по transaction_id и получают REFUND_RECOMMENDED или EVIDENCE_REQUIRED"""
    listed = {re.match(r"(\S+) \((\d+)\)", r["Заявка (строка)"]).groups() for r in EXPECTED_ROWS}
    others = [d for (cid, row), d in decisions.items() if (cid, str(row)) not in listed]
    assert {d.match.method for d in others} == {"TRANSACTION_ID"}
    assert {tuple(d.codes) for d in others} == {("REFUND_RECOMMENDED",), ("EVIDENCE_REQUIRED",)}
