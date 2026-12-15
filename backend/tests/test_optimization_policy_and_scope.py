"""Tests for Phase 3 Task A.4: Two-Algorithm Optimization Policy & Scope Validation (DEF-04, DEF-05).

Verifies:
1. Two-algorithm policy: 'exact' and 'nsga2' succeed with HTTP 200.
2. Rejection of 'greedy' and 'baseline_greedy' with HTTP 400 naming 'exact' and 'nsga2'.
3. Rejection of unknown algorithms with HTTP 400 naming 'exact' and 'nsga2'.
4. Scope validation (DEF-05):
   - 'all' accepted.
   - Canonical localities from get_available_areas (stage_c_grid_cells) accepted.
   - Unknown/misspelled localities rejected with HTTP 422 listing valid options.
   - Valid scope filtering actually restricts candidates.
5. Diminishing returns (/diminishing-returns):
   - Uses Exact DP (EXACT_01_KNAPSACK).
   - Enforces cell exclusivity (zero duplicate cells across candidate selections).
   - Produces valid monotonic budget curves.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.main import app
from backend.app.core.auth import DEV_USERS_DB, User, UserRole, require_planner_or_admin
from gis.interventions.clustering import get_available_areas


@pytest.fixture(scope="module")
def planner_client():
    """Create test client authenticated as planner officer."""
    planner = DEV_USERS_DB["planner_officer"]
    app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.pop(require_planner_or_admin, None)


def test_optimization_policy_exact_success(planner_client: TestClient):
    """Verify 'exact' algorithm succeeds with HTTP 200."""
    payload = {
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": "all",
        "max_candidates": 30,
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()
    assert data["algorithm"] == "EXACT"
    assert data["solutions_count"] >= 1
    assert data["recommended_solution"] is not None
    assert data["recommended_solution"]["is_feasible"] is True
    assert data["recommended_solution"]["total_cost_inr"] <= payload["budget_inr"]


def test_optimization_policy_nsga2_success(planner_client: TestClient):
    """Verify 'nsga2' algorithm succeeds with HTTP 200."""
    payload = {
        "budget_inr": 15000000.0,
        "algorithm": "nsga2",
        "scope": "all",
        "generations": 5,
        "max_candidates": 20,
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()
    assert data["algorithm"] == "NSGA2"
    assert data["solutions_count"] >= 1
    for sol in data["solutions"]:
        assert sol["is_feasible"] is True
        assert sol["total_cost_inr"] <= payload["budget_inr"]


def test_optimization_policy_greedy_rejected_with_400(planner_client: TestClient):
    """Verify 'greedy' is rejected with HTTP 400 and names supported algorithms."""
    for algo_variant in ("greedy", "baseline_greedy", "GREEDY", "Baseline-Greedy"):
        payload = {
            "budget_inr": 10000000.0,
            "algorithm": algo_variant,
            "scope": "all",
        }
        resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
        assert resp.status_code == 400, f"Expected 400 for '{algo_variant}', got {resp.status_code}: {resp.text}"
        detail = resp.json()["detail"].lower()
        assert "exact" in detail, f"Expected 'exact' mentioned in error: {detail}"
        assert "nsga2" in detail, f"Expected 'nsga2' mentioned in error: {detail}"


def test_optimization_policy_unknown_algorithm_rejected_with_400(planner_client: TestClient):
    """Verify unknown algorithm is rejected with HTTP 400 and names supported algorithms."""
    payload = {
        "budget_inr": 10000000.0,
        "algorithm": "simulated_annealing",
        "scope": "all",
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 400, f"Expected 400, got {resp.status_code}: {resp.text}"
    detail = resp.json()["detail"].lower()
    assert "exact" in detail
    assert "nsga2" in detail


def test_scope_validation_all_accepted(planner_client: TestClient):
    """Verify scope 'all' (citywide municipal domain) is accepted with HTTP 200."""
    payload = {
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": "all",
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["config"]["scope"] == "all"
    assert data["candidate_count"] > 0


def test_scope_validation_canonical_locality_accepted(planner_client: TestClient, db_session: Session):
    """Verify real locality from stage_c_grid_cells is accepted with HTTP 200."""
    areas = get_available_areas(db_session, min_hpi=0.0)
    assert len(areas) > 0, "Expected at least one canonical locality in database"
    sample_locality = areas[0]["locality"]

    payload = {
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": sample_locality,
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["config"]["scope"] == sample_locality


def test_scope_validation_actually_filters_candidates(planner_client: TestClient, db_session: Session):
    """Verify scope selection genuinely filters candidate packages rather than ignoring scope."""
    # Run with scope='all'
    resp_all = planner_client.post("/api/v1/interventions/optimize", json={
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": "all",
    })
    assert resp_all.status_code == 200
    all_count = resp_all.json()["candidate_count"]

    # Run with scope='Udhana'
    resp_udhana = planner_client.post("/api/v1/interventions/optimize", json={
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": "Udhana",
    })
    assert resp_udhana.status_code == 200
    udhana_count = resp_udhana.json()["candidate_count"]

    assert all_count > udhana_count, f"Scope 'all' ({all_count}) should have more candidates than 'Udhana' ({udhana_count})"
    assert udhana_count > 0, "Udhana should have valid candidates"


def test_scope_validation_unknown_locality_fails_closed_422(planner_client: TestClient):
    """Verify unknown or misspelled locality fails closed with HTTP 422 listing canonical localities."""
    for bad_scope in ("NonExistentLocality123", "Fake_Ward_XYZ", "Atlantis"):
        payload = {
            "budget_inr": 10000000.0,
            "algorithm": "exact",
            "scope": bad_scope,
        }
        resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
        assert resp.status_code == 422, f"Expected 422 for '{bad_scope}', got {resp.status_code}: {resp.text}"
        detail = resp.json()["detail"]
        assert "Invalid scope" in detail
        assert "canonical localities" in detail
        assert "all" in detail


def test_diminishing_returns_uses_exact_dp_and_preserves_contracts(planner_client: TestClient):
    """Verify /diminishing-returns runs Exact DP and returns EXACT_01_KNAPSACK."""
    payload = {
        "budgets_inr": [5000000.0, 15000000.0, 30000000.0],
        "max_candidates": 30,
        "target_types": ["tree_canopy", "cool_roof"],
    }
    resp = planner_client.post("/api/v1/interventions/diminishing-returns", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["algorithm"] == "EXACT_01_KNAPSACK"
    assert data["run_id"].startswith("SIM_RUN_")
    assert len(data["curve_points"]) == 3

    # Verify monotonic properties of diminishing returns curve
    pts = data["curve_points"]
    for i in range(len(pts) - 1):
        assert pts[i]["budget_inr"] < pts[i + 1]["budget_inr"]
        assert pts[i]["total_cost_inr"] <= pts[i + 1]["total_cost_inr"]
        assert pts[i]["treated_cells_count"] <= pts[i + 1]["treated_cells_count"]
        assert pts[i]["treated_area_m2"] <= pts[i + 1]["treated_area_m2"]
        assert pts[i]["total_cost_inr"] <= pts[i]["budget_inr"]


def test_multi_typology_spatial_exclusivity_zero_duplicates(planner_client: TestClient):
    """Verify package-level optimization strictly guarantees zero duplicate cells across multi-typology packages."""
    payload = {
        "budget_inr": 25000000.0,
        "algorithm": "exact",
        "scope": "Udhana",
        "target_types": ["tree_canopy", "cool_roof"],
    }
    resp = planner_client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    pkgs = data.get("selected_packages", [])
    assert len(pkgs) > 0, "Expected selected packages"
    all_cells = [cid for p in pkgs for cid in p.get("cell_ids", [])]
    unique_cells = set(all_cells)
    assert len(all_cells) == len(unique_cells), f"Duplicate cells detected in multi-typology packages: {len(all_cells) - len(unique_cells)} duplicates"


def test_all_24_canonical_localities_parameterized(planner_client: TestClient):
    """Verify all 24 canonical locality scopes from /areas succeed and return exclusive locality candidates."""
    areas_resp = planner_client.get("/api/v1/interventions/areas")
    assert areas_resp.status_code == 200
    areas = areas_resp.json()
    localities = [a["area_name"] for a in areas]
    assert len(localities) == 23, f"Expected 23 named localities, got {len(localities)}"

    for loc in localities:
        resp = planner_client.post("/api/v1/interventions/optimize", json={
            "budget_inr": 10000000.0,
            "algorithm": "exact",
            "scope": loc,
        })
        assert resp.status_code == 200, f"Failed for locality '{loc}': {resp.text}"
        data = resp.json()
        assert data["config"]["scope"] == loc
        for p in data.get("selected_packages", []):
            assert p["locality"] == loc, f"Package locality '{p['locality']}' does not match requested scope '{loc}'"

    # Also test citywide scope 'all'
    resp_all = planner_client.post("/api/v1/interventions/optimize", json={
        "budget_inr": 10000000.0,
        "algorithm": "exact",
        "scope": "all",
    })
    assert resp_all.status_code == 200
    assert resp_all.json()["config"]["scope"] == "all"

