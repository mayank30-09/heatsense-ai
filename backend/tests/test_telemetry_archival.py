"""Unit tests verifying non-destructive telemetry archival script behavior."""

from __future__ import annotations

import json
from pathlib import Path

from backend.app.db.session import engine as test_engine
from scripts.archive_live_db_telemetry import archive_telemetry, compute_sha256


def test_archive_telemetry_dry_run_exports_json_and_manifest(tmp_path: Path):
    """Verify that archive_telemetry safely exports data to JSON with checksums in dry-run mode."""
    out_dir = tmp_path / "telemetry_backup"

    res = archive_telemetry(
        out_dir=out_dir,
        dry_run=True,
        engine=test_engine,
    )

    assert res["dry_run"] is True
    assert (out_dir / "stage_c_discovery_runs.json").exists()
    assert (out_dir / "SHA256SUMS.txt").exists()
    assert (out_dir / "archival_summary.json").exists()

    # Verify JSON content matches database row count
    data = json.loads((out_dir / "stage_c_discovery_runs.json").read_text(encoding="utf-8"))
    assert isinstance(data, list)
    assert len(data) == res["row_counts"]["stage_c_discovery_runs"]
    assert len(data) >= 1

    # Verify checksum integrity in manifest
    expected_hash = compute_sha256(out_dir / "stage_c_discovery_runs.json")
    manifest_text = (out_dir / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert expected_hash in manifest_text
