"""Спецификация, раздел «Общие правила обработки».

Пять этапов и порядок обработки — decision/processor.py. Сравнение значений — domain/parsing.py
(разбор) и decision/matching.py (сверка заявки с транзакцией). Ошибки уровня файла — адаптеры
входных файлов, собирает их вместе cli.py.
"""
from datetime import date, datetime
from decimal import Decimal

import pytest

from dispute.adapters.complaints_xlsx import ComplaintsXlsx
from dispute.adapters.transactions_xlsx import load_transactions_xlsx
from dispute.adapters.xlsx_sheet import read_first_sheet
from dispute.cli import main, now_utc, run_files
from dispute.decision import matching, processor
from dispute.domain import parsing
from dispute.domain.complaint import REQUIRED_COLUMNS as COMPLAINT_COLUMNS
from dispute.domain.model import Match
from dispute.domain.transaction import REQUIRED_COLUMNS as TRANSACTION_COLUMNS
from dispute.ports import InputFileError
from tests import spec_marks as spec
from tests.builders import (
    COMPLAINT_DEFAULTS, TRANSACTION_DEFAULTS, a_complaint, a_transaction, a_valid_complaint, param_of,
    process_complaints, transactions, write_xlsx,
)

pytestmark = spec.section("Общие правила обработки")


@spec.item("Пять этапов", implemented_by=[processor.process, processor.decide])
class TestStages:
    """«Каждая строка файла заявок даёт ровно одну строку результата, дубли и строки с ошибками тоже.
    Заявка проходит пять этапов по порядку. Этап может закончить обработку, тогда следующие этапы
    для этой заявки не выполняются.»"""

    def test_every_row_gives_exactly_one_result(self):
        """по одному решению на каждую строку, включая невалидную"""
        # Дано: обычная строка и строка с ошибкой
        rows = (a_complaint(row=2), a_complaint(row=3, complaint_id="C2", currency=""))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: два решения
        assert [d.source.row for d in decisions] == [2, 3]

    def test_stage_that_decides_ends_processing(self):
        """этап, принявший решение, заканчивает обработку"""
        # Дано: невалидная заявка, которая к тому же не сопоставилась бы (другая карта)
        row = a_complaint(currency="", card_token="CARD-OTHER")

        # Когда: обрабатываем
        [decision] = process_complaints(row, known_transactions=(a_transaction("T1"),))

        # Тогда: только INVALID_INPUT — до сопоставления дело не дошло
        assert decision.codes == ["INVALID_INPUT"]


