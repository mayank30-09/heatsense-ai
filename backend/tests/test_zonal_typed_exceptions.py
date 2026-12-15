"""Unit and API tests for typed raster exceptions and fallback boundary guards (Task A.2)."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import numpy as np
import pytest
from affine import Affine
from fastapi.testclient import TestClient
import rasterio.errors

from backend.app.raster.catalog import resolve_seasonal_cog
from backend.app.raster.exceptions import (
    CorruptRasterError,
    CRSMismatchError,
    DatabaseConnectionError,
    MissingRasterError,
    NoObservationsError,
    RasterAnalysisError,
)
from backend.app.raster.zonal import (
    calculate_lst_zonal_statistics,
    get_smc_boundary,
    is_fallback_smc_boundary,
    reset_smc_boundary_cache,
)

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [72.825, 21.175],
            [72.835, 21.175],
            [72.835, 21.185],
            [72.825, 21.185],
            [72.825, 21.175],
        ]
    ],
}


def test_missing_raster_error_unit_and_inheritance():
    """Verify MissingRasterError is raised for non-existent raster and inherits FileNotFoundError."""
    with pytest.raises(MissingRasterError) as exc_info:
        resolve_seasonal_cog(season="summer", year=1990)
    assert issubclass(MissingRasterError, FileNotFoundError)
    assert issubclass(MissingRasterError, RasterAnalysisError)
    assert "No seasonal raster found" in str(exc_info.value)


def test_missing_raster_api_returns_404(test_client: TestClient):
    """Verify requesting an unavailable seasonal raster returns HTTP 404 with clear message."""
    payload = {
        "geometry": SAMPLE_POLYGON,
        "season": "summer",
        "year": 1990,
    }
    resp = test_client.post("/api/v1/analysis/zonal-stats", json=payload)
    assert resp.status_code == 404
    assert "No seasonal raster found" in resp.json()["detail"]


def test_corrupt_raster_error_unit():
    """Verify CorruptRasterError is raised when rasterio encounters corrupt dataset headers."""
    with patch("rasterio.open", side_effect=rasterio.errors.RasterioIOError("Corrupt header")):
        with pytest.raises(CorruptRasterError) as exc_info:
            calculate_lst_zonal_statistics(SAMPLE_POLYGON, season="summer")
        assert issubclass(CorruptRasterError, RasterAnalysisError)
        assert "corrupt or unreadable" in str(exc_info.value)


def test_corrupt_raster_api_returns_502(test_client: TestClient):
    """Verify corrupted raster returns HTTP 502 Bad Gateway without exposing stack trace."""
    with patch("rasterio.open", side_effect=rasterio.errors.RasterioIOError("Truncated TIFF header")):
        payload = {
            "geometry": SAMPLE_POLYGON,
            "season": "summer",
        }
        resp = test_client.post("/api/v1/analysis/zonal-stats", json=payload)
        assert resp.status_code == 502
        assert "unreadable or corrupted" in resp.json()["detail"]


def test_crs_mismatch_error_unit():
    """Verify CRSMismatchError is raised when raster lacks CRS metadata."""
    mock_src = MagicMock()
    mock_src.crs = None
    mock_src.__enter__.return_value = mock_src

    with patch("rasterio.open", return_value=mock_src):
        with pytest.raises(CRSMismatchError) as exc_info:
            calculate_lst_zonal_statistics(SAMPLE_POLYGON, season="summer")
        assert issubclass(CRSMismatchError, RasterAnalysisError)
        assert "missing CRS metadata" in str(exc_info.value)


def test_crs_mismatch_api_returns_422(test_client: TestClient):
    """Verify CRS mismatch returns HTTP 422 Unprocessable Entity."""
    mock_src = MagicMock()
    mock_src.crs = None
    mock_src.__enter__.return_value = mock_src

    with patch("rasterio.open", return_value=mock_src):
        payload = {
            "geometry": SAMPLE_POLYGON,
            "season": "summer",
        }
        resp = test_client.post("/api/v1/analysis/zonal-stats", json=payload)
        assert resp.status_code == 422
        assert "CRS metadata" in resp.json()["detail"] or "CRS" in resp.json()["detail"]


def test_no_observations_error_when_required():
    """Verify NoObservationsError is raised when valid observations are required but zero pixels exist."""
    # A polygon in the Arabian Sea / far outside raster extent
    ocean_polygon = {
        "type": "Polygon",
        "coordinates": [
            [
                [72.50, 20.90],
                [72.51, 20.90],
                [72.51, 20.91],
                [72.50, 20.91],
                [72.50, 20.90],
            ]
        ],
    }
    # When require_observations=False, preserves existing contract returning status="outside_study_area"
    stats_default = calculate_lst_zonal_statistics(ocean_polygon, season="summer", require_observations=False)
    assert stats_default["status"] == "outside_study_area"

    # When require_observations=True and intersecting pixels have 0 valid observations, raises NoObservationsError
    fake_transform = Affine(0.001, 0.0, 72.8, 0.0, -0.001, 21.2)
    all_nodata = np.full((4, 20, 20), -9999.0, dtype=np.float32)

    with patch("backend.app.raster.zonal.mask", return_value=(all_nodata, fake_transform)):
        with pytest.raises(NoObservationsError) as exc_info:
            calculate_lst_zonal_statistics(SAMPLE_POLYGON, season="summer", require_observations=True)
        assert issubclass(NoObservationsError, RasterAnalysisError)
        assert "No valid raster observations" in str(exc_info.value)


def test_no_observations_api_returns_422(test_client: TestClient):
    """Verify API returns HTTP 422 when require_observations=True and observations are empty."""
    fake_transform = Affine(0.001, 0.0, 72.8, 0.0, -0.001, 21.2)
    all_nodata = np.full((4, 20, 20), -9999.0, dtype=np.float32)

    with patch("backend.app.raster.zonal.mask", return_value=(all_nodata, fake_transform)):
        payload = {
            "geometry": SAMPLE_POLYGON,
            "season": "summer",
            "require_observations": True,
        }
        resp = test_client.post("/api/v1/analysis/zonal-stats", json=payload)
        assert resp.status_code == 422
        assert "No valid raster observations" in resp.json()["detail"]


def test_database_connection_error_and_fallback_guard():
    """Verify DatabaseConnectionError is raised when official boundary is required but DB fails and GeoJSON missing."""
    reset_smc_boundary_cache()

    with patch("backend.app.raster.zonal.DATA_DIR", Path("/nonexistent/dir")):
        with patch("backend.app.db.session.SessionLocal", side_effect=Exception("Database unreachable")):
            # Non-official call falls back to bounding box with is_fallback=True
            boundary = get_smc_boundary(require_official=False)
            assert boundary is not None
            assert is_fallback_smc_boundary() is True

            # Official call strictly refuses non-authoritative fallback and raises DatabaseConnectionError
            reset_smc_boundary_cache()
            with pytest.raises(DatabaseConnectionError) as exc_info:
                get_smc_boundary(require_official=True)
            assert issubclass(DatabaseConnectionError, RasterAnalysisError)
            assert "Authoritative SMC study boundary unavailable" in str(exc_info.value)

    reset_smc_boundary_cache()


def test_fallback_boundary_metadata_and_api_guard(test_client: TestClient):
    """Verify that when official boundary is required in API, fallback box fails closed with HTTP 503."""
    reset_smc_boundary_cache()

    with patch("backend.app.raster.zonal.DATA_DIR", Path("/nonexistent/dir")):
        with patch("backend.app.db.session.SessionLocal", side_effect=Exception("DB down")):
            # Standard call returns is_fallback=True in metadata
            res = calculate_lst_zonal_statistics(SAMPLE_POLYGON, season="summer", require_official_boundary=False)
            assert res["is_fallback"] is True
            assert res["is_official_boundary"] is False
            assert "fallback" in res["boundary_source"].lower()

            # API call requesting official boundary fails closed
            reset_smc_boundary_cache()
            payload = {
                "geometry": SAMPLE_POLYGON,
                "season": "summer",
                "require_official_boundary": True,
            }
            resp = test_client.post("/api/v1/analysis/zonal-stats", json=payload)
            assert resp.status_code == 503
            assert "Authoritative boundary service unavailable" in resp.json()["detail"]

    reset_smc_boundary_cache()


def test_scenarios_endpoint_fails_closed_when_artifact_missing(test_client: TestClient):
    """Verify GET /api/v1/interventions/scenarios returns HTTP 502 if scenario_summary.json is missing."""
    with patch("pathlib.Path.is_file", return_value=False):
        resp = test_client.get("/api/v1/interventions/scenarios")
        assert resp.status_code == 502
        assert "missing on server" in resp.json()["detail"].lower()


def test_scenarios_endpoint_fails_closed_when_artifact_corrupt(test_client: TestClient):
    """Verify GET /api/v1/interventions/scenarios returns HTTP 500 if scenario_summary.json is corrupted."""
    from unittest.mock import mock_open
    with patch("pathlib.Path.is_file", return_value=True):
        with patch("builtins.open", mock_open(read_data="{ corrupt json")):
            resp = test_client.get("/api/v1/interventions/scenarios")
            assert resp.status_code == 500
            assert "corrupted" in resp.json()["detail"].lower() or "unable" in resp.json()["detail"].lower()


def test_scenarios_endpoint_succeeds_when_artifact_valid(test_client: TestClient):
    """Verify GET /api/v1/interventions/scenarios succeeds with 200 when artifact is present and valid."""
    resp = test_client.get("/api/v1/interventions/scenarios")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) >= 2
    assert data[0]["tier"] == "low"
    assert data[0]["treated_cells"] == 39
    assert data[1]["tier"] == "medium"
    assert data[1]["treated_cells"] == 138
