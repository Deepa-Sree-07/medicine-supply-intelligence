"""Router 8: Explainable AI Decision Centre & Immutable Audit History."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.models import DecisionAuditLog
from app.schemas import AuditLogOut
from app.services.procurement_xai import build_xai_decision_cards

router = APIRouter(prefix="/xai", tags=["Explainable AI & Audit"])


@router.get("/decisions", summary="Get structured Explainable AI decision cards across major shortage scenarios")
def get_xai_decisions(db: Session = Depends(get_db)) -> dict:
    raw_cards = build_xai_decision_cards(db, reference_date=REFERENCE_DATE)
    structured_cards = []
    for c in raw_cards:
        tr = c["recommended_transfers"][0] if c["recommended_transfers"] else None
        po = c["recommended_procurement"]
        actions = []
        if tr:
            actions.append(
                f"Approve lateral transfer {tr['proposal_code']} ({tr['proposed_qty']} units from "
                f"{tr['from_facility_name']}, {tr['transit_hours']}h transit)."
            )
        if po:
            actions.append(
                f"Issue {po['urgency']} supplier PO for {po['recommended_order_qty']} units via "
                f"{po['supplier_name']} by {po['order_by_date']}."
            )

        structured_cards.append(
            {
                **c,
                "what_happened": (
                    f"{c['facility_name']} entered {c['stockout_risk']} stockout risk for "
                    f"{c['medicine_name']} ({c['sku_code']})."
                ),
                "why_it_happened": c["why_shortage_predicted"],
                "affected_facility_and_medicine": {
                    "facility_id": c["facility_id"],
                    "facility_name": c["facility_name"],
                    "medicine_id": c["medicine_id"],
                    "sku_code": c["sku_code"],
                    "medicine_name": c["medicine_name"],
                    "criticality_tier": c["criticality_tier"],
                },
                "influencing_data": {
                    "forecast_evaluation": c["forecast_evaluation"],
                    "rejected_donors_count": len(c["why_donors_rejected"]),
                    "why_transfer_recommended": c["why_transfer_recommended"],
                    "why_procurement_necessary": c["why_procurement_necessary"],
                },
                "recommended_action": " ".join(actions) if actions else "Monitor consumption and safety stock.",
                "expected_impact": {
                    "label": "SIMULATED ESTIMATE",
                    "is_simulated_estimate": True,
                    "summary": c["estimated_impact_of_no_action"],
                    "counterfactual": c["counterfactual_summary"],
                },
                "limitations_and_safety_restrictions": [
                    "All transfer and procurement recommendations require explicit authorized personnel approval.",
                    "Donor facilities retain strict lead-time and safety-stock buffers.",
                    "Does not recommend clinical substitutions or alter patient prescriptions.",
                    "Uses synthetic demonstration data; all impact metrics are simulated estimates.",
                ],
            }
        )

    return {
        "reference_date": REFERENCE_DATE.isoformat(),
        "count": len(structured_cards),
        "items": structured_cards,
    }


@router.get("/audit-logs", response_model=list[AuditLogOut], summary="Query immutable decision audit history")
def get_audit_logs(
    action_type: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    stmt = select(DecisionAuditLog)
    if action_type is not None:
        stmt = stmt.where(DecisionAuditLog.action_type == action_type)
    if entity_type is not None:
        stmt = stmt.where(DecisionAuditLog.entity_type == entity_type)
    rows = db.execute(stmt.order_by(DecisionAuditLog.id.desc()).limit(limit)).scalars().all()
    return [AuditLogOut.model_validate(r) for r in rows]
