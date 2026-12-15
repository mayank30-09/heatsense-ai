"""Combinatorial Toy Verification Suite for Stage D Optimizers (Task A.10 / Gate-06).

Provides exhaustive brute-force enumeration over all 2^N subsets on a controlled 5-package
canonical problem to formally prove:
1. Exact 0-1 Spatial MILP (via SciPy HiGHS Branch-and-Cut) discovers the true global optimum.
2. Exact 0-1 Knapsack Dynamic Programming solver discovers the identical true global optimum.
3. The numerical optimality gap between brute-force search and both solvers is strictly 0.00%.
4. Lexicographic multi-stage optimization (hotspot_first) matches exhaustive two-stage search.
5. Spatial cell exclusivity is strictly respected without cell duplication.
"""

from __future__ import annotations

import itertools
import pytest

from gis.interventions import InterventionType
from gis.interventions.optimization import (
    Package,
    _solve_exact_package_spatial_milp,
    run_exact_knapsack_optimizer,
)


@pytest.fixture
def canonical_five_packages() -> list[Package]:
    """Provide a deterministic suite of 5 diverse packages for combinatorial validation."""
    return [
        Package(
            package_id="PKG_1",
            cluster_id="CLUST_1",
            locality="Udhana",
            intervention_type=InterventionType.COOL_ROOF,
            cell_ids=["R100_C100"],
            cell_count=1,
            cells=[],
            geographic_coverage_ha=0.1,
            treated_footprint_m2=2000.0,
            estimated_cost_inr=1_200_000.0,
            capex_breakdown={},
            opex_3yr_inr=120_000.0,
            expected_cooling_c=2.0,
            delta_t_skin_c=8.59,
            delta_t_cell_c=2.0,
            thermal_benefit_k_m2=4_500.0,
            indicative_diluted_cooling_c=2.0,
            chronic_hotspot_cells_count=1,
            mean_hpi=75.0,
            max_hpi=75.0,
            landcover_summary={},
            confidence_rating="HIGH",
            unresolved_prerequisites=[],
        ),
        Package(
            package_id="PKG_2",
            cluster_id="CLUST_2",
            locality="Udhana",
            intervention_type=InterventionType.TREE_CANOPY,
            cell_ids=["R101_C101"],
            cell_count=1,
            cells=[],
            geographic_coverage_ha=0.1,
            treated_footprint_m2=1500.0,
            estimated_cost_inr=800_000.0,
            capex_breakdown={},
            opex_3yr_inr=80_000.0,
            expected_cooling_c=1.8,
            delta_t_skin_c=8.59,
            delta_t_cell_c=1.8,
            thermal_benefit_k_m2=3_200.0,
            indicative_diluted_cooling_c=1.8,
            chronic_hotspot_cells_count=0,
            mean_hpi=65.0,
            max_hpi=65.0,
            landcover_summary={},
            confidence_rating="HIGH",
            unresolved_prerequisites=[],
        ),
        Package(
            package_id="PKG_3",
            cluster_id="CLUST_3",
            locality="Katargam",
            intervention_type=InterventionType.COOL_ROOF,
            cell_ids=["R102_C102"],
            cell_count=1,
            cells=[],
            geographic_coverage_ha=0.1,
            treated_footprint_m2=2500.0,
            estimated_cost_inr=1_500_000.0,
            capex_breakdown={},
            opex_3yr_inr=150_000.0,
            expected_cooling_c=2.2,
            delta_t_skin_c=8.59,
            delta_t_cell_c=2.2,
            thermal_benefit_k_m2=5_800.0,
            indicative_diluted_cooling_c=2.2,
            chronic_hotspot_cells_count=1,
            mean_hpi=80.0,
            max_hpi=80.0,
            landcover_summary={},
            confidence_rating="HIGH",
            unresolved_prerequisites=[],
        ),
        Package(
            package_id="PKG_4",
            cluster_id="CLUST_4",
            locality="Varachha",
            intervention_type=InterventionType.COOL_PAVEMENT,
            cell_ids=["R103_C103"],
            cell_count=1,
            cells=[],
            geographic_coverage_ha=0.1,
            treated_footprint_m2=3000.0,
            estimated_cost_inr=2_000_000.0,
            capex_breakdown={},
            opex_3yr_inr=200_000.0,
            expected_cooling_c=1.5,
            delta_t_skin_c=8.59,
            delta_t_cell_c=1.5,
            thermal_benefit_k_m2=7_400.0,
            indicative_diluted_cooling_c=1.5,
            chronic_hotspot_cells_count=1,
            mean_hpi=70.0,
            max_hpi=70.0,
            landcover_summary={},
            confidence_rating="HIGH",
            unresolved_prerequisites=[],
        ),
        Package(
            package_id="PKG_5",
            cluster_id="CLUST_5",
            locality="Limbayat",
            intervention_type=InterventionType.TREE_CANOPY,
            cell_ids=["R104_C104"],
            cell_count=1,
            cells=[],
            geographic_coverage_ha=0.1,
            treated_footprint_m2=1000.0,
            estimated_cost_inr=600_000.0,
            capex_breakdown={},
            opex_3yr_inr=60_000.0,
            expected_cooling_c=1.2,
            delta_t_skin_c=8.59,
            delta_t_cell_c=1.2,
            thermal_benefit_k_m2=2_100.0,
            indicative_diluted_cooling_c=1.2,
            chronic_hotspot_cells_count=0,
            mean_hpi=60.0,
            max_hpi=60.0,
            landcover_summary={},
            confidence_rating="HIGH",
            unresolved_prerequisites=[],
        ),
    ]


