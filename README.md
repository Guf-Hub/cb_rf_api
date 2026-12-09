# CB RF API

[![CI](https://github.com/Guf-Hub/cb_rf_api/actions/workflows/ci.yml/badge.svg)](https://github.com/Guf-Hub/cb_rf_api/actions/workflows/ci.yml)

REST API поверх открытых данных Банка России. ЦБ отдаёт XML в кодировке windows-1251, курсы с запятой вместо точки, валюты по внутренним кодам вроде `R01235`, а ключевую ставку только через SOAP. Этот сервис отдаёт то же самое в обычном JSON: числа — числами, валюты — по ISO-коду (`USD`), даты — в формате `YYYY-MM-DD`.

**Стек:** Python 3.13, FastAPI, httpx, Pydantic v2, uv, Docker, nginx. Базы данных нет: сервис ничего не хранит, кроме справочника валют в памяти на сутки.

## Что умеет

| Ручка | Что отдаёт | Источник в ЦБ |
|---|---|---|
| `GET /currency/rates/daily` | Курсы всех или выбранных валют на дату | `XML_daily.asp` |
| `GET /currency/rates/dynamics` | Курсы до 15 валют по дням за период | `XML_dynamic.asp` |
| `GET /currency/convert` | Пересчёт суммы между валютами, включая рубль | `XML_daily.asp` |
| `GET /currency/codes` | Справочник валют с ISO-кодами | `XML_valFull.asp` |
| `GET /key-rate` | Ключевая ставка по дням | SOAP `KeyRateXML` |
| `GET /metals/dynamics` | Учётные цены на золото, серебро, платину и палладий, ₽ за грамм | `xml_metall.asp` |
| `GET /money-market/deposit-rates` | Ставки по депозитным операциям ЦБ по срокам | `xml_depo.asp` |
| `GET /money-market/balances` | Остатки банков на корсчетах в ЦБ | `XML_ostat.asp` |
| `GET /banks` | Название и ИНН банка по БИК или части названия | `XML_bic.asp` |
| `GET /info` | Версия сервиса, без ключа | — |

Все пути начинаются с `/cb_rf/api/v1`. Интерактивная документация: `/cb_rf/docs`, схема OpenAPI: `/cb_rf/openapi.json`.

Если период не указан, ручки с `date_from` и `date_to` берут последние 30 дней. Если ЦБ не ответил после трёх попыток, сервис возвращает 502, а не пустой список.

### Примеры запросов

```bash
# Курс доллара и евро на сегодня
curl -H "X-API-Key: $KEY" "https://api.example.com/cb_rf/api/v1/currency/rates/daily?code=USD&code=EUR"

# Сколько евро в 100 долларах
curl -H "X-API-Key: $KEY" "https://api.example.com/cb_rf/api/v1/currency/convert?amount=100&from=USD&to=EUR"
```

```json
{"date": "2026-12-09", "amount": 100.0, "from_code": "USD", "to_code": "EUR", "rate": 0.920386, "result": 92.0386}
```

Готовые клиенты лежат в [`examples/`](examples), их можно копировать в свой проект:

| Файл | Для чего |
|---|---|
| [`curl.sh`](examples/curl.sh) | Все ручки из командной строки |
| [`python_client.py`](examples/python_client.py) | Python без зависимостей, только стандартная библиотека |
| [`javascript.mjs`](examples/javascript.mjs) | Node.js 18+ и браузер |
| [`apps_script.gs`](examples/apps_script.gs) | Google Таблицы: формула `=CBR_RATE("USD")` и выгрузка динамики на лист |
| [`cbr_direct.py`](examples/cbr_direct.py) | Данные ЦБ без запуска сервера: `app/cbr.py` работает и как библиотека |

## Установка на сервер

Нужен сервер с Ubuntu 22.04 или 24.04 и домен, направленный на его IP.

```bash
git clone https://github.com/Guf-Hub/cb_rf_api.git
cd cb_rf_api
sudo ./deploy/install.sh api.example.com you@example.com
```

Скрипт ставит Docker, nginx и certbot, создаёт `.env` со случайным ключом доступа, запускает API, получает сертификат Let's Encrypt, настраивает nginx и открывает в файрволе только SSH, 80 и 443. В конце он печатает ключ и команду для проверки. Повторный запуск обновляет сервис после `git pull`.

Без домена `sudo ./deploy/install.sh` поднимет только API на `127.0.0.1:8000`.

## Безопасность

- **Ключ доступа.** Если в `.env` задан `API_KEYS`, ручки с данными требуют заголовок `X-API-Key`. Ключи сравниваются за постоянное время. Скрипт установки создаёт ключ сам. Пустой `API_KEYS` открывает API всем, это удобно для локальной разработки.
- **nginx** ([`deploy/nginx.conf`](deploy/nginx.conf)): только HTTPS (TLS 1.2 и 1.3) и HSTS, не больше 10 запросов в секунду с одного IP (сверх лимита 429). Разрешены только GET, всё вне `/cb_rf/` получает 404, версия nginx скрыта.
- **Контейнер:** работает не от root, файловая система только для чтения, все capabilities сброшены, порт открыт только на `127.0.0.1`. Uvicorn доверяет заголовку `X-Forwarded-For` от любого адреса, поэтому не публикуйте порт 8000 наружу в обход nginx, иначе в логах можно подделать IP.
- **Входящий XML** разбирается через `defusedxml`, поэтому XML-бомбы не проходят.

## Настройки (`.env`)

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `API_KEYS` | Ключи доступа через запятую | пусто, API открыт |
| `CORS_ORIGINS` | Сайты, которым можно обращаться из браузера, через запятую | пусто |
| `CBR_TIMEOUT` | Таймаут запроса к ЦБ, секунд | `10` |

## Разработка

```bash
uv sync      # зависимости
make dev     # http://127.0.0.1:8000/cb_rf/docs с автоперезагрузкой
make test    # тесты, ЦБ подменён, сеть не нужна
make lint    # ruff
```

В тестах ЦБ подменён через `httpx.MockTransport` ответами в его настоящем формате: windows-1251, запятые в числах, SOAP для ключевой ставки. Тесты проверяют и ошибки: ЦБ недоступен, XML-бомба, неверный ключ, неверные даты. CI на каждый PR гоняет линтер и тесты, собирает Docker-образ и проверяет, что он запускается.

```
app/
  main.py     # фабрика приложения, CORS, заголовки, обработка ошибок
  cbr.py      # клиент ЦБ: запросы, повторы, разбор XML
  routes.py   # курсы валют, конвертер, металлы
  market.py   # ключевая ставка, денежный рынок, банки
  auth.py     # проверка X-API-Key
  schemas.py  # модели ответов
  config.py   # настройки из .env
deploy/       # nginx и скрипт установки
examples/     # клиенты на разных языках
tests/
```

## Лицензия

[MIT](LICENSE)
