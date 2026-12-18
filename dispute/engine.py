"""Rules engine for dispute complaints. Pure logic: rows in, verdicts out."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

RULES_VERSION = "1.0"
DEFAULT_THRESHOLDS = {"EUR": Decimal("100"), "USD": Decimal("100"), "GBP": Decimal("100")}

KNOWN_REASONS = {"UNRECOGNIZED_TRANSACTION", "FRAUD_SUSPECTED", "WITHDRAWN"}
TXN_STATUSES = {"SETTLED", "REFUNDED", "PENDING", "DECLINED"}
CARD_SCHEMES = {"VISA", "MASTERCARD"}

COMPLAINT_COLUMNS = [
    "complaint_id", "received_time_utc", "transaction_id", "acquirer_reference",
    "purchase_date_utc", "merchant_name", "card_token", "disputed_amount",
    "currency", "reason", "notes",
]
COMPLAINT_REQUIRED = [
    "complaint_id", "received_time_utc", "purchase_date_utc", "merchant_name",
    "card_token", "disputed_amount", "currency", "reason",
]
TXN_COLUMNS = [
    "transaction_id", "merchant_order_id", "acquirer_reference", "transaction_time_utc",
    "merchant_name", "card_token", "card_scheme", "amount", "currency", "status",
    "refunded_amount", "charged_back_amount",
]
TXN_REQUIRED = [
    "transaction_id", "transaction_time_utc", "merchant_name", "card_token",
    "card_scheme", "amount", "currency", "status",
]

# code -> (verdict impact, operator text template)
MANUAL, AUTO, CLOSING = "MANUAL", "AUTO", "CLOSING"
CODES = {
    "INVALID_INPUT": (MANUAL, "Не заполнены или неверны поля: {fields}"),
    "DUPLICATE_MESSAGE": (AUTO, "Копия заявки {complaint_id} из строки {row}"),
    "COMPLAINT_ID_CONFLICT": (MANUAL, "Заявка с этим номером уже была в строке {row}, отличаются поля: {fields}"),
    "DATA_CONFLICT": (MANUAL, "Поля заявки противоречат транзакции: {fields}"),
    "AMBIGUOUS_MATCH": (MANUAL, "Подходят несколько транзакций: {n}"),
    "NO_EXACT_MATCH": (MANUAL, "Точного совпадения нет, у мерчанта есть транзакции этой карты: {n}"),
    "TXN_NOT_FOUND": (AUTO, "Транзакция не найдена ни по ID, ни по ARN, ни по карте у мерчанта"),
    "REPEAT_FOR_TRANSACTION": (AUTO, "Повторная заявка на {transaction_id}, первая — {complaint_id}"),
    "WITHDRAWN": (AUTO, "Держатель карты отозвал заявку"),
    "UNCONFIRMED_FRAUD": (MANUAL, "Эмитент подозревает мошенничество, держатель карты не подтвердил"),
    "UNKNOWN_REASON": (MANUAL, "Неизвестная причина заявки: {reason}"),
    "TXN_DECLINED": (MANUAL, "Платёж отклонён, списания не было"),
    "TXN_PENDING": (MANUAL, "Платёж ещё не завершён"),
    "TXN_DATA_INCONSISTENT": (MANUAL, "Данные транзакции противоречивы: {what}"),
    "AMOUNT_EXCEEDS_TRANSACTION": (MANUAL, "Сумма заявки {disputed_amount} больше суммы платежа {amount}"),
    "ALREADY_REFUNDED": (CLOSING, "Деньги уже возвращены: {refunded_amount} из {amount}"),
    "ALREADY_CHARGED_BACK": (CLOSING, "Чарджбэк уже проведён: {charged_back_amount} из {amount}"),
    "PARTIAL_REFUND": (MANUAL, "Частичный возврат: {refunded_amount} из {amount}"),
    "PARTIAL_CHARGEBACK": (MANUAL, "Частичный чарджбэк: {charged_back_amount} из {amount}"),
    "PARTIAL_DISPUTE": (MANUAL, "Заявка на часть суммы: {disputed_amount} из {amount}"),
    "REFUND_RECOMMENDED": (MANUAL, "Сумма {disputed_amount} ниже порога {threshold}: рекомендуется рефанд"),
    "EVIDENCE_REQUIRED": (MANUAL, "Сумма {disputed_amount} не ниже порога {threshold}: для оспаривания нужны доказательства от мерчанта"),
}

# ---------------------------------------------------------------- normalization

_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_D_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CUR_RE = re.compile(r"^[A-Z]{3}$")
CENT = Decimal("0.01")


def text(v) -> str | None:
    """Trimmed string; empty -> None. Integral floats lose the '.0'."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, datetime):
        v = v.strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(v, date):
        v = v.isoformat()
    s = str(v).strip()
    return s or None


