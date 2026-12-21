"""Чтение таблиц и чисел из docs/spec.md — чтобы тесты брали требования прямо из спеки."""
from __future__ import annotations

import re
from functools import cache

from tests.builders import ROOT

SPEC = ROOT / "docs" / "spec.md"


@cache
def _lines() -> tuple[str, ...]:
    return tuple(SPEC.read_text(encoding="utf-8").splitlines())


def section(title: str) -> list[str]:
    """Строки раздела `## <title>` до следующего раздела того же уровня."""
    lines = _lines()
    start = next(i for i, line in enumerate(lines) if line.startswith("## ") and title in line)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return list(lines[start + 1:end])


def table(section_title: str, first_header: str) -> list[dict[str, str]]:
    """Таблица раздела, у которой первый заголовок = first_header; строки — словари колонка → ячейка."""
    lines = section(section_title)
    start = next(i for i, line in enumerate(lines) if _cells(line)[:1] == [first_header])
    header = _cells(lines[start])
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append(dict(zip(header, _cells(line))))
    return rows


def text(section_title: str) -> str:
    return "\n".join(section(section_title))


def quoted(cell: str) -> list[str]:
    """Значения в обратных кавычках: "`a`, `b`" → ["a", "b"]."""
    return re.findall(r"`([^`]+)`", cell)


def _cells(line: str) -> list[str]:
    if not line.startswith("|"):
        return []
    return [c.strip() for c in line.strip().strip("|").split(" | ")]
