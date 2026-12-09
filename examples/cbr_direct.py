"""Курсы ЦБ напрямую, без запуска сервера: модуль app/cbr.py работает и как библиотека.

uv run python -m examples.cbr_direct
"""

import asyncio
from datetime import date

import httpx

from app.cbr import CBRClient


async def main() -> None:
    async with httpx.AsyncClient(base_url="https://www.cbr.ru/scripts/", timeout=10) as http:
        cbr = CBRClient(http)

        today = await cbr.daily()
        usd = next(r for r in today if r.iso_code == "USD")
        print(f"USD на {usd.date}: {usd.unit_rate} ₽")

        for r in await cbr.dynamics(["EUR"], date(2026, 11, 1), date(2026, 11, 7)):
            print(r.date, r.iso_code, r.unit_rate)


if __name__ == "__main__":
    asyncio.run(main())
