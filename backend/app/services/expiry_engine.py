"""Module B: Batch-Level FEFO Expiry Intelligence & Rescue Candidate Identification."""

from dataclasses import asdict, dataclass
from datetime import date
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import MIN_USABLE_DAYS_ON_ARRIVAL, REFERENCE_DATE
from app.models import Facility, FacilityDistance, Medicine, MedicineBatch
from app.services.forecaster import FacilityMedicineForecast, run_network_forecasts


@dataclass
class BatchExpiryAssessment:
    batch_id: int
    batch_number: str
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    unit: str
    storage_requirement: str
    quantity_on_hand: int
    reserved_qty: int
    available_qty: int
    expiry_date: str
    days_to_expiry: int
    fefo_rank: int
    batch_status: str
    expiry_status: str
    facility_forecasted_daily_demand: float
    projected_consumed_before_expiry: int
    projected_unused_at_expiry: int
    estimated_wastage_value_usd: float
    transfer_eligible: bool
    ineligible_reason: str | None
    candidate_recipients: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def analyze_expiry_fefo(
    session: Session,
    *,
    forecasts: list[FacilityMedicineForecast] | None = None,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    reference_date: date = REFERENCE_DATE,
) -> list[BatchExpiryAssessment]:
    """Run batch-level FEFO consumption allocation and compute projected unused wastage at expiry."""
    if forecasts is None:
        forecasts = run_network_forecasts(session, reference_date=reference_date)

    forecast_map = {(f.facility_id, f.medicine_id): f for f in forecasts}

    facilities = {f.id: f for f in session.execute(select(Facility)).scalars().all()}
    medicines = {m.id: m for m in session.execute(select(Medicine)).scalars().all()}
    distances = {
        (d.from_facility_id, d.to_facility_id): d
        for d in session.execute(select(FacilityDistance)).scalars().all()
    }

    batch_stmt = select(MedicineBatch)
    if facility_id is not None:
        batch_stmt = batch_stmt.where(MedicineBatch.facility_id == facility_id)
    if medicine_id is not None:
        batch_stmt = batch_stmt.where(MedicineBatch.medicine_id == medicine_id)
    all_batches = session.execute(
        batch_stmt.order_by(MedicineBatch.expiry_date.asc(), MedicineBatch.id.asc())
    ).scalars().all()

    # Group batches by (facility_id, medicine_id) for strict FEFO scheduling
    grouped: dict[tuple[int, int], list[MedicineBatch]] = {}
    for b in all_batches:
        grouped.setdefault((b.facility_id, b.medicine_id), []).append(b)

    assessments: list[BatchExpiryAssessment] = []

    for (fac_id, med_id), batches in grouped.items():
        fac = facilities[fac_id]
        med = medicines[med_id]
        fc = forecast_map.get((fac_id, med_id))
        daily_demand = fc.forecasted_daily_demand if fc else 0.0

        # Active batches sorted strictly by expiry_date ascending (FEFO)
        active_fefo = [
            b for b in sorted(batches, key=lambda x: (x.expiry_date, x.id))
            if b.status == "ACTIVE" and b.expiry_date > reference_date and b.quantity_on_hand > 0
        ]
        # Track cumulative days of demand already absorbed by earlier-expiring batches
        cumulative_days_consumed = 0.0
        fefo_consumption_map: dict[int, tuple[int, int, int]] = {}  # batch_id -> (rank, consumed, unused)

        for rank, b in enumerate(active_fefo, start=1):
            days_left = max(0, (b.expiry_date - reference_date).days)
            # Batch starts being consumed only after earlier FEFO batches finish
            effective_window_days = max(0.0, days_left - cumulative_days_consumed)
            max_consumable = int(math.floor(daily_demand * effective_window_days))
            consumed = min(b.available_qty, max_consumable)
            unused = max(0, b.available_qty - consumed)
            if daily_demand > 1e-6 and consumed > 0:
                cumulative_days_consumed += consumed / daily_demand
            fefo_consumption_map[b.id] = (rank, consumed, unused)

        for b in batches:
            days_to_exp = (b.expiry_date - reference_date).days
            if b.status == "EXPIRED" or (b.status == "ACTIVE" and days_to_exp <= 0):
                exp_status = "EXPIRED"
                rank, consumed, unused = 0, 0, b.quantity_on_hand
                eligible = False
                ineligible_reason = "Batch is expired and blocked from patient use or transfer."
            elif b.status == "QUARANTINED":
                exp_status = "QUARANTINED"
                rank, consumed, unused = 0, 0, b.quantity_on_hand
                eligible = False
                ineligible_reason = "Batch is quarantined by QA and cannot be transferred."
            elif b.status == "DEPLETED" or b.quantity_on_hand == 0:
                exp_status = "DEPLETED"
                rank, consumed, unused = 0, 0, 0
                eligible = False
                ineligible_reason = "Batch has zero stock on hand."
            else:
                rank, consumed, unused = fefo_consumption_map.get(b.id, (0, 0, 0))
                if unused > 0 and days_to_exp <= 30:
                    exp_status = "CRITICAL_EXPIRY"
                elif days_to_exp <= 45:
                    exp_status = "WATCH"
                else:
                    exp_status = "HEALTHY"

                if b.available_qty <= 0:
                    eligible = False
                    ineligible_reason = "All stock on hand is currently reserved."
                elif days_to_exp <= MIN_USABLE_DAYS_ON_ARRIVAL + 1:
                    eligible = False
                    ineligible_reason = (
                        f"Remaining shelf life ({days_to_exp}d) is below minimum arrival margin "
                        f"({MIN_USABLE_DAYS_ON_ARRIVAL + 1}d)."
                    )
                else:
                    eligible = True
                    ineligible_reason = None

            # Identify potential recipient facilities when batch has rescue-worthy unused surplus
            candidates: list[dict] = []
            if eligible and unused > 0:
                for other_fac_id, other_fac in facilities.items():
                    if other_fac_id == fac_id:
                        continue
                    route = distances.get((fac_id, other_fac_id))
                    if route is None:
                        continue
                    if med.storage_requirement == "COLD_CHAIN_2_8C" and (
                        not route.cold_chain_capable_route or not other_fac.has_cold_storage
                    ):
                        continue
                    transit_days = math.ceil(route.transit_hours / 24.0)
                    if days_to_exp < transit_days + MIN_USABLE_DAYS_ON_ARRIVAL:
                        continue
                    other_fc = forecast_map.get((other_fac_id, med_id))
                    if other_fc is None or other_fc.forecasted_daily_demand <= 0:
                        continue
                    # Can recipient absorb surplus before expiry and does it need replenishment?
                    usable_days_at_rec = max(0, days_to_exp - transit_days)
                    max_absorbable = int(math.floor(other_fc.forecasted_daily_demand * usable_days_at_rec))
                    if max_absorbable <= 0:
                        continue
                    if other_fc.stockout_risk in ("CRITICAL", "HIGH", "MODERATE") or other_fc.days_of_stock_remaining < 21:
                        candidates.append(
                            {
                                "facility_id": other_fac.id,
                                "facility_code": other_fac.code,
                                "facility_name": other_fac.name,
                                "stockout_risk": other_fc.stockout_risk,
                                "days_of_stock_remaining": other_fc.days_of_stock_remaining,
                                "transit_hours": route.transit_hours,
                                "distance_km": route.distance_km,
                                "max_absorbable_before_expiry": min(unused, max_absorbable),
                            }
                        )
                candidates.sort(key=lambda c: (c["days_of_stock_remaining"], c["transit_hours"]))

            assessments.append(
                BatchExpiryAssessment(
                    batch_id=b.id,
                    batch_number=b.batch_number,
                    facility_id=fac.id,
                    facility_code=fac.code,
                    facility_name=fac.name,
                    medicine_id=med.id,
                    sku_code=med.sku_code,
                    medicine_name=med.generic_name,
                    unit=med.unit,
                    storage_requirement=med.storage_requirement,
                    quantity_on_hand=b.quantity_on_hand,
                    reserved_qty=b.reserved_qty,
                    available_qty=b.available_qty,
                    expiry_date=b.expiry_date.isoformat(),
                    days_to_expiry=days_to_exp,
                    fefo_rank=rank,
                    batch_status=b.status,
                    expiry_status=exp_status,
                    facility_forecasted_daily_demand=round(daily_demand, 2),
                    projected_consumed_before_expiry=consumed,
                    projected_unused_at_expiry=unused,
                    estimated_wastage_value_usd=round(unused * med.unit_cost_usd, 2),
                    transfer_eligible=eligible,
                    ineligible_reason=ineligible_reason,
                    candidate_recipients=candidates,
                )
            )

    # Sort highest wastage risk / soonest expiry first
    assessments.sort(key=lambda a: (-a.projected_unused_at_expiry, a.days_to_expiry, a.batch_id))
    return assessments
