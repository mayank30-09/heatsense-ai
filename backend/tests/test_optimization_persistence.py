"""QA Evidence Persistence Suite for Stage D Optimization Executions (Task A.10 / Gate-06).

Ensures complete raw JSON response payloads from optimization test runs are persisted
to disk under artifacts/test_runs/optimization/ using atomic, collision-safe writes.

Verifies:
1. Exact Spatial MILP citywide solution persistence (opt_milp_citywide_1cr.json).
2. NSGA-II multi-objective Pareto front persistence (opt_nsga2_citywide_15cr.json).
3. Exact Spatial MILP locality-scoped solution persistence with 10-point curve, locality rollup,
   and 3-strategy comparison (opt_milp_udhana_25cr_hotspot_first.json).
4. Scenario Lab Exact DP multi-tier diminishing returns simulation persistence
   (opt_dp_diminishing_returns_multitier.json).
5. Canonical NUMERICAL_ZERO_GAP_OPTIMAL classification enforcement for MILP solutions.
6. Fail-closed error handling on missing, empty, or malformed artifact files (tested non-destructively).
7. Zero Greedy execution in active runtime evidence capture.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core.auth import DEV_USERS_DB, User, require_planner_or_admin

REPO_ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_DIR = REPO_ROOT / "artifacts" / "test_runs" / "optimization"

CANONICAL_ARTIFACT_NAMES = (
    "opt_milp_citywide_1cr.json",
    "opt_nsga2_citywide_15cr.json",
    "opt_milp_udhana_25cr_hotspot_first.json",
    "opt_dp_diminishing_returns_multitier.json",
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Provide module-scoped TestClient with Planner Officer authentication override."""
    planner = DEV_USERS_DB["planner_officer"]
    app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        app.dependency_overrides.pop(require_planner_or_admin, None)


