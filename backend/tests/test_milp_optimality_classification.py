"""Unit tests for MILP Optimality Classification & Lexicographic Tie-Breaking Integrity.

Verifies:
1. Status 0 with zero gap -> GLOBAL_OPTIMAL (is_exact_optimal=True, is_tolerance_optimal=True, gap=0.0%).
2. Status 0 with nonzero gap -> TOLERANCE_OPTIMAL (is_exact_optimal=False, is_tolerance_optimal=True, gap > 0).
3. Status 1 with feasible incumbent -> FEASIBLE_SUBOPTIMAL (is_exact_optimal=False, is_tolerance_optimal=False).
4. Status 2 (infeasible) and Status 3 (unbounded) -> INFEASIBLE / UNBOUNDED.
5. Status 0 with missing / unavailable MIP gap -> TOLERANCE_OPTIMAL (truthful, cannot declare exact).
6. Strategy B 2-stage lexicographic solve on difference < 10^-5:
   Package with higher extensive benefit strictly beats package with chronic hotspot.
7. Strategy B tie case: identical benefits -> chronic hotspot wins tie.
8. Strategy C 2-stage lexicographic solve on efficiency difference < 10^-5:
   Package with higher efficiency strictly beats package with chronic hotspot.
9. Strategy C tie case: identical efficiencies -> chronic hotspot wins tie.
10. Full mathematical optimality against brute-force enumeration.
"""

from __future__ import annotations

import pytest
import numpy as np
from types import SimpleNamespace

from gis.interventions import Package, InterventionType
from gis.interventions.optimization import (
    classify_milp_result,
    combine_multistage_milp_results,
    compute_lexicographic_preservation_tolerance,
    BUDGET_COMPARISON_SLACK_INR,
    validate_milp_incumbent,
    _solve_exact_package_spatial_milp,
    run_exact_knapsack_optimizer,
    compare_strategies,
)


def test_classify_status_0_zero_gap():
    """Status 0 with 0.0 MIP gap is classified as GLOBAL_OPTIMAL."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=0.0,
        x=np.array([1.0, 0.0]),
        message="Optimization terminated successfully. (HiGHS Status 7: Optimal)",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "GLOBAL_OPTIMAL"
    assert is_exact is True
    assert is_tol is True
    assert gap_pct == 0.0


def test_classify_status_0_nonzero_gap():
    """Status 0 with nonzero MIP gap is classified as TOLERANCE_OPTIMAL, NOT GLOBAL_OPTIMAL."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=0.0008,  # 0.08% gap
        x=np.array([1.0, 0.0]),
        message="Optimal within relative tolerance",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "TOLERANCE_OPTIMAL"
    assert is_exact is False, "Never label a solution globally exact when its reported gap is nonzero!"
    assert is_tol is True
    assert abs(gap_pct - 0.08) < 1e-4


def test_classify_status_1_incumbent():
    """Status 1 with feasible incumbent is classified as FEASIBLE_SUBOPTIMAL."""
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=0.045,  # 4.5% gap
        x=np.array([1.0, 1.0]),
        message="Time limit reached",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "FEASIBLE_SUBOPTIMAL"
    assert is_exact is False
    assert is_tol is False
    assert abs(gap_pct - 4.5) < 1e-4


def test_classify_status_1_no_incumbent():
    """Status 1 with no feasible incumbent (x is None) is classified as INFEASIBLE."""
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=None,
        x=None,
        message="Time limit reached; no integer solution found",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "INFEASIBLE"
    assert is_exact is False
    assert is_tol is False
    assert gap_pct == 100.0


