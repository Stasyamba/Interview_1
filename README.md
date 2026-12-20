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
.venv/bin/python -m pytest -q
```

- `tests/test_control.py` — контрольный пример из спеки на `Fraud_Complaints.xlsx` / `PSP_Transactions.xlsx`
  (7 AUTO / 93 MANUAL, 25 / 58, 20 строк таблицы: вердикт, коды, связанные транзакции).
- `tests/test_decision.py` — правила по этапам, без файлов.
- `tests/test_adapters.py` — ошибки уровня файла, CLI, конфиг.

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
