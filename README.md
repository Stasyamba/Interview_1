# MVP обработки заявок на диспут

CLI, который сопоставляет файл заявок на диспут с выгрузкой транзакций PSP и выдаёт
`dispute_verdicts_<YYYYMMDD_HHMMSS>.xlsx` (листы `Verdicts`, `Linked_Transactions`, `Run_Info`)
с вердиктом `AUTO` / `MANUAL` и кодами причин по каждой строке.

Требования: [docs/spec.md](docs/spec.md).

## Запуск

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m dispute \
  --complaints Fraud_Complaints.xlsx \
  --transactions PSP_Transactions.xlsx \
  --out-dir out/ \
  [--config config.example.yaml]
```

Ошибки уровня файла (не xlsx, нет колонки, нет строк, дубли `transaction_id`) печатаются в stderr,
код выхода `2`, результат не создаётся.

## Тесты

```bash
.venv/bin/python -m pytest                    # всё
.venv/bin/python -m pytest --spec-report      # тесты как спецификация: раздел → пункт → код → сценарии
.venv/bin/python -m pytest tests/specification/test_05_stage_3_matching.py   # один раздел
```

Тесты читаются как спецификация. `tests/specification/` повторяет `docs/spec.md` раздел за разделом:

| Файл | Раздел спеки |
|---|---|
| `test_01_complaints_file.py` | Входные данные: файл заявок |
| `test_02_transactions_file.py` | Входные данные: файл транзакций |
| `test_03_general_rules.py` | Общие правила обработки: пять этапов, порядок, сравнение значений, ошибки уровня файла |
| `test_04_stages_1_2.py` | Этапы 1–2: валидация и дедупликация |
| `test_05_stage_3_matching.py` | Этап 3: сопоставление (3.1 / 3.2 / 3.3) |
| `test_06_stages_4_5.py` | Этапы 4–5: повтор, оценка (таблица проверок построчно), вердикт, основной поток |
| `test_07_reason_catalog.py` | Справочник причин |
| `test_08_output_file.py` | Выходные данные: файл результата |
| `test_09_control_example.py` | Контрольный пример: итоги и каждая строка таблицы |
| `test_10_parameters.py` | Параметры и допущения |
| `test_11_beyond_spec.py` | Решения там, где спецификация молчит (Excel, запросы к базе, неизменяемость, CLI) |

Внутри файла класс — пункт раздела. Над классом указан код, который этот пункт реализует:

```python
pytestmark = spec.section("Этап 3: сопоставление с транзакцией")

@spec.item("3.2. По acquirer_reference", implemented_by=[matching.find, TransactionRepository.lookup])
class TestByArn:
    """«Если transaction_id пуст или не найден, а ARN заполнен и найден.»"""     # цитата спеки

    def test_arn_of_several_transactions(self):
        """ARN найден у нескольких → AMBIGUOUS_MATCH, MANUAL, все как CANDIDATE"""  # правило одной строкой
        # Дано: у T1 и T2 одинаковый ARN1, в заявке нет ID
        db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                          a_transaction("T2", acquirer_reference="ARN1"))

        # Когда: ищем транзакцию
        decision = matching.find(a_valid_complaint(transaction_id=None, acquirer_reference="ARN1"), db)

        # Тогда: AMBIGUOUS_MATCH, обе — кандидаты
        assert (decision.codes, decision.verdict) == (["AMBIGUOUS_MATCH"], "MANUAL")
        assert links_of(decision) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]
