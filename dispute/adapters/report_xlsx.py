"""Адаптер файла результата → ResultSink (спека: «Выходные данные: файл результата»)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font

from ..domain.model import Decision, MatchMethod
from ..domain.reasons import Code
from ..ports import RunReport

VERDICT_COLUMNS = [
    "source_row", "complaint_id", "received_time_utc", "reason", "disputed_amount", "currency", "notes",
    "verdict", "reason_codes", "reason_text", "match_method", "linked_transaction_ids",
    "related_complaint_id", "related_source_row",
    "txn_amount", "txn_currency", "txn_status", "txn_refunded_amount", "txn_charged_back_amount",
    "txn_card_scheme", "txn_merchant_order_id", "refund_threshold",
]
TXN_FIELDS = ["amount", "currency", "status", "refunded_amount", "charged_back_amount",
              "card_scheme", "merchant_order_id"]
COMPLAINT_FIELDS = ["complaint_id", "received_time_utc", "reason", "disputed_amount", "currency", "notes"]


class ReportXlsx:
    def __init__(self, out_dir: Path):
        self.out_dir = out_dir

    def write(self, report: RunReport) -> Path:
        wb = openpyxl.Workbook()
        _verdicts_sheet(wb.active, report.decisions)
        _links_sheet(wb.create_sheet("Linked_Transactions"), report)
        _run_info_sheet(wb.create_sheet("Run_Info"), report)
        for sheet in wb.worksheets:
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[1]:
                cell.font = Font(bold=True)

        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"dispute_verdicts_{report.run_time:%Y%m%d_%H%M%S}.xlsx"
        wb.save(path)
        return path


def _verdicts_sheet(ws, decisions: list[Decision]) -> None:
    ws.title = "Verdicts"
    ws.append(VERDICT_COLUMNS)
    for d in decisions:
        c = d.complaint
        matched = d.transaction if d.match_method != MatchMethod.NONE else None
        ws.append([
            c.row, *[c.raw.get(k) for k in COMPLAINT_FIELDS],
            d.verdict.value, "; ".join(d.codes), "\n".join(d.texts), d.match_method.value,
            "; ".join(link.transaction.id or f"row {link.transaction.row}" for link in d.links) or None,
            d.related.complaint_id if d.related else None,
            d.related.row if d.related else None,
            *([matched.raw.get(k) for k in TXN_FIELDS] if matched else [None] * len(TXN_FIELDS)),
            float(d.threshold) if d.threshold is not None else None,
        ])
    text_col = VERDICT_COLUMNS.index("reason_text") + 1
    for (cell,) in ws.iter_rows(min_row=2, min_col=text_col, max_col=text_col):
        cell.alignment = Alignment(wrap_text=True, vertical="top")


def _links_sheet(ws, report: RunReport) -> None:
    columns = report.transactions.columns
    ws.append(["source_row", "complaint_id", "link_role", *columns])
    for d in report.decisions:
        for link in d.links:
            ws.append([d.complaint.row, d.complaint.raw.get("complaint_id"), link.role.value,
                       *[link.transaction.raw.get(k) for k in columns]])


def _run_info_sheet(ws, report: RunReport) -> None:
    verdicts = Counter(d.verdict.value for d in report.decisions)
    codes = Counter(code for d in report.decisions for code in d.codes)
    s = report.settings
    ws.append(["key", "value"])
    rows = [
        ("run_time_utc", report.run_time.strftime("%Y-%m-%d %H:%M:%S")),
        ("complaints_file", report.source_name),
        ("complaints_rows", report.source_size),
        ("transactions_file", report.transactions.name),
        ("transactions_rows", report.transactions.size),
        ("rules_version", s.rules_version),
        *[(f"refund_threshold.{cur}", float(v)) for cur, v in sorted(s.refund_thresholds.items())],
        *[(f"verdict.{v}", verdicts.get(v, 0)) for v in ("AUTO", "MANUAL")],
        *[(f"code.{code}", codes[code]) for code in Code if codes.get(code)],
    ]
    for row in rows:
        ws.append(list(row))
