# CB RF API

[![CI](https://github.com/Guf-Hub/cb_rf_api/actions/workflows/ci.yml/badge.svg)](https://github.com/Guf-Hub/cb_rf_api/actions/workflows/ci.yml)

JSON API for Bank of Russia open data: exchange rates, currency converter, key rate, precious metals, money market and the BIC directory.

REST API поверх открытых данных Банка России. ЦБ отдаёт XML в кодировке windows-1251, пишет курсы через запятую, называет валюты внутренними кодами вроде `R01235`, а ключевую ставку отдаёт только через SOAP. Сервис превращает это в JSON: курс `80.9734` вместо `80,9734`, валюта `USD`, дата `2026-12-09`.

Стек: Python 3.13, FastAPI, httpx, Pydantic v2, uv, Docker, nginx. Базы данных нет. В памяти сервис держит только справочник валют и обновляет его раз в сутки; если ЦБ в этот момент недоступен, остаётся старый справочник.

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

Без `date_from` и `date_to` ручки берут последние 30 дней. К ЦБ сервис обращается до трёх раз (паузы 0,5 и 1 секунда), потом отвечает 502, чтобы клиент не принял сбой за пустые данные. Динамика по нескольким валютам ходит в ЦБ не больше чем в 4 потока.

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

Нужен сервер с Ubuntu 22.04 или 24.04. Для HTTPS ещё домен, направленный на его IP.

```bash
git clone https://github.com/Guf-Hub/cb_rf_api.git
cd cb_rf_api
sudo ./deploy/install.sh api.example.com you@example.com
```

Скрипт ставит Docker, создаёт `.env` со случайным ключом доступа и запускает API. С доменом он ещё ставит nginx и certbot, получает сертификат Let's Encrypt и включает ufw. В конце скрипт печатает адрес документации и команду проверки; сам ключ он не печатает, ключ лежит в `.env`. Повторный запуск после `git pull` обновляет сервис и не трогает ваш `.env`.

Без домена `sudo ./deploy/install.sh` поднимет только API на `127.0.0.1:8000`.

Скрипт рассчитан на отдельный сервер. Включённый ufw закроет все входящие порты, кроме SSH (порт берётся из настроек sshd), 80 и 443. Если на сервере есть база или другие сервисы, которые должны быть доступны снаружи, откройте их порты до запуска. Остальные сайты nginx скрипт не трогает.

## Безопасность

- Если в `.env` задан `API_KEYS`, ручки с данными требуют заголовок `X-API-Key`. Ключи сравниваются за постоянное время. Скрипт установки создаёт ключ сам. С пустым `API_KEYS` API открыт всем, так удобнее при локальной разработке.
- nginx ([`deploy/nginx.conf`](deploy/nginx.conf)) работает только по HTTPS (TLS 1.2 и 1.3) с HSTS и пропускает не больше 10 запросов в секунду с одного IP, сверх лимита отвечает 429. Разрешён только GET, на всё вне `/cb_rf/` nginx отвечает 404 и не показывает свою версию.
- Контейнер работает не от root, с файловой системой только для чтения и без capabilities. Порт открыт только на `127.0.0.1`. Uvicorn доверяет заголовку `X-Forwarded-For` от любого адреса, поэтому не публикуйте порт 8000 наружу в обход nginx: иначе клиент подделает свой IP в логах.
- Ответы ЦБ разбираются через `defusedxml`, XML-бомба получит 502.
- Сумма в `/currency/convert` ограничена 10¹², чтобы большие числа не превращались в `null`.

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
docs/         # страница на GitHub Pages
examples/     # клиенты на разных языках
tests/
```

## Лицензия

[MIT](LICENSE)
