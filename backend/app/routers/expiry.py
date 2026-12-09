"""Router 4: Expiry-to-Rescue FEFO Intelligence."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecast_cache import get_cached_network_forecasts

router = APIRouter(prefix="/expiry", tags=["Expiry Rescue Intelligence"])


@router.get("/batches", summary="Analyze batch-level FEFO consumption, projected unused wastage, and rescue candidates")
def get_expiry_analysis(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    expiry_status: str | None = Query(default=None),
    transfer_eligible: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    forecasts = get_cached_network_forecasts(db, reference_date=REFERENCE_DATE)
    assessments = analyze_expiry_fefo(
        db,
        forecasts=forecasts,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=REFERENCE_DATE,
    )
    filtered = [
        a
        for a in assessments
        if (expiry_status is None or a.expiry_status == expiry_status)
        and (transfer_eligible is None or a.transfer_eligible == transfer_eligible)
    ]

    status_counts: dict[str, int] = {}
    for a in filtered:
        status_counts[a.expiry_status] = status_counts.get(a.expiry_status, 0) + 1

    total_unused = sum(a.projected_unused_at_expiry for a in filtered if a.batch_status == "ACTIVE")
    total_unused_val = round(
        sum(a.estimated_wastage_value_usd for a in filtered if a.batch_status == "ACTIVE"), 2
    )

    return {
        "reference_date": REFERENCE_DATE.isoformat(),
        "count": len(filtered),
        "status_summary": status_counts,
        "total_active_projected_unused_units": total_unused,
        "total_active_projected_wastage_usd": total_unused_val,
        "items": [a.to_dict() for a in filtered],
    }
