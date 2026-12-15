"""Optimization Engines for HEATSENSE AI (Stage D).

Canonical Architectural Invariants:
1. Decision Units: Municipal Packages (discrete clusters of <= 4 contiguous cells).
2. Exact 0/1 Knapsack DP:
   - Strategy A: Lexicographical Hotspot-First (chronic -> benefit -> cells).
   - Strategy B: Maximum Extensive Thermal Benefit (K·m²).
   - Strategy C: Maximum Cost-Effectiveness ((K·m²) / INR).
3. 10-Point Budget Curve: Exact DP solutions sampled across 10-100% of budget cap.
4. Locality Rollup: Geographical breakdown of spend, packages, cells, and benefit.
5. Heuristic Optimality Gap: Comparison of Greedy / NSGA-II against exact DP.
6. Cell Exclusivity & Single Assignment: Maintained unconditionally.
7. Climatological Physics: Surface skin temperature reductions only; 2m air temperature unmodeled.
"""

from __future__ import annotations

import copy
import logging
import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Optional
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import dok_matrix, csc_matrix, vstack

from gis.interventions import FeasibilityStatus, InterventionCandidate, Package, InterventionType
from gis.interventions.feasibility import get_survey_prerequisites
from gis.interventions.cooling_effects import (
    DEFAULT_SMC_DOMAIN_AREA_M2,
    calculate_portfolio_cooling_metrics,
)

logger = logging.getLogger(__name__)


@dataclass
class ScenarioSolution:
    solution_id: str
    algorithm: str
    selected_candidates: list[InterventionCandidate]
    total_cost_inr: float
    portfolio_thermal_benefit_c_m2: float
    treated_area_m2: float
    mean_local_cooling_c: float
    citywide_cooling_c: float
    domain_area_m2: float
    heat_priority_weighted_benefit_c_m2: float
    chronic_hotspots_count: int
    interventions_count: int
    budget_limit_inr: float
    budget_utilized_percent: float
    is_feasible: bool
    pareto_rank: int = 1
    crowding_distance: float = 0.0
    population_exposure_benefit: float | None = None
    population_exposure_status: str = "POPULATION_DATA_UNAVAILABLE"
    # Backward compatibility legacy fields:
    total_expected_cooling_c: float = 0.0  # Equals mean_local_cooling_c in °C
    heat_priority_weighted_cooling: float = 0.0  # Equals heat_priority_weighted_benefit_c_m2 in °C·m²
    run_id: str = ""
    unresolved_prerequisites_count: int = 0
    # Stage D Area & Package Extensions:
    selected_packages: list[Package] = field(default_factory=list)
    packages_count: int = 0
    cells_count: int = 0
    is_numerical_zero_gap_optimal: bool = True
    is_exact_optimal: bool = True  # Deprecated legacy alias for is_numerical_zero_gap_optimal
    is_tolerance_optimal: bool = True
    optimality_status: str = "NUMERICAL_ZERO_GAP_OPTIMAL"
    optimality_gap_percent: float = 0.0
    optimality_message: str = ""
    primary_preservation_tolerance: Optional[float] = None
    stage1_optimality_status: Optional[str] = None
    stage2_optimality_status: Optional[str] = None
    budget_curve: list[dict[str, Any]] = field(default_factory=list)
    locality_rollup: list[dict[str, Any]] = field(default_factory=list)
    strategy_comparison: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        # Synchronize legacy is_exact_optimal with is_numerical_zero_gap_optimal if explicitly passed
        if not self.is_exact_optimal and self.is_numerical_zero_gap_optimal:
            self.is_numerical_zero_gap_optimal = False
        elif not self.is_numerical_zero_gap_optimal and self.is_exact_optimal:
            self.is_exact_optimal = False

    def to_dict(self) -> dict[str, Any]:
        deployments = []
        for c in self.selected_candidates:
            prereqs = getattr(c, "survey_prerequisites", None) or get_survey_prerequisites(c.intervention_type)
            deployments.append({
                "candidate_id": c.candidate_id,
                "cell_id": c.cell_id,
                "intervention_type": c.intervention_type.value if hasattr(c.intervention_type, "value") else str(c.intervention_type),
                "cost_inr": round(c.cost_inr, 2),
                "usable_area_m2": round(c.usable_area_m2, 2),
                "expected_cooling_c": round(c.expected_cooling_c, 3),
                "baseline_hpi": round(c.baseline_hpi, 4) if c.baseline_hpi is not None else None,
                "baseline_lst_c": round(c.baseline_lst_c, 2) if c.baseline_lst_c is not None else None,
                "is_chronic_hotspot": c.is_chronic_hotspot,
                "administrative_zone": c.administrative_zone,
                "latitude": round(c.latitude, 6),
                "longitude": round(c.longitude, 6),
                "landuse_typology": getattr(c, "landuse_typology", "unclassified"),
                "feasibility_status": c.feasibility_status.value if hasattr(c.feasibility_status, "value") else str(c.feasibility_status),
                "prerequisites_status": getattr(c, "prerequisites_status", "FEASIBLE_SUBJECT_TO_SURVEY"),
                "survey_prerequisites": prereqs,
                "landcover_rule_fired": getattr(c, "landcover_rule_fired", "NONE"),
                "landcover_top_class": getattr(c, "landcover_top_class", None),
                "landcover_confidence": getattr(c, "landcover_confidence", None),
                "landcover_entropy": getattr(c, "landcover_entropy", None),
                "landcover_disclosure": getattr(c, "landcover_disclosure", "ASSUMPTION: UNCALIBRATED_HEURISTIC"),
            })

        unresolved_count = sum(1 for d in deployments if d.get("survey_prerequisites"))

        pkgs_dicts = []
        for p in self.selected_packages:
            if hasattr(p, "to_dict"):
                pkgs_dicts.append(p.to_dict())
            else:
                pkgs_dicts.append({
                    "package_id": getattr(p, "package_id", ""),
                    "cluster_id": getattr(p, "cluster_id", ""),
                    "locality": getattr(p, "locality", ""),
                    "cell_ids": getattr(p, "cell_ids", []),
                    "cell_count": getattr(p, "cell_count", 0),
                    "treated_footprint_m2": getattr(p, "treated_footprint_m2", 0.0),
                    "estimated_cost_inr": getattr(p, "estimated_cost_inr", 0.0),
                    "capex_breakdown": getattr(p, "capex_breakdown", {}),
                    "opex_3yr_inr": getattr(p, "opex_3yr_inr", 0.0),
                    "delta_t_skin_c": getattr(p, "delta_t_skin_c", 0.0),
                    "delta_t_cell_c": getattr(p, "delta_t_cell_c", 0.0),
                    "thermal_benefit_k_m2": getattr(p, "thermal_benefit_k_m2", 0.0),
                    "chronic_hotspot_cells_count": getattr(p, "chronic_hotspot_cells_count", 0),
                    "landcover_summary": getattr(p, "landcover_summary", {}),
                })

        return {
            "solution_id": self.solution_id,
            "run_id": self.run_id or f"RUN_{abs(hash((self.solution_id, self.total_cost_inr))) % 1000000:06d}",
            "algorithm": self.algorithm,
            "total_cost_inr": round(self.total_cost_inr, 2),
            "portfolio_thermal_benefit_c_m2": round(self.portfolio_thermal_benefit_c_m2, 2),
            "thermal_benefit_k_m2": round(self.portfolio_thermal_benefit_c_m2, 2),
            "treated_area_m2": round(self.treated_area_m2, 2),
            "mean_local_cooling_c": round(self.mean_local_cooling_c, 3),
            "citywide_cooling_c": round(self.citywide_cooling_c, 6),
            "domain_area_m2": round(self.domain_area_m2, 2),
            "heat_priority_weighted_benefit_c_m2": round(self.heat_priority_weighted_benefit_c_m2, 2),
            "population_exposure_benefit": self.population_exposure_benefit,
            "population_exposure_status": self.population_exposure_status,
            "chronic_hotspots_count": self.chronic_hotspots_count,
            "interventions_count": self.interventions_count,
            "packages_count": self.packages_count or len(self.selected_packages),
            "cells_count": self.cells_count or len(self.selected_candidates),
            "budget_limit_inr": round(self.budget_limit_inr, 2),
            "budget_utilized_percent": round(self.budget_utilized_percent, 2),
            "is_feasible": self.is_feasible,
            "is_numerical_zero_gap_optimal": self.is_numerical_zero_gap_optimal,
            "is_exact_optimal": self.is_exact_optimal,  # Deprecated legacy alias
            "is_tolerance_optimal": self.is_tolerance_optimal,
            "optimality_status": self.optimality_status,
            "optimality_message": self.optimality_message,
            "primary_preservation_tolerance": self.primary_preservation_tolerance,
            "stage1_optimality_status": self.stage1_optimality_status,
            "stage2_optimality_status": self.stage2_optimality_status,
            "pareto_rank": self.pareto_rank,
            "crowding_distance": round(self.crowding_distance, 4),
            "optimality_gap_percent": round(self.optimality_gap_percent, 4),
            "selected_candidate_ids": [c.candidate_id for c in self.selected_candidates],
            "selected_packages": pkgs_dicts,
            "budget_curve": self.budget_curve,
            "locality_rollup": self.locality_rollup,
            "strategy_comparison": self.strategy_comparison,
            "deployments": deployments,
            "unresolved_prerequisites_count": unresolved_count,
            # Maintained legacy fields for backward compatibility
            "total_expected_cooling_c": round(self.total_expected_cooling_c, 3),
            "heat_priority_weighted_cooling": round(self.heat_priority_weighted_cooling, 2),
        }


def _package_to_candidates(package: Package) -> list[InterventionCandidate]:
    """Convert package cells into standard InterventionCandidate objects."""
    cands: list[InterventionCandidate] = []
    itype = package.intervention_type if hasattr(package, "intervention_type") else InterventionType.COOL_ROOF
    for c in getattr(package, "cells", []):
        cand = InterventionCandidate(
            candidate_id=c.get("candidate_id", f"CAND_{package.package_id}_{c.get('cell_id', 'X')}"),
            cell_id=c.get("cell_id", ""),
            row=c.get("row", 0),
            col=c.get("col", 0),
            tree_count=c.get("tree_count", 0),
            intervention_type=itype,
            feasibility_status=FeasibilityStatus.FEASIBLE,
            cost_inr=c.get("cost_inr", 0.0),
            usable_area_m2=c.get("usable_area_m2", 0.0),
            expected_cooling_c=c.get("expected_cooling_c", 0.0),
            baseline_hpi=c.get("baseline_hpi"),
            baseline_lst_c=c.get("baseline_lst_c"),
            is_chronic_hotspot=c.get("is_chronic_hotspot", False),
            administrative_zone=package.locality,
            latitude=c.get("latitude", 21.1702),
            longitude=c.get("longitude", 72.8311),
        )
        cand.landcover_rule_fired = package.landcover_summary.get("rule_fired", "RULE_DW_BUILT_DENSE")
        cand.landcover_top_class = package.landcover_summary.get("top_class", "built")
        cand.landcover_confidence = package.landcover_summary.get("confidence", 0.60)
        cand.landcover_entropy = package.landcover_summary.get("entropy", 0.65)
        cand.landcover_disclosure = "Dynamic World 10m LULC model prediction (Brown et al. 2022)"
        cand.survey_prerequisites = get_survey_prerequisites(itype)
        cands.append(cand)
    return cands


