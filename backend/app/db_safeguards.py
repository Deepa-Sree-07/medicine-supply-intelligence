"""Database-level transactional safeguards for batch reservation, safe invalidation, execution, and lineage."""

from datetime import UTC, date, datetime
import math

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from app.config import MIN_USABLE_DAYS_ON_ARRIVAL, REFERENCE_DATE
from app.models import (
    DecisionAuditLog,
    Facility,
    FacilityDistance,
    Medicine,
    MedicineBatch,
    TransferProposal,
)


class SafeguardError(Exception):
    """Base exception for domain and database safeguard violations."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class ConflictError(SafeguardError):
    """Raised on state-transition conflicts, concurrency clashes, or duplicate locks."""


class ValidationSafeguardError(SafeguardError):
    """Raised when clinical/logistics safety gates block an operation."""


class NotFoundSafeguardError(SafeguardError):
    """Raised when a referenced entity does not exist."""


def record_audit_log(
    session: Session,
    *,
    actor_name: str,
    actor_role: str,
    action_type: str,
    entity_type: str,
    entity_id: int,
    summary: str,
    previous_state: dict | None = None,
    new_state: dict | None = None,
) -> DecisionAuditLog:
    """Append an immutable entry to decision_audit_logs."""
    entry = DecisionAuditLog(
        timestamp=datetime.now(UTC),
        actor_name=actor_name,
        actor_role=actor_role,
        action_type=action_type,
        entity_type=entity_type,
        entity_id=entity_id,
        previous_state=previous_state,
        new_state=new_state,
        summary=summary,
    )
    session.add(entry)
    return entry


def _check_transfer_live_feasibility(
    session: Session,
    proposal: TransferProposal,
    batch: MedicineBatch,
    reference_date: date,
) -> str | None:
    """Return None if transfer remains feasible; otherwise return an explicit reason string."""
    if batch.status != "ACTIVE":
        return f"Donor batch {batch.batch_number} is {batch.status}, not ACTIVE."
    if batch.expiry_date <= reference_date:
        return f"Donor batch {batch.batch_number} expired on {batch.expiry_date.isoformat()}."

    transit_days = math.ceil(proposal.transit_hours / 24.0)
    days_remaining = (batch.expiry_date - reference_date).days
    min_required = transit_days + MIN_USABLE_DAYS_ON_ARRIVAL
    if days_remaining < min_required:
        return (
            f"Insufficient remaining shelf life ({days_remaining}d) for transit ({transit_days}d) "
            f"+ minimum usable margin ({MIN_USABLE_DAYS_ON_ARRIVAL}d)."
        )

    medicine = session.get(Medicine, proposal.medicine_id)
    recipient = session.get(Facility, proposal.to_facility_id)
    route = session.execute(
        select(FacilityDistance).where(
            FacilityDistance.from_facility_id == proposal.from_facility_id,
            FacilityDistance.to_facility_id == proposal.to_facility_id,
        )
    ).scalar_one_or_none()

    if route is None:
        return "No active transport route exists between donor and recipient."

    if medicine and medicine.storage_requirement == "COLD_CHAIN_2_8C":
        if not route.cold_chain_capable_route:
            return "Route lacks cold-chain (2-8C) transport capability."
        if recipient and not recipient.has_cold_storage:
            return f"Recipient {recipient.name} lacks cold-chain storage."

    return None


def approve_proposal_atomically(
    session: Session,
    proposal_id: int,
    reviewer_name: str,
    notes: str | None = None,
    reference_date: date = REFERENCE_DATE,
) -> TransferProposal:
    """Approve a PROPOSED transfer and atomically reserve donor batch stock."""
    proposal = session.get(TransferProposal, proposal_id)
    if proposal is None:
        raise NotFoundSafeguardError("PROPOSAL_NOT_FOUND", f"Transfer proposal {proposal_id} not found.")

    if proposal.status != "PROPOSED":
        raise ConflictError(
            "INVALID_PROPOSAL_STATE",
            f"Proposal {proposal.proposal_code} cannot be approved from status {proposal.status}.",
            {"proposal_id": proposal_id, "status": proposal.status},
        )

    batch = session.get(MedicineBatch, proposal.batch_id)
    if batch is None:
        raise NotFoundSafeguardError("BATCH_NOT_FOUND", f"Batch {proposal.batch_id} not found.")

    failure_reason = _check_transfer_live_feasibility(session, proposal, batch, reference_date)
    if failure_reason is not None:
        invalidate_proposal_atomically(
            session,
            proposal_id=proposal.id,
            actor_name=reviewer_name,
            actor_role="AUTHORIZED_PHARMACIST",
            reason=f"Auto-invalidated during approval check: {failure_reason}",
        )
        session.commit()
        raise ValidationSafeguardError(
            "TRANSFER_INFEASIBLE",
            f"Proposal {proposal.proposal_code} was invalidated: {failure_reason}",
            {"proposal_id": proposal.id, "reason": failure_reason},
        )

    # Atomic conditional reservation: guarantees no over-reservation under concurrency.
    res = session.execute(
        update(MedicineBatch)
        .where(
            and_(
                MedicineBatch.id == batch.id,
                MedicineBatch.status == "ACTIVE",
                MedicineBatch.expiry_date > reference_date,
                (MedicineBatch.quantity_on_hand - MedicineBatch.reserved_qty) >= proposal.proposed_qty,
            )
        )
        .values(reserved_qty=MedicineBatch.reserved_qty + proposal.proposed_qty)
    )
    if res.rowcount != 1:
        session.refresh(batch)
        raise ConflictError(
            "INSUFFICIENT_AVAILABLE_STOCK",
            (
                f"Batch {batch.batch_number} has only {batch.available_qty} unreserved units; "
                f"cannot reserve {proposal.proposed_qty}."
            ),
            {"batch_id": batch.id, "available_qty": batch.available_qty, "requested_qty": proposal.proposed_qty},
        )

    now = datetime.now(UTC)
    prev_state = {"status": proposal.status, "batch_reserved_qty": batch.reserved_qty}
    proposal.status = "APPROVED"
    proposal.reviewed_by = reviewer_name
    proposal.reviewed_at = now
    proposal.review_notes = notes

    session.expire(batch)
    session.refresh(batch)

    record_audit_log(
        session,
        actor_name=reviewer_name,
        actor_role="AUTHORIZED_PHARMACIST",
        action_type="APPROVE_TRANSFER",
        entity_type="TRANSFER_PROPOSAL",
        entity_id=proposal.id,
        previous_state=prev_state,
        new_state={"status": "APPROVED", "batch_reserved_qty": batch.reserved_qty},
        summary=(
            f"Approved transfer {proposal.proposal_code} for {proposal.proposed_qty} units "
            f"from batch {batch.batch_number}; reserved stock updated to {batch.reserved_qty}."
        ),
    )
    session.commit()
    session.refresh(proposal)
    return proposal


def reject_proposal_atomically(
    session: Session,
    proposal_id: int,
    reviewer_name: str,
    notes: str | None = None,
) -> TransferProposal:
    """Reject a PROPOSED transfer and write an audit entry."""
    proposal = session.get(TransferProposal, proposal_id)
    if proposal is None:
        raise NotFoundSafeguardError("PROPOSAL_NOT_FOUND", f"Transfer proposal {proposal_id} not found.")

    if proposal.status != "PROPOSED":
        raise ConflictError(
            "INVALID_PROPOSAL_STATE",
            f"Only PROPOSED transfers can be rejected (current status: {proposal.status}).",
            {"proposal_id": proposal_id, "status": proposal.status},
        )

    prev_state = {"status": proposal.status}
    proposal.status = "REJECTED"
    proposal.reviewed_by = reviewer_name
    proposal.reviewed_at = datetime.now(UTC)
    proposal.review_notes = notes

    record_audit_log(
        session,
        actor_name=reviewer_name,
        actor_role="AUTHORIZED_PHARMACIST",
        action_type="REJECT_TRANSFER",
        entity_type="TRANSFER_PROPOSAL",
        entity_id=proposal.id,
        previous_state=prev_state,
        new_state={"status": "REJECTED"},
        summary=f"Rejected transfer proposal {proposal.proposal_code}. Notes: {notes or 'None'}",
    )
    session.commit()
    session.refresh(proposal)
    return proposal


def invalidate_proposal_atomically(
    session: Session,
    proposal_id: int,
    actor_name: str,
    actor_role: str,
    reason: str,
    commit: bool = False,
) -> TransferProposal:
    """Safely invalidate a PROPOSED or APPROVED transfer and atomically release any reserved stock."""
    proposal = session.get(TransferProposal, proposal_id)
    if proposal is None:
        raise NotFoundSafeguardError("PROPOSAL_NOT_FOUND", f"Transfer proposal {proposal_id} not found.")

    if proposal.status not in ("PROPOSED", "APPROVED"):
        raise ConflictError(
            "INVALID_PROPOSAL_STATE",
            f"Proposal {proposal.proposal_code} cannot be invalidated from status {proposal.status}.",
            {"proposal_id": proposal_id, "status": proposal.status},
        )

    batch = session.get(MedicineBatch, proposal.batch_id)
    prev_status = proposal.status
    prev_reserved = batch.reserved_qty if batch else 0

    if prev_status == "APPROVED" and batch is not None:
        session.execute(
            update(MedicineBatch)
            .where(MedicineBatch.id == batch.id)
            .values(
                reserved_qty=MedicineBatch.reserved_qty - proposal.proposed_qty
                if batch.reserved_qty >= proposal.proposed_qty
                else 0
            )
        )
        session.expire(batch)
        session.refresh(batch)

    proposal.status = "INVALIDATED"
    proposal.invalidated_by = actor_name
    proposal.invalidated_at = datetime.now(UTC)
    proposal.invalidation_reason = reason

    new_reserved = batch.reserved_qty if batch else 0
    record_audit_log(
        session,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type="INVALIDATE_TRANSFER",
        entity_type="TRANSFER_PROPOSAL",
        entity_id=proposal.id,
        previous_state={"status": prev_status, "batch_reserved_qty": prev_reserved},
        new_state={"status": "INVALIDATED", "batch_reserved_qty": new_reserved},
        summary=(
            f"Safely invalidated {proposal.proposal_code} (was {prev_status}): {reason}. "
            f"Released {max(0, prev_reserved - new_reserved)} reserved units."
        ),
    )

    if commit:
        session.commit()
        session.refresh(proposal)
    return proposal


def execute_proposal_atomically(
    session: Session,
    proposal_id: int,
    executor_name: str,
    reference_date: date = REFERENCE_DATE,
) -> tuple[TransferProposal, MedicineBatch]:
    """Execute an APPROVED transfer, preserving batch lineage and updating inventory atomically."""
    proposal = session.get(TransferProposal, proposal_id)
    if proposal is None:
        raise NotFoundSafeguardError("PROPOSAL_NOT_FOUND", f"Transfer proposal {proposal_id} not found.")

    if proposal.status != "APPROVED":
        raise ConflictError(
            "EXECUTION_BLOCKED_INVALID_STATUS",
            f"Execution blocked: proposal {proposal.proposal_code} has status {proposal.status}; must be APPROVED.",
            {"proposal_id": proposal.id, "status": proposal.status},
        )

    donor_batch = session.get(MedicineBatch, proposal.batch_id)
    if donor_batch is None:
        raise NotFoundSafeguardError("BATCH_NOT_FOUND", f"Batch {proposal.batch_id} not found.")

    # Pre-execution live safety gate: auto-invalidate and release reservation if unsafe.
    failure_reason = _check_transfer_live_feasibility(session, proposal, donor_batch, reference_date)
    if failure_reason is None and (
        donor_batch.quantity_on_hand < proposal.proposed_qty
        or donor_batch.reserved_qty < proposal.proposed_qty
    ):
        failure_reason = (
            f"Donor batch stock mismatch (on_hand={donor_batch.quantity_on_hand}, "
            f"reserved={donor_batch.reserved_qty}, required={proposal.proposed_qty})."
        )

    if failure_reason is not None:
        invalidate_proposal_atomically(
            session,
            proposal_id=proposal.id,
            actor_name=executor_name,
            actor_role="LOGISTICS_SYSTEM",
            reason=f"Execution blocked by live safety gate: {failure_reason}",
            commit=True,
        )
        raise ValidationSafeguardError(
            "EXECUTION_BLOCKED_SAFETY_GATE",
            f"Execution blocked and proposal safely invalidated: {failure_reason}",
            {"proposal_id": proposal.id, "reason": failure_reason},
        )

    prev_donor_qty = donor_batch.quantity_on_hand
    prev_donor_reserved = donor_batch.reserved_qty

    new_donor_qty = donor_batch.quantity_on_hand - proposal.proposed_qty
    new_donor_reserved = donor_batch.reserved_qty - proposal.proposed_qty
    donor_batch.quantity_on_hand = new_donor_qty
    donor_batch.reserved_qty = new_donor_reserved
    if new_donor_qty == 0:
        donor_batch.status = "DEPLETED"

    # Safeguard 5: Preserve original expiry_date and supplier_id, linked via origin_batch_id.
    recipient_batch = MedicineBatch(
        batch_number=f"{donor_batch.batch_number}-TR-{proposal.id}",
        facility_id=proposal.to_facility_id,
        medicine_id=proposal.medicine_id,
        supplier_id=donor_batch.supplier_id,
        origin_batch_id=donor_batch.id,
        quantity_on_hand=proposal.proposed_qty,
        reserved_qty=0,
        received_date=reference_date,
        expiry_date=donor_batch.expiry_date,
        status="ACTIVE",
    )
    session.add(recipient_batch)
    session.flush()  # Obtain recipient_batch.id for audit trail

    now = datetime.now(UTC)
    proposal.status = "EXECUTED"
    proposal.executed_by = executor_name
    proposal.executed_at = now

    record_audit_log(
        session,
        actor_name=executor_name,
        actor_role="SUPPLY_COORDINATOR",
        action_type="EXECUTE_TRANSFER",
        entity_type="TRANSFER_PROPOSAL",
        entity_id=proposal.id,
        previous_state={
            "status": "APPROVED",
            "donor_qty": prev_donor_qty,
            "donor_reserved": prev_donor_reserved,
        },
        new_state={
            "status": "EXECUTED",
            "donor_qty": new_donor_qty,
            "donor_reserved": new_donor_reserved,
            "recipient_batch_id": recipient_batch.id,
            "origin_batch_id": donor_batch.id,
        },
        summary=(
            f"Executed transfer {proposal.proposal_code}: moved {proposal.proposed_qty} units "
            f"from {donor_batch.batch_number} into {recipient_batch.batch_number} "
            f"(origin_batch_id={donor_batch.id}, expiry={donor_batch.expiry_date.isoformat()})."
        ),
    )

    session.commit()
    session.refresh(proposal)
    session.refresh(recipient_batch)
    return proposal, recipient_batch


def update_batch_status_safely(
    session: Session,
    batch_id: int,
    new_status: str,
    actor_name: str,
    reason: str,
    reference_date: date = REFERENCE_DATE,
) -> MedicineBatch:
    """Safely update batch status, blocking reactivation of expired/quarantined batches and invalidating linked proposals."""
    batch = session.get(MedicineBatch, batch_id)
    if batch is None:
        raise NotFoundSafeguardError("BATCH_NOT_FOUND", f"Batch {batch_id} not found.")

    allowed = {"ACTIVE", "QUARANTINED", "EXPIRED", "DEPLETED"}
    if new_status not in allowed:
        raise ValidationSafeguardError("INVALID_BATCH_STATUS", f"Unsupported batch status: {new_status}")

    # Safeguard 4: Never allow an expired or quarantined batch to become ACTIVE.
    if new_status == "ACTIVE" and (
        batch.status in ("EXPIRED", "QUARANTINED") or batch.expiry_date <= reference_date
    ):
        raise ValidationSafeguardError(
            "CANNOT_REACTIVATE_UNSUITABLE_BATCH",
            (
                f"Batch {batch.batch_number} cannot become ACTIVE "
                f"(current_status={batch.status}, expiry_date={batch.expiry_date.isoformat()})."
            ),
            {"batch_id": batch.id, "current_status": batch.status, "expiry_date": batch.expiry_date.isoformat()},
        )

    prev_status = batch.status
    batch.status = new_status
    session.flush()

    record_audit_log(
        session,
        actor_name=actor_name,
        actor_role="PHARMACY_QA",
        action_type="UPDATE_BATCH_STATUS",
        entity_type="MEDICINE_BATCH",
        entity_id=batch.id,
        previous_state={"status": prev_status},
        new_state={"status": new_status},
        summary=f"Updated batch {batch.batch_number} status from {prev_status} to {new_status}: {reason}",
    )

    # Safeguard 3 & 4: Cascade safe invalidation to active proposals referencing an unusable batch.
    if new_status in ("QUARANTINED", "EXPIRED", "DEPLETED"):
        active_proposals = session.execute(
            select(TransferProposal).where(
                TransferProposal.batch_id == batch.id,
                TransferProposal.status.in_(["PROPOSED", "APPROVED"]),
            )
        ).scalars().all()
        for prop in active_proposals:
            invalidate_proposal_atomically(
                session,
                proposal_id=prop.id,
                actor_name=actor_name,
                actor_role="PHARMACY_QA",
                reason=f"Source batch {batch.batch_number} marked {new_status}: {reason}",
                commit=False,
            )

    session.commit()
    session.refresh(batch)
    return batch
