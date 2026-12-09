"""Deterministic, idempotent synthetic data seeding for MediSupply AI."""

from datetime import datetime, timedelta
import math
import random

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.config import CRITICALITY_WEIGHTS, HISTORY_DAYS, REFERENCE_DATE
from app.db_safeguards import record_audit_log
from app.models import (
    ConsumptionRecord,
    DecisionAuditLog,
    Facility,
    FacilityDistance,
    FacilityMedicineConfig,
    Medicine,
    MedicineBatch,
    ProcurementOrder,
    Supplier,
    TransferProposal,
    TransferRejectionLog,
)

FACILITIES_DATA = [
    {
        "code": "FAC-HUB-01",
        "name": "Metro Tertiary Medical Hub",
        "facility_type": "TERTIARY_HUB",
        "region": "Central Metro",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "has_cold_storage": True,
        "default_safety_days": 7,
    },
    {
        "code": "FAC-DIST-02",
        "name": "Eastview District Hospital",
        "facility_type": "DISTRICT_HOSPITAL",
        "region": "East Corridor",
        "latitude": 12.9982,
        "longitude": 77.7010,
        "has_cold_storage": True,
        "default_safety_days": 7,
    },
    {
        "code": "FAC-DIST-03",
        "name": "Westgate District Hospital",
        "facility_type": "DISTRICT_HOSPITAL",
        "region": "West Corridor",
        "latitude": 12.9540,
        "longitude": 77.4950,
        "has_cold_storage": True,
        "default_safety_days": 7,
    },
    {
        "code": "FAC-CHC-04",
        "name": "Northfield Rural CHC",
        "facility_type": "COMMUNITY_HEALTH_CENTER",
        "region": "Northern Highlands",
        "latitude": 13.1420,
        "longitude": 77.6120,
        "has_cold_storage": True,
        "default_safety_days": 6,
    },
    {
        "code": "FAC-CHC-05",
        "name": "Southbank Community Clinic",
        "facility_type": "COMMUNITY_HEALTH_CENTER",
        "region": "Southern Basin",
        "latitude": 12.8110,
        "longitude": 77.5840,
        "has_cold_storage": False,
        "default_safety_days": 5,
    },
]

MEDICINES_DATA = [
    ("MED-001", "Ceftriaxone 1g IV", "Antibiotic", "Powder for Injection", "vial", "AMBIENT", "LIFE_SAVING", 6.40),
    ("MED-002", "Insulin Glargine 100U/mL", "Endocrine", "Pre-filled Pen", "pen", "COLD_CHAIN_2_8C", "LIFE_SAVING", 24.50),
    ("MED-003", "Epinephrine 1mg/mL", "Emergency", "Injection Ampoule", "ampoule", "AMBIENT", "LIFE_SAVING", 4.20),
    ("MED-004", "Normal Saline 0.9% 1000mL", "IV Fluid", "Infusion Bag", "bag", "AMBIENT", "ESSENTIAL", 2.10),
    ("MED-005", "Meropenem 1g IV", "Antibiotic", "Powder for Injection", "vial", "AMBIENT", "LIFE_SAVING", 18.90),
    ("MED-006", "Heparin Sodium 5000U/mL", "Anticoagulant", "Injection Vial", "vial", "AMBIENT", "LIFE_SAVING", 7.80),
    ("MED-007", "Oxytocin 10 IU/mL", "Maternal Care", "Injection Ampoule", "ampoule", "COLD_CHAIN_2_8C", "LIFE_SAVING", 3.10),
    ("MED-008", "Propofol 1% 20mL", "Anesthetic", "IV Emulsion Vial", "vial", "AMBIENT", "ESSENTIAL", 9.50),
    ("MED-009", "Paracetamol 1g IV", "Analgesic", "Infusion Vial", "vial", "AMBIENT", "STANDARD", 2.80),
    ("MED-010", "Azithromycin 500mg", "Antibiotic", "Oral Tablet", "tablet", "AMBIENT", "ESSENTIAL", 1.40),
    ("MED-011", "Vancomycin 1g IV", "Antibiotic", "Powder for Injection", "vial", "AMBIENT", "LIFE_SAVING", 14.20),
    ("MED-012", "Salbutamol Nebulizer 2.5mg", "Respiratory", "Nebulizer Solution", "nebule", "AMBIENT", "ESSENTIAL", 1.90),
    ("MED-013", "Furosemide 20mg/2mL", "Cardiovascular", "Injection Ampoule", "ampoule", "AMBIENT", "ESSENTIAL", 1.60),
    ("MED-014", "Ondansetron 4mg/2mL", "Antiemetic", "Injection Ampoule", "ampoule", "AMBIENT", "STANDARD", 1.75),
    ("MED-015", "Ringer's Lactate 500mL", "IV Fluid", "Infusion Bag", "bag", "AMBIENT", "ESSENTIAL", 1.95),
    ("MED-016", "Tetanus Toxoid Vaccine", "Immunization", "Injection Vial", "vial", "COLD_CHAIN_2_8C", "ESSENTIAL", 4.80),
]

