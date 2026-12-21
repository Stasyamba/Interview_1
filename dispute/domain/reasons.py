"""Справочник причин (спека: «Справочник причин»): код → влияние на вердикт и текст для оператора."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping

from .parsing import fmt


class Impact(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"
    CLOSING = "CLOSING"  # даёт AUTO, только если рядом нет ни одного MANUAL


class Code(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    DUPLICATE_MESSAGE = "DUPLICATE_MESSAGE"
    COMPLAINT_ID_CONFLICT = "COMPLAINT_ID_CONFLICT"
    DATA_CONFLICT = "DATA_CONFLICT"
    AMBIGUOUS_MATCH = "AMBIGUOUS_MATCH"
    NO_EXACT_MATCH = "NO_EXACT_MATCH"
    OUTSIDE_EXPORT_PERIOD = "OUTSIDE_EXPORT_PERIOD"
    TXN_NOT_FOUND = "TXN_NOT_FOUND"
    REPEAT_FOR_TRANSACTION = "REPEAT_FOR_TRANSACTION"
    REPEAT_DIFFERENT_AMOUNT = "REPEAT_DIFFERENT_AMOUNT"
    WITHDRAWN = "WITHDRAWN"
    UNCONFIRMED_FRAUD = "UNCONFIRMED_FRAUD"
    UNKNOWN_REASON = "UNKNOWN_REASON"
    TXN_DECLINED = "TXN_DECLINED"
    TXN_PENDING = "TXN_PENDING"
    TXN_DATA_INCONSISTENT = "TXN_DATA_INCONSISTENT"
    AMOUNT_EXCEEDS_TRANSACTION = "AMOUNT_EXCEEDS_TRANSACTION"
    ALREADY_REFUNDED = "ALREADY_REFUNDED"
    ALREADY_CHARGED_BACK = "ALREADY_CHARGED_BACK"
    PARTIAL_REFUND = "PARTIAL_REFUND"
    PARTIAL_CHARGEBACK = "PARTIAL_CHARGEBACK"
    PARTIAL_DISPUTE = "PARTIAL_DISPUTE"
    REFUND_RECOMMENDED = "REFUND_RECOMMENDED"
    EVIDENCE_REQUIRED = "EVIDENCE_REQUIRED"


CATALOG: Mapping[Code, tuple[Impact, str]] = MappingProxyType({
    Code.INVALID_INPUT: (Impact.MANUAL, "Не заполнены или неверны поля: {fields}"),
    Code.DUPLICATE_MESSAGE: (Impact.AUTO, "Копия заявки {complaint_id} из строки {row}"),
    Code.COMPLAINT_ID_CONFLICT: (Impact.MANUAL, "Заявка с этим номером уже была в строке {row}, отличаются поля: {fields}"),
    Code.DATA_CONFLICT: (Impact.MANUAL, "Поля заявки противоречат транзакции: {fields}"),
    Code.AMBIGUOUS_MATCH: (Impact.MANUAL, "Подходят несколько транзакций: {n}"),
    Code.NO_EXACT_MATCH: (Impact.MANUAL, "Точного совпадения нет, у мерчанта есть транзакции этой карты: {n}"),
    Code.OUTSIDE_EXPORT_PERIOD: (Impact.MANUAL, "Дата покупки {purchase_date} вне периода выгрузки транзакций: "
                                                "транзакция могла не попасть в выгрузку"),
    Code.TXN_NOT_FOUND: (Impact.AUTO, "Транзакция не найдена ни по ID, ни по ARN, ни по карте у мерчанта"),
    Code.REPEAT_FOR_TRANSACTION: (Impact.AUTO, "Повторная заявка на {transaction_id}, первая — {complaint_id}"),
    Code.REPEAT_DIFFERENT_AMOUNT: (Impact.MANUAL, "Повторная заявка на {transaction_id} на другую сумму: "
                                                  "{disputed_amount}, в первой {complaint_id} — {first_amount}"),
    Code.WITHDRAWN: (Impact.AUTO, "Держатель карты отозвал заявку"),
    Code.UNCONFIRMED_FRAUD: (Impact.MANUAL, "Эмитент подозревает мошенничество, держатель карты не подтвердил"),
    Code.UNKNOWN_REASON: (Impact.MANUAL, "Неизвестная причина заявки: {reason}"),
    Code.TXN_DECLINED: (Impact.MANUAL, "Платёж отклонён, списания не было"),
    Code.TXN_PENDING: (Impact.MANUAL, "Платёж ещё не завершён"),
    Code.TXN_DATA_INCONSISTENT: (Impact.MANUAL, "Данные транзакции противоречивы: {what}"),
    Code.AMOUNT_EXCEEDS_TRANSACTION: (Impact.MANUAL, "Сумма заявки {disputed_amount} больше суммы платежа {amount}"),
    Code.ALREADY_REFUNDED: (Impact.CLOSING, "Деньги уже возвращены: {refunded_amount} из {amount}"),
    Code.ALREADY_CHARGED_BACK: (Impact.CLOSING, "Чарджбэк уже проведён: {charged_back_amount} из {amount}"),
    Code.PARTIAL_REFUND: (Impact.MANUAL, "Частичный возврат: {refunded_amount} из {amount}"),
    Code.PARTIAL_CHARGEBACK: (Impact.MANUAL, "Частичный чарджбэк: {charged_back_amount} из {amount}"),
    Code.PARTIAL_DISPUTE: (Impact.MANUAL, "Заявка на часть суммы: {disputed_amount} из {amount}"),
    Code.REFUND_RECOMMENDED: (Impact.MANUAL, "Сумма {disputed_amount} ниже порога {threshold}: рекомендуется рефанд"),
    Code.EVIDENCE_REQUIRED: (Impact.MANUAL, "Сумма {disputed_amount} не ниже порога {threshold}: "
                                            "для оспаривания нужны доказательства от мерчанта"),
})


@dataclass(frozen=True)
class Finding:
    """Сработавший код и значения для подстановки в текст."""
    code: Code
    params: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))

    @classmethod
    def of(cls, code: Code, **params) -> Finding:
        return cls(code, MappingProxyType(params))

    @property
    def impact(self) -> Impact:
        return CATALOG[self.code][0]

    @property
    def text(self) -> str:
        return CATALOG[self.code][1].format(**{k: fmt(v) for k, v in self.params.items()})
