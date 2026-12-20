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

`tests/test_control.py` прогоняет контрольный пример из спецификации на `Fraud_Complaints.xlsx` /
`PSP_Transactions.xlsx` (7 AUTO / 93 MANUAL, 25 REFUND_RECOMMENDED / 58 EVIDENCE_REQUIRED, 20 строк
таблицы — вердикт, коды и связанные транзакции) плюс несколько точечных кейсов.

## Устройство

- `dispute/engine.py` — нормализация, модели и движок правил (этапы 1–5), без зависимости от xlsx.
- `dispute/cli.py` — чтение xlsx, ошибки уровня файла, YAML-конфиг, запись результата, CLI.

## Решения там, где спецификация молчит

- Суммы с > 2 знаками не отклоняются, а округляются half-up (как в разделе «Сравнение значений»).
- Ячейки-даты Excel принимаются наравне со строками `YYYY-MM-DD[ HH:MM:SS]`.
- Заявка с неразбираемым `received_time_utc` сортируется в конец очереди обработки.
- Дедупликация сравнивает с самой ранней строкой с тем же `complaint_id`, даже если та не прошла валидацию;
  «все поля» = все 11 колонок заявки после нормализации (включая `notes`).
- Дубль получает `match_method = NONE` и связанные транзакции первой строки (с их ролями).
- Повтор (`REPEAT_FOR_TRANSACTION`) сохраняет свой `match_method` и поля транзакции — сопоставление однозначно.
- Порядок связанных транзакций: по этапу привязки (ID → ARN → …), внутри одной роли — по `transaction_id`.
- Если в файле транзакций строка с неверным форматом, суммы, которые не удалось разобрать, пропускают
  проверки сумм, но дают `TXN_DATA_INCONSISTENT`.
- Заголовки колонок сравниваются без учёта регистра и пробелов по краям; необязательные колонки могут отсутствовать.
