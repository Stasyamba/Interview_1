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
.venv/bin/python -m pytest          # всё
.venv/bin/python -m pytest -v tests/spec        # соответствие спеке, кейсы названы её формулировками
.venv/bin/python -m pytest -v tests/decision/test_assessment.py   # один модуль
```

Два слоя, у каждого теста видно, что он проверяет:

**`tests/spec/` — требования, прочитанные прямо из `docs/spec.md`.** Поменяли спеку — тест упадёт, пока код не догонит.

| Тест | Раздел спеки |
|---|---|
| `test_control_example.py` | «Контрольный пример»: итоги и каждая строка таблицы |
| `test_spec_conformance.py` | таблицы колонок входных файлов, «Справочник причин» (коды, влияние, тексты), таблицы этапов 2, 3.3, 5, колонки листа `Verdicts`, `link_role`, `match_method`, «Параметры» |

**`tests/<модуль>/` — по файлу на модуль кода; в шапке файла и класса — пункт спеки.**

| Тест | Модуль | Раздел спеки |
|---|---|---|
| `decision/test_processor.py` | `decision/processor.py` | «Общие правила обработки»: порядок, ранний выход, «более ранняя заявка» |
| `decision/test_validation.py` | `decision/validation.py` | «Этап 1. Валидация строки» |
| `decision/test_dedup.py` | `decision/dedup.py` | «Этап 2. Дедупликация» |
| `decision/test_matching.py` | `decision/matching.py` | «Этап 3»: классы 3.1 / 3.2 / 3.3 + «Сравнение значений» |
| `decision/test_repeat.py` | `decision/repeat.py` | «Этап 4. Повтор» |
| `decision/test_assessment.py` | `decision/assessment.py` | «Этап 5»: таблица проверок построчно, вердикт, основной поток |
| `domain/test_parsing.py` | `domain/parsing.py` | «Сравнение значений», форматы колонок |
| `adapters/test_complaints_xlsx.py` | `adapters/complaints_xlsx.py` | «Входные данные: файл заявок», «Ошибки уровня файла» |
| `adapters/test_transactions_xlsx.py` | `adapters/transactions_xlsx.py` | «Входные данные: файл транзакций», контракт `TransactionRepository` |
| `adapters/test_report_xlsx.py` | `adapters/report_xlsx.py` | «Выходные данные: файл результата» |
| `adapters/test_config_yaml.py` | `adapters/config_yaml.py` | «Параметры и допущения» |
| `adapters/test_cli.py` | `cli.py` | «Ошибки уровня файла»: список ошибок, код выхода 2 |

### Как устроен тест

Каждый тест — сценарий «Дано / Когда / Тогда»; имена — по-английски, описания — по-русски словами спеки:

```python
def test_several_transactions_with_arn_give_ambiguous_match(self):
    # Дано: у T1 и T2 одинаковый ARN1, в заявке нет ID
    db = transactions(a_transaction("T1", acquirer_reference="ARN1"),
                      a_transaction("T2", acquirer_reference="ARN1"))
    complaint = a_valid_complaint(transaction_id=None, acquirer_reference="ARN1")

    # Когда: ищем транзакцию
    decision = find(complaint, db)

    # Тогда: AMBIGUOUS_MATCH, обе — кандидаты
    assert decision.codes == ["AMBIGUOUS_MATCH"]
    assert links_of(decision) == [("CANDIDATE", "T1"), ("CANDIDATE", "T2")]
```

- Шапка файла — модуль и раздел спеки; docstring класса или теста — цитата правила, если она есть.
- Табличные правила (проверки этапа 5) — список сценариев `Check(rule, complaint, transaction, codes)`,
  в отчёте pytest кейс назван формулировкой правила.
- Словарь шагов — `tests/builders.py`: «Дано» — `a_complaint`, `a_valid_complaint`, `a_transaction`,
  `transactions`, `a_match`, `earlier_complaints`, `settings_with_thresholds`; «Когда» — функция модуля или
  `process_complaints`; «Тогда» — `decision.codes`, `decision.verdict`, `links_of`, `param_of`.
  Заявка и транзакция по умолчанию согласованы (C1 → T1, 100 EUR) — тест задаёт только проверяемые поля.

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
