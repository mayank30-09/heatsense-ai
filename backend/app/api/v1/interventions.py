from __future__ import annotations
from backend.app.db.models.stage_d import StageDDynamicWorldLandCover, StageDLandCoverPipelineRun
from gis.interventions.landcover_suitability import (
    fetch_cell_landcover,
    evaluate_landcover_suitability,
    HEURISTIC_DISCLOSURE_LABEL,
    PHYSICAL_SURVEY_PREREQUISITE_LABEL,
)
from gis.gee.dynamic_world_pipeline import (
    DW_CLASSES,
    ATTRIBUTION_TEXT,
    CITATION_TEXT,
    LICENSE_TEXT,
    PIPELINE_VERSION,
)

"""FastAPI endpoints for Stage D Intervention Candidates and Optimization Scenarios.

Exposes:
- GET  /api/v1/interventions/candidates       : Viewport bounded, filtered candidate retrieval.
- GET  /api/v1/interventions/candidates/{id}  : Detailed candidate metadata and cost breakdown.
- POST /api/v1/interventions/optimize         : Multi-objective constrained optimization (Exact DP / NSGA-II).
- GET  /api/v1/interventions/scenarios        : Available planning scenarios and benchmarks.
"""


import uuid
import time

import json
import logging
import math
from pathlib import Path

logger = logging.getLogger("heatsense.interventions")
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
import pandas as pd
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[4]

from backend.app.config import get_settings
from backend.app.core.auth import User, UserRole, require_planner_or_admin
from backend.app.core.rate_limit import InMemoryRateLimiter, get_client_ip
from backend.app.db.session import get_db
from backend.app.db.models.stage_c import StageCHeatPriorityScore, StageCGridCell
from backend.app.db.models.stage_d import (
    StageDInterventionCandidate as DBInterventionCandidate,
    StageDScenarioResult as DBScenarioResult,
)
from gis.interventions import (
    FeasibilityStatus,
    InterventionCandidate,
    InterventionType,
    RejectionReason,
)
from gis.interventions.candidates import (
    generate_candidate_for_cell,
    generate_intervention_candidates,
)
from gis.interventions.costs import estimate_intervention_cost
from gis.interventions.cooling_effects import estimate_cooling_effect
from gis.interventions.optimization import (
    run_exact_knapsack_optimizer,
    compare_strategies,
    compute_locality_rollup,
    ScenarioSolution,
    run_nsga2_optimizer,
)
from gis.interventions.clustering import (
    get_all_packages_for_area,
    get_type_availability,
    get_available_areas,
    get_area_summary,
    generate_clusters_for_area,
    get_cluster_cells,
)

router = APIRouter(prefix="/interventions", tags=["Stage D Interventions & Scenarios"])


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------

class CandidateResponse(BaseModel):
    candidate_id: str
    cell_id: str
    row: int
    col: int
    longitude: float
    latitude: float
    intervention_type: str
    usable_area_m2: float
    tree_count: int
    baseline_hpi: float | None
    baseline_lst_c: float | None
    is_chronic_hotspot: bool
    administrative_zone: str
    feasibility_status: str
    rejection_reason: str
    cost_inr: float
    cost_inr_range: list[float]
    expected_cooling_c: float
    expected_cooling_c_range: list[float]
    evidence_status: str
    geometry: dict[str, Any]
    air_cooling_c: float = 0.0
    landuse_typology: str = "unclassified"
    needs_site_survey: bool = False
    selection_rationale: str = ""
    rejected_alternatives: list[dict[str, str]] = []
    water_need_description: str = ""
    maintenance_burden: str = ""
    construction_time: str = ""
    screening_status: str = "MODEL_ELIGIBLE"
    screening_reason_code: str = "NONE"
    site_suitability: str = "UNKNOWN - survey required"
    ownership_legal: str = "UNVERIFIED"
    engineering_clearance: str = "NOT ASSESSED"
    procurement_status: str = "NOT STARTED"
    benefit_evidence: str = "MODELLED"
    data_confidence: str = "MEDIUM"
    cooling_metric: str = "modelled surface (skin) temperature reduction on treated area"
    cell_scope_note: str = "Treated area within 100m grid cell footprint; skin surface temperature reduction, not air temperature."
    price_date_note: str = "indicative, not a tender price"
    schedule_alignment_note: str = "rates not verified against CPWD/SMC schedule"
    unit_rate: float = 0.0
    unit_rate_unit: str = ""
    markups_description: str = "Includes 18% GST, 12% contingency, 6% design & supervision, and scaled site setup"
    targeted_surface: str = ""
    surface_source: str = ""
    is_proxy: bool = False
    cost_breakdown: dict[str, float] | None = None


class CandidateListResponse(BaseModel):
    total_count: int
    limit: int
    offset: int
    items: list[CandidateResponse]


class AreaItemResponse(BaseModel):
    area_name: str
    total_cells: int
    eligible_cell_count: int
    chronic_hotspot_count: int
    mean_hpi: float
    max_hpi: float
    is_sufficient: bool
    data_status: str
    insufficient_reason: str | None = None
    top_recommended_type: str
    estimated_portfolio_cost_inr: float
    expected_portfolio_cooling_c: float


class DataConfidenceSummary(BaseModel):
    survey_required_percentage: float
    unverified_roof_percentage: float
    valid_observations_percentage: float
    measured_buildings_cells_count: int = 0
    proxy_cells_count: int = 0
    measured_percentage: float = 0.0
    proxy_percentage: float = 0.0


class Phase1PortfolioResponse(BaseModel):
    budget_cap_inr: float
    budget_utilized_inr: float
    budget_utilization_pct: float
    clusters_count: int
    cells_count: int
    chronic_hotspots_covered: int
    mean_cooling_c: float
    treated_footprint_m2: float


class CostBreakdownResponse(BaseModel):
    materials_cost_inr: float = 0.0
    labour_cost_inr: float = 0.0
    direct_cost_inr: float = 0.0
    design_supervision_inr: float = 0.0
    gst_18_pct_inr: float = 0.0
    contingency_inr: float = 0.0
    scaled_site_setup_inr: float = 0.0
    water_tanker_inr: float = 0.0
    plant_replacement_inr: float = 0.0
    capital_cost_inr: float = 0.0
    maintenance_3yr_inr: float = 0.0
    maintenance_10yr_inr: float = 0.0
    whole_life_cost_3yr_inr: float = 0.0
    whole_life_cost_10yr_inr: float = 0.0


class RateProvenanceResponse(BaseModel):
    source_name: str
    schedule_type: str
    item_reference: str
    rate_basis: str | None = None
    statutory_tax_note: str
    contingency_note: str
    design_supervision_note: str
    verified: bool = False


class EvidenceRationaleResponse(BaseModel):
    rule_fired: str
    governing_principle: str | None = None
    thermodynamics_formula: str | None = None
    empirical_cooling_range: str | None = None
    maturity_notice: str | None = None
    verified_literature_citations: list[str]
    uncertainties: list[str]
    survey_requirements: list[str]


class AreaSummaryResponse(BaseModel):
    area_name: str
    is_all_areas: bool
    total_cells: int
    eligible_cells: int
    chronic_cells: int
    assigned_cells_count: int = 0
    unassigned_insufficient_surface_count: int = 0
    mean_hpi: float
    mean_baseline_lst_c: float
    best_option_mean_cooling_c: float
    best_option_portfolio_cost_inr: float
    full_coverage_bound_inr: float = 0.0
    total_treated_area_m2: float
    total_geographic_area_ha: float
    qualifying_candidates_count: int
    clusters_count: int
    is_sufficient: bool
    insufficient_reason: str | None = None
    phase1_portfolio: Phase1PortfolioResponse | None = None
    data_confidence_summary: DataConfidenceSummary


class CentroidResponse(BaseModel):
    latitude: float
    longitude: float


class BoundingBoxResponse(BaseModel):
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float


class ClusterRankingFactors(BaseModel):
    hpi_factor: float
    chronic_factor: float
    cooling_factor: float
    cost_effectiveness_factor: float


class ClusterRecommendationResponse(BaseModel):
    cluster_id: str
    area_name: str
    intervention_type: str
    title: str
    priority_rank: int
    priority_score: float
    priority_tier: str
    cell_count: int
    treated_footprint_m2: float
    geographic_coverage_ha: float
    expected_cooling_c: float
    expected_cooling_c_range: list[float]
    indicative_diluted_cooling_c: float
    estimated_cost_inr: float
    estimated_cost_inr_range: list[float]
    unit_cost_inr_per_m2: float
    mean_hpi: float
    max_hpi: float
    chronic_hotspot_cells_count: int
    mean_baseline_lst_c: float
    centroid: CentroidResponse
    bounding_box: BoundingBoxResponse
    confidence_rating: str
    survey_required_cells_count: int
    unverified_roof_cells_count: int
    targeted_surface: str = ""
    land_cover_source: str = ""
    cost_breakdown: CostBreakdownResponse | None = None
    rate_provenance: RateProvenanceResponse | None = None
    evidence_rationale: EvidenceRationaleResponse | None = None
    in_phase1_plan: bool = False
    caveats_and_warnings: list[str]
    co_benefits_summary: str
    ranking_factors: ClusterRankingFactors


