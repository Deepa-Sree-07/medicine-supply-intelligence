"""SQLAlchemy ORM definitions for all 11 MediSupply AI database tables."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Facility(Base):
    """Healthcare facility node in the regional supply network."""

    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(40), nullable=False)
    region: Mapped[str] = mapped_column(String(80), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    has_cold_storage: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    default_safety_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)

    __table_args__ = (
        CheckConstraint(
            "facility_type IN ('TERTIARY_HUB', 'DISTRICT_HOSPITAL', 'COMMUNITY_HEALTH_CENTER')",
            name="ck_facility_type",
        ),
        CheckConstraint("default_safety_days >= 1", name="ck_facility_safety_days_pos"),
    )

    criticality_configs = relationship("FacilityMedicineConfig", back_populates="facility")
    batches = relationship("MedicineBatch", back_populates="facility")


class Medicine(Base):
    """Medicine SKU catalog with clinical criticality defaults and storage constraints."""

    __tablename__ = "medicines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    generic_name: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    dosage_form: Mapped[str] = mapped_column(String(60), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_requirement: Mapped[str] = mapped_column(String(32), nullable=False)
    default_criticality: Mapped[str] = mapped_column(String(24), nullable=False)
    unit_cost_usd: Mapped[float] = mapped_column(Float, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "storage_requirement IN ('AMBIENT', 'COLD_CHAIN_2_8C')",
            name="ck_medicine_storage_req",
        ),
        CheckConstraint(
            "default_criticality IN ('LIFE_SAVING', 'ESSENTIAL', 'STANDARD')",
            name="ck_medicine_default_crit",
        ),
        CheckConstraint("unit_cost_usd >= 0", name="ck_medicine_unit_cost"),
    )

    criticality_configs = relationship("FacilityMedicineConfig", back_populates="medicine")
    batches = relationship("MedicineBatch", back_populates="medicine")


class FacilityMedicineConfig(Base):
    """Facility-specific medicine criticality tier and safety stock policy."""

    __tablename__ = "facility_medicine_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False
    )
    criticality_tier: Mapped[str] = mapped_column(String(24), nullable=False)
    criticality_weight: Mapped[float] = mapped_column(Float, nullable=False)
    min_safety_days: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_point_days: Mapped[int] = mapped_column(Integer, nullable=False)
    configured_by: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC))

    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", name="uq_facility_medicine_config"),
        CheckConstraint(
            "criticality_tier IN ('LIFE_SAVING', 'ESSENTIAL', 'STANDARD')",
            name="ck_fmc_criticality_tier",
        ),
        CheckConstraint("criticality_weight > 0", name="ck_fmc_weight_pos"),
        CheckConstraint("min_safety_days >= 1", name="ck_fmc_safety_days_pos"),
        CheckConstraint("reorder_point_days >= min_safety_days", name="ck_fmc_reorder_ge_safety"),
    )

    facility = relationship("Facility", back_populates="criticality_configs")
    medicine = relationship("Medicine", back_populates="criticality_configs")


class Supplier(Base):
    """Pharmaceutical vendor supplying facilities with defined lead times."""

    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    base_lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    supports_cold_chain: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    min_order_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=20)

    __table_args__ = (
        CheckConstraint("base_lead_time_days >= 1", name="ck_supplier_lead_time"),
        CheckConstraint(
            "reliability_score >= 0.0 AND reliability_score <= 1.0",
            name="ck_supplier_reliability",
        ),
        CheckConstraint("min_order_qty >= 1", name="ck_supplier_moq"),
    )


class MedicineBatch(Base):
    """Batch-level inventory with reservation locking and origin_batch_id lineage."""

    __tablename__ = "medicine_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="RESTRICT"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=True
    )
    origin_batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("medicine_batches.id", ondelete="RESTRICT"), nullable=True
    )
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")

    __table_args__ = (
        CheckConstraint("quantity_on_hand >= 0", name="ck_batch_qty_non_negative"),
        CheckConstraint("reserved_qty >= 0", name="ck_batch_reserved_non_negative"),
        CheckConstraint("reserved_qty <= quantity_on_hand", name="ck_batch_reserved_le_qty"),
        CheckConstraint(
            "status IN ('ACTIVE', 'QUARANTINED', 'EXPIRED', 'DEPLETED')",
            name="ck_batch_status",
        ),
        Index("ix_batch_facility_med_expiry", "facility_id", "medicine_id", "expiry_date"),
    )

    facility = relationship("Facility", back_populates="batches")
    medicine = relationship("Medicine", back_populates="batches")
    supplier = relationship("Supplier")
    origin_batch = relationship("MedicineBatch", remote_side=[id], backref="child_batches")

    @property
    def available_qty(self) -> int:
        """Unreserved stock on hand."""
        return max(0, self.quantity_on_hand - self.reserved_qty)


class ConsumptionRecord(Base):
    """Historical daily consumption log per facility and medicine."""

    __tablename__ = "consumption_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False
    )
    record_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_consumed: Mapped[int] = mapped_column(Integer, nullable=False)
    demand_pattern_tag: Mapped[str] = mapped_column(String(32), nullable=False)

    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "record_date", name="uq_consumption_daily"),
        CheckConstraint("quantity_consumed >= 0", name="ck_consumption_non_negative"),
        Index("ix_consumption_lookup", "facility_id", "medicine_id", "record_date"),
    )


class FacilityDistance(Base):
    """Inter-facility logistics edges with transit time and cold-chain capability."""

    __tablename__ = "facility_distances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    to_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    transit_hours: Mapped[float] = mapped_column(Float, nullable=False)
    cold_chain_capable_route: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("from_facility_id", "to_facility_id", name="uq_facility_distance_edge"),
        CheckConstraint("from_facility_id != to_facility_id", name="ck_distance_no_self_loop"),
        CheckConstraint("distance_km > 0", name="ck_distance_pos"),
        CheckConstraint("transit_hours > 0", name="ck_transit_pos"),
    )


class TransferProposal(Base):
    """Redistribution proposal with approval, reservation, invalidation, and execution states."""

    __tablename__ = "transfer_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    from_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="RESTRICT"), nullable=False
    )
    to_facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="RESTRICT"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="RESTRICT"), nullable=False
    )
    batch_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicine_batches.id", ondelete="RESTRICT"), nullable=False
    )
    proposed_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    feasibility_score: Mapped[float] = mapped_column(Float, nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PROPOSED")
    donor_dosr_before: Mapped[float] = mapped_column(Float, nullable=False)
    donor_dosr_after: Mapped[float] = mapped_column(Float, nullable=False)
    recipient_dosr_before: Mapped[float] = mapped_column(Float, nullable=False)
    recipient_dosr_after: Mapped[float] = mapped_column(Float, nullable=False)
    transit_hours: Mapped[float] = mapped_column(Float, nullable=False)
    wastage_prevented_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    executed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    invalidated_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    invalidation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC))

    __table_args__ = (
        CheckConstraint("from_facility_id != to_facility_id", name="ck_transfer_no_self_loop"),
        CheckConstraint("proposed_qty > 0", name="ck_transfer_qty_pos"),
        CheckConstraint(
            "status IN ('PROPOSED', 'APPROVED', 'REJECTED', 'EXECUTED', 'INVALIDATED')",
            name="ck_transfer_status",
        ),
        CheckConstraint("wastage_prevented_units >= 0", name="ck_transfer_wastage_non_neg"),
        # Prevent duplicate active (PROPOSED or APPROVED) transfers for the same batch and recipient.
        Index(
            "uq_active_transfer_batch_recipient",
            "batch_id",
            "to_facility_id",
            unique=True,
            sqlite_where=text("status IN ('PROPOSED', 'APPROVED')"),
        ),
    )


class TransferRejectionLog(Base):
    """Audit record explaining why candidate donors or batches were rejected during optimization."""

    __tablename__ = "transfer_rejection_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False
    )
    candidate_donor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    target_recipient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("medicine_batches.id", ondelete="SET NULL"), nullable=True
    )
    rejection_code: Mapped[str] = mapped_column(String(48), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: datetime.now(UTC))


class ProcurementOrder(Base):
    """Open, in-transit, and AI-recommended supplier procurement orders."""

    __tablename__ = "procurement_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    po_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    facility_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("facilities.id", ondelete="RESTRICT"), nullable=False
    )
    medicine_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medicines.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    quantity_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_arrival_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PROPOSED")
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="ROUTINE")
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (
        CheckConstraint("quantity_ordered > 0", name="ck_po_qty_pos"),
        CheckConstraint(
            "status IN ('PROPOSED', 'APPROVED', 'IN_TRANSIT', 'DELIVERED', 'REJECTED')",
            name="ck_po_status",
        ),
        CheckConstraint(
            "urgency IN ('IMMEDIATE', 'HIGH', 'ROUTINE')",
            name="ck_po_urgency",
        ),
    )


class DecisionAuditLog(Base):
    """Immutable append-only audit trail for approvals, rejections, invalidations, executions, and edits."""

    __tablename__ = "decision_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC), index=True
    )
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(60), nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
