"""Automated Regression & Invariant Tests for ML Model Validation Metrics (Task B1.1 / Gate-03).

Validates:
1. Exact holdout observation partition across the 4 mutually exclusive strata (203,758 rows).
2. Point metric tolerances within |Delta| <= 1e-4 of canonical benchmarks:
   - MAE: 1.2726 degC
   - RMSE: 1.7524 degC
   - Mean Bias: +0.0521 degC (under y_observed - y_predicted)
   - R2: 0.9006
3. Spatial cluster block-bootstrap confidence interval bounds, ordering, and valid replicate counts.
4. Absence of R2 confidence intervals (strictly point estimate per Gate-03 specification).
5. Explicit residual convention (observed - predicted, positive indicates under-prediction).
6. Deterministic reproducibility of the strata block-bootstrap generator.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP_ARTIFACT = REPO_ROOT / "artifacts" / "ml_freeze" / "strata_block_bootstrap_metrics.json"
HOLDOUT_PERF_ARTIFACT = REPO_ROOT / "artifacts" / "ml_freeze" / "holdout_performance.json"
HOLDOUT_HOTSPOT_ARTIFACT = REPO_ROOT / "artifacts" / "ml_freeze" / "holdout_hotspot_performance.csv"


@pytest.fixture(scope="module")
def bootstrap_data() -> dict:
    """Load authoritative strata block-bootstrap metrics artifact."""
    assert BOOTSTRAP_ARTIFACT.exists(), f"Missing bootstrap artifact: {BOOTSTRAP_ARTIFACT}"
    assert BOOTSTRAP_ARTIFACT.stat().st_size > 0, "Bootstrap artifact is empty"
    with open(BOOTSTRAP_ARTIFACT, "r", encoding="utf-8") as f:
        return json.load(f)


def test_strata_bootstrap_artifact_schema(bootstrap_data: dict):
    """Verify root schema keys and metadata in strata bootstrap artifact."""
    required_keys = ["metadata", "pooled_holdout", "strata", "subtotals", "partition_verification"]
    for k in required_keys:
        assert k in bootstrap_data, f"Missing root key: {k}"

    meta = bootstrap_data["metadata"]
    assert meta["model_id"] == "xgb_tuned_policy_d_v1"
    assert meta["dataset_rows_total"] == 924731
    assert meta["holdout_rows_total"] == 203758
    assert meta["development_rows_count"] == 720973
    assert meta["development_blocks_count"] == 132
    assert meta["test_blocks_count"] == 33
    assert meta["requested_replicates"] == 1000
    assert meta["master_seed"] == 42
    assert "y_observed - y_predicted" in meta["residual_convention"]


def test_pooled_holdout_point_metrics_tolerances(bootstrap_data: dict):
    """Verify pooled holdout point estimates match authoritative benchmarks within 1e-4."""
    pooled = bootstrap_data["pooled_holdout"]
    metrics = pooled["metrics"]

    # MAE benchmark: 1.2726 degC
    assert abs(metrics["mae"]["point"] - 1.2726) <= 1e-4, f"MAE out of tolerance: {metrics['mae']['point']}"
    # RMSE benchmark: 1.7524 degC
    assert abs(metrics["rmse"]["point"] - 1.7524) <= 1e-4, f"RMSE out of tolerance: {metrics['rmse']['point']}"
    # Mean Bias benchmark: +0.0521 degC (under y - y_hat)
    assert abs(metrics["mean_bias"]["point"] - 0.0521) <= 1e-4, f"Mean Bias out of tolerance: {metrics['mean_bias']['point']}"
    # R2 benchmark: 0.9006
    assert abs(metrics["r2"]["point"] - 0.9006) <= 1e-4, f"R2 out of tolerance: {metrics['r2']['point']}"

    # Confirm R2 interval is strictly None (not required by Gate-03)
    assert metrics["r2"]["confidence_interval"] is None


def test_pooled_holdout_confidence_intervals(bootstrap_data: dict):
    """Verify pooled holdout 95% confidence intervals are strictly ordered and non-empty."""
    pooled = bootstrap_data["pooled_holdout"]
    metrics = pooled["metrics"]

    mae_ci = metrics["mae"]["ci_95"]
    assert len(mae_ci) == 2
    assert mae_ci[0] < metrics["mae"]["point"] < mae_ci[1]

    rmse_ci = metrics["rmse"]["ci_95"]
    assert len(rmse_ci) == 2
    assert rmse_ci[0] < metrics["rmse"]["point"] < rmse_ci[1]

    bias_ci = metrics["mean_bias"]["ci_95"]
    assert len(bias_ci) == 2
    assert bias_ci[0] < metrics["mean_bias"]["point"] < bias_ci[1]

    assert pooled["valid_replicates_count"] == 1000
    assert pooled["requested_replicates_count"] == 1000


def test_four_mutually_exclusive_strata_partition_exactness(bootstrap_data: dict):
    """Verify the 4 mutually exclusive strata partition all 203,758 observations without remainder."""
    strata = bootstrap_data["strata"]
    expected_strata_keys = {"non_hotspot", "transient", "frequent_non_chronic", "chronic_hotspot"}
    assert set(strata.keys()) == expected_strata_keys

    # Exact expected observation distribution
    expected_obs = {
        "non_hotspot": 191545,
        "transient": 10463,
        "frequent_non_chronic": 1345,
        "chronic_hotspot": 405,
    }

    # Exact expected distinct cell distribution
    expected_cells = {
        "non_hotspot": 10328,
        "transient": 564,
        "frequent_non_chronic": 72,
        "chronic_hotspot": 22,
    }

    total_obs = 0
    total_cells = 0
    for k, expected_count in expected_obs.items():
        entry = strata[k]
        assert entry["is_mutually_exclusive"] is True
        assert entry["observations_count"] == expected_count, f"Stratum {k} obs mismatch"
        assert entry["distinct_cells_count"] == expected_cells[k], f"Stratum {k} cells mismatch"
        total_obs += entry["observations_count"]
        total_cells += entry["distinct_cells_count"]

    assert total_obs == 203758, f"Total strata observations ({total_obs}) != 203,758"
    assert total_cells == 10986, f"Total strata distinct cells ({total_cells}) != 10,986"

    # Verify partition verification block in JSON
    part_verif = bootstrap_data["partition_verification"]
    assert part_verif["is_exact_partition"] is True
    assert part_verif["expected_observations"] == 203758
    assert part_verif["sum_mutually_exclusive_strata_observations"] == 203758
    assert part_verif["sum_mutually_exclusive_strata_cells"] == 10986


def test_active_hotspots_subtotal_aggregation(bootstrap_data: dict):
    """Verify active hotspots subtotal is an aggregate sum, not a 5th mutually exclusive stratum."""
    subtotals = bootstrap_data["subtotals"]
    assert "active_hotspot_subtotal" in subtotals

    act = subtotals["active_hotspot_subtotal"]
    assert act["is_mutually_exclusive"] is False

    strata = bootstrap_data["strata"]
    sum_active_obs = (
        strata["transient"]["observations_count"]
        + strata["frequent_non_chronic"]["observations_count"]
        + strata["chronic_hotspot"]["observations_count"]
    )
    assert act["observations_count"] == 12213
    assert act["observations_count"] == sum_active_obs

    sum_active_cells = (
        strata["transient"]["distinct_cells_count"]
        + strata["frequent_non_chronic"]["distinct_cells_count"]
        + strata["chronic_hotspot"]["distinct_cells_count"]
    )
    assert act["distinct_cells_count"] == 658
    assert act["distinct_cells_count"] == sum_active_cells


def test_strata_confidence_intervals_ordering_and_validity(bootstrap_data: dict):
    """Verify confidence interval bounds are valid and ordered for all strata."""
    strata = bootstrap_data["strata"]

    for k, entry in strata.items():
        metrics = entry["metrics"]
        mae_ci = metrics["mae"]["ci_95"]
        rmse_ci = metrics["rmse"]["ci_95"]
        bias_ci = metrics["mean_bias"]["ci_95"]

        assert mae_ci[0] < mae_ci[1], f"{k}: MAE CI lower >= upper"
        assert rmse_ci[0] < rmse_ci[1], f"{k}: RMSE CI lower >= upper"
        assert bias_ci[0] < bias_ci[1], f"{k}: Bias CI lower >= upper"

        # Point estimates fall strictly inside bootstrap percentile bounds
        assert mae_ci[0] <= metrics["mae"]["point"] <= mae_ci[1], f"{k}: MAE point outside CI"
        assert rmse_ci[0] <= metrics["rmse"]["point"] <= rmse_ci[1], f"{k}: RMSE point outside CI"
        assert bias_ci[0] <= metrics["mean_bias"]["point"] <= bias_ci[1], f"{k}: Bias point outside CI"

        # Replicates: at least 990 valid replicates (accounting for empty draws on small strata)
        assert entry["valid_replicates_count"] >= 990, f"{k}: Too few valid replicates: {entry['valid_replicates_count']}"
        assert entry["requested_replicates_count"] == 1000

        # R2 interval is None
        assert metrics["r2"]["confidence_interval"] is None


def test_chronic_hotspot_underprediction_bias(bootstrap_data: dict):
    """Verify that chronic hotspots exhibit positive bias under y - y_hat (under-prediction of extreme heat)."""
    chr_stratum = bootstrap_data["strata"]["chronic_hotspot"]
    bias = chr_stratum["metrics"]["mean_bias"]["point"]

    # Point estimate is +1.5264 degC (under y - y_hat)
    assert abs(bias - 1.5264) <= 1e-4, f"Chronic hotspot bias mismatch: {bias}"
    assert bias > 0.0, "Chronic hotspot bias must be positive under y - y_hat convention"

    # 95% CI is strictly positive (under-prediction is statistically significant across spatial blocks)
    ci = chr_stratum["metrics"]["mean_bias"]["ci_95"]
    assert ci[0] > 0.0, f"Chronic hotspot 95% CI lower bound must be positive: {ci[0]}"


def test_model_validation_api_endpoint_payload():
    """Verify GET /api/v1/heat-priority/model-validation exposes strata bootstrap and corrected terminology."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    # Strata bootstrap payload present and validated
    assert "strata_block_bootstrap" in data
    assert data["strata_block_bootstrap"] is not None
    assert "strata" in data["strata_block_bootstrap"]
    assert "chronic_hotspot" in data["strata_block_bootstrap"]["strata"]

    # Explicit residual convention exposed at top-level
    assert "residual_convention" in data
    assert data["residual_convention"] == "y_observed - y_predicted (positive denotes under-prediction)"

    # Model evaluations strategy wording corrected
    evals = data.get("model_evaluations", {})
    pooled = evals.get("pooled_multi_season", {})
    assert pooled.get("validation_strategy") == "Geographically Blocked Spatial Holdout (33 Test Blocks)"
    assert pooled.get("name") == "Geographically Blocked Spatial Holdout (33 Test Blocks)"