class ClustersListResponse(BaseModel):
    total_clusters: int
    limit: int
    offset: int
    area_name: str
    is_sufficient: bool
    insufficient_reason: str | None = None
    clusters: list[ClusterRecommendationResponse]


class ClusterCellsResponse(BaseModel):
    cluster_id: str
    area_name: str
    intervention_type: str
    cell_count: int
    cells: list[CandidateResponse]


class OptimizeRequest(BaseModel):
    budget_inr: float = Field(
        default=50000000.0,
        gt=0.0,
        le=10_000_000_000.0,
        description="Total intervention budget in INR (must be positive, default: 5 Crore)",
    )
    algorithm: str = Field(default="exact", description="Optimization algorithm: 'exact' (Integer DP) or 'nsga2' (Pareto)")
    strategy: str = Field(default="hotspot_first", description="Knapsack strategy: 'hotspot_first', 'max_benefit', or 'cost_effective'")
    scope: str = Field(default="all", description="Geographic scope: area name, or 'all' for citywide")
    target_types: list[str] | None = Field(default=None, description="Optional filter of allowed intervention types")
    max_candidates: int = Field(default=1000, ge=10, le=100000, description="Candidate search pool size")
    generations: int | None = Field(default=20, description="NSGA-II generations")


class DeploymentDetailResponse(BaseModel):
    candidate_id: str = Field(description="Unique candidate identifier")
    cell_id: str = Field(description="Stage C 100m grid cell ID")
    intervention_type: str = Field(description="Intervention typology")
    cost_inr: float = Field(description="Site capital + 3-year maintenance cost in INR")
    usable_area_m2: float = Field(description="Treated footprint area in m² (partial cell)")
    expected_cooling_c: float = Field(description="Modeled surface skin temperature reduction on treated area in °C")
    baseline_hpi: float | None = Field(default=None, description="Stage C Heat Priority Index (0-1)")
    baseline_lst_c: float | None = Field(default=None, description="Stage C baseline Landsat LST in °C")
    is_chronic_hotspot: bool = Field(default=False, description="Whether location is a persistent chronic heat hotspot")
    administrative_zone: str = Field(default="Central Zone", description="Municipal administrative zone / locality")
    latitude: float = Field(description="Cell centroid WGS84 latitude")
    longitude: float = Field(description="Cell centroid WGS84 longitude")
    landuse_typology: str = Field(default="unclassified", description="Surface land-use typology")
    feasibility_status: str = Field(default="FEASIBLE", description="Statutory feasibility status")
    prerequisites_status: str = Field(default="FEASIBLE_SUBJECT_TO_SURVEY", description="Survey readiness status")
    survey_prerequisites: list[str] = Field(default_factory=list, description="Unresolved legal/structural prerequisites required before execution")


class SolutionResponse(BaseModel):
    solution_id: str = Field(description="Unique identifier for the optimization scenario solution")
    run_id: str = Field(default="", description="Unique optimization execution run ID")
    algorithm: str = Field(description="Algorithm used: BASELINE_GREEDY_KNAPSACK or NSGA_II_PARETO")
    total_cost_inr: float = Field(description="Total capital + 3-year maintenance cost in INR (₹)")
    portfolio_thermal_benefit_c_m2: float = Field(
        description="Extensive thermal cooling benefit: sum(usable_area_m2 * delta_T_i) in °C·m²"
    )
    treated_area_m2: float = Field(description="Total footprint area receiving interventions in m²")
    mean_local_cooling_c: float = Field(
        description="Intervention-area-weighted mean estimated LST reduction over treated footprint in °C"
    )
    citywide_cooling_c: float = Field(
        description="Citywide area-weighted mean estimated LST reduction over authoritative SMC municipal domain (461.63 km²) in °C"
    )
    domain_area_m2: float = Field(
        description="Reference municipal domain area in m² (461,630,791.0 m² for Surat Municipal Corporation)"
    )
    heat_priority_weighted_benefit_c_m2: float = Field(
        description="Extensive heat-priority-weighted thermal cooling benefit: sum(A_i * delta_T_i * HPI_i) in °C·m²"
    )
    population_exposure_benefit: float | None = Field(
        default=None,
        description="Population-weighted exposure benefit. Explicitly null until validated ward population census layer is connected.",
    )
    population_exposure_status: str = Field(
        default="POPULATION_DATA_UNAVAILABLE",
        description="Status of population exposure calculation (POPULATION_DATA_UNAVAILABLE)",
    )
    chronic_hotspots_count: int = Field(description="Number of chronic heat priority hotspot cells mitigated")
    interventions_count: int = Field(description="Total count of intervention candidates selected")
    budget_limit_inr: float = Field(description="Specified budget ceiling in INR (₹)")
    budget_utilized_percent: float = Field(description="Percentage of budget limit utilized")
    is_feasible: bool = Field(description="Whether the solution strictly satisfies all constraints")
    pareto_rank: int = Field(default=1, description="Non-dominated Pareto front rank (1 = optimal)")
    crowding_distance: float = Field(default=0.0, description="NSGA-II diversity crowding distance metric")
    selected_candidate_ids: list[str] = Field(description="List of selected candidate IDs")
    deployments: list[DeploymentDetailResponse] = Field(
        default_factory=list,
        description="Authoritative per-site deployment attributes and survey prerequisites",
    )
    unresolved_prerequisites_count: int = Field(
        default=0,
        description="Count of selected deployments with pending legal/structural field survey prerequisites",
    )
    selected_packages: list[dict[str, Any]] = Field(default_factory=list, description="Selected discrete municipal packages")
    packages_count: int = Field(default=0, description="Number of selected packages")
    cells_count: int = Field(default=0, description="Number of selected cells")
    is_numerical_zero_gap_optimal: bool = Field(default=True, description="Whether the solution is numerical zero-gap optimal (HiGHS relative MIP gap <= 1e-9)")
    is_exact_optimal: bool = Field(default=True, description="[DEPRECATED ALIAS] Use is_numerical_zero_gap_optimal. Whether the solution is numerical zero-gap optimal (HiGHS relative MIP gap <= 1e-9)")
    is_tolerance_optimal: bool = Field(default=True, description="Whether the solution is solver-optimal within configured MIP gap tolerance")
    optimality_status: str = Field(default="NUMERICAL_ZERO_GAP_OPTIMAL", description="Optimality classification: NUMERICAL_ZERO_GAP_OPTIMAL (tolerance-relaxed lexicographic zero gap <= 1e-9), GLOBAL_OPTIMAL (legacy alias), TOLERANCE_OPTIMAL, OPTIMALITY_UNVERIFIED, FEASIBLE_SUBOPTIMAL, SUBOPTIMAL_NONCOMPLIANT, INFEASIBLE, UNBOUNDED, or UNKNOWN_STATUS")
    optimality_gap_percent: float = Field(default=0.0, description="Reported relative MIP gap percentage")
    optimality_message: str = Field(default="", description="Detailed solver and multi-stage status explanation")
    primary_preservation_tolerance: float | None = Field(
        default=None,
        description="Declared primary-objective preservation tolerance tau(Z*) applied in Stage 2 relaxed lexicographic constraint",
    )
    stage1_optimality_status: str | None = Field(
        default=None,
        description="Stage 1 primary solver optimality status",
    )
    stage2_optimality_status: str | None = Field(
        default=None,
        description="Stage 2 secondary solver optimality status (if executed)",
    )
    budget_curve: list[dict[str, Any]] = Field(default_factory=list, description="10-point budget-benefit curve")
    locality_rollup: list[dict[str, Any]] = Field(default_factory=list, description="Geographical distribution across localities")
    strategy_comparison: dict[str, Any] = Field(default_factory=dict, description="3-strategy comparison metrics")
# Legacy fields maintained for backward client compatibility:
    total_expected_cooling_c: float = Field(
        default=0.0,
        description="[LEGACY ALIAS] Equal to mean_local_cooling_c in °C. Replaces unphysical cumulative cooling sum.",
    )
    heat_priority_weighted_cooling: float = Field(
        default=0.0,
        description="[LEGACY ALIAS] Equal to heat_priority_weighted_benefit_c_m2 in °C·m².",
    )



class OptimizationResultResponse(BaseModel):
    run_id: str = Field(default="", description="Execution run ID for provenance tracking")
    algorithm: str
    budget_inr: float
    solutions_count: int
    solutions: list[SolutionResponse]
    recommended_solution: SolutionResponse | None = Field(default=None, description="Primary recommended solution")
    budget_curve: list[dict[str, Any]] = Field(default_factory=list)
    locality_rollup: list[dict[str, Any]] = Field(default_factory=list)
    strategy_comparison: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict, description="Active execution configuration")
    # Canonical additive contract fields:
    candidate_count: int = Field(default=0, description="Total candidate packages considered before filtering")
    eligible_count: int = Field(default=0, description="Candidate packages eligible within budget and type filters")
    selected_packages: list[dict[str, Any]] = Field(default_factory=list, description="Municipal packages selected by recommended solution")
    spend_inr: float = Field(default=0.0, description="Total expenditure in INR")
    utilization_pct: float = Field(default=0.0, description="Budget utilization percentage against specified cap")
    hotspot_cells_covered: int = Field(default=0, description="Count of chronic heat priority hotspot cells mitigated")
    benefit_k_m2: float = Field(default=0.0, description="Extensive thermal benefit in K·m²")
    runtime_ms: float = Field(default=0.0, description="Optimization execution runtime in milliseconds")
    status: str = Field(default="OK", description="Optimization status: OK, NO_CANDIDATES, INFEASIBLE, TIMEOUT, ERROR")
    reason: str = Field(default="", description="Human-readable explanation of execution status or reason for 0 packages")


