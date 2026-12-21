"""Проверка тестов намеренными поломками кода (мутациями).

Каждая мутация — правдоподобная ошибка реализации правила спеки. Скрипт вносит её в код, гоняет тесты
и возвращает файл как был. Мутация, после которой тесты зелёные, — дыра в тестах.

    .venv/bin/python scripts/mutation_check.py
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Mutation:
    rule: str      # какое правило спеки ломаем
    file: str
    before: str
    after: str


MUTATIONS = [
    Mutation("порог строгий: сумма, равная порогу, — EVIDENCE_REQUIRED",
             "dispute/decision/assessment.py", "c.amount < threshold", "c.amount <= threshold"),
    Mutation("покрытие не проверяется для DECLINED и PENDING",
             "dispute/decision/assessment.py", "if t.status not in NOT_COMPLETED:", "if True:"),
    Mutation("WITHDRAWN закрывает заявку до проверок",
             "dispute/decision/assessment.py", "if complaint.reason == ComplaintReason.WITHDRAWN:", "if False:"),
    Mutation("merchant_name сравнивается без учёта регистра",
             "dispute/decision/matching.py",
             'return value.lower() if name == "merchant_name" else value', "return value"),
    Mutation("3.3: заполненный, но не найденный ID → DATA_CONFLICT",
             "dispute/decision/matching.py",
             "    if len(exact) == 1 and not not_found:", "    if len(exact) == 1:"),
    Mutation("3.1: acquirer_reference сверяется с транзакцией",
             "dispute/decision/matching.py", '("acquirer_reference", *CONSISTENCY_FIELDS)', "CONSISTENCY_FIELDS"),
    Mutation("дубль сравнивается с первой строкой, а не с последней",
             "dispute/decision/processor.py",
             "by_complaint_id.setdefault(complaint_id, decision)", "by_complaint_id[complaint_id] = decision"),
    Mutation("первой на транзакцию считается только однозначно сопоставленная заявка",
             "dispute/decision/processor.py",
             "return isinstance(decision.match, Match) and", "return bool(decision.links) and"),
    Mutation("дубль ссылается на первую строку",
             "dispute/decision/dedup.py",
             "related=Related.to(first.source)", "related=Related.to(complaint.source)"),
    Mutation("INVALID_INPUT прикладывает транзакцию только из transaction_id",
             "dispute/decision/validation.py", "if ref.kind is RefKind.ID", "if True"),
    Mutation("в сумме не больше знаков, чем у валюты",
             "dispute/domain/parsing.py", "_decimal_places(parsed[c]) > places", "_decimal_places(parsed[c]) > 2"),
    Mutation("суммы сначала округляются до 5 знаков (шум Excel — не ошибка)",
             "dispute/domain/parsing.py",
             "return d.quantize(NOISE_PLACES, rounding=ROUND_HALF_UP)", "return d"),
    Mutation("отозванная заявка не считается первой на транзакцию",
             "dispute/decision/processor.py", "and Code.WITHDRAWN not in decision.codes", ""),
    Mutation("повтор на другую сумму — REPEAT_DIFFERENT_AMOUNT, MANUAL",
             "dispute/decision/repeat.py", "if first_amount == match.complaint.amount:", "if True:"),
    Mutation("ненайденная ссылка при пустом поиске — DATA_CONFLICT, а не TXN_NOT_FOUND",
             "dispute/decision/matching.py", "    if not_found:  # эмитент", "    if False:  # эмитент"),
    Mutation("дата покупки вне периода выгрузки — OUTSIDE_EXPORT_PERIOD",
             "dispute/decision/matching.py", "if not transactions.covers(c.purchase_date):", "if False:"),
    Mutation("период выгрузки включает крайние дни",
             "dispute/adapters/transactions_xlsx.py",
             "self._period[0] <= day <= self._period[1]", "self._period[0] < day < self._period[1]"),
    Mutation("пустые строки файла пропускаются",
             "dispute/adapters/xlsx_sheet.py", "if not _is_blank(values)", "if True"),
    Mutation("в листах закреплён заголовок",
             "dispute/adapters/report_xlsx.py", 'sheet.freeze_panes = "A2"', "pass"),
    Mutation("поля транзакции — только при однозначном сопоставлении",
             "dispute/adapters/report_xlsx.py", "if isinstance(match, Match):", "if True:"),
]


def tests_pass() -> tuple[bool, str]:
    run = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
                         cwd=ROOT, capture_output=True, text=True)
    return run.returncode == 0, run.stdout.strip().splitlines()[-1]


def main() -> int:
    ok, summary = tests_pass()
    if not ok:
        print(f"тесты красные ещё до мутаций: {summary}")
        return 1
    survived = 0
    for m in MUTATIONS:
        path = ROOT / m.file
        original = path.read_text(encoding="utf-8")
        assert original.count(m.before) == 1, f"мутация устарела, нет в коде: {m.file}: {m.before}"
        try:
            path.write_text(original.replace(m.before, m.after), encoding="utf-8")
            passed, summary = tests_pass()
        finally:
            path.write_text(original, encoding="utf-8")
        survived += passed
        print(f"{'ВЫЖИЛА' if passed else 'поймана'}  {m.rule}  ({summary})")
    print(f"\nпоймано {len(MUTATIONS) - survived} из {len(MUTATIONS)}")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