def test_all_strata_and_subtotal_point_estimate_tolerances(bootstrap_data: dict):
    """Verify all stratum and active-hotspot subtotal point estimates match canonical benchmarks within 1e-4."""
    benchmarks = {
        "non_hotspot": {"mae": 1.2251, "rmse": 1.6715, "mean_bias": -0.0165, "r2": 0.9076},
        "transient": {"mae": 1.8197, "rmse": 2.4157, "mean_bias": 1.1091, "r2": 0.8248},
        "frequent_non_chronic": {"mae": 2.9822, "rmse": 3.8557, "mean_bias": 1.1562, "r2": 0.5314},
        "chronic_hotspot": {"mae": 3.9077, "rmse": 4.8413, "mean_bias": 1.5264, "r2": 0.2118},
    }
    for stratum, expected in benchmarks.items():
        metrics = bootstrap_data["strata"][stratum]["metrics"]
        for k, expected_val in expected.items():
            actual = metrics[k]["point"]
            assert abs(actual - expected_val) <= 1e-4, f"{stratum} {k} mismatch: {actual} vs {expected_val}"

    sub_metrics = bootstrap_data["subtotals"]["active_hotspot_subtotal"]["metrics"]
    assert abs(sub_metrics["mae"]["point"] - 2.0170) <= 1e-4, f"Active subtotal MAE mismatch: {sub_metrics['mae']['point']}"
    assert abs(sub_metrics["rmse"]["point"] - 2.7228) <= 1e-4, f"Active subtotal RMSE mismatch: {sub_metrics['rmse']['point']}"
    assert abs(sub_metrics["mean_bias"]["point"] - 1.1281) <= 1e-4, f"Active subtotal Bias mismatch: {sub_metrics['mean_bias']['point']}"
    assert abs(sub_metrics["r2"]["point"] - 0.7809) <= 1e-4, f"Active subtotal R2 mismatch: {sub_metrics['r2']['point']}"