class DiminishingReturnsRequest(BaseModel):
    budgets_inr: list[float] | None = Field(
        default=None,
        description="List of budget ceilings in INR to evaluate. Defaults to [50L, 1Cr, 2.5Cr, 5Cr, 7.5Cr, 10Cr]",
    )
    max_candidates: int = Field(default=80, ge=10, le=300)
    target_types: list[str] | None = None


class DiminishingReturnsPoint(BaseModel):
    budget_inr: float
    total_cost_inr: float
    budget_utilization_percent: float = 0.0
    treated_cells_count: int
    treated_area_m2: float
    mean_local_cooling_c: float
    citywide_cooling_c: float
    heat_priority_weighted_benefit_c_m2: float
    marginal_benefit_per_inr: float = 0.0
    marginal_cooling_per_cr_inr: float = 0.0
    chronic_hotspots_count: int
    trees_count: int
    cool_roof_m2: float
    cool_paver_m2: float
    green_roof_m2: float


class DiminishingReturnsResponse(BaseModel):
    run_id: str = Field(default="", description="Unique execution run ID for provenance tracking")
    algorithm: str
    curve_points: list[DiminishingReturnsPoint]
    parameters: dict[str, Any]
    summary: dict[str, Any] = Field(default_factory=dict, description="Execution summary and candidate pool metrics")


