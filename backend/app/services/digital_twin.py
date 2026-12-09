"""Module D: Healthcare Supply Chain Digital Twin & 3-Arm Counterfactual Decision Engine."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import math
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.models import Facility, Medicine, MedicineBatch, ProcurementOrder
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecaster import FacilityMedicineForecast, run_network_forecasts
from app.services.optimizer import optimize_redistribution

ShockType = Literal[
    "NONE",
    "SUPPLIER_DELAY",
    "DEMAND_SURGE",
    "SUDDEN_SHORTAGE",
    "BATCH_EXPIRY",
    "FACILITY_DISRUPTION",
]

SIMULATION_DISCLAIMER = (
    "Simulated Estimate — deterministic counterfactual projection over synthetic network data; "
    "not a proven real-world clinical or financial outcome."
)


@dataclass
class TwinShockConfig:
    scenario_type: ShockType = "NONE"
    horizon_days: int = 30
    target_facility_id: int | None = None
    target_medicine_id: int | None = None
    delay_days: int = 7
    demand_multiplier: float = 1.8
    shortage_loss_pct: float = 0.60
    accelerated_expiry_days: int = 3
    disruption_days: int = 12
    shock_start_day: int = 1
    shock_end_day: int = 14


@dataclass
class ArmOutcome:
    arm_name: str
    label: str
    is_simulated_estimate: bool
    stockout_events: int
    affected_facility_medicines: int
    unmet_demand_units: float
    estimated_wastage_units: int
    supply_response_time_hours: float | None
    daily_trajectory: list[dict]
    facility_breakdown: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def _run_arm_simulation(
    *,
    arm_name: str,
    label: str,
    horizon_days: int,
    reference_date: date,
    facilities: dict[int, Facility],
    medicines: dict[int, Medicine],
    forecasts_by_pair: dict[tuple[int, int], FacilityMedicineForecast],
    initial_batches: list[dict],
    committed_pos: list[dict],
    transfers: list[dict],
    new_pos: list[dict],
    shock: TwinShockConfig,
) -> ArmOutcome:
    """Deterministic day-by-day FEFO state simulation for one intervention arm."""
    # Deep-copy mutable batch pools per (facility_id, medicine_id)
    pools: dict[tuple[int, int], list[dict]] = {}
    for b in initial_batches:
        key = (b["facility_id"], b["medicine_id"])
        pools.setdefault(key, []).append(
            {
                "qty": float(b["qty"]),
                "expiry_day": b["expiry_day"],
                "batch_id": b["batch_id"],
            }
        )

    # Apply SUDDEN_SHORTAGE or BATCH_EXPIRY shocks on Day 1
    if shock.scenario_type == "SUDDEN_SHORTAGE":
        for (f_id, m_id), plist in pools.items():
            if shock.target_facility_id and f_id != shock.target_facility_id:
                continue
            if shock.target_medicine_id and m_id != shock.target_medicine_id:
                continue
            for item in plist:
                item["qty"] = round(item["qty"] * max(0.0, 1.0 - shock.shortage_loss_pct), 2)

    elif shock.scenario_type == "BATCH_EXPIRY":
        for (f_id, m_id), plist in pools.items():
            if shock.target_facility_id and f_id != shock.target_facility_id:
                continue
            if shock.target_medicine_id and m_id != shock.target_medicine_id:
                continue
            if plist:
                # Target largest active batch at affected facility
                largest = max(plist, key=lambda x: x["qty"])
                largest["expiry_day"] = min(largest["expiry_day"], shock.accelerated_expiry_days)

    # Deduct outbound lateral transfers from donor pools on Day 1 and schedule arrivals
    scheduled_arrivals: dict[int, list[dict]] = {}
    for tr in transfers:
        d_key = (tr["from_facility_id"], tr["medicine_id"])
        d_pool = pools.get(d_key, [])
        rem = float(tr["qty"])
        # Match donor batch if present, else FEFO
        ordered = sorted(
            d_pool,
            key=lambda x: (0 if x["batch_id"] == tr["batch_id"] else 1, x["expiry_day"]),
        )
        for item in ordered:
            if rem <= 0:
                break
            take = min(item["qty"], rem)
            item["qty"] -= take
            rem -= take
        transferred = float(tr["qty"]) - rem
        if transferred > 0:
            arr_day = max(1, int(math.ceil(tr["transit_hours"] / 24.0)))
            scheduled_arrivals.setdefault(arr_day, []).append(
                {
                    "facility_id": tr["to_facility_id"],
                    "medicine_id": tr["medicine_id"],
                    "qty": transferred,
                    "expiry_day": tr["expiry_day"],
                    "batch_id": tr["batch_id"],
                }
            )

    # Schedule committed POs and new POs (applying SUPPLIER_DELAY & FACILITY_DISRUPTION shocks)
    for po in committed_pos + new_pos:
        arr_day = po["arrival_day"]
        if shock.scenario_type == "SUPPLIER_DELAY":
            if (not shock.target_facility_id or po["facility_id"] == shock.target_facility_id) and (
                not shock.target_medicine_id or po["medicine_id"] == shock.target_medicine_id
            ):
                arr_day += shock.delay_days
        elif shock.scenario_type == "FACILITY_DISRUPTION":
            if not shock.target_facility_id or po["facility_id"] == shock.target_facility_id:
                if arr_day <= shock.disruption_days:
                    arr_day = shock.disruption_days + 1

        scheduled_arrivals.setdefault(arr_day, []).append(
            {
                "facility_id": po["facility_id"],
                "medicine_id": po["medicine_id"],
                "qty": float(po["qty"]),
                "expiry_day": arr_day + 180,
                "batch_id": -1,
            }
        )

    stockout_events = 0
    unmet_demand = 0.0
    wastage_units = 0
    affected_pairs: set[tuple[int, int]] = set()
    facility_stats: dict[int, dict] = {
        fid: {
            "facility_id": fid,
            "facility_name": fac.name,
            "stockout_events": 0,
            "unmet_demand_units": 0.0,
            "wastage_units": 0,
        }
        for fid, fac in facilities.items()
    }
    daily_trajectory: list[dict] = []

    for day in range(1, horizon_days + 1):
        # 1. Process arrivals on this day
        for arr in scheduled_arrivals.get(day, []):
            key = (arr["facility_id"], arr["medicine_id"])
            pools.setdefault(key, []).append(
                {"qty": arr["qty"], "expiry_day": arr["expiry_day"], "batch_id": arr["batch_id"]}
            )

        day_stockouts = 0
        day_unmet = 0.0
        day_wastage = 0
        day_total_stock = 0.0

        # 2. Expire & consume FEFO per (facility, medicine)
        for (f_id, m_id), fc in forecasts_by_pair.items():
            plist = pools.setdefault((f_id, m_id), [])
            plist.sort(key=lambda x: x["expiry_day"])

            # Expire batches whose expiry_day < day
            for item in plist:
                if item["qty"] > 0 and item["expiry_day"] < day:
                    expired_q = int(round(item["qty"]))
                    wastage_units += expired_q
                    day_wastage += expired_q
                    facility_stats[f_id]["wastage_units"] += expired_q
                    item["qty"] = 0.0

            demand = fc.forecasted_daily_demand
            if (
                shock.scenario_type == "DEMAND_SURGE"
                and shock.shock_start_day <= day <= shock.shock_end_day
                and (not shock.target_facility_id or f_id == shock.target_facility_id)
                and (not shock.target_medicine_id or m_id == shock.target_medicine_id)
            ):
                demand *= shock.demand_multiplier

            if demand > 0:
                rem_need = demand
                for item in plist:
                    if item["qty"] <= 0 or rem_need <= 0:
                        continue
                    used = min(item["qty"], rem_need)
                    item["qty"] -= used
                    rem_need -= used

                if rem_need > 0.25:
                    stockout_events += 1
                    day_stockouts += 1
                    unmet_demand += rem_need
                    day_unmet += rem_need
                    affected_pairs.add((f_id, m_id))
                    facility_stats[f_id]["stockout_events"] += 1
                    facility_stats[f_id]["unmet_demand_units"] = round(
                        facility_stats[f_id]["unmet_demand_units"] + rem_need, 1
                    )

            day_total_stock += sum(item["qty"] for item in plist)

        daily_trajectory.append(
            {
                "day": day,
                "date": (reference_date + timedelta(days=day)).isoformat(),
                "total_network_stock": round(day_total_stock, 1),
                "stockout_events": day_stockouts,
                "unmet_demand_units": round(day_unmet, 1),
                "wastage_units": day_wastage,
            }
        )

    # Response time estimation
    if arm_name == "AI_REDISTRIBUTION" and transfers:
        resp_hours = round(sum(t["transit_hours"] for t in transfers) / len(transfers), 2)
    elif arm_name == "PROCUREMENT_INTERVENTION" and new_pos:
        avg_days = sum(p["effective_lead_days"] for p in new_pos) / len(new_pos)
        resp_hours = round(avg_days * 24.0, 1)
    else:
        resp_hours = None

    return ArmOutcome(
        arm_name=arm_name,
        label=label,
        is_simulated_estimate=True,
        stockout_events=stockout_events,
        affected_facility_medicines=len(affected_pairs),
        unmet_demand_units=round(unmet_demand, 1),
        estimated_wastage_units=wastage_units,
        supply_response_time_hours=resp_hours,
        daily_trajectory=daily_trajectory,
        facility_breakdown=list(facility_stats.values()),
    )


def simulate_digital_twin(
    session: Session,
    shock: TwinShockConfig | None = None,
    *,
    reference_date: date = REFERENCE_DATE,
    forecasts: list[FacilityMedicineForecast] | None = None,
) -> dict:
    """Run 3-arm counterfactual Digital Twin simulation without mutating SQLite."""
    shock = shock or TwinShockConfig()
    if forecasts is None:
        forecasts = run_network_forecasts(
            session, horizon_days=shock.horizon_days, reference_date=reference_date
        )
    expiry_assessments = analyze_expiry_fefo(
        session, forecasts=forecasts, reference_date=reference_date
    )
    opt = optimize_redistribution(
        session,
        persist=False,
        reference_date=reference_date,
        forecasts=forecasts,
        expiry_assessments=expiry_assessments,
    )

    facilities = {f.id: f for f in session.execute(select(Facility)).scalars().all()}
    medicines = {m.id: m for m in session.execute(select(Medicine)).scalars().all()}
    batches = session.execute(select(MedicineBatch)).scalars().all()
    open_pos = session.execute(
        select(ProcurementOrder).where(
            ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]),
            ProcurementOrder.expected_arrival_date > reference_date,
        )
    ).scalars().all()

    forecasts_by_pair = {(f.facility_id, f.medicine_id): f for f in forecasts}

    initial_batches = [
        {
            "batch_id": b.id,
            "facility_id": b.facility_id,
            "medicine_id": b.medicine_id,
            "qty": b.available_qty,
            "expiry_day": (b.expiry_date - reference_date).days,
        }
        for b in batches
        if b.status == "ACTIVE" and b.expiry_date > reference_date and b.available_qty > 0
    ]

    committed_pos = [
        {
            "facility_id": po.facility_id,
            "medicine_id": po.medicine_id,
            "qty": po.quantity_ordered,
            "arrival_day": max(1, (po.expected_arrival_date - reference_date).days),
            "effective_lead_days": max(1, (po.expected_arrival_date - reference_date).days),
        }
        for po in open_pos
    ]

    batch_expiry_lookup = {b.id: (b.expiry_date - reference_date).days for b in batches}
    transfers = [
        {
            "from_facility_id": p["from_facility_id"],
            "to_facility_id": p["to_facility_id"],
            "medicine_id": p["medicine_id"],
            "batch_id": p["batch_id"],
            "qty": p["proposed_qty"],
            "transit_hours": p["transit_hours"],
            "expiry_day": batch_expiry_lookup[p["batch_id"]],
        }
        for p in opt.proposals
    ]

    # Build Procurement Intervention orders for all non-LOW risk facility-medicine pairs
    new_pos = []
    for fc in forecasts:
        if fc.stockout_risk in ("CRITICAL", "HIGH", "MODERATE") and fc.forecasted_daily_demand > 0:
            order_qty = max(25, math.ceil(fc.forecasted_daily_demand * (fc.supplier_lead_time_days + 14)))
            eff_days = fc.supplier_lead_time_days
            if shock.scenario_type == "SUPPLIER_DELAY" and (
                not shock.target_facility_id or fc.facility_id == shock.target_facility_id
            ):
                eff_days += shock.delay_days
            elif shock.scenario_type == "FACILITY_DISRUPTION" and (
                not shock.target_facility_id or fc.facility_id == shock.target_facility_id
            ):
                eff_days = max(eff_days, shock.disruption_days + 1)

            new_pos.append(
                {
                    "facility_id": fc.facility_id,
                    "medicine_id": fc.medicine_id,
                    "qty": order_qty,
                    "arrival_day": 1 + fc.supplier_lead_time_days,
                    "effective_lead_days": eff_days,
                }
            )

    common_kwargs = dict(
        horizon_days=shock.horizon_days,
        reference_date=reference_date,
        facilities=facilities,
        medicines=medicines,
        forecasts_by_pair=forecasts_by_pair,
        initial_batches=initial_batches,
        committed_pos=committed_pos,
        shock=shock,
    )

    arm_none = _run_arm_simulation(
        arm_name="NO_INTERVENTION",
        label="No Intervention (Passive Baseline)",
        transfers=[],
        new_pos=[],
        **common_kwargs,
    )
    arm_rescue = _run_arm_simulation(
        arm_name="AI_REDISTRIBUTION",
        label="AI-Recommended Redistribution",
        transfers=transfers,
        new_pos=[],
        **common_kwargs,
    )
    arm_proc = _run_arm_simulation(
        arm_name="PROCUREMENT_INTERVENTION",
        label="Procurement Intervention",
        transfers=[],
        new_pos=new_pos,
        **common_kwargs,
    )

    return {
        "is_simulated_estimate": True,
        "disclaimer": SIMULATION_DISCLAIMER,
        "shock_config": asdict(shock),
        "arms": {
            "no_intervention": arm_none.to_dict(),
            "ai_redistribution": arm_rescue.to_dict(),
            "procurement_intervention": arm_proc.to_dict(),
        },
        "impact_deltas": {
            "is_simulated_estimate": True,
            "stockout_events_prevented_by_rescue": arm_none.stockout_events - arm_rescue.stockout_events,
            "stockout_events_prevented_by_procurement": arm_none.stockout_events - arm_proc.stockout_events,
            "wastage_avoided_by_rescue_units": arm_none.estimated_wastage_units - arm_rescue.estimated_wastage_units,
            "unmet_demand_reduced_by_rescue": round(
                arm_none.unmet_demand_units - arm_rescue.unmet_demand_units, 1
            ),
            "rescue_response_hours": arm_rescue.supply_response_time_hours,
            "procurement_response_hours": arm_proc.supply_response_time_hours,
        },
    }


def compare_shortage_counterfactuals(
    session: Session,
    *,
    horizon_days: int = 30,
    reference_date: date = REFERENCE_DATE,
) -> list[dict]:
    """Generate per-shortage 3-arm counterfactual comparisons for every major shortage."""
    forecasts = run_network_forecasts(session, horizon_days=horizon_days, reference_date=reference_date)
    expiry_assessments = analyze_expiry_fefo(session, forecasts=forecasts, reference_date=reference_date)
    opt = optimize_redistribution(
        session,
        persist=False,
        reference_date=reference_date,
        forecasts=forecasts,
        expiry_assessments=expiry_assessments,
    )

    facilities = {f.id: f for f in session.execute(select(Facility)).scalars().all()}
    medicines = {m.id: m for m in session.execute(select(Medicine)).scalars().all()}
    batches = session.execute(select(MedicineBatch)).scalars().all()
    open_pos = session.execute(
        select(ProcurementOrder).where(
            ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]),
            ProcurementOrder.expected_arrival_date > reference_date,
        )
    ).scalars().all()

    major_shortages = [f for f in forecasts if f.stockout_risk in ("CRITICAL", "HIGH")]
    batch_expiry_lookup = {b.id: (b.expiry_date - reference_date).days for b in batches}
    exp_unused_lookup = {e.batch_id: e.projected_unused_at_expiry for e in expiry_assessments}

    comparisons: list[dict] = []
    for fc in major_shortages:
        pair_key = (fc.facility_id, fc.medicine_id)
        pair_fc = {pair_key: fc}
        pair_batches = [
            {
                "batch_id": b.id,
                "facility_id": b.facility_id,
                "medicine_id": b.medicine_id,
                "qty": b.available_qty,
                "expiry_day": (b.expiry_date - reference_date).days,
            }
            for b in batches
            if b.medicine_id == fc.medicine_id
            and b.status == "ACTIVE"
            and b.expiry_date > reference_date
            and b.available_qty > 0
        ]
        pair_pos = [
            {
                "facility_id": po.facility_id,
                "medicine_id": po.medicine_id,
                "qty": po.quantity_ordered,
                "arrival_day": max(1, (po.expected_arrival_date - reference_date).days),
                "effective_lead_days": max(1, (po.expected_arrival_date - reference_date).days),
            }
            for po in open_pos
            if po.facility_id == fc.facility_id and po.medicine_id == fc.medicine_id
        ]
        pair_transfers = [
            {
                "from_facility_id": p["from_facility_id"],
                "to_facility_id": p["to_facility_id"],
                "medicine_id": p["medicine_id"],
                "batch_id": p["batch_id"],
                "qty": p["proposed_qty"],
                "transit_hours": p["transit_hours"],
                "expiry_day": batch_expiry_lookup[p["batch_id"]],
            }
            for p in opt.proposals
            if p["to_facility_id"] == fc.facility_id and p["medicine_id"] == fc.medicine_id
        ]
        new_po = [
            {
                "facility_id": fc.facility_id,
                "medicine_id": fc.medicine_id,
                "qty": max(25, math.ceil(fc.forecasted_daily_demand * (fc.supplier_lead_time_days + 14))),
                "arrival_day": 1 + fc.supplier_lead_time_days,
                "effective_lead_days": fc.supplier_lead_time_days,
            }
        ]
        no_shock = TwinShockConfig(scenario_type="NONE", horizon_days=horizon_days)
        common = dict(
            horizon_days=horizon_days,
            reference_date=reference_date,
            facilities={fc.facility_id: facilities[fc.facility_id]},
            medicines={fc.medicine_id: medicines[fc.medicine_id]},
            forecasts_by_pair=pair_fc,
            initial_batches=pair_batches,
            committed_pos=pair_pos,
            shock=no_shock,
        )

        # Include donor expiry in wastage check when comparing transfer vs no-action
        arm_none = _run_arm_simulation(
            arm_name="NO_INTERVENTION",
            label="No Intervention",
            transfers=[],
            new_pos=[],
            **common,
        )
        arm_rescue = _run_arm_simulation(
            arm_name="AI_REDISTRIBUTION",
            label="AI-Recommended Redistribution",
            transfers=pair_transfers,
            new_pos=[],
            **common,
        )
        arm_proc = _run_arm_simulation(
            arm_name="PROCUREMENT_INTERVENTION",
            label="Procurement Intervention",
            transfers=[],
            new_pos=new_po,
            **common,
        )

        wastage_saved_by_transfer = sum(
            min(t["qty"], exp_unused_lookup.get(t["batch_id"], 0)) for t in pair_transfers
        )

        comparisons.append(
            {
                "facility_id": fc.facility_id,
                "facility_name": fc.facility_name,
                "medicine_id": fc.medicine_id,
                "sku_code": fc.sku_code,
                "medicine_name": fc.medicine_name,
                "criticality_tier": fc.criticality_tier,
                "stockout_risk": fc.stockout_risk,
                "days_of_stock_remaining": fc.days_of_stock_remaining,
                "is_simulated_estimate": True,
                "disclaimer": SIMULATION_DISCLAIMER,
                "arms": {
                    "no_intervention": {
                        "stockout_events": arm_none.stockout_events,
                        "unmet_demand_units": arm_none.unmet_demand_units,
                        "estimated_wastage_units": arm_none.estimated_wastage_units + wastage_saved_by_transfer,
                        "supply_response_time_hours": None,
                    },
                    "ai_redistribution": {
                        "stockout_events": arm_rescue.stockout_events,
                        "unmet_demand_units": arm_rescue.unmet_demand_units,
                        "estimated_wastage_units": arm_rescue.estimated_wastage_units,
                        "supply_response_time_hours": arm_rescue.supply_response_time_hours,
                        "transferred_units": sum(t["qty"] for t in pair_transfers),
                    },
                    "procurement_intervention": {
                        "stockout_events": arm_proc.stockout_events,
                        "unmet_demand_units": arm_proc.unmet_demand_units,
                        "estimated_wastage_units": arm_proc.estimated_wastage_units + wastage_saved_by_transfer,
                        "supply_response_time_hours": arm_proc.supply_response_time_hours,
                    },
                },
                "deltas": {
                    "stockouts_prevented_by_rescue": arm_none.stockout_events - arm_rescue.stockout_events,
                    "wastage_avoided_units": wastage_saved_by_transfer,
                },
            }
        )

    return comparisons
