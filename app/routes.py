from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.auth import require_api_key
from app.cbr import CBRClient
from app.schemas import Conversion, CurrencyList, Error, MetalList, Rate, RateList

MIN_DATE = date(1992, 7, 1)  # раньше ЦБ курсы не публикует
MAX_CODES = 15
DEFAULT_PERIOD = timedelta(days=30)
MOSCOW = ZoneInfo("Europe/Moscow")

COMMON_ERRORS = {
    401: {"model": Error, "description": "Задан API_KEYS, а X-API-Key не передан или неверный"},
    502: {"model": Error, "description": "ЦБ РФ не ответил после трёх попыток"},
}
NOT_FOUND = {404: {"model": Error, "description": "Неизвестный код валюты или нет курса"}}

router = APIRouter(
    prefix="/currency",
    tags=["Currency"],
    dependencies=[Depends(require_api_key)],
    responses=COMMON_ERRORS,
)
metals_router = APIRouter(
    prefix="/metals",
    tags=["Metals"],
    dependencies=[Depends(require_api_key)],
    responses=COMMON_ERRORS,
)


def get_cbr(request: Request) -> CBRClient:
    return request.app.state.cbr


CBR = Annotated[CBRClient, Depends(get_cbr)]
OnDate = Annotated[
    date | None,
    Query(alias="date", description="Дата YYYY-MM-DD. Нет — последний опубликованный курс."),
]
DateFrom = Annotated[date | None, Query(description="По умолчанию — 30 дней до date_to")]
DateTo = Annotated[date | None, Query(description="По умолчанию — сегодня")]


def _today() -> date:
    return datetime.now(MOSCOW).date()


def _check_date(value: date | None, name: str) -> None:
    # ЦБ публикует курс на завтра в середине дня, поэтому допускаем +1 день.
    if value is not None and not MIN_DATE <= value <= _today() + timedelta(days=1):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{name}: дата должна быть между {MIN_DATE} и завтрашним днём",
        )


def _period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    _check_date(date_from, "date_from")
    _check_date(date_to, "date_to")
    date_to = date_to or _today()
    date_from = date_from or max(date_to - DEFAULT_PERIOD, MIN_DATE)
    if date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "date_from позже date_to")
    return date_from, date_to


@router.get("/codes", response_model=CurrencyList, summary="Справочник валют ЦБ")
async def get_codes(cbr: CBR) -> CurrencyList:
    """Все валюты, которые знает ЦБ, включая исторические (немецкая марка, ЭКЮ).
    Сервис хранит справочник в памяти сутки."""
    items = await cbr.currencies()
    return CurrencyList(total=len(items), items=items)


@router.get("/rates/daily", response_model=RateList, summary="Курсы на дату", responses=NOT_FOUND)
async def get_daily(
    cbr: CBR,
    on: OnDate = None,
    code: Annotated[
        list[str] | None,
        Query(description="ISO-коды (USD) или коды ЦБ (R01235): `?code=USD&code=EUR`. Нет — все."),
    ] = None,
) -> RateList:
    """Официальные курсы всех валют на дату или только выбранных.
    Если на дату курс не устанавливали (выходной), ЦБ отдаёт последний до неё."""
    _check_date(on, "date")
    items = await cbr.daily(on)
    if code:
        wanted = list(dict.fromkeys(c.strip().upper() for c in code))
        items = [r for r in items if r.iso_code in wanted or r.cb_code in wanted]
        missing = sorted(set(wanted) - {r.iso_code for r in items} - {r.cb_code for r in items})
        if missing:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, f"Нет курса на эту дату для: {', '.join(missing)}"
            )
    return RateList(total=len(items), items=items)


@router.get(
    "/rates/dynamics",
    response_model=RateList,
    summary="Динамика курсов за период",
    responses=NOT_FOUND,
)
async def get_dynamics(
    cbr: CBR,
    codes: Annotated[
        list[str],
        Query(
            min_length=1,
            max_length=MAX_CODES,
            description="ISO-коды (USD) или коды ЦБ (R01235), до 15 штук",
        ),
    ],
    date_from: DateFrom = None,
    date_to: DateTo = None,
) -> RateList:
    """Курсы нескольких валют за каждый день периода, в который ЦБ их устанавливал.
    Пример: `?codes=USD&codes=EUR&date_from=2026-11-01&date_to=2026-11-30`."""
    date_from, date_to = _period(date_from, date_to)
    items = await cbr.dynamics(codes, date_from, date_to)
    return RateList(total=len(items), items=items)


def _unit_rate(rates: dict[str, Rate], code: str) -> float:
    if code == "RUB":
        return 1.0
    if code not in rates:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Нет курса на эту дату для: {code}")
    return rates[code].unit_rate


@router.get(
    "/convert", response_model=Conversion, summary="Пересчёт суммы по курсу ЦБ", responses=NOT_FOUND
)
async def convert(
    cbr: CBR,
    amount: Annotated[float, Query(gt=0, le=1e12, description="Сумма в валюте from")],
    from_code: Annotated[str, Query(alias="from", description="ISO-код, RUB — рубли")],
    to_code: Annotated[str, Query(alias="to", description="ISO-код, RUB — рубли")],
    on: OnDate = None,
) -> Conversion:
    """Пересчитывает сумму через рубль по официальным курсам ЦБ на дату.
    Пример: `?amount=100&from=USD&to=EUR` — сколько евро в 100 долларах."""
    _check_date(on, "date")
    from_code, to_code = from_code.strip().upper(), to_code.strip().upper()
    items = await cbr.daily(on)
    rates = {r.iso_code: r for r in items if r.iso_code}
    rate = _unit_rate(rates, from_code) / _unit_rate(rates, to_code)
    return Conversion(
        date=items[0].date if items else on or _today(),
        amount=amount,
        from_code=from_code,
        to_code=to_code,
        rate=round(rate, 6),
        result=round(amount * rate, 4),
    )


@metals_router.get("/dynamics", response_model=MetalList, summary="Цены драгметаллов за период")
async def get_metals(
    cbr: CBR,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    metal: Annotated[
        list[Literal["gold", "silver", "platinum", "palladium"]] | None,
        Query(description="Какие металлы вернуть: `?metal=gold&metal=silver`. Нет — все."),
    ] = None,
) -> MetalList:
    """Учётные цены ЦБ на золото, серебро, платину и палладий, рублей за грамм.
    ЦБ устанавливает их по рабочим дням."""
    date_from, date_to = _period(date_from, date_to)
    items = await cbr.metals(date_from, date_to)
    if metal:
        items = [m for m in items if m.metal in metal]
    return MetalList(total=len(items), items=items)
