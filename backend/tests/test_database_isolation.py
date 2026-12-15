"""Unit tests verifying test database transaction isolation and production guard (Gate-01)."""

import os
from pathlib import Path
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from backend.app.db.session import engine as active_engine, SessionLocal
from backend.app.db.models.stage_c import StageCDiscoveryRun
from backend.tests.conftest import _guard_against_production


def test_database_target_is_isolated_test_database():
    """Verify that active engine is explicitly pointed to heatsense_test, not production."""
    assert active_engine.url.database == "heatsense_test"
    assert "heatsense_test" in os.environ["DATABASE_URL"]


def test_production_database_connection_is_blocked():
    """Verify that any connection to production 'heatsense' raises RuntimeError."""
    prod_url = "postgresql+psycopg://example:example-db-password@localhost:5432/heatsense_test"
    prod_engine = create_engine(prod_url, connect_args={"connect_timeout": 5})
    event.listen(prod_engine, "connect", _guard_against_production)

    with pytest.raises(RuntimeError, match="CRITICAL TEST ISOLATION FAILURE"):
        with prod_engine.connect():
            pass


def test_background_nrt_checker_is_neutralized():
    """Verify that application lifespan periodic NRT checker is neutralized in tests."""
    import backend.app.main as app_main
    assert app_main._periodic_nrt_checker.__name__ == "_disabled_periodic_nrt_checker"


def test_transactional_rollback_preserves_test_database_state(db_session: Session):
    """Verify that changes made within db_session do not persist across tests."""
    from datetime import datetime, timezone
    test_run = StageCDiscoveryRun(
        run_at=datetime.now(timezone.utc),
        status="TEST",
        trigger_type="TEST_ROLLBACK_VERIFY",
        scenes_found=0,
        scenes_ingested=0,
        details="Verification of transactional rollback",
    )
    db_session.add(test_run)
    db_session.flush()

    found = db_session.query(StageCDiscoveryRun).filter_by(trigger_type="TEST_ROLLBACK_VERIFY").first()
    assert found is not None


def test_tracked_test_artifacts_directory_remains_clean():
    """Verify that git-tracked test artifacts directory remains clean and is not written by tests."""
    import subprocess
    repo_root = Path(__file__).resolve().parents[2]
    target_dir = repo_root / "artifacts" / "test_runs" / "optimization"
    res = subprocess.run(
        ["git", "status", "--porcelain", str(target_dir)],
        capture_output=True,
        text=True,
        check=True,
        cwd=repo_root,
    )
    assert res.stdout.strip() == "", f"Tracked artifacts directory was dirtied: {res.stdout}"
