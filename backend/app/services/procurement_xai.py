"""Module E: Net-Deficit Procurement Intelligence & Explainable AI Decision Cards."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.models import Facility, Medicine, ProcurementOrder, Supplier
from app.services.digital_twin import SIMULATION_DISCLAIMER, compare_shortage_counterfactuals
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecaster import FacilityMedicineForecast, run_network_forecasts
from app.services.optimizer import OptimizationOutcome, optimize_redistribution


@dataclass
class ProcurementRecommendation:
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    unit: str
    criticality_tier: str
    stockout_risk: str
    supplier_id: int
    supplier_name: str
    supplier_lead_time_days: int
    current_available_qty: int
    open_po_qty: int
    planned_inbound_transfer_qty: int
    forecasted_daily_demand: float
    target_horizon_days: int
    net_deficit_qty: int
    recommended_order_qty: int
    estimated_cost_usd: float
    order_by_date: str
    expected_arrival_date: str
    urgency: str
    ai_rationale: str
    impact_of_no_action: dict

    def to_dict(self) -> dict:
        return asdict(self)


def _select_best_supplier(
    suppliers: list[Supplier],
    storage_requirement: str,
) -> Supplier:
    compatible = [
        s for s in suppliers
        if storage_requirement != "COLD_CHAIN_2_8C" or s.supports_cold_chain
    ]
    pool = compatible or suppliers
    # Balance shortest lead time and highest reliability
    return min(pool, key=lambda s: (s.base_lead_time_days, -s.reliability_score))


def generate_procurement_recommendations(
    session: Session,
    *,
    forecasts: list[FacilityMedicineForecast] | None = None,
    optimization: OptimizationOutcome | None = None,
    reference_date: date = REFERENCE_DATE,
) -> list[ProcurementRecommendation]:
    """Compute net-deficit supplier purchase recommendations after accounting for transfers and open POs."""
    if forecasts is None:
        forecasts = run_network_forecasts(session, reference_date=reference_date)
    if optimization is None:
        exp = analyze_expiry_fefo(session, forecasts=forecasts, reference_date=reference_date)
        optimization = optimize_redistribution(
            session, persist=False, reference_date=reference_date, forecasts=forecasts, expiry_assessments=exp
        )

    suppliers = session.execute(select(Supplier)).scalars().all()
    medicines = {m.id: m for m in session.execute(select(Medicine)).scalars().all()}
    open_pos = session.execute(
        select(ProcurementOrder).where(
            ProcurementOrder.status.in_(["PROPOSED", "APPROVED", "IN_TRANSIT"]),
            ProcurementOrder.expected_arrival_date >= reference_date,
        )
    ).scalars().all()

    open_po_qty_map: dict[tuple[int, int], int] = {}
    for po in open_pos:
        key = (po.facility_id, po.medicine_id)
        open_po_qty_map[key] = open_po_qty_map.get(key, 0) + po.quantity_ordered

    inbound_transfer_map: dict[tuple[int, int], int] = {}
    for prop in optimization.proposals:
        key = (prop["to_facility_id"], prop["medicine_id"])
        inbound_transfer_map[key] = inbound_transfer_map.get(key, 0) + prop["proposed_qty"]

    recommendations: list[ProcurementRecommendation] = []

    for fc in forecasts:
        if fc.forecasted_daily_demand <= 0:
            continue

        med = medicines[fc.medicine_id]
        supplier = _select_best_supplier(suppliers, med.storage_requirement)
        lead_time = supplier.base_lead_time_days
        target_days = fc.reorder_point_days + lead_time
        target_stock = math.ceil(fc.forecasted_daily_demand * target_days)

        open_qty = open_po_qty_map.get((fc.facility_id, fc.medicine_id), 0)
        transfer_qty = inbound_transfer_map.get((fc.facility_id, fc.medicine_id), 0)
        effective_supply = fc.total_available + open_qty + transfer_qty

        trigger_threshold = math.ceil(
            fc.forecasted_daily_demand * (fc.min_safety_days + lead_time)
        )
        if effective_supply >= trigger_threshold and fc.stockout_risk == "LOW":
            continue

        net_deficit = max(0, target_stock - effective_supply)
        if net_deficit <= 0:
            continue

        order_qty = max(supplier.min_order_qty, net_deficit)
        if fc.stockout_risk == "CRITICAL" or fc.days_of_stock_remaining <= lead_time:
            urgency = "IMMEDIATE"
        elif fc.stockout_risk == "HIGH":
            urgency = "HIGH"
        else:
            urgency = "ROUTINE"

        if fc.predicted_stockout_date:
            so_date = date.fromisoformat(fc.predicted_stockout_date)
            order_by = max(reference_date, so_date - timedelta(days=lead_time))
        else:
            order_by = reference_date + timedelta(days=max(0, int(fc.days_of_stock_remaining) - lead_time))

        expected_arrival = reference_date + timedelta(days=lead_time)
        unmet_14d_if_no_action = max(
            0, math.ceil(fc.forecasted_daily_demand * 14) - (fc.total_available + open_qty)
        )

        rationale = (
            f"{fc.facility_name} needs {target_stock} {fc.unit}s of {fc.medicine_name} to cover "
            f"{target_days}d (reorder policy + {lead_time}d lead time). Effective supply is {effective_supply} "
            f"({fc.total_available} available + {open_qty} open PO + {transfer_qty} lateral rescue), "
            f"leaving a net deficit of {net_deficit} {fc.unit}s ({fc.criticality_tier} tier)."
        )

        recommendations.append(
            ProcurementRecommendation(
                facility_id=fc.facility_id,
                facility_code=fc.facility_code,
                facility_name=fc.facility_name,
                medicine_id=fc.medicine_id,
                sku_code=fc.sku_code,
                medicine_name=fc.medicine_name,
                unit=fc.unit,
                criticality_tier=fc.criticality_tier,
                stockout_risk=fc.stockout_risk,
                supplier_id=supplier.id,
                supplier_name=supplier.name,
                supplier_lead_time_days=lead_time,
                current_available_qty=fc.total_available,
                open_po_qty=open_qty,
                planned_inbound_transfer_qty=transfer_qty,
                forecasted_daily_demand=fc.forecasted_daily_demand,
                target_horizon_days=target_days,
                net_deficit_qty=net_deficit,
                recommended_order_qty=order_qty,
                estimated_cost_usd=round(order_qty * med.unit_cost_usd, 2),
                order_by_date=order_by.isoformat(),
                expected_arrival_date=expected_arrival.isoformat(),
                urgency=urgency,
                ai_rationale=rationale,
                impact_of_no_action={
                    "is_simulated_estimate": True,
                    "estimated_14d_unmet_units_without_po_or_rescue": unmet_14d_if_no_action,
                    "predicted_stockout_date": fc.predicted_stockout_date,
                },
            )
        )

    urgency_rank = {"IMMEDIATE": 0, "HIGH": 1, "ROUTINE": 2}
    recommendations.sort(
        key=lambda r: (urgency_rank[r.urgency], -r.net_deficit_qty, r.facility_id)
    )
    return recommendations


def build_xai_decision_cards(
    session: Session,
    *,
    reference_date: date = REFERENCE_DATE,
) -> list[dict]:
    """Assemble unified causal Explainable AI decision cards for every major shortage."""
    forecasts = run_network_forecasts(session, reference_date=reference_date)
    expiry = analyze_expiry_fefo(session, forecasts=forecasts, reference_date=reference_date)
    opt = optimize_redistribution(
        session, persist=False, reference_date=reference_date, forecasts=forecasts, expiry_assessments=expiry
    )
    proc_recs = generate_procurement_recommendations(
        session, forecasts=forecasts, optimization=opt, reference_date=reference_date
    )
    counterfactuals = compare_shortage_counterfactuals(session, reference_date=reference_date)

    facilities = {f.id: f.name for f in session.execute(select(Facility)).scalars().all()}
    cf_map = {(c["facility_id"], c["medicine_id"]): c for c in counterfactuals}
    proc_map = {(p.facility_id, p.medicine_id): p for p in proc_recs}

    cards: list[dict] = []
    for fc in forecasts:
        if fc.stockout_risk not in ("CRITICAL", "HIGH"):
            continue

        key = (fc.facility_id, fc.medicine_id)
        transfers = [
            p for p in opt.proposals if p["to_facility_id"] == fc.facility_id and p["medicine_id"] == fc.medicine_id
        ]
        rejections = [
            {
                **r,
                "candidate_donor_name": facilities.get(r["candidate_donor_id"], f"Facility {r['candidate_donor_id']}"),
            }
            for r in opt.rejections
            if r["target_recipient_id"] == fc.facility_id and r["medicine_id"] == fc.medicine_id
        ]
        po_rec = proc_map.get(key)
        cf = cf_map.get(key)

        if transfers:
            top_tr = transfers[0]
            why_transfer = top_tr["explanation_json"]["why_transfer"]
        else:
            why_transfer = (
                "No lateral redistribution transfer proposed because no candidate donor passed all five "
                "safety, expiry, and cold-chain feasibility gates."
            )

        if po_rec:
            why_procurement = po_rec.ai_rationale
        else:
            why_procurement = "Existing open POs and/or lateral transfers cover the immediate replenishment horizon."

        if cf:
            no_act = cf["arms"]["no_intervention"]
            rescue = cf["arms"]["ai_redistribution"]
            inaction_impact = (
                f"Simulated Estimate: Without intervention over 30 days, {fc.facility_name} faces "
                f"{no_act['stockout_events']} stockout day-events and {no_act['unmet_demand_units']} unmet {fc.unit}s "
                f"(plus {no_act['estimated_wastage_units']} expiring units). AI redistribution reduces this to "
                f"{rescue['stockout_events']} stockout day-events and {rescue['unmet_demand_units']} unmet {fc.unit}s."
            )
        else:
            inaction_impact = "Simulated Estimate: Stockout projected prior to replenishment."

        cards.append(
            {
                "facility_id": fc.facility_id,
                "facility_name": fc.facility_name,
                "medicine_id": fc.medicine_id,
                "sku_code": fc.sku_code,
                "medicine_name": fc.medicine_name,
                "criticality_tier": fc.criticality_tier,
                "stockout_risk": fc.stockout_risk,
                "priority_score": fc.priority_score,
                "forecast_evaluation": {
                    "selected_model": fc.selected_model,
                    "model_mae": fc.model_mae,
                    "model_rmse": fc.model_rmse,
                    "baseline_mae": fc.baseline_mae,
                    "baseline_rmse": fc.baseline_rmse,
                    "mae_vs_baseline_pct": fc.mae_vs_baseline_pct,
                },
                "why_shortage_predicted": (
                    f"{fc.facility_name} consumes ~{fc.forecasted_daily_demand} {fc.unit}s/day "
                    f"({fc.selected_model}, backtest MAE={fc.model_mae}, RMSE={fc.model_rmse}). "
                    f"With {fc.total_available} available {fc.unit}s, stock depletes in {fc.days_of_stock_remaining}d "
                    f"(predicted stockout: {fc.predicted_stockout_date or 'N/A'}), while supplier lead time is "
                    f"{fc.supplier_lead_time_days}d"
                    + (
                        f" and open PO arrives {fc.earliest_po_arrival_date}."
                        if fc.earliest_po_arrival_date
                        else " with no open PO in transit."
                    )
                ),
                "why_transfer_recommended": why_transfer,
                "why_donors_rejected": rejections,
                "why_procurement_necessary": why_procurement,
                "estimated_impact_of_no_action": inaction_impact,
                "is_simulated_estimate": True,
                "disclaimer": SIMULATION_DISCLAIMER,
                "recommended_transfers": transfers,
                "recommended_procurement": po_rec.to_dict() if po_rec else None,
                "counterfactual_summary": cf,
            }
        )

    return cards
