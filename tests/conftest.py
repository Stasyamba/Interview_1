"""Отчёт `pytest --spec-report`: тесты в порядке спецификации.

    Этап 3: сопоставление с транзакцией
      3.2. По acquirer_reference
        код: dispute/decision/matching.py · find
             dispute/ports.py · TransactionRepository.lookup
        ✓ одна согласованная транзакция по ARN — сопоставлено по ARN
        ✗ ...
"""
from __future__ import annotations

from collections import defaultdict

from tests import spec_marks
from tests.spec_tables import SPEC

_outcomes: dict[str, str] = {}
_items: list = []


def pytest_addoption(parser):
    parser.addoption("--spec-report", action="store_true",
                     help="напечатать тесты как спецификацию: раздел → пункт → код → сценарии")


def pytest_configure(config):
    config.addinivalue_line("markers", "spec_section(title): раздел docs/spec.md")
    config.addinivalue_line("markers", "spec_item(title, implemented_by): пункт раздела и код, который его реализует")


def pytest_collection_modifyitems(session, config, items):
    _items[:] = items


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        _outcomes.setdefault(report.nodeid, report.outcome)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    if not config.getoption("--spec-report"):
        return
    tree: dict[str, dict[str, tuple[set, list]]] = defaultdict(dict)
    for test in _items:
        section, item = test.get_closest_marker("spec_section"), test.get_closest_marker("spec_item")
        if not section or not item:
            continue
        code, scenarios = tree[section.args[0]].setdefault(item.args[0], (set(), []))
        code.update(spec_marks.where(obj) for obj in item.kwargs["implemented_by"])
        scenarios.append((_scenario_title(test), _outcomes.get(test.nodeid, "not run")))

    write = terminalreporter.write_line
    terminalreporter.section("спецификация")
    for section in sorted(tree, key=_spec_order):
        write("")
        write(section, bold=True)
        for item, (code, scenarios) in tree[section].items():
            write(f"  {item}")
            for i, place in enumerate(sorted(code)):
                write(f"    {'код: ' if i == 0 else '     '}{place}")
            for title, outcome in scenarios:
                mark = {"passed": "✓", "failed": "✗", "skipped": "–"}.get(outcome, "?")
                write(f"    {mark} {title}", red=outcome == "failed")


def _scenario_title(test) -> str:
    doc = (getattr(test, "function", None).__doc__ or "").strip().splitlines()
    title = doc[0] if doc else test.name
    callspec = getattr(test, "callspec", None)
    return f"{title} [{callspec.id}]" if callspec else title


def _spec_order(section: str) -> int:
    headings = [line[3:] for line in SPEC.read_text(encoding="utf-8").splitlines() if line.startswith("## ")]
    return next((i for i, h in enumerate(headings) if section in h), len(headings))
