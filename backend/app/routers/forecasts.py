"""Router 3: Predictive Stockout Intelligence & Forecast Evaluation."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.services.forecast_cache import get_cached_network_forecasts

router = APIRouter(prefix="/forecasts", tags=["Predictive Stockout Intelligence"])


@router.get("", summary="Get ML/statistical demand forecasts, backtest MAE/RMSE, uncertainty intervals, and stockout risk")
def get_forecasts(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    stockout_risk: str | None = Query(default=None),
    horizon_days: int = Query(default=30, ge=7, le=90),
    db: Session = Depends(get_db),
) -> dict:
    forecasts = get_cached_network_forecasts(
        db, horizon_days=horizon_days, reference_date=REFERENCE_DATE
    )
    filtered = [
        f
        for f in forecasts
        if (facility_id is None or f.facility_id == facility_id)
        and (medicine_id is None or f.medicine_id == medicine_id)
        and (stockout_risk is None or f.stockout_risk == stockout_risk)
    ]

    model_summary: dict[str, int] = {}
    risk_summary: dict[str, int] = {"CRITICAL": 0, "HIGH": 0, "MODERATE": 0, "LOW": 0}
    for f in filtered:
        model_summary[f.selected_model] = model_summary.get(f.selected_model, 0) + 1
        risk_summary[f.stockout_risk] = risk_summary.get(f.stockout_risk, 0) + 1

    return {
        "reference_date": REFERENCE_DATE.isoformat(),
        "horizon_days": horizon_days,
        "count": len(filtered),
        "model_selection_summary": model_summary,
        "risk_summary": risk_summary,
        "note": "All MAE/RMSE metrics are measured dynamically via 14-day walk-forward historical backtesting on synthetic daily demand.",
        "items": [f.to_dict() for f in filtered],
    }
