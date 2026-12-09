"""Router 2: Inventory Intelligence, Batch Lineage, Status Safeguards, and Criticality Config."""

from datetime import datetime, UTC

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import CRITICALITY_WEIGHTS, REFERENCE_DATE
from app.database import get_db
from app.db_safeguards import record_audit_log, update_batch_status_safely
from app.models import Facility, FacilityMedicineConfig, Medicine, MedicineBatch, Supplier
from app.schemas import (
    BatchLineageNode,
    BatchLineageResponse,
    BatchOut,
    BatchStatusUpdateRequest,
    CriticalityConfigOut,
    CriticalityUpdateRequest,
    FacilityOut,
    MedicineOut,
)
from app.services.forecast_cache import get_cached_network_forecasts

router = APIRouter(prefix="/inventory", tags=["Inventory Intelligence"])


def _batch_to_out(
    b: MedicineBatch,
    fac_map: dict[int, Facility],
    med_map: dict[int, Medicine],
    sup_map: dict[int, Supplier],
) -> BatchOut:
    fac = fac_map[b.facility_id]
    med = med_map[b.medicine_id]
    sup = sup_map.get(b.supplier_id) if b.supplier_id else None
    return BatchOut(
        id=b.id,
        batch_number=b.batch_number,
        facility_id=b.facility_id,
        facility_code=fac.code,
        facility_name=fac.name,
        medicine_id=b.medicine_id,
        sku_code=med.sku_code,
        medicine_name=med.generic_name,
        unit=med.unit,
        storage_requirement=med.storage_requirement,
        supplier_id=b.supplier_id,
        supplier_name=sup.name if sup else None,
        origin_batch_id=b.origin_batch_id,
        quantity_on_hand=b.quantity_on_hand,
        reserved_qty=b.reserved_qty,
        available_qty=b.available_qty,
        received_date=b.received_date,
        expiry_date=b.expiry_date,
        days_to_expiry=(b.expiry_date - REFERENCE_DATE).days,
        status=b.status,
    )


@router.get("/facilities", response_model=list[FacilityOut], summary="List all healthcare facilities")
def list_facilities(db: Session = Depends(get_db)) -> list[FacilityOut]:
    facilities = db.execute(select(Facility).order_by(Facility.id)).scalars().all()
    batches = db.execute(select(MedicineBatch)).scalars().all()
    forecasts = get_cached_network_forecasts(db, reference_date=REFERENCE_DATE)

    out = []
    for fac in facilities:
        active = [
            b for b in batches if b.facility_id == fac.id and b.status == "ACTIVE" and b.expiry_date > REFERENCE_DATE
        ]
        crit = sum(
            1
            for f in forecasts
            if f.facility_id == fac.id and f.stockout_risk in ("CRITICAL", "HIGH")
        )
        out.append(
            FacilityOut(
                id=fac.id,
                code=fac.code,
                name=fac.name,
                facility_type=fac.facility_type,
                region=fac.region,
                latitude=fac.latitude,
                longitude=fac.longitude,
                has_cold_storage=fac.has_cold_storage,
                default_safety_days=fac.default_safety_days,
                active_batches_count=len(active),
                total_available_units=sum(b.available_qty for b in active),
                critical_alerts_count=crit,
            )
        )
    return out


@router.get("/medicines", response_model=list[MedicineOut], summary="List all medicines in catalog")
def list_medicines(db: Session = Depends(get_db)) -> list[MedicineOut]:
    medicines = db.execute(select(Medicine).order_by(Medicine.id)).scalars().all()
    return [MedicineOut.model_validate(m) for m in medicines]