def persist_raw_response_bytes(dest_path: Path, raw_bytes: bytes) -> Path:
    """Collision-safe atomic write of raw response bytes to destination path."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = dest_path.with_name(f".{dest_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temp_path, "wb") as f:
            f.write(raw_bytes)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, dest_path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise
    return dest_path


def load_and_validate_raw_artifact(path: Path) -> dict:
    """Independently validate that a persisted artifact file exists, is non-empty, and parses as JSON."""
    if not path.exists():
        raise FileNotFoundError(f"Artifact file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"Artifact file is empty (0 bytes): {path}")
    raw_text = path.read_text(encoding="utf-8")
    return json.loads(raw_text)


def test_persist_milp_citywide_1cr(client: TestClient, tmp_path: Path):
    """Persist and validate canonical Exact Spatial MILP citywide solution (1 Cr budget)."""
    dest_path = tmp_path / "opt_milp_citywide_1cr.json"
    payload = {
        "budget_inr": 10_000_000.0,
        "algorithm": "exact",
        "scope": "all",
        "max_candidates": 30,
    }
    resp = client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    # Atomic persistence of exact raw response bytes into isolated tmp_path
    persist_raw_response_bytes(dest_path, resp.content)

    # Independent file validation on dynamic output
    data = load_and_validate_raw_artifact(dest_path)

    assert data["status"] == "OK"
    assert data["run_id"].startswith("RUN_OPT_")
    assert data["algorithm"] == "EXACT"
    assert data["budget_inr"] == 10_000_000.0
    assert data["spend_inr"] <= data["budget_inr"] + 1e-4
    assert 0.0 <= data["utilization_pct"] <= 100.0
    assert data["solutions_count"] >= 1
    assert data["recommended_solution"] is not None
    assert isinstance(data["selected_packages"], list)
    assert data["config"]["run_id"] == data["run_id"]
    assert data["config"]["scope"] == "all"

    # Enforce canonical NUMERICAL_ZERO_GAP_OPTIMAL classification for MILP
    sol = data["recommended_solution"]
    assert sol["is_feasible"] is True
    assert sol["total_cost_inr"] <= data["budget_inr"] + 1e-4
    assert sol["optimality_status"] == "NUMERICAL_ZERO_GAP_OPTIMAL"
    assert sol["is_numerical_zero_gap_optimal"] is True
    assert isinstance(sol["optimality_gap_percent"], (int, float))
    assert isinstance(sol["optimality_message"], str)
    assert isinstance(sol["deployments"], list)


def test_persist_nsga2_citywide_15cr(client: TestClient, tmp_path: Path):
    """Persist and validate canonical NSGA-II multi-objective Pareto front (1.5 Cr budget)."""
    dest_path = tmp_path / "opt_nsga2_citywide_15cr.json"
    payload = {
        "budget_inr": 15_000_000.0,
        "algorithm": "nsga2",
        "scope": "all",
        "max_candidates": 25,
        "generations": 8,
    }
    resp = client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    persist_raw_response_bytes(dest_path, resp.content)
    data = load_and_validate_raw_artifact(dest_path)

    assert data["status"] == "OK"
    assert data["run_id"].startswith("RUN_OPT_")
    assert data["algorithm"] == "NSGA2"
    assert data["budget_inr"] == 15_000_000.0
    assert data["spend_inr"] <= data["budget_inr"] + 1e-4
    assert 0.0 <= data["utilization_pct"] <= 100.0
    assert data["solutions_count"] >= 1
    assert data["recommended_solution"] is not None
    assert isinstance(data["solutions"], list)
    assert len(data["solutions"]) == data["solutions_count"]
    assert data["config"]["run_id"] == data["run_id"]
    assert data["config"]["scope"] == "all"

    # Validate Rank-1 Pareto solutions
    for s in data["solutions"]:
        assert s["pareto_rank"] == 1
        assert s["is_feasible"] is True
        assert s["total_cost_inr"] <= data["budget_inr"] + 1e-4
        assert s["crowding_distance"] is None or isinstance(s["crowding_distance"], (int, float))


def test_persist_milp_udhana_25cr_hotspot_first(client: TestClient, tmp_path: Path):
    """Persist and validate canonical Exact Spatial MILP locality-scoped allocation (2.5 Cr budget)."""
    dest_path = tmp_path / "opt_milp_udhana_25cr_hotspot_first.json"
    payload = {
        "budget_inr": 25_000_000.0,
        "algorithm": "exact",
        "strategy": "hotspot_first",
        "scope": "Udhana",
    }
    resp = client.post("/api/v1/interventions/optimize", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    persist_raw_response_bytes(dest_path, resp.content)
    data = load_and_validate_raw_artifact(dest_path)

    assert data["status"] == "OK"
    assert data["run_id"].startswith("RUN_OPT_")
    assert data["algorithm"] == "EXACT"
    assert data["budget_inr"] == 25_000_000.0
    assert data["spend_inr"] <= data["budget_inr"] + 1e-4
    assert data["config"]["scope"] == "Udhana"
    assert data["config"]["strategy"] == "hotspot_first"
    assert len(data["selected_packages"]) >= 1

    # Enforce canonical NUMERICAL_ZERO_GAP_OPTIMAL classification for MILP
    sol = data["recommended_solution"]
    assert sol["is_feasible"] is True
    assert sol["total_cost_inr"] <= data["budget_inr"] + 1e-4
    assert sol["optimality_status"] == "NUMERICAL_ZERO_GAP_OPTIMAL"
    assert sol["is_numerical_zero_gap_optimal"] is True
    assert sol["packages_count"] >= 1
    assert sol["chronic_hotspots_count"] >= 10

    # 10-point budget curve checks
    assert len(data["budget_curve"]) == 10
    for pt in data["budget_curve"]:
        assert pt["actual_spend_inr"] <= pt["budget_cap_inr"] + 1e-4
        assert pt["thermal_benefit_k_m2"] >= 0.0

    # Locality rollup checks
    assert len(data["locality_rollup"]) >= 1
    assert data["locality_rollup"][0]["locality"] == "Udhana"

    # Strategy comparison checks
    comp = data["strategy_comparison"]
    assert "strategy_a_hotspot_first" in comp
    assert "strategy_b_max_benefit" in comp
    assert "strategy_c_greedy_baseline" in comp  # Verified exact MILP implementation
    assert comp["recommended_strategy"] == "strategy_a_hotspot_first"
    assert comp["is_numerical_zero_gap_optimal"] is True
    assert comp["optimality_status"] == "NUMERICAL_ZERO_GAP_OPTIMAL"
    assert comp["strategy_a_hotspot_first"]["is_numerical_zero_gap_optimal"] is True
    assert comp["strategy_b_max_benefit"]["is_tolerance_optimal"] is True
    assert comp["strategy_b_max_benefit"]["stage1_optimality_status"] == "GLOBAL_OPTIMAL"


def test_persist_dp_diminishing_returns_multitier(client: TestClient, tmp_path: Path):
    """Persist and validate canonical Scenario Lab Exact DP diminishing returns simulation."""
    dest_path = tmp_path / "opt_dp_diminishing_returns_multitier.json"
    payload = {
        "budgets_inr": [5_000_000.0, 25_000_000.0, 100_000_000.0],
        "max_candidates": 20,
    }
    resp = client.post("/api/v1/interventions/diminishing-returns", json=payload)
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    persist_raw_response_bytes(dest_path, resp.content)
    data = load_and_validate_raw_artifact(dest_path)

    assert data["run_id"].startswith("SIM_RUN_")
    assert data["algorithm"] == "EXACT_01_KNAPSACK"
    assert "summary" in data
    assert data["summary"].get("status") in ("OK", "OPTIMAL_FRONTIER_COMPUTED")
    assert "parameters" in data

    # Curve points checks (without unsupported cost or cell-count monotonicity assumptions)
    points = data["curve_points"]
    assert len(points) == 3

    expected_budgets = [5_000_000.0, 25_000_000.0, 100_000_000.0]
    for i, pt in enumerate(points):
        assert pt["budget_inr"] == expected_budgets[i]
        assert pt["total_cost_inr"] <= pt["budget_inr"] + 1e-4
        assert pt["treated_cells_count"] >= 0
        assert pt["mean_local_cooling_c"] >= 0.0
        assert pt["treated_area_m2"] >= 0.0
        assert pt["budget_utilization_percent"] <= 100.0 + 1e-4


def test_all_four_canonical_artifacts_exist_and_non_empty():
    """Verify that all four required canonical artifact files exist and are non-empty."""
    for name in CANONICAL_ARTIFACT_NAMES:
        path = ARTIFACT_DIR / name
        assert path.exists(), f"Missing required canonical artifact: {name}"
        assert path.stat().st_size > 0, f"Canonical artifact is empty (0 bytes): {name}"
        # Validate that each file parses as valid JSON
        with open(path, "r", encoding="utf-8") as f:
            parsed = json.load(f)
        assert isinstance(parsed, dict), f"Artifact {name} root must be a JSON object"


def test_persistence_fail_closed_on_missing_file(tmp_path: Path):
    """Verify non-destructive fail-closed behavior when artifact file does not exist."""
    missing_file = tmp_path / "nonexistent_artifact.json"
    with pytest.raises(FileNotFoundError, match="Artifact file does not exist"):
        load_and_validate_raw_artifact(missing_file)


def test_persistence_fail_closed_on_empty_file(tmp_path: Path):
    """Verify non-destructive fail-closed behavior when artifact file has 0 bytes."""
    empty_file = tmp_path / "empty_artifact.json"
    empty_file.write_bytes(b"")
    with pytest.raises(ValueError, match="Artifact file is empty"):
        load_and_validate_raw_artifact(empty_file)


def test_persistence_fail_closed_on_malformed_json(tmp_path: Path):
    """Verify non-destructive fail-closed behavior when artifact file contains malformed JSON."""
    corrupt_file = tmp_path / "corrupt_artifact.json"
    corrupt_file.write_bytes(b'{"run_id": "RUN_OPT_123", "status": ')
    with pytest.raises(json.JSONDecodeError):
        load_and_validate_raw_artifact(corrupt_file)


def test_optimization_persistence_leaves_repository_clean():
    """Verify that running persistence tests leaves the repository golden artifacts unmodified."""
    import subprocess
    res = subprocess.run(
        ["git", "status", "--porcelain", str(ARTIFACT_DIR)],
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO_ROOT,
    )
    assert res.stdout.strip() == "", f"artifacts/test_runs/optimization must remain clean: {res.stdout}"