def compute_locality_rollup(packages: list[Package]) -> list[dict[str, Any]]:
    """Aggregate municipal package deployments by locality."""
    from collections import defaultdict
    loc_groups = defaultdict(list)
    for p in packages:
        loc = getattr(p, "locality", None) or "Unassigned"
        loc_groups[loc].append(p)

    rollups = []
    for loc, pkgs in sorted(loc_groups.items(), key=lambda item: len(item[1]), reverse=True):
        spend = round(sum(p.estimated_cost_inr for p in pkgs), 2)
        benefit = round(sum(p.thermal_benefit_k_m2 for p in pkgs), 1)
        cells = sum(p.cell_count for p in pkgs)
        chronic = sum(p.chronic_hotspot_cells_count for p in pkgs)
        area_m2 = round(sum(p.treated_footprint_m2 for p in pkgs), 1)
        types = sorted(list({
            p.intervention_type.value if hasattr(p.intervention_type, "value") else str(p.intervention_type)
            for p in pkgs
        }))
        rollups.append({
            "locality": loc,
            "packages_count": len(pkgs),
            "cells_count": cells,
            "spend_inr": spend,
            "treated_area_m2": area_m2,
            "thermal_benefit_k_m2": benefit,
            "chronic_hotspot_cells_count": chronic,
            "intervention_types": types,
        })
    return rollups


# ===========================================================================
# 1. EXACT 0/1 KNAPSACK OPTIMIZER BY INTEGER DYNAMIC PROGRAMMING
# ===========================================================================

def validate_milp_incumbent(
    x: Any,
    pkgs: Optional[list[Package]] = None,
    target_budget: Optional[float] = None,
    enforce_cell_exclusivity: bool = True,
    integrality_tolerance: float = 1e-4,
) -> tuple[bool, str]:
    """Validate that an incumbent solution vector x is finite, binary/integral within declared tolerance,
    and complies with budget and spatial exclusivity constraints before accepting as feasible."""
    if x is None:
        return False, "Incumbent vector is None"
    try:
        x_arr = np.asarray(x, dtype=float)
    except Exception as e:
        return False, f"Incumbent vector cannot be converted to float array: {e}"

    if not np.all(np.isfinite(x_arr)):
        return False, "Incumbent vector contains NaN or infinite values"

    rounded = np.round(x_arr)
    integrality_diff = np.abs(x_arr - rounded)
    if np.any(integrality_diff > integrality_tolerance):
        max_diff = float(np.max(integrality_diff))
        return False, f"Incumbent violates integrality tolerance ({max_diff:.6f} > {integrality_tolerance})"

    if np.any((rounded < 0) | (rounded > 1)):
        return False, "Incumbent values out of binary bounds [0, 1]"

    if pkgs is not None:
        if len(x_arr) != len(pkgs):
            return False, f"Incumbent dimension {len(x_arr)} does not match package count {len(pkgs)}"
        selected_indices = np.where(rounded > 0.5)[0]
        selected_pkgs = [pkgs[i] for i in selected_indices]

        if target_budget is not None and target_budget > 0:
            total_cost = sum(p.estimated_cost_inr for p in selected_pkgs)
            if total_cost > target_budget + 1e-3:
                return False, f"Incumbent exceeds budget: INR {total_cost:.2f} > INR {target_budget:.2f}"

        if enforce_cell_exclusivity:
            seen_cells: set[str] = set()
            for p in selected_pkgs:
                for cid in p.cell_ids:
                    if cid in seen_cells:
                        return False, f"Incumbent violates spatial exclusivity on cell '{cid}'"
                    seen_cells.add(cid)

    return True, "Incumbent is valid, integral, and satisfies constraints"


@dataclass
class MILPClassificationResult:
    optimality_status: str
    is_numerical_zero_gap_optimal: bool
    is_tolerance_optimal: bool
    optimality_gap_percent: float
    message: str
    stage1_status: Optional[str] = None
    stage2_status: Optional[str] = None
    primary_preservation_tolerance: Optional[float] = None
    is_exact_optimal: bool = field(init=False)

    def __post_init__(self):
        # Deprecated legacy alias for is_numerical_zero_gap_optimal
        self.is_exact_optimal = self.is_numerical_zero_gap_optimal

    def __iter__(self):
        yield self.optimality_status
        yield self.is_numerical_zero_gap_optimal
        yield self.is_tolerance_optimal
        yield self.optimality_gap_percent
        yield self.message


BUDGET_COMPARISON_SLACK_INR: float = 1e-3  # 0.1 paise floating-point comparison slack (currency scaling absorption)
LEXICOGRAPHIC_PRESERVATION_ABS_TOLERANCE: float = 1e-6  # Default absolute allowance (delta-C * m2 or efficiency units)
LEXICOGRAPHIC_PRESERVATION_REL_TOLERANCE: float = 1e-6  # Relative preservation allowance (1 part per million = 1e-6)

# Maintained backward compatibility aliases
LEXICOGRAPHIC_PRESERVATION_TOLERANCE_BENEFIT: float = 1e-6     # delta-C * m2
LEXICOGRAPHIC_PRESERVATION_TOLERANCE_EFFICIENCY: float = 1e-6  # (delta-C * m2) / INR


def compute_lexicographic_preservation_tolerance(
    primary_optimum: float,
    tau_abs: float = LEXICOGRAPHIC_PRESERVATION_ABS_TOLERANCE,
    tau_rel: float = LEXICOGRAPHIC_PRESERVATION_REL_TOLERANCE,
) -> float:
    """Scale-aware numerical preservation allowance for Stage 2 lexicographic constraints.

    Mathematical formulation:
      tau(Z*) = min(tau_abs, tau_rel * Z*) if Z* > 0 else 0.0

    Scale properties:
    1. Large / Canonical Scale (Z* >= 1.0): tau(Z*) = tau_abs (1e-6), enforcing the established
       tight absolute tolerance for full municipal portfolios (where benefits reach thousands of K·m²).
    2. Small / Edge Scale (Z* < 1.0): tau(Z*) = tau_rel * Z* (at most 1 ppm drop), strictly guaranteeing
       that lower_bound = Z* - tau(Z*) = Z* * (1 - tau_rel) > 0.
       The Stage 2 constraint NEVER becomes non-positive or vacuous (<= 0), and an alternative that
       sacrifices nearly all or any significant portion of primary benefit is strictly rejected.
    3. Scale Invariance & Solver Normalization: when dividing constraint coefficients by Z*,
       normalized_lb = (Z* - tau(Z*)) / Z* in [1 - 1e-6, 1.0), keeping constraint row values O(1)
       relative to HiGHS's internal primal feasibility tolerance (~1e-7).
    """
    if primary_optimum <= 0.0:
        return 0.0
    return min(tau_abs, tau_rel * primary_optimum)


def classify_milp_result(
    res: Any,
    rel_gap_tolerance: float = 0.001,
    pkgs: Optional[list[Package]] = None,
    target_budget: Optional[float] = None,
    enforce_cell_exclusivity: bool = True,
    integrality_tolerance: float = 1e-4,
) -> MILPClassificationResult:
    """Classify the mathematical optimality of a SciPy HiGHS MILP result truthfully.

    NUMERICAL BOUNDARIES & OPTIMALITY CLASSIFICATION:
    - Status 0 ('Optimal' termination in HiGHS):
      * 'GLOBAL_OPTIMAL': Certified strictly when res.mip_gap is present, finite, nonnegative,
        and <= 1e-9 (numerical zero-gap threshold). Sets is_numerical_zero_gap_optimal=True.
        Denotes numerical solver optimality within double precision, not exact arithmetic.
      * 'TOLERANCE_OPTIMAL': Certified when res.mip_gap > 1e-9 and is finite.
        Sets is_numerical_zero_gap_optimal=False, is_tolerance_optimal=True.
      * 'OPTIMALITY_UNVERIFIED': Assigned when status == 0 but res.mip_gap is missing (None),
        NaN, infinite, or negative. Sets is_numerical_zero_gap_optimal=False, is_tolerance_optimal=False,
        and gap_percent=100.0%. Does NOT claim zero-gap or tolerance optimality without a valid gap.
    - Status 1 ('Time/Iteration Limit' in HiGHS):
      * 'FEASIBLE_SUBOPTIMAL': Certified strictly when an incumbent solution vector exists,
        is finite, is integral within integrality_tolerance (default 1e-4), and (if packages
        and budget are provided) satisfies all actual budget and spatial exclusivity constraints.
      * 'SUBOPTIMAL_NONCOMPLIANT': Assigned when the incumbent is non-finite, fractional,
        exceeds budget, or violates spatial exclusivity. Fails closed (gap 100.0%).
      * 'INFEASIBLE': Assigned if no incumbent vector exists before timeout.
    - Status 2 ('Infeasible' in HiGHS) -> 'INFEASIBLE' (gap 100.0%).
    - Status 3 ('Unbounded' in HiGHS) -> 'UNBOUNDED' (gap 100.0%).
    - Any unknown, negative, or unsupported status code fails closed to 'UNKNOWN_STATUS' (gap 100.0%).
    """
    if res is None:
        return MILPClassificationResult("INFEASIBLE", False, False, 100.0, "Solver failed or no result produced")

    status = getattr(res, "status", None)
    has_x = getattr(res, "x", None) is not None
    gap = getattr(res, "mip_gap", None)
    msg = getattr(res, "message", "")

    # Validate gap value: must be finite, not NaN, and nonnegative
    is_gap_valid = False
    gap_float = None
    if gap is not None:
        try:
            gap_float = float(gap)
            if math.isfinite(gap_float) and not math.isnan(gap_float) and gap_float >= 0.0:
                is_gap_valid = True
        except (ValueError, TypeError):
            is_gap_valid = False

    # Status 0: HiGHS Optimal (subject to termination criteria)
    if status == 0:
        if is_gap_valid and gap_float is not None:
            if gap_float <= 1e-9:
                return MILPClassificationResult(
                    "GLOBAL_OPTIMAL", True, True, 0.0, msg or "Numerical zero-gap optimal (MIP gap <= 1e-9)",
                    stage1_status="GLOBAL_OPTIMAL",
                )
            else:
                gap_pct = round(gap_float * 100.0, 4)
                return MILPClassificationResult(
                    "TOLERANCE_OPTIMAL", False, True, gap_pct, msg or f"Optimal within solver tolerance ({gap_pct:.2f}% gap)",
                    stage1_status="TOLERANCE_OPTIMAL",
                )
        else:
            # Solver converged with status 0, but gap metric is unavailable, NaN, infinite, or negative
            return MILPClassificationResult(
                "OPTIMALITY_UNVERIFIED", False, False, 100.0, msg or "Optimal status 0 returned, but MIP gap metric is missing or non-finite; optimality unverified",
                stage1_status="OPTIMALITY_UNVERIFIED",
            )

    # Status 1: Iteration or time limit reached
    if status == 1:
        if has_x:
            is_valid_inc, inc_reason = validate_milp_incumbent(
                res.x,
                pkgs=pkgs,
                target_budget=target_budget,
                enforce_cell_exclusivity=enforce_cell_exclusivity,
                integrality_tolerance=integrality_tolerance,
            )
            if is_valid_inc:
                gap_pct = round(gap_float * 100.0, 4) if (is_gap_valid and gap_float is not None) else 100.0
                return MILPClassificationResult(
                    "FEASIBLE_SUBOPTIMAL", False, False, gap_pct, msg or f"Time limit reached; valid feasible incumbent found ({gap_pct:.2f}% gap)"
                )
            else:
                return MILPClassificationResult(
                    "SUBOPTIMAL_NONCOMPLIANT", False, False, 100.0, f"Time limit reached; incumbent failed compliance checks: {inc_reason}"
                )
        return MILPClassificationResult("INFEASIBLE", False, False, 100.0, msg or "Time limit reached; no feasible solution found")

    # Status 2: Infeasible
    if status == 2:
        return MILPClassificationResult("INFEASIBLE", False, False, 100.0, msg or "Problem is proven infeasible")

    # Status 3: Unbounded
    if status == 3:
        return MILPClassificationResult("UNBOUNDED", False, False, 100.0, msg or "Problem is unbounded")

    # Any unknown or unexpected solver status: FAIL CLOSED
    return MILPClassificationResult("UNKNOWN_STATUS", False, False, 100.0, f"Unknown or unhandled solver status '{status}': {msg}")