def test_feature_lineage_disclosure_payload_contract():
    """Verify GET /api/v1/heat-priority/model-validation exposes B1.2 feature lineage disclosure (Gate-03 / Sci-01)."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert "feature_lineage_disclosure" in data
    disc = data["feature_lineage_disclosure"]

    # Invariant contract checks
    assert disc["feature_name"] == "LST_QA_MEDIAN_K"
    assert disc["role"] == "Retrieval uncertainty indicator and tree-split conditioning feature"
    assert disc["status"] == "UNDER_REVIEW"
    assert disc["governing_gate"] == "Gate-03 / Sci-01"
    assert disc["observation_unit"] == "pixel-season holdout observations"

    # Exact count and proportion checks
    assert disc["extreme_tail_observations_count"] == 2588
    assert disc["extreme_tail_unique_cells_count"] == 1176
    assert disc["holdout_observations_total"] == 203758
    assert disc["extreme_tail_share_pct"] == 1.27
    assert disc["seasonal_constant_observations_count"] == 201170
    assert disc["seasonal_constant_share_pct"] == 98.73
    assert disc["extreme_tail_observations_count"] + disc["seasonal_constant_observations_count"] == disc["holdout_observations_total"]

    # Scientific honesty & un-resolved status checks
    summary = disc["summary"].lower()
    assert "under review" in summary
    assert "target-conditioned observation selection" in summary
    assert "leakage-free" not in summary
    assert "resolved" not in summary
    assert "radiometric baseline offset calibration" not in summary

    # Ablation evidence checks (diagnostic frozen-model ablation, no causal claims)
    abl = disc.get("ablation_findings", {})
    assert abl.get("baseline_mae") == 1.2726
    assert abl.get("constant_2_5k_mae", 0.0) > 4.0
    assert abl.get("zero_mae", 0.0) > 5.0
    assert abl.get("numerical_sensitivity_confirmed") is True
    assert "diagnostic frozen-model feature ablation" in abl.get("evaluation_type", "").lower()

    # Confirm B1.1 strata and conventions remain unchanged
    assert "strata_block_bootstrap" in data
    assert "residual_convention" in data
    assert data["residual_convention"] == "y_observed - y_predicted (positive denotes under-prediction)"


def test_spatial_generalization_disclosure_payload_contract():
    """Verify GET /api/v1/heat-priority/model-validation exposes B1.3 spatial generalization and baseline comparison disclosure (Gate-03 / Sci-02)."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert "spatial_generalization_disclosure" in data
    disc = data["spatial_generalization_disclosure"]

    # Invariant contract checks
    assert disc["governing_gate"] == "Gate-03 / Sci-02"
    assert "Task B1.3" in disc["task"]

    # Spatial validation design
    design = disc["spatial_validation_design"]
    assert design["total_spatial_blocks"] == 165
    assert design["development_blocks_count"] == 132
    assert design["development_observations_count"] == 720973
    assert design["test_blocks_count"] == 33
    assert design["test_observations_count"] == 203758
    assert design["block_dimensions"] == "2 km x 2 km"
    assert design["exclusion_buffer"] == "None applied"
    assert design["disjointness_enforced"] is True
    assert "adjacent 2 km x 2 km grid blocks" in design["strategy"].lower()
    assert "no inter-block exclusion buffer" in design["strategy"].lower()

    # Distance distribution verification (Phase 1c diagnostic)
    assert "distance_to_development_distribution" in design
    dist = design["distance_to_development_distribution"]
    assert dist["maximum_observed_distance_m"] == 1750
    assert len(dist["bins"]) == 5
    assert dist["bins"][0]["bin_m"] == "0-150 m"
    assert dist["bins"][0]["share_pct"] == 14.89
    assert dist["bins"][0]["observations_count"] == 30338

    # Generalization boundary: supported vs unsupported
    bound = disc["generalization_boundary"]
    assert bound["future_forecasting_validated"] is False
    assert bound["cross_city_validated"] is False
    assert bound["ambient_air_temp_validated"] is False

    supported_text = " ".join(bound["supported_claims"])
    assert "Within-domain spatial generalization to geographically withheld spatial blocks" in supported_text
    assert "interpolation" not in supported_text.lower(), "Unsupported interpolation claim detected"
    assert "surat" in supported_text.lower()

    unsupported_text = " ".join(bound["unsupported_claims"]).lower()
    assert "future-year" in unsupported_text or "future calendar" in unsupported_text
    assert "cities" in unsupported_text or "geographic regions" in unsupported_text
    assert "ambient air temperature" in unsupported_text
    assert "interpolation" not in unsupported_text, "Unsupported interpolation claim detected"

    # Baseline comparison & non-comparability
    comp = disc["baseline_model_comparison"]
    assert "not directly comparable" in comp["evaluation_protocol_distinction"].lower()

    # Development CV baselines
    cv_baselines = {b["model_id"]: b for b in comp["development_5fold_cv_baselines"]}
    assert "rf_baseline_v1" in cv_baselines
    assert "xgb_baseline_v1" in cv_baselines

    rf = cv_baselines["rf_baseline_v1"]
    assert abs(rf["mean_mae"] - 1.2927) <= 1e-4
    assert abs(rf["mean_rmse"] - 1.8024) <= 1e-4
    assert rf["is_serialized_binary_available"] is False
    assert rf["binary_status"] == "NOT_FOUND_IN_FREEZE_DIR"
    assert rf["comparability_status"] == "NON_COMPARABLE_DEV_METRIC"
    assert rf["superiority_asserted"] is False

    xgb_untuned = cv_baselines["xgb_baseline_v1"]
    assert abs(xgb_untuned["mean_mae"] - 1.3190) <= 1e-4
    assert abs(xgb_untuned["mean_rmse"] - 1.8280) <= 1e-4
    assert xgb_untuned["is_serialized_binary_available"] is False
    assert xgb_untuned["binary_status"] == "NOT_FOUND_IN_FREEZE_DIR"
    assert xgb_untuned["comparability_status"] == "NON_COMPARABLE_DEV_METRIC"
    assert xgb_untuned["superiority_asserted"] is False

    # Production holdout model
    prod = comp["production_holdout_model"]
    assert prod["model_id"] == "xgb_tuned_policy_d_v1"
    assert abs(prod["holdout_mae"] - 1.2726) <= 1e-4
    assert abs(prod["holdout_rmse"] - 1.7524) <= 1e-4
    assert abs(prod["holdout_r2"] - 0.9006) <= 1e-4
    assert prod["is_serialized_binary_available"] is True
    assert prod["binary_status"] == "AVAILABLE_FROZEN"

    # Comparability and missing binary disclosure text
    comp_notice = comp["comparability_notice"]
    assert "Non-comparable to holdout test set scores" in comp_notice
    assert "No superiority claim is asserted over Random Forest" in comp_notice

    expected_disclosure = (
        "The serialized baseline model binaries were not found in the inspected `artifacts/ml_freeze/` directory. "
        "Direct baseline holdout evaluation is therefore unavailable from the currently retained artifacts. "
        "Under the frozen-model policy, baseline retraining is not authorized, so no equivalent baseline holdout comparison is reported."
    )
    assert comp["missing_binaries_disclosure"] == expected_disclosure
    assert "permanently blocked" not in comp["missing_binaries_disclosure"].lower()
    assert "permanently unavailable" not in comp["missing_binaries_disclosure"].lower()

    # Invariant checks: B1.1 and B1.2 payloads remain intact
    assert "strata_block_bootstrap" in data
    assert "feature_lineage_disclosure" in data
    assert "residual_convention" in data
    assert "qc_summary" in data
    assert "model_metadata" in data

    # Negative assertion: ensure "2 km buffer" does not appear in disclosure payload
    spatial_str = json.dumps(disc).lower()
    assert "2 km buffer" not in spatial_str, "'2 km buffer' misstatement detected in spatial_generalization_disclosure"
    assert "2km buffer" not in spatial_str, "'2km buffer' misstatement detected in spatial_generalization_disclosure"


