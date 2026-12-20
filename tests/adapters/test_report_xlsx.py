"""Модуль adapters/report_xlsx.py — файл результата.

Спека: «Выходные данные: файл результата».

Дано (общее для файла): три заявки и две транзакции —
  строка 2: C1 на T1 в статусе PENDING, причина FRAUD_SUSPECTED → два кода, сопоставлена;
  строка 3: C2 без ссылок на другую сумму → NO_EXACT_MATCH, T1 и T2 — кандидаты;
  строка 4: C3 на T2 → основной поток.
Когда: пишем результат с временем запуска 2026-12-18 12:30:05.
"""
from datetime import datetime

import openpyxl
import pytest

from dispute.adapters.report_xlsx import VERDICT_COLUMNS, ReportXlsx
from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.ports import RunReport
from tests.builders import DEFAULT_SETTINGS, WITHOUT_REFERENCES, a_complaint, a_transaction, process_complaints

RUN_TIME = datetime(2026, 12, 18, 12, 30, 5)


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    known = (a_transaction("T1", status="PENDING", acquirer_reference="ARN1"),
             a_transaction("T2", acquirer_reference="ARN2"))
    rows = (a_complaint(row=2, complaint_id="C1", reason="FRAUD_SUSPECTED"),
            a_complaint(row=3, complaint_id="C2", **WITHOUT_REFERENCES, disputed_amount=50),
            a_complaint(row=4, complaint_id="C3", transaction_id="T2", acquirer_reference="ARN2"))
    report = RunReport(RUN_TIME, DEFAULT_SETTINGS, "complaints.xlsx", len(rows),
                       InMemoryTransactions(known, name="txns.xlsx"),
                       process_complaints(*rows, known_transactions=known))
    path = ReportXlsx(tmp_path_factory.mktemp("out")).write(report)
    return path, openpyxl.load_workbook(path)


def sheet_rows(result, name) -> list[dict]:
    rows = list(result[1][name].iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:]]


def test_file_name_contains_run_time_in_utc(result):
    # Тогда: dispute_verdicts_<YYYYMMDD_HHMMSS>.xlsx
    assert result[0].name == "dispute_verdicts_20261218_123005.xlsx"


def test_three_sheets_with_frozen_header_and_filter(result):
    # Тогда: «Во всех листах закреплён заголовок и включён автофильтр»
    assert result[1].sheetnames == ["Verdicts", "Linked_Transactions", "Run_Info"]
    for sheet in result[1].worksheets:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref


class TestVerdictsSheet:
    """Лист Verdicts — одна строка на каждую строку файла заявок, в том же порядке."""

    def test_columns_and_row_order(self, result):
        # Тогда: колонки как в спеке, строки в порядке файла
        assert list(next(result[1]["Verdicts"].iter_rows(values_only=True))) == VERDICT_COLUMNS
        assert [v["source_row"] for v in sheet_rows(result, "Verdicts")] == [2, 3, 4]

    def test_several_codes_joined_by_semicolon_texts_by_new_line(self, result):
        # Тогда: у C1 два кода через «; », два текста — по строке на каждый
        c1 = sheet_rows(result, "Verdicts")[0]
        assert c1["reason_codes"] == "UNCONFIRMED_FRAUD; TXN_PENDING"
        assert len(c1["reason_text"].split("\n")) == 2

    def test_transaction_fields_only_when_matched_unambiguously(self, result):
        # Тогда: у C1 поля T1 заполнены, у C2 (только кандидаты) — пусто
        c1, c2, _ = sheet_rows(result, "Verdicts")
        assert (c1["match_method"], c1["txn_status"]) == ("TRANSACTION_ID", "PENDING")
        assert (c2["match_method"], c2["txn_status"], c2["linked_transaction_ids"]) == ("NONE", None, "T1; T2")

    def test_threshold_only_for_main_flow(self, result):
        # Тогда: порог записан только у C3 (основной поток)
        assert [v["refund_threshold"] for v in sheet_rows(result, "Verdicts")] == [None, None, 100]


def test_linked_transactions_one_row_per_complaint_transaction_pair(result):
    # Тогда: пары «заявка — транзакция» с ролью и исходными колонками транзакции
    rows = sheet_rows(result, "Linked_Transactions")
    assert [(r["source_row"], r["link_role"], r["transaction_id"]) for r in rows] == [
        (2, "REFERENCED_BY_ID", "T1"),
        (3, "CANDIDATE", "T1"), (3, "CANDIDATE", "T2"),
        (4, "REFERENCED_BY_ID", "T2"),
    ]
    assert rows[0]["merchant_order_id"] == "O1"


def test_run_info(result):
    # Тогда: время, файлы и число строк, версия правил, пороги, итоги по вердиктам и кодам
    info = dict(result[1]["Run_Info"].iter_rows(min_row=2, values_only=True))
    assert info["run_time_utc"] == "2026-12-18 12:30:05"
    assert (info["complaints_file"], info["complaints_rows"]) == ("complaints.xlsx", 3)
    assert (info["transactions_file"], info["transactions_rows"]) == ("txns.xlsx", 2)
    assert (info["rules_version"], info["refund_threshold.EUR"]) == ("1.0", 100)
    assert (info["verdict.AUTO"], info["verdict.MANUAL"], info["code.NO_EXACT_MATCH"]) == (0, 3, 1)