# Sliding-window rate limiter for diminishing-returns computation (30 req/min)
diminishing_returns_rate_limiter = InMemoryRateLimiter(max_attempts=30, window_seconds=60)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/candidates", response_model=CandidateListResponse)
def get_candidates(
    response: Response,
    bbox: str | None = Query(None, description="min_lon,min_lat,max_lon,max_lat"),
    intervention_type: str | None = Query(None, description="Filter by type (tree_canopy, cool_roof, etc.)"),
    feasibility_status: str = Query("FEASIBLE", description="FEASIBLE or REJECTED"),
    min_hpi: float = Query(35.0, ge=0.0, le=100.0, description="Filter cells with HPI >= min_hpi"),
    locality: str | None = Query(None, description="Filter by nearest OSM locality substring"),
    max_budget: float | None = Query(None, ge=0.0, description="Filter candidates by max cost in INR"),
    sort_by: str = Query("hpi_desc", description="Sort order: hpi_desc, cost_asc, cost_desc, cooling_desc"),
    cell_id: str | None = Query(None, description="Filter candidates by specific grid cell ID"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Retrieve intervention candidates with server-side filtering, sorting, and pagination."""
    query = (
        select(StageCHeatPriorityScore, StageCGridCell)
        .join(StageCGridCell, StageCHeatPriorityScore.pixel_id == StageCGridCell.pixel_id)
        .where(StageCHeatPriorityScore.heat_priority_score >= min_hpi)
    )

    if cell_id:
        query = query.where(StageCGridCell.pixel_id == cell_id)

    if locality:
        query = query.where(StageCGridCell.nearest_osm_place_name.ilike(f"%{locality}%"))

    if bbox:
        try:
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) == 4:
                min_lon, min_lat, max_lon, max_lat = parts
                if not (-180.0 <= min_lon <= 180.0 and -180.0 <= max_lon <= 180.0 and -90.0 <= min_lat <= 90.0 and -90.0 <= max_lat <= 90.0):
                    raise HTTPException(status_code=400, detail="Bounding box coordinates out of range [-180, 180] lon, [-90, 90] lat.")
                if min_lon > max_lon or min_lat > max_lat:
                    raise HTTPException(status_code=400, detail="Reversed bounding box extent: min exceeds max.")
                query = query.where(
                    and_(
                        StageCGridCell.longitude >= min_lon,
                        StageCGridCell.longitude <= max_lon,
                        StageCGridCell.latitude >= min_lat,
                        StageCGridCell.latitude <= max_lat,
                    )
                )
            else:
                raise ValueError("Expected 4 coordinates")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid bbox format. Expected min_lon,min_lat,max_lon,max_lat.")

    query = query.order_by(StageCHeatPriorityScore.heat_priority_score.desc()).limit(150)
    rows = db.execute(query).all()

    # Generate candidate objects
    candidates: list[InterventionCandidate] = []
    types_to_generate = [InterventionType(intervention_type)] if intervention_type else [
        InterventionType.TREE_CANOPY,
        InterventionType.COOL_ROOF,
        InterventionType.GREEN_ROOF,
        InterventionType.COOL_PAVEMENT,
    ]

    for score_obj, cell_obj in rows:
        row_idx = cell_obj.row_idx
        col_idx = cell_obj.col_idx
        raw_score = score_obj.heat_priority_score
        hpi_val = (raw_score / 100.0) if raw_score is not None else None
        lst_val = 38.0 + (hpi_val * 8.0) if hpi_val is not None else 38.0
        is_chr = score_obj.is_chronic_hotspot
        zone_val = cell_obj.nearest_osm_place_name or "Central Zone"

        for itype in types_to_generate:
            cand = generate_candidate_for_cell(
                row=row_idx,
                col=col_idx,
                cell_id=f"R{row_idx:03d}_C{col_idx:03d}",
                intervention_type=itype,
                baseline_hpi=hpi_val,
                baseline_lst_c=lst_val,
                is_chronic_hotspot=is_chr,
                administrative_zone=zone_val,
                usable_area_m2=1500.0,
                tree_count=45,
                is_inside_smc=cell_obj.is_centroid_inside,
            )
            if cand.feasibility_status.value == feasibility_status:
                candidates.append(cand)

    if max_budget is not None:
        candidates = [c for c in candidates if c.cost_inr <= max_budget]

    if sort_by == "cost_asc":
        candidates.sort(key=lambda c: c.cost_inr)
    elif sort_by == "cost_desc":
        candidates.sort(key=lambda c: c.cost_inr, reverse=True)
    elif sort_by == "cooling_desc":
        candidates.sort(key=lambda c: c.expected_cooling_c, reverse=True)
    else:  # hpi_desc default
        candidates.sort(key=lambda c: (c.baseline_hpi or 0.0), reverse=True)

    total_count = len(candidates)
    sliced = candidates[offset : offset + limit]

    response.headers["Cache-Control"] = "public, max-age=300, must-revalidate"

    return CandidateListResponse(
        total_count=total_count,
        limit=limit,
        offset=offset,
        items=[CandidateResponse(**c.to_dict()) for c in sliced],
    )


@router.get("/candidates/{candidate_id}", response_model=CandidateResponse)
def get_candidate_detail(
    candidate_id: str,
    response: Response,
    db: Session = Depends(get_db),
):
    """Retrieve detailed metadata, cost breakdown, and evidence provenance for a candidate."""
    try:
        parts = candidate_id.split("_")
        itype_str = "_".join(parts[1:-2]).lower()
        row_str = parts[-2].replace("R", "")
        col_str = parts[-1].replace("C", "")
        row_idx = int(row_str)
        col_idx = int(col_str)
        itype = InterventionType(itype_str)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid candidate_id format: {candidate_id}")

    cell_record = db.execute(
        select(StageCHeatPriorityScore, StageCGridCell)
        .join(StageCGridCell, StageCHeatPriorityScore.pixel_id == StageCGridCell.pixel_id)
        .where(StageCGridCell.row_idx == row_idx, StageCGridCell.col_idx == col_idx)
    ).first()

    if cell_record:
        score_obj, cell_obj = cell_record
        raw_score = score_obj.heat_priority_score
        hpi_val = (raw_score / 100.0) if raw_score is not None else 0.65
        lst_val = 38.0 + (hpi_val * 8.0)
        is_chr = score_obj.is_chronic_hotspot
        zone_val = cell_obj.nearest_osm_place_name or "Central Zone"
        inside_smc = cell_obj.is_centroid_inside
    else:
        hpi_val = 0.65
        lst_val = 39.5
        is_chr = True
        zone_val = "Central Zone"
        inside_smc = True

    cand = generate_candidate_for_cell(
        row=row_idx,
        col=col_idx,
        cell_id=f"R{row_idx:03d}_C{col_idx:03d}",
        intervention_type=itype,
        baseline_hpi=hpi_val,
        baseline_lst_c=lst_val,
        is_chronic_hotspot=is_chr,
        administrative_zone=zone_val,
        usable_area_m2=1500.0,
        tree_count=50,
        is_inside_smc=inside_smc,
    )

    response.headers["Cache-Control"] = "public, max-age=1800, must-revalidate"

    return CandidateResponse(**cand.to_dict())


# ---------------------------------------------------------------------------
# Area-Level and Cluster-Level Endpoints
# ---------------------------------------------------------------------------

@router.get("/areas", response_model=list[AreaItemResponse])
def list_intervention_areas(
    response: Response,
    min_hpi: float = Query(35.0, ge=0.0, le=100.0, description="Minimum HPI threshold for cell eligibility"),
    db: Session = Depends(get_db),
):
    """List real localities/areas from Stage C grid with cell counts and data sufficiency."""
    response.headers["Cache-Control"] = "public, max-age=600, must-revalidate"
    return get_available_areas(db, min_hpi=min_hpi)


@router.get("/areas/{area}/summary", response_model=AreaSummaryResponse)
def get_locality_summary(
    area: str,
    response: Response,
    min_hpi: float = Query(35.0, ge=0.0, le=100.0),
    intervention_type: str | None = Query(None),
    feasibility_status: str = Query("FEASIBLE"),
    budget_cap_inr: float | None = Query(25000000.0, ge=0.0, description="Phase 1 portfolio budget ceiling in INR"),
    db: Session = Depends(get_db),
):
    """Retrieve high-level intervention KPIs for a specific locality or citywide ('all')."""
    response.headers["Cache-Control"] = "public, max-age=600, must-revalidate"
    return get_area_summary(
        db=db,
        area_name=area,
        min_hpi=min_hpi,
        intervention_type=intervention_type,
        feasibility_status=feasibility_status,
        budget_cap_inr=budget_cap_inr,
    )


@router.get("/areas/{area}/clusters", response_model=ClustersListResponse)
def get_locality_clusters(
    area: str,
    response: Response,
    intervention_type: str | None = Query(None),
    feasibility_status: str = Query("FEASIBLE"),
    min_hpi: float = Query(35.0, ge=0.0, le=100.0),
    min_priority: float | None = Query(None, ge=0.0, le=100.0),
    sort_by: str = Query("priority_desc", description="priority_desc, cooling_desc, cost_asc, cost_desc, cells_desc, cost_effectiveness"),
    budget_cap_inr: float | None = Query(25000000.0, ge=0.0, description="Phase 1 portfolio budget ceiling in INR"),
    limit: int = Query(10, ge=1, le=200),
    offset: int = Query(0, ge=0),
    max_cluster_size: int = Query(16, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Retrieve ranked, contiguous spatial clusters of intervention candidates for an area."""
    response.headers["Cache-Control"] = "public, max-age=300, must-revalidate"
    return generate_clusters_for_area(
        db=db,
        area_name=area,
        intervention_type=intervention_type,
        feasibility_status=feasibility_status,
        min_hpi=min_hpi,
        min_priority=min_priority,
        sort_by=sort_by,
        budget_cap_inr=budget_cap_inr,
        limit=limit,
        offset=offset,
        max_cluster_size=max_cluster_size,
    )


@router.get("/clusters/{cluster_id}/cells", response_model=ClusterCellsResponse)
def get_cluster_contributing_cells(
    cluster_id: str,
    response: Response,
    db: Session = Depends(get_db),
):
    """Retrieve contributing 100m grid cell items with physics and attributes for a cluster."""
    try:
        data = get_cluster_cells(db, cluster_id=cluster_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch cluster cells: {str(e)}")

    if not data["cells"]:
        raise HTTPException(status_code=404, detail=f"No cells found for cluster '{cluster_id}'.")

    response.headers["Cache-Control"] = "public, max-age=600, must-revalidate"
    return data


@router.post("/optimize", response_model=OptimizationResultResponse)
def optimize_interventions(
    payload: OptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_planner_or_admin),
):
    """Execute municipal package optimization (Exact Integer DP or NSGA-II Pareto)."""
    start_t = time.perf_counter()
    algo = payload.algorithm.lower().replace("-", "_")
    if algo in ("greedy", "baseline_greedy"):
        raise HTTPException(
            status_code=400,
            detail="Algorithm 'greedy' is not supported (deprecated in favor of 'exact' and 'nsga2'). Supported algorithms: 'exact', 'nsga2'.",
        )
    supported_algos = ("nsga2", "nsga_ii", "pareto", "exact", "knapsack", "integer_dp", "hotspot_first", "max_benefit", "cost_effective")
    if algo not in supported_algos:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported optimization algorithm '{payload.algorithm}'. Supported algorithms: 'exact', 'nsga2'.",
        )

    scope_raw = payload.scope or "all"
    scope_str = scope_raw.strip()

    available_areas = get_available_areas(db, min_hpi=0.0)
    valid_localities = {a["locality"] for a in available_areas if a.get("locality")}
    locality_lookup = {loc.lower(): loc for loc in valid_localities}

    if scope_str.lower() in ("all", "all areas", "all areas (overview)", "all areas (citywide overview)"):
        scope = "all"
    elif scope_str.lower() in locality_lookup:
        scope = locality_lookup[scope_str.lower()]
    else:
        valid_options = ["all"] + sorted(valid_localities)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid scope '{payload.scope}'. Must be 'all' or one of the canonical localities: {valid_options}",
        )

    exec_run_id = f"RUN_OPT_{uuid.uuid4().hex[:8].upper()}"

    # 1. Fetch candidate packages for scope
    packages = get_all_packages_for_area(db, area_name=scope, target_types=payload.target_types)

    candidate_total_count = len(packages)
    eligible_count = sum(1 for p in packages if p.estimated_cost_inr <= payload.budget_inr)

    config_echo = {
        "run_id": exec_run_id,
        "budget_inr": payload.budget_inr,
        "algorithm": payload.algorithm,
        "strategy": payload.strategy,
        "scope": scope,
        "max_candidates": candidate_total_count,
        "generations": payload.generations if "nsga" in algo else None,
        "target_types": payload.target_types or ["all"],
        "random_seed": 42,
    }

    if not packages:
        runtime_ms = round((time.perf_counter() - start_t) * 1000.0, 1)
        return OptimizationResultResponse(
            run_id=exec_run_id,
            algorithm=payload.algorithm.upper(),
            budget_inr=payload.budget_inr,
            solutions_count=0,
            solutions=[],
            recommended_solution=None,
            candidate_count=0,
            eligible_count=0,
            selected_packages=[],
            spend_inr=0.0,
            utilization_pct=0.0,
            hotspot_cells_covered=0,
            benefit_k_m2=0.0,
            runtime_ms=runtime_ms,
            status="NO_CANDIDATES",
            reason=f"No qualifying candidate packages found for scope '{scope}' with selected intervention types.",
            config=config_echo,
        )

    # 2. Check if cheapest package exceeds budget ceiling (No silent zeros)
    cheapest_pkg_cost = min(p.estimated_cost_inr for p in packages)
    if eligible_count == 0:
        runtime_ms = round((time.perf_counter() - start_t) * 1000.0, 1)
        return OptimizationResultResponse(
            run_id=exec_run_id,
            algorithm=payload.algorithm.upper(),
            budget_inr=payload.budget_inr,
            solutions_count=0,
            solutions=[],
            recommended_solution=None,
            candidate_count=candidate_total_count,
            eligible_count=0,
            selected_packages=[],
            spend_inr=0.0,
            utilization_pct=0.0,
            hotspot_cells_covered=0,
            benefit_k_m2=0.0,
            runtime_ms=runtime_ms,
            status="CHEAPEST_EXCEEDS_BUDGET",
            reason=f"Cheapest available package (₹{cheapest_pkg_cost:,.2f}) exceeds the specified budget limit (₹{payload.budget_inr:,.2f}). Increase budget to at least ₹{cheapest_pkg_cost:,.2f} to deploy interventions.",
            config=config_echo,
        )

    # 3. Strategy comparison
    strat_comp = compare_strategies(packages, budget_inr=payload.budget_inr)

    # 4. Execute optimization algorithm
    if algo in ("nsga2", "nsga_ii", "pareto"):
        solutions = run_nsga2_optimizer(
            candidates=packages,
            budget_inr=payload.budget_inr,
            population_size=20,
            generations=payload.generations or 20,
            random_seed=42,
        )
        if not solutions:
            sol = run_exact_knapsack_optimizer(packages, budget_inr=payload.budget_inr, strategy=payload.strategy or "hotspot_first")
            solutions = [sol]
        for s in solutions:
            s.strategy_comparison = strat_comp
        rec_sol = solutions[0]
    else:
        sol = run_exact_knapsack_optimizer(
            packages=packages,
            budget_inr=payload.budget_inr,
            strategy=payload.strategy or "hotspot_first",
        )
        sol.strategy_comparison = strat_comp
        solutions = [sol]
        rec_sol = sol

    for s in solutions:
        s.run_id = exec_run_id

    # Budget curve and locality rollup from exact knapsack solution
    if algo in ("exact", "knapsack") and (payload.strategy or "hotspot_first") == "hotspot_first":
        budget_curve = rec_sol.budget_curve
    else:
        exact_a = run_exact_knapsack_optimizer(
            packages,
            budget_inr=payload.budget_inr,
            strategy="hotspot_first",
            discretization_unit_inr=max(25000.0, payload.budget_inr / 1000.0),
        )
        budget_curve = exact_a.budget_curve

    locality_rollup = rec_sol.locality_rollup or compute_locality_rollup(rec_sol.selected_packages)

    sol_responses = [SolutionResponse(**s.to_dict()) for s in solutions]
    rec_sol_response = SolutionResponse(**rec_sol.to_dict()) if rec_sol else sol_responses[0]
    runtime_ms = round((time.perf_counter() - start_t) * 1000.0, 1)

    pkgs_dicts = [p.to_dict() if hasattr(p, "to_dict") else p for p in rec_sol.selected_packages]
    status_str = "OK" if rec_sol.packages_count > 0 else "NO_CANDIDATES"
    reason_str = (
        f"Optimal municipal package portfolio selected: {rec_sol.packages_count} packages ({rec_sol.cells_count} cells) delivering {rec_sol.portfolio_thermal_benefit_c_m2:,.1f} K·m² thermal benefit with {rec_sol.budget_utilized_percent:.1f}% budget utilization."
        if rec_sol.packages_count > 0
        else "No packages could be scheduled within the budget constraint."
    )

    return OptimizationResultResponse(
        run_id=exec_run_id,
        algorithm=payload.algorithm.upper(),
        budget_inr=payload.budget_inr,
        solutions_count=len(solutions),
        solutions=sol_responses,
        recommended_solution=rec_sol_response,
        budget_curve=budget_curve,
        locality_rollup=locality_rollup,
        strategy_comparison=strat_comp,
        candidate_count=candidate_total_count,
        eligible_count=eligible_count,
        selected_packages=pkgs_dicts,
        spend_inr=round(rec_sol.total_cost_inr, 2),
        utilization_pct=round(rec_sol.budget_utilized_percent, 2),
        hotspot_cells_covered=rec_sol.chronic_hotspots_count,
        benefit_k_m2=round(rec_sol.portfolio_thermal_benefit_c_m2, 2),
        runtime_ms=runtime_ms,
        status=status_str,
        reason=reason_str,
        config=config_echo,
    )


