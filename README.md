# CB RF API

REST API для курсов валют Центрального банка РФ. Сервис ходит в официальный XML API ЦБ (`cbr.ru/scripts/…`), разбирает ответы и отдаёт удобный JSON: справочник валют, курсы на дату и динамику курсов за период.

**Стек:** Python 3.12, FastAPI, SQLAlchemy 2 (async), aiohttp, Pydantic v2, PyJWT, SQLite / PostgreSQL, Poetry, Docker.

## Возможности

- Справочник валют ЦБ с ISO-кодами, названиями на русском и английском и номиналом.
- Курсы всех валют или одной (по ISO-коду) на заданную дату, начиная с 1992-07-01.
- Динамика курсов за период, до 15 валют за один запрос, запросы к ЦБ идут параллельно.
- Доступ по токену (JWT в заголовке `Authorization`), токены хранятся в БД.
- Загрузка XLSX, CSV или JSON с разбором через pandas и выдача файла.
- Swagger UI и ReDoc, ответы через ORJSON, заголовки безопасности, CORS.

## Эндпоинты

Префикс: `/cb_rf/api/v1`.

| Метод | Путь | Что делает | Токен |
|---|---|---|---|
| GET | `/info` | Версия сервиса и Python | нет |
| POST | `/token/create-refresh` | Выпустить или обновить токен для email | нет |
| GET | `/token/get?email=…` | Получить выпущенный токен | нет |
| GET | `/currency/code-reference` | Справочник валют и ISO-кодов | да |
| GET | `/currency/exchange-rates/daily?date=2024-01-01&currency_iso_code=USD` | Курсы на дату | да |
| POST | `/currency/exchange-rates/dynamics?date_from=…&date_to=…` | Динамика по кодам валют ЦБ, тело `{"cb_codes": ["R01235"]}` | да |
| GET | `/file/download` | Скачать XLSX-файл | нет |
| POST | `/file/upload-file` | Загрузить XLSX, CSV или JSON и получить строки в JSON | нет |

Документация: `/cb_rf/docs` (Swagger UI), `/cb_rf/redoc`, схема `/cb_rf/openapi.json`.

### Пример

```bash
# 1. Получить токен
curl -X POST http://localhost:8000/cb_rf/api/v1/token/create-refresh \
  -H "Content-Type: application/json" -d '{"email": "service@example.com"}'

# 2. Курс доллара на дату
curl "http://localhost:8000/cb_rf/api/v1/currency/exchange-rates/daily?date=2024-01-01&currency_iso_code=USD" \
  -H "Authorization: <access_token>"
```

## Запуск

### Локально

```bash
poetry install
echo "JWT_SECRET=change-me" > .env
poetry run python main.py
```

Сервис поднимется на `http://localhost:8000`. По умолчанию используется SQLite (`database/db.db`).

### Docker

```bash
make build   # docker compose build --no-cache
make up      # docker compose up -d
make logs name=app
```

Внутри контейнера приложение слушает порт 80, настройки берутся из `.env`.

## Настройки (`.env`)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `JWT_SECRET` | Секрет для подписи токенов | — |
| `JWT_ALG` | Алгоритм JWT | `HS256` |
| `JWT_EXP` | Срок жизни токена, дней | `365` |
| `POSTGRES_SYSTEM`, `POSTGRES_DRIVER` | Для PostgreSQL: `postgresql`, `asyncpg` | — |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Подключение к PostgreSQL | — |
| `HOST`, `PORT`, `WORKERS`, `LOG_LEVEL` | Параметры Uvicorn | `localhost`, `8000`, `1`, `info` |

Выбор БД задаёт флаг `use_sqlite` в `core/config.py`: `True` — SQLite, `False` — PostgreSQL.

## Структура

```
api_v1/
  app/       # /info
  auth/      # выпуск и проверка токенов
  service/   # запросы к ЦБ РФ и разбор XML
  file/      # загрузка и выдача файлов
  db/        # модели SQLAlchemy, сессии, репозитории
core/        # настройки, создание приложения FastAPI
main.py      # точка входа, middleware, CORS
```

Заметки по настройке сервера (Nginx, PostgreSQL, Superset) лежат в [docs/server-setup.md](docs/server-setup.md).

## Лицензия

[MIT](LICENSE)