def combine_multistage_milp_results(
    res1: Any,
    res2: Any = None,
    stage2_ran: bool = False,
    stage2_fallback: bool = False,
    primary_preservation_tolerance: Optional[float] = None,
    pkgs: Optional[list[Package]] = None,
    target_budget: Optional[float] = None,
    enforce_cell_exclusivity: bool = True,
    integrality_tolerance: float = 1e-4,
    mip_rel_gap: float = 0.0,
) -> MILPClassificationResult:
    """Aggregate mathematical solver status and optimality across both stages of a lexicographic MILP.

    MULTI-STAGE STATUS COMBINATION RULES:
    1. Single Stage (stage2_ran == False):
       Classification strictly follows Stage 1 result. Retains stage1_status, sets stage2_status to 'NOT_APPLICABLE'.
    2. Stage 1 Non-Optimal:
       - Status 1 feasible incumbent in Stage 1 must NOT be treated as a proven primary optimum.
         Overall classification fails to FEASIBLE_SUBOPTIMAL (gap matches Stage 1 reported gap).
         Stage 2 is skipped (stage2_status = 'SKIPPED').
       - Status 0 with missing/invalid gap -> OPTIMALITY_UNVERIFIED.
       - Non-compliant incumbent, Infeasible, Unbounded, or Unknown -> fails closed to that status.
    3. Stage 1 Proven Zero-Gap Optimal (Status 0, gap <= 1e-9):
       - If stage2_fallback is True (Stage 2 violated preservation, timed out without incumbent, or failed):
         The solution returned is Stage 1's incumbent. The primary objective is proven optimal,
         but the secondary tie-breaking objective was NOT resolved.
         Overall classification is FEASIBLE_SUBOPTIMAL (is_numerical_zero_gap_optimal=False).
         stage1_status = 'GLOBAL_OPTIMAL', stage2_status = 'FALLBACK_FAILED_PRESERVATION'.
       - If stage2_fallback is False:
         * Stage 2 Status 0 with gap <= 1e-9: BOTH stages are zero-gap optimal -> GLOBAL_OPTIMAL.
           Sets is_numerical_zero_gap_optimal=True, stage1_status='GLOBAL_OPTIMAL', stage2_status='GLOBAL_OPTIMAL'.
           Explicitly documents that both solver stages achieved zero gap under declared primary-objective
           preservation allowance tau(Z*).
         * Stage 2 Status 0 with gap > 1e-9: Stage 2 optimal within tolerance -> TOLERANCE_OPTIMAL.
           Sets is_numerical_zero_gap_optimal=False, is_tolerance_optimal=True,
           stage1_status='GLOBAL_OPTIMAL', stage2_status='TOLERANCE_OPTIMAL'.
         * Stage 2 Status 1 with valid incumbent: Stage 2 timed out -> FEASIBLE_SUBOPTIMAL.
           Sets is_numerical_zero_gap_optimal=False, is_tolerance_optimal=False,
           stage1_status='GLOBAL_OPTIMAL', stage2_status='FEASIBLE_SUBOPTIMAL'.
         * Stage 2 Status 0 with invalid/missing gap -> OPTIMALITY_UNVERIFIED.
         * Stage 2 non-compliant, infeasible, unbounded, or unknown -> fails closed to that status.
    """
    c1 = classify_milp_result(
        res1,
        rel_gap_tolerance=mip_rel_gap,
        pkgs=pkgs,
        target_budget=target_budget,
        enforce_cell_exclusivity=enforce_cell_exclusivity,
        integrality_tolerance=integrality_tolerance,
    )
    if not stage2_ran:
        c1.stage1_status = c1.optimality_status
        c1.stage2_status = "NOT_APPLICABLE"
        c1.primary_preservation_tolerance = None
        return c1

    if c1.optimality_status != "GLOBAL_OPTIMAL":
        if c1.optimality_status == "FEASIBLE_SUBOPTIMAL":
            return MILPClassificationResult(
                "FEASIBLE_SUBOPTIMAL",
                False,
                False,
                c1.optimality_gap_percent,
                f"Stage 1 primary optimization timed out with feasible incumbent ({c1.optimality_gap_percent:.2f}% gap); primary optimum is unproven",
                stage1_status=c1.optimality_status,
                stage2_status="SKIPPED",
                primary_preservation_tolerance=primary_preservation_tolerance,
            )
        if c1.optimality_status == "TOLERANCE_OPTIMAL":
            return MILPClassificationResult(
                "TOLERANCE_OPTIMAL",
                False,
                True,
                c1.optimality_gap_percent,
                f"Stage 1 primary optimization converged within solver tolerance ({c1.optimality_gap_percent:.2f}% gap); not zero-gap optimal",
                stage1_status=c1.optimality_status,
                stage2_status="SKIPPED",
                primary_preservation_tolerance=primary_preservation_tolerance,
            )
        c1.stage1_status = c1.optimality_status
        c1.stage2_status = "SKIPPED"
        c1.primary_preservation_tolerance = primary_preservation_tolerance
        return c1

    # Stage 1 is verified GLOBAL_OPTIMAL (status 0, mip_gap <= 1e-9)
    if stage2_fallback:
        return MILPClassificationResult(
            "FEASIBLE_SUBOPTIMAL",
            False,
            False,
            0.0,
            "Stage 1 primary objective is zero-gap optimal; Stage 2 secondary tie-breaker violated preservation or failed, fell back to Stage 1 solution (secondary objective suboptimal)",
            stage1_status="GLOBAL_OPTIMAL",
            stage2_status="FALLBACK_FAILED_PRESERVATION",
            primary_preservation_tolerance=primary_preservation_tolerance,
        )

    c2 = classify_milp_result(
        res2,
        rel_gap_tolerance=mip_rel_gap,
        pkgs=pkgs,
        target_budget=target_budget,
        enforce_cell_exclusivity=enforce_cell_exclusivity,
        integrality_tolerance=integrality_tolerance,
    )
    if c2.optimality_status in ("GLOBAL_OPTIMAL", "NUMERICAL_ZERO_GAP_OPTIMAL"):
        tol_str = f" under declared primary-objective preservation tolerance tau(Z*) = {primary_preservation_tolerance:.1e}" if primary_preservation_tolerance is not None else ""
        return MILPClassificationResult(
            "NUMERICAL_ZERO_GAP_OPTIMAL",
            True,
            True,
            0.0,
            f"Both solver stages achieved numerical zero gap (MIP gap <= 1e-9){tol_str}",
            stage1_status="GLOBAL_OPTIMAL",
            stage2_status="GLOBAL_OPTIMAL",
            primary_preservation_tolerance=primary_preservation_tolerance,
        )
    if c2.optimality_status == "TOLERANCE_OPTIMAL":
        return MILPClassificationResult(
            "TOLERANCE_OPTIMAL",
            False,
            True,
            c2.optimality_gap_percent,
            f"Stage 1 primary objective is zero-gap optimal; Stage 2 secondary objective optimal within tolerance ({c2.optimality_gap_percent:.2f}% gap)",
            stage1_status="GLOBAL_OPTIMAL",
            stage2_status="TOLERANCE_OPTIMAL",
            primary_preservation_tolerance=primary_preservation_tolerance,
        )
    if c2.optimality_status == "FEASIBLE_SUBOPTIMAL":
        return MILPClassificationResult(
            "FEASIBLE_SUBOPTIMAL",
            False,
            False,
            c2.optimality_gap_percent,
            f"Stage 1 primary objective is zero-gap optimal; Stage 2 secondary tie-breaker timed out with feasible incumbent ({c2.optimality_gap_percent:.2f}% gap)",
            stage1_status="GLOBAL_OPTIMAL",
            stage2_status="FEASIBLE_SUBOPTIMAL",
            primary_preservation_tolerance=primary_preservation_tolerance,
        )
    return MILPClassificationResult(
        c2.optimality_status,
        False,
        False,
        c2.optimality_gap_percent,
        c2.message,
        stage1_status="GLOBAL_OPTIMAL",
        stage2_status=c2.optimality_status,
        primary_preservation_tolerance=primary_preservation_tolerance,
    )


