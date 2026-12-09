"""Pydantic v2 request and response schemas for the MediSupply AI REST API."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail


class DemoResetResponse(BaseModel):
    status: str
    disclaimer: str
    counts: dict[str, int]


# --- Inventory & Criticality ---

class FacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    facility_type: str
    region: str
    latitude: float
    longitude: float
    has_cold_storage: bool
    default_safety_days: int
    active_batches_count: int = 0
    total_available_units: int = 0
    critical_alerts_count: int = 0


class MedicineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sku_code: str
    generic_name: str
    category: str
    dosage_form: str
    unit: str
    storage_requirement: str
    default_criticality: str
    unit_cost_usd: float


class BatchOut(BaseModel):
    id: int
    batch_number: str
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    unit: str
    storage_requirement: str
    supplier_id: int | None
    supplier_name: str | None
    origin_batch_id: int | None
    quantity_on_hand: int
    reserved_qty: int
    available_qty: int
    received_date: date
    expiry_date: date
    days_to_expiry: int
    status: str


class BatchStatusUpdateRequest(BaseModel):
    status: Literal["ACTIVE", "QUARANTINED", "EXPIRED", "DEPLETED"]
    actor_name: str = Field(min_length=2, max_length=100)
    reason: str = Field(min_length=3, max_length=400)


class BatchLineageNode(BaseModel):
    batch_id: int
    batch_number: str
    facility_id: int
    facility_name: str
    medicine_name: str
    supplier_id: int | None
    supplier_name: str | None
    origin_batch_id: int | None
    quantity_on_hand: int
    reserved_qty: int
    received_date: date
    expiry_date: date
    status: str
    depth: int


class BatchLineageResponse(BaseModel):
    requested_batch_id: int
    root_batch_id: int
    preserved_expiry_date: date
    preserved_supplier_id: int | None
    ancestors: list[BatchLineageNode]
    current: BatchLineageNode
    descendants: list[BatchLineageNode]


class CriticalityConfigOut(BaseModel):
    id: int
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    criticality_tier: str
    criticality_weight: float
    min_safety_days: int
    reorder_point_days: int
    configured_by: str
    updated_at: datetime


class CriticalityUpdateRequest(BaseModel):
    criticality_tier: Literal["LIFE_SAVING", "ESSENTIAL", "STANDARD"]
    min_safety_days: int = Field(ge=1, le=60)
    reorder_point_days: int = Field(ge=2, le=90)
    configured_by: str = Field(min_length=2, max_length=100)


# --- Redistribution Workflow ---

class ProposalActionRequest(BaseModel):
    reviewer_name: str = Field(min_length=2, max_length=100)
    notes: str | None = Field(default=None, max_length=500)


class ProposalInvalidateRequest(BaseModel):
    actor_name: str = Field(min_length=2, max_length=100)
    reason: str = Field(min_length=3, max_length=500)


class ProposalExecuteRequest(BaseModel):
    executor_name: str = Field(min_length=2, max_length=100)


class TransferProposalOut(BaseModel):
    id: int
    proposal_code: str
    from_facility_id: int
    from_facility_name: str
    to_facility_id: int
    to_facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    unit: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    proposed_qty: int
    feasibility_score: float
    priority_score: float
    status: str
    donor_dosr_before: float
    donor_dosr_after: float
    recipient_dosr_before: float
    recipient_dosr_after: float
    transit_hours: float
    wastage_prevented_units: int
    reviewed_by: str | None
    reviewed_at: datetime | None
    executed_by: str | None
    executed_at: datetime | None
    invalidated_by: str | None
    invalidated_at: datetime | None
    invalidation_reason: str | None
    review_notes: str | None
    explanation_json: dict[str, Any]
    created_at: datetime


class TransferRejectionOut(BaseModel):
    id: int
    run_id: str
    medicine_id: int
    medicine_name: str
    candidate_donor_id: int
    candidate_donor_name: str
    target_recipient_id: int
    target_recipient_name: str
    batch_id: int | None
    batch_number: str | None
    rejection_code: str
    explanation: str
    metrics_json: dict[str, Any]
    created_at: datetime


class ExecuteTransferResponse(BaseModel):
    proposal: TransferProposalOut
    created_recipient_batch: BatchOut
    lineage_preserved: bool


class SweepStaleResponse(BaseModel):
    checked_count: int
    invalidated_count: int
    released_reserved_units: int
    invalidated_proposal_codes: list[str]


# --- Digital Twin & Counterfactuals ---

class TwinSimulationRequest(BaseModel):
    scenario_type: Literal[
        "NONE",
        "SUPPLIER_DELAY",
        "DEMAND_SURGE",
        "SUDDEN_SHORTAGE",
        "BATCH_EXPIRY",
        "FACILITY_DISRUPTION",
    ] = "SUPPLIER_DELAY"
    horizon_days: int = Field(default=30, ge=7, le=90)
    target_facility_id: int | None = None
    target_medicine_id: int | None = None
    delay_days: int = Field(default=7, ge=1, le=30)
    demand_multiplier: float = Field(default=1.8, ge=1.0, le=5.0)
    shortage_loss_pct: float = Field(default=0.60, ge=0.05, le=0.95)
    accelerated_expiry_days: int = Field(default=3, ge=1, le=21)
    disruption_days: int = Field(default=12, ge=1, le=30)
    shock_start_day: int = Field(default=1, ge=1, le=30)
    shock_end_day: int = Field(default=14, ge=1, le=60)


# --- Procurement & Audit ---

class CreateProcurementOrderRequest(BaseModel):
    facility_id: int
    medicine_id: int
    supplier_id: int
    quantity_ordered: int = Field(ge=1, le=100000)
    urgency: Literal["IMMEDIATE", "HIGH", "ROUTINE"] = "HIGH"
    requested_by: str = Field(min_length=2, max_length=100)
    ai_rationale: str = Field(default="Created from AI net-deficit recommendation.", max_length=1000)


class ProcurementOrderOut(BaseModel):
    id: int
    po_number: str
    facility_id: int
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    supplier_id: int
    supplier_name: str
    quantity_ordered: int
    order_date: date
    expected_arrival_date: date
    status: str
    urgency: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    ai_rationale: str


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime
    actor_name: str
    actor_role: str
    action_type: str
    entity_type: str
    entity_id: int
    previous_state: dict[str, Any] | None
    new_state: dict[str, Any] | None
    summary: str
