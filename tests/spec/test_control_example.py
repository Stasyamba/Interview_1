"""Спека: «Контрольный пример». Ожидания читаются из docs/spec.md.

Дано (общее для файла): контрольные файлы Fraud_Complaints.xlsx (100 заявок) и PSP_Transactions.xlsx
(500 транзакций), порог 100 в каждой валюте.
Когда: обрабатываем их целиком, как CLI.
"""
import re
from collections import Counter
from datetime import datetime

import pytest

from dispute.cli import run_files
from tests.builders import ROOT
from tests.spec.spec_tables import quoted, table, text

SECTION = "Контрольный пример"
EXPECTED_ROWS = table(SECTION, "Заявка (строка)")


@pytest.fixture(scope="module")
def decisions(tmp_path_factory):
    _, report = run_files(ROOT / "Fraud_Complaints.xlsx", ROOT / "PSP_Transactions.xlsx",
                          tmp_path_factory.mktemp("out"), None, datetime(2026, 12, 18, 12, 0, 0))
    return {(d.source.values["complaint_id"], d.source.row): d for d in report.decisions}


def test_verdict_totals(decisions):
    # Дано: из спеки — «должно получиться 7 заявок AUTO и 93 MANUAL»
    auto, manual = map(int, re.search(r"(\d+) заявок `AUTO` и (\d+) `MANUAL`", text(SECTION)).groups())

    # Тогда: итоги по вердиктам совпадают
    assert Counter(d.verdict for d in decisions.values()) == {"AUTO": auto, "MANUAL": manual}


def test_main_flow_totals(decisions):
    # Дано: из спеки — «25 REFUND_RECOMMENDED и 58 EVIDENCE_REQUIRED»
    refund, evidence = map(int, re.search(r"(\d+) `REFUND_RECOMMENDED` и (\d+) `EVIDENCE_REQUIRED`",
                                          text(SECTION)).groups())

    # Тогда: итоги основного потока совпадают
    main_flow = Counter(d.codes[0] for d in decisions.values()
                        if d.codes in (["REFUND_RECOMMENDED"], ["EVIDENCE_REQUIRED"]))
    assert main_flow == {"REFUND_RECOMMENDED": refund, "EVIDENCE_REQUIRED": evidence}


@pytest.mark.parametrize("expected", EXPECTED_ROWS,
                         ids=[f'{r["Заявка (строка)"]} {r["Пояснение"]}'.strip() for r in EXPECTED_ROWS])
def test_control_table_row(decisions, expected):
    # Дано: строка таблицы контрольного примера
    complaint_id, row = re.match(r"(\S+) \((\d+)\)", expected["Заявка (строка)"]).groups()

    # Когда: берём решение по этой заявке
    decision = decisions[(complaint_id, int(row))]

    # Тогда: вердикт, коды и связанные транзакции — как в таблице
    assert decision.verdict == quoted(expected["Вердикт"])[0]
    assert decision.codes == quoted(expected["Коды"])
    assert [link.transaction.label for link in decision.links] == \
        re.findall(r"TXN-\d+", expected["Связанные транзакции"])


def test_all_other_complaints_are_main_flow_matched_by_transaction_id(decisions):
    """«Остальные заявки основного потока сопоставляются по transaction_id и получают
    REFUND_RECOMMENDED или EVIDENCE_REQUIRED в зависимости от суммы.»"""
    # Дано: заявки, которых нет в таблице
    listed = {re.match(r"(\S+) \((\d+)\)", r["Заявка (строка)"]).groups() for r in EXPECTED_ROWS}
    others = [d for (cid, row), d in decisions.items() if (cid, str(row)) not in listed]

    # Тогда: все сопоставлены по ID и попали в основной поток
    assert {d.match.method for d in others} == {"TRANSACTION_ID"}
    assert {tuple(d.codes) for d in others} == {("REFUND_RECOMMENDED",), ("EVIDENCE_REQUIRED",)}
