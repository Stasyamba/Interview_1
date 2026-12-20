"""Спецификация, раздел «Выходные данные: файл результата».

Файл пишет адаптер результата adapters/report_xlsx.py (контракт ports.ResultSink) из ports.RunReport,
который собирает app.run. Сами решения — domain/model.py (Decision, Link, LinkRole, MatchMethod).

Дано (общее для раздела): три заявки и две транзакции —
  строка 2: C1 на T1 в статусе PENDING, причина FRAUD_SUSPECTED → два ручных кода, сопоставлена по ID;
  строка 3: C2 без ссылок на другую сумму → NO_EXACT_MATCH, T1 и T2 — кандидаты;
  строка 4: C3 на T2 → основной поток, EVIDENCE_REQUIRED.
Когда: пишем результат с временем запуска 2026-12-18 12:30:05 UTC.
"""
from datetime import datetime

import openpyxl
import pytest

from dispute.adapters import report_xlsx
from dispute.adapters.report_xlsx import VERDICT_COLUMNS, ReportXlsx
from dispute.adapters.transactions_xlsx import InMemoryTransactions
from dispute.app import run
from dispute.domain.model import LinkRole, MatchMethod
from dispute.ports import RunReport
from tests import spec_marks as spec
from tests.builders import DEFAULT_SETTINGS, WITHOUT_REFERENCES, a_complaint, a_transaction, process_complaints
from tests.spec_tables import quoted, table

pytestmark = spec.section("Выходные данные: файл результата")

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


@spec.item("Файл", implemented_by=[ReportXlsx.write, run])
class TestFile:
    """«Результат — один файл dispute_verdicts_<YYYYMMDD_HHMMSS>.xlsx (время запуска в UTC) из трёх листов.
    Во всех листах закреплён заголовок и включён автофильтр.»"""

    def test_name_contains_run_time(self, result):
        """имя файла содержит время запуска"""
        assert result[0].name == "dispute_verdicts_20261218_123005.xlsx"

    def test_three_sheets_with_frozen_header_and_filter(self, result):
        """три листа, у каждого закреплён заголовок и включён автофильтр"""
        assert result[1].sheetnames == ["Verdicts", "Linked_Transactions", "Run_Info"]
        for sheet in result[1].worksheets:
            assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref


@spec.item("Лист Verdicts", implemented_by=[report_xlsx._verdicts_sheet, report_xlsx._transaction_columns,
                                            report_xlsx._applied_threshold])
class TestVerdictsSheet:
    """«Одна строка на каждую строку файла заявок, в том же порядке.» Таблица колонок."""

    def test_columns_as_in_spec(self, result):
        """колонки — как в таблице спеки, в том же порядке"""
        # Дано: таблица колонок из спеки
        in_spec = [name for r in table("Выходные данные", "Колонка") for name in quoted(r["Колонка"])]

        # Тогда: заголовок листа такой же
        assert VERDICT_COLUMNS == in_spec
        assert list(next(result[1]["Verdicts"].iter_rows(values_only=True))) == in_spec

    def test_one_row_per_complaint_row_in_file_order(self, result):
        """одна строка на строку файла заявок, в том же порядке"""
        assert [v["source_row"] for v in sheet_rows(result, "Verdicts")] == [2, 3, 4]

    def test_match_method_values(self):
        """match_method: TRANSACTION_ID, ARN, ATTRIBUTES или NONE"""
        [row] = [r for r in table("Выходные данные", "Колонка") if r["Колонка"] == "`match_method`"]
        assert set(quoted(row["Содержимое"])) == set(MatchMethod)

    def test_several_codes_and_texts(self, result):
        """несколько кодов — через «; », тексты — каждый с новой строки"""
        c1 = sheet_rows(result, "Verdicts")[0]
        assert c1["reason_codes"] == "UNCONFIRMED_FRAUD; TXN_PENDING"
        assert len(c1["reason_text"].split("\n")) == 2

    def test_transaction_fields_only_when_matched_unambiguously(self, result):
        """поля транзакции — только при однозначном сопоставлении (match_method ≠ NONE)"""
        c1, c2, _ = sheet_rows(result, "Verdicts")
        assert (c1["match_method"], c1["txn_status"]) == ("TRANSACTION_ID", "PENDING")
        assert (c2["match_method"], c2["txn_status"], c2["linked_transaction_ids"]) == ("NONE", None, "T1; T2")

    def test_threshold_only_for_main_flow(self, result):
        """refund_threshold — только для REFUND_RECOMMENDED и EVIDENCE_REQUIRED"""
        assert [v["refund_threshold"] for v in sheet_rows(result, "Verdicts")] == [None, None, 100]


@spec.item("Лист Linked_Transactions", implemented_by=[report_xlsx._links_sheet, LinkRole])
class TestLinkedTransactionsSheet:
    """«Одна строка на каждую пару «заявка – транзакция». Колонки: source_row, complaint_id, link_role,
    дальше все колонки файла транзакций без изменений.»"""

    def test_link_roles_as_in_spec(self):
        """роли привязки — как в таблице link_role"""
        rows = table("Выходные данные", "`link_role`")
        assert [quoted(r["`link_role`"])[0] for r in rows] == list(LinkRole)

    def test_one_row_per_pair_with_transaction_columns(self, result):
        """строка на каждую пару «заявка – транзакция», с исходными колонками транзакции"""
        rows = sheet_rows(result, "Linked_Transactions")
        assert [(r["source_row"], r["link_role"], r["transaction_id"]) for r in rows] == [
            (2, "REFERENCED_BY_ID", "T1"),
            (3, "CANDIDATE", "T1"), (3, "CANDIDATE", "T2"),
            (4, "REFERENCED_BY_ID", "T2"),
        ]
        assert rows[0]["merchant_order_id"] == "O1"


@spec.item("Лист Run_Info", implemented_by=[report_xlsx._run_info_sheet, RunReport])
def test_run_info_sheet(result):
    """время запуска, входные файлы и число строк, версия правил, пороги, число заявок по вердиктам и кодам"""
    info = dict(result[1]["Run_Info"].iter_rows(min_row=2, values_only=True))
    assert info["run_time_utc"] == "2026-12-18 12:30:05"
    assert (info["complaints_file"], info["complaints_rows"]) == ("complaints.xlsx", 3)
    assert (info["transactions_file"], info["transactions_rows"]) == ("txns.xlsx", 2)
    assert (info["rules_version"], info["refund_threshold.EUR"]) == ("1.0", 100)
    assert (info["verdict.AUTO"], info["verdict.MANUAL"], info["code.NO_EXACT_MATCH"]) == (0, 3, 1)
