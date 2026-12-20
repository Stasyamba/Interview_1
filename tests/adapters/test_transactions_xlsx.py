"""adapters/transactions_xlsx.py — адаптер к базе транзакций.

Спека: «Входные данные: файл транзакций», «Ошибки уровня файла»; контракт ports.TransactionRepository.
"""
import pytest

from dispute.adapters.transactions_xlsx import load_transactions_xlsx
from dispute.domain.rows import RefKind, TxnRef
from dispute.domain.transaction import CorruptTransaction
from dispute.ports import InputFileError
from tests.builders import TXN, repo, txn, write_xlsx


class TestRepositoryQueries:
    """Три запроса, которые нужны сопоставлению."""

    def test_lookup_by_id_and_arn(self):
        t1, t2 = txn(), txn(row=3, transaction_id="T2")         # у обеих ARN1
        r = repo(t1, t2)
        assert r.lookup(TxnRef(RefKind.ID, "T2")) == (t2,)
        assert r.lookup(TxnRef(RefKind.ARN, "ARN1")) == (t1, t2)
        assert r.lookup(TxnRef(RefKind.ID, "NOPE")) == ()

    def test_find_by_card_and_merchant_ignores_merchant_case(self):
        t = txn(merchant_name="Shop")
        assert repo(t).find_by_card_merchant("CARD", "SHOP") == (t,)
        assert repo(t).find_by_card_merchant("card", "Shop") == ()

    def test_row_with_wrong_format_stays_searchable(self):
        """«Если в строке транзакции значение в неверном формате, строка всё равно остаётся в поиске.»"""
        t = txn(amount="abc")
        assert isinstance(t, CorruptTransaction) and t.invalid_columns == ("amount",)
        assert repo(t).lookup(TxnRef(RefKind.ID, "T1")) == (t,)
        assert repo(t).find_by_card_merchant("CARD", "shop") == (t,)


class TestLoadFromXlsx:
    def test_keeps_extra_columns_for_output(self, tmp_path):
        path = write_xlsx(tmp_path / "t.xlsx", [*TXN, "region"], [*TXN.values(), "EU"])
        r = load_transactions_xlsx(path)
        assert r.size == 1 and r.columns[-1] == "region"

    def test_duplicate_transaction_id_is_file_level_error(self, tmp_path):
        """«В файле транзакций повторяется transaction_id.»"""
        path = write_xlsx(tmp_path / "t.xlsx", TXN, TXN.values(), TXN.values())
        with pytest.raises(InputFileError, match="T1 повторяется"):
            load_transactions_xlsx(path)