@spec.item("Порядок обработки", implemented_by=[processor.processing_order, processor.process])
class TestProcessingOrder:
    """«Заявки обрабатываются по возрастанию received_time_utc. При равном времени порядок определяет
    complaint_id, затем номер строки во входном файле. … В результате строки идут в порядке входного файла.»"""

    def test_earlier_by_time_comes_first(self):
        """первой считается более ранняя по времени, а не по месту в файле"""
        # Дано: в файле сначала поздняя строка, потом ранняя; complaint_id одинаковый, поля разные
        later = a_complaint(row=2, received_time_utc="2026-10-02 00:00:00", notes="a")
        earlier = a_complaint(row=3, received_time_utc="2026-10-01 00:00:00")

        # Когда: обрабатываем файл
        decisions = process_complaints(later, earlier, known_transactions=(a_transaction("T1"),))

        # Тогда: поздняя — конфликт номера, ранняя — обычная обработка
        assert [d.codes for d in decisions] == [["COMPLAINT_ID_CONFLICT"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_is_ordered_by_complaint_id(self):
        """при равном времени первой считается заявка с меньшим complaint_id"""
        # Дано: B и A пришли одновременно на одну транзакцию, B выше в файле
        b, a = a_complaint(row=2, complaint_id="B"), a_complaint(row=3, complaint_id="A")

        # Когда: обрабатываем файл
        decisions = process_complaints(b, a, known_transactions=(a_transaction("T1"),))

        # Тогда: B — повтор заявки A
        assert [d.codes for d in decisions] == [["REPEAT_FOR_TRANSACTION"], ["EVIDENCE_REQUIRED"]]

    def test_equal_time_and_id_are_ordered_by_row(self):
        """при равных времени и complaint_id первой считается строка выше в файле"""
        # Дано: две одинаковые строки
        # Когда: обрабатываем файл
        decisions = process_complaints(a_complaint(row=2), a_complaint(row=3), known_transactions=(a_transaction("T1"),))

        # Тогда: копия — нижняя
        assert [d.codes for d in decisions] == [["EVIDENCE_REQUIRED"], ["DUPLICATE_MESSAGE"]]

    def test_result_rows_follow_input_file_order(self):
        """результат идёт в порядке входного файла, а не обработки"""
        # Дано: в файле сначала поздняя заявка, потом ранняя
        rows = (a_complaint(row=2, complaint_id="C2", received_time_utc="2026-10-03 00:00:00"),
                a_complaint(row=3, complaint_id="C1", received_time_utc="2026-10-01 00:00:00"))

        # Когда: обрабатываем файл
        decisions = process_complaints(*rows, known_transactions=(a_transaction("T1"),))

        # Тогда: решения в порядке строк файла
        assert [d.source.row for d in decisions] == [2, 3]


@spec.item("Сравнение значений", implemented_by=[parsing, matching.conflicting_fields])
class TestValueComparison:
    """Правила сверки значений заявки и транзакции."""

    def test_spaces_are_trimmed_and_empty_is_absent(self):
        """У всех строк обрезаются пробелы по краям. Пустая строка считается отсутствием значения."""
        # Дано / Когда / Тогда
        assert parsing.required_text("  CARD-1 ") == "CARD-1"
        assert parsing.optional_text("   ") == ""

    def test_card_token_is_compared_exactly(self):
        """transaction_id, acquirer_reference и card_token сравниваются точно, с учётом регистра."""
        # Дано: токен карты отличается только регистром
        complaint = a_valid_complaint(card_token="card")

        # Когда: ищем транзакцию
        decision = matching.find(complaint, transactions(a_transaction("T1", card_token="CARD")))

        # Тогда: расхождение по card_token
        assert param_of(decision, "fields").startswith("card_token")

    def test_merchant_name_is_compared_ignoring_case(self):
        """merchant_name сравнивается без учёта регистра."""
        # Дано: в заявке SHOP, в транзакции shop
        # Когда: ищем транзакцию
        result = matching.find(a_valid_complaint(merchant_name="SHOP"),
                               transactions(a_transaction("T1", merchant_name="shop")))

        # Тогда: сопоставлено
        assert isinstance(result, Match)

    def test_currency_is_upper_cased(self):
        """currency приводится к верхнему регистру."""
        assert parsing.currency(" eur ") == "EUR"

    @pytest.mark.parametrize("amount, currency, too_fine", [
        ("100.05", "EUR", False), ("100.005", "EUR", True),
        ("100", "JPY", False), ("100.5", "JPY", True),
        ("1.005", "KWD", False), ("1.0005", "KWD", True),
        ("100.05", "XYZ", False), ("100.005", "XYZ", True),
    ], ids=["EUR 2 знака", "EUR 3 знака", "JPY без дробной части", "JPY 1 знак",
            "KWD 3 знака", "KWD 4 знака", "валюта не из справочника 2 знака", "валюта не из справочника 3 знака"])
    def test_amount_precision_follows_currency(self, amount, currency, too_fine):
        """Знаков после запятой в сумме не больше, чем у валюты по ISO 4217; у валюты не из справочника — 2."""
        # Дано: сумма и валюта
        parsed = {"disputed_amount": parsing.amount(amount), "currency": currency}

        # Когда: проверяем точность суммы
        finer = parsing.finer_than_currency(parsed, ("disputed_amount",))

        # Тогда: лишние знаки — ошибка формата этой колонки
        assert finer == (("disputed_amount",) if too_fine else ())

    def test_amounts_are_compared_exactly(self):
        """После округления до 5 знаков суммы сравниваются точно: 100 и 100.00 — одна сумма."""
        assert parsing.amount(100) == parsing.amount("100.00")

    @pytest.mark.parametrize("cell, expected", [
        (0.1 + 0.2, "0.3"), (100.000004, "100"), (100.000005, "100.00001"), ("2.675", "2.675"),
    ], ids=["шум float из Excel", "шестой знак < 5", "шестой знак = 5, половина вверх", "до 5 знаков не трогаем"])
    def test_amounts_are_rounded_to_five_places_first(self, cell, expected):
        """Суммы сначала округляются до 5 знаков после запятой (половина вверх)."""
        assert parsing.amount(cell) == Decimal(expected)

    def test_excel_noise_does_not_make_amount_invalid(self):
        """«шум» float не делает сумму ошибкой формата, а настоящие лишние знаки — делают"""
        # Дано: 0.1 + 0.2 из Excel и честные 100.005 в EUR
        noisy = {"disputed_amount": parsing.amount(0.1 + 0.2), "currency": "EUR"}
        too_fine = {"disputed_amount": parsing.amount("100.005"), "currency": "EUR"}

        # Тогда: первая проходит, вторая — ошибка формата
        assert parsing.finer_than_currency(noisy, ("disputed_amount",)) == ()
        assert parsing.finer_than_currency(too_fine, ("disputed_amount",)) == ("disputed_amount",)

    def test_purchase_date_is_compared_with_date_of_transaction_time(self):
        """Дата заявки purchase_date_utc сравнивается с датой из transaction_time_utc, обе в UTC."""
        # Дано: покупка 2026-10-01, транзакция в 23:59:59 того же дня
        # Когда: ищем транзакцию
        result = matching.find(a_valid_complaint(purchase_date_utc="2026-10-01"),
                               transactions(a_transaction("T1", transaction_time_utc="2026-10-01 23:59:59")))

        # Тогда: даты совпали
        assert isinstance(result, Match)
        assert parsing.day_of_timestamp("2026-10-01 23:59:59") == date(2026, 10, 1)

    def test_empty_field_in_complaint_is_not_a_conflict(self):
        """Пустое поле в заявке не считается расхождением."""
        # Дано: в заявке пустой ARN, у транзакции ARN1
        # Когда: ищем транзакцию
        result = matching.find(a_valid_complaint(acquirer_reference=None),
                               transactions(a_transaction("T1", acquirer_reference="ARN1")))

        # Тогда: сопоставлено
        assert isinstance(result, Match)


@spec.item("Ошибки уровня файла",
           implemented_by=[read_first_sheet, ComplaintsXlsx, load_transactions_xlsx, run_files, main])
class TestFileLevelErrors:
    """«В этих случаях запуск останавливается и результат не формируется. Система выдаёт список ошибок.»"""

    def test_file_is_not_xlsx(self, tmp_path):
        """Файл не читается или это не .xlsx."""
        # Дано: файл заявок в CSV
        (tmp_path / "c.csv").write_text("complaint_id\n")

        # Когда / Тогда: ошибка «не .xlsx»
        with pytest.raises(InputFileError, match="не .xlsx"):
            ComplaintsXlsx(tmp_path / "c.csv")

    def test_file_is_unreadable(self, tmp_path):
        """файл с расширением .xlsx, но не Excel — не читается"""
        (tmp_path / "c.xlsx").write_text("not a zip")
        with pytest.raises(InputFileError, match="не читается"):
            ComplaintsXlsx(tmp_path / "c.xlsx")

    def test_required_column_is_missing(self, tmp_path):
        """Нет обязательной колонки."""
        # Дано: нет колонки currency
        path = write_xlsx(tmp_path / "c.xlsx", [c for c in COMPLAINT_DEFAULTS if c != "currency"], ["x"] * 10)

        # Когда / Тогда: ошибка с именем колонки
        with pytest.raises(InputFileError, match="нет обязательных колонок: currency"):
            ComplaintsXlsx(path)

    def test_complaints_file_has_no_data_rows(self, tmp_path):
        """В файле заявок нет ни одной строки с данными."""
        path = write_xlsx(tmp_path / "c.xlsx", COMPLAINT_COLUMNS)
        with pytest.raises(InputFileError, match="нет ни одной строки"):
            ComplaintsXlsx(path)

    def test_transaction_id_repeats(self, tmp_path):
        """В файле транзакций повторяется transaction_id."""
        values = list(TRANSACTION_DEFAULTS.values())
        path = write_xlsx(tmp_path / "t.xlsx", TRANSACTION_DEFAULTS, values, values)
        with pytest.raises(InputFileError, match="T1 повторяется"):
            load_transactions_xlsx(path)

    def test_errors_of_both_files_are_listed_and_no_result_is_written(self, tmp_path):
        """ошибки обоих файлов выдаются одним списком, файл результата не создаётся"""
        # Дано: в файле заявок нет строк, в файле транзакций повторяется T1
        complaints = write_xlsx(tmp_path / "c.xlsx", COMPLAINT_COLUMNS)
        txns = write_xlsx(tmp_path / "t.xlsx", TRANSACTION_COLUMNS, ["T1"], ["T1"])

        # Когда: запускаем обработку
        with pytest.raises(InputFileError) as error:
            run_files(complaints, txns, tmp_path, None, now_utc())

        # Тогда: обе ошибки, результата нет
        assert "нет ни одной строки" in error.value.errors[0]
        assert "T1 повторяется" in error.value.errors[1]
        assert not list(tmp_path.glob("dispute_verdicts_*"))

    def test_cli_prints_the_list_and_exits_with_code_2(self, tmp_path, capsys):
        """CLI печатает список ошибок в stderr и завершается с кодом 2"""
        # Дано: оба входных файла — не xlsx
        args = ["--complaints", "README.md", "--transactions", "README.md", "--out-dir", str(tmp_path)]

        # Когда: запускаем CLI
        exit_code = main(args)

        # Тогда: код 2, обе ошибки в stderr
        err = capsys.readouterr().err
        assert exit_code == 2 and err.count("не .xlsx") == 2
