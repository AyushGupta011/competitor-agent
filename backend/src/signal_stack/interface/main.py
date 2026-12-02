from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from signal_stack.domain.exceptions import LLMBadRequestError, LLMRoutingError
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.db.session import _session_factory
from signal_stack.infrastructure.scheduling.scheduler import create_local_scheduler
from signal_stack.interface.routes.actions import router as actions_router
from signal_stack.interface.routes.automation import router as automation_router
from signal_stack.interface.routes.briefs import router as briefs_router
from signal_stack.interface.routes.companies import router as companies_router
from signal_stack.interface.routes.health import router as health_router
from signal_stack.interface.routes.interview import router as interview_router
from signal_stack.interface.routes.monitoring import router as monitoring_router
from signal_stack.interface.routes.profile import router as profile_router
from signal_stack.interface.routes.signals import router as signals_router
from signal_stack.interface.routes.sources import router as sources_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    scheduler = None
    if settings.enable_local_scheduler:
        scheduler = create_local_scheduler(_session_factory)
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title="Signal Stack API",
    version="0.1.0",
    description="Company Intelligence & Monday Morning Brief Engine",
    lifespan=lifespan,
)

_settings = get_settings()

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.get_cors_origins(),
    allow_origin_regex=_settings.cors_origin_regex.strip() or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(LLMBadRequestError)
async def handle_llm_bad_request(_: Request, exc: LLMBadRequestError) -> JSONResponse:
    logger.warning("llm_bad_request detail=%s", exc)
    return JSONResponse(
        status_code=400,
        content={"detail": "Unable to process this AI request. Please adjust your input and try again."},
    )


@app.exception_handler(LLMRoutingError)
async def handle_llm_routing_error(_: Request, exc: LLMRoutingError) -> JSONResponse:
    logger.error("llm_routing_error detail=%s", exc)
    return JSONResponse(
        status_code=502,
        content={
            "detail": "The AI service is temporarily busy or unavailable. Please try again in a moment."
        },
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_server_error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred. Please try again."},
    )

app.include_router(health_router)
app.include_router(companies_router)
app.include_router(profile_router)
app.include_router(interview_router)
app.include_router(sources_router)
app.include_router(monitoring_router)
app.include_router(signals_router)
app.include_router(briefs_router)
app.include_router(actions_router)
app.include_router(automation_router)
