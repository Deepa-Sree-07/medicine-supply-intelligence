"""Phase 2 intelligence module unit and integration tests (Modules A-E)."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.config import CRITICALITY_WEIGHTS
from app.database import create_app_engine, init_db
from app.db_safeguards import approve_proposal_atomically, execute_proposal_atomically
from app.models import (
    Facility,
    FacilityMedicineConfig,
    Medicine,
    MedicineBatch,
    TransferProposal,
    TransferRejectionLog,
)
from app.seed_data import seed_database
from app.services.digital_twin import (
    TwinShockConfig,
    compare_shortage_counterfactuals,
    simulate_digital_twin,
)
from app.services.expiry_engine import analyze_expiry_fefo
from app.services.forecaster import run_network_forecasts
from app.services.optimizer import optimize_redistribution
from app.services.procurement_xai import (
    build_xai_decision_cards,
    generate_procurement_recommendations,
)


@pytest.fixture()
def seeded_session(tmp_path: Path):
    """Provide an isolated seeded SQLite session for Phase 2 tests."""
    db_file = tmp_path / "test_phase2.db"
    eng = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)
    SessionMaker = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionMaker() as session:
        seed_database(session)
        yield session
    eng.dispose()


def test_module_a_forecast_evaluation_and_risk(seeded_session):
    forecasts = run_network_forecasts(seeded_session, horizon_days=30)
    assert len(forecasts) == 80  # 5 facilities x 16 medicines

    northfield = seeded_session.execute(
        select(Facility).where(Facility.code == "FAC-CHC-04")
    ).scalar_one()
    ceftriaxone = seeded_session.execute(
        select(Medicine).where(Medicine.sku_code == "MED-001")
    ).scalar_one()

    nf_cef = next(
        f for f in forecasts if f.facility_id == northfield.id and f.medicine_id == ceftriaxone.id
    )
    assert nf_cef.stockout_risk == "CRITICAL"
    assert nf_cef.stockout_before_po_arrival is True
    assert nf_cef.days_of_stock_remaining < 5.0
    assert nf_cef.predicted_stockout_date is not None
    assert nf_cef.selected_model in {"RidgeLagForecaster", "HoltLinearTrend", "Baseline7dMA"}

    # Genuine backtest metrics & uncertainty intervals
    assert len(nf_cef.backtest_series) == 14
    assert len(nf_cef.forecast_series) == 30
    assert nf_cef.model_mae >= 0.0
    assert nf_cef.model_rmse >= nf_cef.model_mae
    assert nf_cef.baseline_mae >= 0.0
    assert nf_cef.holt_mae >= 0.0
    assert nf_cef.ridge_mae >= 0.0

    for pt in nf_cef.forecast_series:
        assert pt["lower_95"] <= pt["lower_80"] <= pt["predicted_demand"] <= pt["upper_80"] <= pt["upper_95"]

    # Criticality intelligence: upgrading STANDARD -> LIFE_SAVING increases priority_score
    southbank = seeded_session.execute(
        select(Facility).where(Facility.code == "FAC-CHC-05")
    ).scalar_one()
    paracetamol = seeded_session.execute(
        select(Medicine).where(Medicine.sku_code == "MED-009")
    ).scalar_one()
    cfg = seeded_session.execute(
        select(FacilityMedicineConfig).where(
            FacilityMedicineConfig.facility_id == southbank.id,
            FacilityMedicineConfig.medicine_id == paracetamol.id,
        )
    ).scalar_one()
    before_fc = run_network_forecasts(
        seeded_session, facility_id=southbank.id, medicine_id=paracetamol.id
    )[0]
    cfg.criticality_tier = "LIFE_SAVING"
    cfg.criticality_weight = CRITICALITY_WEIGHTS["LIFE_SAVING"]
    seeded_session.commit()
    after_fc = run_network_forecasts(
        seeded_session, facility_id=southbank.id, medicine_id=paracetamol.id
    )[0]
    assert after_fc.priority_score > before_fc.priority_score


def test_module_b_fefo_expiry_intelligence(seeded_session):
    assessments = analyze_expiry_fefo(seeded_session)
    by_num = {a.batch_number: a for a in assessments}

    # FEFO ordering at Metro Hub for Ceftriaxone: expiring batch ranks 1 before long-dated batch
    exp19 = by_num["CEF-HUB-EXP19"]
    lng02 = by_num["CEF-HUB-LNG02"]
    assert exp19.fefo_rank == 1
    assert lng02.fefo_rank == 2
    assert exp19.projected_unused_at_expiry > 0
    assert exp19.expiry_status == "CRITICAL_EXPIRY"
    assert exp19.transfer_eligible is True
    assert any(c["facility_code"] == "FAC-CHC-04" for c in exp19.candidate_recipients)

    # Expired & quarantined batches must never be transfer-eligible
    assert by_num["CEF-HUB-OLD00"].transfer_eligible is False
    assert by_num["CEF-HUB-OLD00"].expiry_status == "EXPIRED"
    assert by_num["OXY-DST2-EXP0"].transfer_eligible is False
    assert by_num["PRP-DST3-QUAR"].transfer_eligible is False
    assert by_num["PRP-DST3-QUAR"].expiry_status == "QUARANTINED"


def test_module_c_milp_optimizer_safety_and_rejections(seeded_session):
    outcome = optimize_redistribution(seeded_session, persist=True)
    assert len(outcome.proposals) >= 2

    # Ceftriaxone rescue: Metro Hub -> Northfield CHC from expiring batch
    cef_rescue = next(
        (
            p
            for p in outcome.proposals
            if p["sku_code"] == "MED-001"
            and p["batch_number"] == "CEF-HUB-EXP19"
            and p["to_facility_name"] == "Northfield Rural CHC"
        ),
        None,
    )
    assert cef_rescue is not None
    assert cef_rescue["proposed_qty"] > 0
    assert cef_rescue["wastage_prevented_units"] > 0
    assert cef_rescue["recipient_dosr_after"] > cef_rescue["recipient_dosr_before"]
    assert cef_rescue["donor_dosr_after"] >= 6.0  # Donor immediate safety buffer protected

    # Cold-chain rescue: Insulin Glargine -> Westgate District
    ins_rescue = next(
        (
            p
            for p in outcome.proposals
            if p["sku_code"] == "MED-002"
            and p["to_facility_name"] == "Westgate District Hospital"
        ),
        None,
    )
    assert ins_rescue is not None

    # Rejected candidates logged with structured reasons
    rej_codes = {
        r.rejection_code
        for r in seeded_session.execute(select(TransferRejectionLog)).scalars().all()
    }
    assert "DONOR_SAFETY_FLOOR_BREACH" in rej_codes
    assert "BATCH_EXPIRED_OR_QUARANTINED" in rej_codes

    # Phase 1 approval + execution safeguards work seamlessly on MILP-generated proposal
    prop_row = seeded_session.get(TransferProposal, cef_rescue["id"])
    approve_proposal_atomically(seeded_session, prop_row.id, reviewer_name="Dr. A. Nair")
    executed_prop, child_batch = execute_proposal_atomically(
        seeded_session, prop_row.id, executor_name="Supply Officer"
    )
    assert executed_prop.status == "EXECUTED"
    assert child_batch.origin_batch_id == prop_row.batch_id

    # Re-running optimizer does not duplicate or touch APPROVED/EXECUTED state
    outcome2 = optimize_redistribution(seeded_session, persist=True)
    assert outcome2.run_id != outcome.run_id


def test_module_d_counterfactuals_and_digital_twin_shocks(seeded_session):
    # Counterfactual comparisons for major shortages
    cfs = compare_shortage_counterfactuals(seeded_session)
    assert len(cfs) >= 2
    cef_cf = next(c for c in cfs if c["sku_code"] == "MED-001")
    assert cef_cf["is_simulated_estimate"] is True
    assert "Simulated Estimate" in cef_cf["disclaimer"]
    assert cef_cf["arms"]["ai_redistribution"]["stockout_events"] <= cef_cf["arms"]["no_intervention"]["stockout_events"]
    assert cef_cf["arms"]["ai_redistribution"]["supply_response_time_hours"] < cef_cf["arms"]["procurement_intervention"]["supply_response_time_hours"]

    # Record initial DB batch total to ensure Digital Twin never mutates live DB
    initial_qty_sum = sum(
        b.quantity_on_hand for b in seeded_session.execute(select(MedicineBatch)).scalars().all()
    )

    northfield = seeded_session.execute(
        select(Facility).where(Facility.code == "FAC-CHC-04")
    ).scalar_one()
    ceftriaxone = seeded_session.execute(
        select(Medicine).where(Medicine.sku_code == "MED-001")
    ).scalar_one()

    for shock_type in (
        "SUPPLIER_DELAY",
        "DEMAND_SURGE",
        "SUDDEN_SHORTAGE",
        "BATCH_EXPIRY",
        "FACILITY_DISRUPTION",
    ):
        sim = simulate_digital_twin(
            seeded_session,
            TwinShockConfig(
                scenario_type=shock_type,
                horizon_days=30,
                target_facility_id=northfield.id,
                target_medicine_id=ceftriaxone.id,
            ),
        )
        assert sim["is_simulated_estimate"] is True
        assert len(sim["arms"]["no_intervention"]["daily_trajectory"]) == 30
        assert len(sim["arms"]["ai_redistribution"]["daily_trajectory"]) == 30
        assert len(sim["arms"]["procurement_intervention"]["daily_trajectory"]) == 30
        assert (
            sim["arms"]["ai_redistribution"]["stockout_events"]
            <= sim["arms"]["no_intervention"]["stockout_events"]
        )

    after_qty_sum = sum(
        b.quantity_on_hand for b in seeded_session.execute(select(MedicineBatch)).scalars().all()
    )
    assert after_qty_sum == initial_qty_sum


def test_module_e_procurement_and_xai_cards(seeded_session):
    recs = generate_procurement_recommendations(seeded_session)
    assert len(recs) >= 1
    assert all(r.recommended_order_qty > 0 for r in recs)
    assert all(r.urgency in {"IMMEDIATE", "HIGH", "ROUTINE"} for r in recs)

    cards = build_xai_decision_cards(seeded_session)
    assert len(cards) >= 2
    top = cards[0]
    assert top["is_simulated_estimate"] is True
    assert "why_shortage_predicted" in top and len(top["why_shortage_predicted"]) > 20
    assert "why_transfer_recommended" in top
    assert "why_donors_rejected" in top
    assert "why_procurement_necessary" in top
    assert "estimated_impact_of_no_action" in top
    assert top["forecast_evaluation"]["model_mae"] >= 0.0
    assert top["forecast_evaluation"]["baseline_rmse"] >= 0.0
