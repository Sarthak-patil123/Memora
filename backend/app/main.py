import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import compare_digest

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.trace import StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from app.access.routes import router as workspace_router
from app.assistant.routes import router as assistant_router
from app.auth.routes import clear, router
from app.auth.service import Auth
from app.core.db import build_engine
from app.core.settings import Settings
from app.core.telemetry import REGISTRY, stage, trace_id
from app.extraction.routes import router as extraction_router
from app.handover.routes import router as handover_router
from app.ingestion.routes import router as ingestion_router
from app.jobs.routes import router as job_router
from app.knowledge.routes import router as knowledge_router
from app.search.routes import router as search_router
from app.sources.routes import router as source_router


def _select_one(url: str) -> bool:
    with psycopg.connect(
        url, connect_timeout=2, options="-c statement_timeout=1500"
    ) as connection:
        return connection.execute("SELECT 1").fetchone() == (1,)


async def database_ready(url: str) -> bool:
    try:
        async with asyncio.timeout(3):
            return await asyncio.to_thread(_select_one, url)
    except (psycopg.Error, TimeoutError, OSError):
        return False


def create_app(
    probe: Callable[[str], Awaitable[bool]] = database_ready,
) -> FastAPI:
    settings = Settings()
    marker = os.getenv("MEMORA_ADMISSION_FILE")

    def admitted() -> bool:
        try:
            return marker is None or Path(marker).is_file()
        except OSError:
            return False

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = build_engine(str(settings.database_url))
        application.state.engine = engine
        auth = Auth(settings) if settings.auth_database_url else None
        application.state.auth = auth
        access = (
            build_engine(str(settings.access_database_url))
            if settings.access_database_url
            else None
        )
        application.state.access = access
        try:
            yield
        finally:
            if access:
                access.dispose()
            if auth:
                auth.engine.dispose()
                auth.cache.close()
            engine.dispose()

    app = FastAPI(title="Memora", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        with stage("http") as span:
            request.state.trace = str(trace_id())
            response: Response
            if (
                request.url.path not in {"/ready", "/live", "/internal/metrics"}
                and not admitted()
            ):
                response = JSONResponse(
                    {"detail": "Service unavailable"}, status_code=503
                )
            else:
                response = await call_next(request)
            if response.status_code >= 500:
                span.set_status(StatusCode.ERROR)
        response.headers["X-Request-ID"] = request.state.trace
        if request.url.path.startswith("/api/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if settings.auth_database_url:
        app.include_router(router)
        if settings.access_database_url:
            app.include_router(workspace_router)
            app.include_router(source_router)
            app.include_router(search_router)
            app.include_router(job_router)
            app.include_router(assistant_router)
            app.include_router(handover_router)
            app.include_router(knowledge_router)
            app.include_router(ingestion_router)
            app.include_router(extraction_router)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid input"}, status_code=422)

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(OSError)
    async def unavailable(request: Request, exc: Exception) -> JSONResponse:
        if getattr(getattr(exc, "orig", None), "sqlstate", None) == "P0401":
            return JSONResponse(
                {"detail": "Transfer leadership first"}, status_code=409
            )
        return JSONResponse({"detail": "Service unavailable"}, status_code=503)

    @app.exception_handler(HTTPException)
    async def denied(request: Request, exc: HTTPException) -> JSONResponse:
        response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        if exc.status_code == 401 and request.url.path.endswith(
            ("/refresh", "/logout")
        ):
            clear(response)
        return response

    @app.get("/internal/metrics", include_in_schema=False)
    async def metrics(request: Request) -> Response:
        token = os.environ.get("MEMORA_METRICS_TOKEN", "")
        provided = request.headers.get("authorization", "").encode()
        if len(token) < 32 or not compare_digest(
            provided, ("Bearer " + token).encode()
        ):
            raise HTTPException(404, "Unavailable")
        return Response(
            generate_latest(REGISTRY),
            media_type=CONTENT_TYPE_LATEST,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/live")
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get("/ready")
    async def ready(response: Response) -> dict[str, str]:
        response.headers["Cache-Control"] = "no-store"
        if not admitted() or not await probe(str(settings.database_url)):
            response.status_code = 503
            return {"status": "unavailable"}
        return {"status": "ready"}

    return app