@router.get("/batches", response_model=list[BatchOut], summary="List medicine batches with reservation & expiry info")
def list_batches(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    only_available: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[BatchOut]:
    stmt = select(MedicineBatch)
    if facility_id is not None:
        stmt = stmt.where(MedicineBatch.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(MedicineBatch.medicine_id == medicine_id)
    if status_filter is not None:
        stmt = stmt.where(MedicineBatch.status == status_filter)
    batches = db.execute(stmt.order_by(MedicineBatch.expiry_date.asc(), MedicineBatch.id.asc())).scalars().all()

    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}

    results = []
    for b in batches:
        if only_available and (b.status != "ACTIVE" or b.available_qty <= 0 or b.expiry_date <= REFERENCE_DATE):
            continue
        results.append(_batch_to_out(b, fac_map, med_map, sup_map))
    return results


@router.patch("/batches/{batch_id}/status", response_model=BatchOut, summary="Update batch status with reactivation safeguard")
def patch_batch_status(
    batch_id: int,
    payload: BatchStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> BatchOut:
    updated = update_batch_status_safely(
        db,
        batch_id=batch_id,
        new_status=payload.status,
        actor_name=payload.actor_name,
        reason=payload.reason,
        reference_date=REFERENCE_DATE,
    )
    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s for s in db.execute(select(Supplier)).scalars().all()}
    return _batch_to_out(updated, fac_map, med_map, sup_map)


@router.get("/batches/{batch_id}/lineage", response_model=BatchLineageResponse, summary="Trace medicine batch origin_batch_id lineage")
def get_batch_lineage(batch_id: int, db: Session = Depends(get_db)) -> BatchLineageResponse:
    target = db.get(MedicineBatch, batch_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Batch {batch_id} not found.")

    all_batches = {b.id: b for b in db.execute(select(MedicineBatch)).scalars().all()}
    fac_map = {f.id: f.name for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m.generic_name for m in db.execute(select(Medicine)).scalars().all()}
    sup_map = {s.id: s.name for s in db.execute(select(Supplier)).scalars().all()}

    def to_node(b: MedicineBatch, depth: int) -> BatchLineageNode:
        return BatchLineageNode(
            batch_id=b.id,
            batch_number=b.batch_number,
            facility_id=b.facility_id,
            facility_name=fac_map[b.facility_id],
            medicine_name=med_map[b.medicine_id],
            supplier_id=b.supplier_id,
            supplier_name=sup_map.get(b.supplier_id) if b.supplier_id else None,
            origin_batch_id=b.origin_batch_id,
            quantity_on_hand=b.quantity_on_hand,
            reserved_qty=b.reserved_qty,
            received_date=b.received_date,
            expiry_date=b.expiry_date,
            status=b.status,
            depth=depth,
        )

    # Walk upward to root batch
    ancestors_raw = []
    cur = target
    seen = {cur.id}
    while cur.origin_batch_id is not None and cur.origin_batch_id not in seen:
        parent = all_batches.get(cur.origin_batch_id)
        if parent is None:
            break
        seen.add(parent.id)
        ancestors_raw.append(parent)
        cur = parent
    ancestors_raw.reverse()
    root_batch = ancestors_raw[0] if ancestors_raw else target
    ancestors = [to_node(b, idx - len(ancestors_raw)) for idx, b in enumerate(ancestors_raw)]

    # Walk downward via BFS for all transferred child batches
    children_by_parent: dict[int, list[MedicineBatch]] = {}
    for b in all_batches.values():
        if b.origin_batch_id is not None:
            children_by_parent.setdefault(b.origin_batch_id, []).append(b)

    descendants = []
    queue = [(child, 1) for child in sorted(children_by_parent.get(target.id, []), key=lambda x: x.id)]
    visited_desc = {target.id}
    while queue:
        node_batch, depth = queue.pop(0)
        if node_batch.id in visited_desc:
            continue
        visited_desc.add(node_batch.id)
        descendants.append(to_node(node_batch, depth))
        for ch in sorted(children_by_parent.get(node_batch.id, []), key=lambda x: x.id):
            queue.append((ch, depth + 1))

    return BatchLineageResponse(
        requested_batch_id=target.id,
        root_batch_id=root_batch.id,
        preserved_expiry_date=root_batch.expiry_date,
        preserved_supplier_id=root_batch.supplier_id,
        ancestors=ancestors,
        current=to_node(target, 0),
        descendants=descendants,
    )


@router.get("/criticality-configs", response_model=list[CriticalityConfigOut], summary="List facility-specific medicine criticality policies")
def list_criticality_configs(
    facility_id: int | None = Query(default=None),
    medicine_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[CriticalityConfigOut]:
    stmt = select(FacilityMedicineConfig)
    if facility_id is not None:
        stmt = stmt.where(FacilityMedicineConfig.facility_id == facility_id)
    if medicine_id is not None:
        stmt = stmt.where(FacilityMedicineConfig.medicine_id == medicine_id)
    configs = db.execute(stmt.order_by(FacilityMedicineConfig.facility_id, FacilityMedicineConfig.medicine_id)).scalars().all()

    fac_map = {f.id: f for f in db.execute(select(Facility)).scalars().all()}
    med_map = {m.id: m for m in db.execute(select(Medicine)).scalars().all()}

    return [
        CriticalityConfigOut(
            id=c.id,
            facility_id=c.facility_id,
            facility_code=fac_map[c.facility_id].code,
            facility_name=fac_map[c.facility_id].name,
            medicine_id=c.medicine_id,
            sku_code=med_map[c.medicine_id].sku_code,
            medicine_name=med_map[c.medicine_id].generic_name,
            criticality_tier=c.criticality_tier,
            criticality_weight=c.criticality_weight,
            min_safety_days=c.min_safety_days,
            reorder_point_days=c.reorder_point_days,
            configured_by=c.configured_by,
            updated_at=c.updated_at,
        )
        for c in configs
    ]


@router.patch(
    "/criticality-configs/{facility_id}/{medicine_id}",
    response_model=CriticalityConfigOut,
    summary="Update facility-specific medicine criticality and safety stock policy",
)
def update_criticality_config(
    facility_id: int,
    medicine_id: int,
    payload: CriticalityUpdateRequest,
    db: Session = Depends(get_db),
) -> CriticalityConfigOut:
    if payload.reorder_point_days < payload.min_safety_days:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="reorder_point_days must be greater than or equal to min_safety_days.",
        )

    cfg = db.execute(
        select(FacilityMedicineConfig).where(
            FacilityMedicineConfig.facility_id == facility_id,
            FacilityMedicineConfig.medicine_id == medicine_id,
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Criticality config for facility={facility_id}, medicine={medicine_id} not found.",
        )

    prev_state = {
        "criticality_tier": cfg.criticality_tier,
        "min_safety_days": cfg.min_safety_days,
        "reorder_point_days": cfg.reorder_point_days,
    }
    cfg.criticality_tier = payload.criticality_tier
    cfg.criticality_weight = CRITICALITY_WEIGHTS[payload.criticality_tier]
    cfg.min_safety_days = payload.min_safety_days
    cfg.reorder_point_days = payload.reorder_point_days
    cfg.configured_by = payload.configured_by
    cfg.updated_at = datetime.now(UTC)

    fac = db.get(Facility, facility_id)
    med = db.get(Medicine, medicine_id)

    record_audit_log(
        db,
        actor_name=payload.configured_by,
        actor_role="AUTHORIZED_MEDICAL_PERSONNEL",
        action_type="CONFIG_CRITICALITY",
        entity_type="FACILITY_MEDICINE_CONFIG",
        entity_id=cfg.id,
        previous_state=prev_state,
        new_state={
            "criticality_tier": cfg.criticality_tier,
            "min_safety_days": cfg.min_safety_days,
            "reorder_point_days": cfg.reorder_point_days,
        },
        summary=(
            f"Updated {med.generic_name} at {fac.name} criticality to {cfg.criticality_tier} "
            f"(safety={cfg.min_safety_days}d, reorder={cfg.reorder_point_days}d)."
        ),
    )
    db.commit()
    db.refresh(cfg)

    return CriticalityConfigOut(
        id=cfg.id,
        facility_id=cfg.facility_id,
        facility_code=fac.code,
        facility_name=fac.name,
        medicine_id=cfg.medicine_id,
        sku_code=med.sku_code,
        medicine_name=med.generic_name,
        criticality_tier=cfg.criticality_tier,
        criticality_weight=cfg.criticality_weight,
        min_safety_days=cfg.min_safety_days,
        reorder_point_days=cfg.reorder_point_days,
        configured_by=cfg.configured_by,
        updated_at=cfg.updated_at,
    )
