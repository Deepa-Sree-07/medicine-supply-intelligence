"""Router 7: Procurement Intelligence & Purchase Order Approval Workflow."""

from datetime import datetime, timedelta, UTC
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.db_safeguards import record_audit_log
from app.models import Facility, Medicine, ProcurementOrder, Supplier
from app.schemas import (
    CreateProcurementOrderRequest,
    ProcurementOrderOut,
    ProposalActionRequest,
)
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecast_cache import get_cached_network_forecasts
from app.services.optimizer import optimize_redistribution
from app.services.procurement_xai import generate_procurement_recommendations

router = APIRouter(prefix="/procurement", tags=["Procurement Intelligence"])


def _po_to_out(
    po: ProcurementOrder,
    fac_map: dict[int, Facility],
    med_map: dict[int, Medicine],
    sup_map: dict[int, Supplier],
) -> ProcurementOrderOut:
    return ProcurementOrderOut(
        id=po.id,
        po_number=po.po_number,
        facility_id=po.facility_id,
        facility_name=fac_map[po.facility_id].name,
        medicine_id=po.medicine_id,
        sku_code=med_map[po.medicine_id].sku_code,
        medicine_name=med_map[po.medicine_id].generic_name,
        supplier_id=po.supplier_id,
        supplier_name=sup_map[po.supplier_id].name,
        quantity_ordered=po.quantity_ordered,
        order_date=po.order_date,
        expected_arrival_date=po.expected_arrival_date,
        status=po.status,
        urgency=po.urgency,
        reviewed_by=po.reviewed_by,
        reviewed_at=po.reviewed_at,
        ai_rationale=po.ai_rationale,
    )


@router.get("/recommendations", summary="Get AI net-deficit purchase recommendations and existing POs")
def get_procurement_recommendations(db: Session = Depends(get_db)) -> dict:
    forecasts = get_cached_network_forecasts(db, reference_date=REFERENCE_DATE)
    expiry = analyze_expiry_fefo(db, forecasts=forecasts, reference_date=REFERENCE_DATE)
    opt = optimize_redistribution(
        db, persist=False, reference_date=REFERENCE_DATE, forecasts=forecasts, expiry_assessments=expiry
    )
    recs = generate_procurement_recommendations(
        db, forecasts=forecasts, optimization=opt, reference_date=REFERENCE_DATE
    )

    orders = db.execute(select(ProcurementOrder).order_by(ProcurementOrder.id.desc())).scalars().all()
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}

    return {
        "reference_date": REFERENCE_DATE.isoformat(),
        "recommendation_count": len(recs),
        "recommendations": [r.to_dict() for r in recs],
        "existing_orders": [_po_to_out(o, fac_map, med_map, sup_map).model_dump() for o in orders],
    }


@router.post(
    "/orders",
    response_model=ProcurementOrderOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a PROPOSED procurement order from an AI recommendation",
)
def create_procurement_order(
    payload: CreateProcurementOrderRequest,
    db: Session = Depends(get_db),
) -> ProcurementOrderOut:
    fac = db.get(Facility, payload.facility_id)
    med = db.get(Medicine, payload.medicine_id)
    sup = db.get(Supplier, payload.supplier_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found.")
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found.")
    if sup is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")

    if med.storage_requirement == "COLD_CHAIN_2_8C" and not sup.supports_cold_chain:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Supplier {sup.name} does not support cold-chain transport required by {med.generic_name}.",
        )

    po_number = f"PO-{REFERENCE_DATE.strftime('%Y%m')}-{uuid.uuid4().hex[:6].upper()}"
    po = ProcurementOrder(
        po_number=po_number,
        facility_id=fac.id,
        medicine_id=med.id,
        supplier_id=sup.id,
        quantity_ordered=payload.quantity_ordered,
        order_date=REFERENCE_DATE,
        expected_arrival_date=REFERENCE_DATE + timedelta(days=sup.base_lead_time_days),
        status="PROPOSED",
        urgency=payload.urgency,
        ai_rationale=payload.ai_rationale,
    )
    db.add(po)
    db.flush()

    record_audit_log(
        db,
        actor_name=payload.requested_by,
        actor_role="PROCUREMENT_OFFICER",
        action_type="CREATE_PO",
        entity_type="PROCUREMENT_ORDER",
        entity_id=po.id,
        new_state={"po_number": po.po_number, "status": "PROPOSED", "qty": po.quantity_ordered},
        summary=f"Created PO {po.po_number} for {po.quantity_ordered} {med.unit}s of {med.generic_name} at {fac.name}.",
    )
    db.commit()
    db.refresh(po)

    return _po_to_out(po, {fac.id: fac}, {med.id: med}, {sup.id: sup})


@router.post(
    "/orders/{order_id}/approve",
    response_model=ProcurementOrderOut,
    summary="Approve a PROPOSED procurement order",
)
def approve_procurement_order(
    order_id: int,
    payload: ProposalActionRequest,
    db: Session = Depends(get_db),
) -> ProcurementOrderOut:
    po = db.get(ProcurementOrder, order_id)
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PO {order_id} not found.")
    if po.status != "PROPOSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"PO {po.po_number} cannot be approved from status {po.status}.",
        )

    prev = {"status": po.status}
    po.status = "APPROVED"
    po.reviewed_by = payload.reviewer_name
    po.reviewed_at = datetime.now(UTC)

    record_audit_log(
        db,
        actor_name=payload.reviewer_name,
        actor_role="AUTHORIZED_PHARMACIST",
        action_type="APPROVE_PO",
        entity_type="PROCUREMENT_ORDER",
        entity_id=po.id,
        previous_state=prev,
        new_state={"status": "APPROVED"},
        summary=f"Approved procurement order {po.po_number} for {po.quantity_ordered} units.",
    )
    db.commit()
    db.refresh(po)

    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}
    return _po_to_out(po, fac_map, med_map, sup_map)


@router.post(
    "/orders/{order_id}/reject",
    response_model=ProcurementOrderOut,
    summary="Reject a PROPOSED procurement order",
)
def reject_procurement_order(
    order_id: int,
    payload: ProposalActionRequest,
    db: Session = Depends(get_db),
) -> ProcurementOrderOut:
    po = db.get(ProcurementOrder, order_id)
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PO {order_id} not found.")
    if po.status != "PROPOSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"PO {po.po_number} cannot be rejected from status {po.status}.",
        )

    prev = {"status": po.status}
    po.status = "REJECTED"
    po.reviewed_by = payload.reviewer_name
    po.reviewed_at = datetime.now(UTC)

    record_audit_log(
        db,
        actor_name=payload.reviewer_name,
        actor_role="AUTHORIZED_PHARMACIST",
        action_type="REJECT_PO",
        entity_type="PROCUREMENT_ORDER",
        entity_id=po.id,
        previous_state=prev,
        new_state={"status": "REJECTED"},
        summary=f"Rejected procurement order {po.po_number}. Notes: {payload.notes or 'None'}",
    )
    db.commit()
    db.refresh(po)

    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}
    return _po_to_out(po, fac_map, med_map, sup_map)
