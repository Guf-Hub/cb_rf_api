"""Клиент cb_rf_api только на стандартной библиотеке: скопируйте файл в свой проект.

export CB_RF_API_URL=https://api.example.com/cb_rf/api/v1
export CB_RF_API_KEY=...
python examples/python_client.py
"""

import json
import os
import urllib.parse
import urllib.request

URL = os.getenv("CB_RF_API_URL", "http://127.0.0.1:8000/cb_rf/api/v1")
KEY = os.getenv("CB_RF_API_KEY", "")

if not URL.startswith(("http://", "https://")):
    raise SystemExit("CB_RF_API_URL должен начинаться с http:// или https://")


def get(path: str, **params) -> dict:
    query = urllib.parse.urlencode(params, doseq=True)
    # Схема проверена выше, поэтому file:// и прочие сюда не попадут.
    request = urllib.request.Request(f"{URL}{path}?{query}", headers={"X-API-Key": KEY})  # noqa: S310
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


def rate(code: str, on: str | None = None) -> float:
    """Курс одной единицы валюты в рублях на дату (YYYY-MM-DD) или на сегодня."""
    params = {"code": code} | ({"date": on} if on else {})
    return get("/currency/rates/daily", **params)["items"][0]["unit_rate"]


def dynamics(codes: list[str], date_from: str, date_to: str) -> list[dict]:
    return get("/currency/rates/dynamics", codes=codes, date_from=date_from, date_to=date_to)[
        "items"
    ]


if __name__ == "__main__":
    print("USD сегодня:", rate("USD"))
    print("EUR на 2026-12-01:", rate("EUR", "2026-12-01"))
    for item in dynamics(["USD", "CNY"], "2026-11-01", "2026-11-07"):
        print(item["date"], item["iso_code"], item["unit_rate"])
