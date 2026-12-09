"""Ключевая ставка, денежный рынок и справочник банков."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth import require_api_key
from app.routes import CBR, COMMON_ERRORS, DateFrom, DateTo, _period
from app.schemas import BankList, CorrBalanceList, DepositRatesList, KeyRateList

router = APIRouter(dependencies=[Depends(require_api_key)], responses=COMMON_ERRORS)


@router.get("/key-rate", response_model=KeyRateList, tags=["Key rate"], summary="Ключевая ставка")
async def get_key_rate(cbr: CBR, date_from: DateFrom = None, date_to: DateTo = None) -> KeyRateList:
    """Ключевая ставка ЦБ по рабочим дням периода, % годовых.
    Последний элемент — действующая ставка."""
    date_from, date_to = _period(date_from, date_to)
    items = await cbr.key_rate(date_from, date_to)
    return KeyRateList(total=len(items), items=items)


@router.get(
    "/money-market/deposit-rates",
    response_model=DepositRatesList,
    tags=["Money market"],
    summary="Ставки по депозитным операциям ЦБ",
)
async def get_deposit_rates(
    cbr: CBR, date_from: DateFrom = None, date_to: DateTo = None
) -> DepositRatesList:
    """Ставки, по которым ЦБ привлекает деньги банков в депозиты, % годовых, по срокам."""
    date_from, date_to = _period(date_from, date_to)
    items = await cbr.deposit_rates(date_from, date_to)
    return DepositRatesList(total=len(items), items=items)


@router.get(
    "/money-market/balances",
    response_model=CorrBalanceList,
    tags=["Money market"],
    summary="Остатки на корсчетах банков в ЦБ",
)
async def get_balances(
    cbr: CBR, date_from: DateFrom = None, date_to: DateTo = None
) -> CorrBalanceList:
    """Остатки средств кредитных организаций на корреспондентских счетах в ЦБ по дням."""
    date_from, date_to = _period(date_from, date_to)
    items = await cbr.balances(date_from, date_to)
    return CorrBalanceList(total=len(items), items=items)


@router.get("/banks", response_model=BankList, tags=["Banks"], summary="Поиск банка по БИК")
async def get_banks(
    cbr: CBR,
    bic: Annotated[
        str | None, Query(pattern=r"^\d{9}$", description="БИК, 9 цифр", examples=["044525225"])
    ] = None,
    name: Annotated[
        str | None, Query(min_length=2, max_length=100, description="Часть названия банка")
    ] = None,
) -> BankList:
    """Название и ИНН банка по БИК или поиск по части названия.
    Нужен хотя бы один параметр: полный справочник — это 700 записей."""
    if not bic and not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Укажите bic или name")
    items = await cbr.banks(bic, name)
    return BankList(total=len(items), items=items)
