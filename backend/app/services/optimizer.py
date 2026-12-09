"""Module C: Safety-Constrained SciPy MILP Redistribution Optimizer & Rejection Logger."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, UTC
import math
import uuid

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import MIN_USABLE_DAYS_ON_ARRIVAL, REFERENCE_DATE
from app.db_safeguards import record_audit_log
from app.models import (
    Facility,
    FacilityDistance,
    Medicine,
    MedicineBatch,
    ProcurementOrder,
    TransferProposal,
    TransferRejectionLog,
)
from app.services.expiry_engine import BatchExpiryAssessment, analyze_expiry_fefo
from app.services.forecaster import FacilityMedicineForecast, run_network_forecasts


@dataclass
class CandidateEdge:
    batch: MedicineBatch
    expiry_assessment: BatchExpiryAssessment
    donor_fc: FacilityMedicineForecast
    recipient_fc: FacilityMedicineForecast
    route: FacilityDistance
    edge_max_qty: int
    min_lot_qty: int
    unit_utility: float
    wastage_preventable_cap: int
    donor_safe_surplus_qty: int
    recipient_deficit_qty: int


@dataclass
class RejectionRecord:
    medicine_id: int
    candidate_donor_id: int
    target_recipient_id: int
    batch_id: int | None
    rejection_code: str
    explanation: str
    metrics_json: dict

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class OptimizationOutcome:
    run_id: str
    proposals: list[dict]
    rejections: list[dict]
    solver_status: str

    def to_dict(self) -> dict:
        return asdict(self)


def _compute_recipient_deficit(
    fc: FacilityMedicineForecast,
    inbound_pos: list[ProcurementOrder],
    reference_date: date,
) -> int:
    """Compute verified shortage quantity needed to protect patient continuity."""
    if fc.forecasted_daily_demand <= 0 or fc.stockout_risk == "LOW":
        return 0

    rate = fc.forecasted_daily_demand
    if fc.criticality_tier == "LIFE_SAVING" and fc.forecast_series:
        rate = max(rate, float(np.mean([p["upper_80"] for p in fc.forecast_series[:14]])))

    target_days = fc.supplier_lead_time_days + fc.min_safety_days
    target_stock = math.ceil(rate * target_days)

    # Credit inbound POs only if they arrive inside the target window
    inbound_within_window = sum(
        po.quantity_ordered
        for po in inbound_pos
        if (po.expected_arrival_date - reference_date).days <= fc.min_safety_days + 2
    )
    deficit = max(0, target_stock - (fc.total_available + inbound_within_window))
    return int(deficit)


def _compute_donor_reserve_and_surplus(
    fc: FacilityMedicineForecast,
    inbound_pos: list[ProcurementOrder],
    reference_date: date,
) -> tuple[int, int, int]:
    """Return (required_reserve, immediate_safety_floor, network_safe_surplus) for a donor."""
    rate = fc.forecasted_daily_demand
    if fc.criticality_tier == "LIFE_SAVING" and fc.forecast_series:
        rate = max(rate, float(np.mean([p["upper_80"] for p in fc.forecast_series[:14]])))

    horizon_days = fc.supplier_lead_time_days + fc.min_safety_days
    required_reserve = math.ceil(rate * horizon_days)
    immediate_safety = math.ceil(rate * fc.min_safety_days)

    inbound_before_horizon = sum(
        po.quantity_ordered
        for po in inbound_pos
        if (po.expected_arrival_date - reference_date).days <= horizon_days
    )
    net_reserve_needed = max(immediate_safety, required_reserve - inbound_before_horizon)
    safe_surplus = max(0, fc.total_available - net_reserve_needed)
    return net_reserve_needed, immediate_safety, safe_surplus


def optimize_redistribution(
    session: Session,
    *,
    persist: bool = True,
    actor_name: str = "MILP_OPTIMIZER",
    reference_date: date = REFERENCE_DATE,
    forecasts: list[FacilityMedicineForecast] | None = None,
    expiry_assessments: list[BatchExpiryAssessment] | None = None,
) -> OptimizationOutcome:
    """Solve safety-constrained FEFO redistribution via SciPy MILP and log all rejections."""
    run_id = f"OPT-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    if forecasts is None:
        forecasts = run_network_forecasts(session, reference_date=reference_date)
    if expiry_assessments is None:
        expiry_assessments = analyze_expiry_fefo(
            session, forecasts=forecasts, reference_date=reference_date
        )

    fc_map = {(f.facility_id, f.medicine_id): f for f in forecasts}
    exp_by_batch_id = {e.batch_id: e for e in expiry_assessments}

    facilities = {f.id: f for f in session.execute(select(Facility)).scalars().all()}
    medicines = {m.id: m for m in session.execute(select(Medicine)).scalars().all()}
    batches_all = session.execute(select(MedicineBatch)).scalars().all()
    distances = {
        (d.from_facility_id, d.to_facility_id): d
        for d in session.execute(select(FacilityDistance)).scalars().all()
    }

    open_pos_by_pair: dict[tuple[int, int], list[ProcurementOrder]] = {}
    for po in session.execute(
        select(ProcurementOrder).where(
            ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]),
            ProcurementOrder.expected_arrival_date > reference_date,
        )
    ).scalars().all():
        open_pos_by_pair.setdefault((po.facility_id, po.medicine_id), []).append(po)

    active_proposal_pairs = {
        (p.batch_id, p.to_facility_id)
        for p in session.execute(
            select(TransferProposal).where(TransferProposal.status.in_(["PROPOSED", "APPROVED"]))
        ).scalars().all()
    }

    if persist:
        # Clear unreviewed PROPOSED transfers before generating fresh optimal set (keep APPROVED/EXECUTED).
        stale_proposed = session.execute(
            select(TransferProposal).where(TransferProposal.status == "PROPOSED")
        ).scalars().all()
        for sp in stale_proposed:
            active_proposal_pairs.discard((sp.batch_id, sp.to_facility_id))
            session.delete(sp)
        session.flush()

    batches_by_med: dict[int, list[MedicineBatch]] = {}
    for b in batches_all:
        batches_by_med.setdefault(b.medicine_id, []).append(b)

    all_proposals: list[dict] = []
    all_rejections: list[RejectionRecord] = []
    solver_statuses: list[str] = []

    for med_id, med in sorted(medicines.items()):
        med_fcs = [f for f in forecasts if f.medicine_id == med_id]
        med_batches = batches_by_med.get(med_id, [])

        recipients: list[tuple[FacilityMedicineForecast, int]] = []
        for fc in med_fcs:
            deficit = _compute_recipient_deficit(
                fc, open_pos_by_pair.get((fc.facility_id, med_id), []), reference_date
            )
            if deficit > 0:
                recipients.append((fc, deficit))

        if not recipients:
            continue

        candidate_edges: list[CandidateEdge] = []
        donor_facility_caps: dict[int, int] = {}

        # Pre-compute donor reserve & safe surplus per facility for this medicine
        donor_stats: dict[int, tuple[int, int, int]] = {}
        for fc in med_fcs:
            donor_stats[fc.facility_id] = _compute_donor_reserve_and_surplus(
                fc, open_pos_by_pair.get((fc.facility_id, med_id), []), reference_date
            )

        for rec_fc, rec_deficit in recipients:
            rec_fac = facilities[rec_fc.facility_id]

            for batch in med_batches:
                if batch.facility_id == rec_fc.facility_id:
                    continue

                donor_fac = facilities[batch.facility_id]
                donor_fc = fc_map.get((batch.facility_id, med_id))
                if donor_fc is None:
                    continue

                exp_ass = exp_by_batch_id.get(batch.id)
                exp_unused = exp_ass.projected_unused_at_expiry if exp_ass else 0
                days_to_exp = (batch.expiry_date - reference_date).days

                # Gate 1: Batch status, expiry, and unreserved stock
                if batch.status != "ACTIVE" or days_to_exp <= 0:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="BATCH_EXPIRED_OR_QUARANTINED",
                            explanation=(
                                f"Rejected {batch.batch_number} at {donor_fac.name}: "
                                f"status={batch.status}, expiry={batch.expiry_date.isoformat()}."
                            ),
                            metrics_json={"status": batch.status, "days_to_expiry": days_to_exp},
                        )
                    )
                    continue

                if batch.available_qty <= 0:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="NO_AVAILABLE_STOCK",
                            explanation=(
                                f"Rejected {batch.batch_number} at {donor_fac.name}: "
                                f"0 unreserved units ({batch.quantity_on_hand} on hand, {batch.reserved_qty} reserved)."
                            ),
                            metrics_json={"on_hand": batch.quantity_on_hand, "reserved": batch.reserved_qty},
                        )
                    )
                    continue

                # Gate 2: Route & cold-chain feasibility
                route = distances.get((donor_fac.id, rec_fac.id))
                if route is None:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="NO_TRANSPORT_ROUTE",
                            explanation=f"No road logistics route from {donor_fac.name} to {rec_fac.name}.",
                            metrics_json={},
                        )
                    )
                    continue

                if med.storage_requirement == "COLD_CHAIN_2_8C" and (
                    not route.cold_chain_capable_route or not rec_fac.has_cold_storage
                ):
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="COLD_CHAIN_INCOMPATIBLE",
                            explanation=(
                                f"Rejected {donor_fac.name} -> {rec_fac.name} for cold-chain {med.generic_name}: "
                                f"route_cold_chain={route.cold_chain_capable_route}, "
                                f"recipient_cold_storage={rec_fac.has_cold_storage}."
                            ),
                            metrics_json={
                                "route_cold_chain": route.cold_chain_capable_route,
                                "recipient_cold_storage": rec_fac.has_cold_storage,
                            },
                        )
                    )
                    continue

                # Gate 3: Remaining shelf life on arrival
                transit_days = math.ceil(route.transit_hours / 24.0)
                min_req_shelf = transit_days + MIN_USABLE_DAYS_ON_ARRIVAL
                if days_to_exp < min_req_shelf:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="INSUFFICIENT_SHELF_LIFE",
                            explanation=(
                                f"Rejected {batch.batch_number}: {days_to_exp}d to expiry is below "
                                f"{min_req_shelf}d required ({transit_days}d transit + {MIN_USABLE_DAYS_ON_ARRIVAL}d margin)."
                            ),
                            metrics_json={"days_to_expiry": days_to_exp, "min_required": min_req_shelf},
                        )
                    )
                    continue

                # Gate 4: Strict donor safety stock protection
                net_reserve, imm_safety, safe_surplus = donor_stats[donor_fac.id]
                # Even for expiring batches, donor cannot drop below immediate safety buffer.
                max_above_immediate_safety = max(0, donor_fc.total_available - imm_safety)
                expiring_transferable = min(exp_unused, max_above_immediate_safety)
                donor_max_transferable = max(safe_surplus, expiring_transferable)
                batch_cap = min(batch.available_qty, donor_max_transferable)

                if batch_cap <= 0:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="DONOR_SAFETY_FLOOR_BREACH",
                            explanation=(
                                f"Rejected {donor_fac.name} ({batch.batch_number}): holds {donor_fc.total_available} "
                                f"available {med.unit}s, but requires {net_reserve} {med.unit}s to protect "
                                f"{donor_fc.supplier_lead_time_days}d lead-time + {donor_fc.min_safety_days}d safety stock."
                            ),
                            metrics_json={
                                "donor_available": donor_fc.total_available,
                                "donor_required_reserve": net_reserve,
                                "donor_immediate_safety": imm_safety,
                                "donor_dosr": donor_fc.days_of_stock_remaining,
                            },
                        )
                    )
                    continue

                # Gate 5: Recipient consumption-before-expiry & duplicate active proposal check
                usable_days_at_rec = max(0, days_to_exp - transit_days)
                rec_absorbable = int(math.floor(rec_fc.forecasted_daily_demand * usable_days_at_rec))
                if rec_absorbable <= 0:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="RECIPIENT_EXPIRY_RISK",
                            explanation=(
                                f"Rejected {batch.batch_number} -> {rec_fac.name}: recipient cannot consume "
                                f"stock within {usable_days_at_rec}d usable window before expiry."
                            ),
                            metrics_json={"usable_days_at_rec": usable_days_at_rec},
                        )
                    )
                    continue

                if (batch.id, rec_fac.id) in active_proposal_pairs:
                    all_rejections.append(
                        RejectionRecord(
                            medicine_id=med_id,
                            candidate_donor_id=donor_fac.id,
                            target_recipient_id=rec_fac.id,
                            batch_id=batch.id,
                            rejection_code="DUPLICATE_ACTIVE_PROPOSAL",
                            explanation=(
                                f"Skipped {batch.batch_number} -> {rec_fac.name}: an APPROVED/active proposal "
                                "already exists for this batch and recipient."
                            ),
                            metrics_json={},
                        )
                    )
                    continue

                edge_max = min(batch_cap, rec_deficit, rec_absorbable)
                if edge_max <= 0:
                    continue
                if rec_fc.stockout_risk == "MODERATE" and edge_max < 5:
                    continue

                donor_facility_caps[donor_fac.id] = max(
                    donor_facility_caps.get(donor_fac.id, 0), donor_max_transferable
                )

                urgency_factor = max(1.0, 15.0 - min(15.0, rec_fc.days_of_stock_remaining))
                expiry_bonus = 6.0 if exp_unused > 0 else max(0.0, (60 - min(60, days_to_exp)) / 15.0)
                unit_utility = (
                    10.0 * rec_fc.criticality_weight
                    + 3.0 * urgency_factor
                    + 5.0 * expiry_bonus
                    - 0.04 * route.distance_km
                )
                min_lot = min(10, edge_max)

                candidate_edges.append(
                    CandidateEdge(
                        batch=batch,
                        expiry_assessment=exp_ass,
                        donor_fc=donor_fc,
                        recipient_fc=rec_fc,
                        route=route,
                        edge_max_qty=edge_max,
                        min_lot_qty=min_lot,
                        unit_utility=unit_utility,
                        wastage_preventable_cap=exp_unused,
                        donor_safe_surplus_qty=donor_max_transferable,
                        recipient_deficit_qty=rec_deficit,
                    )
                )

        if not candidate_edges:
            continue

        # Solve MILP for this medicine: variables = [x_0..x_{E-1}, y_0..y_{E-1}]
        E = len(candidate_edges)
        n_vars = 2 * E
        c = np.zeros(n_vars, dtype=float)
        lb = np.zeros(n_vars, dtype=float)
        ub = np.zeros(n_vars, dtype=float)
        integrality = np.ones(n_vars, dtype=int)

        for i, edge in enumerate(candidate_edges):
            c[i] = -edge.unit_utility
            c[E + i] = 3.0  # Small fixed dispatch penalty favors consolidation
            ub[i] = float(edge.edge_max_qty)
            ub[E + i] = 1.0

        rows_A: list[np.ndarray] = []
        rows_lb: list[float] = []
        rows_ub: list[float] = []

        # 1. Batch availability cap: sum_j x_{b,j} <= batch.available_qty
        batch_indices: dict[int, list[int]] = {}
        donor_indices: dict[int, list[int]] = {}
        rec_indices: dict[int, list[int]] = {}
        for i, edge in enumerate(candidate_edges):
            batch_indices.setdefault(edge.batch.id, []).append(i)
            donor_indices.setdefault(edge.batch.facility_id, []).append(i)
            rec_indices.setdefault(edge.recipient_fc.facility_id, []).append(i)

        for b_id, idxs in batch_indices.items():
            row = np.zeros(n_vars, dtype=float)
            for idx in idxs:
                row[idx] = 1.0
            rows_A.append(row)
            rows_lb.append(0.0)
            rows_ub.append(float(candidate_edges[idxs[0]].batch.available_qty))

        # 2. Donor facility total safety stock cap: sum_{b in donor, j} x <= donor_safe_surplus
        for d_id, idxs in donor_indices.items():
            row = np.zeros(n_vars, dtype=float)
            for idx in idxs:
                row[idx] = 1.0
            rows_A.append(row)
            rows_lb.append(0.0)
            rows_ub.append(float(donor_facility_caps[d_id]))

        # 3. Recipient deficit cap: sum_b x_{b,j} <= recipient_deficit
        for r_id, idxs in rec_indices.items():
            row = np.zeros(n_vars, dtype=float)
            for idx in idxs:
                row[idx] = 1.0
            rows_A.append(row)
            rows_lb.append(0.0)
            rows_ub.append(float(candidate_edges[idxs[0]].recipient_deficit_qty))

        # 4. Linking constraints: x_i - M_i y_i <= 0 and x_i - min_lot_i y_i >= 0
        for i, edge in enumerate(candidate_edges):
            row_upper = np.zeros(n_vars, dtype=float)
            row_upper[i] = 1.0
            row_upper[E + i] = -float(edge.edge_max_qty)
            rows_A.append(row_upper)
            rows_lb.append(-np.inf)
            rows_ub.append(0.0)

            row_lower = np.zeros(n_vars, dtype=float)
            row_lower[i] = 1.0
            row_lower[E + i] = -float(edge.min_lot_qty)
            rows_A.append(row_lower)
            rows_lb.append(0.0)
            rows_ub.append(np.inf)

        constraints = LinearConstraint(np.vstack(rows_A), lb=np.asarray(rows_lb), ub=np.asarray(rows_ub))
        res = milp(c=c, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraints)
        solver_statuses.append(f"{med.sku_code}:{res.status}")

        if not res.success or res.x is None:
            continue

        # Track remaining expiring units per batch to attribute wastage prevented cleanly
        remaining_wastage_by_batch = {
            e.batch.id: e.wastage_preventable_cap for e in candidate_edges
        }

        for i, edge in enumerate(candidate_edges):
            qty = int(round(res.x[i]))
            if qty <= 0:
                continue

            donor_rate = max(0.1, edge.donor_fc.forecasted_daily_demand)
            rec_rate = max(0.1, edge.recipient_fc.forecasted_daily_demand)
            # Only non-expiring portion reduces donor's usable FEFO coverage
            wastage_saved = min(qty, remaining_wastage_by_batch.get(edge.batch.id, 0))
            remaining_wastage_by_batch[edge.batch.id] = max(
                0, remaining_wastage_by_batch.get(edge.batch.id, 0) - wastage_saved
            )
            usable_reduction = max(0, qty - wastage_saved)
            donor_dosr_after = round(
                max(0.0, edge.donor_fc.days_of_stock_remaining - (usable_reduction / donor_rate)),
                2,
            )
            rec_dosr_after = round(edge.recipient_fc.days_of_stock_remaining + (qty / rec_rate), 2)

            feasibility_score = round(
                min(
                    99.5,
                    70.0
                    + (12.0 if wastage_saved > 0 else 4.0)
                    + max(0.0, 15.0 - edge.route.transit_hours * 3.0),
                ),
                1,
            )
            priority_score = round(edge.unit_utility * 2.0, 2)

            donor_fac = facilities[edge.batch.facility_id]
            rec_fac = facilities[edge.recipient_fc.facility_id]
            net_reserve, imm_safety, _ = donor_stats[donor_fac.id]

            med_rejections = [
                r.to_dict()
                for r in all_rejections
                if r.medicine_id == med_id and r.target_recipient_id == rec_fac.id
            ]

            explanation_payload = {
                "why_shortage": (
                    f"{rec_fac.name} holds {edge.recipient_fc.total_available} {med.unit}s of {med.generic_name} "
                    f"({edge.recipient_fc.days_of_stock_remaining:.1f}d supply) vs. {edge.recipient_fc.supplier_lead_time_days}d "
                    f"supplier lead time ({edge.recipient_fc.criticality_tier} tier)."
                ),
                "why_transfer": (
                    f"{donor_fac.name} holds {edge.donor_fc.total_available} {med.unit}s including batch "
                    f"{edge.batch.batch_number} (expiring in {(edge.batch.expiry_date - reference_date).days}d). "
                    f"Transferring {qty} {med.unit}s takes {edge.route.transit_hours}h ({edge.route.distance_km} km), "
                    f"raises recipient coverage from {edge.recipient_fc.days_of_stock_remaining:.1f}d to {rec_dosr_after:.1f}d, "
                    f"and rescues {wastage_saved} expiring {med.unit}s."
                ),
                "donor_safety_check": (
                    f"Donor retains {edge.donor_fc.total_available - qty} {med.unit}s (~{donor_dosr_after:.1f}d), "
                    f"respecting immediate safety floor ({imm_safety} {med.unit}s) and reserve ({net_reserve} {med.unit}s)."
                ),
                "rejected_candidates": med_rejections,
            }

            prop_code = f"TP-{med.sku_code.replace('-', '')}-{donor_fac.id}to{rec_fac.id}-B{edge.batch.id}"

            prop_dict = {
                "proposal_code": prop_code,
                "from_facility_id": donor_fac.id,
                "from_facility_name": donor_fac.name,
                "to_facility_id": rec_fac.id,
                "to_facility_name": rec_fac.name,
                "medicine_id": med.id,
                "sku_code": med.sku_code,
                "medicine_name": med.generic_name,
                "unit": med.unit,
                "criticality_tier": edge.recipient_fc.criticality_tier,
                "batch_id": edge.batch.id,
                "batch_number": edge.batch.batch_number,
                "batch_expiry_date": edge.batch.expiry_date.isoformat(),
                "proposed_qty": qty,
                "feasibility_score": feasibility_score,
                "priority_score": priority_score,
                "status": "PROPOSED",
                "donor_dosr_before": edge.donor_fc.days_of_stock_remaining,
                "donor_dosr_after": donor_dosr_after,
                "recipient_dosr_before": edge.recipient_fc.days_of_stock_remaining,
                "recipient_dosr_after": rec_dosr_after,
                "transit_hours": edge.route.transit_hours,
                "distance_km": edge.route.distance_km,
                "wastage_prevented_units": wastage_saved,
                "explanation_json": explanation_payload,
            }

            if persist:
                db_prop = TransferProposal(
                    proposal_code=prop_code,
                    from_facility_id=donor_fac.id,
                    to_facility_id=rec_fac.id,
                    medicine_id=med.id,
                    batch_id=edge.batch.id,
                    proposed_qty=qty,
                    feasibility_score=feasibility_score,
                    priority_score=priority_score,
                    status="PROPOSED",
                    donor_dosr_before=edge.donor_fc.days_of_stock_remaining,
                    donor_dosr_after=donor_dosr_after,
                    recipient_dosr_before=edge.recipient_fc.days_of_stock_remaining,
                    recipient_dosr_after=rec_dosr_after,
                    transit_hours=edge.route.transit_hours,
                    wastage_prevented_units=wastage_saved,
                    explanation_json=explanation_payload,
                )
                session.add(db_prop)
                session.flush()
                prop_dict["id"] = db_prop.id

            all_proposals.append(prop_dict)

    if persist:
        for rej in all_rejections:
            session.add(
                TransferRejectionLog(
                    run_id=run_id,
                    medicine_id=rej.medicine_id,
                    candidate_donor_id=rej.candidate_donor_id,
                    target_recipient_id=rej.target_recipient_id,
                    batch_id=rej.batch_id,
                    rejection_code=rej.rejection_code,
                    explanation=rej.explanation,
                    metrics_json=rej.metrics_json,
                )
            )
        record_audit_log(
            session,
            actor_name=actor_name,
            actor_role="OPTIMIZATION_ENGINE",
            action_type="GENERATE_PROPOSALS",
            entity_type="OPTIMIZATION_RUN",
            entity_id=0,
            new_state={
                "run_id": run_id,
                "proposals_generated": len(all_proposals),
                "rejections_logged": len(all_rejections),
            },
            summary=(
                f"MILP optimization run {run_id} generated {len(all_proposals)} transfer proposals "
                f"and logged {len(all_rejections)} safety/feasibility rejections."
            ),
        )
        session.commit()

    all_proposals.sort(key=lambda p: (-p["priority_score"], -p["wastage_prevented_units"]))
    return OptimizationOutcome(
        run_id=run_id,
        proposals=all_proposals,
        rejections=[r.to_dict() for r in all_rejections],
        solver_status=",".join(solver_statuses) if solver_statuses else "NO_DEFICITS",
    )
