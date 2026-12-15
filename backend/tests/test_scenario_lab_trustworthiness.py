"""Tests for Task A.3: Scenario Lab Trustworthiness & Provenance.

Verifies:
1. Reference planning scenarios (/scenarios) bind all returned tiers to a stable artifact ID (ARTIFACT_BENCH_...).
2. Consecutive calls to /scenarios return the identical stable artifact ID (stored artifact identity, not an ephemeral request ID).
3. Hardcoded fallbacks (39 cells, -0.57°C, -0.83°C, 138 cells) are eliminated and endpoint fails closed (HTTP 500)
   if precomputed scenario summary artifact is missing calculation fields or tiers.
4. Diminishing returns (/diminishing-returns) returns a unique simulation run ID (SIM_RUN_...) for provenance tracking.
5. Diminishing returns genuinely calculates physical zero-intervention metrics (0 cells, 0.0°C cooling)
   when candidate query yields 0 rows, distinguishing legitimate zero candidates from invalid input.
6. Invalid inputs to diminishing returns fail closed with HTTP 422.
"""

from __future__ import annotations

import json
from unittest.mock import patch
from fastapi.testclient import TestClient

from backend.app.core.auth import DEV_USERS_DB, User, require_planner_or_admin
from backend.app.main import app


def test_scenarios_endpoint_returns_stable_artifact_id_and_all_fields(test_client: TestClient):
    """Verify /scenarios returns stable ARTIFACT_BENCH_ id and all required calculation fields."""
    resp = test_client.get("/api/v1/interventions/scenarios")
    assert resp.status_code == 200
    scenarios = resp.json()
    assert len(scenarios) == 3

    for sc in scenarios:
        assert "run_id" in sc
        assert "artifact_id" in sc
        assert sc["run_id"].startswith("ARTIFACT_BENCH_")
        assert sc["run_id"] == sc["artifact_id"]
        assert sc["tier"] in ("low", "medium", "high")
        assert sc["treated_cells"] > 0
        assert sc["budget_inr"] > 0
        assert sc["total_cost_inr"] > 0
        assert sc["total_treated_m2"] > 0
        assert len(sc["mean_dlst_treated"]) == 3
        assert len(sc["peak_hotspot_dlst"]) == 3
        assert len(sc["citywide_mean_dlst"]) == 3
        assert "trees_count" in sc["breakdown"]
        assert "cool_roof_m2" in sc["breakdown"]


def test_scenarios_consecutive_calls_return_identical_stable_artifact_id(test_client: TestClient):
    """Verify consecutive executions of /scenarios produce identical artifact IDs (proves stored artifact identity)."""
    resp1 = test_client.get("/api/v1/interventions/scenarios")
    resp2 = test_client.get("/api/v1/interventions/scenarios")
    assert resp1.status_code == 200
    assert resp2.status_code == 200

    run_id1 = resp1.json()[0]["run_id"]
    run_id2 = resp2.json()[0]["run_id"]
    assert run_id1.startswith("ARTIFACT_BENCH_")
    assert run_id2.startswith("ARTIFACT_BENCH_")
    assert run_id1 == run_id2, "Stored artifact scenarios must return identical artifact digest across calls, not random request UUIDs"


def test_scenarios_fails_closed_when_field_missing(test_client: TestClient, tmp_path):
    """Verify /scenarios fails closed with HTTP 500 when a required calculation field is missing (no fallback)."""
    corrupt_summary = {
        "low": {
            "budget_limit": 5000000.0,
            "total_cost": 4972500.0,
            # missing treated_cells!
            "total_treated_m2": 36915.0,
            "pct_city_area_treated": 0.007,
            "mean_dlst_treated": [-0.5, -0.73, -1.0],
            "peak_hotspot_dlst": [-0.54, -0.78, -1.07],
            "citywide_mean_dlst": [-0.0004, -0.0006, -0.0008],
            "breakdown": {"trees_count": 585, "cool_roof_m2": 7500.0},
        },
        "medium": {},
        "high": {},
    }

    val_dir = tmp_path / "docs" / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)
    (val_dir / "scenario_summary.json").write_text(json.dumps(corrupt_summary), encoding="utf-8")

    with patch("backend.app.api.v1.interventions.PROJECT_ROOT", tmp_path):
        resp = test_client.get("/api/v1/interventions/scenarios")
        assert resp.status_code == 500
        detail = resp.json()["detail"]
        assert "missing calculation field" in detail
        assert "treated_cells" in detail