@router.get("/cost-methodology", response_model=dict[str, Any])
def get_cost_methodology_disclosure() -> dict[str, Any]:
    """Authoritative disclosure of Stage D cost methodology, 1.3817 multiplier decomposition,
    per-type direct rates, Phase 1c differences, and indicative provenance (Gate-04)."""
    return {
        "task": "Phase 3 Task B2.2 (Cost Methodology & Indicative Rate Provenance)",
        "governing_gate": "Gate-04",
        "provenance_status": "INDICATIVE_BENCHMARKS_UNVERIFIED",
        "provenance_disclosure": (
            "All cost rates, markups, and expenditure estimates are indicative model benchmarks. "
            "Neither CPWD Delhi Schedule of Rates (DSR 2023-2024) nor SMC rate contracts are checked into the repository. "
            "Rates provide relative economic ordering for portfolio optimization; they are not tender prices or committed contractor bids."
        ),
        "multiplier_accounting": {
            "linear_baseline_multiplier": 1.3817,
            "accounting_type": "Additive line-item markups (not sequentially compounded)",
            "components": {
                "direct_base": 1.0000,
                "design_and_supervision_pct": 0.0600,
                "subtotal_direct_design": 1.0600,
                "gst_statutory_18pct_on_subtotal": 0.1908,
                "contingency_12pct_on_subtotal": 0.1272,
                "flat_setup_allowance_cool_roof": 0.0037,
                "sum_linear_capital_markup": 1.3817,
            },
            "legacy_compounding_error_note": (
                "Early draft notes incorrectly cited 1.4709x from compounding (1.06 * 1.18 * 1.12 * 1.05 = 1.4709). "
                "Production code strictly uses additive accounting."
            ),
            "production_non_linear_scaling": {
                "formula": "scaled_setup = base_setup * max(1.0, sqrt(area / ref_area))",
                "scale_dependent_multipliers": {
                    "cool_roof": "1.389x to 1.390x (A ~ 4,000 m²)",
                    "cool_pavement": "1.394x to 1.395x (A ~ 2,800 m²)",
                    "tree_canopy": "1.418x to 1.441x (A ~ 1,900 m², 42 trees)",
                    "green_roof": "1.441x (A ~ 4,100 m², design 8%, contingency 15%)",
                },
            },
        },
        "phase_1c_sample_vs_code_differences": [
            {
                "item": "Cool Pavement Direct Rate",
                "phase_1c_draft": "₹350/m² or ₹450/m² (loose citation)",
                "code_reality": "₹400/m² (₹280 materials + ₹120 labour)",
                "resolution": "Production code strictly enforces ₹400/m² in costs.py:168-169.",
            },
            {
                "item": "Tree Canopy Direct Rate",
                "phase_1c_draft": "₹1,800/tree",
                "code_reality": "₹2,000/tree (₹600 sapling + ₹1,400 labour/guard)",
                "resolution": "Production code strictly enforces ₹2,000/tree in costs.py:67-68.",
            },
            {
                "item": "Total Multiplier",
                "phase_1c_draft": "1.4709x (compounded error)",
                "code_reality": "1.3817x linear baseline / 1.389x - 1.441x scaled",
                "resolution": "Sequential compounding corrected to additive line items.",
            },
            {
                "item": "Water Tanker Allowance",
                "phase_1c_draft": "Double-counted in Capex",
                "code_reality": "₹0.00 in Capex; allocated strictly to 3-Year Maintenance Opex",
                "resolution": "Water tanker provision (~₹120/kL) correctly allocated to Opex.",
            },
        ],
        "lifecycle_horizons": {
            "capex": "Initial turnkey mobilization (Direct + Design + GST + Contingency + Scaled Setup)",
            "opex_3yr": "3-Year establishment maintenance (sapling watering, cool roof warranty recoat)",
            "opex_10yr_wlc": "10-Year Whole-Life Cost (mid-cycle recoating, arborist pruning, membrane testing)",
        },
        "typology_rates": [
            {
                "intervention_type": "tree_canopy",
                "name": "Native Tree Canopy Planting",
                "unit": "tree",
                "materials_rate_inr": 600.0,
                "labour_rate_inr": 1400.0,
                "direct_rate_inr": 2000.0,
                "base_setup_inr": 2500.0,
                "ref_area_m2": 500.0,
                "design_pct": 6.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 1500.0,
                "maint_10yr_rate_inr": 3700.0,
                "code_reference": "gis/interventions/costs.py:65-100",
            },
            {
                "intervention_type": "cool_roof",
                "name": "High-Albedo Cool Roof Coating",
                "unit": "m²",
                "materials_rate_inr": 220.0,
                "labour_rate_inr": 80.0,
                "direct_rate_inr": 300.0,
                "base_setup_inr": 5000.0,
                "ref_area_m2": 500.0,
                "design_pct": 6.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 50.0,
                "maint_10yr_rate_inr": 180.0,
                "code_reference": "gis/interventions/costs.py:105-132",
            },
            {
                "intervention_type": "green_roof",
                "name": "Extensive Green Roof",
                "unit": "m²",
                "materials_rate_inr": 2200.0,
                "labour_rate_inr": 800.0,
                "direct_rate_inr": 3000.0,
                "base_setup_inr": 15000.0,
                "ref_area_m2": 300.0,
                "design_pct": 8.0,
                "contingency_pct": 15.0,
                "maint_3yr_rate_inr": 600.0,
                "maint_10yr_rate_inr": 1800.0,
                "code_reference": "gis/interventions/costs.py:136-163",
            },
            {
                "intervention_type": "cool_pavement",
                "name": "Cool Permeable Pavers",
                "unit": "m²",
                "materials_rate_inr": 280.0,
                "labour_rate_inr": 120.0,
                "direct_rate_inr": 400.0,
                "base_setup_inr": 8000.0,
                "ref_area_m2": 500.0,
                "design_pct": 6.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 50.0,
                "maint_10yr_rate_inr": 150.0,
                "code_reference": "gis/interventions/costs.py:167-194",
            },
            {
                "intervention_type": "public_park_native_trees",
                "name": "Public Park with Native Trees",
                "unit": "m²",
                "materials_rate_inr": 350.0,
                "labour_rate_inr": 250.0,
                "direct_rate_inr": 600.0,
                "base_setup_inr": 15000.0,
                "ref_area_m2": 1000.0,
                "design_pct": 7.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 300.0,
                "maint_10yr_rate_inr": 950.0,
                "code_reference": "gis/interventions/costs.py:198-225",
            },
            {
                "intervention_type": "dense_miyawaki_plantation",
                "name": "Dense Miyawaki Afforestation",
                "unit": "m²",
                "materials_rate_inr": 630.0,
                "labour_rate_inr": 320.0,
                "direct_rate_inr": 950.0,
                "base_setup_inr": 10000.0,
                "ref_area_m2": 500.0,
                "design_pct": 6.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 400.0,
                "maint_10yr_rate_inr": 600.0,
                "code_reference": "gis/interventions/costs.py:229-257",
            },
            {
                "intervention_type": "bioswale_rain_garden",
                "name": "Bioswale & Rain Garden",
                "unit": "m²",
                "materials_rate_inr": 320.0,
                "labour_rate_inr": 180.0,
                "direct_rate_inr": 500.0,
                "base_setup_inr": 8000.0,
                "ref_area_m2": 300.0,
                "design_pct": 8.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 150.0,
                "maint_10yr_rate_inr": 450.0,
                "code_reference": "gis/interventions/costs.py:261-288",
            },
            {
                "intervention_type": "rainwater_fed_pond",
                "name": "Rainwater-Fed Retention Pond",
                "unit": "m²",
                "materials_rate_inr": 450.0,
                "labour_rate_inr": 350.0,
                "direct_rate_inr": 800.0,
                "base_setup_inr": 25000.0,
                "ref_area_m2": 500.0,
                "design_pct": 10.0,
                "contingency_pct": 15.0,
                "maint_3yr_rate_inr": 200.0,
                "maint_10yr_rate_inr": 800.0,
                "code_reference": "gis/interventions/costs.py:292-319",
            },
            {
                "intervention_type": "shaded_parking_structure",
                "name": "High-SRI Shaded Parking Canopy",
                "unit": "m²",
                "materials_rate_inr": 1400.0,
                "labour_rate_inr": 600.0,
                "direct_rate_inr": 2000.0,
                "base_setup_inr": 20000.0,
                "ref_area_m2": 400.0,
                "design_pct": 6.0,
                "contingency_pct": 10.0,
                "maint_3yr_rate_inr": 100.0,
                "maint_10yr_rate_inr": 350.0,
                "code_reference": "gis/interventions/costs.py:323-350",
            },
            {
                "intervention_type": "green_wall",
                "name": "Vertical Green Trellis Wall",
                "unit": "m²",
                "materials_rate_inr": 3200.0,
                "labour_rate_inr": 1300.0,
                "direct_rate_inr": 4500.0,
                "base_setup_inr": 12000.0,
                "ref_area_m2": 200.0,
                "design_pct": 8.0,
                "contingency_pct": 12.0,
                "maint_3yr_rate_inr": 800.0,
                "maint_10yr_rate_inr": 2400.0,
                "code_reference": "gis/interventions/costs.py:354-381",
            },
            {
                "intervention_type": "permeable_ground_cover",
                "name": "Permeable Ground Cover",
                "unit": "m²",
                "materials_rate_inr": 180.0,
                "labour_rate_inr": 120.0,
                "direct_rate_inr": 300.0,
                "base_setup_inr": 6000.0,
                "ref_area_m2": 500.0,
                "design_pct": 6.0,
                "contingency_pct": 10.0,
                "maint_3yr_rate_inr": 40.0,
                "maint_10yr_rate_inr": 120.0,
                "code_reference": "gis/interventions/costs.py:385-412",
            },
        ],
    }


