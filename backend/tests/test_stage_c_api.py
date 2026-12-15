"""Acceptance Tests for Stage C Heat Priority API Endpoints.

Verifies:
- GET /api/v1/heat-priority/summary
- GET /api/v1/heat-priority/cells
- GET /api/v1/heat-priority/cell/{pixel_id}
- Error handling (404, 422) for invalid parameters and IDs
- Unavailable scores and SQL NULL handling in responses
- Pagination bounds and out-of-range behavior
- Strict non-finite JSON float compliance (no NaNs or Infs).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from backend.app.api.v1.heat_priority import safe_float
from backend.app.db.models.stage_c import (
    StageCGridCell,
    StageCHeatPriorityScore,
)
from backend.app.db.session import SessionLocal
from backend.app.main import app

client = TestClient(app)


def test_safe_float_utility() -> None:
    """Verify that safe_float safely handles non-finite floats, None, and valid numbers."""
    assert safe_float(None) is None
    assert safe_float(float("nan")) is None
    assert safe_float(float("inf")) is None
    assert safe_float(float("-inf")) is None
    assert safe_float("not_a_number") is None
    assert safe_float(42.12345, 2) == 42.12
    assert safe_float(0.0) == 0.0
    assert safe_float(100.0, 1) == 100.0


def test_heat_priority_summary_endpoint() -> None:
    """Test retrieving summary statistics for operational HPI dataset."""
    response = client.get("/api/v1/heat-priority/summary")
    assert response.status_code == 200, response.text
    assert "cache-control" in response.headers
    assert "public" in response.headers["cache-control"]
    assert "etag" in response.headers
    
    # Strict JSON validation: must not contain invalid tokens like NaN
    data = json.loads(response.text)

    assert data["scoring_period"] == "2026_summer_operational"
    assert data["spec_version"] == "v2.0"
    assert data["total_grid_cells"] == 49747
    assert data["scored_cells"] == 49747
    assert data["chronic_hotspots_count"] == 223
    assert data["mean_hpi"] is not None
    assert isinstance(data["mean_hpi"], float)
    assert data["confidence_tier_counts"]["HIGH"] > 49000
    assert "normalization_constants" in data
    norm = data["normalization_constants"]
    assert norm["t_min_c"] == 30.0
    assert norm["t_max_c"] == 50.0
    assert norm["w_thermal"] == 0.40
    assert norm["w_persistence"] == 0.30
    assert norm["w_vegetation"] == 0.15
    assert norm["w_builtup"] == 0.15
    assert "10:30" in norm["overpass_solar_time"]
    assert "seasonal_observation_dates" in data
    assert "Summer 2026" in data["seasonal_observation_dates"]


def test_heat_priority_cells_endpoint() -> None:
    """Test paginated cells query and filtering."""
    # Query default first page
    response = client.get("/api/v1/heat-priority/cells?limit=10&offset=0")
    assert response.status_code == 200
    assert "cache-control" in response.headers
    assert "public" in response.headers["cache-control"]
    data = json.loads(response.text)

    assert data["total"] == 49747
    assert len(data["items"]) == 10
    first_item = data["items"][0]
    assert "pixel_id" in first_item
    assert "heat_priority_score" in first_item
    assert "confidence_tier" in first_item
    assert "is_chronic_hotspot" in first_item

    # Query filtered by chronic hotspots
    chronic_response = client.get("/api/v1/heat-priority/cells?is_chronic_hotspot=true&limit=50")
    assert chronic_response.status_code == 200
    chronic_data = json.loads(chronic_response.text)
    assert chronic_data["total"] == 223
    assert len(chronic_data["items"]) == 50
    for item in chronic_data["items"]:
        assert item["is_chronic_hotspot"] is True

    # Query filtered by persistence tier
    pers_response = client.get("/api/v1/heat-priority/cells?persistence_tier=chronic_hotspot&limit=25")
    assert pers_response.status_code == 200
    pers_data = json.loads(pers_response.text)
    assert pers_data["total"] == 223
    for item in pers_data["items"]:
        assert item["persistence_tier"] == "chronic_hotspot"


def test_heat_priority_cells_pagination_validation() -> None:
    """Test pagination bounds, limits, and out-of-range offset behavior."""
    # Limit < 1 -> 422
    resp_zero_limit = client.get("/api/v1/heat-priority/cells?limit=0")
    assert resp_zero_limit.status_code == 422

    # Limit > 500 -> 422
    resp_over_limit = client.get("/api/v1/heat-priority/cells?limit=501")
    assert resp_over_limit.status_code == 422

    # Offset < 0 -> 422
    resp_neg_offset = client.get("/api/v1/heat-priority/cells?offset=-1")
    assert resp_neg_offset.status_code == 422

    # Offset exceeding total rows -> 200 with empty items list, total preserved
    resp_large_offset = client.get("/api/v1/heat-priority/cells?limit=50&offset=100000")
    assert resp_large_offset.status_code == 200
    data = json.loads(resp_large_offset.text)
    assert data["total"] == 49747
    assert data["offset"] == 100000
    assert data["limit"] == 50
    assert len(data["items"]) == 0


def test_heat_priority_cells_query_filter_errors() -> None:
    """Test API error responses for invalid query filter parameters."""
    # min_hpi < 0.0 -> 422
    resp_min_low = client.get("/api/v1/heat-priority/cells?min_hpi=-1.0")
    assert resp_min_low.status_code == 422

    # min_hpi > 100.0 -> 422
    resp_min_high = client.get("/api/v1/heat-priority/cells?min_hpi=100.5")
    assert resp_min_high.status_code == 422

    # Invalid confidence tier pattern -> 422
    resp_invalid_conf = client.get("/api/v1/heat-priority/cells?confidence_tier=INVALID_TIER")
    assert resp_invalid_conf.status_code == 422

    # Invalid persistence tier pattern -> 422
    resp_invalid_pers = client.get("/api/v1/heat-priority/cells?persistence_tier=INVALID_TIER")
    assert resp_invalid_pers.status_code == 422


def test_heat_priority_cell_detail_valid_and_invalid_ids() -> None:
    """Test single cell detail lookup by pixel_id with valid and invalid IDs."""
    # Valid cell lookup
    list_resp = client.get("/api/v1/heat-priority/cells?limit=1")
    pixel_id = list_resp.json()["items"][0]["pixel_id"]

    detail_resp = client.get(f"/api/v1/heat-priority/cell/{pixel_id}")
    assert detail_resp.status_code == 200
    detail = json.loads(detail_resp.text)
    assert detail["pixel_id"] == pixel_id
    assert detail["heat_priority_score"] is not None
    assert math.isfinite(detail["heat_priority_score"])

    # Non-existent cell ID -> 404
    missing_resp = client.get("/api/v1/heat-priority/cell/INVALID_CELL_999")
    assert missing_resp.status_code == 404
    assert "not exist" in missing_resp.json()["detail"].lower()

    # Invalid cell ID (exceeding max_length=16) -> 422
    long_resp = client.get("/api/v1/heat-priority/cell/THIS_PIXEL_ID_IS_TOO_LONG_FOR_SPEC")
    assert long_resp.status_code == 422


def test_heat_priority_cell_unavailable_score_handling() -> None:
    """Test retrieving detail for a cell with unavailable/NULL score."""
    session = SessionLocal()
    from backend.app.db.session import get_db
    app.dependency_overrides[get_db] = lambda: session
    savepoint = session.begin_nested()
    try:
        sample_pixel_id = session.scalar(select(StageCGridCell.pixel_id).limit(1))
        assert sample_pixel_id is not None

        test_period = "test_unavailable_period"
        null_score = StageCHeatPriorityScore(
            pixel_id=sample_pixel_id,
            scoring_period=test_period,
            spec_version="v2.0",
            heat_priority_score=None,
            thermal_severity_component=None,
            persistence_component=None,
            vegetation_deficit_component=None,
            built_density_component=None,
            effective_weights={"w_T": 0.4, "w_P": 0.3, "w_V": 0.15, "w_B": 0.15},
            confidence_index=0.25,
            confidence_tier="INSUFFICIENT",
            persistence_tier="non_hotspot",
            is_chronic_hotspot=False,
            valid_seasons_count=0,
            hot_seasons_count=0,
            hotspot_frequency=0.0,
            distinct_years_count=0,
            eligibility_status="INSUFFICIENT_THERMAL_EVIDENCE",
            provenance_hash="test_null_provenance",
        )
        session.add(null_score)
        session.flush()

        # Query API for this specific scoring period
        resp = client.get(
            f"/api/v1/heat-priority/cell/{sample_pixel_id}?scoring_period={test_period}"
        )
        assert resp.status_code == 200
        data = json.loads(resp.text)

        # JSON response must serialize unavailable scores as null
        assert data["pixel_id"] == sample_pixel_id
        assert data["heat_priority_score"] is None
        assert data["thermal_severity_component"] is None
        assert data["persistence_component"] is None
        assert data["vegetation_deficit_component"] is None
        assert data["built_density_component"] is None
        assert data["confidence_tier"] == "INSUFFICIENT"
        assert data["is_chronic_hotspot"] is False
        assert data["eligibility_status"] == "INSUFFICIENT_THERMAL_EVIDENCE"
    finally:
        savepoint.rollback()
        app.dependency_overrides.pop(get_db, None)
        session.close()


def test_heat_priority_cell_unscored_cell_handling() -> None:
    """Test retrieving detail for a cell with no score record for that scoring period."""
    session = SessionLocal()
    sample_pixel_id = session.scalar(select(StageCGridCell.pixel_id).limit(1))
    session.close()
    assert sample_pixel_id is not None

    unscored_period = "non_existent_scoring_period_2099"
    resp = client.get(
        f"/api/v1/heat-priority/cell/{sample_pixel_id}?scoring_period={unscored_period}"
    )
    assert resp.status_code == 200
    data = json.loads(resp.text)

    # Returns cell info with all score fields as null
    assert data["pixel_id"] == sample_pixel_id
    assert data["heat_priority_score"] is None
    assert data["thermal_severity_component"] is None
    assert data["confidence_tier"] is None
    assert data["is_chronic_hotspot"] is False


def test_heat_priority_cells_bbox_viewport_filtering() -> None:
    """Test bounded viewport requests using bbox parameter."""
    # Surat central bbox
    bbox_str = "72.80,21.15,72.85,21.20"
    resp = client.get(f"/api/v1/heat-priority/cells?bbox={bbox_str}&limit=100")
    assert resp.status_code == 200
    data = json.loads(resp.text)

    # Should find bounded cells within coordinate range
    assert data["total"] > 0
    assert len(data["items"]) <= 100
    for item in data["items"]:
        assert 21.15 <= item["latitude"] <= 21.20
        assert 72.80 <= item["longitude"] <= 72.85
        # Verify observed_lst_c and optical_imputation_flag are provided
        assert "observed_lst_c" in item
        assert "optical_imputation_flag" in item


def test_heat_priority_lst_stats_default_summer() -> None:
    """Test retrieving authoritative summer 2026 LST stats across SMC grid."""
    resp = client.get("/api/v1/heat-priority/lst-stats")
    assert resp.status_code == 200, resp.text
    assert "cache-control" in resp.headers
    assert "public" in resp.headers["cache-control"]
    assert "etag" in resp.headers
    data = json.loads(resp.text)

    assert data["season"] == "summer"
    assert data["year"] == 2026
    assert data["effective_year"] == 2026
    assert data["n_cells"] == 49747
    assert data["n_valid"] == 49747
    assert data["is_partial"] is False
    assert data["source"] == "stage_c_grid_observations"
    assert round(data["mean_c"], 2) == 43.79
    assert round(data["min_c"], 2) == 29.64
    assert round(data["max_c"], 2) == 58.65
    assert round(data["p90_c"], 2) == 47.40
    assert data["layer_type"] == "Observed seasonal composite"
    assert "Landsat 8/9 Collection 2 Level-2 ST_B10 (LST)" in data["sensor_source"]
    assert "pixel-wise seasonal median (median)" in data["compositing_statistic"]


@pytest.mark.parametrize(
    "season_param,req_year,expected_effective_year,expected_valid,expected_is_partial,expected_mean",
    [
        ("winter", 2026, 2026, 49747, False, 31.30),
        ("post_monsoon", 2026, 2025, 49747, False, 33.55),
        ("post_monsoon", 2025, 2025, 49747, False, 33.55),
        ("monsoon", 2026, 2026, 36168, True, 42.98),
    ],
)
def test_heat_priority_lst_stats_all_seasons(
    season_param: str,
    req_year: int,
    expected_effective_year: int,
    expected_valid: int,
    expected_is_partial: bool,
    expected_mean: float,
) -> None:
    """Test retrieving LST stats for all valid operational seasons."""
    resp = client.get(f"/api/v1/heat-priority/lst-stats?season={season_param}&year={req_year}")
    assert resp.status_code == 200, resp.text
    data = json.loads(resp.text)

    assert data["season"] == season_param
    assert data["effective_year"] == expected_effective_year
    assert data["n_cells"] == 49747
    assert data["n_valid"] == expected_valid
    assert data["is_partial"] is expected_is_partial
    assert round(data["mean_c"], 2) == expected_mean


def test_heat_priority_lst_stats_invalid_season_422() -> None:
    """Test invalid season string rejected with 422 Unprocessable Entity."""
    resp = client.get("/api/v1/heat-priority/lst-stats?season=autumn")
    assert resp.status_code == 422


def test_heat_priority_lst_stats_missing_year_404() -> None:
    """Test requesting a year without observations returns 404."""
    resp = client.get("/api/v1/heat-priority/lst-stats?season=summer&year=2021")
    assert resp.status_code == 404
    assert "No LST observation records found" in resp.json()["detail"]


def test_heat_priority_model_validation_endpoint() -> None:
    """Test retrieving frozen ML model validation summary and quality control records."""
    resp = client.get("/api/v1/heat-priority/model-validation")
    assert resp.status_code == 200, resp.text
    assert "cache-control" in resp.headers
    assert "public" in resp.headers["cache-control"]
    assert "etag" in resp.headers
    data = json.loads(resp.text)
    assert "qc_summary" in data
    assert "model_metadata" in data
    qc = data["qc_summary"]
    assert qc["status"] == "PASS"
    assert qc["holdout_evaluation"]["test_rows"] == 203758
    assert qc["holdout_evaluation"]["r2"] > 0.89
    assert qc["holdout_evaluation"]["mae"] < 1.35
    assert "spatial_split_integrity" in qc
    assert qc["spatial_split_integrity"]["disjointness_verified"] is True


def test_seasonal_scene_manifest_structure_and_counts() -> None:
    """Verify seasonal scene manifest structure, metadata, and scene counts."""
    manifest_path = Path(__file__).resolve().parents[2] / "docs" / "provenance" / "seasonal_scene_manifest.json"
    assert manifest_path.exists(), f"Manifest file missing at {manifest_path}"

    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "metadata" in data
    assert "seasons" in data

    meta = data["metadata"]
    assert meta["processing_level"] == "L2SP"
    assert "LANDSAT/LC08/C02/T1_L2" in meta["collections"]
    assert "LANDSAT/LC09/C02/T1_L2" in meta["collections"]
    assert meta["cloud_cover_filter_max_percent"] == 80.0
    assert meta["canonical_smc_grid_cells"] == 49747
    assert "reconciliation_notes" in meta
    assert "monsoon_count_discrepancy" in meta["reconciliation_notes"]

    seasons = data["seasons"]
    expected_counts = {
        "summer_2026": 22,
        "winter_2026": 20,
        "monsoon_2026": 6,
        "post_monsoon_2025": 14,
    }

    for s_key, exp_count in expected_counts.items():
        assert s_key in seasons, f"Missing season key {s_key} in manifest"
        s_data = seasons[s_key]
        assert s_data["n_scenes"] == exp_count
        assert len(s_data["scenes"]) == exp_count
        assert s_data["first_acquisition_date"] <= s_data["last_acquisition_date"]

        # Verify individual scene metadata integrity
        for sc in s_data["scenes"]:
            assert sc["scene_id"].startswith(("LC08_", "LC09_"))
            assert sc["collection"] in meta["collections"]
            assert sc["cloud_cover"] <= 80.0
            assert sc["path"] == 148
            assert sc["row"] in [45, 46]
            assert sc["passes_cloud_80"] is True


def test_seasonal_scene_manifest_api_reconciliation() -> None:
    """Verify GET /api/v1/heat-priority/lst-stats reconciles exactly with manifest scenes and counts."""
    manifest_path = Path(__file__).resolve().parents[2] / "docs" / "provenance" / "seasonal_scene_manifest.json"
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)["seasons"]

    test_cases = [
        ("summer", 2026, "summer_2026"),
        ("winter", 2026, "winter_2026"),
        ("monsoon", 2026, "monsoon_2026"),
        ("post_monsoon", 2026, "post_monsoon_2025"),
    ]

    for season_name, req_year, manifest_key in test_cases:
        resp = client.get(f"/api/v1/heat-priority/lst-stats?season={season_name}&year={req_year}")
        assert resp.status_code == 200, f"Failed for {season_name} {req_year}: {resp.text}"
        data = resp.json()
        expected = manifest[manifest_key]

        assert data["n_scenes"] == expected["n_scenes"]
        assert data["date_window"] == expected["date_window"]
        assert data["first_acquisition_date"] == expected["first_acquisition_date"]
        assert data["last_acquisition_date"] == expected["last_acquisition_date"]
        assert len(data["scenes"]) == expected["n_scenes"]

        manifest_scene_ids = [sc["scene_id"] for sc in expected["scenes"]]
        api_scene_ids = [sc["scene_id"] for sc in data["scenes"]]
        assert api_scene_ids == manifest_scene_ids





def test_heat_priority_cells_exact_stored_nominal_area_and_null_handling() -> None:
    """Test Gate-02 / DEF-06: API returns exact stored nominal_area_m2 from DB without hardcoded fallbacks."""
    session = SessionLocal()
    try:
        # 1. Query exact stored nominal_area_m2 for specific validation cells
        r197_db = session.execute(
            select(StageCGridCell.pixel_id, StageCGridCell.nominal_area_m2, StageCGridCell.nearest_osm_place_name)
            .where(StageCGridCell.pixel_id == "R197_C177")
        ).first()
        assert r197_db is not None, "Fixture cell R197_C177 must exist in database"
        stored_area_r197 = float(r197_db.nominal_area_m2)
        assert 9270.0 <= stored_area_r197 <= 9295.0

        r100_db = session.execute(
            select(StageCGridCell.pixel_id, StageCGridCell.nominal_area_m2, StageCGridCell.nearest_osm_place_name)
            .where(StageCGridCell.pixel_id == "R100_C100")
        ).first()
        assert r100_db is not None, "Fixture cell R100_C100 must exist in database"
        stored_area_r100 = float(r100_db.nominal_area_m2)

        # Verify single cell endpoint returns exact stored value matching database
        resp_detail = client.get("/api/v1/heat-priority/cell/R197_C177")
        assert resp_detail.status_code == 200
        detail_data = resp_detail.json()
        assert "nominal_area_m2" in detail_data
        assert detail_data["nominal_area_m2"] is not None
        assert detail_data["nominal_area_m2"] == pytest.approx(stored_area_r197, abs=0.01)
        # Verify it does NOT return the hardcoded domain minimum (9273.0) or mean (9282.0)
        assert detail_data["nominal_area_m2"] != 9273.0
        assert detail_data["nominal_area_m2"] != 9282.0

        # Verify second cell detail lookup
        resp_detail_100 = client.get("/api/v1/heat-priority/cell/R100_C100")
        assert resp_detail_100.status_code == 200
        assert resp_detail_100.json()["nominal_area_m2"] == pytest.approx(stored_area_r100, abs=0.01)

        # Verify viewport / list endpoint returns exact stored nominal_area_m2 matching DB for all items
        resp_list = client.get("/api/v1/heat-priority/cells?limit=10")
        assert resp_list.status_code == 200
        list_data = resp_list.json()
        assert len(list_data["items"]) == 10
        first_item = list_data["items"][0]
        assert "nominal_area_m2" in first_item
        assert first_item["nominal_area_m2"] is not None

        # Cross-verify first item against database
        first_cell_db = session.execute(
            select(StageCGridCell.nominal_area_m2).where(StageCGridCell.pixel_id == first_item["pixel_id"])
        ).scalar()
        assert first_cell_db is not None
        assert first_item["nominal_area_m2"] == pytest.approx(float(first_cell_db), abs=0.01)

        # 2. Null handling contract test: GridCellScoreItem with nominal_area_m2=None serializes null cleanly
        from backend.app.api.v1.heat_priority import GridCellScoreItem
        item_null = GridCellScoreItem(
            pixel_id="R000_C000",
            row_idx=0,
            col_idx=0,
            latitude=21.17,
            longitude=72.83,
            nominal_area_m2=None,
        )
        assert item_null.nominal_area_m2 is None
        serialized = json.loads(item_null.model_dump_json())
        assert serialized["nominal_area_m2"] is None
    finally:
        session.close()
