"""Спецификация, раздел «Входные данные: файл транзакций».

Файл читает адаптер к базе транзакций (adapters/transactions_xlsx.py): разбирает строки
(domain/transaction.py) и отвечает на запросы сопоставления (контракт ports.TransactionRepository).
"""
from dispute.adapters.transactions_xlsx import InMemoryTransactions, load_transactions_xlsx
from dispute.decision import assessment, matching
from dispute.domain import parsing, transaction
from dispute.domain.transaction import CorruptTransaction, ValidTransaction, parse_transaction
from tests import spec_marks as spec
from tests.builders import a_complaint, a_transaction, process_complaints, transactions
from tests.spec_tables import quoted, table

pytestmark = spec.section("Входные данные: файл транзакций")


@spec.item("Колонки и статусы", implemented_by=[transaction, load_transactions_xlsx])
class TestColumns:
    """Таблица колонок и таблица статусов."""

    def test_columns_and_required_columns(self):
        """колонки и обязательные колонки — как в таблице спеки"""
        # Дано: таблица колонок из спеки
        rows = table("Входные данные: файл транзакций", "Колонка")

        # Тогда: в коде те же колонки в том же порядке и те же обязательные
        assert transaction.COLUMNS == tuple(quoted(r["Колонка"])[0] for r in rows)
        assert set(transaction.REQUIRED_COLUMNS) == {quoted(r["Колонка"])[0] for r in rows if r["Обязательна"] == "да"}

    def test_statuses(self):
        """статусы — как в таблице спеки"""
        # Дано: таблица статусов из спеки
        rows = table("Входные данные: файл транзакций", "Статус")

        # Тогда: в коде те же статусы
        assert {quoted(r["Статус"])[0] for r in rows} == set(transaction.TxnStatus)


@spec.item("Покрытая сумма", implemented_by=[ValidTransaction.covered.fget, parsing.covered_amount])
class TestCoveredAmount:
    """«Из статуса и сумм правилам нужна только покрытая сумма = refunded_amount + charged_back_amount.»
    В таблице колонок: refunded_amount и charged_back_amount — «число ≥ 0; пусто = 0»."""

    def test_covered_is_refunds_plus_chargebacks(self):
        """покрытая сумма = возвраты + чарджбэки"""
        # Дано: возвращено 30, чарджбэк 20
        t = a_transaction(refunded_amount=30, charged_back_amount=20)

        # Тогда: покрыто 50
        assert t.covered == 50

    def test_empty_refunds_and_chargebacks_mean_zero(self):
        """пустые возвраты и чарджбэки считаются нулём"""
        # Дано: оба поля пустые
        t = a_transaction(refunded_amount=None, charged_back_amount="")

        # Тогда: транзакция корректна, покрыто 0
        assert isinstance(t, ValidTransaction) and t.covered == 0


@spec.item("Строка с ошибкой формата",
           implemented_by=[parse_transaction, InMemoryTransactions, matching.find, assessment.check_transaction])
class TestRowWithFormatError:
    """«Если в строке транзакции значение в неверном формате, строка всё равно остаётся в поиске.
    Заявка, которая к ней привязалась, получает MANUAL с причиной TXN_DATA_INCONSISTENT.»"""

    def test_row_stays_searchable(self):
        """строка с ошибкой находится по ID и по карте у мерчанта"""
        # Дано: у T1 сумма не число
        t1 = a_transaction("T1", amount="abc")

        # Когда: кладём её в базу транзакций
        db = transactions(t1)

        # Тогда: она помечена повреждённой, но находится
        assert isinstance(t1, CorruptTransaction) and t1.invalid_columns == ("amount",)
        assert db.find_by_card_merchant("CARD", "shop") == (t1,)

    def test_amount_finer_than_currency_is_format_error(self):
        """в сумме транзакции знаков больше, чем у валюты, — это тоже ошибка формата"""
        # Дано: возврат 10.005 EUR
        t = a_transaction("T1", refunded_amount="10.005")

        # Тогда: строка повреждена по этой колонке
        assert isinstance(t, CorruptTransaction) and t.invalid_columns == ("refunded_amount",)

    def test_complaint_linked_to_it_goes_to_manual(self):
        """заявка на такую транзакцию — TXN_DATA_INCONSISTENT на ручной разбор"""
        # Дано: заявка на T1, у T1 сумма не число
        # Когда: обрабатываем
        [decision] = process_complaints(a_complaint(transaction_id="T1"),
                                        known_transactions=(a_transaction("T1", amount="abc"),))

        # Тогда: сопоставлена по ID, TXN_DATA_INCONSISTENT с указанием поля
        assert (decision.codes, decision.verdict, decision.match.method) == \
            (["TXN_DATA_INCONSISTENT"], "MANUAL", "TRANSACTION_ID")
        assert "amount" in decision.texts[0]
