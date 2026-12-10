"""Phase 3 FastAPI REST integration tests covering all 8 routers, workflows, and safeguards."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.database import create_app_engine, get_db, init_db
from app.main import app
from app.seed_data import seed_database


@pytest.fixture()
def api_client(tmp_path: Path):
    """Isolated SQLite DB wired into FastAPI via dependency override."""
    db_file = tmp_path / "test_phase3_api.db"
    eng = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(eng)
    TestSessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestSessionLocal() as s:
        seed_database(s)

    def _override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, TestSessionLocal
    app.dependency_overrides.clear()
    eng.dispose()


def test_health_openapi_and_command_center(api_client):
    client, _ = api_client

    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "healthy"

    r_openapi = client.get("/openapi.json")
    assert r_openapi.status_code == 200
    assert "/api/v1/redistribution/proposals/generate" in r_openapi.json()["paths"]

    r_cc = client.get("/api/v1/command-center")
    assert r_cc.status_code == 200
    body = r_cc.json()
    assert body["kpis"]["facilities_connected"] == 5
    assert body["kpis"]["critical_stockout_alerts"] >= 2
    assert body["kpis"]["is_simulated_estimate"] is True
    assert "not connected to live hospital" in body["system_disclaimer"].lower()
    assert len(body["network_topology"]["nodes"]) == 5
    assert len(body["network_topology"]["edges"]) == 10
    node_wastage_sum = sum(n["wastage_risk_units"] for n in body["network_topology"]["nodes"])
    assert body["kpis"]["expiring_at_risk_units"] > 0
    assert node_wastage_sum == body["kpis"]["expiring_at_risk_units"]


def test_forecasts_and_expiry_endpoints(api_client):
    client, _ = api_client

    r_fc = client.get("/api/v1/forecasts")
    assert r_fc.status_code == 200
    fc_data = r_fc.json()
    assert fc_data["count"] == 80
    assert fc_data["risk_summary"]["CRITICAL"] >= 2

    top_item = fc_data["items"][0]
    assert top_item["model_mae"] >= 0
    assert top_item["model_rmse"] >= top_item["model_mae"]
    assert len(top_item["backtest_series"]) == 14
    assert len(top_item["forecast_series"]) == 30

    r_exp = client.get("/api/v1/expiry/batches")
    assert r_exp.status_code == 200
    exp_data = r_exp.json()
    assert exp_data["count"] >= 45
    assert exp_data["total_active_projected_unused_units"] > 0

    by_num = {b["batch_number"]: b for b in exp_data["items"]}
    assert by_num["CEF-HUB-EXP19"]["fefo_rank"] == 1
    assert by_num["CEF-HUB-EXP19"]["transfer_eligible"] is True
    assert by_num["CEF-HUB-OLD00"]["transfer_eligible"] is False
    assert by_num["PRP-DST3-QUAR"]["transfer_eligible"] is False


def test_redistribution_lifecycle_lineage_and_safeguards(api_client):
    client, _ = api_client

    # 1. Generate MILP proposals + persisted rejections
    r_gen = client.post("/api/v1/redistribution/proposals/generate")
    assert r_gen.status_code == 200
    gen = r_gen.json()
    assert gen["proposals_generated"] >= 2
    assert gen["rejections_logged"] >= 2

    r_rej = client.get("/api/v1/redistribution/rejections")
    assert r_rej.status_code == 200
    rej_codes = {r["rejection_code"] for r in r_rej.json()}
    assert "DONOR_SAFETY_FLOOR_BREACH" in rej_codes
    assert "BATCH_EXPIRED_OR_QUARANTINED" in rej_codes

    proposals = client.get("/api/v1/redistribution/proposals?status=PROPOSED").json()
    hero = next(
        p for p in proposals
        if p["sku_code"] == "MED-001" and p["batch_number"] == "CEF-HUB-EXP19"
    )
    other = next(p for p in proposals if p["id"] != hero["id"])

    # Cannot execute unapproved proposal
    r_early_exec = client.post(
        f"/api/v1/redistribution/proposals/{hero['id']}/execute",
        json={"executor_name": "Ops Lead"},
    )
    assert r_early_exec.status_code == 409
    assert r_early_exec.json()["error"]["code"] == "EXECUTION_BLOCKED_INVALID_STATUS"

    # 2. Approve hero -> reserves donor stock
    r_app = client.post(
        f"/api/v1/redistribution/proposals/{hero['id']}/approve",
        json={"reviewer_name": "Dr. A. Nair", "notes": "Approve FEFO rescue"},
    )
    assert r_app.status_code == 200
    assert r_app.json()["status"] == "APPROVED"

    donor_batch_before = next(
        b for b in client.get("/api/v1/inventory/batches").json() if b["id"] == hero["batch_id"]
    )
    assert donor_batch_before["reserved_qty"] == hero["proposed_qty"]

    # 3. Execute hero -> updates inventory & preserves origin_batch_id lineage
    r_exec = client.post(
        f"/api/v1/redistribution/proposals/{hero['id']}/execute",
        json={"executor_name": "Supply Coordinator"},
    )
    assert r_exec.status_code == 200
    exec_body = r_exec.json()
    assert exec_body["proposal"]["status"] == "EXECUTED"
    assert exec_body["lineage_preserved"] is True
    child_batch = exec_body["created_recipient_batch"]
    assert child_batch["origin_batch_id"] == hero["batch_id"]
    assert child_batch["expiry_date"] == hero["batch_expiry_date"]

    # Duplicate execution blocked with 409
    r_dup_exec = client.post(
        f"/api/v1/redistribution/proposals/{hero['id']}/execute",
        json={"executor_name": "Supply Coordinator"},
    )
    assert r_dup_exec.status_code == 409

    # Batch lineage endpoint traces parent -> child
    r_lin = client.get(f"/api/v1/inventory/batches/{child_batch['id']}/lineage")
    assert r_lin.status_code == 200
    lin = r_lin.json()
    assert lin["root_batch_id"] == hero["batch_id"]
    assert len(lin["ancestors"]) == 1
    assert lin["ancestors"][0]["batch_id"] == hero["batch_id"]

    # 4. Approve then safely invalidate another proposal -> reservation released atomically
    r_app2 = client.post(
        f"/api/v1/redistribution/proposals/{other['id']}/approve",
        json={"reviewer_name": "Dr. A. Nair"},
    )
    assert r_app2.status_code == 200
    r_inv2 = client.post(
        f"/api/v1/redistribution/proposals/{other['id']}/invalidate",
        json={"actor_name": "QA Lead", "reason": "Manual safety hold"},
    )
    assert r_inv2.status_code == 200
    assert r_inv2.json()["status"] == "INVALIDATED"

    batch2 = next(
        b for b in client.get("/api/v1/inventory/batches").json() if b["id"] == other["batch_id"]
    )
    assert batch2["reserved_qty"] == 0

    # Execution of invalidated proposal blocked
    r_exec_inv = client.post(
        f"/api/v1/redistribution/proposals/{other['id']}/execute",
        json={"executor_name": "Supply Coordinator"},
    )
    assert r_exec_inv.status_code == 409

    # 5. Reject a third proposal -> execution blocked
    third = next(
        (p for p in proposals if p["id"] not in {hero["id"], other["id"]}),
        None,
    )
    if third:
        r_rej3 = client.post(
            f"/api/v1/redistribution/proposals/{third['id']}/reject",
            json={"reviewer_name": "Dr. A. Nair", "notes": "Not required"},
        )
        assert r_rej3.status_code == 200
        assert r_rej3.json()["status"] == "REJECTED"
        assert (
            client.post(
                f"/api/v1/redistribution/proposals/{third['id']}/execute",
                json={"executor_name": "Supply Coordinator"},
            ).status_code
            == 409
        )


def test_inventory_batch_safeguards_sweep_and_criticality(api_client):
    client, _ = api_client

    facilities = client.get("/api/v1/inventory/facilities").json()
    medicines = client.get("/api/v1/inventory/medicines").json()
    assert len(facilities) == 5
    assert len(medicines) == 16

    batches = client.get("/api/v1/inventory/batches").json()
    expired = next(b for b in batches if b["batch_number"] == "CEF-HUB-OLD00")
    quarantined = next(b for b in batches if b["batch_number"] == "PRP-DST3-QUAR")

    # Expired & quarantined batches cannot become ACTIVE
    for bad in (expired, quarantined):
        r_bad = client.patch(
            f"/api/v1/inventory/batches/{bad['id']}/status",
            json={"status": "ACTIVE", "actor_name": "QA Lead", "reason": "Try reactivate"},
        )
        assert r_bad.status_code == 422
        assert r_bad.json()["error"]["code"] == "CANNOT_REACTIVATE_UNSUITABLE_BATCH"

    # Quarantine an approved proposal's donor batch -> sweeps/cascades invalidation & releases stock
    client.post("/api/v1/redistribution/proposals/generate")
    props = client.get("/api/v1/redistribution/proposals?status=PROPOSED").json()
    target = props[0]
    client.post(
        f"/api/v1/redistribution/proposals/{target['id']}/approve",
        json={"reviewer_name": "Dr. A. Nair"},
    )
    r_q = client.patch(
        f"/api/v1/inventory/batches/{target['batch_id']}/status",
        json={"status": "QUARANTINED", "actor_name": "QA Officer", "reason": "Packaging seal breach"},
    )
    assert r_q.status_code == 200
    assert r_q.json()["reserved_qty"] == 0

    updated_prop = next(
        p for p in client.get("/api/v1/redistribution/proposals").json() if p["id"] == target["id"]
    )
    assert updated_prop["status"] == "INVALIDATED"

    # Sweep stale endpoint returns clean summary
    r_sweep = client.post("/api/v1/redistribution/sweep-stale")
    assert r_sweep.status_code == 200
    assert "checked_count" in r_sweep.json()

    # Criticality update endpoint
    cfgs = client.get("/api/v1/inventory/criticality-configs").json()
    assert len(cfgs) == 80
    sample_cfg = cfgs[0]
    r_crit = client.patch(
        f"/api/v1/inventory/criticality-configs/{sample_cfg['facility_id']}/{sample_cfg['medicine_id']}",
        json={
            "criticality_tier": "LIFE_SAVING",
            "min_safety_days": 10,
            "reorder_point_days": 18,
            "configured_by": "Chief Pharmacist",
        },
    )
    assert r_crit.status_code == 200
    assert r_crit.json()["criticality_tier"] == "LIFE_SAVING"


def test_digital_twin_counterfactuals_procurement_xai_and_audit(api_client):
    client, _ = api_client

    # Counterfactuals endpoint
    r_cf = client.get("/api/v1/digital-twin/counterfactuals")
    assert r_cf.status_code == 200
    cf_body = r_cf.json()
    assert cf_body["simulation_label"] == "SIMULATED ESTIMATE"
    assert cf_body["is_simulated_estimate"] is True
    assert cf_body["count"] >= 2

    # Digital Twin simulate all 5 shock modes
    for scenario in (
        "SUPPLIER_DELAY",
        "DEMAND_SURGE",
        "SUDDEN_SHORTAGE",
        "BATCH_EXPIRY",
        "FACILITY_DISRUPTION",
    ):
        r_sim = client.post(
            "/api/v1/digital-twin/simulate",
            json={
                "scenario_type": scenario,
                "horizon_days": 30,
                "target_facility_id": 4,
                "target_medicine_id": 1,
            },
        )
        assert r_sim.status_code == 200
        sim = r_sim.json()
        assert sim["simulation_label"] == "SIMULATED ESTIMATE"
        assert sim["is_simulated_estimate"] is True
        assert set(sim["arms"].keys()) == {
            "no_intervention",
            "ai_redistribution",
            "procurement_intervention",
        }

    # Invalid simulation target returns 404
    r_404 = client.post(
        "/api/v1/digital-twin/simulate",
        json={"scenario_type": "SUPPLIER_DELAY", "target_facility_id": 99999},
    )
    assert r_404.status_code == 404
    assert r_404.json()["error"]["code"] == "NOT_FOUND"

    # Procurement recommendations & PO workflow
    r_proc = client.get("/api/v1/procurement/recommendations")
    assert r_proc.status_code == 200
    recs = r_proc.json()["recommendations"]
    assert len(recs) >= 1
    top_rec = recs[0]

    r_create_po = client.post(
        "/api/v1/procurement/orders",
        json={
            "facility_id": top_rec["facility_id"],
            "medicine_id": top_rec["medicine_id"],
            "supplier_id": top_rec["supplier_id"],
            "quantity_ordered": top_rec["recommended_order_qty"],
            "urgency": top_rec["urgency"],
            "requested_by": "Procurement Officer",
            "ai_rationale": top_rec["ai_rationale"],
        },
    )
    assert r_create_po.status_code == 201
    po = r_create_po.json()
    assert po["status"] == "PROPOSED"

    r_app_po = client.post(
        f"/api/v1/procurement/orders/{po['id']}/approve",
        json={"reviewer_name": "Dr. A. Nair"},
    )
    assert r_app_po.status_code == 200
    assert r_app_po.json()["status"] == "APPROVED"

    # Double-approve PO blocked with 409
    assert (
        client.post(
            f"/api/v1/procurement/orders/{po['id']}/approve",
            json={"reviewer_name": "Dr. A. Nair"},
        ).status_code
        == 409
    )

    # XAI structured decision cards
    r_xai = client.get("/api/v1/xai/decisions")
    assert r_xai.status_code == 200
    xai_items = r_xai.json()["items"]
    assert len(xai_items) >= 2
    card = xai_items[0]
    for field in (
        "what_happened",
        "why_it_happened",
        "affected_facility_and_medicine",
        "influencing_data",
        "recommended_action",
        "expected_impact",
        "limitations_and_safety_restrictions",
    ):
        assert field in card
    assert card["expected_impact"]["label"] == "SIMULATED ESTIMATE"

    # Audit log completeness
    r_audit = client.get("/api/v1/xai/audit-logs")
    assert r_audit.status_code == 200
    actions = {a["action_type"] for a in r_audit.json()}
    assert {"SEED_DATABASE", "CREATE_PO", "APPROVE_PO"}.issubset(actions)

    # Demo reset restores clean seeded baseline
    r_reset = client.post("/api/v1/command-center/demo/reset")
    assert r_reset.status_code == 200
    assert r_reset.json()["status"] == "RESET_COMPLETE"
