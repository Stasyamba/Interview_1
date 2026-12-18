"""CLI: read complaints + transactions xlsx, run the engine, write the verdicts xlsx."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import openpyxl
import yaml
from openpyxl.styles import Alignment, Font

from .engine import (
    CODES, COMPLAINT_REQUIRED, DEFAULT_THRESHOLDS, RULES_VERSION, TXN_COLUMNS, TXN_REQUIRED,
    Complaint, Engine, Result, Txn,
)


class FileError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


def read_sheet(path: Path, required: list[str]) -> tuple[list[tuple[int, dict]], list[str], list[str]]:
    """Return (rows as (sheet_row, {col: value}), header, errors)."""
    if path.suffix.lower() != ".xlsx":
        return [], [], [f"{path.name}: не .xlsx файл"]
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - any read failure is a file-level error
        return [], [], [f"{path.name}: файл не читается ({e})"]
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header_row = next(rows, None) or ()
    header = [str(h).strip().lower() if h is not None else "" for h in header_row]
    missing = [c for c in required if c not in header]
    if missing:
        wb.close()
        return [], header, [f"{path.name}: нет обязательных колонок: {', '.join(missing)}"]
    out = []
    for i, values in enumerate(rows, start=2):
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in values):
            continue
        out.append((i, {h: v for h, v in zip(header, values) if h}))
    wb.close()
    return out, header, []


def load_inputs(complaints_path: Path, txns_path: Path):
    c_rows, _, errors = read_sheet(complaints_path, COMPLAINT_REQUIRED)
    t_rows, t_header, t_errors = read_sheet(txns_path, TXN_REQUIRED)
    errors += t_errors
    if not errors and not c_rows:
        errors.append(f"{complaints_path.name}: нет ни одной строки с данными")
    complaints = [Complaint.from_row(i, raw) for i, raw in c_rows]
    txns = [Txn.from_row(i, raw) for i, raw in t_rows]
    seen: dict[str, int] = {}
    for t in txns:
        if t.id is None:
            continue
        if t.id in seen:
            errors.append(f"{txns_path.name}: transaction_id {t.id} повторяется (строки {seen[t.id]} и {t.row})")
        else:
            seen[t.id] = t.row
    if errors:
        raise FileError(errors)
    txn_columns = TXN_COLUMNS + [h for h in t_header if h and h not in TXN_COLUMNS]
    return complaints, txns, txn_columns


def load_config(path: Path | None) -> tuple[dict[str, Decimal], str]:
    if path is None:
        return dict(DEFAULT_THRESHOLDS), RULES_VERSION
    cfg = yaml.safe_load(path.read_text()) or {}
    thresholds = cfg.get("refund_threshold")
    thresholds = DEFAULT_THRESHOLDS if thresholds is None else {
        str(k).upper(): Decimal(str(v)) for k, v in thresholds.items()
    }
    return dict(thresholds), str(cfg.get("rules_version", RULES_VERSION))


def _num(d: Decimal | None):
    return None if d is None else float(d)


VERDICT_COLUMNS = [
    "source_row", "complaint_id", "received_time_utc", "reason", "disputed_amount", "currency", "notes",
    "verdict", "reason_codes", "reason_text", "match_method", "linked_transaction_ids",
    "related_complaint_id", "related_source_row",
    "txn_amount", "txn_currency", "txn_status", "txn_refunded_amount", "txn_charged_back_amount",
    "txn_card_scheme", "txn_merchant_order_id", "refund_threshold",
]


def write_result(out_dir: Path, run_time: datetime, complaints: list[Complaint], results: list[Result],
                 txn_columns: list[str], meta: dict) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Verdicts"
    ws.append(VERDICT_COLUMNS)
    for c, r in zip(complaints, results):
        t = r.txn if r.match_method != "NONE" else None
        ws.append([
            c.row, c.raw.get("complaint_id"), c.raw.get("received_time_utc"), c.raw.get("reason"),
            c.raw.get("disputed_amount"), c.raw.get("currency"), c.raw.get("notes"),
            r.verdict, "; ".join(r.reason_codes), "\n".join(r.reason_texts), r.match_method,
            "; ".join(tx.id or f"row {tx.row}" for _, tx in r.links) or None,
            r.related.complaint_id if r.related else None, r.related.row if r.related else None,
            *( [t.raw.get(k) for k in ("amount", "currency", "status", "refunded_amount",
                                        "charged_back_amount", "card_scheme", "merchant_order_id")]
               if t else [None] * 7 ),
            _num(r.threshold),
        ])
    for row in ws.iter_rows(min_row=2, min_col=10, max_col=10):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")

    ws = wb.create_sheet("Linked_Transactions")
    ws.append(["source_row", "complaint_id", "link_role", *txn_columns])
    for c, r in zip(complaints, results):
        for role, tx in r.links:
            ws.append([c.row, c.raw.get("complaint_id"), role, *[tx.raw.get(k) for k in txn_columns]])

    ws = wb.create_sheet("Run_Info")
    ws.append(["key", "value"])
    for k, v in meta.items():
        ws.append([k, v])

    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"dispute_verdicts_{run_time:%Y%m%d_%H%M%S}.xlsx"
    wb.save(path)
    return path


def process(complaints_path: Path, txns_path: Path, out_dir: Path, config: Path | None = None,
            run_time: datetime | None = None) -> tuple[Path, list[Complaint], list[Result]]:
    run_time = run_time or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    thresholds, rules_version = load_config(config)
    complaints, txns, txn_columns = load_inputs(complaints_path, txns_path)
    results = Engine(txns, thresholds).run(complaints)

    verdicts = Counter(r.verdict for r in results)
    codes = Counter(code for r in results for code in r.reason_codes)
    meta = {
        "run_time_utc": run_time.strftime("%Y-%m-%d %H:%M:%S"),
        "complaints_file": complaints_path.name,
        "complaints_rows": len(complaints),
        "transactions_file": txns_path.name,
        "transactions_rows": len(txns),
        "rules_version": rules_version,
        **{f"refund_threshold.{k}": float(v) for k, v in sorted(thresholds.items())},
        **{f"verdict.{k}": verdicts.get(k, 0) for k in ("AUTO", "MANUAL")},
        **{f"code.{k}": codes[k] for k in CODES if codes.get(k)},
    }
    path = write_result(out_dir, run_time, complaints, results, txn_columns, meta)
    return path, complaints, results


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dispute", description="Обработка заявок на диспут")
    p.add_argument("--complaints", required=True, type=Path, help="xlsx файл заявок")
    p.add_argument("--transactions", required=True, type=Path, help="xlsx выгрузка транзакций PSP")
    p.add_argument("--out-dir", default=Path("."), type=Path, help="куда положить результат")
    p.add_argument("--config", type=Path, help="YAML с refund_threshold и rules_version")
    a = p.parse_args(argv)
    try:
        path, _, results = process(a.complaints, a.transactions, a.out_dir, a.config)
    except FileError as e:
        print("Ошибки входных файлов, результат не сформирован:", file=sys.stderr)
        for err in e.errors:
            print(f"  - {err}", file=sys.stderr)
        return 2
    v = Counter(r.verdict for r in results)
    print(f"{path}  AUTO={v['AUTO']} MANUAL={v['MANUAL']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