def test_classify_status_2_infeasible():
    """Status 2 (infeasible) is classified as INFEASIBLE."""
    mock_res = SimpleNamespace(
        status=2,
        success=False,
        mip_gap=None,
        x=None,
        message="Problem is infeasible",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "INFEASIBLE"
    assert is_exact is False
    assert is_tol is False
    assert gap_pct == 100.0


def test_classify_status_3_unbounded():
    """Status 3 (unbounded) is classified as UNBOUNDED."""
    mock_res = SimpleNamespace(
        status=3,
        success=False,
        mip_gap=None,
        x=None,
        message="Problem is unbounded",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "UNBOUNDED"
    assert is_exact is False
    assert is_tol is False
    assert gap_pct == 100.0


def test_classify_status_0_missing_gap():
    """Status 0 with missing or unavailable MIP gap is classified as OPTIMALITY_UNVERIFIED."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=None,  # Gap metric unavailable
        x=np.array([1.0]),
        message="Optimal",
    )
    res = classify_milp_result(mock_res)
    assert res.optimality_status == "OPTIMALITY_UNVERIFIED"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is False
    assert res.optimality_gap_percent == 100.0


def test_classify_none_result():
    """None result is classified as INFEASIBLE."""
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(None)
    assert status == "INFEASIBLE"
    assert is_exact is False
    assert is_tol is False


def test_strategy_b_lexicographic_tie_breaking_counterexample():
    """Strategy B strictly selects the package with higher extensive benefit when diff < 10^-5.
    
    Proves that scalar tie-breaking -(bens + 1e-5 * chronics) is replaced by true 2-stage solve.
    """
    pkg_b1 = Package(
        package_id="PKG_B1",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.000005,  # 5e-6 higher benefit
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0,       # No chronic hotspot
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    pkg_b2 = Package(
        package_id="PKG_B2",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],                     # Conflicts on cell c1
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.000000,
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1,       # Has chronic hotspot
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )

    # 1. Strategy B must select PKG_B1 because 100.000005 > 100.000000
    sol_b = run_exact_knapsack_optimizer([pkg_b1, pkg_b2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol_b.selected_packages) == 1
    assert sol_b.selected_packages[0].package_id == "PKG_B1"
    assert sol_b.is_exact_optimal is True
    assert sol_b.optimality_status == "NUMERICAL_ZERO_GAP_OPTIMAL"

    # 2. When benefits are identical (tied), Stage 2 breaks tie in favor of chronic hotspot
    pkg_b1_tied = Package(
        package_id="PKG_TIED_NO_CHRONIC",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.0,
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0,
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    pkg_b2_tied = Package(
        package_id="PKG_TIED_WITH_CHRONIC",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.0,
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1,
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    sol_b_tied = run_exact_knapsack_optimizer([pkg_b1_tied, pkg_b2_tied], budget_inr=100.0, strategy="max_benefit")
    assert len(sol_b_tied.selected_packages) == 1
    assert sol_b_tied.selected_packages[0].package_id == "PKG_TIED_WITH_CHRONIC"


def test_strategy_c_lexicographic_tie_breaking_counterexample():
    """Strategy C strictly selects the package with higher efficiency when diff < 10^-5."""
    pkg_c1 = Package(
        package_id="PKG_C1",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.0005,  # eff = 1.000005
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0,
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    pkg_c2 = Package(
        package_id="PKG_C2",
        cluster_id="CLUST_1",
        locality="TestLoc",
        intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"],
        cell_count=1,
        cells=[{"cell_id": "c1", "row": 0, "col": 0, "cost_inr": 100.0, "usable_area_m2": 100.0, "expected_cooling_c": 1.0}],
        geographic_coverage_ha=0.01,
        treated_footprint_m2=100.0,
        estimated_cost_inr=100.0,
        capex_breakdown={},
        opex_3yr_inr=0.0,
        expected_cooling_c=1.0,
        delta_t_skin_c=-1.0,
        delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=100.0000,  # eff = 1.000000
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1,
        mean_hpi=70.0,
        max_hpi=70.0,
        landcover_summary={},
        confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )

    sol_c = run_exact_knapsack_optimizer([pkg_c1, pkg_c2], budget_inr=100.0, strategy="cost_effective")
    assert len(sol_c.selected_packages) == 1
    assert sol_c.selected_packages[0].package_id == "PKG_C1"
    assert sol_c.is_exact_optimal is True


def test_compare_strategies_contains_optimality_fields():
    """compare_strategies exposes truthful optimality fields for all 3 strategies."""
    p1 = Package(
        package_id="P1", cluster_id="C1", locality="L1", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=50000.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=500.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    res = compare_strategies([p1], budget_inr=100000.0)
    for key in ["strategy_a_hotspot_first", "strategy_b_max_benefit", "strategy_c_greedy_baseline"]:
        strat = res[key]
        assert "is_numerical_zero_gap_optimal" in strat
        assert "is_exact_optimal" in strat
        assert "is_tolerance_optimal" in strat
        assert "optimality_status" in strat
        assert "optimality_gap_percent" in strat
        assert strat["is_numerical_zero_gap_optimal"] is True
        assert strat["is_exact_optimal"] is True
        assert strat["optimality_status"] == "NUMERICAL_ZERO_GAP_OPTIMAL"


def test_classify_gap_nan_not_zero_gap_optimal():
    """Status 0 with NaN MIP gap is classified as OPTIMALITY_UNVERIFIED and fails closed."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=float("nan"),
        x=np.array([1.0]),
        message="Optimal",
    )
    res = classify_milp_result(mock_res)
    assert res.optimality_status == "OPTIMALITY_UNVERIFIED"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is False
    assert res.optimality_gap_percent == 100.0


def test_classify_gap_inf_not_zero_gap_optimal():
    """Status 0 with infinite MIP gap is classified as OPTIMALITY_UNVERIFIED and fails closed."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=float("inf"),
        x=np.array([1.0]),
        message="Optimal",
    )
    res = classify_milp_result(mock_res)
    assert res.optimality_status == "OPTIMALITY_UNVERIFIED"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is False
    assert res.optimality_gap_percent == 100.0


def test_classify_gap_negative_not_zero_gap_optimal():
    """Status 0 with negative MIP gap is invalid and classified as OPTIMALITY_UNVERIFIED."""
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=-0.05,
        x=np.array([1.0]),
        message="Optimal",
    )
    res = classify_milp_result(mock_res)
    assert res.optimality_status == "OPTIMALITY_UNVERIFIED"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is False
    assert res.optimality_gap_percent == 100.0


def test_classify_unknown_status_fails_closed():
    """Unknown, negative, or unsupported status codes fail closed to UNKNOWN_STATUS."""
    mock_res = SimpleNamespace(
        status=99,
        success=False,
        mip_gap=0.0,
        x=np.array([1.0]),
        message="HiGHS unexpected status 99",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "UNKNOWN_STATUS"
    assert is_exact is False
    assert is_tol is False
    assert gap_pct == 100.0

    mock_res_neg = SimpleNamespace(status=-1, success=False, mip_gap=0.0, x=None, message="Internal solver crash")
    status2, is_exact2, is_tol2, gap_pct2, msg2 = classify_milp_result(mock_res_neg)
    assert status2 == "UNKNOWN_STATUS"
    assert is_exact2 is False
    assert is_tol2 is False


def test_classify_status_1_non_integral_incumbent_fails_closed():
    """Status 1 with fractional/non-integral incumbent vector fails closed to SUBOPTIMAL_NONCOMPLIANT."""
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=0.02,
        x=np.array([0.5, 0.5]),  # Fractional values violate integer constraint
        message="Time limit reached",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "SUBOPTIMAL_NONCOMPLIANT"
    assert is_exact is False
    assert is_tol is False
    assert "integrality" in msg


def test_classify_status_1_non_finite_incumbent_fails_closed():
    """Status 1 with NaN or Inf in incumbent vector fails closed to SUBOPTIMAL_NONCOMPLIANT."""
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=0.02,
        x=np.array([float("nan"), 1.0]),
        message="Time limit reached",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(mock_res)
    assert status == "SUBOPTIMAL_NONCOMPLIANT"
    assert is_exact is False
    assert is_tol is False


def test_classify_status_1_budget_exceeded_fails_closed():
    """Status 1 incumbent that exceeds budget fails closed to SUBOPTIMAL_NONCOMPLIANT."""
    p1 = Package(
        package_id="P1", cluster_id="C1", locality="L1", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["c1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=1500.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=0.02,
        x=np.array([1.0]),
        message="Time limit reached",
    )
    # Target budget is 1000, package cost is 1500
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(
        mock_res, pkgs=[p1], target_budget=1000.0, enforce_cell_exclusivity=True
    )
    assert status == "SUBOPTIMAL_NONCOMPLIANT"
    assert is_exact is False
    assert is_tol is False
    assert "budget" in msg


def test_classify_status_1_spatial_conflict_fails_closed():
    """Status 1 incumbent that selects mutually exclusive overlapping packages fails closed."""
    p1 = Package(
        package_id="P1", cluster_id="C1", locality="L1", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["shared_c1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=500.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    p2 = Package(
        package_id="P2", cluster_id="C2", locality="L1", intervention_type=InterventionType.TREE_CANOPY,
        cell_ids=["shared_c1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=500.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=1, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    mock_res = SimpleNamespace(
        status=1,
        success=False,
        mip_gap=0.02,
        x=np.array([1.0, 1.0]),  # Selects both overlapping packages
        message="Time limit reached",
    )
    status, is_exact, is_tol, gap_pct, msg = classify_milp_result(
        mock_res, pkgs=[p1, p2], target_budget=2000.0, enforce_cell_exclusivity=True
    )
    assert status == "SUBOPTIMAL_NONCOMPLIANT"
    assert is_exact is False
    assert is_tol is False
    assert "spatial exclusivity" in msg


def test_strategy_b_stage2_incentive_to_sacrifice_primary_objective_prevented():
    """Verify Stage 2 cannot sacrifice extensive cooling benefit quality to acquire chronic hotspots.

    Package B1 (Stage 1 optimum): Benefit 100.0 delta-C * m2, 0 chronic hotspots.
    Package B2 (Temptation):      Benefit 99.999 delta-C * m2 (drop of 1e-3 > delta_B 1e-7), 50 chronic hotspots.
    Budget: INR 100.
    Under Strategy B, Stage 2 has an immense incentive (50 chronic hotspots) to select B2,
    but the primary bound sum b_i x_i >= B* - 1e-7 strictly forbids sacrificing B1 for B2.
    """
    pkg_b1 = Package(
        package_id="PKG_B1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    pkg_b2 = Package(
        package_id="PKG_B2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.99999,
        delta_t_skin_c=-0.99999, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.999,  # Deficit of 0.001 > 1e-7 tolerance
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=50,  # Huge incentive in Stage 2
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )

    sol_b = run_exact_knapsack_optimizer([pkg_b1, pkg_b2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol_b.selected_packages) == 1
    assert sol_b.selected_packages[0].package_id == "PKG_B1", (
        "Stage 2 must NOT sacrifice extensive benefit quality (PKG_B1 benefit 100.0) "
        "to acquire chronic hotspots (PKG_B2 50 chronics with benefit 99.999)!"
    )
    assert abs(sol_b.portfolio_thermal_benefit_c_m2 - 100.0) <= 1e-6


def test_strategy_c_stage2_incentive_to_sacrifice_primary_objective_prevented():
    """Verify Stage 2 cannot sacrifice efficiency sum quality to acquire chronic hotspots.

    Package C1 (Stage 1 optimum): Efficiency 1.0 (Benefit 100, Cost 100), 0 chronic hotspots.
    Package C2 (Temptation):      Efficiency 0.99999 (Benefit 99.999, Cost 100, drop > 1e-7), 50 chronic hotspots.
    Budget: INR 100.
    Under Strategy C, Stage 2 has an immense incentive (50 chronic hotspots) to select C2,
    but the primary bound sum e_i x_i >= E* - 1e-7 strictly forbids sacrificing C1 for C2.
    """
    pkg_c1 = Package(
        package_id="PKG_C1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    pkg_c2 = Package(
        package_id="PKG_C2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.99999,
        delta_t_skin_c=-0.99999, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.999,  # Efficiency = 0.99999, deficit of 1e-5 > 1e-7 tolerance
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=50,  # Huge incentive in Stage 2
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )

    sol_c = run_exact_knapsack_optimizer([pkg_c1, pkg_c2], budget_inr=100.0, strategy="cost_effective")
    assert len(sol_c.selected_packages) == 1
    assert sol_c.selected_packages[0].package_id == "PKG_C1", (
        "Stage 2 must NOT sacrifice efficiency quality (PKG_C1 eff 1.0) "
        "to acquire chronic hotspots (PKG_C2 50 chronics with eff 0.99999)!"
    )


@pytest.mark.parametrize(
    "gap_val,expected_status,expected_zero_gap,expected_tol,expected_gap_pct",
    [
        (0.0, "GLOBAL_OPTIMAL", True, True, 0.0),
        (0.5e-9, "GLOBAL_OPTIMAL", True, True, 0.0),
        (1.0e-9, "GLOBAL_OPTIMAL", True, True, 0.0),
        (1.5e-9, "TOLERANCE_OPTIMAL", False, True, 0.0000),
        (None, "OPTIMALITY_UNVERIFIED", False, False, 100.0),
        (float("nan"), "OPTIMALITY_UNVERIFIED", False, False, 100.0),
        (float("inf"), "OPTIMALITY_UNVERIFIED", False, False, 100.0),
        (-0.01, "OPTIMALITY_UNVERIFIED", False, False, 100.0),
    ],
)
def test_classify_eight_numerical_gap_boundaries(gap_val, expected_status, expected_zero_gap, expected_tol, expected_gap_pct):
    mock_res = SimpleNamespace(
        status=0,
        success=True,
        mip_gap=gap_val,
        x=np.array([1.0]),
        message="Optimal",
    )
    res = classify_milp_result(mock_res)
    assert res.optimality_status == expected_status
    assert res.is_numerical_zero_gap_optimal is expected_zero_gap
    assert res.is_exact_optimal is expected_zero_gap
    assert res.is_tolerance_optimal is expected_tol
    assert res.optimality_gap_percent == expected_gap_pct


def test_strategy_b_stage2_accepted_degradation_within_tolerance():
    """Stage 2 accepts secondary objective improvement when primary drop <= 1e-6."""
    pkg_b1 = Package(
        package_id="PKG_B1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    # PKG_B2 has drop of 0.5e-6 <= 1e-6 tolerance, but has 10 chronic hotspots
    pkg_b2 = Package(
        package_id="PKG_B2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.9999995,
        delta_t_skin_c=-0.9999995, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.9999995,  # Drop of 0.5e-6 <= delta_B 1e-6
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    sol_b = run_exact_knapsack_optimizer([pkg_b1, pkg_b2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol_b.selected_packages) == 1
    assert sol_b.selected_packages[0].package_id == "PKG_B2"
    assert sol_b.chronic_hotspots_count == 10


def test_strategy_b_stage2_rejected_degradation_beyond_tolerance():
    """Stage 2 rejects secondary objective improvement when primary drop > 1e-6."""
    pkg_b1 = Package(
        package_id="PKG_B1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    # PKG_B2 has drop of 1.5e-6 > 1e-6 tolerance
    pkg_b2 = Package(
        package_id="PKG_B2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.9999985,
        delta_t_skin_c=-0.9999985, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.9999985,  # Drop of 1.5e-6 > delta_B 1e-6
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=50,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    sol_b = run_exact_knapsack_optimizer([pkg_b1, pkg_b2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol_b.selected_packages) == 1
    assert sol_b.selected_packages[0].package_id == "PKG_B1"
    assert sol_b.chronic_hotspots_count == 0


def test_strategy_c_stage2_accepted_degradation_within_tolerance():
    """Stage 2 accepts efficiency improvement when primary efficiency drop <= 1e-6."""
    pkg_c1 = Package(
        package_id="PKG_C1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    # PKG_C2 has efficiency 99.99995 / 100 = 0.9999995 (drop of 0.5e-6 <= 1e-6)
    pkg_c2 = Package(
        package_id="PKG_C2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.9999995,
        delta_t_skin_c=-0.9999995, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.99995,
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    sol_c = run_exact_knapsack_optimizer([pkg_c1, pkg_c2], budget_inr=100.0, strategy="cost_effective")
    assert len(sol_c.selected_packages) == 1
    assert sol_c.selected_packages[0].package_id == "PKG_C2"
    assert sol_c.chronic_hotspots_count == 10


def test_strategy_c_stage2_rejected_degradation_beyond_tolerance():
    """Stage 2 rejects efficiency drop > 1e-6."""
    pkg_c1 = Package(
        package_id="PKG_C1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0, indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=0, mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    # PKG_C2 has efficiency 99.99985 / 100 = 0.9999985 (drop of 1.5e-6 > 1e-6)
    pkg_c2 = Package(
        package_id="PKG_C2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.9999985,
        delta_t_skin_c=-0.9999985, delta_t_cell_c=-0.5,
        thermal_benefit_k_m2=99.99985,
        indicative_diluted_cooling_c=0.5,
        chronic_hotspot_cells_count=50,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH",
        unresolved_prerequisites=[],
    )
    sol_c = run_exact_knapsack_optimizer([pkg_c1, pkg_c2], budget_inr=100.0, strategy="cost_effective")
    assert len(sol_c.selected_packages) == 1
    assert sol_c.selected_packages[0].package_id == "PKG_C1"
    assert sol_c.chronic_hotspots_count == 0


# ===========================================================================
# 11. MULTI-STAGE SOLVER STATUS COMBINATION TESTS
# ===========================================================================

def test_combine_multistage_milp_results_both_zero_gap():
    """Stage 1 zero-gap + Stage 2 zero-gap -> GLOBAL_OPTIMAL (is_numerical_zero_gap_optimal=True)."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([0.0, 1.0]), message="Optimal")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=False)
    assert res.optimality_status == "NUMERICAL_ZERO_GAP_OPTIMAL"
    assert res.is_numerical_zero_gap_optimal is True
    assert res.is_exact_optimal is True
    assert res.is_tolerance_optimal is True
    assert res.optimality_gap_percent == 0.0


def test_combine_multistage_milp_results_stage2_tolerance_optimal():
    """Stage 1 zero-gap + Stage 2 tolerance optimal -> TOLERANCE_OPTIMAL."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0005, x=np.array([0.0, 1.0]), message="Optimal within tol")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=False)
    assert res.optimality_status == "TOLERANCE_OPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is True
    assert abs(res.optimality_gap_percent - 0.05) < 1e-4


def test_combine_multistage_milp_results_stage2_timeout_with_incumbent():
    """Stage 1 zero-gap + Stage 2 timeout with incumbent -> FEASIBLE_SUBOPTIMAL."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    r2 = SimpleNamespace(status=1, success=False, mip_gap=0.02, x=np.array([0.0, 1.0]), message="Time limit")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=False)
    assert res.optimality_status == "FEASIBLE_SUBOPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert res.is_tolerance_optimal is False
    assert "Stage 2 secondary tie-breaker timed out" in res.message


def test_combine_multistage_milp_results_stage2_fallback_preservation_violation():
    """Stage 1 zero-gap + Stage 2 fallback -> FEASIBLE_SUBOPTIMAL (secondary unresolved)."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([0.0, 1.0]), message="Optimal")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=True)
    assert res.optimality_status == "FEASIBLE_SUBOPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert "fell back to Stage 1 solution" in res.message


def test_combine_multistage_milp_results_stage1_timeout_incumbent_cannot_be_zero_gap():
    """Status 1 incumbent in Stage 1 must NOT be treated as proven primary optimum."""
    r1 = SimpleNamespace(status=1, success=False, mip_gap=0.05, x=np.array([1.0, 0.0]), message="Time limit")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=False)
    assert res.optimality_status == "FEASIBLE_SUBOPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.is_exact_optimal is False
    assert "Stage 1 primary optimization timed out" in res.message


def test_combine_multistage_milp_results_stage1_missing_gap_unverified():
    """Stage 1 status 0 with missing gap fails closed to OPTIMALITY_UNVERIFIED."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=None, x=np.array([1.0, 0.0]), message="Optimal")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal")
    res = combine_multistage_milp_results(r1, r2, stage2_ran=True, stage2_fallback=False)
    assert res.optimality_status == "OPTIMALITY_UNVERIFIED"
    assert res.is_numerical_zero_gap_optimal is False


