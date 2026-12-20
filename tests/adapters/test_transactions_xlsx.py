"""Модуль adapters/transactions_xlsx.py — адаптер к базе транзакций.

Спека: «Входные данные: файл транзакций», «Ошибки уровня файла»; контракт ports.TransactionRepository.
"""
import pytest

from dispute.adapters.transactions_xlsx import load_transactions_xlsx
from dispute.domain.rows import RefKind, TxnRef
from dispute.domain.transaction import CorruptTransaction
from dispute.ports import InputFileError
from tests.builders import TRANSACTION_DEFAULTS, a_transaction, transactions, write_xlsx

HEADER, VALUES = list(TRANSACTION_DEFAULTS), list(TRANSACTION_DEFAULTS.values())


class TestQueries:
    """Три запроса, которые нужны сопоставлению."""

    def test_lookup_by_transaction_id_and_by_arn(self):
        # Дано: T1 и T2 с одним ARN1
        t1, t2 = a_transaction("T1", acquirer_reference="ARN1"), a_transaction("T2", acquirer_reference="ARN1")
        db = transactions(t1, t2)

        # Когда / Тогда: по ID — одна, по ARN — обе, по неизвестному — ничего
        assert db.lookup(TxnRef(RefKind.ID, "T2")) == (t2,)
        assert db.lookup(TxnRef(RefKind.ARN, "ARN1")) == (t1, t2)
        assert db.lookup(TxnRef(RefKind.ID, "NOPE")) == ()

    def test_card_and_merchant_lookup_ignores_merchant_case_only(self):
        # Дано: транзакция карты CARD в магазине Shop
        t = a_transaction(card_token="CARD", merchant_name="Shop")

        # Когда / Тогда: мерчант без учёта регистра, карта — точно
        assert transactions(t).find_by_card_merchant("CARD", "SHOP") == (t,)
        assert transactions(t).find_by_card_merchant("card", "Shop") == ()

    def test_row_with_format_error_stays_searchable(self):
        """«Если в строке транзакции значение в неверном формате, строка всё равно остаётся в поиске.»"""
        # Дано: у T1 сумма не число
        t = a_transaction("T1", amount="abc")

        # Когда: ищем её
        db = transactions(t)

        # Тогда: она помечена как повреждённая, но находится и по ID, и по карте
        assert isinstance(t, CorruptTransaction) and t.invalid_columns == ("amount",)
        assert db.lookup(TxnRef(RefKind.ID, "T1")) == (t,)
        assert db.find_by_card_merchant("CARD", "shop") == (t,)


class TestLoadFromXlsx:
    def test_extra_columns_are_kept_for_output(self, tmp_path):
        """Лист Linked_Transactions: «все колонки файла транзакций без изменений»."""
        # Дано: в выгрузке есть лишняя колонка region
        path = write_xlsx(tmp_path / "t.xlsx", [*HEADER, "region"], [*VALUES, "EU"])

        # Когда: загружаем
        db = load_transactions_xlsx(path)

        # Тогда: колонка сохранена последней
        assert db.size == 1 and db.columns[-1] == "region"

    def test_repeated_transaction_id_is_file_level_error(self, tmp_path):
        """«В файле транзакций повторяется transaction_id.»"""
        # Дано: две строки с T1
        path = write_xlsx(tmp_path / "t.xlsx", HEADER, VALUES, VALUES)

        # Когда / Тогда: ошибка уровня файла
        with pytest.raises(InputFileError, match="T1 повторяется"):
            load_transactions_xlsx(path)
