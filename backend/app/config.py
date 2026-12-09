"""Application configuration and deterministic constants."""

from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "medisupply.db"
DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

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
