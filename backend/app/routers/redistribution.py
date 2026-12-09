"""Router 5: Transactional Medicine Redistribution Workflow & Safety-Constrained Optimizer."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.database import get_db
from app.db_safeguards import (
    _check_transfer_live_feasibility,
    approve_proposal_atomically,
    execute_proposal_atomically,
    invalidate_proposal_atomically,
    reject_proposal_atomically,
)
from app.models import (
    Facility,
    Medicine,
    MedicineBatch,
    Supplier,
    TransferProposal,
    TransferRejectionLog,
)
from app.routers.inventory import _batch_to_out
from app.schemas import (
    ExecuteTransferResponse,
    ProposalActionRequest,
    ProposalExecuteRequest,
    ProposalInvalidateRequest,
    SweepStaleResponse,
    TransferProposalOut,
    TransferRejectionOut,
)
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecast_cache import get_cached_network_forecasts
from app.services.optimizer import optimize_redistribution

router = APIRouter(prefix="/redistribution", tags=["Smart Redistribution Network"])


def _proposal_to_out(
    p: TransferProposal,
    fac_map: dict[int, Facility],
    med_map: dict[int, Medicine],
    batch_map: dict[int, MedicineBatch],
) -> TransferProposalOut:
    b = batch_map[p.batch_id]
    m = med_map[p.medicine_id]
    return TransferProposalOut(
        id=p.id,
        proposal_code=p.proposal_code,
        from_facility_id=p.from_facility_id,
        from_facility_name=fac_map[p.from_facility_id].name,
        to_facility_id=p.to_facility_id,
        to_facility_name=fac_map[p.to_facility_id].name,
        medicine_id=p.medicine_id,
        sku_code=m.sku_code,
        medicine_name=m.generic_name,
        unit=m.unit,
        batch_id=p.batch_id,
        batch_number=b.batch_number,
        batch_expiry_date=b.expiry_date,
        proposed_qty=p.proposed_qty,
        feasibility_score=p.feasibility_score,
        priority_score=p.priority_score,
        status=p.status,
        donor_dosr_before=p.donor_dosr_before,
        donor_dosr_after=p.donor_dosr_after,
        recipient_dosr_before=p.recipient_dosr_before,
        recipient_dosr_after=p.recipient_dosr_after,
        transit_hours=p.transit_hours,
        wastage_prevented_units=p.wastage_prevented_units,
        reviewed_by=p.reviewed_by,
        reviewed_at=p.reviewed_at,
        executed_by=p.executed_by,
        executed_at=p.executed_at,
        invalidated_by=p.invalidated_by,
        invalidated_at=p.invalidated_at,
        invalidation_reason=p.invalidation_reason,
        review_notes=p.review_notes,
        explanation_json=p.explanation_json,
        created_at=p.created_at,
    )


@router.post("/proposals/generate", summary="Run MILP optimizer to generate safety-constrained transfer proposals")
def generate_proposals(db: Session = Depends(get_db)) -> dict:
    forecasts = get_cached_network_forecasts(db, reference_date=REFERENCE_DATE)
    expiry = analyze_expiry_fefo(db, forecasts=forecasts, reference_date=REFERENCE_DATE)
    outcome = optimize_redistribution(
        db,
        persist=True,
        actor_name="MILP_API_TRIGGER",
        reference_date=REFERENCE_DATE,
        forecasts=forecasts,
        expiry_assessments=expiry,
    )
    return {
        "run_id": outcome.run_id,
        "solver_status": outcome.solver_status,
        "proposals_generated": len(outcome.proposals),
        "rejections_logged": len(outcome.rejections),
        "proposals": outcome.proposals,
        "rejections": outcome.rejections,
    }


@router.get("/proposals", response_model=list[TransferProposalOut], summary="List redistribution proposals")
def list_proposals(
    status_filter: str | None = Query(default=None, alias="status"),
    medicine_id: int | None = Query(default=None),
    from_facility_id: int | None = Query(default=None),
    to_facility_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TransferProposalOut]:
    stmt = select(TransferProposal)
    if status_filter is not None:
        stmt = stmt.where(TransferProposal.status == status_filter)
    if medicine_id is not None:
        stmt = stmt.where(TransferProposal.medicine_id == medicine_id)
    if from_facility_id is not None:
        stmt = stmt.where(TransferProposal.from_facility_id == from_facility_id)
    if to_facility_id is not None:
        stmt = stmt.where(TransferProposal.to_facility_id == to_facility_id)

    proposals = db.execute(
        stmt.order_by(TransferProposal.priority_score.desc(), TransferProposal.id.desc())
    ).scalars().all()

    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    batch_map = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}

    return [_proposal_to_out(p, fac_map, med_map, batch_map) for p in proposals]


@router.get("/rejections", response_model=list[TransferRejectionOut], summary="List persisted rejected donor/batch candidates")
def list_rejections(
    run_id: str | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    rejection_code: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[TransferRejectionOut]:
    stmt = select(TransferRejectionLog)
    if run_id is not None:
        stmt = stmt.where(TransferRejectionLog.run_id == run_id)
    if medicine_id is not None:
        stmt = stmt.where(TransferRejectionLog.medicine_id == medicine_id)
    if rejection_code is not None:
        stmt = stmt.where(TransferRejectionLog.rejection_code == rejection_code)

    logs = db.execute(stmt.order_by(TransferRejectionLog.id.desc()).limit(limit)).scalars().all()
    fac_map = {f.id: f.name for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m.generic_name for m in db.execute(select(Medicine)).scalars().all()}
    batch_map = {b.id: b.batch_number for b in db.execute(select(MedicineBatch)).scalars().all()}

    return [
        TransferRejectionOut(
            id=r.id,
            run_id=r.run_id,
            medicine_id=r.medicine_id,
            medicine_name=med_map.get(r.medicine_id, "Unknown"),
            candidate_donor_id=r.candidate_donor_id,
            candidate_donor_name=fac_map.get(r.candidate_donor_id, "Unknown"),
            target_recipient_id=r.target_recipient_id,
            target_recipient_name=fac_map.get(r.target_recipient_id, "Unknown"),
            batch_id=r.batch_id,
            batch_number=batch_map.get(r.batch_id) if r.batch_id else None,
            rejection_code=r.rejection_code,
            explanation=r.explanation,
            metrics_json=r.metrics_json,
            created_at=r.created_at,
        )
        for r in logs
    ]


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=TransferProposalOut,
    summary="Approve a PROPOSED transfer and atomically reserve donor batch stock",
)
def approve_proposal(
    proposal_id: int,
    payload: ProposalActionRequest,
    db: Session = Depends(get_db),
) -> TransferProposalOut:
    prop = approve_proposal_atomically(
        db,
        proposal_id=proposal_id,
        reviewer_name=payload.reviewer_name,
        notes=payload.notes,
        reference_date=REFERENCE_DATE,
    )
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    batch_map = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}
    return _proposal_to_out(prop, fac_map, med_map, batch_map)


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=TransferProposalOut,
    summary="Reject a PROPOSED transfer",
)
def reject_proposal(
    proposal_id: int,
    payload: ProposalActionRequest,
    db: Session = Depends(get_db),
) -> TransferProposalOut:
    prop = reject_proposal_atomically(
        db,
        proposal_id=proposal_id,
        reviewer_name=payload.reviewer_name,
        notes=payload.notes,
    )
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    batch_map = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}
    return _proposal_to_out(prop, fac_map, med_map, batch_map)


@router.post(
    "/proposals/{proposal_id}/invalidate",
    response_model=TransferProposalOut,
    summary="Safely invalidate a PROPOSED or APPROVED transfer and release reserved stock",
)
def invalidate_proposal(
    proposal_id: int,
    payload: ProposalInvalidateRequest,
    db: Session = Depends(get_db),
) -> TransferProposalOut:
    prop = invalidate_proposal_atomically(
        db,
        proposal_id=proposal_id,
        actor_name=payload.actor_name,
        actor_role="AUTHORIZED_PHARMACIST",
        reason=payload.reason,
        commit=True,
    )
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    batch_map = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}
    return _proposal_to_out(prop, fac_map, med_map, batch_map)


@router.post(
    "/proposals/{proposal_id}/execute",
    response_model=ExecuteTransferResponse,
    summary="Execute an APPROVED transfer with live safety validation and origin_batch_id lineage",
)
def execute_proposal(
    proposal_id: int,
    payload: ProposalExecuteRequest,
    db: Session = Depends(get_db),
) -> ExecuteTransferResponse:
    prop, child_batch = execute_proposal_atomically(
        db,
        proposal_id=proposal_id,
        executor_name=payload.executor_name,
        reference_date=REFERENCE_DATE,
    )
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}
    batch_map = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}
    return ExecuteTransferResponse(
        proposal=_proposal_to_out(prop, fac_map, med_map, batch_map),
        created_recipient_batch=_batch_to_out(child_batch, fac_map, med_map, sup_map),
        lineage_preserved=child_batch.origin_batch_id == prop.batch_id,
    )


@router.post(
    "/sweep-stale",
    response_model=SweepStaleResponse,
    summary="Sweep active PROPOSED/APPROVED proposals and safely invalidate newly infeasible transfers",
)
def sweep_stale_proposals(db: Session = Depends(get_db)) -> SweepStaleResponse:
    active_proposals = db.execute(
        select(TransferProposal).where(TransferProposal.status.in_(["PROPOSED", "APPROVED"]))
    ).scalars().all()

    invalidated_codes: list[str] = []
    released_units = 0

    for prop in active_proposals:
        batch = db.get(MedicineBatch, prop.batch_id)
        if batch is None:
            reason = "Referenced donor batch no longer exists."
        else:
            reason = _check_transfer_live_feasibility(db, prop, batch, REFERENCE_DATE)
            if reason is None and prop.status == "PROPOSED" and batch.available_qty < prop.proposed_qty:
                reason = (
                    f"Insufficient unreserved stock ({batch.available_qty} available vs. {prop.proposed_qty} needed)."
                )
            elif reason is None and prop.status == "APPROVED" and (
                batch.quantity_on_hand < prop.proposed_qty or batch.reserved_qty < prop.proposed_qty
            ):
                reason = "Donor batch stock below approved reservation."

        if reason is not None:
            was_approved = prop.status == "APPROVED"
            invalidate_proposal_atomically(
                db,
                proposal_id=prop.id,
                actor_name="SAFETY_SWEEP_ENGINE",
                actor_role="SYSTEM",
                reason=f"Stale safety sweep: {reason}",
                commit=False,
            )
            invalidated_codes.append(prop.proposal_code)
            if was_approved:
                released_units += prop.proposed_qty

    if invalidated_codes:
        db.commit()

    return SweepStaleResponse(
        checked_count=len(active_proposals),
        invalidated_count=len(invalidated_codes),
        released_reserved_units=released_units,
        invalidated_proposal_codes=invalidated_codes,
    )
