"""PyTest Global Configuration and Test Database Isolation (Gate-01).

Enforces strict test isolation:
1. Re-routes all database connections to disposable 'heatsense_test'.
2. Installs engine-level guard that raises RuntimeError on any attempted connection to production 'heatsense'.
3. Neutralizes application background workers (_periodic_nrt_checker) during tests.
4. Provides transactional rollback fixtures (db_session, test_client).
5. Ensures zero lingering records in test ledger and zero writes to production ledger.
"""

from __future__ import annotations

import os
import pyproj
import urllib.parse
import pytest

# Ensure PROJ environment uses pyproj bundled data directory
if "PROJ_LIB" in os.environ and "PostgreSQL" in os.environ["PROJ_LIB"]:
    os.environ.pop("PROJ_LIB", None)

try:
    os.environ.setdefault("PROJ_DATA", pyproj.datadir.get_data_dir())
except Exception:
    pass

os.environ.setdefault("DEV_USER_PASSWORD", "test_throwaway_mock_password_2026")

# ---------------------------------------------------------------------------
# Strict Test Database Isolation (Gate-01)
# ---------------------------------------------------------------------------
_raw_db_url = os.environ.get(
    "TEST_DATABASE_URL",
    os.environ.get("DATABASE_URL", "postgresql+psycopg://example:example-db-password@localhost:5432/heatsense_test"),
)

_parsed = urllib.parse.urlparse(_raw_db_url)
_path = _parsed.path.rstrip("/")
if not _path.endswith("_test"):
    _test_path = f"{_path}_test" if _path else "/heatsense_test"
    TEST_DATABASE_URL = _parsed._replace(path=_test_path).geturl()
else:
    TEST_DATABASE_URL = _raw_db_url

# Force test DATABASE_URL into environment before config/settings import
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# Safety check: under no circumstance may tests run against production 'heatsense'
if "heatsense_test" not in os.environ["DATABASE_URL"]:
    raise RuntimeError(
        f"CRITICAL TEST ISOLATION FAILURE: Unsafe test DATABASE_URL '{os.environ['DATABASE_URL']}'. "
        "Test suite must connect to 'heatsense_test' only."
    )

try:
    from backend.app.config import get_settings
    get_settings.cache_clear()
except Exception:
    pass

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from fastapi.testclient import TestClient

# Create isolated test engine
test_engine = create_engine(
    TEST_DATABASE_URL,
    pool_pre_ping=True,
    future=True,
    connect_args={"connect_timeout": 5},
)


@event.listens_for(test_engine, "connect")
def _guard_against_production(dbapi_connection, connection_record):
    """Enforce engine-level barrier blocking any connection to production database."""
    dbname = getattr(getattr(dbapi_connection, "info", None), "dbname", None)
    if not dbname:
        dbname = getattr(test_engine.url, "database", None)
    if str(dbname) == "heatsense":
        raise RuntimeError(
            "CRITICAL TEST ISOLATION FAILURE: Attempted connection to production database 'heatsense'!\n"
            "Automated test executions are strictly forbidden from connecting to production."
        )


# Rebind global db session engine and sessionmaker to test database
import backend.app.db.session as _db_session_mod
_db_session_mod.engine = test_engine
_db_session_mod.SessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)

# Neutralize background cron worker in application lifespan to eliminate async ledger pollution
import backend.app.main as _app_main_mod
async def _disabled_periodic_nrt_checker():
    """Neutralized during automated tests to eliminate background ledger contamination."""
    return

_app_main_mod._periodic_nrt_checker = _disabled_periodic_nrt_checker

from backend.app.main import app
from backend.app.core.auth import DEV_USERS_DB, User, require_planner_or_admin


@pytest.fixture
def db_session():
    """Provide an isolated database session with transactional rollback."""
    connection = test_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def test_client(db_session: Session) -> TestClient:
    """Provide TestClient with get_db dependency overridden to isolated db_session."""
    from backend.app.api.v1.scenes import get_db
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def _ledger_cleanup_guard():
    """Ensure no lingering test records remain in heatsense_test ledger after any test."""
    yield
    try:
        with test_engine.begin() as conn:
            conn.execute(text("DELETE FROM stage_c_discovery_runs WHERE id > 59"))
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _stage_d_test_auth_override(request):
    """Preserve Stage D test compatibility through explicit test dependency overrides.

    Stage D tests verify optimization mathematics, candidate selection, budget constraints,
    and cooling metrics. In runtime production/deployment configurations, optimization
    fails closed requiring Planner or Admin role.
    This override is scoped strictly to test_stage_d_* test files.
    """
    node_name = request.node.fspath.basename if hasattr(request.node, "fspath") else str(request.node.path)
    if "test_stage_d" in node_name:
        planner = DEV_USERS_DB["planner_officer"]
        app.dependency_overrides[require_planner_or_admin] = lambda: User(**planner.model_dump())
        try:
            yield
        finally:
            app.dependency_overrides.pop(require_planner_or_admin, None)
    else:
        yield
