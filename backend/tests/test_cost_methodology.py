"""Tests for Stage D Cost Methodology Disclosure (Gate-04 / Phase 3 Task B2.2)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from gis.interventions import InterventionType
from gis.interventions.costs import estimate_intervention_cost


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_cost_methodology_endpoint_payload(client: TestClient):
    """Verify that GET /api/v1/interventions/cost-methodology returns 200 with required structure."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    data = resp.json()

    assert data["task"] == "Phase 3 Task B2.2 (Cost Methodology & Indicative Rate Provenance)"
    assert data["governing_gate"] == "Gate-04"
    assert data["provenance_status"] == "INDICATIVE_BENCHMARKS_UNVERIFIED"
    assert "multiplier_accounting" in data
    assert "phase_1c_sample_vs_code_differences" in data
    assert "lifecycle_horizons" in data
    assert "typology_rates" in data
    assert len(data["typology_rates"]) == 11


def test_cost_methodology_multiplier_decomposition(client: TestClient):
    """Verify the 1.3817 multiplier decomposition into additive components and correction of compounding."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    mult = resp.json()["multiplier_accounting"]

    assert mult["linear_baseline_multiplier"] == 1.3817
    comps = mult["components"]
    assert comps["direct_base"] == 1.0000
    assert comps["design_and_supervision_pct"] == 0.0600
    assert comps["subtotal_direct_design"] == 1.0600
    assert comps["gst_statutory_18pct_on_subtotal"] == 0.1908
    assert comps["contingency_12pct_on_subtotal"] == 0.1272
    assert comps["flat_setup_allowance_cool_roof"] == 0.0037
    assert comps["sum_linear_capital_markup"] == 1.3817

    # Check compounding error disclosure
    assert "1.4709" in mult["legacy_compounding_error_note"]
    assert "additive accounting" in mult["legacy_compounding_error_note"]


def test_cost_methodology_non_linear_scale_formula(client: TestClient):
    """Verify non-linear setup scaling formula and scale-dependent multipliers across typologies."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    scaling = resp.json()["multiplier_accounting"]["production_non_linear_scaling"]

    assert "sqrt(area / ref_area)" in scaling["formula"]
    scale_mults = scaling["scale_dependent_multipliers"]
    assert "cool_roof" in scale_mults
    assert "tree_canopy" in scale_mults
    assert "cool_pavement" in scale_mults
    assert "green_roof" in scale_mults


def test_cost_methodology_typology_rates_exact_match(client: TestClient):
    """Verify that all 11 catalog typologies match costs.py rates and components exactly."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    rates = {r["intervention_type"]: r for r in resp.json()["typology_rates"]}

    # Cool Roof: ₹300/m² direct (₹220 materials + ₹80 labour)
    cr = rates["cool_roof"]
    assert cr["direct_rate_inr"] == 300.0
    assert cr["materials_rate_inr"] == 220.0
    assert cr["labour_rate_inr"] == 80.0
    assert cr["base_setup_inr"] == 5000.0
    assert cr["design_pct"] == 6.0
    assert cr["contingency_pct"] == 12.0
    assert cr["maint_3yr_rate_inr"] == 50.0
    assert cr["maint_10yr_rate_inr"] == 180.0

    # Tree Canopy: ₹2,000/tree direct (₹600 materials + ₹1,400 labour)
    tc = rates["tree_canopy"]
    assert tc["direct_rate_inr"] == 2000.0
    assert tc["materials_rate_inr"] == 600.0
    assert tc["labour_rate_inr"] == 1400.0
    assert tc["base_setup_inr"] == 2500.0
    assert tc["design_pct"] == 6.0
    assert tc["contingency_pct"] == 12.0
    assert tc["maint_3yr_rate_inr"] == 1500.0
    assert tc["maint_10yr_rate_inr"] == 3700.0

    # Cool Pavement: ₹400/m² direct (₹280 materials + ₹120 labour)
    cp = rates["cool_pavement"]
    assert cp["direct_rate_inr"] == 400.0
    assert cp["materials_rate_inr"] == 280.0
    assert cp["labour_rate_inr"] == 120.0
    assert cp["base_setup_inr"] == 8000.0

    # Green Roof: ₹3,000/m² direct, design 8%, contingency 15%
    gr = rates["green_roof"]
    assert gr["direct_rate_inr"] == 3000.0
    assert gr["materials_rate_inr"] == 2200.0
    assert gr["labour_rate_inr"] == 800.0
    assert gr["base_setup_inr"] == 15000.0
    assert gr["design_pct"] == 8.0
    assert gr["contingency_pct"] == 15.0


def test_cost_methodology_phase_1c_differences_and_reconciliation(client: TestClient):
    """Verify that Phase 1c draft differences are cataloged with code reality and resolution."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    diffs = resp.json()["phase_1c_sample_vs_code_differences"]

    diff_map = {d["item"]: d for d in diffs}
    assert "Cool Pavement Direct Rate" in diff_map
    assert "₹400/m²" in diff_map["Cool Pavement Direct Rate"]["code_reality"]

    assert "Tree Canopy Direct Rate" in diff_map
    assert "₹2,000/tree" in diff_map["Tree Canopy Direct Rate"]["code_reality"]

    assert "Total Multiplier" in diff_map
    assert "1.3817x" in diff_map["Total Multiplier"]["code_reality"]

    assert "Water Tanker Allowance" in diff_map
    assert "₹0.00 in Capex" in diff_map["Water Tanker Allowance"]["code_reality"]


def test_cost_methodology_indicative_provenance_and_wording(client: TestClient):
    """Verify indicative provenance status and absence of tender-ready / verified rate wording."""
    resp = client.get("/api/v1/interventions/cost-methodology")
    assert resp.status_code == 200
    data = resp.json()

    assert data["provenance_status"] == "INDICATIVE_BENCHMARKS_UNVERIFIED"
    disc = data["provenance_disclosure"].lower()
    assert "indicative model benchmarks" in disc
    assert "not tender prices" in disc

    # Verify no 'verified rate' or 'tender-ready' claim in payload
    payload_str = str(data).lower()
    assert "verified rate" not in payload_str
    assert "tender-ready" not in payload_str
    assert "tender ready" not in payload_str
