"""Решения там, где спецификация молчит (раздел README с тем же названием).

Технические детали, которых нет в docs/spec.md, но от которых зависит, что правила спеки
вообще срабатывают: как читается Excel, как устроены запросы к базе транзакций, неизменяемость решений, CLI.
"""
import dataclasses
from datetime import datetime
from decimal import Decimal

import pytest

from dispute.adapters.complaints_xlsx import ComplaintsXlsx
from dispute.adapters.transactions_xlsx import InMemoryTransactions, load_transactions_xlsx
from dispute.adapters.xlsx_sheet import read_first_sheet
from dispute.cli import main
from dispute.domain import parsing
from dispute.domain.model import Decision
from dispute.domain.rows import RefKind, TxnRef
from tests import spec_marks as spec
from tests.builders import (
    COMPLAINT_DEFAULTS, ROOT, TRANSACTION_DEFAULTS, a_complaint, a_transaction, process_complaints, transactions,
    write_xlsx,
)

pytestmark = spec.section(spec.BEYOND_SPEC)


@spec.item("Значения из Excel", implemented_by=[parsing, read_first_sheet, ComplaintsXlsx])
class TestExcelValues:
    """Excel отдаёт не только строки: числа, даты, иной регистр заголовков."""

    def test_header_is_trimmed_and_case_insensitive(self, tmp_path):
        """заголовки распознаются без учёта регистра и пробелов по краям"""
        # Дано: заголовки в верхнем регистре и с пробелами
        path = write_xlsx(tmp_path / "c.xlsx", [f" {c.upper()} " for c in COMPLAINT_DEFAULTS],
                          list(COMPLAINT_DEFAULTS.values()))

        # Когда: читаем файл
        [row] = ComplaintsXlsx(path).read()

        # Тогда: колонки распознаны
        assert row.values["complaint_id"] == "C1"

    def test_whole_number_id_reads_without_fraction(self):
        """числовой ID из Excel (12345.0) читается как «12345»"""
        assert parsing.required_text(12345.0) == "12345"

    def test_excel_date_cell_equals_text(self):
        """ячейка-дата Excel равна той же дате, записанной текстом"""
        assert parsing.timestamp("2026-10-01 10:00:00") == parsing.timestamp(datetime(2026, 10, 1, 10))

    @pytest.mark.parametrize("cell, expected", [("42,5", "42.50")], ids=["десятичная запятая"])
    def test_decimal_comma(self, cell, expected):
        """сумма с десятичной запятой читается"""
        assert parsing.amount(cell) == Decimal(expected)

    def test_boolean_is_not_an_amount(self):
        """логическое значение — не сумма"""
        with pytest.raises(parsing.InvalidValue):
            parsing.positive_amount(True)


@spec.item("Запросы к базе транзакций", implemented_by=[InMemoryTransactions, load_transactions_xlsx])
class TestTransactionQueries:
    """Контракт ports.TransactionRepository, на который опирается этап 3."""

    def test_lookup_by_id_and_by_arn(self):
        """по ID — одна транзакция, по ARN — все с этим ARN, по неизвестному — ничего"""
        t1, t2 = a_transaction("T1", acquirer_reference="ARN1"), a_transaction("T2", acquirer_reference="ARN1")
        db = transactions(t1, t2)
        assert db.lookup(TxnRef(RefKind.ID, "T2")) == (t2,)
        assert db.lookup(TxnRef(RefKind.ARN, "ARN1")) == (t1, t2)
        assert db.lookup(TxnRef(RefKind.ID, "NOPE")) == ()

    def test_card_and_merchant_lookup(self):
        """по карте у мерчанта: мерчант без учёта регистра, карта — точно"""
        t = a_transaction(card_token="CARD", merchant_name="Shop")
        assert transactions(t).find_by_card_merchant("CARD", "SHOP") == (t,)
        assert transactions(t).find_by_card_merchant("card", "Shop") == ()

    def test_export_period_is_from_earliest_to_latest_transaction_date(self):
        """период выгрузки — от самой ранней до самой поздней даты транзакции, включительно"""
        from datetime import date
        db = transactions(a_transaction("T1", transaction_time_utc="2026-10-01 00:00:01"),
                          a_transaction("T2", transaction_time_utc="2026-10-28 23:59:59"))
        assert db.covers(date(2026, 10, 1)) and db.covers(date(2026, 10, 28))
        assert not db.covers(date(2026, 9, 30)) and not db.covers(date(2026, 10, 29))
        assert not transactions().covers(date(2026, 10, 1))

    def test_extra_columns_are_kept(self, tmp_path):
        """лишние колонки выгрузки сохраняются — они нужны листу Linked_Transactions"""
        path = write_xlsx(tmp_path / "t.xlsx", [*TRANSACTION_DEFAULTS, "region"],
                          [*TRANSACTION_DEFAULTS.values(), "EU"])
        db = load_transactions_xlsx(path)
        assert db.size == 1 and db.columns[-1] == "region"


@spec.item("Решения неизменяемы", implemented_by=[Decision])
def test_decisions_cannot_be_changed():
    """ни решение, ни исходную строку изменить нельзя"""
    # Дано: готовое решение
    [decision] = process_complaints(a_complaint(), known_transactions=(a_transaction("T1"),))

    # Когда / Тогда: изменение падает
    with pytest.raises(dataclasses.FrozenInstanceError):
        decision.findings = ()
    with pytest.raises(TypeError):
        decision.source.values["complaint_id"] = "X"


@spec.item("Запуск из командной строки", implemented_by=[main])
def test_successful_cli_run(tmp_path, capsys):
    """успешный запуск: код 0, один файл результата, итоги в stdout"""
    # Дано: контрольные файлы
    args = ["--complaints", str(ROOT / "Fraud_Complaints.xlsx"),
            "--transactions", str(ROOT / "PSP_Transactions.xlsx"), "--out-dir", str(tmp_path)]

    # Когда: запускаем CLI
    exit_code = main(args)

    # Тогда: код 0, файл создан, итоги напечатаны
    assert exit_code == 0
    assert len(list(tmp_path.glob("dispute_verdicts_*.xlsx"))) == 1
    assert "AUTO=6 MANUAL=94" in capsys.readouterr().out