@router.get("/types/availability")
def get_types_availability(
    area_name: str = "all",
    min_hpi: float = 35.0,
    db: Session = Depends(get_db),
):
    """Report availability, candidate package counts, and physical data requirements across all 10 typologies."""
    return get_type_availability(db, area_name=area_name, min_hpi=min_hpi)


@router.post("/optimize/export")
def export_optimization_csv(
    payload: OptimizeRequest,
    export_level: str = "package",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_planner_or_admin),
):
    """Export optimization results as CSV (package-level or cell-level)."""
    import csv, io
    scope = payload.scope or "all"
    packages = get_all_packages_for_area(db, area_name=scope)
    if payload.target_types:
        allowed = set(payload.target_types)
        packages = [
            p for p in packages
            if (p.intervention_type.value if hasattr(p.intervention_type, "value") else str(p.intervention_type)) in allowed
        ]

    sol = run_exact_knapsack_optimizer(packages, budget_inr=payload.budget_inr, strategy=payload.strategy or "hotspot_first")

    output = io.StringIO()
    if export_level == "cell":
        writer = csv.writer(output)
        writer.writerow([
            "candidate_id", "cell_id", "locality", "intervention_type", "cost_inr",
            "usable_area_m2", "expected_cooling_c", "baseline_hpi", "baseline_lst_c",
            "is_chronic_hotspot", "latitude", "longitude", "package_id", "cluster_id"
        ])
        for p in sol.selected_packages:
            for c in getattr(p, "cells", []):
                writer.writerow([
                    c.get("candidate_id"), c.get("cell_id"), p.locality,
                    p.intervention_type.value if hasattr(p.intervention_type, "value") else str(p.intervention_type),
                    c.get("cost_inr"), c.get("usable_area_m2"), c.get("expected_cooling_c"),
                    c.get("baseline_hpi"), c.get("baseline_lst_c"), c.get("is_chronic_hotspot"),
                    c.get("latitude"), c.get("longitude"), p.package_id, p.cluster_id
                ])
    else:
        writer = csv.writer(output)
        writer.writerow([
            "package_id", "cluster_id", "locality", "intervention_type", "cell_count",
            "cell_ids", "estimated_cost_inr", "treated_footprint_m2", "thermal_benefit_k_m2",
            "delta_t_skin_c", "delta_t_cell_c", "chronic_hotspot_cells_count"
        ])
        for p in sol.selected_packages:
            writer.writerow([
                p.package_id, p.cluster_id, p.locality,
                p.intervention_type.value if hasattr(p.intervention_type, "value") else str(p.intervention_type),
                p.cell_count, ";".join(p.cell_ids), p.estimated_cost_inr,
                p.treated_footprint_m2, p.thermal_benefit_k_m2, p.delta_t_skin_c,
                p.delta_t_cell_c, p.chronic_hotspot_cells_count
            ])

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=heatsense_optimization_{scope}_{export_level}.csv"}
    )


@router.get("/scenarios", response_model=list[dict[str, Any]])
def list_available_scenarios():
    """List reference urban heat mitigation budget scenarios for Surat Municipal Corporation with full provenance."""
    summary_path = PROJECT_ROOT / "docs" / "validation" / "scenario_summary.json"
    if not summary_path.is_file():
        logger.error("Precomputed scenario summary artifact is missing at %s", summary_path)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Precomputed scenario summary artifact is missing on server.",
        )
    try:
        with open(summary_path, "r", encoding="utf-8") as f:
            scenario_data = json.load(f)
    except json.JSONDecodeError as exc:
        logger.error("Corrupted scenario summary JSON at %s: %s", summary_path, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Precomputed scenario summary artifact is corrupted.",
        ) from exc
    except Exception as exc:
        logger.error("Failed to read scenario summary artifact at %s: %s", summary_path, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to read precomputed scenario data from server storage.",
        ) from exc

    required_tiers = ["low", "medium", "high"]
    required_fields = [
        "budget_limit",
        "total_cost",
        "treated_cells",
        "total_treated_m2",
        "pct_city_area_treated",
        "mean_dlst_treated",
        "peak_hotspot_dlst",
        "citywide_mean_dlst",
        "breakdown",
    ]

    for t in required_tiers:
        if t not in scenario_data or not isinstance(scenario_data[t], dict):
            logger.error("Precomputed scenario summary artifact is missing tier '%s'", t)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Precomputed scenario summary artifact is missing '{t}' tier calculation data.",
            )
        tier_obj = scenario_data[t]
        for field in required_fields:
            if field not in tier_obj:
                logger.error("Scenario tier '%s' missing calculation field '%s'", t, field)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Precomputed scenario summary tier '{t}' is missing calculation field '{field}'.",
                )

    try:
        artifact_bytes = summary_path.read_bytes()
        artifact_digest = hashlib.sha256(artifact_bytes).hexdigest()[:8].upper()
    except Exception:
        artifact_digest = "STATIC"

    artifact_id = f"ARTIFACT_BENCH_{artifact_digest}"
    notes = scenario_data.get("notes", {})
    low_data = scenario_data["low"]
    med_data = scenario_data["medium"]
    high_data = scenario_data["high"]

    return [
        {
            "run_id": artifact_id,
            "artifact_id": artifact_id,
            "scenario_name": "SMC Neighborhood Cool Corridors (Pilot Tier)",
            "tier": "low",
            "budget_inr": float(low_data["budget_limit"]),
            "total_cost_inr": float(low_data["total_cost"]),
            "budget_utilized_percent": round((float(low_data["total_cost"]) / float(low_data["budget_limit"])) * 100, 2),
            "target_focus": "Targeted pilot cooling for extreme chronic hotspots in vulnerable wards",
            "recommended_types": ["tree_canopy", "cool_roof"],
            "treated_cells": int(low_data["treated_cells"]),
            "total_treated_m2": float(low_data["total_treated_m2"]),
            "pct_city_area_treated": float(low_data["pct_city_area_treated"]),
            "mean_dlst_treated": low_data["mean_dlst_treated"],
            "peak_hotspot_dlst": low_data["peak_hotspot_dlst"],
            "citywide_mean_dlst": low_data["citywide_mean_dlst"],
            "breakdown": low_data["breakdown"],
            "provenance": "PRECOMPUTED_OPTIMIZER_BENCHMARK",
            "optimizer_algorithm": "BASELINE_GREEDY_KNAPSACK",
            "optimization_basis": "Derived from greedy knapsack run on Stage C HPI priority grid under physical feasibility constraints",
            "maturity_notes": notes.get("tree_maturity_state", "Evaluated at mature canopy (Year 7-10)."),
        },
        {
            "run_id": artifact_id,
            "artifact_id": artifact_id,
            "scenario_name": "SMC Smart City Phase 1: High-Priority Hotspots",
            "tier": "medium",
            "budget_inr": float(med_data["budget_limit"]),
            "total_cost_inr": float(med_data["total_cost"]),
            "budget_utilized_percent": round((float(med_data["total_cost"]) / float(med_data["budget_limit"])) * 100, 2),
            "target_focus": "Chronic hotspots and central commercial wards across core municipal zones",
            "recommended_types": ["tree_canopy", "cool_roof", "cool_pavement"],
            "treated_cells": int(med_data["treated_cells"]),
            "total_treated_m2": float(med_data["total_treated_m2"]),
            "pct_city_area_treated": float(med_data["pct_city_area_treated"]),
            "mean_dlst_treated": med_data["mean_dlst_treated"],
            "peak_hotspot_dlst": med_data["peak_hotspot_dlst"],
            "citywide_mean_dlst": med_data["citywide_mean_dlst"],
            "breakdown": med_data["breakdown"],
            "provenance": "PRECOMPUTED_OPTIMIZER_BENCHMARK",
            "optimizer_algorithm": "BASELINE_GREEDY_KNAPSACK",
            "optimization_basis": "Derived from greedy knapsack run on Stage C HPI priority grid under physical feasibility constraints",
            "maturity_notes": notes.get("tree_maturity_state", "Evaluated at mature canopy (Year 7-10)."),
        },
        {
            "run_id": artifact_id,
            "artifact_id": artifact_id,
            "scenario_name": "SMC Full Urban Heat Action Plan (UHAP 2026)",
            "tier": "high",
            "budget_inr": float(high_data["budget_limit"]),
            "total_cost_inr": float(high_data["total_cost"]),
            "budget_utilized_percent": round((float(high_data["total_cost"]) / float(high_data["budget_limit"])) * 100, 2),
            "target_focus": "Citywide comprehensive deployment across all 7 administrative zones",
            "recommended_types": ["tree_canopy", "cool_roof", "green_roof", "cool_pavement"],
            "treated_cells": int(high_data["treated_cells"]),
            "total_treated_m2": float(high_data["total_treated_m2"]),
            "pct_city_area_treated": float(high_data["pct_city_area_treated"]),
            "mean_dlst_treated": high_data["mean_dlst_treated"],
            "peak_hotspot_dlst": high_data["peak_hotspot_dlst"],
            "citywide_mean_dlst": high_data["citywide_mean_dlst"],
            "breakdown": high_data["breakdown"],
            "provenance": "PRECOMPUTED_OPTIMIZER_BENCHMARK",
            "optimizer_algorithm": "BASELINE_GREEDY_KNAPSACK",
            "optimization_basis": "Derived from greedy knapsack run on Stage C HPI priority grid under physical feasibility constraints",
            "maturity_notes": notes.get("tree_maturity_state", "Evaluated at mature canopy (Year 7-10)."),
        },
    ]


