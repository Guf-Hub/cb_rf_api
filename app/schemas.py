import datetime as dt

from pydantic import BaseModel, Field


class Currency(BaseModel):
    cb_code: str = Field(description="Внутренний код валюты в ЦБ", examples=["R01235"])
    iso_num: int | None = Field(description="Цифровой код ISO 4217", examples=[840])
    iso_code: str | None = Field(description="Буквенный код ISO 4217", examples=["USD"])
    name_ru: str = Field(description="Название по-русски", examples=["Доллар США"])
    name_en: str | None = Field(description="Название по-английски", examples=["US Dollar"])
    nominal: int = Field(description="За сколько единиц валюты ЦБ даёт курс", examples=[1])


class Rate(BaseModel):
    date: dt.date = Field(description="Дата, на которую ЦБ установил курс")
    cb_code: str = Field(description="Внутренний код валюты в ЦБ", examples=["R01235"])
    iso_code: str | None = Field(description="Буквенный код ISO 4217", examples=["USD"])
    name_ru: str | None = Field(description="Название по-русски", examples=["Доллар США"])
    nominal: int = Field(description="Количество единиц валюты в курсе", examples=[1])
    value: float = Field(description="Курс в рублях за nominal единиц", examples=[83.7995])
    unit_rate: float = Field(description="Курс в рублях за одну единицу", examples=[83.7995])


class CurrencyList(BaseModel):
    total: int = Field(description="Сколько валют в списке")
    items: list[Currency]


class RateList(BaseModel):
    total: int = Field(description="Сколько курсов в списке")
    items: list[Rate]


class Conversion(BaseModel):
    date: dt.date = Field(description="Дата курса ЦБ, по которому считали")
    amount: float = Field(examples=[100])
    from_code: str = Field(examples=["USD"])
    to_code: str = Field(examples=["EUR"])
    rate: float = Field(description="Сколько to_code за одну единицу from_code", examples=[0.9285])
    result: float = Field(description="amount × rate, округлено до 4 знаков", examples=[92.85])


class MetalPrice(BaseModel):
    date: dt.date
    code: int = Field(description="Код металла в ЦБ: 1–4", examples=[1])
    metal: str = Field(description="gold, silver, platinum, palladium", examples=["gold"])
    name_ru: str = Field(examples=["Золото"])
    price: float = Field(description="Учётная цена ЦБ, рублей за грамм", examples=[9624.99])


class MetalList(BaseModel):
    total: int = Field(description="Сколько цен в списке")
    items: list[MetalPrice]


class KeyRate(BaseModel):
    date: dt.date
    rate: float = Field(description="Ключевая ставка, % годовых", examples=[14.0])


class KeyRateList(BaseModel):
    total: int
    items: list[KeyRate]


class DepositRates(BaseModel):
    """Ставки ЦБ по депозитным операциям, % годовых. null — ЦБ на этот срок ставку не дал."""

    date: dt.date
    overnight: float | None = Field(examples=[13.0])
    tom_next: float | None
    spot_next: float | None
    week_1: float | None
    spot_week: float | None
    weeks_2: float | None
    spot_2weeks: float | None
    month_1: float | None
    month_3: float | None


class DepositRatesList(BaseModel):
    total: int
    items: list[DepositRates]


class CorrBalance(BaseModel):
    """Остатки средств банков на корсчетах в ЦБ. Единицы ЦБ в XML не указывает."""

    date: dt.date
    in_russia: float = Field(description="По России", examples=[5962500])
    in_moscow: float | None = Field(description="В том числе по Москве", examples=[5742000])


class CorrBalanceList(BaseModel):
    total: int
    items: list[CorrBalance]


class Bank(BaseModel):
    bic: str = Field(examples=["044525225"])
    name: str = Field(examples=["ПАО Сбербанк"])
    inn: str | None = Field(examples=["7707083893"])
    registered: dt.date | None = Field(description="Дата из справочника ЦБ (поле DU)")


class BankList(BaseModel):
    total: int
    items: list[Bank]


class Info(BaseModel):
    name: str = Field(examples=["cb_rf_api"])
    version: str = Field(examples=["2.0.0"])


class Error(BaseModel):
    detail: str = Field(description="Что пошло не так", examples=["Нет курса для XXX на эту дату"])
