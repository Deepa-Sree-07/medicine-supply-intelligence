"""Phase 1 database schema, seeding, and integrity safeguard tests."""

from datetime import timedelta
from pathlib import Path
import threading

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config import HISTORY_DAYS, REFERENCE_DATE
from app.database import create_app_engine, init_db
from app.db_safeguards import (
    ConflictError,
    ValidationSafeguardError,
    approve_proposal_atomically,
    execute_proposal_atomically,
    invalidate_proposal_atomically,
    reject_proposal_atomically,
    update_batch_status_safely,
)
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
)
from app.seed_data import reset_database, seed_database


@pytest.fixture()
def db_env(tmp_path: Path):
    """Create an isolated file-backed SQLite DB with all 11 tables and triggers."""
    db_file = tmp_path / "test_medisupply.db"
    eng = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)
    SessionMaker = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    yield eng, SessionMaker
    eng.dispose()


def _create_proposal(
    session,
    *,
    code: str,
    batch: MedicineBatch,
    to_facility_id: int,
    qty: int,
) -> TransferProposal:
    prop = TransferProposal(
        proposal_code=code,
        from_facility_id=batch.facility_id,
        to_facility_id=to_facility_id,
        medicine_id=batch.medicine_id,
        batch_id=batch.id,
        proposed_qty=qty,
        feasibility_score=92.0,
        priority_score=88.0,
        status="PROPOSED",
        donor_dosr_before=24.0,
        donor_dosr_after=19.0,
        recipient_dosr_before=2.5,
        recipient_dosr_after=10.0,
        transit_hours=1.8,
        wastage_prevented_units=qty,
        explanation_json={"reason": "Phase 1 test proposal"},
    )
    session.add(prop)
    session.commit()
    session.refresh(prop)
    return prop