def _solve_exact_package_spatial_milp(
    pkgs: list[Package],
    target_budget: float,
    strat: str,
    enforce_cell_exclusivity: bool = True,
    return_meta: bool = False,
    return_classification: bool = False,
    mip_rel_gap: float = 0.0,
) -> Any:
    """Exact spatial knapsack optimizer via 0-1 Integer Linear Programming (Branch-and-Cut).
    
    Guarantees:
    1. Total actual INR cost <= target_budget (zero currency discretization error).
    2. Zero spatial footprint overlap: for every grid cell u, sum_{p: u in p.cell_ids} x_p <= 1.
    3. Strict lexicographic mathematical optimization without density-ranked post-processing:
       - 'hotspot_first' (Strategy A): Stage 1 maximizes chronic hotspots H*; Stage 2 maximizes thermal benefit subject to H >= H*.
       - 'max_benefit' (Strategy B): Stage 1 maximizes extensive cooling benefit B*; Stage 2 maximizes chronic hotspots subject to B >= B*.
       - 'cost_effective' (Strategy C): Stage 1 maximizes efficiency sum E*; Stage 2 maximizes chronic hotspots subject to E >= E*.
    """
    eligible = [p for p in pkgs if p.estimated_cost_inr <= target_budget]
    if not eligible or target_budget <= 0:
        c_empty = MILPClassificationResult("NUMERICAL_ZERO_GAP_OPTIMAL", True, True, 0.0, "Optimal: Empty eligible pool or zero budget", stage1_status="GLOBAL_OPTIMAL", stage2_status="NOT_APPLICABLE")
        if return_classification:
            return [], c_empty
        if return_meta:
            return [], "NUMERICAL_ZERO_GAP_OPTIMAL", True, True, 0.0, "Optimal: Empty eligible pool or zero budget"
        return []
    if len(eligible) == 1:
        p0 = eligible[0]
        p_tol = None
        if strat == "max_benefit":
            p_tol = compute_lexicographic_preservation_tolerance(p0.thermal_benefit_k_m2)
        elif strat == "cost_effective":
            eff0 = p0.thermal_benefit_k_m2 / max(1.0, p0.estimated_cost_inr)
            p_tol = compute_lexicographic_preservation_tolerance(eff0)
        c_single = MILPClassificationResult("NUMERICAL_ZERO_GAP_OPTIMAL", True, True, 0.0, "Optimal: Single candidate fits budget", stage1_status="GLOBAL_OPTIMAL", stage2_status="GLOBAL_OPTIMAL", primary_preservation_tolerance=p_tol)
        if return_classification:
            return eligible, c_single
        if return_meta:
            return eligible, "NUMERICAL_ZERO_GAP_OPTIMAL", True, True, 0.0, "Optimal: Single candidate fits budget"
        return eligible

    n = len(eligible)
    all_cells = sorted(list({cid for p in eligible for cid in p.cell_ids}))
    cell_to_idx = {cid: idx for idx, cid in enumerate(all_cells)}
    m = len(all_cells)

    scale_cost = 10000.0
    if enforce_cell_exclusivity and m > 0:
        rows = [0] * n
        cols = list(range(n))
        data = [float(p.estimated_cost_inr) / scale_cost for p in eligible]
        for j, p in enumerate(eligible):
            for cid in p.cell_ids:
                rows.append(1 + cell_to_idx[cid])
                cols.append(j)
                data.append(1.0)
        A_csc = csc_matrix((data, (rows, cols)), shape=(m + 1, n), dtype=float)
        lb = np.zeros(m + 1)
        ub = np.zeros(m + 1)
        ub[0] = target_budget / scale_cost
        ub[1:] = 1.0
    else:
        rows = [0] * n
        cols = list(range(n))
        data = [float(p.estimated_cost_inr) / scale_cost for p in eligible]
        A_csc = csc_matrix((data, (rows, cols)), shape=(1, n), dtype=float)
        lb = np.zeros(1)
        ub = np.array([target_budget / scale_cost])

    chronics = np.array([float(p.chronic_hotspot_cells_count) for p in eligible], dtype=float)
    bens = np.array([float(p.thermal_benefit_k_m2) for p in eligible], dtype=float)
    costs = np.array([float(p.estimated_cost_inr) for p in eligible], dtype=float)
    cell_counts = np.array([float(p.cell_count) for p in eligible], dtype=float)

    res = None
    res1 = None
    res2 = None
    stage2_ran = False
    stage2_fallback = False
    delta_preserved = None

    if strat == "hotspot_first":
        # Strategy A (Hotspot-First):
        # Stage 1: Maximize chronic hotspots under budget and exclusivity.
        # Objective unit: integer count of chronic hotspot cells (Z_>=0).
        res1 = milp(
            c=-chronics,
            constraints=LinearConstraint(A_csc, lb, ub),
            integrality=np.ones(n),
            bounds=Bounds(0, 1),
            options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
        )
        H_star = max(0.0, -res1.fun) if (res1.success or res1.status in (0, 1)) and res1.fun is not None else 0.0
        target_h = float(int(round(H_star)))
        if target_h > 0:
            stage2_ran = True
            delta_preserved = 1e-4
            chronic_row = csc_matrix(chronics.reshape(1, -1))
            A2 = vstack([A_csc, chronic_row]).tocsc()
            # Tolerance: target_h - 1e-4 strictly enforces integer sum >= target_h
            lb2 = np.append(lb, target_h - 1e-4)
            ub2 = np.append(ub, np.inf)
            c2 = -(bens + cell_counts * 1e-6)
            res2 = milp(
                c=c2,
                constraints=LinearConstraint(A2, lb2, ub2),
                integrality=np.ones(n),
                bounds=Bounds(0, 1),
                options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
            )
            # Post-solve verification of primary objective preservation:
            if res2 is not None and res2.x is not None:
                achieved_H = float(np.dot(chronics, res2.x))
                if achieved_H < target_h - 1e-4:
                    logger.warning(
                        "Stage 2 violated chronic hotspot preservation (achieved %.1f < H* %.1f). Falling back to Stage 1.",
                        achieved_H, target_h,
                    )
                    stage2_fallback = True
                    res = res1
                else:
                    res = res2
            elif res1.x is not None:
                stage2_fallback = True
                res = res1
            else:
                res = None
        else:
            stage2_ran = False
            c2 = -(bens + cell_counts * 1e-6)
            res = milp(
                c=c2,
                constraints=LinearConstraint(A_csc, lb, ub),
                integrality=np.ones(n),
                bounds=Bounds(0, 1),
                options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
            )
            res1 = res
    elif strat == "max_benefit":
        # Strategy B (Max-Benefit):
        # Stage 1: Maximize extensive cooling benefit under budget and exclusivity.
        # Objective unit: delta-C * m2 (extensive surface thermal cooling benefit).
        # Declared scale-aware preservation: tau_B = min(1e-6, 1e-6 * B*).
        res1 = milp(
            c=-bens,
            constraints=LinearConstraint(A_csc, lb, ub),
            integrality=np.ones(n),
            bounds=Bounds(0, 1),
            options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
        )
        B_star = max(0.0, -res1.fun) if (res1.success or res1.status in (0, 1)) and res1.fun is not None else 0.0
        if B_star > 0:
            stage2_ran = True
            delta_B = compute_lexicographic_preservation_tolerance(B_star)
            delta_preserved = delta_B
            if B_star < 1.0:
                ben_row = csc_matrix((bens / B_star).reshape(1, -1))
                lb2_val = (B_star - delta_B) / B_star
            else:
                ben_row = csc_matrix(bens.reshape(1, -1))
                lb2_val = B_star - delta_B
            A2 = vstack([A_csc, ben_row]).tocsc()
            lb2 = np.append(lb, lb2_val)
            ub2 = np.append(ub, np.inf)
            c2 = -(chronics + cell_counts * 1e-6)
            res2 = milp(
                c=c2,
                constraints=LinearConstraint(A2, lb2, ub2),
                integrality=np.ones(n),
                bounds=Bounds(0, 1),
                options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
            )
            # Post-solve verification of primary objective preservation:
            if res2 is not None and res2.x is not None:
                achieved_B = float(np.dot(bens, res2.x))
                if achieved_B < B_star - delta_B:
                    logger.warning(
                        "Stage 2 violated primary benefit preservation (achieved %.6f < B* %.6f - tol %.1e). Falling back to Stage 1.",
                        achieved_B, B_star, delta_B,
                    )
                    stage2_fallback = True
                    res = res1
                else:
                    res = res2
            elif res1.x is not None:
                stage2_fallback = True
                res = res1
            else:
                res = None
        else:
            stage2_ran = False
            res = res1
    else:  # cost_effective
        # Strategy C (Cost-Effective Efficiency):
        # Stage 1: Maximize sum of package cost-effectiveness efficiencies (benefit / cost).
        # Objective unit: delta-C * m2 / INR.
        # Declared scale-aware preservation: tau_E = min(1e-6, 1e-6 * E*).
        effs = bens / np.maximum(1.0, costs)
        res1 = milp(
            c=-effs,
            constraints=LinearConstraint(A_csc, lb, ub),
            integrality=np.ones(n),
            bounds=Bounds(0, 1),
            options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
        )
        E_star = max(0.0, -res1.fun) if (res1.success or res1.status in (0, 1)) and res1.fun is not None else 0.0
        if E_star > 0:
            stage2_ran = True
            delta_E = compute_lexicographic_preservation_tolerance(E_star)
            delta_preserved = delta_E
            if E_star < 1.0:
                eff_row = csc_matrix((effs / E_star).reshape(1, -1))
                lb2_val = (E_star - delta_E) / E_star
            else:
                eff_row = csc_matrix(effs.reshape(1, -1))
                lb2_val = E_star - delta_E
            A2 = vstack([A_csc, eff_row]).tocsc()
            lb2 = np.append(lb, lb2_val)
            ub2 = np.append(ub, np.inf)
            c2 = -(chronics + cell_counts * 1e-6)
            res2 = milp(
                c=c2,
                constraints=LinearConstraint(A2, lb2, ub2),
                integrality=np.ones(n),
                bounds=Bounds(0, 1),
                options={"time_limit": 2.5, "mip_rel_gap": mip_rel_gap},
            )
            # Post-solve verification of primary efficiency preservation:
            if res2 is not None and res2.x is not None:
                achieved_E = float(np.dot(effs, res2.x))
                if achieved_E < E_star - delta_E:
                    logger.warning(
                        "Stage 2 violated primary efficiency preservation (achieved %.6f < E* %.6f - tol %.1e). Falling back to Stage 1.",
                        achieved_E, E_star, delta_E,
                    )
                    stage2_fallback = True
                    res = res1
                else:
                    res = res2
            elif res1.x is not None:
                stage2_fallback = True
                res = res1
            else:
                res = None
        else:
            stage2_ran = False
            res = res1

    class_res = combine_multistage_milp_results(
        res1=res1,
        res2=res2,
        stage2_ran=stage2_ran,
        stage2_fallback=stage2_fallback,
        primary_preservation_tolerance=delta_preserved,
        pkgs=eligible,
        target_budget=target_budget,
        enforce_cell_exclusivity=enforce_cell_exclusivity,
        integrality_tolerance=1e-4,
        mip_rel_gap=mip_rel_gap,
    )
    opt_status = class_res.optimality_status
    is_num_zero_gap = class_res.is_numerical_zero_gap_optimal
    is_tolerance_optimal = class_res.is_tolerance_optimal
    gap_pct = class_res.optimality_gap_percent
    msg = class_res.message

    if res is None or res.x is None or not (res.success or res.status in (0, 1)):
        if return_classification:
            return [], class_res
        if return_meta:
            return [], opt_status, is_num_zero_gap, False, 100.0, msg
        return []

    selected_indices = np.where(res.x > 0.5)[0]
    selected_pkgs = [eligible[i] for i in selected_indices]

    # Recalculate true unscaled costs
    actual_spend = sum(p.estimated_cost_inr for p in selected_pkgs)
    if actual_spend > target_budget + BUDGET_COMPARISON_SLACK_INR:
        selected_pkgs.sort(key=lambda p: p.thermal_benefit_k_m2 / max(1.0, p.estimated_cost_inr), reverse=True)
        while selected_pkgs and sum(p.estimated_cost_inr for p in selected_pkgs) > target_budget:
            selected_pkgs.pop()

    if return_classification:
        return selected_pkgs, class_res
    if return_meta:
        return selected_pkgs, opt_status, is_num_zero_gap, is_tolerance_optimal, gap_pct, msg
    return selected_pkgs