@router.post("/diminishing-returns", response_model=DiminishingReturnsResponse)
def get_diminishing_returns(
    payload: DiminishingReturnsRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_planner_or_admin),
):
    """Compute real diminishing-returns curve by executing exact optimizer across budget thresholds."""
    client_ip = get_client_ip(request)
    allowed, retry_after = diminishing_returns_rate_limiter.check_and_record(f"dim_ret_{client_ip}")
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for diminishing-returns analysis. Please wait {retry_after}s before retrying.",
            headers={"Retry-After": str(retry_after)},
        )

    exec_run_id = f"SIM_RUN_{uuid.uuid4().hex[:8].upper()}"

    budgets = payload.budgets_inr or [
        5_000_000.0,    # ₹50L
        10_000_000.0,   # ₹1Cr
        25_000_000.0,   # ₹2.5Cr
        50_000_000.0,   # ₹5Cr
        75_000_000.0,   # ₹7.5Cr
        100_000_000.0,  # ₹10Cr
    ]
    budgets = sorted(budgets)

    # Dynamically scale candidate pool query limit to avoid artificial flatlining for large budget tiers
    max_b = max(budgets) if budgets else 100_000_000.0
    # Scaled up to 1000 candidates to support ₹10 Cr+ budgets without premature in-memory candidate starvation
    effective_candidate_limit = max(payload.max_candidates, min(1000, int(max_b / 120_000)))

    query = (
        select(StageCHeatPriorityScore, StageCGridCell)
        .join(StageCGridCell, StageCHeatPriorityScore.pixel_id == StageCGridCell.pixel_id)
        .where(StageCHeatPriorityScore.heat_priority_score >= 35.0)
        .order_by(StageCHeatPriorityScore.heat_priority_score.desc())
        .limit(effective_candidate_limit)
    )
    rows = db.execute(query).all()
    if not rows:
        logger.info("No candidate grid cells with heat priority score >= 35.0 found; executing knapsack optimizer over empty candidate pool.")

    try:
        target_types = (
            [InterventionType(t) for t in payload.target_types]
            if payload.target_types
            else [InterventionType.TREE_CANOPY, InterventionType.COOL_ROOF, InterventionType.COOL_PAVEMENT]
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid intervention type in target_types: {exc}",
        ) from exc

    pool: list[InterventionCandidate] = []
    for score_obj, cell_obj in rows:
        raw_score = score_obj.heat_priority_score
        hpi_val = (raw_score / 100.0) if raw_score is not None else 0.5
        lst_val = 38.0 + (hpi_val * 8.0)
        is_chr = score_obj.is_chronic_hotspot
        zone_val = cell_obj.nearest_osm_place_name or "Central Zone"

        for itype in target_types:
            cand = generate_candidate_for_cell(
                row=cell_obj.row_idx,
                col=cell_obj.col_idx,
                cell_id=f"R{cell_obj.row_idx:03d}_C{cell_obj.col_idx:03d}",
                intervention_type=itype,
                baseline_hpi=hpi_val,
                baseline_lst_c=lst_val,
                is_chronic_hotspot=is_chr,
                administrative_zone=zone_val,
                usable_area_m2=1500.0,
                tree_count=45,
                is_inside_smc=cell_obj.is_centroid_inside,
            )
            if cand.feasibility_status == FeasibilityStatus.FEASIBLE:
                pool.append(cand)

    curve_points: list[DiminishingReturnsPoint] = []
    prev_cost = 0.0
    prev_benefit = 0.0
    prev_mean_c = 0.0

    for b in budgets:
        sol = run_exact_knapsack_optimizer(
            packages=pool,
            budget_inr=b,
            strategy="cost_effective",
            enforce_cell_exclusivity=True,
        )
        trees = sum(c.tree_count for c in sol.selected_candidates)
        cool_roof = sum(c.usable_area_m2 for c in sol.selected_candidates if c.intervention_type == InterventionType.COOL_ROOF)
        cool_paver = sum(c.usable_area_m2 for c in sol.selected_candidates if c.intervention_type == InterventionType.COOL_PAVEMENT)
        green_roof = sum(c.usable_area_m2 for c in sol.selected_candidates if c.intervention_type == InterventionType.GREEN_ROOF)

        cost_diff = sol.total_cost_inr - prev_cost
        benefit_diff = sol.heat_priority_weighted_benefit_c_m2 - prev_benefit
        cooling_diff = abs(sol.mean_local_cooling_c) - abs(prev_mean_c)
        marginal_ratio = (benefit_diff / cost_diff) if cost_diff > 0 else 0.0
        marginal_cr = (cooling_diff / (cost_diff / 10_000_000.0)) if cost_diff > 0 else 0.0
        util_pct = round((sol.total_cost_inr / b) * 100.0, 2) if b > 0 else 0.0

        curve_points.append(
            DiminishingReturnsPoint(
                budget_inr=b,
                total_cost_inr=round(sol.total_cost_inr, 2),
                budget_utilization_percent=util_pct,
                treated_cells_count=sol.interventions_count,
                treated_area_m2=round(sol.treated_area_m2, 2),
                mean_local_cooling_c=round(sol.mean_local_cooling_c, 3),
                citywide_cooling_c=round(sol.citywide_cooling_c, 6),
                heat_priority_weighted_benefit_c_m2=round(sol.heat_priority_weighted_benefit_c_m2, 2),
                marginal_benefit_per_inr=round(marginal_ratio, 6),
                marginal_cooling_per_cr_inr=round(marginal_cr, 4),
                chronic_hotspots_count=sol.chronic_hotspots_count,
                trees_count=trees,
                cool_roof_m2=round(cool_roof, 2),
                cool_paver_m2=round(cool_paver, 2),
                green_roof_m2=round(green_roof, 2),
            )
        )
        prev_cost = sol.total_cost_inr
        prev_benefit = sol.heat_priority_weighted_benefit_c_m2
        prev_mean_c = sol.mean_local_cooling_c

    # Determine if in-memory candidate pool was exhausted by the highest budget
    pool_exhausted = len(pool) > 0 and len(sol.selected_candidates) >= len(pool)

    status_label = "ZERO_ELIGIBLE_CANDIDATES" if not pool else "OPTIMAL_FRONTIER_COMPUTED"
    summary_msg = (
        "Zero eligible candidate cells found meeting priority threshold (HPI >= 35.0) and typology feasibility constraints."
        if not pool
        else f"Optimization evaluated {len(pool)} feasible candidates across {len(budgets)} budget tiers."
    )

    return DiminishingReturnsResponse(
        run_id=exec_run_id,
        algorithm="EXACT_01_KNAPSACK",
        curve_points=curve_points,
        parameters={
            "max_candidates": payload.max_candidates,
            "effective_candidate_limit": effective_candidate_limit,
            "candidate_pool_size": len(pool),
            "candidate_pool_exhausted": pool_exhausted,
            "target_types": [t.value for t in target_types],
            "enforce_cell_exclusivity": True,
            "domain_area_m2": 461630791.0,
            "status": status_label,
        },
        summary={
            "status": status_label,
            "candidate_pool_size": len(pool),
            "message": summary_msg,
            "pool_exhausted": pool_exhausted,
        },
    )