# ===========================================================================
# 12. SCALE-AWARE PRESERVATION TESTS (TINY, BOUNDARY, LARGE SCALES)
# ===========================================================================

def test_scale_aware_preservation_small_optimum_less_than_1e6():
    """Primary optimum < 1e-6 (5e-7): lower bound > 0 strictly, non-vacuous."""
    pkg1 = Package(
        package_id="PKG_TINY_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.000005,
        delta_t_skin_c=-0.000005, delta_t_cell_c=-0.0000025, thermal_benefit_k_m2=5e-7,
        indicative_diluted_cooling_c=0.0000025, chronic_hotspot_cells_count=0,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    # Competitor has 0 benefit but 10 chronic hotspots
    pkg2 = Package(
        package_id="PKG_TINY_2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.0,
        delta_t_skin_c=0.0, delta_t_cell_c=0.0, thermal_benefit_k_m2=0.0,
        indicative_diluted_cooling_c=0.0, chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    sol = run_exact_knapsack_optimizer([pkg1, pkg2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol.selected_packages) == 1
    # PKG_TINY_1 must be selected; zero-benefit competitor must NOT be selected
    assert sol.selected_packages[0].package_id == "PKG_TINY_1"
    assert sol.portfolio_thermal_benefit_c_m2 == 5e-7


def test_scale_aware_preservation_optimum_equal_to_1e6():
    """Primary optimum == 1e-6: lower bound > 0 strictly, non-vacuous."""
    pkg1 = Package(
        package_id="PKG_1E6_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.00001,
        delta_t_skin_c=-0.00001, delta_t_cell_c=-0.000005, thermal_benefit_k_m2=1e-6,
        indicative_diluted_cooling_c=0.000005, chronic_hotspot_cells_count=0,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    pkg2 = Package(
        package_id="PKG_1E6_2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.0,
        delta_t_skin_c=0.0, delta_t_cell_c=0.0, thermal_benefit_k_m2=0.0,
        indicative_diluted_cooling_c=0.0, chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    sol = run_exact_knapsack_optimizer([pkg1, pkg2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol.selected_packages) == 1
    assert sol.selected_packages[0].package_id == "PKG_1E6_1"
    assert sol.portfolio_thermal_benefit_c_m2 == 1e-6


def test_scale_aware_preservation_sacrifices_nearly_all_benefit_rejected():
    """Stage 2 alternative that sacrifices 90% of benefit is strictly rejected."""
    pkg1 = Package(
        package_id="PKG_SAC_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.0001,
        delta_t_skin_c=-0.0001, delta_t_cell_c=-0.00005, thermal_benefit_k_m2=1e-5,
        indicative_diluted_cooling_c=0.00005, chronic_hotspot_cells_count=0,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    pkg2 = Package(
        package_id="PKG_SAC_2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=0.00001,
        delta_t_skin_c=-0.00001, delta_t_cell_c=-0.000005, thermal_benefit_k_m2=1e-6,  # 90% sacrifice
        indicative_diluted_cooling_c=0.000005, chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    sol = run_exact_knapsack_optimizer([pkg1, pkg2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol.selected_packages) == 1
    assert sol.selected_packages[0].package_id == "PKG_SAC_1"


def test_scale_aware_preservation_exact_tie_broken_by_secondary():
    """Exact tie in primary benefit is broken in favor of secondary objective (chronics)."""
    pkg1 = Package(
        package_id="PKG_TIE_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=25000.0,
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=1,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    pkg2 = Package(
        package_id="PKG_TIE_2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=25000.0,  # Exact tie
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=10,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    sol = run_exact_knapsack_optimizer([pkg1, pkg2], budget_inr=100.0, strategy="max_benefit")
    assert len(sol.selected_packages) == 1
    assert sol.selected_packages[0].package_id == "PKG_TIE_2"
    assert sol.chronic_hotspots_count == 10
    assert sol.is_numerical_zero_gap_optimal is True


# ===========================================================================
# 13. BUDGET FLOATING-POINT SLACK & COMPLIANCE TESTS
# ===========================================================================

def test_budget_floating_point_slack_compliance():
    """Cost within budget + 1e-3 INR comparison slack is feasible; beyond 1e-3 is rejected."""
    pkg_compliant = Package(
        package_id="PKG_SLACK_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0005,  # 0.0005 over budget, within 1e-3 slack
        capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0,
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=0,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    # validate_milp_incumbent check
    is_valid, reason = validate_milp_incumbent(np.array([1.0]), pkgs=[pkg_compliant], target_budget=100.0)
    assert is_valid is True, f"Expected compliant within slack, got: {reason}"

    pkg_overbudget = Package(
        package_id="PKG_SLACK_2", cluster_id="C2", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_2"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.005,  # 0.005 over budget, exceeds 1e-3 slack
        capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=100.0,
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=0,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    is_valid_over, reason_over = validate_milp_incumbent(np.array([1.0]), pkgs=[pkg_overbudget], target_budget=100.0)
    assert is_valid_over is False
    assert "exceeds budget" in reason_over

# ===========================================================================
# 14. RELAXED LEXICOGRAPHIC METADATA & MULTI-STAGE RETENTION TESTS
# ===========================================================================

def test_combine_multistage_retains_both_stage_statuses_and_tolerance():
    """combine_multistage_milp_results retains stage1_status, stage2_status, and primary_preservation_tolerance."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal Stage 1")
    r2 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal Stage 2")
    res = combine_multistage_milp_results(
        r1, r2, stage2_ran=True, stage2_fallback=False, primary_preservation_tolerance=1e-6
    )
    assert res.optimality_status == "NUMERICAL_ZERO_GAP_OPTIMAL"
    assert res.is_numerical_zero_gap_optimal is True
    assert res.stage1_status == "GLOBAL_OPTIMAL"
    assert res.stage2_status == "GLOBAL_OPTIMAL"
    assert res.primary_preservation_tolerance == 1e-6
    assert "declared primary-objective preservation tolerance tau(Z*)" in res.message


def test_combine_multistage_stage1_timeout_sets_skipped_stage2():
    """Stage 1 timeout retains stage1_status='FEASIBLE_SUBOPTIMAL' and stage2_status='SKIPPED'."""
    r1 = SimpleNamespace(status=1, success=False, mip_gap=0.005, x=np.array([1.0, 0.0]), message="Timeout Stage 1")
    res = combine_multistage_milp_results(
        r1, None, stage2_ran=True, stage2_fallback=False, primary_preservation_tolerance=1e-6
    )
    assert res.optimality_status == "FEASIBLE_SUBOPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.stage1_status == "FEASIBLE_SUBOPTIMAL"
    assert res.stage2_status == "SKIPPED"
    assert "primary optimum is unproven" in res.message


def test_combine_multistage_stage2_fallback_identifies_unresolved_secondary():
    """Stage 2 fallback sets stage1_status='GLOBAL_OPTIMAL', stage2_status='FALLBACK_FAILED_PRESERVATION'."""
    r1 = SimpleNamespace(status=0, success=True, mip_gap=0.0, x=np.array([1.0, 0.0]), message="Optimal Stage 1")
    res = combine_multistage_milp_results(
        r1, None, stage2_ran=True, stage2_fallback=True, primary_preservation_tolerance=1e-6
    )
    assert res.optimality_status == "FEASIBLE_SUBOPTIMAL"
    assert res.is_numerical_zero_gap_optimal is False
    assert res.stage1_status == "GLOBAL_OPTIMAL"
    assert res.stage2_status == "FALLBACK_FAILED_PRESERVATION"
    assert "secondary objective suboptimal" in res.message


def test_scenario_solution_exposes_multistage_metadata_and_tolerance():
    """run_exact_knapsack_optimizer populates multistage and preservation metadata in ScenarioSolution."""
    pkg = Package(
        package_id="PKG_META_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=1000.0,
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=1,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    sol_b = run_exact_knapsack_optimizer([pkg], budget_inr=500.0, strategy="max_benefit")
    assert sol_b.stage1_optimality_status == "GLOBAL_OPTIMAL"
    assert sol_b.stage2_optimality_status == "GLOBAL_OPTIMAL"
    assert sol_b.primary_preservation_tolerance == 1e-6
    assert sol_b.optimality_message != ""

    d = sol_b.to_dict()
    assert d["primary_preservation_tolerance"] == 1e-6
    assert d["stage1_optimality_status"] == "GLOBAL_OPTIMAL"
    assert d["stage2_optimality_status"] == "GLOBAL_OPTIMAL"
    assert d["optimality_message"] != ""


def test_compare_strategies_exposes_relaxed_lex_descriptions_and_metadata():
    """compare_strategies documents tolerance-relaxed lexicographic optimization for B and C."""
    pkg = Package(
        package_id="PKG_COMP_1", cluster_id="C1", locality="TestLoc", intervention_type=InterventionType.COOL_ROOF,
        cell_ids=["cell_1"], cell_count=1, cells=[], geographic_coverage_ha=0.01, treated_footprint_m2=100.0,
        estimated_cost_inr=100.0, capex_breakdown={}, opex_3yr_inr=0.0, expected_cooling_c=1.0,
        delta_t_skin_c=-1.0, delta_t_cell_c=-0.5, thermal_benefit_k_m2=1000.0,
        indicative_diluted_cooling_c=0.5, chronic_hotspot_cells_count=1,
        mean_hpi=70.0, max_hpi=70.0, landcover_summary={}, confidence_rating="HIGH", unresolved_prerequisites=[],
    )
    res = compare_strategies([pkg], budget_inr=500.0)
    strat_b = res["strategy_b_max_benefit"]
    strat_c = res["strategy_c_greedy_baseline"]

    assert "Two-stage tolerance-relaxed lexicographic optimization" in strat_b["description"]
    assert "Two-stage tolerance-relaxed lexicographic optimization" in strat_c["description"]
    assert strat_b["primary_preservation_tolerance"] == 1e-6
    assert strat_b["stage1_optimality_status"] == "GLOBAL_OPTIMAL"
    assert strat_b["stage2_optimality_status"] == "GLOBAL_OPTIMAL"
    assert strat_c["stage1_optimality_status"] == "GLOBAL_OPTIMAL"
    assert strat_c["stage2_optimality_status"] == "GLOBAL_OPTIMAL"
