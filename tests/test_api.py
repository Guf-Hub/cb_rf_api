from datetime import date, timedelta

import pytest

from app import deps
from app.config import Settings
from app.main import API_PREFIX


@pytest.fixture
def frozen_today(monkeypatch):
    monkeypatch.setattr(deps, "today", lambda: date(2026, 12, 9))


def test_info(client):
    response = client.get("/info")
    assert response.status_code == 200
    assert response.json()["name"] == "cb_rf_api"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_codes_parsed_from_cp1251(client):
    body = client.get("/currency/codes").json()
    usd = next(c for c in body["items"] if c["iso_code"] == "USD")
    assert usd == {
        "cb_code": "R01235",
        "iso_num": 840,
        "iso_code": "USD",
        "name_ru": "Доллар США",
        "name_en": "US Dollar",
        "nominal": 1,
    }
    talon = next(c for c in body["items"] if c["cb_code"] == "R01436")
    assert talon["iso_code"] is None and talon["iso_num"] is None


def test_codes_are_cached(client, fake_cbr):
    client.get("/currency/codes")
    client.get("/currency/codes")
    assert len([r for r in fake_cbr.requests if r.url.path.endswith("XML_valFull.asp")]) == 1


def test_daily_values_are_numbers(client, fake_cbr):
    body = client.get("/currency/rates/daily", params={"date": "2026-12-01"}).json()
    assert body["total"] == 2
    cny = next(r for r in body["items"] if r["iso_code"] == "CNY")
    assert cny["value"] == 112.5 and cny["unit_rate"] == 11.25 and cny["nominal"] == 10
    assert cny["date"] == "2026-12-01"
    assert fake_cbr.requests[-1].url.params["date_req"] == "01/12/2026"


def test_daily_filter_by_code_case_insensitive(client):
    body = client.get("/currency/rates/daily", params={"code": "usd"}).json()
    assert [r["iso_code"] for r in body["items"]] == ["USD"]


def test_daily_unknown_code_is_404(client):
    assert client.get("/currency/rates/daily", params={"code": "XXX"}).status_code == 404


@pytest.mark.parametrize("bad", ["1992-06-30", "2026-12-11", "not-a-date"])
def test_daily_rejects_bad_dates(client, frozen_today, bad):
    assert client.get("/currency/rates/daily", params={"date": bad}).status_code == 422


def test_daily_allows_tomorrow(client, frozen_today):
    # ЦБ публикует курс на следующий день заранее.
    assert client.get("/currency/rates/daily", params={"date": "2026-12-10"}).status_code == 200


def test_dynamics_by_iso_and_cb_codes(client, fake_cbr):
    params = {"codes": ["usd", "R01239", "USD"], "date_from": "2026-11-01", "date_to": "2026-11-05"}
    body = client.get("/currency/rates/dynamics", params=params).json()

    asked = sorted(r.url.params["VAL_NM_RQ"] for r in fake_cbr.requests if "dynamic" in r.url.path)
    assert asked == ["R01235", "R01239"]  # дубль USD не запрашиваем дважды
    assert body["total"] == 4
    first = body["items"][0]
    assert first == {
        "date": "2026-11-03",
        "cb_code": "R01235",
        "iso_code": "USD",
        "name_ru": "Доллар США",
        "nominal": 1,
        "value": 80.9734,
        "unit_rate": 80.9734,
    }


def test_dynamics_picks_main_record_for_duplicate_iso(client, fake_cbr):
    client.get("/currency/rates/dynamics", params={"codes": "SAR"})
    asked = [r.url.params["VAL_NM_RQ"] for r in fake_cbr.requests if "dynamic" in r.url.path]
    assert asked == ["R01580"]


def test_dynamics_default_period_is_30_days(client, fake_cbr, frozen_today):
    client.get("/currency/rates/dynamics", params={"codes": "USD"})
    request = next(r for r in fake_cbr.requests if "dynamic" in r.url.path)
    assert request.url.params["date_req2"] == "09/12/2026"
    assert request.url.params["date_req1"] == (date(2026, 12, 9) - timedelta(days=30)).strftime(
        "%d/%m/%Y"
    )


def test_dynamics_unknown_code_is_404(client):
    response = client.get("/currency/rates/dynamics", params={"codes": ["USD", "ZZZ"]})
    assert response.status_code == 404
    assert "ZZZ" in response.json()["detail"]