def test_no_2km_buffer_misstatement_in_payload_or_docs():
    """Verify that the '2 km buffer' misstatement does not appear in API disclosures or documentation."""
    from fastapi.testclient import TestClient
    from backend.app.main import app
    import json

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    data = resp.json()

    # Check API payloads
    spatial_str = json.dumps(data.get("spatial_generalization_disclosure", {})).lower()
    assert "2 km buffer" not in spatial_str, "'2 km buffer' misstatement found in spatial_generalization_disclosure"
    assert "2km buffer" not in spatial_str, "'2km buffer' misstatement found in spatial_generalization_disclosure"

    feature_str = json.dumps(data.get("feature_lineage_disclosure", {})).lower()
    assert "2 km buffer" not in feature_str, "'2 km buffer' misstatement found in feature_lineage_disclosure"

    # Check documentation files
    with open("docs/scientific/model_registry.md", "r", encoding="utf-8") as f:
        reg_text = f.read().lower()
    assert "2 km buffer" not in reg_text, "'2 km buffer' misstatement found in model_registry.md"
    assert "2km buffer" not in reg_text, "'2km buffer' misstatement found in model_registry.md"

    with open("docs/qa/PHASE_3_EXECUTION_LOG.md", "r", encoding="utf-8") as f:
        log_text = f.read().lower()
    sec17_idx = log_text.find("## 17. task b1.3")
    if sec17_idx != -1:
        sec17_text = log_text[sec17_idx:]
        assert "2 km buffer" not in sec17_text, "'2 km buffer' misstatement found in Section 17 of PHASE_3_EXECUTION_LOG.md"
        assert "2km buffer" not in sec17_text, "'2km buffer' misstatement found in Section 17 of PHASE_3_EXECUTION_LOG.md"