def parse_datetime(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    s = text(v)
    if s is None or not _DT_RE.match(s):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def parse_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = text(v)
    if s is None or not _D_RE.match(s):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_amount(v) -> Decimal | None:
    """Number rounded half-up to 2 places; None if not a number."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
    else:
        s = text(v)
        if s is None:
            return None
        try:
            d = Decimal(s.replace(",", "."))
        except InvalidOperation:
            return None
    if not d.is_finite():
        return None
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(d: Decimal | None) -> str:
    return "" if d is None else f"{d:.2f}"


# ---------------------------------------------------------------- models

@dataclass
class Complaint:
    row: int
    raw: dict
    complaint_id: str | None = None
    received: datetime | None = None
    transaction_id: str | None = None
    arn: str | None = None
    purchase_date: date | None = None
    merchant: str | None = None
    card: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    reason: str | None = None
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: int, raw: dict) -> "Complaint":
        c = cls(row=row, raw=raw)
        c.complaint_id = text(raw.get("complaint_id"))
        c.received = parse_datetime(raw.get("received_time_utc"))
        c.transaction_id = text(raw.get("transaction_id"))
        c.arn = text(raw.get("acquirer_reference"))
        c.purchase_date = parse_date(raw.get("purchase_date_utc"))
        c.merchant = text(raw.get("merchant_name"))
        c.card = text(raw.get("card_token"))
        c.amount = parse_amount(raw.get("disputed_amount"))
        cur = text(raw.get("currency"))
        c.currency = cur.upper() if cur else None
        c.reason = text(raw.get("reason"))

        checks = {
            "complaint_id": c.complaint_id is not None,
            "received_time_utc": c.received is not None,
            "purchase_date_utc": c.purchase_date is not None,
            "merchant_name": c.merchant is not None,
            "card_token": c.card is not None,
            "disputed_amount": c.amount is not None and c.amount > 0,
            "currency": c.currency is not None and bool(_CUR_RE.match(c.currency)),
            "reason": c.reason is not None,
        }
        c.errors = [f for f, ok in checks.items() if not ok]
        return c

    def fingerprint(self) -> dict:
        """Normalized values of all input columns, for duplicate detection."""
        out = {}
        for col in COMPLAINT_COLUMNS:
            v = self.raw.get(col)
            a = parse_amount(v) if col == "disputed_amount" else None
            out[col] = str(a) if a is not None else (text(v) or "")
        out["currency"] = out["currency"].upper()
        return out


@dataclass
class Txn:
    row: int
    raw: dict
    id: str | None = None
    arn: str | None = None
    date: date | None = None
    merchant: str | None = None
    card: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    status: str | None = None
    refunded: Decimal | None = None
    charged_back: Decimal | None = None
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: int, raw: dict) -> "Txn":
        t = cls(row=row, raw=raw)
        t.id = text(raw.get("transaction_id"))
        t.arn = text(raw.get("acquirer_reference"))
        dt = parse_datetime(raw.get("transaction_time_utc"))
        t.date = dt.date() if dt else None
        t.merchant = text(raw.get("merchant_name"))
        t.card = text(raw.get("card_token"))
        t.amount = parse_amount(raw.get("amount"))
        cur = text(raw.get("currency"))
        t.currency = cur.upper() if cur else None
        status = text(raw.get("status"))
        t.status = status.upper() if status else None
        scheme = text(raw.get("card_scheme"))

        def optional_amount(col):
            v = raw.get(col)
            if text(v) is None:
                return Decimal("0.00"), True
            a = parse_amount(v)
            return a, a is not None and a >= 0

        t.refunded, ok_ref = optional_amount("refunded_amount")
        t.charged_back, ok_cb = optional_amount("charged_back_amount")
        checks = {
            "transaction_id": t.id is not None,
            "transaction_time_utc": dt is not None,
            "merchant_name": t.merchant is not None,
            "card_token": t.card is not None,
            "card_scheme": scheme is not None and scheme.upper() in CARD_SCHEMES,
            "amount": t.amount is not None and t.amount > 0,
            "currency": t.currency is not None and bool(_CUR_RE.match(t.currency)),
            "status": t.status in TXN_STATUSES,
            "refunded_amount": ok_ref,
            "charged_back_amount": ok_cb,
        }
        t.errors = [f for f, ok in checks.items() if not ok]
        if not ok_ref:
            t.refunded = None
        if not ok_cb:
            t.charged_back = None
        return t


@dataclass
class Result:
    row: int
    codes: list[tuple[str, dict]] = field(default_factory=list)   # (code, template params)
    links: list[tuple[str, Txn]] = field(default_factory=list)     # (role, txn)
    match_method: str = "NONE"
    txn: Txn | None = None                                         # unambiguous match
    related: Complaint | None = None
    threshold: Decimal | None = None

    @property
    def verdict(self) -> str:
        impacts = {CODES[c][0] for c, _ in self.codes}
        if MANUAL in impacts:
            return MANUAL
        return AUTO

    @property
    def reason_codes(self) -> list[str]:
        return [c for c, _ in self.codes]

    @property
    def reason_texts(self) -> list[str]:
        return [CODES[c][1].format(**p) for c, p in self.codes]

    def link(self, role: str, txns):
        seen = {t.row for _, t in self.links}
        for t in sorted(txns, key=lambda t: (t.id or "", t.row)):
            if t.row not in seen:
                self.links.append((role, t))
                seen.add(t.row)


# ---------------------------------------------------------------- engine

def _conflicts(c: Complaint, t: Txn, fields: list[str]) -> list[str]:
    """Fields where both sides are filled and differ."""
    pairs = {
        "transaction_id": (c.transaction_id, t.id),
        "acquirer_reference": (c.arn, t.arn),
        "card_token": (c.card, t.card),
        "merchant_name": (c.merchant and c.merchant.lower(), t.merchant and t.merchant.lower()),
        "purchase_date_utc": (c.purchase_date, t.date),
        "currency": (c.currency, t.currency),
    }
    out = []
    for f in fields:
        a, b = pairs[f]
        if a is not None and b is not None and a != b:
            ca, cb = {
                "merchant_name": (c.merchant, t.merchant),
            }.get(f, (a, b))
            out.append(f"{f} ({ca} в заявке, {cb} в транзакции)")
    return out


class Engine:
    def __init__(self, txns: list[Txn], thresholds: dict[str, Decimal] | None = None):
        self.txns = txns
        self.thresholds = DEFAULT_THRESHOLDS if thresholds is None else thresholds
        self.by_id = {t.id: t for t in txns if t.id}
        self.by_arn: dict[str, list[Txn]] = {}
        self.by_card_merchant: dict[tuple, list[Txn]] = {}
        for t in txns:
            if t.arn:
                self.by_arn.setdefault(t.arn, []).append(t)
            if t.card and t.merchant:
                self.by_card_merchant.setdefault((t.card, t.merchant.lower()), []).append(t)

    def run(self, complaints: list[Complaint]) -> list[Result]:
        far = datetime.max
        order = sorted(complaints, key=lambda c: (c.received or far, c.complaint_id or "", c.row))
        first_by_cid: dict[str, tuple[Complaint, Result]] = {}
        first_by_txn: dict[int, Complaint] = {}
        results: dict[int, Result] = {}
        for c in order:
            r = Result(row=c.row)
            results[c.row] = r
            self._process(c, r, first_by_cid, first_by_txn)
            if c.complaint_id and c.complaint_id not in first_by_cid:
                first_by_cid[c.complaint_id] = (c, r)
        return [results[c.row] for c in complaints]

    def _process(self, c, r, first_by_cid, first_by_txn):
        # Stage 1: validation
        if c.errors:
            r.codes.append(("INVALID_INPUT", {"fields": ", ".join(c.errors)}))
            if c.transaction_id in self.by_id:
                r.link("REFERENCED_BY_ID", [self.by_id[c.transaction_id]])
            return

        # Stage 2: dedup
        if c.complaint_id in first_by_cid:
            first, first_r = first_by_cid[c.complaint_id]
            r.related = first
            r.links = list(first_r.links)
            a, b = first.fingerprint(), c.fingerprint()
            diff = [k for k in COMPLAINT_COLUMNS if a[k] != b[k]]
            if diff:
                r.codes.append(("COMPLAINT_ID_CONFLICT", {"row": first.row, "fields": ", ".join(diff)}))
            else:
                r.codes.append(("DUPLICATE_MESSAGE", {"complaint_id": first.complaint_id, "row": first.row}))
            return

        # Stage 3: matching
        txn = self._match(c, r)
        if txn is None:
            return
        r.txn = txn

        # Stage 4: repeat
        if txn.row in first_by_txn:
            first = first_by_txn[txn.row]
            r.related = first
            r.codes.append(("REPEAT_FOR_TRANSACTION", {"transaction_id": txn.id, "complaint_id": first.complaint_id}))
            return
        first_by_txn[txn.row] = c

        # Stage 5: evaluation
        self._evaluate(c, txn, r)

    def _match(self, c: Complaint, r: Result) -> Txn | None:
        consistency = ["card_token", "merchant_name", "purchase_date_utc", "currency"]

        # 3.1 by transaction_id
        if c.transaction_id and c.transaction_id in self.by_id:
            t = self.by_id[c.transaction_id]
            r.link("REFERENCED_BY_ID", [t])
            if c.arn:
                r.link("REFERENCED_BY_ARN", [x for x in self.by_arn.get(c.arn, []) if x is not t])
            conflicts = _conflicts(c, t, ["acquirer_reference"] + consistency)
            if conflicts:
                r.codes.append(("DATA_CONFLICT", {"fields": "; ".join(conflicts)}))
                return None
            r.match_method = "TRANSACTION_ID"
            return t

        # 3.2 by ARN
        arn_hits = self.by_arn.get(c.arn, []) if c.arn else []
        if arn_hits:
            if c.transaction_id:  # filled but not found
                r.link("REFERENCED_BY_ARN", arn_hits)
                r.codes.append(("DATA_CONFLICT", {"fields": f"transaction_id ({c.transaction_id} не найден)"}))
                return None
            if len(arn_hits) > 1:
                r.link("CANDIDATE", arn_hits)
                r.codes.append(("AMBIGUOUS_MATCH", {"n": len(arn_hits)}))
                return None
            t = arn_hits[0]
            r.link("REFERENCED_BY_ARN", [t])
            conflicts = _conflicts(c, t, consistency)
            if conflicts:
                r.codes.append(("DATA_CONFLICT", {"fields": "; ".join(conflicts)}))
                return None
            r.match_method = "ARN"
            return t

        # 3.3 by attributes
        same = self.by_card_merchant.get((c.card, c.merchant.lower()), [])
        exact = [t for t in same if t.date == c.purchase_date and t.currency == c.currency and t.amount == c.amount]
        unresolved = [f"{f} ({v} не найден)" for f, v in
                      (("transaction_id", c.transaction_id), ("acquirer_reference", c.arn)) if v]
        if len(exact) == 1:
            if unresolved:
                r.link("CANDIDATE", exact)
                r.codes.append(("DATA_CONFLICT", {"fields": "; ".join(unresolved)}))
                return None
            r.link("MATCHED_BY_ATTRIBUTES", exact)
            r.match_method = "ATTRIBUTES"
            return exact[0]
        if len(exact) > 1:
            r.link("CANDIDATE", exact)
            r.codes.append(("AMBIGUOUS_MATCH", {"n": len(exact)}))
            return None
        if same:
            r.link("CANDIDATE", same)
            r.codes.append(("NO_EXACT_MATCH", {"n": len(same)}))
            return None
        r.codes.append(("TXN_NOT_FOUND", {}))
        return None

    def _evaluate(self, c: Complaint, t: Txn, r: Result):
        if c.reason == "WITHDRAWN":
            r.codes.append(("WITHDRAWN", {}))
            return

        add = lambda code, **p: r.codes.append((code, p))
        if c.reason == "FRAUD_SUSPECTED":
            add("UNCONFIRMED_FRAUD")
        elif c.reason not in KNOWN_REASONS:
            add("UNKNOWN_REASON", reason=c.reason)
        if t.status == "DECLINED":
            add("TXN_DECLINED")
        elif t.status == "PENDING":
            add("TXN_PENDING")

        amount, ref, cb = t.amount, t.refunded, t.charged_back
        amounts_ok = amount is not None and ref is not None and cb is not None
        problems = [f"неверный формат поля {f}" for f in t.errors]
        if amounts_ok:
            covered = ref + cb
            if t.status in ("DECLINED", "PENDING") and covered > 0:
                problems.append(f"статус {t.status} при возвратах/чарджбэках {fmt(covered)}")
            if t.status == "REFUNDED" and ref == 0:
                problems.append("статус REFUNDED при refunded_amount = 0")
            if covered > amount:
                problems.append(f"покрытая сумма {fmt(covered)} больше суммы платежа {fmt(amount)}")
        if problems:
            add("TXN_DATA_INCONSISTENT", what="; ".join(problems))

        p = {"amount": fmt(amount), "disputed_amount": fmt(c.amount),
             "refunded_amount": fmt(ref), "charged_back_amount": fmt(cb)}
        if amount is not None and c.amount > amount:
            add("AMOUNT_EXCEEDS_TRANSACTION", **p)
        if amounts_ok and t.status not in ("DECLINED", "PENDING"):
            covered = ref + cb
            if covered >= amount:
                if ref > 0:
                    add("ALREADY_REFUNDED", **p)
                if cb > 0:
                    add("ALREADY_CHARGED_BACK", **p)
            else:
                if ref > 0:
                    add("PARTIAL_REFUND", **p)
                if cb > 0:
                    add("PARTIAL_CHARGEBACK", **p)
                if c.amount < amount:
                    add("PARTIAL_DISPUTE", **p)

        if r.codes:
            return
        threshold = self.thresholds.get(c.currency)
        r.threshold = threshold
        params = {"disputed_amount": fmt(c.amount), "threshold": fmt(threshold) if threshold is not None else "не задан"}
        if threshold is not None and c.amount < threshold:
            add("REFUND_RECOMMENDED", **params)
        else:
            add("EVIDENCE_REQUIRED", **params)