def test_brute_force_vs_exact_solvers_max_benefit(canonical_five_packages: list[Package]):
    """Verify that both MILP and Exact DP achieve 0.00% gap against exhaustive combinatorial search."""
    pkgs = canonical_five_packages
    budget_inr = 3_500_000.0

    # 1. Exhaustive combinatorial enumeration (2^5 = 32 subsets)
    best_benefit = -1.0
    best_combo: tuple[Package, ...] = ()
    for r in range(len(pkgs) + 1):
        for combo in itertools.combinations(pkgs, r):
            cost = sum(p.estimated_cost_inr for p in combo)
            if cost <= budget_inr:
                benefit = sum(p.thermal_benefit_k_m2 for p in combo)
                if benefit > best_benefit:
                    best_benefit = benefit
                    best_combo = combo

    brute_force_ids = sorted([p.package_id for p in best_combo])
    brute_force_cost = sum(p.estimated_cost_inr for p in best_combo)

    # 2. Exact Spatial MILP (SciPy HiGHS)
    milp_pkgs, milp_class = _solve_exact_package_spatial_milp(
        pkgs, budget_inr, strat="max_benefit", return_classification=True
    )
    milp_ids = sorted([p.package_id for p in milp_pkgs])
    milp_cost = sum(p.estimated_cost_inr for p in milp_pkgs)
    milp_benefit = sum(p.thermal_benefit_k_m2 for p in milp_pkgs)

    # 3. Exact 0-1 Knapsack DP
    dp_sol = run_exact_knapsack_optimizer(pkgs, budget_inr, strategy="max_benefit")
    dp_ids = sorted([p.package_id for p in dp_sol.selected_packages])
    dp_cost = sum(p.estimated_cost_inr for p in dp_sol.selected_packages)
    dp_benefit = sum(p.thermal_benefit_k_m2 for p in dp_sol.selected_packages)

    # Assertions: 0.00% Optimality Gap and Exact Identification
    assert milp_cost <= budget_inr
    assert dp_cost <= budget_inr
    assert milp_benefit == pytest.approx(best_benefit, rel=1e-6)
    assert dp_benefit == pytest.approx(best_benefit, rel=1e-6)
    assert milp_ids == brute_force_ids
    assert dp_ids == brute_force_ids

    # Optimality classification assertions
    assert milp_class.is_numerical_zero_gap_optimal is True
    assert milp_class.optimality_gap_percent == 0.0
    assert dp_sol.is_numerical_zero_gap_optimal is True