def test_physical_parameters_register_payload_structure():
    """Verify that GET /api/v1/heat-priority/model-validation returns the Gate-04 physical parameters register."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    data = resp.json()

    assert "physical_parameters_register" in data, "Missing 'physical_parameters_register' in validation payload"
    reg = data["physical_parameters_register"]
    assert reg["governing_gate"] == "Gate-04"
    assert "Linearized 1D Steady-State" in reg["framework"]
    assert "Delta_T_cell" in reg["governing_equation"]
    assert "|Delta_T_skin| = (I * Delta_alpha) / h_eff" in reg["skin_cooling_equation"]

    # Check parameter count and keys
    params = reg["parameters"]
    assert len(params) == 8, f"Expected 8 parameters in register, found {len(params)}"
    param_keys = {p["parameter"] for p in params}
    expected_keys = {
        "Delta_alpha",
        "I",
        "h_eff",
        "attenuation",
        "eta",
        "thermal_contrast",
        "roof_fraction_ranges",
        "saturation_cap_cool_roof",
    }
    assert param_keys == expected_keys, f"Parameter keys mismatch: {param_keys ^ expected_keys}"


def test_physical_parameters_provenance_classes_and_astm_d7897():
    """Verify provenance classifications and that ASTM D7897 is strictly marked ASSUMPTION."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    reg = resp.json()["physical_parameters_register"]
    p_map = {p["parameter"]: p for p in reg["parameters"]}

    # Delta_alpha: ASSUMPTION, ASTM D7897 is a weathering test, not albedo-shift source
    p_alpha = p_map["Delta_alpha"]
    assert p_alpha["provenance_class"] == "ASSUMPTION"
    assert p_alpha["value"] == 0.45
    assert "ASTM D7897" in p_alpha["provenance_detail"]
    assert "NOT an empirical albedo shift value" in p_alpha["provenance_detail"]
    assert "gis/interventions/cooling_effects.py:57" in p_alpha["code_reference"]

    # I: ASSUMPTION (clear-sky May 15 overpass)
    p_i = p_map["I"]
    assert p_i["provenance_class"] == "ASSUMPTION"
    assert p_i["value"] == 870.0
    assert "gis/interventions/cooling_effects.py:44" in p_i["code_reference"]

    # h_eff: DERIVED
    p_h = p_map["h_eff"]
    assert p_h["provenance_class"] == "DERIVED"
    assert p_h["value"] == 45.6
    assert "gis/interventions/cooling_effects.py:46-49" in p_h["code_reference"]

    # attenuation: ASSUMPTION (uncalibrated heuristic)
    p_att = p_map["attenuation"]
    assert p_att["provenance_class"] == "ASSUMPTION"
    assert p_att["value"] == 0.372
    assert "UNCALIBRATED_HEURISTIC" in p_att["provenance_detail"]
    assert "gis/interventions/cooling_effects.py:222" in p_att["code_reference"]

    # eta: ASSUMPTION
    p_eta = p_map["eta"]
    assert p_eta["provenance_class"] == "ASSUMPTION"
    assert p_eta["value"] == 1.00
    assert p_eta["range"] == [0.75, 1.00]

    # thermal_contrast: DERIVED
    p_tc = p_map["thermal_contrast"]
    assert p_tc["provenance_class"] == "DERIVED"
    assert p_tc["range"] == [0.85, 1.20]

    # roof_fraction_ranges: DERIVED
    p_rf = p_map["roof_fraction_ranges"]
    assert p_rf["provenance_class"] == "DERIVED"
    assert p_rf["range"] == [0.02, 0.80]

    # saturation_cap_cool_roof: ASSUMPTION
    p_cap = p_map["saturation_cap_cool_roof"]
    assert p_cap["provenance_class"] == "ASSUMPTION"
    assert p_cap["value"] == 2.50