```

- `implemented_by` принимает сами функции, классы и модули, а не строки. Если код переименуют, тест перестанет импортироваться, и ссылка не устареет незаметно.
- `pytest --spec-report` печатает спецификацию в порядке `docs/spec.md`: раздел, пункт, файлы и функции, которые его реализуют, и сценарии с результатом ✓ или ✗.
- Таблицы спеки (колонки, справочник причин, контрольный пример, параметры) тесты читают прямо из `docs/spec.md` через `tests/spec_tables.py`. Если поменять спеку, тест упадёт, пока код не догонит.
- Шаги сценариев собраны в `tests/builders.py`:
  - «Дано»: `a_complaint`, `a_valid_complaint`, `a_transaction`, `transactions`, `a_match`, `earlier_complaints`, `settings_with_thresholds`;
  - «Когда»: функция модуля или `process_complaints`;
  - «Тогда»: `decision.codes`, `decision.verdict`, `links_of`, `param_of`.

  Заявка и транзакция по умолчанию согласованы (C1 → T1, 100 EUR), поэтому тест задаёт только поля, которые проверяет.
- Разметку и отчёт делают `tests/spec_marks.py` и `tests/conftest.py`.

## Устройство

Читать сверху вниз: `decision/processor.py` → модули этапов → домен.

```
dispute/
  cli.py                 # аргументы, сборка адаптеров, коды выхода
  app.py                 # сценарий: источник заявок + база транзакций → processor → результат
  ports.py               # контракты: ComplaintSource, TransactionRepository, ResultSink, InputFileError
  decision/              # модуль принятия решений: этап = чистая функция → Decision | вход следующего этапа
    processor.py         # общая логика: порядок обработки, 5 этапов, ранний выход
    validation.py        # этап 1: RawRow → Decision | ValidComplaint
    dedup.py             # этап 2: ValidComplaint → Decision | ValidComplaint
    matching.py          # этап 3: ValidComplaint → Decision | Match   (ID → ARN → атрибуты)
    repeat.py            # этап 4: Match → Decision | Match
    assessment.py        # этап 5: Match → Decision
    earlier.py           # что этапы 2 и 4 видят о более ранних заявках (только чтение)
  domain/                # без I/O, все типы неизменяемые (frozen dataclass, tuple, MappingProxyType)
    complaint.py         # ValidComplaint | InvalidComplaint, разбор строки заявки
    transaction.py       # ValidTransaction | CorruptTransaction, разбор строки транзакции
    model.py             # Decision, Match | Unmatched, Related | Unrelated, Link
    rows.py              # RawRow, TxnRef (ссылка на транзакцию по ID или ARN)
    reasons.py           # справочник 22 кодов, Finding (код + параметры текста)
    parsing.py           # разбор значений: результат нужного типа или InvalidValue
    settings.py          # пороги по валютам, версия правил
  adapters/
    complaints_xlsx.py   # входной файл заявок
    transactions_xlsx.py # база транзакций: выгрузка xlsx, индексы в памяти
    report_xlsx.py       # файл результата
    config_yaml.py       # YAML → Settings
    xlsx_sheet.py        # общее чтение листа
```

- Правила (`decision/`, `domain/`) не знают про xlsx. База транзакций доступна только через
  `TransactionRepository.lookup(TxnRef)` и `find_by_card_merchant(card, merchant)` — адаптер к реальной БД
  реализует эти два запроса, правила не меняются.
- `None` в контрактах нет: после этапа 1 все обязательные поля заявки заполнены по типу; необязательные
  ссылки на транзакцию — кортеж `TxnRef`; «нет сопоставления / нет связи» — `Unmatched` / `Unrelated`.

Требуется Python ≥ 3.13.

## Решения там, где спецификация молчит

- Суммы с > 2 знаками не отклоняются, а округляются half-up (как в разделе «Сравнение значений»).
- Ячейки-даты Excel принимаются наравне со строками `YYYY-MM-DD[ HH:MM:SS]`.
- Заявка с неразбираемым `received_time_utc` сортируется в конец очереди обработки.
- Дедупликация сравнивает с самой ранней строкой с тем же `complaint_id`, даже если та не прошла валидацию;
  «все поля» = все 11 колонок заявки после нормализации (включая `notes`).
- Дубль получает `match_method = NONE` и связанные транзакции первой строки (с их ролями).
- Повтор (`REPEAT_FOR_TRANSACTION`) сохраняет свой `match_method` и поля транзакции — сопоставление однозначно.
- Порядок связанных транзакций: по этапу привязки (ID → ARN → …), внутри одной роли — по `transaction_id`.
- Транзакция с ошибкой формата (`CorruptTransaction`) остаётся в поиске по ID, ARN и как кандидат,
  но не может быть точным совпадением по атрибутам. Сопоставленная с ней заявка получает только
  `TXN_DATA_INCONSISTENT` со списком полей — остальные проверки этапа 5 на неё не выполняются.
- Заголовки колонок сравниваются без учёта регистра и пробелов по краям; необязательные колонки могут отсутствовать.
