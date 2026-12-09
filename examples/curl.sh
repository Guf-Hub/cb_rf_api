#!/usr/bin/env bash
# Вызовы cb_rf_api из командной строки.
#   CB_RF_API_URL=https://api.example.com/cb_rf/api/v1 CB_RF_API_KEY=... ./examples/curl.sh
set -euo pipefail

URL="${CB_RF_API_URL:-http://127.0.0.1:8000/cb_rf/api/v1}"
KEY="${CB_RF_API_KEY:-}"

get() { curl -fsS -H "X-API-Key: $KEY" "$URL$1"; echo; }

# Курс доллара на сегодня
get "/currency/rates/daily?code=USD"

# Все курсы на дату
get "/currency/rates/daily?date=2026-12-01"

# Динамика доллара и евро за ноябрь
get "/currency/rates/dynamics?codes=USD&codes=EUR&date_from=2026-11-01&date_to=2026-11-30"

# Справочник валют
get "/currency/codes"

# Сколько евро в 100 долларах по курсу ЦБ
get "/currency/convert?amount=100&from=USD&to=EUR"

# Ключевая ставка за месяц (последний элемент — действующая)
get "/key-rate"

# Цена золота за грамм за неделю
get "/metals/dynamics?metal=gold&date_from=2026-12-01&date_to=2026-12-07"

# Банк по БИК
get "/banks?bic=044525225"
