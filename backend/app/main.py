"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .db import init_db
from .errors import ErrorCode, LabError
from .routers import auth, health, jobs, uploads
from .worker import pool

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("arxlab")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    init_db()
    pool.start()
    log.info("APK Reconstruct Lab API ready; storage at %s", settings.storage_root)
    try:
        yield
    finally:
        pool.stop(wait=False)
        log.info("APK Reconstruct Lab API stopped")


app = FastAPI(
    title="APK Reconstruct Lab",
    version="1.0.0",
    description=(
        "Analyze APKs, reconstruct recoverable project structure, export a ZIP. "
        "Output is a reconstruction recovered from a compiled APK, not original source code."
    ),
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "X-Content-SHA256", "Content-Disposition"],
)


@app.exception_handler(LabError)
async def lab_error_handler(_request: Request, exc: LabError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.as_dict())


@app.exception_handler(RequestValidationError)
async def validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "The request payload failed validation.",
                "details": exc.errors(),
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_handler(_request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
    log.exception("unhandled error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": ErrorCode.INTERNAL_ERROR, "message": "An unexpected server error occurred."}},
    )


app.include_router(health.router, prefix=settings.api_prefix)
app.include_router(auth.router, prefix=settings.api_prefix)
app.include_router(uploads.router, prefix=settings.api_prefix)
app.include_router(jobs.router, prefix=settings.api_prefix)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "name": settings.app_name,
        "api": settings.api_prefix,
        "docs": "/docs",
        "health": f"{settings.api_prefix}/health",
    }