SUPPLIERS_DATA = [
    {
        "name": "MedCore Pharma Distributors",
        "base_lead_time_days": 7,
        "reliability_score": 0.94,
        "supports_cold_chain": True,
        "min_order_qty": 40,
    },
    {
        "name": "VitalLink Cold-Chain Logistics",
        "base_lead_time_days": 5,
        "reliability_score": 0.96,
        "supports_cold_chain": True,
        "min_order_qty": 25,
    },
    {
        "name": "Regional Generic Supply Co.",
        "base_lead_time_days": 10,
        "reliability_score": 0.87,
        "supports_cold_chain": False,
        "min_order_qty": 50,
    },
]

# Pairwise symmetric road logistics matrix: (code_a, code_b, distance_km, transit_hours, cold_chain_capable)
DISTANCE_EDGES = [
    ("FAC-HUB-01", "FAC-DIST-02", 24.5, 1.1, True),
    ("FAC-HUB-01", "FAC-DIST-03", 28.0, 1.2, True),
    ("FAC-HUB-01", "FAC-CHC-04", 42.0, 1.8, True),
    ("FAC-HUB-01", "FAC-CHC-05", 38.5, 1.6, False),
    ("FAC-DIST-02", "FAC-DIST-03", 49.0, 2.0, True),
    ("FAC-DIST-02", "FAC-CHC-04", 54.0, 2.3, True),
    ("FAC-DIST-02", "FAC-CHC-05", 46.0, 1.9, False),
    ("FAC-DIST-03", "FAC-CHC-04", 61.5, 2.5, True),
    ("FAC-DIST-03", "FAC-CHC-05", 41.0, 1.8, False),
    ("FAC-CHC-04", "FAC-CHC-05", 88.0, 3.6, False),
]


def _base_daily_demand(fac_code: str, sku_code: str) -> tuple[float, str]:
    """Return realistic base daily consumption and pattern tag per facility-medicine."""
    # Hero scenario demand calibration
    if sku_code == "MED-001":  # Ceftriaxone 1g IV
        return {
            "FAC-HUB-01": (22.0, "STEADY"),
            "FAC-DIST-02": (15.0, "WEEKDAY_PEAK"),
            "FAC-DIST-03": (14.0, "STEADY"),
            "FAC-CHC-04": (16.0, "SEASONAL_SURGE"),
            "FAC-CHC-05": (8.0, "STEADY"),
        }[fac_code]
    if sku_code == "MED-002":  # Insulin Glargine
        return {
            "FAC-HUB-01": (11.0, "STEADY"),
            "FAC-DIST-02": (8.0, "WEEKDAY_PEAK"),
            "FAC-DIST-03": (9.0, "SEASONAL_SURGE"),
            "FAC-CHC-04": (5.0, "STEADY"),
            "FAC-CHC-05": (0.0, "STEADY"),  # No cold-chain storage at Southbank
        }[fac_code]

    fac_scale = {
        "FAC-HUB-01": 1.8,
        "FAC-DIST-02": 1.25,
        "FAC-DIST-03": 1.2,
        "FAC-CHC-04": 0.75,
        "FAC-CHC-05": 0.65,
    }[fac_code]

    med_idx = int(sku_code.split("-")[1])
    # Cold-chain medicines MED-007 and MED-016 are not stocked at Southbank (no cold chain)
    if fac_code == "FAC-CHC-05" and sku_code in ("MED-007", "MED-016"):
        return (0.0, "STEADY")

    patterns = ["STEADY", "WEEKDAY_PEAK", "SEASONAL_SURGE", "VOLATILE"]
    pattern = patterns[med_idx % len(patterns)]
    base = round((6.0 + (med_idx * 1.3) % 14.0) * fac_scale, 1)
    return (base, pattern)


