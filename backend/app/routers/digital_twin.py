"""Router 6: Supply Chain Digital Twin & 3-Arm Counterfactual Decision APIs."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.models import Facility, Medicine
from app.schemas import TwinSimulationRequest
from app.services.digital_twin import (
    SIMULATION_DISCLAIMER,
    TwinShockConfig,
    compare_shortage_counterfactuals,
    simulate_digital_twin,
)
from app.services.forecast_cache import get_cached_network_forecasts

router = APIRouter(prefix="/digital-twin", tags=["Supply Chain Digital Twin"])


@router.get(
    "/counterfactuals",
    summary="Compare No Intervention vs AI Redistribution vs Procurement Intervention for all major shortages",
)
def get_shortage_counterfactuals(
    horizon_days: int = Query(default=30, ge=7, le=90),
    db: Session = Depends(get_db),
) -> dict:
    items = compare_shortage_counterfactuals(
        db, horizon_days=horizon_days, reference_date=REFERENCE_DATE
    )
    return {
        "simulation_label": "SIMULATED ESTIMATE",
        "is_simulated_estimate": True,
        "disclaimer": SIMULATION_DISCLAIMER,
        "horizon_days": horizon_days,
        "count": len(items),
        "items": items,
    }


@router.post(
    "/simulate",
    summary="Run interactive 30-day Digital Twin shock simulation across all 3 intervention arms",
)
def run_twin_simulation(
    payload: TwinSimulationRequest,
    db: Session = Depends(get_db),
) -> dict:
    if payload.shock_end_day < payload.shock_start_day:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="shock_end_day must be greater than or equal to shock_start_day.",
        )

    if payload.target_facility_id is not None and db.get(Facility, payload.target_facility_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target facility {payload.target_facility_id} not found.",
        )

    if payload.target_medicine_id is not None and db.get(Medicine, payload.target_medicine_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target medicine {payload.target_medicine_id} not found.",
        )

    shock = TwinShockConfig(
        scenario_type=payload.scenario_type,
        horizon_days=payload.horizon_days,
        target_facility_id=payload.target_facility_id,
        target_medicine_id=payload.target_medicine_id,
        delay_days=payload.delay_days,
        demand_multiplier=payload.demand_multiplier,
        shortage_loss_pct=payload.shortage_loss_pct,
        accelerated_expiry_days=payload.accelerated_expiry_days,
        disruption_days=payload.disruption_days,
        shock_start_day=payload.shock_start_day,
        shock_end_day=payload.shock_end_day,
    )
    cached_fc = get_cached_network_forecasts(
        db, horizon_days=payload.horizon_days, reference_date=REFERENCE_DATE
    )
    result = simulate_digital_twin(
        db, shock=shock, reference_date=REFERENCE_DATE, forecasts=cached_fc
    )
    result["simulation_label"] = "SIMULATED ESTIMATE"
    return result
