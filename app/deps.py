"""Общие зависимости ручек: клиент ЦБ, даты и период, описание ошибок."""

from datetime import date, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Query, Request, status

from app.cbr import CBRClient
from app.schemas import Error

MIN_DATE = date(1992, 7, 1)  # раньше ЦБ курсы не публикует
DEFAULT_PERIOD = timedelta(days=30)
MOSCOW = ZoneInfo("Europe/Moscow")

COMMON_ERRORS = {
    401: {"model": Error, "description": "Задан API_KEYS, а X-API-Key не передан или неверный"},
    502: {"model": Error, "description": "ЦБ РФ не ответил после трёх попыток"},
}


def get_cbr(request: Request) -> CBRClient:
    return request.app.state.cbr


CBR = Annotated[CBRClient, Depends(get_cbr)]
OnDate = Annotated[
    date | None,
    Query(alias="date", description="Дата YYYY-MM-DD. Нет — последний опубликованный курс."),
]


def today() -> date:
    return datetime.now(MOSCOW).date()


def check_date(value: date | None, name: str) -> None:
    # ЦБ публикует курс на завтра в середине дня, поэтому допускаем +1 день.
    if value is not None and not MIN_DATE <= value <= today() + timedelta(days=1):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{name}: дата должна быть между {MIN_DATE} и завтрашним днём",
        )


def period(
    date_from: Annotated[
        date | None, Query(description="По умолчанию — 30 дней до date_to")
    ] = None,
    date_to: Annotated[date | None, Query(description="По умолчанию — сегодня")] = None,
) -> tuple[date, date]:
    check_date(date_from, "date_from")
    check_date(date_to, "date_to")
    date_to = date_to or today()
    date_from = date_from or max(date_to - DEFAULT_PERIOD, MIN_DATE)
    if date_from > date_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "date_from позже date_to")
    return date_from, date_to


Period = Annotated[tuple[date, date], Depends(period)]
