# CRM + ERP client merger

FastAPI-сервис загружает все страницы CRM и ERP API, нормализует контакты и объединяет клиентов без служебных контактов-дублей.

## Требования

- Python 3.11+
- Токен доступа к API в `API_TOKEN`

## Локальный запуск

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Укажите реальный токен в `.env`, затем запустите:

```powershell
uvicorn app.main:app --reload
```

Сервис будет доступен по адресу `http://127.0.0.1:8000`. Проверьте `/health`, результат объединения: `/result`, интерактивную документацию: `/docs`.

`/result` обращается к источникам при каждом запросе и не хранит данные между вызовами. Для каждого источника запрашиваются страницы начиная с 1 и до `total_pages` включительно. Ожидается объект JSON со списком записей в `data` (также поддерживаются `results`, `items`, `clients`, а также обертки `data.items`/`data.results`) и полем `total_pages` на верхнем уровне, в `meta` или внутри объекта `data`. Ошибки сети, HTTP, JSON и пагинации возвращаются как HTTP 502; токен никогда не включается в ответ.

Для телефонов поддерживаются поля `phone`, `phones`, `telephone`, `phone_number`, `phone_numbers` и объекты в `contacts` с типом `phone`/`telephone`/`mobile`; email читается из `email`, `emails`, `e_mail` и из `contacts` с типом `email`. CRM суммы берутся из `amount`, ERP суммы — из `balance`. Дата выбирается из `updated_at` или `changed`.

Телефоны приводятся к `+7XXXXXXXXXX` (российский 10-значный номер, 11 цифр с началом 7 или 8), email очищается и проверяется на базовый формат. Служебным считается одинаковый нормализованный контакт, встречающийся в трех или более разных исходных записях. Такие контакты не участвуют в объединении и исключаются из результата. Spam-записи CRM и записи без валидного телефона и email включаются в `records_dropped`.

## Тесты

```powershell
python -m pytest
```

Тесты проверяют обработку логики на синтетических входных структурах; сервис не использует и не подменяет ими ответы внешнего API.

## Деплой на Render

1. Создайте Web Service из репозитория в Render.
2. Для Python установите Build Command: `pip install -r requirements.txt`.
3. Установите Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
4. В Environment добавьте `API_TOKEN` с реальным токеном. При необходимости задайте `API_TIMEOUT_SECONDS`.
5. В настройках Health Check Path укажите `/health`.
6. Выполните deploy и проверьте `/health` и `/result`.

Не добавляйте `.env` с секретом в репозиторий. Render предоставляет `$PORT` для процесса приложения.
