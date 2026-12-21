# Устройство

Код читается сверху вниз: сначала `decision/processor.py`, затем модули этапов, затем домен.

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
    reasons.py           # справочник 24 кодов, Finding (код + параметры текста)
    parsing.py           # разбор значений: результат нужного типа или InvalidValue
    settings.py          # пороги по валютам, версия правил
  adapters/
    complaints_xlsx.py   # входной файл заявок
    transactions_xlsx.py # база транзакций: выгрузка xlsx, индексы в памяти
    report_xlsx.py       # файл результата
    config_yaml.py       # YAML → Settings
    xlsx_sheet.py        # общее чтение листа
```

- **Правила не зависят от формата файлов.** `decision/` и `domain/` ничего не знают про xlsx.
- **Доступ к базе транзакций — два запроса** `TransactionRepository`: `lookup(TxnRef)` и `find_by_card_merchant(card, merchant)`. Чтобы подключить реальную БД, достаточно написать адаптер с этими запросами, правила не меняются.
- **В контрактах нет `None`.** После этапа 1 все обязательные поля заявки заполнены значениями нужного типа. Необязательные ссылки на транзакцию — кортеж `TxnRef`. «Нет сопоставления» и «нет связи» — отдельные типы `Unmatched` и `Unrelated`.
