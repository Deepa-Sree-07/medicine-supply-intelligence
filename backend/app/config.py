"""Application configuration and deterministic constants."""

from datetime import date
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "medisupply.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH.as_posix()}")

_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
]
_env_cors = os.getenv("CORS_ORIGINS", "")
CORS_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in _env_cors.split(",")
    if origin.strip()
] or _DEFAULT_CORS_ORIGINS
CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX") or None

# Deterministic anchor date matching the synthetic scenario timeline
REFERENCE_DATE = date(2026, 12, 9)
HISTORY_DAYS = 90

# Safety & feasibility constants
MIN_USABLE_DAYS_ON_ARRIVAL = 7
CRITICALITY_WEIGHTS = {
    "LIFE_SAVING": 3.0,
    "ESSENTIAL": 2.0,
    "STANDARD": 1.0,
}
