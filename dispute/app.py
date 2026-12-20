"""Сценарий запуска: заявки из источника + база транзакций → решения → результат.

Не знает ни про xlsx, ни про YAML — работает только через контракты из ports.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .decision import processor
from .domain.model import Complaint
from .domain.settings import Settings
from .ports import ComplaintSource, ResultSink, RunReport, TransactionRepository


def run(source: ComplaintSource, transactions: TransactionRepository, sink: ResultSink,
        settings: Settings, run_time: datetime) -> tuple[Path, RunReport]:
    complaints = [Complaint.from_raw(row) for row in source.read()]
    decisions = processor.process(complaints, transactions, settings)
    report = RunReport(run_time=run_time, settings=settings,
                       source_name=source.name, source_size=len(complaints),
                       transactions=transactions, decisions=decisions)
    return sink.write(report), report
