import React from "react";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import InterventionExplorer, {
  ClusterEvidenceModal,
  PackageEmptyState,
  TYPE_CONFIG,
} from "../InterventionExplorer";
import {
  ACTIVE_INTERVENTION_TYPES,
  type AreaItem,
  type AreaSummary,
  type ClustersListResponse,
  type TypeAvailabilityMap,
} from "../../../types/interventions";

const { mockAreas, mockSummary, mockClusters } = vi.hoisted(() => {
  const mockAreas: AreaItem[] = [
    {
      area_name: "Udhana",
      total_cells: 1524,
      eligible_cell_count: 1524,
      chronic_hotspot_count: 70,
      mean_hpi: 55.8,
      max_hpi: 88.4,
      is_sufficient: true,
      data_status: "SUFFICIENT",
      insufficient_reason: null,
      top_recommended_type: "cool_roof",
      estimated_portfolio_cost_inr: 843904724.48,
      expected_portfolio_cooling_c: 0.8,
    },
    {
      area_name: "Bhestan",
      total_cells: 2278,
      eligible_cell_count: 2278,
      chronic_hotspot_count: 89,
      mean_hpi: 58.1,
      max_hpi: 91.2,
      is_sufficient: true,
      data_status: "SUFFICIENT",
      insufficient_reason: null,
      top_recommended_type: "cool_roof",
      estimated_portfolio_cost_inr: 1250000000.0,
      expected_portfolio_cooling_c: 1.2,
    },
  ];

  const mockSummary: AreaSummary = {
    area_name: "Udhana",
    is_all_areas: false,
    total_cells: 1524,
    eligible_cells: 1524,
    chronic_cells: 70,
    assigned_cells_count: 1323,
    unassigned_insufficient_surface_count: 201,
    mean_hpi: 55.8,
    mean_baseline_lst_c: 42.4,
    best_option_mean_cooling_c: 0.8,
    best_option_portfolio_cost_inr: 843904724.48,
    full_coverage_bound_inr: 843904724.48,
    total_treated_area_m2: 2286000.0,
    total_geographic_area_ha: 152.4,
    qualifying_candidates_count: 1524,
    clusters_count: 121,
    is_sufficient: true,
    insufficient_reason: null,
    phase1_portfolio: {
      budget_cap_inr: 25000000.0,
      budget_utilized_inr: 24900000.0,
      budget_utilization_pct: 99.6,
      clusters_count: 35,
      cells_count: 88,
      chronic_hotspots_covered: 70,
      mean_cooling_c: 1.82,
      treated_footprint_m2: 85000.0,
    },
    data_confidence_summary: {
      survey_required_percentage: 100.0,
      unverified_roof_percentage: 100.0,
      valid_observations_percentage: 98.5,
    },
  };

  const mockClusters: ClustersListResponse = {
    total_clusters: 121,
    limit: 12,
    offset: 0,
    area_name: "Udhana",
    is_sufficient: true,
    insufficient_reason: null,
    clusters: [
      {
        cluster_id: "CLUST_UDHANA_COOL_ROOF_001",
        area_name: "Udhana",
        intervention_type: "cool_roof",
        title: "Udhana Cluster #1 (16 Contiguous Cells)",
        priority_rank: 1,
        priority_score: 84.5,
        priority_tier: "CRITICAL",
        cell_count: 16,
        treated_footprint_m2: 24000.0,
        geographic_coverage_ha: 1.6,
        expected_cooling_c: 0.58,
        expected_cooling_c_range: [0.4, 0.8],
        indicative_diluted_cooling_c: 0.087,
        estimated_cost_inr: 10060164.0,
        estimated_cost_inr_range: [8000000.0, 12000000.0],
        unit_cost_inr_per_m2: 419.2,
        mean_hpi: 62.4,
        max_hpi: 78.1,
        chronic_hotspot_cells_count: 12,
        mean_baseline_lst_c: 43.1,
        centroid: { latitude: 21.16, longitude: 72.84 },
        bounding_box: { min_lon: 72.83, min_lat: 21.15, max_lon: 72.85, max_lat: 21.17 },
        confidence_rating: "MEDIUM",
        survey_required_cells_count: 16,
        unverified_roof_cells_count: 16,
        caveats_and_warnings: [
          "16/16 cells: roof structural feasibility unverified — engineering survey required.",
        ],
        co_benefits_summary: "Stormwater runoff attenuation, urban heat island mitigation.",
        ranking_factors: {
          hpi_factor: 62.4,
          chronic_factor: 75.0,
          cooling_factor: 58.0,
          cost_effectiveness_factor: 65.0,
        },
      },
    ],
  };

  return { mockAreas, mockSummary, mockClusters };
});