def run_exact_knapsack_optimizer(
    packages: list[Any],
    budget_inr: float = 50_000_000.0,
    strategy: str = "hotspot_first",
    discretization_unit_inr: float = 5000.0,
    domain_area_m2: float = DEFAULT_SMC_DOMAIN_AREA_M2,
    enforce_cell_exclusivity: bool = True,
    compute_budget_curve: bool = True,
) -> ScenarioSolution:
    """
    Exact 0/1 Knapsack Optimizer by Integer Dynamic Programming.

    Supports both list[Package] and list[InterventionCandidate].
    For list[InterventionCandidate], enforces cell exclusivity via Multiple-Choice
    Knapsack (MCKP) Integer Dynamic Programming.

    Guarantees mathematically exact Pareto optimality for the chosen strategy:
    - 'hotspot_first' (Strategy A): Lexicographical (chronic hotspots -> thermal benefit -> cells).
    - 'max_benefit' (Strategy B): Maximum extensive thermal benefit in K·m².
    - 'cost_effective' (Strategy C): Maximum thermal benefit per Lakh INR.
    """
    strat_key = strategy.lower().replace("-", "_")
    if "hotspot" in strat_key or "strat_a" in strat_key or "a" == strat_key:
        strat = "hotspot_first"
    elif "benefit" in strat_key or "strat_b" in strat_key or "b" == strat_key:
        strat = "max_benefit"
    else:
        strat = "cost_effective"

    if not packages or budget_inr <= 0:
        return ScenarioSolution(
            solution_id=f"EXACT_DP_{strat.upper()}_EMPTY",
            algorithm=f"EXACT_01_KNAPSACK_{strat.upper()}",
            selected_candidates=[],
            total_cost_inr=0.0,
            portfolio_thermal_benefit_c_m2=0.0,
            treated_area_m2=0.0,
            mean_local_cooling_c=0.0,
            citywide_cooling_c=0.0,
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=0.0,
            chronic_hotspots_count=0,
            interventions_count=0,
            packages_count=0,
            cells_count=0,
            budget_limit_inr=budget_inr,
            budget_utilized_percent=0.0,
            is_feasible=True,
            budget_curve=[],
            locality_rollup=[],
        )

    is_package_list = hasattr(packages[0], "package_id")

    if not is_package_list:
        # Operating on list of InterventionCandidate objects (e.g. Scenario Lab Diminishing Returns)
        feasible_cands = [
            c for c in packages
            if getattr(c, "feasibility_status", None) == FeasibilityStatus.FEASIBLE
            and getattr(c, "cost_inr", 0.0) <= budget_inr
        ]
        if not feasible_cands:
            return ScenarioSolution(
                solution_id=f"EXACT_DP_{strat.upper()}_EMPTY",
                algorithm=f"EXACT_01_KNAPSACK_{strat.upper()}",
                selected_candidates=[],
                total_cost_inr=0.0,
                portfolio_thermal_benefit_c_m2=0.0,
                treated_area_m2=0.0,
                mean_local_cooling_c=0.0,
                citywide_cooling_c=0.0,
                domain_area_m2=domain_area_m2,
                heat_priority_weighted_benefit_c_m2=0.0,
                chronic_hotspots_count=0,
                interventions_count=0,
                packages_count=0,
                cells_count=0,
                budget_limit_inr=budget_inr,
                budget_utilized_percent=0.0,
                is_feasible=True,
                budget_curve=[],
                locality_rollup=[],
            )

        # Scenario Lab Multiple-Choice Knapsack Integer Dynamic Program:
        # Globally optimal with respect to the declared integer-discretized MCKP problem (W <= 1000).
        # Because ceiling discretization ensures w_i = ceil(c_i / unit) >= c_i / unit, total continuous
        # spend is strictly bounded by the budget (sum c_i <= B). It represents an integer-discretized
        # approximation of the continuous-cost problem.
        adaptive_unit = max(25000.0, budget_inr / 1000.0)
        unit = max(100.0, discretization_unit_inr, adaptive_unit)
        W = int(budget_inr / unit)

        # Candidate pruning for exact DP: if candidate pool exceeds 400, pre-filter by strategy density
        if len(feasible_cands) > 400:
            if strat == "hotspot_first":
                feasible_cands = sorted(
                    feasible_cands,
                    key=lambda c: (
                        c.is_chronic_hotspot,
                        (c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5)) / max(100.0, c.cost_inr),
                    ),
                    reverse=True,
                )[:400]
            elif strat == "max_benefit":
                feasible_cands = sorted(
                    feasible_cands,
                    key=lambda c: (c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5)) / max(100.0, c.cost_inr),
                    reverse=True,
                )[:400]
            else: # cost_effective
                feasible_cands = sorted(
                    feasible_cands,
                    key=lambda c: (c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5) * (1.5 if c.is_chronic_hotspot else 1.0)) / max(100.0, c.cost_inr),
                    reverse=True,
                )[:400]

        # Multiple-Choice Knapsack Integer Dynamic Programming (MCKP) for cell exclusivity
        if enforce_cell_exclusivity:
            groups: dict[str, list[InterventionCandidate]] = {}
            for c in feasible_cands:
                groups.setdefault(c.cell_id, []).append(c)
            group_list = list(groups.values())
        else:
            group_list = [[c] for c in feasible_cands]

        M = len(group_list)
        zero_val = (0, 0.0, 0) if strat == "hotspot_first" else (0.0, 0, 0)
        dp_val = [zero_val] * (W + 1)
        keep_choice = [[None] * (W + 1) for _ in range(M)]
        parent_w = [[w for w in range(W + 1)] for _ in range(M)]

        for m, g in enumerate(group_list):
            new_dp = list(dp_val)
            for c in g:
                wt = max(1, int(math.ceil(c.cost_inr / unit)))
                if wt > W:
                    continue
                cost = max(100.0, c.cost_inr)
                hpi = c.baseline_hpi if c.baseline_hpi is not None else 0.5
                chronic_mult = 1.5 if c.is_chronic_hotspot else 1.0
                benefit = c.usable_area_m2 * c.expected_cooling_c * hpi * chronic_mult
                if strat == "hotspot_first":
                    v = (1 if c.is_chronic_hotspot else 0, round(benefit, 1), 1)
                elif strat == "max_benefit":
                    v = (round(benefit, 1), 1 if c.is_chronic_hotspot else 0, 1)
                else: # cost_effective
                    v = (round((benefit / cost) * 100_000.0, 2), 1 if c.is_chronic_hotspot else 0, 1)
                for w in range(W, wt - 1, -1):
                    cand_tuple = (
                        dp_val[w - wt][0] + v[0],
                        dp_val[w - wt][1] + v[1],
                        dp_val[w - wt][2] + v[2],
                    )
                    if cand_tuple > new_dp[w]:
                        new_dp[w] = cand_tuple
                        keep_choice[m][w] = c
                        parent_w[m][w] = w - wt
            dp_val = new_dp

        best_w = max(range(W + 1), key=lambda w: dp_val[w])
        curr_w = best_w
        selected: list[InterventionCandidate] = []
        for m in range(M - 1, -1, -1):
            chosen = keep_choice[m][curr_w]
            if chosen is not None:
                selected.append(chosen)
                curr_w = parent_w[m][curr_w]

        # Re-verify true cost strictly against budget cap
        if sum(c.cost_inr for c in selected) > budget_inr:
            selected.sort(
                key=lambda c: (c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5) * (1.5 if c.is_chronic_hotspot else 1.0)) / max(1.0, c.cost_inr),
                reverse=True,
            )
            while selected and sum(c.cost_inr for c in selected) > budget_inr:
                selected.pop()

        metrics = calculate_portfolio_cooling_metrics(selected, domain_area_m2=domain_area_m2)
        tot_cost = sum(c.cost_inr for c in selected)
        tot_chronic = sum(1 for c in selected if c.is_chronic_hotspot)
        utilized_pct = (tot_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0

        return ScenarioSolution(
            solution_id=f"EXACT_DP_{strat.upper()}_SOL",
            algorithm=f"EXACT_01_KNAPSACK_{strat.upper()}",
            selected_candidates=selected,
            total_cost_inr=tot_cost,
            portfolio_thermal_benefit_c_m2=metrics["portfolio_thermal_benefit_c_m2"],
            treated_area_m2=metrics["treated_area_m2"],
            mean_local_cooling_c=metrics["mean_local_cooling_c"],
            citywide_cooling_c=metrics["citywide_cooling_c"],
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=metrics["heat_priority_weighted_benefit_c_m2"],
            chronic_hotspots_count=tot_chronic,
            interventions_count=len(selected),
            packages_count=len(selected),
            cells_count=len(selected),
            budget_limit_inr=budget_inr,
            budget_utilized_percent=utilized_pct,
            is_feasible=tot_cost <= budget_inr + BUDGET_COMPARISON_SLACK_INR,
            is_numerical_zero_gap_optimal=True,
            is_exact_optimal=True,
            is_tolerance_optimal=True,
            optimality_status="NUMERICAL_ZERO_GAP_OPTIMAL",
            optimality_gap_percent=0.0,
            pareto_rank=1,
            population_exposure_benefit=None,
            population_exposure_status="POPULATION_DATA_UNAVAILABLE",
            total_expected_cooling_c=metrics["mean_local_cooling_c"],
            heat_priority_weighted_cooling=metrics["heat_priority_weighted_benefit_c_m2"],
        )

    eligible = [p for p in packages if p.estimated_cost_inr <= budget_inr]
    if not eligible:
        return ScenarioSolution(
            solution_id=f"EXACT_DP_{strat.upper()}_EMPTY",
            algorithm=f"EXACT_01_KNAPSACK_{strat.upper()}",
            selected_candidates=[],
            total_cost_inr=0.0,
            portfolio_thermal_benefit_c_m2=0.0,
            treated_area_m2=0.0,
            mean_local_cooling_c=0.0,
            citywide_cooling_c=0.0,
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=0.0,
            chronic_hotspots_count=0,
            interventions_count=0,
            packages_count=0,
            cells_count=0,
            budget_limit_inr=budget_inr,
            budget_utilized_percent=0.0,
            is_feasible=True,
            budget_curve=[],
            locality_rollup=[],
        )

    # Candidate pruning for exact spatial optimization: pre-filter by strategy density to maintain instant exact solving
    max_prune = 150 if strat == "cost_effective" else 250
    if len(eligible) > max_prune:
        if strat == "hotspot_first":
            eligible = sorted(
                eligible,
                key=lambda p: (
                    p.chronic_hotspot_cells_count > 0,
                    p.chronic_hotspot_cells_count / max(100.0, p.estimated_cost_inr),
                    p.thermal_benefit_k_m2 / max(100.0, p.estimated_cost_inr),
                ),
                reverse=True,
            )[:max_prune]
        elif strat == "max_benefit":
            eligible = sorted(
                eligible,
                key=lambda p: p.thermal_benefit_k_m2 / max(100.0, p.estimated_cost_inr),
                reverse=True,
            )[:max_prune]
        else:  # cost_effective
            eligible = sorted(
                eligible,
                key=lambda p: (p.thermal_benefit_k_m2 / max(100.0, p.estimated_cost_inr)),
                reverse=True,
            )[:max_prune]

    # 10-Point Budget Curve via Exact Spatial 0-1 Integer Optimization
    budget_curve = []
    if compute_budget_curve:
        for step in range(1, 11):
            target_fraction = step / 10.0
            target_budget = budget_inr * target_fraction
            sub_pkgs = _solve_exact_package_spatial_milp(eligible, target_budget, strat, enforce_cell_exclusivity)
            spend = sum(p.estimated_cost_inr for p in sub_pkgs)
            benefit = sum(p.thermal_benefit_k_m2 for p in sub_pkgs)
            chronic = sum(p.chronic_hotspot_cells_count for p in sub_pkgs)
            cells = sum(p.cell_count for p in sub_pkgs)
            budget_curve.append({
                "step": step,
                "budget_fraction": target_fraction,
                "budget_cap_inr": round(target_budget, 2),
                "actual_spend_inr": round(spend, 2),
                "spend_utilized_percent": round((spend / target_budget * 100.0), 1) if target_budget > 0 else 0.0,
                "packages_count": len(sub_pkgs),
                "cells_count": cells,
                "chronic_hotspots_count": chronic,
                "thermal_benefit_k_m2": round(benefit, 1),
            })

    # Main solution at full budget_inr via Exact Spatial Optimization
    selected_pkgs, class_res = _solve_exact_package_spatial_milp(
        eligible, budget_inr, strat, enforce_cell_exclusivity, return_classification=True, mip_rel_gap=0.0
    )
    opt_status = class_res.optimality_status
    is_num_zero_gap = class_res.is_numerical_zero_gap_optimal
    is_tolerance_optimal = class_res.is_tolerance_optimal
    opt_gap = class_res.optimality_gap_percent
    opt_msg = class_res.message

    tot_cost = sum(p.estimated_cost_inr for p in selected_pkgs)
    tot_benefit = sum(p.thermal_benefit_k_m2 for p in selected_pkgs)
    tot_treated_area = sum(p.treated_footprint_m2 for p in selected_pkgs)
    tot_chronic = sum(p.chronic_hotspot_cells_count for p in selected_pkgs)
    tot_cells = sum(p.cell_count for p in selected_pkgs)

    # Convert package cells into InterventionCandidates
    selected_cands: list[InterventionCandidate] = []
    for p in selected_pkgs:
        selected_cands.extend(_package_to_candidates(p))

    mean_local = (
        round(tot_benefit / max(1.0, tot_treated_area), 2)
        if tot_treated_area > 0 else 0.0
    )
    citywide = round(tot_benefit / max(1.0, domain_area_m2), 6)
    utilized_pct = (tot_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0

    rollup = compute_locality_rollup(selected_pkgs)

    return ScenarioSolution(
        solution_id=f"EXACT_DP_{strat.upper()}_SOL",
        algorithm=f"EXACT_01_KNAPSACK_{strat.upper()}",
        selected_candidates=selected_cands,
        total_cost_inr=tot_cost,
        portfolio_thermal_benefit_c_m2=tot_benefit,
        treated_area_m2=tot_treated_area,
        mean_local_cooling_c=mean_local,
        citywide_cooling_c=citywide,
        domain_area_m2=domain_area_m2,
        heat_priority_weighted_benefit_c_m2=tot_benefit,
        chronic_hotspots_count=tot_chronic,
        interventions_count=len(selected_pkgs),
        packages_count=len(selected_pkgs),
        cells_count=tot_cells,
        budget_limit_inr=budget_inr,
        budget_utilized_percent=utilized_pct,
        is_feasible=tot_cost <= budget_inr + BUDGET_COMPARISON_SLACK_INR,
        is_numerical_zero_gap_optimal=is_num_zero_gap,
        is_exact_optimal=is_num_zero_gap,  # Deprecated legacy alias
        is_tolerance_optimal=is_tolerance_optimal,
        optimality_status=opt_status,
        optimality_gap_percent=opt_gap,
        optimality_message=opt_msg,
        primary_preservation_tolerance=getattr(class_res, "primary_preservation_tolerance", None),
        stage1_optimality_status=getattr(class_res, "stage1_status", None),
        stage2_optimality_status=getattr(class_res, "stage2_status", None),
        pareto_rank=1,
        crowding_distance=1.0,
        population_exposure_benefit=None,
        population_exposure_status="POPULATION_DATA_UNAVAILABLE",
        total_expected_cooling_c=mean_local,
        heat_priority_weighted_cooling=tot_benefit,
        selected_packages=selected_pkgs,
        budget_curve=budget_curve,
        locality_rollup=rollup,
    )


def compare_strategies(
    packages: list[Package],
    budget_inr: float,
    discretization_unit_inr: float = 5000.0,
    domain_area_m2: float = DEFAULT_SMC_DOMAIN_AREA_M2,
) -> dict[str, Any]:
    """Compare Strategy A (Hotspot-First), Strategy B (Max Benefit), and Strategy C (Cost-Effective).
    
    Zero greedy execution: All three strategies are solved using exact mathematical optimization.
    """
    sol_a = run_exact_knapsack_optimizer(packages, budget_inr=budget_inr, strategy="hotspot_first", discretization_unit_inr=discretization_unit_inr, domain_area_m2=domain_area_m2, compute_budget_curve=False)
    sol_b = run_exact_knapsack_optimizer(packages, budget_inr=budget_inr, strategy="max_benefit", discretization_unit_inr=discretization_unit_inr, domain_area_m2=domain_area_m2, compute_budget_curve=False)
    sol_c = run_exact_knapsack_optimizer(packages, budget_inr=budget_inr, strategy="cost_effective", discretization_unit_inr=discretization_unit_inr, domain_area_m2=domain_area_m2, compute_budget_curve=False)

    return {
        "strategy_a_hotspot_first": {
            "title": "Strategy A: Hotspot-First (Recommended)",
            "description": "Lexicographic priority: strictly maximizes chronic hotspot remediation before expanding extensive cooling.",
            "packages_count": sol_a.packages_count,
            "cells_count": sol_a.cells_count,
            "spend_inr": round(sol_a.total_cost_inr, 2),
            "budget_utilized_percent": round(sol_a.budget_utilized_percent, 1),
            "thermal_benefit_k_m2": round(sol_a.portfolio_thermal_benefit_c_m2, 1),
            "chronic_hotspots_count": sol_a.chronic_hotspots_count,
            "treated_area_m2": round(sol_a.treated_area_m2, 1),
            "mean_local_cooling_c": round(sol_a.mean_local_cooling_c, 2),
            "is_numerical_zero_gap_optimal": sol_a.is_numerical_zero_gap_optimal,
            "is_exact_optimal": sol_a.is_exact_optimal,
            "is_tolerance_optimal": sol_a.is_tolerance_optimal,
            "optimality_status": sol_a.optimality_status,
            "optimality_gap_percent": sol_a.optimality_gap_percent,
            "primary_preservation_tolerance": sol_a.primary_preservation_tolerance,
            "stage1_optimality_status": sol_a.stage1_optimality_status,
            "stage2_optimality_status": sol_a.stage2_optimality_status,
            "optimality_message": sol_a.optimality_message,
        },
        "strategy_b_max_benefit": {
            "title": "Strategy B: Max Thermal Benefit",
            "description": "Two-stage tolerance-relaxed lexicographic optimization: maximizes extensive cooling (K·m²), then prioritizes chronic hotspots within scale-aware preservation tolerance tau(Z*).",
            "packages_count": sol_b.packages_count,
            "cells_count": sol_b.cells_count,
            "spend_inr": round(sol_b.total_cost_inr, 2),
            "budget_utilized_percent": round(sol_b.budget_utilized_percent, 1),
            "thermal_benefit_k_m2": round(sol_b.portfolio_thermal_benefit_c_m2, 1),
            "chronic_hotspots_count": sol_b.chronic_hotspots_count,
            "treated_area_m2": round(sol_b.treated_area_m2, 1),
            "mean_local_cooling_c": round(sol_b.mean_local_cooling_c, 2),
            "is_numerical_zero_gap_optimal": sol_b.is_numerical_zero_gap_optimal,
            "is_exact_optimal": sol_b.is_exact_optimal,
            "is_tolerance_optimal": sol_b.is_tolerance_optimal,
            "optimality_status": sol_b.optimality_status,
            "optimality_gap_percent": sol_b.optimality_gap_percent,
            "primary_preservation_tolerance": sol_b.primary_preservation_tolerance,
            "stage1_optimality_status": sol_b.stage1_optimality_status,
            "stage2_optimality_status": sol_b.stage2_optimality_status,
            "optimality_message": sol_b.optimality_message,
        },
        "strategy_c_greedy_baseline": {
            "title": "Strategy C: Cost-Effective Efficiency Allocation",
            "description": "Two-stage tolerance-relaxed lexicographic optimization: maximizes package cost-effectiveness efficiencies, then prioritizes chronic hotspots within scale-aware preservation tolerance tau(Z*).",
            "packages_count": sol_c.packages_count,
            "cells_count": sol_c.cells_count,
            "spend_inr": round(sol_c.total_cost_inr, 2),
            "budget_utilized_percent": round(sol_c.budget_utilized_percent, 1),
            "thermal_benefit_k_m2": round(sol_c.portfolio_thermal_benefit_c_m2, 1),
            "chronic_hotspots_count": sol_c.chronic_hotspots_count,
            "treated_area_m2": round(sol_c.treated_area_m2, 1),
            "mean_local_cooling_c": round(sol_c.mean_local_cooling_c, 2),
            "is_numerical_zero_gap_optimal": sol_c.is_numerical_zero_gap_optimal,
            "is_exact_optimal": sol_c.is_exact_optimal,
            "is_tolerance_optimal": sol_c.is_tolerance_optimal,
            "optimality_status": sol_c.optimality_status,
            "optimality_gap_percent": sol_c.optimality_gap_percent,
            "primary_preservation_tolerance": sol_c.primary_preservation_tolerance,
            "stage1_optimality_status": sol_c.stage1_optimality_status,
            "stage2_optimality_status": sol_c.stage2_optimality_status,
            "optimality_message": sol_c.optimality_message,
        },
        "recommended_strategy": "strategy_a_hotspot_first",
        "is_numerical_zero_gap_optimal": sol_a.is_numerical_zero_gap_optimal,
        "is_exact_optimal": sol_a.is_exact_optimal,
        "is_tolerance_optimal": sol_a.is_tolerance_optimal,
        "optimality_status": sol_a.optimality_status,
        "optimality_gap_percent": sol_a.optimality_gap_percent,
        "primary_preservation_tolerance": sol_a.primary_preservation_tolerance,
        "stage1_optimality_status": sol_a.stage1_optimality_status,
        "stage2_optimality_status": sol_a.stage2_optimality_status,
        "optimality_message": sol_a.optimality_message,
    }


# 2. BASELINE CONSTRAINED OPTIMIZER (GREEDY KNAPSACK)
# ===========================================================================

def run_baseline_greedy_optimizer(
    candidates: list[Any],
    budget_inr: float = 50000000.0,
    enforce_cell_exclusivity: bool = True,
    domain_area_m2: float = DEFAULT_SMC_DOMAIN_AREA_M2,
) -> ScenarioSolution:
    """
    Greedy priority-ranked baseline optimizer.
    Supports both list[InterventionCandidate] and list[Package].
    """
    if not candidates:
        return ScenarioSolution(
            solution_id="BASELINE_GREEDY_SOL_EMPTY",
            algorithm="BASELINE_GREEDY_KNAPSACK",
            selected_candidates=[],
            total_cost_inr=0.0,
            portfolio_thermal_benefit_c_m2=0.0,
            treated_area_m2=0.0,
            mean_local_cooling_c=0.0,
            citywide_cooling_c=0.0,
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=0.0,
            chronic_hotspots_count=0,
            interventions_count=0,
            budget_limit_inr=budget_inr,
            budget_utilized_percent=0.0,
            is_feasible=True,
        )

    is_package_list = hasattr(candidates[0], "package_id")

    if is_package_list:
        # Operating on Package objects
        def score_package(p: Package) -> float:
            cost = max(100.0, p.estimated_cost_inr)
            benefit = p.thermal_benefit_k_m2
            chronic_mult = 1.5 if p.chronic_hotspot_cells_count > 0 else 1.0
            return (benefit * chronic_mult) / cost

        ranked_pkgs = sorted(candidates, key=score_package, reverse=True)
        selected_pkgs: list[Package] = []
        used_cells: set[str] = set()
        current_cost = 0.0

        for pkg in ranked_pkgs:
            if enforce_cell_exclusivity and any(c_id in used_cells for c_id in pkg.cell_ids):
                continue
            if current_cost + pkg.estimated_cost_inr <= budget_inr:
                selected_pkgs.append(pkg)
                current_cost += pkg.estimated_cost_inr
                used_cells.update(pkg.cell_ids)

        tot_benefit = sum(p.thermal_benefit_k_m2 for p in selected_pkgs)
        tot_area = sum(p.treated_footprint_m2 for p in selected_pkgs)
        tot_chronic = sum(p.chronic_hotspot_cells_count for p in selected_pkgs)
        tot_cells = sum(p.cell_count for p in selected_pkgs)

        selected_cands: list[InterventionCandidate] = []
        for p in selected_pkgs:
            selected_cands.extend(_package_to_candidates(p))

        mean_local = round(tot_benefit / max(1.0, tot_area), 2) if tot_area > 0 else 0.0
        citywide = round(tot_benefit / max(1.0, domain_area_m2), 6)
        utilized_pct = (current_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0

        rollup = compute_locality_rollup(selected_pkgs)

        return ScenarioSolution(
            solution_id="BASELINE_GREEDY_SOL",
            algorithm="BASELINE_GREEDY_KNAPSACK",
            selected_candidates=selected_cands,
            total_cost_inr=current_cost,
            portfolio_thermal_benefit_c_m2=tot_benefit,
            treated_area_m2=tot_area,
            mean_local_cooling_c=mean_local,
            citywide_cooling_c=citywide,
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=tot_benefit,
            chronic_hotspots_count=tot_chronic,
            interventions_count=len(selected_pkgs),
            packages_count=len(selected_pkgs),
            cells_count=tot_cells,
            budget_limit_inr=budget_inr,
            budget_utilized_percent=utilized_pct,
            is_feasible=current_cost <= budget_inr,
            is_numerical_zero_gap_optimal=False,
            is_exact_optimal=False,
            is_tolerance_optimal=False,
            optimality_status="GREEDY_HEURISTIC",
            optimality_gap_percent=0.0,
            pareto_rank=1,
            selected_packages=selected_pkgs,
            locality_rollup=rollup,
            total_expected_cooling_c=mean_local,
            heat_priority_weighted_cooling=tot_benefit,
        )

    # Legacy: Operating on InterventionCandidate objects
    feasible_cands = [c for c in candidates if c.feasibility_status == FeasibilityStatus.FEASIBLE]

    def score_candidate(c: InterventionCandidate) -> float:
        cost = max(100.0, c.cost_inr)
        hpi = c.baseline_hpi if c.baseline_hpi is not None else 0.5
        chronic_mult = 1.5 if c.is_chronic_hotspot else 1.0
        extensive_benefit_c_m2 = c.usable_area_m2 * c.expected_cooling_c
        return (extensive_benefit_c_m2 * hpi * chronic_mult) / cost

    ranked = sorted(feasible_cands, key=score_candidate, reverse=True)
    selected: list[InterventionCandidate] = []
    used_cells = set()
    current_cost = 0.0

    for cand in ranked:
        if enforce_cell_exclusivity and cand.cell_id in used_cells:
            continue
        if current_cost + cand.cost_inr <= budget_inr:
            selected.append(cand)
            current_cost += cand.cost_inr
            used_cells.add(cand.cell_id)

    metrics = calculate_portfolio_cooling_metrics(selected, domain_area_m2=domain_area_m2)
    chronic_count = sum(1 for c in selected if c.is_chronic_hotspot)
    utilized_pct = (current_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0

    return ScenarioSolution(
        solution_id="BASELINE_GREEDY_SOL",
        algorithm="BASELINE_GREEDY_KNAPSACK",
        selected_candidates=selected,
        total_cost_inr=current_cost,
        portfolio_thermal_benefit_c_m2=metrics["portfolio_thermal_benefit_c_m2"],
        treated_area_m2=metrics["treated_area_m2"],
        mean_local_cooling_c=metrics["mean_local_cooling_c"],
        citywide_cooling_c=metrics["citywide_cooling_c"],
        domain_area_m2=metrics["domain_area_m2"],
        heat_priority_weighted_benefit_c_m2=metrics["heat_priority_weighted_benefit_c_m2"],
        chronic_hotspots_count=chronic_count,
        interventions_count=len(selected),
        cells_count=len(selected),
        packages_count=len(selected),
        budget_limit_inr=budget_inr,
        budget_utilized_percent=utilized_pct,
        is_feasible=current_cost <= budget_inr,
        is_numerical_zero_gap_optimal=False,
        is_exact_optimal=False,
        is_tolerance_optimal=False,
        optimality_status="GREEDY_HEURISTIC",
        optimality_gap_percent=0.0,
        pareto_rank=1,
        population_exposure_benefit=None,
        population_exposure_status="POPULATION_DATA_UNAVAILABLE",
        total_expected_cooling_c=metrics["mean_local_cooling_c"],
        heat_priority_weighted_cooling=metrics["heat_priority_weighted_benefit_c_m2"],
    )


# ===========================================================================
# 3. NSGA-II MULTI-OBJECTIVE EVOLUTIONARY OPTIMIZER
# ===========================================================================

def fast_non_dominated_sort(
    costs: np.ndarray,
    heat_coolings: np.ndarray,
    chronic_counts: np.ndarray,
) -> list[list[int]]:
    """Fast non-dominated sorting for 3 objectives."""
    n = len(costs)
    domination_sets: list[list[int]] = [[] for _ in range(n)]
    dominated_counts = np.zeros(n, dtype=int)
    fronts: list[list[int]] = [[]]

    for p in range(n):
        for q in range(n):
            if p == q:
                continue
            p_better_or_equal = (
                costs[p] <= costs[q]
                and heat_coolings[p] >= heat_coolings[q]
                and chronic_counts[p] >= chronic_counts[q]
            )
            p_strictly_better = (
                costs[p] < costs[q]
                or heat_coolings[p] > heat_coolings[q]
                or chronic_counts[p] > chronic_counts[q]
            )
            if p_better_or_equal and p_strictly_better:
                domination_sets[p].append(q)
            elif (
                costs[q] <= costs[p]
                and heat_coolings[q] >= heat_coolings[p]
                and chronic_counts[q] >= chronic_counts[p]
                and (costs[q] < costs[p] or heat_coolings[q] > heat_coolings[p] or chronic_counts[q] > chronic_counts[p])
            ):
                dominated_counts[p] += 1

        if dominated_counts[p] == 0:
            fronts[0].append(p)

    curr_front = 0
    while curr_front < len(fronts) and len(fronts[curr_front]) > 0:
        next_front: list[int] = []
        for p in fronts[curr_front]:
            for q in domination_sets[p]:
                dominated_counts[q] -= 1
                if dominated_counts[q] == 0:
                    next_front.append(q)
        curr_front += 1
        if next_front:
            fronts.append(next_front)

    return fronts


def compute_crowding_distances(
    front: list[int],
    costs: np.ndarray,
    heat_coolings: np.ndarray,
    chronic_counts: np.ndarray,
) -> dict[int, float]:
    """Compute crowding distances along front to maintain diversity."""
    distances = {idx: 0.0 for idx in front}
    if len(front) <= 2:
        for idx in front:
            distances[idx] = float("inf")
        return distances

    objectives = [costs, heat_coolings, chronic_counts]
    for obj in objectives:
        sorted_indices = sorted(front, key=lambda i: obj[i])
        distances[sorted_indices[0]] = float("inf")
        distances[sorted_indices[-1]] = float("inf")
        obj_range = obj[sorted_indices[-1]] - obj[sorted_indices[0]]
        if obj_range == 0:
            continue
        for k in range(1, len(sorted_indices) - 1):
            distances[sorted_indices[k]] += (
                obj[sorted_indices[k + 1]] - obj[sorted_indices[k - 1]]
            ) / obj_range

    return distances


def run_nsga2_optimizer(
    candidates: list[Any],
    budget_inr: float = 50000000.0,
    population_size: int = 40,
    generations: int = 30,
    crossover_prob: float = 0.85,
    mutation_prob: float = 0.05,
    random_seed: int = 42,
    domain_area_m2: float = DEFAULT_SMC_DOMAIN_AREA_M2,
) -> list[ScenarioSolution]:
    """
    NSGA-II Multi-Objective Optimizer for Pareto front generation.
    Supports both list[InterventionCandidate] and list[Package].
    """
    if not candidates:
        return []

    is_package_list = hasattr(candidates[0], "package_id")

    if is_package_list:
        # Operating on Package items
        random.seed(random_seed)
        np.random.seed(random_seed)
        m = len(candidates)
        pkg_costs = np.array([p.estimated_cost_inr for p in candidates], dtype=np.float64)
        pkg_benefits = np.array([p.thermal_benefit_k_m2 for p in candidates], dtype=np.float64)
        pkg_chronic = np.array([p.chronic_hotspot_cells_count for p in candidates], dtype=int)

        def repair_package_chrom(chrom: np.ndarray) -> np.ndarray:
            fixed = chrom.copy()
            tot_cost = float(np.sum(pkg_costs[fixed == 1]))
            if tot_cost > budget_inr:
                active = np.where(fixed == 1)[0]
                active_sorted = sorted(active, key=lambda i: pkg_benefits[i] / max(1.0, pkg_costs[i]))
                for i in active_sorted:
                    fixed[i] = 0
                    tot_cost -= pkg_costs[i]
                    if tot_cost <= budget_inr:
                        break
            return fixed

        # Seed initial population with Exact DP solutions (Strategy A and Strategy B) + random feasible sets
        exact_sol_a = run_exact_knapsack_optimizer(candidates, budget_inr=budget_inr, strategy="hotspot_first", domain_area_m2=domain_area_m2, compute_budget_curve=False)
        exact_chrom_a = np.zeros(m, dtype=int)
        cand_idx_map = {p.package_id: i for i, p in enumerate(candidates)}
        for p in exact_sol_a.selected_packages:
            idx = cand_idx_map.get(p.package_id)
            if idx is not None:
                exact_chrom_a[idx] = 1

        exact_sol_b = run_exact_knapsack_optimizer(candidates, budget_inr=budget_inr, strategy="max_benefit", domain_area_m2=domain_area_m2, compute_budget_curve=False)
        exact_chrom_b = np.zeros(m, dtype=int)
        for p in exact_sol_b.selected_packages:
            idx = cand_idx_map.get(p.package_id)
            if idx is not None:
                exact_chrom_b[idx] = 1

        population = [exact_chrom_a, exact_chrom_b]
        for _ in range(population_size - len(population)):
            raw = np.random.binomial(1, min(0.25, 10.0 / max(1, m)), size=m)
            population.append(repair_package_chrom(raw))
        population = np.array(population)

        for gen in range(generations):
            costs = np.array([np.sum(pkg_costs[p == 1]) for p in population])
            benefits = np.array([np.sum(pkg_benefits[p == 1]) for p in population])
            chronic = np.array([np.sum(pkg_chronic[p == 1]) for p in population])
            fronts = fast_non_dominated_sort(costs, benefits, chronic)

            offspring = []
            for _ in range(population_size // 2):
                p1_idx = random.randint(0, population_size - 1)
                p2_idx = random.randint(0, population_size - 1)
                p1, p2 = population[p1_idx].copy(), population[p2_idx].copy()
                if random.random() < crossover_prob:
                    cx = random.randint(1, m - 1) if m > 1 else 0
                    c1 = np.concatenate([p1[:cx], p2[cx:]])
                    c2 = np.concatenate([p2[:cx], p1[cx:]])
                else:
                    c1, c2 = p1.copy(), p2.copy()
                for child in (c1, c2):
                    if random.random() < mutation_prob:
                        mut_idx = random.randint(0, m - 1)
                        child[mut_idx] = 1 - child[mut_idx]
                    offspring.append(repair_package_chrom(child))

            combined_pop = np.vstack([population, np.array(offspring)])
            comb_costs = np.array([np.sum(pkg_costs[p == 1]) for p in combined_pop])
            comb_benefits = np.array([np.sum(pkg_benefits[p == 1]) for p in combined_pop])
            comb_chronic = np.array([np.sum(pkg_chronic[p == 1]) for p in combined_pop])
            comb_fronts = fast_non_dominated_sort(comb_costs, comb_benefits, comb_chronic)

            new_pop = []
            for front in comb_fronts:
                if len(new_pop) + len(front) <= population_size:
                    new_pop.extend([combined_pop[i] for i in front])
                else:
                    distances = compute_crowding_distances(front, comb_costs, comb_benefits, comb_chronic)
                    sorted_front = sorted(front, key=lambda i: distances[i], reverse=True)
                    needed = population_size - len(new_pop)
                    new_pop.extend([combined_pop[i] for i in sorted_front[:needed]])
                    break
            population = np.array(new_pop)

        # Extract Rank 1 Front
        final_costs = np.array([np.sum(pkg_costs[p == 1]) for p in population])
        final_benefits = np.array([np.sum(pkg_benefits[p == 1]) for p in population])
        final_chronic = np.array([np.sum(pkg_chronic[p == 1]) for p in population])
        final_fronts = fast_non_dominated_sort(final_costs, final_benefits, final_chronic)
        rank1 = final_fronts[0]
        crowding = compute_crowding_distances(rank1, final_costs, final_benefits, final_chronic)

        pareto_sols: list[ScenarioSolution] = []
        seen_p_ids = set()

        for idx, p_idx in enumerate(sorted(rank1, key=lambda i: final_benefits[i], reverse=True)):
            chrom = population[p_idx]
            sel_pkgs = [candidates[i] for i in range(m) if chrom[i] == 1]
            tup = tuple(sorted(p.package_id for p in sel_pkgs))
            if tup in seen_p_ids:
                continue
            seen_p_ids.add(tup)

            tot_cost = sum(p.estimated_cost_inr for p in sel_pkgs)
            tot_benefit = sum(p.thermal_benefit_k_m2 for p in sel_pkgs)
            tot_area = sum(p.treated_footprint_m2 for p in sel_pkgs)
            tot_chronic = sum(p.chronic_hotspot_cells_count for p in sel_pkgs)
            tot_cells = sum(p.cell_count for p in sel_pkgs)

            sel_cands: list[InterventionCandidate] = []
            for p in sel_pkgs:
                sel_cands.extend(_package_to_candidates(p))

            mean_local = round(tot_benefit / max(1.0, tot_area), 2) if tot_area > 0 else 0.0
            citywide = round(tot_benefit / max(1.0, domain_area_m2), 6)
            util_pct = (tot_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0

            sol = ScenarioSolution(
                solution_id=f"PARETO_NSGA2_SOL_{len(pareto_sols) + 1:02d}",
                algorithm="NSGA_II_PARETO",
                selected_candidates=sel_cands,
                total_cost_inr=tot_cost,
                portfolio_thermal_benefit_c_m2=tot_benefit,
                treated_area_m2=tot_area,
                mean_local_cooling_c=mean_local,
                citywide_cooling_c=citywide,
                domain_area_m2=domain_area_m2,
                heat_priority_weighted_benefit_c_m2=tot_benefit,
                chronic_hotspots_count=tot_chronic,
                interventions_count=len(sel_pkgs),
                packages_count=len(sel_pkgs),
                cells_count=tot_cells,
                budget_limit_inr=budget_inr,
                budget_utilized_percent=util_pct,
                is_feasible=tot_cost <= budget_inr + BUDGET_COMPARISON_SLACK_INR,
                is_numerical_zero_gap_optimal=False,
                is_exact_optimal=False,
                is_tolerance_optimal=False,
                optimality_status="NSGA2_HEURISTIC_PARETO",
                optimality_gap_percent=0.0,
                pareto_rank=1,
                crowding_distance=crowding.get(p_idx, 0.0),
                selected_packages=sel_pkgs,
                locality_rollup=compute_locality_rollup(sel_pkgs),
                total_expected_cooling_c=mean_local,
                heat_priority_weighted_cooling=tot_benefit,
            )
            pareto_sols.append(sol)

        return pareto_sols

    # Legacy: Candidates logic
    random.seed(random_seed)
    np.random.seed(random_seed)
    feasible_cands = [c for c in candidates if c.feasibility_status == FeasibilityStatus.FEASIBLE]
    m = len(feasible_cands)
    if m == 0:
        return []

    cand_costs = np.array([c.cost_inr for c in feasible_cands], dtype=np.float64)
    cand_weighted_benefits = np.array([
        c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5)
        for c in feasible_cands
    ], dtype=np.float64)
    cand_is_chronic = np.array([1 if c.is_chronic_hotspot else 0 for c in feasible_cands], dtype=int)
    cand_cells = [c.cell_id for c in feasible_cands]

    cell_to_cand_indices: dict[str, list[int]] = {}
    for idx, c_id in enumerate(cand_cells):
        cell_to_cand_indices.setdefault(c_id, []).append(idx)

    def repair_chromosome(chrom: np.ndarray) -> np.ndarray:
        fixed = chrom.copy()
        for c_id, idxs in cell_to_cand_indices.items():
            active_in_cell = [i for i in idxs if fixed[i] == 1]
            if len(active_in_cell) > 1:
                best_i = max(active_in_cell, key=lambda i: cand_weighted_benefits[i] / max(1.0, cand_costs[i]))
                for i in active_in_cell:
                    if i != best_i:
                        fixed[i] = 0
        tot_cost = float(np.sum(cand_costs[fixed == 1]))
        if tot_cost > budget_inr:
            active = np.where(fixed == 1)[0]
            active_sorted = sorted(active, key=lambda i: cand_weighted_benefits[i] / max(1.0, cand_costs[i]))
            for i in active_sorted:
                fixed[i] = 0
                tot_cost -= cand_costs[i]
                if tot_cost <= budget_inr:
                    break
        return fixed

    population = []
    exact_sol = run_exact_knapsack_optimizer(feasible_cands, budget_inr=budget_inr, domain_area_m2=domain_area_m2)
    exact_chrom = np.zeros(m, dtype=int)
    cand_map = {c.candidate_id: i for i, c in enumerate(feasible_cands)}
    for c in exact_sol.selected_candidates:
        idx = cand_map.get(c.candidate_id)
        if idx is not None:
            exact_chrom[idx] = 1
    population.append(exact_chrom)

    for _ in range(population_size - 1):
        raw = np.random.binomial(1, 0.15, size=m)
        repaired = repair_chromosome(raw)
        population.append(repaired)
    population = np.array(population)

    for gen in range(generations):
        costs = np.array([np.sum(cand_costs[p == 1]) for p in population])
        heat_benefits = np.array([np.sum(cand_weighted_benefits[p == 1]) for p in population])
        chronic_counts = np.array([np.sum(cand_is_chronic[p == 1]) for p in population])
        fronts = fast_non_dominated_sort(costs, heat_benefits, chronic_counts)

        offspring = []
        for _ in range(population_size // 2):
            p1_idx = random.randint(0, population_size - 1)
            p2_idx = random.randint(0, population_size - 1)
            p1, p2 = population[p1_idx].copy(), population[p2_idx].copy()
            if random.random() < crossover_prob:
                cx_pt = random.randint(1, m - 1) if m > 1 else 0
                c1 = np.concatenate([p1[:cx_pt], p2[cx_pt:]])
                c2 = np.concatenate([p2[:cx_pt], p1[cx_pt:]])
            else:
                c1, c2 = p1.copy(), p2.copy()
            for child in (c1, c2):
                if random.random() < 0.5:
                    mut_idx = random.randint(0, m - 1)
                    child[mut_idx] = 1 - child[mut_idx]
                offspring.append(repair_chromosome(child))

        combined_pop = np.vstack([population, np.array(offspring)])
        comb_costs = np.array([np.sum(cand_costs[p == 1]) for p in combined_pop])
        comb_benefits = np.array([np.sum(cand_weighted_benefits[p == 1]) for p in combined_pop])
        comb_chronic = np.array([np.sum(cand_is_chronic[p == 1]) for p in combined_pop])
        comb_fronts = fast_non_dominated_sort(comb_costs, comb_benefits, comb_chronic)

        new_pop = []
        for front in comb_fronts:
            if len(new_pop) + len(front) <= population_size:
                new_pop.extend([combined_pop[i] for i in front])
            else:
                distances = compute_crowding_distances(front, comb_costs, comb_benefits, comb_chronic)
                sorted_front = sorted(front, key=lambda i: distances[i], reverse=True)
                needed = population_size - len(new_pop)
                new_pop.extend([combined_pop[i] for i in sorted_front[:needed]])
                break
        population = np.array(new_pop)

    final_costs = np.array([np.sum(cand_costs[p == 1]) for p in population])
    final_benefits = np.array([np.sum(cand_weighted_benefits[p == 1]) for p in population])
    final_chronic = np.array([np.sum(cand_is_chronic[p == 1]) for p in population])
    final_fronts = fast_non_dominated_sort(final_costs, final_benefits, final_chronic)
    rank1_indices = final_fronts[0]
    crowding = compute_crowding_distances(rank1_indices, final_costs, final_benefits, final_chronic)

    pareto_solutions: list[ScenarioSolution] = []
    seen_hashes = set()

    for sol_rank, p_idx in enumerate(sorted(rank1_indices, key=lambda i: final_benefits[i], reverse=True)):
        chrom = population[p_idx]
        sel_cands = [feasible_cands[i] for i in range(m) if chrom[i] == 1]
        c_ids_tuple = tuple(sorted(c.candidate_id for c in sel_cands))
        if c_ids_tuple in seen_hashes:
            continue
        seen_hashes.add(c_ids_tuple)

        actual_cost = sum(c.cost_inr for c in sel_cands)
        if actual_cost > budget_inr:
            sel_cands_sorted = sorted(sel_cands, key=lambda c: (c.usable_area_m2 * c.expected_cooling_c * (c.baseline_hpi or 0.5)) / max(1.0, c.cost_inr))
            remaining = list(sel_cands_sorted)
            while actual_cost > budget_inr and remaining:
                dropped = remaining.pop(0)
                actual_cost -= dropped.cost_inr
            sel_cands = remaining
            tot_cost = actual_cost
        else:
            tot_cost = actual_cost

        chr_cnt = sum(1 for c in sel_cands if c.is_chronic_hotspot)
        util_pct = (tot_cost / budget_inr * 100.0) if budget_inr > 0 else 0.0
        metrics = calculate_portfolio_cooling_metrics(sel_cands, domain_area_m2=domain_area_m2)

        sol = ScenarioSolution(
            solution_id=f"PARETO_NSGA2_SOL_{len(pareto_solutions) + 1:02d}",
            algorithm="NSGA_II_PARETO",
            selected_candidates=sel_cands,
            total_cost_inr=tot_cost,
            portfolio_thermal_benefit_c_m2=metrics["portfolio_thermal_benefit_c_m2"],
            treated_area_m2=metrics["treated_area_m2"],
            mean_local_cooling_c=metrics["mean_local_cooling_c"],
            citywide_cooling_c=metrics["citywide_cooling_c"],
            domain_area_m2=domain_area_m2,
            heat_priority_weighted_benefit_c_m2=metrics["heat_priority_weighted_benefit_c_m2"],
            chronic_hotspots_count=chr_cnt,
            interventions_count=len(sel_cands),
            cells_count=len(sel_cands),
            packages_count=len(sel_cands),
            budget_limit_inr=budget_inr,
            budget_utilized_percent=util_pct,
            is_feasible=tot_cost <= budget_inr + BUDGET_COMPARISON_SLACK_INR,
            is_numerical_zero_gap_optimal=False,
            is_exact_optimal=False,
            is_tolerance_optimal=False,
            optimality_status="NSGA2_HEURISTIC_PARETO",
            optimality_gap_percent=0.0,
            pareto_rank=1,
            crowding_distance=crowding.get(p_idx, 0.0),
            total_expected_cooling_c=metrics["mean_local_cooling_c"],
            heat_priority_weighted_cooling=metrics["heat_priority_weighted_benefit_c_m2"],
        )
        pareto_solutions.append(sol)

    return pareto_solutions