def test_dynamics_validation(client):
    url = "/currency/rates/dynamics"
    assert client.get(url).status_code == 422  # codes обязателен
    assert client.get(url, params={"codes": ["USD"] * 16}).status_code == 422
    reversed_period = {"codes": "USD", "date_from": "2026-11-05", "date_to": "2026-11-01"}
    assert client.get(url, params=reversed_period).status_code == 422


def test_cbr_down_is_502_after_retries(client, fake_cbr):
    fake_cbr.down = True
    response = client.get("/currency/rates/daily")
    assert response.status_code == 502
    assert len(fake_cbr.requests) == 3


def test_open_access_when_no_keys(client):
    assert client.get("/currency/codes").status_code == 200


FIRST, SECOND = "first-key-0123456789", "second-key-0123456789"


def test_api_keys(make_client):
    with make_client(api_keys=f"{FIRST}, {SECOND}") as c:
        assert c.get("/currency/codes").status_code == 401
        assert c.get("/currency/codes", headers={"X-API-Key": "wrong"}).status_code == 401
        assert c.get("/currency/codes", headers={"X-API-Key": SECOND}).status_code == 200
        assert c.get("/info").status_code == 200  # /info доступен без ключа


def test_every_data_route_needs_key(make_client):
    with make_client(api_keys=FIRST) as c:
        paths = [
            path.removeprefix(API_PREFIX)
            for path in c.app.openapi()["paths"]
            if path != f"{API_PREFIX}/info"
        ]
        assert len(paths) == 9
        for path in paths:
            assert c.get(path).status_code == 401, path


def test_short_api_key_is_rejected():
    with pytest.raises(ValueError, match="16"):
        Settings(_env_file=None, api_keys="abc,def0123456789abcdef")


def test_cors_only_for_configured_origins(make_client):
    with make_client(cors_origins="https://app.example.com") as c:
        ok = c.get("/info", headers={"Origin": "https://app.example.com"})
        other = c.get("/info", headers={"Origin": "https://evil.example.com"})
    assert ok.headers.get("access-control-allow-origin") == "https://app.example.com"
    assert "access-control-allow-origin" not in other.headers


def test_xml_bomb_is_rejected(client, fake_cbr):
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><ValCurs Date="01.12.2026">&b;</ValCurs>'
    )
    fake_cbr.daily = bomb
    assert client.get("/currency/rates/daily").status_code == 502


def test_daily_several_codes(client):
    body = client.get("/currency/rates/daily", params={"code": ["usd", "CNY"]}).json()
    assert sorted(r["iso_code"] for r in body["items"]) == ["CNY", "USD"]


def test_daily_several_codes_reports_missing(client):
    response = client.get("/currency/rates/daily", params={"code": ["USD", "XXX", "YYY"]})
    assert response.status_code == 404
    assert response.json()["detail"] == "Нет курса на эту дату для: XXX, YYY"


def test_convert_between_currencies(client):
    body = client.get(
        "/currency/convert", params={"amount": 100, "from": "usd", "to": "CNY"}
    ).json()
    # 1 USD = 80.9734 ₽, 1 CNY = 11.25 ₽ (курс ЦБ за 10 юаней — 112.5)
    assert body["rate"] == round(80.9734 / 11.25, 6)
    assert body["result"] == round(100 * 80.9734 / 11.25, 4)
    assert body["date"] == "2026-12-01"
    assert body["from_code"] == "USD" and body["to_code"] == "CNY"


def test_convert_with_rubles(client):
    to_rub = client.get(
        "/currency/convert", params={"amount": 2, "from": "USD", "to": "RUB"}
    ).json()
    from_rub = client.get(
        "/currency/convert", params={"amount": 80.9734, "from": "RUB", "to": "USD"}
    ).json()
    assert to_rub["result"] == 161.9468
    assert from_rub["result"] == 1.0


def test_convert_errors(client):
    assert (
        client.get(
            "/currency/convert", params={"amount": 1, "from": "XXX", "to": "RUB"}
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/currency/convert", params={"amount": 0, "from": "USD", "to": "RUB"}
        ).status_code
        == 422
    )


def test_metals(client, fake_cbr):
    body = client.get(
        "/metals/dynamics", params={"date_from": "2026-12-01", "date_to": "2026-12-01"}
    ).json()
    assert body["total"] == 4
    assert body["items"][0] == {
        "date": "2026-12-01",
        "code": 1,
        "metal": "gold",
        "name_ru": "Золото",
        "price": 9624.99,
    }
    assert fake_cbr.requests[-1].url.params["date_req1"] == "01/12/2026"


