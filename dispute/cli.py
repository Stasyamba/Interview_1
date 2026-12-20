"""CLI: собирает адаптеры для файлов и запускает сценарий из app."""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from . import app
from .adapters.complaints_xlsx import ComplaintsXlsx
from .adapters.config_yaml import load_settings
from .adapters.report_xlsx import ReportXlsx
from .adapters.transactions_xlsx import load_transactions_xlsx
from .ports import InputFileError, RunReport


def run_files(complaints: Path, transactions: Path, out_dir: Path, config: Path | None,
              run_time: datetime) -> tuple[Path, RunReport]:
    """Открывает оба файла, собирая ошибки уровня файла по обоим, и запускает обработку."""
    source = _open(ComplaintsXlsx, complaints)
    repo = _open(load_transactions_xlsx, transactions)
    errors = [e for opened in (source, repo) if isinstance(opened, InputFileError) for e in opened.errors]
    if errors:
        raise InputFileError(errors)
    return app.run(source, repo, ReportXlsx(out_dir), load_settings(config), run_time)


def _open[T](factory: Callable[[Path], T], path: Path) -> T | InputFileError:
    try:
        return factory(path)
    except InputFileError as e:
        return e


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dispute", description="Обработка заявок на диспут")
    p.add_argument("--complaints", required=True, type=Path, help="xlsx файл заявок")
    p.add_argument("--transactions", required=True, type=Path, help="xlsx выгрузка транзакций PSP")
    p.add_argument("--out-dir", default=Path("."), type=Path, help="куда положить результат")
    p.add_argument("--config", type=Path, help="YAML с refund_threshold и rules_version")
    a = p.parse_args(argv)
    try:
        path, report = run_files(a.complaints, a.transactions, a.out_dir, a.config, now_utc())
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