def test_all_11_tables_created_and_fk_enforced(db_env):
    eng, SessionMaker = db_env
    with eng.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            )
        }
        fk_pragma = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()

    expected_tables = {
        "facilities",
        "medicines",
        "facility_medicine_configs",
        "suppliers",
        "medicine_batches",
        "consumption_records",
        "facility_distances",
        "transfer_proposals",
        "transfer_rejection_logs",
        "procurement_orders",
        "decision_audit_logs",
    }
    assert tables == expected_tables
    assert fk_pragma == 1

    # Verify foreign-key constraint rejects bogus facility_id
    with SessionMaker() as session:
        session.add(
            MedicineBatch(
                batch_number="BAD-FK-01",
                facility_id=99999,
                medicine_id=99999,
                supplier_id=None,
                quantity_on_hand=10,
                reserved_qty=0,
                received_date=REFERENCE_DATE,
                expiry_date=REFERENCE_DATE + timedelta(days=30),
                status="ACTIVE",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_deterministic_and_idempotent_seeding(db_env, tmp_path: Path):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        first = seed_database(session)
        second = seed_database(session)

        assert first["facilities"] == 5
        assert first["medicines"] == 16
        assert first["batches"] >= 45
        assert first["consumption_records"] == 5 * 16 * HISTORY_DAYS
        assert second["already_seeded"] == 1

        # Counts unchanged after second seed call
        assert session.execute(select(func.count(Facility.id))).scalar_one() == 5
        assert session.execute(select(func.count(Medicine.id))).scalar_one() == 16
        assert session.execute(select(func.count(FacilityMedicineConfig.id))).scalar_one() == 80
        assert session.execute(select(func.count(FacilityDistance.id))).scalar_one() == 20
        assert session.execute(select(func.count(ConsumptionRecord.id))).scalar_one() == 7200
        assert session.execute(select(func.count(ProcurementOrder.id))).scalar_one() >= 3

        # Hero scenario verification: Northfield CHC short on Ceftriaxone; Metro Hub holds expiring batch
        northfield = session.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()
        metro = session.execute(select(Facility).where(Facility.code == "FAC-HUB-01")).scalar_one()
        ceftriaxone = session.execute(select(Medicine).where(Medicine.sku_code == "MED-001")).scalar_one()

        nf_batch = session.execute(
            select(MedicineBatch).where(
                MedicineBatch.facility_id == northfield.id,
                MedicineBatch.medicine_id == ceftriaxone.id,
            )
        ).scalar_one()
        hub_exp_batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()

        assert nf_batch.quantity_on_hand == 42
        assert hub_exp_batch.facility_id == metro.id
        assert hub_exp_batch.quantity_on_hand == 540
        assert (hub_exp_batch.expiry_date - REFERENCE_DATE).days == 19

        sample_a = [
            r.quantity_consumed
            for r in session.execute(
                select(ConsumptionRecord)
                .where(
                    ConsumptionRecord.facility_id == northfield.id,
                    ConsumptionRecord.medicine_id == ceftriaxone.id,
                )
                .order_by(ConsumptionRecord.record_date)
            ).scalars()
        ]

    # Separate DB must produce bit-for-bit identical deterministic series
    eng2 = create_app_engine(f"sqlite:///{(tmp_path / 'second.db').as_posix()}")
    init_db(eng2)
    SM2 = sessionmaker(bind=eng2, autoflush=False, autocommit=False)
    with SM2() as s2:
        seed_database(s2)
        nf2 = s2.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()
        cef2 = s2.execute(select(Medicine).where(Medicine.sku_code == "MED-001")).scalar_one()
        sample_b = [
            r.quantity_consumed
            for r in s2.execute(
                select(ConsumptionRecord)
                .where(
                    ConsumptionRecord.facility_id == nf2.id,
                    ConsumptionRecord.medicine_id == cef2.id,
                )
                .order_by(ConsumptionRecord.record_date)
            ).scalars()
        ]
    eng2.dispose()
    assert sample_a == sample_b


def test_reserved_qty_check_constraints(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()

        # Cannot set negative reserved_qty
        batch.reserved_qty = -5
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Cannot set reserved_qty > quantity_on_hand
        batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()
        batch.reserved_qty = batch.quantity_on_hand + 1
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_prevent_over_reservation_sequential_and_concurrent(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-DST3-001")
        ).scalar_one()
        # Batch has 320 units; create two 200-unit proposals to two different recipients
        f1 = session.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()
        f2 = session.execute(select(Facility).where(Facility.code == "FAC-CHC-05")).scalar_one()
        p1 = _create_proposal(session, code="TP-CONC-1", batch=batch, to_facility_id=f1.id, qty=200)
        p2 = _create_proposal(session, code="TP-CONC-2", batch=batch, to_facility_id=f2.id, qty=200)
        p1_id, p2_id, batch_id = p1.id, p2.id, batch.id

    results = []
    errors = []
    barrier = threading.Barrier(2)

    def worker(prop_id: int, reviewer: str):
        with SessionMaker() as s:
            barrier.wait()
            try:
                approve_proposal_atomically(s, prop_id, reviewer_name=reviewer)
                results.append(prop_id)
            except ConflictError as exc:
                errors.append(exc.code)

    t1 = threading.Thread(target=worker, args=(p1_id, "Reviewer A"))
    t2 = threading.Thread(target=worker, args=(p2_id, "Reviewer B"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(results) == 1
    assert errors == ["INSUFFICIENT_AVAILABLE_STOCK"]

    with SessionMaker() as session:
        refreshed = session.get(MedicineBatch, batch_id)
        assert refreshed.reserved_qty == 200
        assert refreshed.available_qty == 120


def test_duplicate_active_transfer_blocked(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()
        recipient = session.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()
        _create_proposal(session, code="TP-DUP-1", batch=batch, to_facility_id=recipient.id, qty=100)

        dup = TransferProposal(
            proposal_code="TP-DUP-2",
            from_facility_id=batch.facility_id,
            to_facility_id=recipient.id,
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            proposed_qty=50,
            feasibility_score=90.0,
            priority_score=85.0,
            status="PROPOSED",
            donor_dosr_before=24.0,
            donor_dosr_after=21.0,
            recipient_dosr_before=2.5,
            recipient_dosr_after=6.0,
            transit_hours=1.8,
            wastage_prevented_units=50,
            explanation_json={},
        )
        session.add(dup)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_expired_or_quarantined_batch_cannot_become_active(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        expired_batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-OLD00")
        ).scalar_one()
        quarantined_batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "PRP-DST3-QUAR")
        ).scalar_one()

        with pytest.raises(ValidationSafeguardError):
            update_batch_status_safely(session, expired_batch.id, "ACTIVE", "Tester", "Attempt reactivate")

        with pytest.raises(ValidationSafeguardError):
            update_batch_status_safely(session, quarantined_batch.id, "ACTIVE", "Tester", "Attempt reactivate")

        # Raw SQL update must also be blocked by SQLite trigger
        with pytest.raises(IntegrityError):
            session.execute(
                text("UPDATE medicine_batches SET status = 'ACTIVE' WHERE id = :id"),
                {"id": expired_batch.id},
            )
            session.commit()
        session.rollback()

        with pytest.raises(IntegrityError):
            session.execute(
                text("UPDATE medicine_batches SET status = 'ACTIVE' WHERE id = :id"),
                {"id": quarantined_batch.id},
            )
            session.commit()
        session.rollback()


def test_safe_invalidation_releases_reserved_stock_and_blocks_execution(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()
        recipient = session.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()
        prop = _create_proposal(session, code="TP-INV-1", batch=batch, to_facility_id=recipient.id, qty=120)

        approve_proposal_atomically(session, prop.id, reviewer_name="Dr. A. Nair")
        session.refresh(batch)
        assert batch.reserved_qty == 120

        # Quarantine batch -> cascades safe invalidation and atomically releases reservation
        update_batch_status_safely(session, batch.id, "QUARANTINED", "QA Officer", "Temperature excursion")
        session.refresh(batch)
        session.refresh(prop)

        assert batch.status == "QUARANTINED"
        assert batch.reserved_qty == 0
        assert prop.status == "INVALIDATED"

        # Execution of invalidated proposal is blocked
        with pytest.raises(ConflictError):
            execute_proposal_atomically(session, prop.id, executor_name="Logistics Lead")

        # Also test rejecting a PROPOSED transfer and blocking its execution
        batch2 = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-LNG02")
        ).scalar_one()
        prop2 = _create_proposal(session, code="TP-REJ-1", batch=batch2, to_facility_id=recipient.id, qty=60)
        reject_proposal_atomically(session, prop2.id, reviewer_name="Dr. A. Nair", notes="Prefer FEFO")
        with pytest.raises(ConflictError):
            execute_proposal_atomically(session, prop2.id, executor_name="Logistics Lead")


def test_execution_preserves_lineage_expiry_and_supplier(db_env):
    _, SessionMaker = db_env
    with SessionMaker() as session:
        seed_database(session)
        donor_batch = session.execute(
            select(MedicineBatch).where(MedicineBatch.batch_number == "CEF-HUB-EXP19")
        ).scalar_one()
        recipient = session.execute(select(Facility).where(Facility.code == "FAC-CHC-04")).scalar_one()

        prop = _create_proposal(session, code="TP-EXEC-1", batch=donor_batch, to_facility_id=recipient.id, qty=140)
        approve_proposal_atomically(session, prop.id, reviewer_name="Dr. A. Nair")
        executed_prop, child_batch = execute_proposal_atomically(
            session, prop.id, executor_name="Supply Coordinator"
        )

        session.refresh(donor_batch)
        assert executed_prop.status == "EXECUTED"
        assert donor_batch.quantity_on_hand == 400
        assert donor_batch.reserved_qty == 0
        assert child_batch.origin_batch_id == donor_batch.id
        assert child_batch.expiry_date == donor_batch.expiry_date
        assert child_batch.supplier_id == donor_batch.supplier_id
        assert child_batch.facility_id == recipient.id
        assert child_batch.quantity_on_hand == 140

        # Trigger safeguard: inserting lineage batch with altered expiry_date must fail
        tampered = MedicineBatch(
            batch_number="TAMPERED-LINEAGE",
            facility_id=recipient.id,
            medicine_id=donor_batch.medicine_id,
            supplier_id=donor_batch.supplier_id,
            origin_batch_id=donor_batch.id,
            quantity_on_hand=10,
            reserved_qty=0,
            received_date=REFERENCE_DATE,
            expiry_date=donor_batch.expiry_date + timedelta(days=30),
            status="ACTIVE",
        )
        session.add(tampered)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # Audit logs recorded for SEED_DATABASE, APPROVE_TRANSFER, EXECUTE_TRANSFER
        actions = {
            row.action_type
            for row in session.execute(select(DecisionAuditLog)).scalars().all()
        }
        assert {"SEED_DATABASE", "APPROVE_TRANSFER", "EXECUTE_TRANSFER"}.issubset(actions)

        # Clean reset works idempotently
        reset_summary = reset_database(session)
        assert reset_summary["facilities"] == 5
        assert reset_summary["batches"] >= 45