def test_brute_force_vs_exact_solvers_hotspot_first(canonical_five_packages: list[Package]):
    """Verify that multi-stage lexicographic optimization matches two-stage exhaustive search."""
    pkgs = canonical_five_packages
    budget_inr = 3_500_000.0

    # 1. Exhaustive lexicographic search: Stage 1 = max hotspots; Stage 2 = max benefit
    max_hotspots = -1
    for r in range(len(pkgs) + 1):
        for combo in itertools.combinations(pkgs, r):
            if sum(p.estimated_cost_inr for p in combo) <= budget_inr:
                hotspots = sum(p.chronic_hotspot_cells_count for p in combo)
                if hotspots > max_hotspots:
                    max_hotspots = hotspots

    best_benefit_hotspot_first = -1.0
    best_combo_hotspot_first: tuple[Package, ...] = ()
    for r in range(len(pkgs) + 1):
        for combo in itertools.combinations(pkgs, r):
            if sum(p.estimated_cost_inr for p in combo) <= budget_inr:
                if sum(p.chronic_hotspot_cells_count for p in combo) == max_hotspots:
                    benefit = sum(p.thermal_benefit_k_m2 for p in combo)
                    if benefit > best_benefit_hotspot_first:
                        best_benefit_hotspot_first = benefit
                        best_combo_hotspot_first = combo

    brute_force_hotspot_ids = sorted([p.package_id for p in best_combo_hotspot_first])

    # 2. Exact Spatial MILP (hotspot_first)
    milp_pkgs, milp_class = _solve_exact_package_spatial_milp(
        pkgs, budget_inr, strat="hotspot_first", return_classification=True
    )
    milp_ids = sorted([p.package_id for p in milp_pkgs])
    milp_hotspots = sum(p.chronic_hotspot_cells_count for p in milp_pkgs)
    milp_benefit = sum(p.thermal_benefit_k_m2 for p in milp_pkgs)

    # 3. Exact 0-1 Knapsack DP (hotspot_first)
    dp_sol = run_exact_knapsack_optimizer(pkgs, budget_inr, strategy="hotspot_first")
    dp_ids = sorted([p.package_id for p in dp_sol.selected_packages])
    dp_hotspots = sum(p.chronic_hotspot_cells_count for p in dp_sol.selected_packages)
    dp_benefit = sum(p.thermal_benefit_k_m2 for p in dp_sol.selected_packages)

    assert milp_hotspots == max_hotspots
    assert dp_hotspots == max_hotspots
    assert milp_benefit == pytest.approx(best_benefit_hotspot_first, rel=1e-6)
    assert dp_benefit == pytest.approx(best_benefit_hotspot_first, rel=1e-6)
    assert milp_ids == brute_force_hotspot_ids
    assert dp_ids == brute_force_hotspot_ids


def test_brute_force_spatial_exclusivity(canonical_five_packages: list[Package]):
    """Verify that neither optimizer selects overlapping packages sharing the same spatial cell."""
    pkgs = canonical_five_packages
    # Introduce spatial conflict: PKG_1 and PKG_2 both compete for cell R100_C100
    pkgs[0].cell_ids = ["R100_C100"]
    pkgs[1].cell_ids = ["R100_C100"]  # Conflict!

    budget_inr = 3_500_000.0

    # Exhaustive search with spatial exclusivity constraint
    best_benefit = -1.0
    best_combo: tuple[Package, ...] = ()
    for r in range(len(pkgs) + 1):
        for combo in itertools.combinations(pkgs, r):
            cost = sum(p.estimated_cost_inr for p in combo)
            if cost <= budget_inr:
                all_cells = [cid for p in combo for cid in p.cell_ids]
                if len(all_cells) == len(set(all_cells)):  # Strict exclusivity
                    benefit = sum(p.thermal_benefit_k_m2 for p in combo)
                    if benefit > best_benefit:
                        best_benefit = benefit
                        best_combo = combo

    brute_force_ids = sorted([p.package_id for p in best_combo])

    # MILP with cell exclusivity
    milp_pkgs = _solve_exact_package_spatial_milp(
        pkgs, budget_inr, strat="max_benefit", enforce_cell_exclusivity=True
    )
    milp_ids = sorted([p.package_id for p in milp_pkgs])
    milp_cells = [cid for p in milp_pkgs for cid in p.cell_ids]
    assert len(milp_cells) == len(set(milp_cells)), "MILP violated spatial exclusivity"
    assert milp_ids == brute_force_ids

    # DP with cell exclusivity
    dp_sol = run_exact_knapsack_optimizer(
        pkgs, budget_inr, strategy="max_benefit", enforce_cell_exclusivity=True
    )
    dp_ids = sorted([p.package_id for p in dp_sol.selected_packages])
    dp_cells = [cid for p in dp_sol.selected_packages for cid in p.cell_ids]
    assert len(dp_cells) == len(set(dp_cells)), "DP violated spatial exclusivity"
    assert dp_ids == brute_force_ids