def test_metals_filter_and_validation(client):
    body = client.get("/metals/dynamics", params={"metal": ["silver", "palladium"]}).json()
    assert [m["metal"] for m in body["items"]] == ["silver", "palladium"]
    assert client.get("/metals/dynamics", params={"metal": "copper"}).status_code == 422


def test_key_rate_sorted_by_date(client, fake_cbr):
    body = client.get(
        "/key-rate", params={"date_from": "2026-12-08", "date_to": "2026-12-09"}
    ).json()
    assert body["items"] == [
        {"date": "2026-12-08", "rate": 14.5},
        {"date": "2026-12-09", "rate": 14.0},
    ]
    soap = fake_cbr.requests[-1]
    assert soap.headers["SOAPAction"] == '"http://web.cbr.ru/KeyRateXML"'
    assert b"<fromDate>2026-12-08</fromDate>" in soap.content


def test_deposit_rates_empty_terms_are_null(client):
    item = client.get("/money-market/deposit-rates").json()["items"][0]
    assert item["overnight"] == 13.0 and item["week_1"] == 13.5
    assert item["tom_next"] is None and item["month_3"] is None


def test_balances(client):
    item = client.get("/money-market/balances").json()["items"][0]
    assert item == {"date": "2026-12-01", "in_russia": 5962500.0, "in_moscow": 5742000.0}


def test_banks(client, fake_cbr):
    body = client.get("/banks", params={"bic": "044525225"}).json()
    assert body["items"][0] == {
        "bic": "044525225",
        "name": "ПАО Сбербанк",
        "inn": "7707083893",
        "registered": "1991-06-20",
    }
    assert fake_cbr.requests[-1].url.params["bic"] == "044525225"
    assert client.get("/banks").status_code == 422
    assert client.get("/banks", params={"bic": "12345"}).status_code == 422


def test_bank_name_is_sent_in_cp1251(client, fake_cbr):
    client.get("/banks", params={"name": "Сбербанк"})
    assert fake_cbr.requests[-1].url.query == b"name=%D1%E1%E5%F0%E1%E0%ED%EA"


def test_unexpected_cbr_format_is_502_not_500(client, fake_cbr):
    fake_cbr.daily = b'<?xml version="1.0"?><ValCurs>Error in parameters</ValCurs>'
    assert client.get("/currency/rates/daily").status_code == 502


def test_empty_value_is_not_zero(client, fake_cbr):
    fake_cbr.daily = b"""<?xml version="1.0"?><ValCurs Date="01.12.2026"><Valute ID="R01235"><CharCode>USD</CharCode><Nominal>1</Nominal><Name>USD</Name><Value></Value><VunitRate></VunitRate></Valute></ValCurs>"""
    assert client.get("/currency/rates/daily").status_code == 502


def test_daily_accepts_cb_code(client):
    body = client.get("/currency/rates/daily", params={"code": "R01235"}).json()
    assert [r["iso_code"] for r in body["items"]] == ["USD"]


def test_bank_name_outside_cp1251_does_not_return_everything(client, fake_cbr):
    sent = len(fake_cbr.requests)
    body = client.get("/banks", params={"name": "😀😀"}).json()
    assert body == {"total": 0, "items": []}
    assert len(fake_cbr.requests) == sent  # в ЦБ не ходили


def test_codes_served_stale_when_cbr_down(client, fake_cbr, monkeypatch):
    client.get("/currency/codes")
    monkeypatch.setattr("app.cbr.CODES_TTL", -1)  # справочник протух
    fake_cbr.down = True
    response = client.get("/currency/codes")
    assert response.status_code == 200 and response.json()["total"] > 0


def test_convert_rejects_huge_amount(client):
    for amount in ("inf", "1e308"):
        response = client.get(
            "/currency/convert", params={"amount": amount, "from": "USD", "to": "RUB"}
        )
        assert response.status_code == 422


def test_default_period_not_before_min_date(client, fake_cbr):
    client.get("/metals/dynamics", params={"date_to": "1992-07-05"})
    assert fake_cbr.requests[-1].url.params["date_req1"] == "01/07/1992"


def test_bad_cbr_format_is_not_retried(client, fake_cbr):
    fake_cbr.daily = b"<html>not xml"
    assert client.get("/currency/rates/daily").status_code == 502
    assert len(fake_cbr.requests) == 1