def test_scenarios_fails_closed_when_tier_missing(test_client: TestClient, tmp_path):
    """Verify /scenarios fails closed with HTTP 500 when a tier is missing from artifact."""
    corrupt_summary = {
        "low": {},
        # missing medium and high
    }
    val_dir = tmp_path / "docs" / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)
    (val_dir / "scenario_summary.json").write_text(json.dumps(corrupt_summary), encoding="utf-8")

    with patch("backend.app.api.v1.interventions.PROJECT_ROOT", tmp_path):
        resp = test_client.get("/api/v1/interventions/scenarios")
        assert resp.status_code == 500
        assert "missing" in resp.json()["detail"]


def test_diminishing_returns_returns_simulation_run_id_for_provenance(test_client: TestClient):
    """Verify /diminishing-returns returns unique run_id starting with SIM_RUN_ and changes on new executions."""
    planner = DEV_USERS_DB["planner_officer"]
    app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
    try:
        payload = {
            "budgets_inr": [5000000.0, 10000000.0],
            "max_candidates": 20,
            "target_types": ["tree_canopy", "cool_roof"],
        }
        resp1 = test_client.post("/api/v1/interventions/diminishing-returns", json=payload)
        resp2 = test_client.post("/api/v1/interventions/diminishing-returns", json=payload)
        assert resp1.status_code == 200
        assert resp2.status_code == 200
        data1 = resp1.json()
        data2 = resp2.json()

        assert data1["run_id"].startswith("SIM_RUN_")
        assert data2["run_id"].startswith("SIM_RUN_")
        assert data1["run_id"] != data2["run_id"], "Dynamic simulation runs must produce unique execution IDs"
        assert len(data1["curve_points"]) == 2
        for pt in data1["curve_points"]:
            assert pt["treated_cells_count"] > 0
            assert pt["mean_local_cooling_c"] > 0
            assert pt["treated_area_m2"] > 0
    finally:
        app.dependency_overrides.pop(require_planner_or_admin, None)


def test_diminishing_returns_authentically_handles_zero_candidates(test_client: TestClient):
    """Verify /diminishing-returns genuinely calculates 0 physical metrics when 0 candidates are available."""
    planner = DEV_USERS_DB["planner_officer"]
    app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
    try:
        with patch("sqlalchemy.orm.Session.execute") as mock_exec:
            mock_exec.return_value.all.return_value = []
            payload = {"budgets_inr": [5000000.0]}
            resp = test_client.post("/api/v1/interventions/diminishing-returns", json=payload)
            assert resp.status_code == 200
            data = resp.json()
            assert data["run_id"].startswith("SIM_RUN_")
            assert data["parameters"]["status"] == "ZERO_ELIGIBLE_CANDIDATES"
            assert data["summary"]["status"] == "ZERO_ELIGIBLE_CANDIDATES"
            assert data["summary"]["candidate_pool_size"] == 0
            assert len(data["curve_points"]) == 1
            pt = data["curve_points"][0]
            assert pt["treated_cells_count"] == 0
            assert pt["mean_local_cooling_c"] == 0.0
            assert pt["total_cost_inr"] == 0.0
            assert pt["treated_area_m2"] == 0.0
    finally:
        app.dependency_overrides.pop(require_planner_or_admin, None)


def test_diminishing_returns_invalid_payload_fails_422(test_client: TestClient):
    """Verify /diminishing-returns fails closed with HTTP 422 on invalid schema inputs."""
    planner = DEV_USERS_DB["planner_officer"]
    app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
    try:
        payload = {"target_types": ["invalid_nonexistent_typology"]}
        resp = test_client.post("/api/v1/interventions/diminishing-returns", json=payload)
        assert resp.status_code == 422
    finally:
        app.dependency_overrides.pop(require_planner_or_admin, None)


