"""CLI: собирает адаптеры для файлов и запускает сценарий из app."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import app
from .adapters.complaints_xlsx import ComplaintsXlsx
from .adapters.config_yaml import load_settings
from .adapters.report_xlsx import ReportXlsx
from .adapters.transactions_xlsx import load_transactions_xlsx
from .ports import InputFileError, RunReport


def run_files(complaints: Path, transactions: Path, out_dir: Path, config: Path | None = None,
              run_time: datetime | None = None) -> tuple[Path, RunReport]:
    """Открывает оба файла, собирая ошибки уровня файла по обоим, и запускает обработку."""
    errors: list[str] = []
    source = repo = None
    try:
        source = ComplaintsXlsx(complaints)
    except InputFileError as e:
        errors += e.errors
    try:
        repo = load_transactions_xlsx(transactions)
    except InputFileError as e:
        errors += e.errors
    if errors:
        raise InputFileError(errors)

    run_time = run_time or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    return app.run(source, repo, ReportXlsx(out_dir), load_settings(config), run_time)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dispute", description="Обработка заявок на диспут")
    p.add_argument("--complaints", required=True, type=Path, help="xlsx файл заявок")
    p.add_argument("--transactions", required=True, type=Path, help="xlsx выгрузка транзакций PSP")
    p.add_argument("--out-dir", default=Path("."), type=Path, help="куда положить результат")
    p.add_argument("--config", type=Path, help="YAML с refund_threshold и rules_version")
    a = p.parse_args(argv)
    try:
        path, report = run_files(a.complaints, a.transactions, a.out_dir, a.config)
    except InputFileError as e:
        print("Ошибки входных файлов, результат не сформирован:", file=sys.stderr)
        for err in e.errors:
            print(f"  - {err}", file=sys.stderr)
        return 2
    v = Counter(d.verdict.value for d in report.decisions)
    print(f"{path}  AUTO={v['AUTO']} MANUAL={v['MANUAL']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