# ---------------------------------------------------------------------------
# Phase 6 Dynamic World Land Cover Endpoints
# ---------------------------------------------------------------------------

class DynamicWorldProbabilities(BaseModel):
    water: float | None = None
    trees: float | None = None
    grass: float | None = None
    flooded_vegetation: float | None = None
    crops: float | None = None
    shrub_and_scrub: float | None = None
    built: float | None = None
    bare: float | None = None
    snow_and_ice: float | None = None


class LandCoverSuitabilityResponse(BaseModel):
    rule_fired: str
    suitable_interventions: list[str]
    screened_out_interventions: list[str]
    screening_status: str
    screening_reason: str
    feasibility_prerequisite: str
    scientific_notice: str
    data_confidence: str
    thresholds_applied: dict[str, float]


class CellLandCoverResponse(BaseModel):
    cell_id: str
    season: str
    year: int
    start_date: str
    end_date: str
    probabilities: DynamicWorldProbabilities
    proportions: DynamicWorldProbabilities
    valid_observation_count: int
    top_class: str | None
    confidence: float | None
    margin: float | None
    entropy: float | None
    status: str
    suitability: LandCoverSuitabilityResponse | None = None
    attribution: str
    citation: str
    license: str
    source_dataset: str
    pipeline_version: str


class LandCoverSummaryResponse(BaseModel):
    season: str
    year: int
    total_cells_recorded: int
    cells_sufficient: int
    cells_insufficient: int
    cells_no_observations: int
    class_distribution: dict[str, int]
    mean_probabilities: dict[str, float]
    mean_confidence: float | None
    mean_entropy: float | None
    attribution: str
    citation: str
    license: str
    pipeline_version: str


class LandCoverGridItem(BaseModel):
    cell_id: str
    top_class: str | None
    confidence: float | None
    entropy: float | None
    mean_built: float | None
    mean_trees: float | None
    mean_bare: float | None
    mean_grass: float | None
    mean_crops: float | None
    mean_water: float | None


@router.get("/landcover/summary", response_model=LandCoverSummaryResponse)
def get_landcover_summary(
    season: str = "summer",
    year: int = 2024,
    db: Session = Depends(get_db),
):
    """
    Retrieve citywide seasonal Dynamic World land-cover summary diagnostics and class distribution.
    """
    rows = (
        db.query(StageDDynamicWorldLandCover)
        .filter(
            StageDDynamicWorldLandCover.season == season,
            StageDDynamicWorldLandCover.year == year,
        )
        .all()
    )

    total = len(rows)
    cnt_suff = sum(1 for r in rows if r.status == "SUFFICIENT")
    cnt_insuff = sum(1 for r in rows if r.status == "INSUFFICIENT_OBSERVATIONS")
    cnt_no_obs = sum(1 for r in rows if r.status == "NO_OBSERVATIONS")

    dist: dict[str, int] = {}
    prob_sums: dict[str, float] = {c: 0.0 for c in DW_CLASSES}
    valid_probs_cnt: dict[str, int] = {c: 0 for c in DW_CLASSES}
    conf_sum = 0.0
    conf_cnt = 0
    entropy_sum = 0.0
    entropy_cnt = 0

    for r in rows:
        if r.top_class:
            dist[r.top_class] = dist.get(r.top_class, 0) + 1
        if r.confidence is not None:
            conf_sum += r.confidence
            conf_cnt += 1
        if r.entropy is not None:
            entropy_sum += r.entropy
            entropy_cnt += 1

        for c in DW_CLASSES:
            val = getattr(r, f"mean_{c}", None)
            if val is not None:
                prob_sums[c] += val
                valid_probs_cnt[c] += 1

    mean_probs = {
        c: round(prob_sums[c] / valid_probs_cnt[c], 4) if valid_probs_cnt[c] > 0 else 0.0
        for c in DW_CLASSES
    }

    return LandCoverSummaryResponse(
        season=season,
        year=year,
        total_cells_recorded=total,
        cells_sufficient=cnt_suff,
        cells_insufficient=cnt_insuff,
        cells_no_observations=cnt_no_obs,
        class_distribution=dist,
        mean_probabilities=mean_probs,
        mean_confidence=round(conf_sum / conf_cnt, 4) if conf_cnt > 0 else None,
        mean_entropy=round(entropy_sum / entropy_cnt, 4) if entropy_cnt > 0 else None,
        attribution=ATTRIBUTION_TEXT,
        citation=CITATION_TEXT,
        license=LICENSE_TEXT,
        pipeline_version=PIPELINE_VERSION,
    )


@router.get("/landcover/grid", response_model=list[LandCoverGridItem])
def get_landcover_grid(
    season: str = "summer",
    year: int = 2024,
    limit: int = 2000,
    db: Session = Depends(get_db),
):
    """
    Retrieve lightweight grid land-cover predictions for map visualization.
    """
    rows = (
        db.query(StageDDynamicWorldLandCover)
        .filter(
            StageDDynamicWorldLandCover.season == season,
            StageDDynamicWorldLandCover.year == year,
        )
        .limit(limit)
        .all()
    )

    return [
        LandCoverGridItem(
            cell_id=r.cell_id,
            top_class=r.top_class,
            confidence=r.confidence,
            entropy=r.entropy,
            mean_built=r.mean_built,
            mean_trees=r.mean_trees,
            mean_bare=r.mean_bare,
            mean_grass=r.mean_grass,
            mean_crops=r.mean_crops,
            mean_water=r.mean_water,
        )
        for r in rows
    ]


@router.get("/landcover/{cell_id}", response_model=CellLandCoverResponse)
def get_cell_landcover(
    cell_id: str,
    season: str = "summer",
    year: int = 2024,
    db: Session = Depends(get_db),
):
    """
    Retrieve detailed seasonal Dynamic World probabilities, hard proportions, and suitability assessment for a cell.
    """
    rec = fetch_cell_landcover(cell_id=cell_id, season=season, year=year, db=db)
    if not rec:
        raise HTTPException(
            status_code=404,
            detail=f"No Dynamic World land cover record found for cell '{cell_id}' in season '{season}' {year}.",
        )

    probs = DynamicWorldProbabilities(
        water=rec["mean_water"],
        trees=rec["mean_trees"],
        grass=rec["mean_grass"],
        flooded_vegetation=rec["mean_flooded_vegetation"],
        crops=rec["mean_crops"],
        shrub_and_scrub=rec["mean_shrub_and_scrub"],
        built=rec["mean_built"],
        bare=rec["mean_bare"],
        snow_and_ice=rec["mean_snow_and_ice"],
    )

    props = DynamicWorldProbabilities(
        water=rec["prop_water"],
        trees=rec["prop_trees"],
        grass=rec["prop_grass"],
        flooded_vegetation=rec["prop_flooded_vegetation"],
        crops=rec["prop_crops"],
        shrub_and_scrub=rec["prop_shrub_and_scrub"],
        built=rec["prop_built"],
        bare=rec["prop_bare"],
        snow_and_ice=rec["prop_snow_and_ice"],
    )

    suit_eval = evaluate_landcover_suitability(dw_record=rec, cell_id=cell_id)
    suit_resp = LandCoverSuitabilityResponse(
        rule_fired=suit_eval.rule_fired,
        suitable_interventions=[i.value for i in suit_eval.suitable_interventions],
        screened_out_interventions=[i.value for i in suit_eval.screened_out_interventions],
        screening_status=suit_eval.screening_status,
        screening_reason=suit_eval.screening_reason,
        feasibility_prerequisite=suit_eval.feasibility_prerequisite,
        scientific_notice=suit_eval.scientific_notice,
        data_confidence=suit_eval.data_confidence,
        thresholds_applied=suit_eval.thresholds_applied,
    )

    return CellLandCoverResponse(
        cell_id=cell_id,
        season=season,
        year=year,
        start_date=rec["start_date"],
        end_date=rec["end_date"],
        probabilities=probs,
        proportions=props,
        valid_observation_count=rec["valid_observation_count"],
        top_class=rec["top_class"],
        confidence=rec["confidence"],
        margin=rec["margin"],
        entropy=rec["entropy"],
        status=rec["status"],
        suitability=suit_resp,
        attribution=ATTRIBUTION_TEXT,
        citation=CITATION_TEXT,
        license=LICENSE_TEXT,
        source_dataset=rec["source_dataset"],
        pipeline_version=rec["pipeline_version"],
    )
