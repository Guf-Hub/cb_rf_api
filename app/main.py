import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import market, routes
from app.cbr import CBRClient, CBRUnavailable, UnknownCurrency
from app.config import Settings
from app.schemas import Info

API_PREFIX = "/cb_rf/api/v1"
VERSION = "2.0.0"


def create_app(
    settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    """Фабрика приложения. transport подменяют в тестах, чтобы не ходить в ЦБ."""
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            base_url=settings.cbr_base_url,
            timeout=settings.cbr_timeout,
            transport=transport,
            headers={"User-Agent": f"cb_rf_api/{VERSION}"},
        ) as http:
            app.state.cbr = CBRClient(http)
            yield

    app = FastAPI(
        title="CB RF API",
        description=(
            "Открытые данные Банка России в JSON: курсы валют и конвертер, ключевая ставка, "
            "драгметаллы, ставки и остатки денежного рынка, справочник БИК."
        ),
        version=VERSION,
        lifespan=lifespan,
        docs_url="/cb_rf/docs",
        redoc_url="/cb_rf/redoc",
        openapi_url="/cb_rf/openapi.json",
    )
    app.state.settings = settings
    if not settings.api_keys:
        logging.getLogger("uvicorn.error").warning("API_KEYS пуст: API открыт без ключа")

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET"],
            allow_headers=["Content-Type", "X-API-Key"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(CBRUnavailable)
    async def cbr_unavailable(request: Request, exc: CBRUnavailable) -> JSONResponse:
        return JSONResponse(
            {"detail": "ЦБ РФ не отвечает, попробуйте позже"}, status.HTTP_502_BAD_GATEWAY
        )

    @app.exception_handler(UnknownCurrency)
    async def unknown_currency(request: Request, exc: UnknownCurrency) -> JSONResponse:
        return JSONResponse(
            {"detail": f"Неизвестные коды валют: {', '.join(exc.codes)}"},
            status.HTTP_404_NOT_FOUND,
        )

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/info", tags=["Info"], summary="Версия сервиса, без ключа")
    async def info() -> Info:
        return Info(name="cb_rf_api", version=VERSION)

    api.include_router(routes.router)
    api.include_router(routes.metals_router)
    api.include_router(market.router)
    app.include_router(api)
    return app