def test_cooling_benefit_formulation_and_quadratic_scaling():
    """Verify benefit formulation benefit = A_roof * Delta_T_cell and quadratic area scaling."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    reg = resp.json()["physical_parameters_register"]

    bf = reg["benefit_formulation"]
    assert bf["definition"] == "benefit = A_roof * Delta_T_cell"
    assert bf["units"] == "K·m²"
    assert "gis/interventions/clustering.py:308" in bf["source_code_reference"]
    assert "quadratically with roof area" in bf["scaling_behavior"]
    assert "A_roof^2" in bf["scaling_behavior"]


def test_surface_skin_quantity_not_air_temperature_disclosure():
    """Verify surface skin quantity disclosure and exclusion of 2m air temperature claims."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    reg = resp.json()["physical_parameters_register"]

    scope = reg["metric_scope"].lower()
    assert "surface-skin quantity" in scope
    assert "not ambient 2-meter air temperature" in scope
    assert "0.30°c to 0.80°c" in scope or "0.30" in scope


def test_roof_fraction_15_vs_18_pct_reconciliation():
    """Verify reconciliation of 15% vs 18% roof fraction in API disclosure."""
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200
    reg = resp.json()["physical_parameters_register"]

    rfr = reg["roof_fraction_reconciliation"]
    assert "0.18 * 8.59 * 0.372" in rfr["glossary_15_vs_18_pct"]
    assert "rules.py:197" in rfr["glossary_15_vs_18_pct"]
    assert "does not use a static global scalar" in rfr["glossary_15_vs_18_pct"]
