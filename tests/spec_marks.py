"""Разметка тестов пунктами спецификации и кодом, который их реализует.

    pytestmark = spec.section("Этап 3: сопоставление с транзакцией")   # раздел docs/spec.md

    @spec.item("3.2. По acquirer_reference", implemented_by=[matching.find, TransactionRepository.lookup])
    class TestByArn: ...

implemented_by принимает сами объекты кода (функции, классы, модули): переименовали — тест не
импортируется, ссылка не устаревает молча. `pytest --spec-report` печатает дерево
«раздел → пункт → модули → сценарии» с результатами.
"""
from __future__ import annotations

import inspect
from collections.abc import Iterable

import pytest

BEYOND_SPEC = "Решения там, где спецификация молчит"   # раздел README, а не docs/spec.md


def section(title: str) -> pytest.MarkDecorator:
    return pytest.mark.spec_section(title)


def item(title: str, *, implemented_by: Iterable[object]) -> pytest.MarkDecorator:
    return pytest.mark.spec_item(title, implemented_by=tuple(implemented_by))


def where(obj: object) -> str:
    """dispute.decision.matching.find → dispute/decision/matching.py · find"""
    if inspect.ismodule(obj):
        return _path(obj.__name__)
    return f"{_path(obj.__module__)} · {obj.__qualname__}"


def _path(module: str) -> str:
    return module.replace(".", "/") + ".py"
