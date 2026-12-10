"""Router 1: Command Center overview, topology network, and demo reset."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.models import (
    Facility,
    FacilityDistance,
    MedicineBatch,
    ProcurementOrder,
    TransferProposal,
)
from app.schemas import DemoResetResponse
from app.seed_data import reset_database
from app.services.digital_twin import SIMULATION_DISCLAIMER, compare_shortage_counterfactuals
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecast_cache import get_cached_network_forecasts

router = APIRouter(prefix="/command-center", tags=["Command Center"])

SYSTEM_DISCLAIMER = (
    "Simulated healthcare supply-chain dataset for demonstration purposes only; "
    "not connected to live hospital pharmacy or patient systems."
)


@router.get("", summary="Get Command Center KPIs, topology graph, alerts, and counterfactual summary")
def get_command_center(db: Session = Depends(get_db)) -> dict:
    forecasts = get_cached_network_forecasts(db, reference_date=REFERENCE_DATE)
    expiry_assessments = analyze_expiry_fefo(db, forecasts=forecasts, reference_date=REFERENCE_DATE)
    counterfactuals = compare_shortage_counterfactuals(db, reference_date=REFERENCE_DATE)

    facilities = db.execute(select(Facility).order_by(Facility.id)).scalars().all()
    distances = db.execute(select(FacilityDistance)).scalars().all()
    batches = db.execute(select(MedicineBatch)).scalars().all()
    proposals = db.execute(
        select(TransferProposal).where(TransferProposal.status.in_(["PROPOSED", "APPROVED"]))
    ).scalars().all()
    open_pos = db.execute(
        select(ProcurementOrder).where(ProcurementOrder.status.in_(["PROPOSED", "APPROVED", "IN_TRANSIT"]))
    ).scalars().all()

    critical_alerts = [f.to_dict() for f in forecasts if f.stockout_risk == "CRITICAL"]
    high_alerts = [f.to_dict() for f in forecasts if f.stockout_risk == "HIGH"]
    expiring_rescue = [
        e.to_dict()
        for e in expiry_assessments
        if e.transfer_eligible and e.projected_unused_at_expiry > 0
    ]

    nodes = []
    for fac in facilities:
        fac_fcs = [f for f in forecasts if f.facility_id == fac.id]
        fac_batches = [
            b for b in batches if b.facility_id == fac.id and b.status == "ACTIVE" and b.expiry_date > REFERENCE_DATE
        ]
        nodes.append(
            {
                "id": fac.id,
                "code": fac.code,
                "name": fac.name,
                "facility_type": fac.facility_type,
                "region": fac.region,
                "latitude": fac.latitude,
                "longitude": fac.longitude,
                "has_cold_storage": fac.has_cold_storage,
                "total_available_units": sum(b.available_qty for b in fac_batches),
                "critical_count": sum(1 for f in fac_fcs if f.stockout_risk == "CRITICAL"),
                "high_count": sum(1 for f in fac_fcs if f.stockout_risk == "HIGH"),
                "wastage_risk_units": sum(
                    e["projected_unused_at_expiry"] for e in expiring_rescue if e["facility_id"] == fac.id
                ),
            }
        )

    # Deduplicate undirected display edges + attach active transfer flows
    seen_pairs = set()
    edges = []
    for d in distances:
        pair = tuple(sorted((d.from_facility_id, d.to_facility_id)))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        edges.append(
            {
                "from_facility_id": d.from_facility_id,
                "to_facility_id": d.to_facility_id,
                "distance_km": d.distance_km,
                "transit_hours": d.transit_hours,
                "cold_chain_capable_route": d.cold_chain_capable_route,
            }
        )

    active_transfer_arcs = [
        {
            "proposal_id": p.id,
            "proposal_code": p.proposal_code,
            "from_facility_id": p.from_facility_id,
            "to_facility_id": p.to_facility_id,
            "proposed_qty": p.proposed_qty,
            "status": p.status,
            "wastage_prevented_units": p.wastage_prevented_units,
        }
        for p in proposals
    ]

    total_stockouts_prevented = sum(
        c["deltas"]["stockouts_prevented_by_rescue"] for c in counterfactuals
    )
    total_wastage_avoided = sum(c["deltas"]["wastage_avoided_units"] for c in counterfactuals)

    return {
        "reference_date": REFERENCE_DATE.isoformat(),
        "system_disclaimer": SYSTEM_DISCLAIMER,
        "simulation_disclaimer": SIMULATION_DISCLAIMER,
        "kpis": {
            "facilities_connected": len(facilities),
            "critical_stockout_alerts": len(critical_alerts),
            "high_stockout_alerts": len(high_alerts),
            "expiring_at_risk_units": sum(e["projected_unused_at_expiry"] for e in expiring_rescue),
            "expiring_at_risk_value_usd": round(
                sum(e["estimated_wastage_value_usd"] for e in expiring_rescue), 2
            ),
            "active_transfer_proposals": len(proposals),
            "open_procurement_orders": len(open_pos),
            "simulated_stockout_events_prevented": total_stockouts_prevented,
            "simulated_wastage_avoided_units": total_wastage_avoided,
            "is_simulated_estimate": True,
        },
        "network_topology": {
            "nodes": nodes,
            "edges": edges,
            "active_transfer_arcs": active_transfer_arcs,
        },
        "priority_alerts": (critical_alerts + high_alerts)[:8],
        "expiry_rescue_highlights": expiring_rescue[:5],
        "counterfactual_highlights": counterfactuals,
    }


@router.post("/demo/reset", response_model=DemoResetResponse, summary="Reset synthetic demonstration dataset")
def reset_demo_scenario(db: Session = Depends(get_db)) -> DemoResetResponse:
    counts = reset_database(db, reference_date=REFERENCE_DATE)
    return DemoResetResponse(
        status="RESET_COMPLETE",
        disclaimer=SYSTEM_DISCLAIMER,
        counts=counts,
    )
