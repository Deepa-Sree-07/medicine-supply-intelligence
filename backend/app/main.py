"""FastAPI application entrypoint, Swagger documentation, error handlers, and startup seeding."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import CORS_ORIGIN_REGEX, CORS_ORIGINS
from app.database import SessionLocal, get_db, init_db
from app.db_safeguards import (
    ConflictError,
    NotFoundSafeguardError,
    SafeguardError,
    ValidationSafeguardError,
)
from app.routers import (
    command_center,
    digital_twin,
    expiry,
    forecasts,
    inventory,
    procurement,
    redistribution,
    xai,
)
from app.seed_data import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema/triggers and deterministically seed synthetic demo data on startup."""
    init_db()
    with SessionLocal() as session:
        seed_database(session)
    yield


app = FastAPI(
    title="MediSupply AI — Predictive Medicine Rescue & Supply Intelligence API",
    version="1.0.0",
    description=(
        "AI-powered healthcare supply-chain intelligence platform featuring demand forecasting "
        "with walk-forward backtesting, FEFO expiry-to-rescue analysis, safety-constrained MILP "
        "redistribution optimization, 3-arm counterfactual Digital Twin simulation, and human-in-the-loop "
        "approval/audit workflows.\n\n"
        "**Important Scope Notice:** All data is synthetic demonstration data; the system is not connected "
        "to live hospital pharmacy or patient systems, and does not perform clinical substitutions."
    ),
    lifespan=lifespan,
)
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error_response(http_status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=http_status,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            }
        },
    )


@app.exception_handler(NotFoundSafeguardError)
async def _handle_not_found(_request: Request, exc: NotFoundSafeguardError) -> JSONResponse:
    return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message, exc.details)


@app.exception_handler(ConflictError)
async def _handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
    return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message, exc.details)


@app.exception_handler(ValidationSafeguardError)
async def _handle_validation_safeguard(_request: Request, exc: ValidationSafeguardError) -> JSONResponse:
    return _error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.code, exc.message, exc.details)


@app.exception_handler(SafeguardError)
async def _handle_generic_safeguard(_request: Request, exc: SafeguardError) -> JSONResponse:
    return _error_response(status.HTTP_400_BAD_REQUEST, exc.code, exc.message, exc.details)


@app.exception_handler(HTTPException)
async def _handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
    code_map = {
        400: "BAD_REQUEST",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "UNPROCESSABLE_ENTITY",
    }
    code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
    message = exc.detail if isinstance(exc.detail, str) else "Request error."
    return _error_response(exc.status_code, code, message)


@app.exception_handler(RequestValidationError)
async def _handle_pydantic_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "REQUEST_VALIDATION_ERROR",
        "Request payload or query parameters failed validation.",
        {"fields": exc.errors()},
    )


@app.exception_handler(IntegrityError)
async def _handle_integrity_error(_request: Request, _exc: IntegrityError) -> JSONResponse:
    return _error_response(
        status.HTTP_409_CONFLICT,
        "DATABASE_CONSTRAINT_CONFLICT",
        "Operation violates a database integrity or uniqueness constraint.",
    )


@app.exception_handler(Exception)
async def _handle_unexpected_exception(_request: Request, _exc: Exception) -> JSONResponse:
    # Never expose internal stack traces or system configuration to API clients.
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "INTERNAL_SERVER_ERROR",
        "An unexpected internal error occurred.",
    )


API_PREFIX = "/api/v1"
app.include_router(command_center.router, prefix=API_PREFIX)
app.include_router(inventory.router, prefix=API_PREFIX)
app.include_router(forecasts.router, prefix=API_PREFIX)
app.include_router(expiry.router, prefix=API_PREFIX)
app.include_router(redistribution.router, prefix=API_PREFIX)
app.include_router(digital_twin.router, prefix=API_PREFIX)
app.include_router(procurement.router, prefix=API_PREFIX)
app.include_router(xai.router, prefix=API_PREFIX)


@app.get("/health", tags=["System"], summary="Health check")
@app.get(f"{API_PREFIX}/health", tags=["System"], summary="Health check (versioned)")
def health_check(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {
        "status": "healthy",
        "service": "medisupply-ai-api",
        "mode": "synthetic-demonstration",
    }
