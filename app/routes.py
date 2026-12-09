from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth import require_api_key
from app.cbr import normalize_code, normalize_codes
from app.deps import CBR, COMMON_ERRORS, OnDate, Period, check_date, today
from app.schemas import Conversion, CurrencyList, Error, MetalList, Rate, RateList

MAX_CODES = 15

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
    check_date(on, "date")
    items = await cbr.daily(on)
    if code:
        wanted = normalize_codes(code)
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
    dates: Period,
) -> RateList:
    """Курсы нескольких валют за каждый день периода, в который ЦБ их устанавливал.
    Пример: `?codes=USD&codes=EUR&date_from=2026-11-01&date_to=2026-11-30`."""
    items = await cbr.dynamics(codes, *dates)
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
    check_date(on, "date")
    from_code, to_code = normalize_code(from_code), normalize_code(to_code)
    items = await cbr.daily(on)
    rates = {r.iso_code: r for r in items if r.iso_code}
    rate = _unit_rate(rates, from_code) / _unit_rate(rates, to_code)
    return Conversion(
        date=items[0].date if items else on or today(),
        amount=amount,
        from_code=from_code,
        to_code=to_code,
        rate=round(rate, 6),
        result=round(amount * rate, 4),
    )


@metals_router.get("/dynamics", response_model=MetalList, summary="Цены драгметаллов за период")
async def get_metals(
    cbr: CBR,
    dates: Period,
    metal: Annotated[
        list[Literal["gold", "silver", "platinum", "palladium"]] | None,
        Query(description="Какие металлы вернуть: `?metal=gold&metal=silver`. Нет — все."),
    ] = None,
) -> MetalList:
    """Учётные цены ЦБ на золото, серебро, платину и палладий, рублей за грамм.
    ЦБ устанавливает их по рабочим дням."""
    items = await cbr.metals(*dates)
    if metal:
        items = [m for m in items if m.metal in metal]
    return MetalList(total=len(items), items=items)
