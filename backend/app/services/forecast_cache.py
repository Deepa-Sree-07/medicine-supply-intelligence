"""Fingerprint-validated forecast cache to eliminate redundant ML refits across read endpoints."""

from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.models import (
    ConsumptionRecord,
    FacilityMedicineConfig,
    MedicineBatch,
    ProcurementOrder,
)
from app.services.forecaster import FacilityMedicineForecast, run_network_forecasts

_CACHE: dict[tuple, list[FacilityMedicineForecast]] = {}


def _state_fingerprint(session: Session, horizon_days: int, reference_date: date) -> tuple:
    """Fast DB fingerprint capturing every table that influences forecasts."""
    batch_stats = session.execute(
        select(
            func.count(MedicineBatch.id),
            func.coalesce(func.sum(MedicineBatch.quantity_on_hand), 0),
            func.coalesce(func.sum(MedicineBatch.reserved_qty), 0),
            func.max(MedicineBatch.status),
        )
    ).one()
    cfg_stats = session.execute(
        select(
            func.count(FacilityMedicineConfig.id),
            func.max(FacilityMedicineConfig.updated_at),
            func.coalesce(func.sum(FacilityMedicineConfig.criticality_weight), 0.0),
            func.coalesce(func.sum(FacilityMedicineConfig.min_safety_days), 0),
        )
    ).one()
    po_stats = session.execute(
        select(
            func.count(ProcurementOrder.id),
            func.coalesce(func.sum(ProcurementOrder.quantity_ordered), 0),
            func.coalesce(
                func.sum(case((ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]), 1), else_=0)),
                0,
            ),
        )
    ).one()
    cons_count = session.execute(select(func.count(ConsumptionRecord.id))).scalar_one()
    db_url = str(session.get_bind().url)
    return (
        db_url,
        horizon_days,
        reference_date.isoformat(),
        tuple(batch_stats),
        tuple(cfg_stats),
        tuple(po_stats),
        cons_count,
    )


def get_cached_network_forecasts(
    session: Session,
    *,
    horizon_days: int = 30,
    reference_date: date = REFERENCE_DATE,
) -> list[FacilityMedicineForecast]:
    """Return live forecasts, recomputing only when underlying SQLite state changed."""
    key = _state_fingerprint(session, horizon_days, reference_date)
    if key not in _CACHE:
        # Bound cache size so multi-DB test runs never accumulate memory
        if len(_CACHE) >= 8:
            _CACHE.clear()
        _CACHE[key] = run_network_forecasts(
            session, horizon_days=horizon_days, reference_date=reference_date
        )
    return _CACHE[key]
