"""Клиент XML API ЦБ РФ: https://www.cbr.ru/development/SXML/"""

import asyncio
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, datetime
from urllib.parse import urlencode

import defusedxml.ElementTree as SafeET
import httpx
from defusedxml import DefusedXmlException

from app.schemas import Bank, CorrBalance, Currency, DepositRates, KeyRate, MetalPrice, Rate

RETRIES = 3
RETRY_DELAY = 0.5  # секунды, растёт вдвое на каждой попытке
CODES_TTL = 24 * 60 * 60  # справочник валют меняется редко
# Ключевой ставки нет в XML-сервисах, только в SOAP: https://www.cbr.ru/DailyInfoWebServ/DailyInfo.asmx
SOAP_URL = "https://www.cbr.ru/DailyInfoWebServ/DailyInfo.asmx"
KEY_RATE_SOAP = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>
<KeyRateXML xmlns="http://web.cbr.ru/"><fromDate>{date_from}</fromDate><ToDate>{date_to}</ToDate></KeyRateXML>
</soap:Body></soap:Envelope>"""
# Поля xml_depo -> поля ответа
DEPOSIT_FIELDS = {
    "Overnight": "overnight",
    "Tom-next": "tom_next",
    "Spot-next": "spot_next",
    "P1week": "week_1",
    "Spot-week": "spot_week",
    "P2weeks": "weeks_2",
    "Spot-2weeks": "spot_2weeks",
    "P1month": "month_1",
    "P3month": "month_3",
}

METALS = {
    1: ("gold", "Золото"),
    2: ("silver", "Серебро"),
    3: ("platinum", "Платина"),
    4: ("palladium", "Палладий"),
}


class CBRUnavailable(Exception):
    """ЦБ не ответил или прислал не XML."""


class UnknownCurrency(Exception):
    def __init__(self, codes: list[str]):
        super().__init__(", ".join(codes))
        self.codes = codes


def normalize_code(code: str) -> str:
    return code.strip().upper()


def normalize_codes(codes: list[str]) -> list[str]:
    """Коды без пробелов, в верхнем регистре, без повторов, в исходном порядке."""
    return list(dict.fromkeys(map(normalize_code, codes)))


def _cbr_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _cbr_period(date_from: date, date_to: date) -> dict[str, str]:
    return {"date_req1": _cbr_date(date_from), "date_req2": _cbr_date(date_to)}


def _number(text: str | None) -> float:
    # Пустое значение — это сбой формата, а не нулевой курс.
    if not text or not text.strip():
        raise ValueError("ЦБ прислал пустое число")
    return float(text.replace(",", "."))


def _optional_number(text: str | None) -> float | None:
    return _number(text) if text and text.strip() not in ("", "-") else None


def _day(text: str | None) -> date:
    return datetime.strptime(text or "", "%d.%m.%Y").date()


def _text(node: ET.Element, tag: str) -> str | None:
    value = (node.findtext(tag) or "").strip()
    return value or None


def parse_currencies(root: ET.Element) -> list[Currency]:
    result = []
    for item in root.findall("Item"):
        cb_code = item.get("ID", "").strip()
        if not cb_code:
            continue
        iso_num = _text(item, "ISO_Num_Code")
        result.append(
            Currency(
                cb_code=cb_code,
                iso_num=int(iso_num) if iso_num else None,
                iso_code=_text(item, "ISO_Char_Code"),
                name_ru=_text(item, "Name") or "",
                name_en=_text(item, "EngName"),
                nominal=int(_text(item, "Nominal") or 1),
            )
        )
    return result


def _rate(node: ET.Element, on: date, cb_code: str, iso_code: str | None, name_ru: str | None):
    return Rate(
        date=on,
        cb_code=cb_code,
        iso_code=iso_code,
        name_ru=name_ru,
        nominal=int(_text(node, "Nominal") or 1),
        value=_number(_text(node, "Value")),
        unit_rate=_number(_text(node, "VunitRate")),
    )


def parse_daily(root: ET.Element) -> list[Rate]:
    on = _day(root.get("Date"))
    return [
        _rate(node, on, node.get("ID", ""), _text(node, "CharCode"), _text(node, "Name"))
        for node in root.findall("Valute")
    ]


def parse_dynamics(root: ET.Element, currency: Currency) -> list[Rate]:
    return [
        _rate(node, _day(node.get("Date")), currency.cb_code, currency.iso_code, currency.name_ru)
        for node in root.findall("Record")
    ]


def parse_metals(root: ET.Element) -> list[MetalPrice]:
    result = []
    for node in root.findall("Record"):
        code = int(node.get("Code", "0"))
        if code not in METALS:
            continue
        metal, name_ru = METALS[code]
        result.append(
            MetalPrice(
                date=_day(node.get("Date")),
                code=code,
                metal=metal,
                name_ru=name_ru,
                # ЦБ публикует одну учётную цену, Buy и Sell у него совпадают.
                price=_number(_text(node, "Buy")),
            )
        )
    return result


def parse_key_rate(root: ET.Element) -> list[KeyRate]:
    items = [
        KeyRate(
            date=date.fromisoformat((node.findtext("DT") or "")[:10]),
            rate=_number(node.findtext("Rate")),
        )
        for node in root.iter("KR")
    ]
    return sorted(items, key=lambda r: r.date)


def parse_deposit_rates(root: ET.Element) -> list[DepositRates]:
    return [
        DepositRates(
            date=_day(node.get("Date")),
            **{
                field: _optional_number(node.findtext(tag)) for tag, field in DEPOSIT_FIELDS.items()
            },
        )
        for node in root.findall("Record")
    ]


def parse_balances(root: ET.Element) -> list[CorrBalance]:
    return [
        CorrBalance(
            date=_day(node.get("Date")),
            in_russia=_number(node.findtext("InRussia")),
            in_moscow=_optional_number(node.findtext("InMoscow")),
        )
        for node in root.findall("Record")
    ]


def parse_banks(root: ET.Element) -> list[Bank]:
    return [
        Bank(
            bic=_text(node, "Bic") or "",
            name=_text(node, "ShortName") or "",
            inn=_text(node, "Inn"),
            registered=_day(node.get("DU")) if node.get("DU") else None,
        )
        for node in root.findall("Record")
    ]


class CBRClient:
    def __init__(self, http: httpx.AsyncClient):
        self._http = http
        self._codes: list[Currency] = []
        self._codes_loaded_at = 0.0
        self._codes_lock = asyncio.Lock()
        # Не больше 4 одновременных запросов в ЦБ от одной динамики, чтобы не получить бан по IP.
        self._dynamics_limit = asyncio.Semaphore(4)

    async def _xml[T](
        self,
        path: str,
        parse: Callable[[ET.Element], T],
        params: dict[str, str] | None = None,
        soap: str | None = None,
        soap_action: str = "",
    ) -> T:
        """GET к XML-сервису (или POST в SOAP) и разбор ответа.
        Сеть, таймаут, 5xx и 429 — повтор. Остальные ошибки HTTP, битый XML
        и неожиданный формат повтором не лечатся — сразу CBRUnavailable."""
        for attempt in range(RETRIES):
            if attempt:
                await asyncio.sleep(RETRY_DELAY * 2 ** (attempt - 1))
            try:
                if soap is None:
                    response = await self._http.get(path, params=params)
                else:
                    response = await self._http.post(
                        path,
                        content=soap.encode(),
                        headers={
                            "Content-Type": "text/xml; charset=utf-8",
                            "SOAPAction": f'"http://web.cbr.ru/{soap_action}"',
                        },
                    )
            except httpx.TransportError:
                continue
            if response.status_code >= 500 or response.status_code == 429:
                continue
            try:
                response.raise_for_status()
                return parse(SafeET.fromstring(response.content))
            except (httpx.HTTPStatusError, ET.ParseError, DefusedXmlException, ValueError):
                break
        raise CBRUnavailable(path)

    async def currencies(self) -> list[Currency]:
        async with self._codes_lock:
            if not self._codes or time.monotonic() - self._codes_loaded_at > CODES_TTL:
                try:
                    self._codes = await self._xml("XML_valFull.asp", parse_currencies)
                except CBRUnavailable:
                    if not self._codes:
                        raise
                    # ЦБ лежит, а справочник почти не меняется: отдаём вчерашний.
                self._codes_loaded_at = time.monotonic()
        return self._codes

    async def resolve(self, codes: list[str]) -> list[Currency]:
        """Находит валюты по ISO-коду (USD) или коду ЦБ (R01235)."""
        by_cb: dict[str, Currency] = {}
        by_iso: dict[str, Currency] = {}
        for currency in await self.currencies():
            by_cb[currency.cb_code.upper()] = currency
            # У SAR и DEM в справочнике по две записи. Основная: код ЦБ без буквы в конце.
            iso = (currency.iso_code or "").upper()
            if iso and (iso not in by_iso or not by_iso[iso].cb_code[-1:].isdigit()):
                by_iso[iso] = currency

        found, unknown = [], []
        for code in normalize_codes(codes):
            currency = by_iso.get(code) or by_cb.get(code)
            if currency:
                found.append(currency)
            else:
                unknown.append(code)
        if unknown:
            raise UnknownCurrency(unknown)
        return found

    async def daily(self, on: date | None = None) -> list[Rate]:
        params = {"date_req": _cbr_date(on)} if on else None
        return await self._xml("XML_daily.asp", parse_daily, params)

    async def dynamics(self, codes: list[str], date_from: date, date_to: date) -> list[Rate]:
        currencies = await self.resolve(codes)

        async def one(currency: Currency) -> list[Rate]:
            async with self._dynamics_limit:
                return await self._xml(
                    "XML_dynamic.asp",
                    lambda root: parse_dynamics(root, currency),
                    _cbr_period(date_from, date_to) | {"VAL_NM_RQ": currency.cb_code},
                )

        results = await asyncio.gather(*(one(c) for c in currencies))
        return [rate for rates in results for rate in rates]

    async def metals(self, date_from: date, date_to: date) -> list[MetalPrice]:
        return await self._xml("xml_metall.asp", parse_metals, _cbr_period(date_from, date_to))

    async def key_rate(self, date_from: date, date_to: date) -> list[KeyRate]:
        body = KEY_RATE_SOAP.format(date_from=date_from.isoformat(), date_to=date_to.isoformat())
        return await self._xml(SOAP_URL, parse_key_rate, soap=body, soap_action="KeyRateXML")

    async def deposit_rates(self, date_from: date, date_to: date) -> list[DepositRates]:
        return await self._xml("xml_depo.asp", parse_deposit_rates, _cbr_period(date_from, date_to))

    async def balances(self, date_from: date, date_to: date) -> list[CorrBalance]:
        return await self._xml("XML_ostat.asp", parse_balances, _cbr_period(date_from, date_to))

    async def banks(self, bic: str | None = None, name: str | None = None) -> list[Bank]:
        # XML_bic.asp понимает name только в windows-1251, в UTF-8 ничего не находит.
        encoded = name.encode("cp1251", errors="ignore").strip() if name else b""
        if name and not encoded:
            return []  # в названии нет ни одного символа, который знает ЦБ
        params = {"bic": bic, "name": encoded}
        query = urlencode({k: v for k, v in params.items() if v})
        return await self._xml(f"XML_bic.asp?{query}" if query else "XML_bic.asp", parse_banks)