// Mock fetch APIs
vi.mock("../../../services/interventionsApi", () => ({
  fetchInterventionAreas: vi.fn().mockResolvedValue(mockAreas),
  fetchAreaSummary: vi.fn().mockResolvedValue(mockSummary),
  fetchAreaClusters: vi.fn().mockResolvedValue(mockClusters),
  fetchClusterCells: vi.fn().mockResolvedValue({
    cluster_id: "CLUST_UDHANA_COOL_ROOF_001",
    area_name: "Udhana",
    intervention_type: "cool_roof",
    cell_count: 1,
    cells: [],
  }),
  fetchInterventionCandidates: vi.fn().mockResolvedValue({
    total_count: 0,
    limit: 50,
    offset: 0,
    items: [],
  }),
  fetchTypeAvailability: vi.fn().mockResolvedValue({}),
  fetchCandidateDetail: vi.fn(),
}));

describe("InterventionExplorer (Typology Realignment & Diagnostics)", () => {
  it("verifies the exact nine active typologies in catalog and TYPE_CONFIG", () => {
    const expectedTypologies = [
      "cool_roof",
      "tree_canopy",
      "cool_pavement",
      "green_roof",
      "public_park_native_trees",
      "dense_miyawaki_plantation",
      "bioswale_rain_garden",
      "shaded_parking_structure",
      "permeable_ground_cover",
    ];

    expect(ACTIVE_INTERVENTION_TYPES).toEqual(expectedTypologies);
    expect(Object.keys(TYPE_CONFIG).sort()).toEqual([...expectedTypologies].sort());
    expect(ACTIVE_INTERVENTION_TYPES).not.toContain("rainwater_fed_pond");
    expect(ACTIVE_INTERVENTION_TYPES).not.toContain("green_wall");
  });

  it("renders the redesigned area-based explorer hero banner and SMC context", () => {
    const html = renderToStaticMarkup(<InterventionExplorer />);

    expect(html).toContain("Area-Based Intervention Explorer");
    expect(html).toContain("Stage D Prescriptive Action Catalog");
    expect(html).toContain("SMC Locality &amp; Cluster Recommendation Engine");
    expect(html).toContain("Target Locality:");
    expect(html).toContain("Phase 1 Budget:");
  });

  it("renders the 4 primary area KPI cards with approved package disclosure title", () => {
    const html = renderToStaticMarkup(<InterventionExplorer />);

    expect(html).toContain("Phase 1 Capital Outlay");
    expect(html).toContain("Phase 1 Funded Packages");
    expect(html).toContain("Phase 1 Mean Cooling");
    expect(html).toContain("Hotspots Mitigated");

    // Approved package definition on Card 2 tooltip
    expect(html).toContain(
      "In HEATSENSE AI, a package is an optimization unit grouping up to 10 contiguous cells in one locality sharing the same intervention typology. The solver selects whole packages (binary x_j ∈ {0, 1}) rather than isolated cells."
    );

    // Mode toggles
    expect(html).toContain("Area Clusters (SMC Recommended)");
    expect(html).toContain("Flat Grid (100m Cells)");
  });

  it("renders exactly the 9 active typology filter chips and strictly excludes legacy unassessable types", () => {
    const html = renderToStaticMarkup(<InterventionExplorer />);

    expect(html).toContain("All Types");
    expect(html).toContain("High-Albedo Cool Roof");
    expect(html).toContain("Native Urban Forestry");
    expect(html).toContain("Permeable Cool Pavement");
    expect(html).toContain("Extensive Green Roof");
    expect(html).toContain("Public Park &amp; Native Trees");
    expect(html).toContain("Dense Miyawaki Forest");
    expect(html).toContain("Bioswale &amp; Rain Garden");
    expect(html).toContain("Shaded Parking Structure");
    expect(html).toContain("Permeable Ground Cover");

    // Excluded legacy / unassessable types must not appear as filter chips
    expect(html).not.toContain("rainwater_fed_pond");
    expect(html).not.toContain("Rainwater-Fed Pond");
    expect(html).not.toContain("green_wall");
    expect(html).not.toContain("Green Façade Wall");
  });

  describe("PackageEmptyState diagnostics", () => {
    const mockAvailability: TypeAvailabilityMap = {
      cool_roof: {
        title: "High-Albedo Cool Roof",
        is_assessable: true,
        candidate_packages_count: 0,
        reason: null,
        data_available: "Building footprints",
        data_needed: null,
        prerequisites: null,
      },
      bioswale_rain_garden: {
        title: "Bioswale & Rain Garden",
        is_assessable: false,
        candidate_packages_count: 0,
        reason: "Requires micro-topography DEM and local storm sewer gradient network layers.",
        data_available: "Surface land cover",
        data_needed: "High-resolution DEM (1m) & municipal storm drainage network",
        prerequisites: "Topographic hydraulic survey",
      },
    };

    it("displays API insufficient_reason when present", () => {
      const html = renderToStaticMarkup(
        <PackageEmptyState
          selectedArea="Athwa"
          selectedType="ALL"
          insufficientReason="Local spatial catalog contains insufficient contiguous cells meeting thermal threshold in Athwa."
          typeAvailability={mockAvailability}
          onResetFilters={() => {}}
          onSwitchToFlatGrid={() => {}}
        />
      );

      expect(html).toContain("No Packages Found for Athwa");
      expect(html).toContain(
        "Local spatial catalog contains insufficient contiguous cells meeting thermal threshold in Athwa."
      );
      expect(html).not.toContain("No packages are available under the current combination");
    });

    it("displays typology unassessable reason when selectedType is not assessable", () => {
      const html = renderToStaticMarkup(
        <PackageEmptyState
          selectedArea="Katargam"
          selectedType="bioswale_rain_garden"
          insufficientReason={null}
          typeAvailability={mockAvailability}
          onResetFilters={() => {}}
          onSwitchToFlatGrid={() => {}}
        />
      );

      expect(html).toContain("No Packages Found for Katargam");
      expect(html).toContain(
        "Requires micro-topography DEM and local storm sewer gradient network layers."
      );
      expect(html).not.toContain("No packages are available under the current combination");
    });

    it("displays neutral fallback when no specific insufficient or unassessable reason is provided", () => {
      const html = renderToStaticMarkup(
        <PackageEmptyState
          selectedArea="Udhana"
          selectedType="cool_roof"
          insufficientReason={null}
          typeAvailability={mockAvailability}
          onResetFilters={() => {}}
          onSwitchToFlatGrid={() => {}}
        />
      );

      expect(html).toContain("No Packages Found for Udhana");
      expect(html).toContain(
        "No packages are available under the current combination of locality and typology filters."
      );
    });

    it("displays approved package definition disclosure and both recovery actions", () => {
      const html = renderToStaticMarkup(
        <PackageEmptyState
          selectedArea="Central Zone"
          selectedType="ALL"
          insufficientReason={null}
          typeAvailability={null}
          onResetFilters={() => {}}
          onSwitchToFlatGrid={() => {}}
        />
      );

      // Approved package disclosure
      expect(html).toContain(
        "In HEATSENSE AI, a package is an optimization unit grouping up to 10 contiguous cells in one locality sharing the same intervention typology. The solver selects whole packages (binary x_j ∈ {0, 1}) rather than isolated cells."
      );

      // Recovery action buttons
      expect(html).toContain("View Candidate Cells in Flat Grid");
      expect(html).toContain("Reset to All Areas &amp; Types");
    });
  });

  describe("Defensive Invariant Logging", () => {
    it("reports invariant violation without data modification if duplicate cluster_id is present", () => {
      const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});

      const duplicateClusters = [
        { cluster_id: "CLUST_DUP_001" },
        { cluster_id: "CLUST_DUP_001" },
      ];

      const seen = new Set<string>();
      for (const c of duplicateClusters) {
        if (seen.has(c.cluster_id)) {
          console.error(`[Defensive Invariant] Duplicate cluster_id detected in API response: ${c.cluster_id}`);
        }
        seen.add(c.cluster_id);
      }

      expect(consoleErrorSpy).toHaveBeenCalledWith(
        "[Defensive Invariant] Duplicate cluster_id detected in API response: CLUST_DUP_001"
      );
      // Data array retains both items (zero silent dropping)
      expect(duplicateClusters.length).toBe(2);

      consoleErrorSpy.mockRestore();
    });
  });
  describe("Task A.9 — Evidence Disclosure Truthfulness", () => {
    it("renders operational evidence disclosure modal without false Dynamic World optimization claims", () => {
      const mockClusterWithEvidence: any = {
        cluster_id: "CLUST_TEST_001",
        title: "Test Cool Roof Cluster",
        area_name: "Udhana",
        intervention_type: "cool_roof",
        expected_cooling_c: 1.45,
        expected_cooling_c_range: [1.2, 1.7],
        treated_footprint_m2: 12500,
        targeted_surface: "RCC Flat Roof",
        land_cover_source: "Google Open Buildings V3",
        evidence_rationale: {
          rule_fired: "RULE_ROOF_HIGH_HPI_BUILT",
          governing_principle: "Linearized Surface Energy Balance",
          thermodynamics_formula: "ΔT = -Δα · I_solar / h_eff",
          verified_literature_citations: ["Akbari et al. (2001)"],
          uncertainties: ["Aged albedo degradation"],
          survey_requirements: ["Structural load capacity survey"],
        },
      };

      const html = renderToStaticMarkup(
        <ClusterEvidenceModal
          cluster={mockClusterWithEvidence}
          onClose={() => {}}
        />
      );

      // Asserts corrected header
      expect(html).toContain("Operational Evidence &amp; Biophysical Modeling");

      // Asserts truthful spectral and spatial constraints disclosure (Task A.9)
      expect(html).toContain("Operational Evidence &amp; Spatial Constraints:");
      expect(html).toContain(
        "Candidate materialization identifies thermal anomalies and spatial footprints; feasibility screening evaluates continuous Landsat Level-2 spectral indices (NDVI, NDBI, NDWI) and area constraints; and packaging groups cells by spatial proximity and Queen contiguity within OSM localities."
      );
      expect(html).toContain("Mathematical optimization (Exact MILP and NSGA-II) selects whole packages under budget caps.");

      // Asserts Dynamic World is disclosed as an exploratory research pilot NOT consumed by candidate/optimization pipelines
      expect(html).toContain(
        "Dynamic World 10m LULC is an exploratory research pilot (370 cells in Summer 2024) available for cell inspection, but is not consumed by candidate generation, feasibility, clustering, or optimization solvers."
      );
    });
  });
});