def _generate_daily_consumption(
    rng: random.Random,
    base_mean: float,
    pattern: str,
    day_index: int,
    record_date,
) -> int:
    """Synthesize realistic hospital pharmacy daily consumption."""
    if base_mean <= 0.0:
        return 0

    dow = record_date.weekday()  # 0=Mon .. 6=Sun
    val = base_mean

    if pattern == "WEEKDAY_PEAK":
        val *= 1.15 if dow < 5 else 0.68
    elif pattern == "SEASONAL_SURGE":
        # Gradual upward surge over the last 30 days
        if day_index >= 60:
            val *= 1.0 + 0.008 * (day_index - 59)
        val *= 1.0 + 0.1 * math.sin(day_index / 7.0)
    elif pattern == "VOLATILE":
        val *= 1.0 + 0.25 * math.sin(day_index / 4.5)
        if rng.random() < 0.1:
            val *= 1.45
    else:  # STEADY
        val *= 1.0 + 0.05 * math.cos(day_index / 10.0)

    noise = rng.gauss(0.0, max(0.8, base_mean * 0.12))
    return max(1, int(round(val + noise)))


def seed_database(session: Session, reference_date=REFERENCE_DATE) -> dict[str, int]:
    """Deterministically seed all 11 tables if empty; idempotent across repeated calls."""
    existing_facilities = session.execute(select(func.count(Facility.id))).scalar_one()
    if existing_facilities > 0:
        return {
            "facilities": existing_facilities,
            "medicines": session.execute(select(func.count(Medicine.id))).scalar_one(),
            "batches": session.execute(select(func.count(MedicineBatch.id))).scalar_one(),
            "consumption_records": session.execute(select(func.count(ConsumptionRecord.id))).scalar_one(),
            "already_seeded": 1,
        }

    rng = random.Random(42)

    # 1. Facilities
    fac_map: dict[str, Facility] = {}
    for row in FACILITIES_DATA:
        fac = Facility(**row)
        session.add(fac)
        fac_map[row["code"]] = fac
    session.flush()

    # 2. Medicines
    med_map: dict[str, Medicine] = {}
    for sku, name, cat, form, unit, storage, crit, cost in MEDICINES_DATA:
        med = Medicine(
            sku_code=sku,
            generic_name=name,
            category=cat,
            dosage_form=form,
            unit=unit,
            storage_requirement=storage,
            default_criticality=crit,
            unit_cost_usd=cost,
        )
        session.add(med)
        med_map[sku] = med
    session.flush()

    # 3. Suppliers
    sup_map: dict[str, Supplier] = {}
    for row in SUPPLIERS_DATA:
        sup = Supplier(**row)
        session.add(sup)
        sup_map[row["name"]] = sup
    session.flush()

    medcore = sup_map["MedCore Pharma Distributors"]
    vitallink = sup_map["VitalLink Cold-Chain Logistics"]
    regional = sup_map["Regional Generic Supply Co."]

    # 4. Facility-specific criticality configurations (80 pairs)
    seed_time = datetime(2026, 12, 9, 8, 0, 0)
    for fac_code, fac in fac_map.items():
        for sku_code, med in med_map.items():
            tier = med.default_criticality
            # Realistic facility-specific criticality overrides
            if fac_code == "FAC-CHC-04" and sku_code in ("MED-007", "MED-012"):
                tier = "LIFE_SAVING"  # Maternal & acute respiratory meds are life-saving at rural CHC
            elif fac_code == "FAC-CHC-05" and sku_code == "MED-009":
                tier = "ESSENTIAL"
            elif fac_code == "FAC-HUB-01" and sku_code == "MED-010":
                tier = "STANDARD"

            safety_days = fac.default_safety_days + (3 if tier == "LIFE_SAVING" else (1 if tier == "ESSENTIAL" else 0))
            reorder_days = safety_days + (7 if med.storage_requirement == "AMBIENT" else 5)

            session.add(
                FacilityMedicineConfig(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    criticality_tier=tier,
                    criticality_weight=CRITICALITY_WEIGHTS[tier],
                    min_safety_days=safety_days,
                    reorder_point_days=reorder_days,
                    configured_by="Dr. A. Nair (Chief Pharmacist)",
                    updated_at=seed_time,
                )
            )

    # 5. Facility Distance Matrix (20 directed edges)
    for a_code, b_code, dist_km, transit_hrs, cold_ok in DISTANCE_EDGES:
        fac_a, fac_b = fac_map[a_code], fac_map[b_code]
        session.add(
            FacilityDistance(
                from_facility_id=fac_a.id,
                to_facility_id=fac_b.id,
                distance_km=dist_km,
                transit_hours=transit_hrs,
                cold_chain_capable_route=cold_ok,
            )
        )
        session.add(
            FacilityDistance(
                from_facility_id=fac_b.id,
                to_facility_id=fac_a.id,
                distance_km=dist_km,
                transit_hours=transit_hrs,
                cold_chain_capable_route=cold_ok,
            )
        )

    # 6. Historical 90-day Consumption Records
    start_date = reference_date - timedelta(days=HISTORY_DAYS)
    consumption_count = 0
    for fac_code, fac in fac_map.items():
        for sku_code, med in med_map.items():
            base_mean, pattern = _base_daily_demand(fac_code, sku_code)
            for day_idx in range(HISTORY_DAYS):
                rec_date = start_date + timedelta(days=day_idx)
                qty = _generate_daily_consumption(rng, base_mean, pattern, day_idx, rec_date)
                session.add(
                    ConsumptionRecord(
                        facility_id=fac.id,
                        medicine_id=med.id,
                        record_date=rec_date,
                        quantity_consumed=qty,
                        demand_pattern_tag=pattern,
                    )
                )
                consumption_count += 1

    # 7. Medicine Batches (55+ batches including Hero Shortage/Rescue, Cold-Chain, Expired & Quarantined)
    batches_to_add: list[MedicineBatch] = []

    def add_batch(
        batch_no: str,
        fac_code: str,
        sku_code: str,
        supplier: Supplier,
        qty: int,
        days_since_recv: int,
        days_to_exp: int,
        status: str = "ACTIVE",
    ):
        batches_to_add.append(
            MedicineBatch(
                batch_number=batch_no,
                facility_id=fac_map[fac_code].id,
                medicine_id=med_map[sku_code].id,
                supplier_id=supplier.id,
                origin_batch_id=None,
                quantity_on_hand=qty,
                reserved_qty=0,
                received_date=reference_date - timedelta(days=days_since_recv),
                expiry_date=reference_date + timedelta(days=days_to_exp),
                status=status,
            )
        )

    # --- Hero Scenario 1: Ceftriaxone 1g IV (MED-001) ---
    # Metro Hub has expiring overstock (540 units expiring in 19d -> ~122 unused even with FEFO, plus 280 long-dated)
    add_batch("CEF-HUB-EXP19", "FAC-HUB-01", "MED-001", medcore, 540, 160, 19, "ACTIVE")
    add_batch("CEF-HUB-LNG02", "FAC-HUB-01", "MED-001", medcore, 280, 20, 210, "ACTIVE")
    # Eastview District has 155 units (~10d stock, below its 17d safety+lead floor -> rejected donor!)
    add_batch("CEF-DST2-001", "FAC-DIST-02", "MED-001", medcore, 155, 35, 145, "ACTIVE")
    # Westgate District is healthy
    add_batch("CEF-DST3-001", "FAC-DIST-03", "MED-001", medcore, 320, 25, 190, "ACTIVE")
    # Northfield Rural CHC faces imminent critical stockout (42 units -> ~2.3 days left, PO arrives in 8d)
    add_batch("CEF-CHC4-CRIT", "FAC-CHC-04", "MED-001", medcore, 42, 40, 95, "ACTIVE")
    # Southbank Clinic is stable
    add_batch("CEF-CHC5-001", "FAC-CHC-05", "MED-001", regional, 180, 18, 160, "ACTIVE")

    # --- Hero Scenario 2: Insulin Glargine 100U/mL (MED-002, Cold-Chain) ---
    # Metro Hub has expiring cold-chain surplus (280 pens expiring in 25d + 160 long-dated)
    add_batch("INS-HUB-EXP25", "FAC-HUB-01", "MED-002", vitallink, 280, 90, 25, "ACTIVE")
    add_batch("INS-HUB-LNG02", "FAC-HUB-01", "MED-002", vitallink, 160, 15, 180, "ACTIVE")
    add_batch("INS-DST2-001", "FAC-DIST-02", "MED-002", vitallink, 150, 22, 140, "ACTIVE")
    # Westgate District faces critical cold-chain shortage (28 pens -> ~2.6 days left)
    add_batch("INS-DST3-CRIT", "FAC-DIST-03", "MED-002", vitallink, 28, 45, 85, "ACTIVE")
    add_batch("INS-CHC4-001", "FAC-CHC-04", "MED-002", vitallink, 95, 20, 130, "ACTIVE")

    # --- Expired & Quarantined Safeguard Batches ---
    add_batch("CEF-HUB-OLD00", "FAC-HUB-01", "MED-001", medcore, 35, 365, -5, "EXPIRED")
    add_batch("OXY-DST2-EXP0", "FAC-DIST-02", "MED-007", vitallink, 24, 340, -3, "EXPIRED")
    add_batch("PRP-DST3-QUAR", "FAC-DIST-03", "MED-008", medcore, 60, 30, 110, "QUARANTINED")

    # --- Remaining 14 Medicines across facilities (~45+ additional batches) ---
    for med_idx, (sku, _, _, _, _, storage, _, _) in enumerate(MEDICINES_DATA[2:], start=3):
        sup = vitallink if storage == "COLD_CHAIN_2_8C" else (medcore if med_idx % 2 == 1 else regional)
        for fac_idx, fac_code in enumerate(["FAC-HUB-01", "FAC-DIST-02", "FAC-DIST-03", "FAC-CHC-04", "FAC-CHC-05"]):
            if fac_code == "FAC-CHC-05" and storage == "COLD_CHAIN_2_8C":
                continue

            base_mean, _ = _base_daily_demand(fac_code, sku)
            # Create varied coverage: some short, some near-expiry surplus, most healthy
            if sku == "MED-005" and fac_code == "FAC-DIST-02":
                # Meropenem shortage at Eastview, surplus at Metro Hub
                qty = max(12, int(round(base_mean * 3.0)))
                exp_days = 90
            elif sku == "MED-005" and fac_code == "FAC-HUB-01":
                qty = int(round(base_mean * 34))
                exp_days = 23  # Expiring rescue candidate
            elif sku == "MED-007" and fac_code == "FAC-CHC-04":
                # Oxytocin low at Northfield
                qty = max(10, int(round(base_mean * 3.2)))
                exp_days = 75
            elif sku == "MED-007" and fac_code == "FAC-HUB-01":
                qty = int(round(base_mean * 30))
                exp_days = 24
            else:
                days_cover = 18 + ((med_idx * 5 + fac_idx * 7) % 16)
                qty = max(20, int(round(base_mean * days_cover)))
                exp_days = 65 + ((med_idx * 19 + fac_idx * 23) % 180)

            b_code = f"{sku.replace('-', '')}-{fac_code[-2:]}-B1"
            add_batch(b_code, fac_code, sku, sup, qty, 25 + (fac_idx * 5), exp_days, "ACTIVE")

            # Add secondary longer-dated batch at hubs/district hospitals to ensure >= 55 batches & FEFO depth
            if fac_code in ("FAC-HUB-01", "FAC-DIST-02") and med_idx % 2 == 1:
                b_code2 = f"{sku.replace('-', '')}-{fac_code[-2:]}-B2"
                add_batch(
                    b_code2,
                    fac_code,
                    sku,
                    sup,
                    max(40, int(round(base_mean * 12))),
                    10,
                    exp_days + 120,
                    "ACTIVE",
                )

    session.add_all(batches_to_add)
    session.flush()

    # 8. Open / In-Transit Procurement Orders
    open_pos = [
        ProcurementOrder(
            po_number="PO-2026-1001",
            facility_id=fac_map["FAC-CHC-04"].id,
            medicine_id=med_map["MED-001"].id,
            supplier_id=medcore.id,
            quantity_ordered=200,
            order_date=reference_date - timedelta(days=2),
            expected_arrival_date=reference_date + timedelta(days=8),  # Arrives AFTER predicted stockout!
            status="IN_TRANSIT",
            urgency="IMMEDIATE",
            reviewed_by="Dr. A. Nair (Chief Pharmacist)",
            reviewed_at=seed_time,
            ai_rationale="Scheduled replenishment delayed in transit; arrives 5+ days after projected stockout.",
        ),
        ProcurementOrder(
            po_number="PO-2026-1002",
            facility_id=fac_map["FAC-DIST-03"].id,
            medicine_id=med_map["MED-004"].id,
            supplier_id=regional.id,
            quantity_ordered=350,
            order_date=reference_date - timedelta(days=4),
            expected_arrival_date=reference_date + timedelta(days=6),
            status="IN_TRANSIT",
            urgency="ROUTINE",
            reviewed_by="M. Rao (Supply Officer)",
            reviewed_at=seed_time,
            ai_rationale="Routine IV fluid replenishment.",
        ),
        ProcurementOrder(
            po_number="PO-2026-1003",
            facility_id=fac_map["FAC-DIST-02"].id,
            medicine_id=med_map["MED-005"].id,
            supplier_id=medcore.id,
            quantity_ordered=180,
            order_date=reference_date - timedelta(days=1),
            expected_arrival_date=reference_date + timedelta(days=7),
            status="APPROVED",
            urgency="HIGH",
            reviewed_by="Dr. A. Nair (Chief Pharmacist)",
            reviewed_at=seed_time,
            ai_rationale="Restock order awaiting dispatch; lateral rescue recommended to bridge gap.",
        ),
    ]
    session.add_all(open_pos)

    # 9. Initial Audit Trail
    record_audit_log(
        session,
        actor_name="SYSTEM_SEEDER",
        actor_role="SYSTEM",
        action_type="SEED_DATABASE",
        entity_type="NETWORK",
        entity_id=1,
        summary=(
            f"Initialized deterministic synthetic dataset: {len(fac_map)} facilities, "
            f"{len(med_map)} medicines, {len(batches_to_add)} batches, {consumption_count} daily records."
        ),
    )

    session.commit()

    return {
        "facilities": len(fac_map),
        "medicines": len(med_map),
        "batches": len(batches_to_add),
        "consumption_records": consumption_count,
        "already_seeded": 0,
    }


def reset_database(session: Session, reference_date=REFERENCE_DATE) -> dict[str, int]:
    """Wipe operational tables cleanly and re-seed the deterministic demo scenario."""
    # Clear self-referencing lineage links before deleting batches under FK enforcement.
    session.execute(update(MedicineBatch).values(origin_batch_id=None))
    for model in (
        DecisionAuditLog,
        TransferRejectionLog,
        TransferProposal,
        ProcurementOrder,
        MedicineBatch,
        ConsumptionRecord,
        FacilityDistance,
        FacilityMedicineConfig,
        Supplier,
        Medicine,
        Facility,
    ):
        session.query(model).delete()
    has_seq = session.execute(
        text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'")
    ).first()
    if has_seq:
        session.execute(text("DELETE FROM sqlite_sequence"))
    session.commit()
    return seed_database(session, reference_date=reference_date)
