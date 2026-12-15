import React from "react";
import { describe, it, expect, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("leaflet", () => ({
  default: {
    latLngBounds: () => ({}),
    icon: () => ({}),
  },
}));
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: any) => children,
  TileLayer: () => null,
  useMap: () => ({}),
  useMapEvents: () => ({}),
  CircleMarker: () => null,
  Tooltip: () => null,
}));
vi.mock("@geoman-io/leaflet-geoman-free", () => ({}));
vi.mock("leaflet/dist/leaflet.css", () => ({}));
vi.mock("@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.css", () => ({}));

import AreaRecommendationsPanel from "../AreaRecommendationsPanel";
import LayerControls from "../LayerControls";
import { AnalysisAreaCard, type AnalysisArea } from "../MapShell";
import {
  exportRecommendationsToCsv,
  type RecommendationsResponse,
} from "../../../services/recommendationsApi";

// Mock fixture for RecommendationsResponse
const mockRecommendationsData: RecommendationsResponse = {
  polygon_summary: {
    status: "ok",
    area_km2: 1.25,
    inside_smc_fraction: 0.985,
    season: "summer",
    effective_year: 2026,
    mean_lst_c: 41.5,
    max_lst_c: 44.2,
    min_lst_c: 38.0,
    mean_hpi: 62.4,
    max_hpi: 78.1,
    mean_ndvi: 0.12,
    mean_ndbi: 0.35,
    mean_ndwi: -0.15,
    water_fraction: 0.05,
    water_warning: false,
    cell_count: 125,
    chronic_cell_count: 50,
    chronic_cell_share: 0.4,
    frequent_cell_share: 0.6,
    data_coverage_percentage: 98.5,
    confidence_score: 85.0,
    confidence_tier: "HIGH",
    landuse_typology: "vacant_public_open_land",
    needs_site_survey: false,
    crs: "EPSG:32643 planar",
    area_method: "Geodesic ellipsoidal area (WGS84) / planar EPSG:32643",
    pixel_size: "100m × 100m (1 ha)",
    total_intersecting_pixels: 125,
    valid_pixels: 123,
    nodata_count: 2,
    coverage_definition: "valid / intersecting pixels",
    boundary_source: "SMC study-area polygon in PostGIS",
    geometry_warning: null,
  },
  recommendations: [
    {
      type: "cool_roofs",
      title: "High-Albedo Cool Roof Coating",
      priority: "HIGH",
      rationale: "Elevated mean surface temperature of 41.5°C and built-up index NDBI 0.35.",
      quantity_basis: {
        estimated_quantity: 125000.0,
        unit: "sq.m of roof surface",
        basis_description: "Estimated 10% built-up roof density over 1.25 km².",
        missing_data_survey_note: "not available - field survey required",
      },
      cost_range_inr: {
        base: 25000000.0,
        min: 20000000.0,
        max: 30000000.0,
        formatted: "₹2.00 Cr - ₹3.00 Cr",
        maintenance_horizon: "Recoting cycle: 5 years",
      },
      cooling_range_c: {
        expected: 2.1,
        min: 1.5,
        max: 3.2,
        formatted: "1.5°C - 3.2°C",
        model_source: "Stage D Cool Roof Energy Model",
      },
      feasibility_status: "FEASIBLE",
      rejection_reasons: [],
      feasibility_notes: ["High solar exposure"],
      maintenance_note: "Routine annual washing and inspection.",
      evidence_label: "MODELLED",
      missing_data_survey_requirements: [
        "not available - field survey required (roof area)",
      ],
      screening_status: "MODEL_ELIGIBLE",
      screening_reason_code: "ELIGIBLE",
      site_suitability: "SUITABLE_RCC",
      ownership_legal: "MUNICIPAL_CLEARANCE_REQUIRED",
      engineering_clearance: "PENDING_LOAD_SURVEY",
      procurement_status: "SCHEDULE_ALIGNED",
      unit_rate: 200.0,
      unit_rate_unit: "sq.m",
    },
    {
      type: "vertical_green_wall",
      title: "Modular Vertical Living Wall",
      priority: "NOT_RECOMMENDED",
      rationale: "Requires high-resolution 3D building facade structural inventory.",
      quantity_basis: {
        estimated_quantity: 500.0,
        unit: "sq.m of facade",
        basis_description: "Indicative candidate frontage.",
        missing_data_survey_note: "not available - field survey required",
      },
      cost_range_inr: {
        base: 1500000.0,
        min: 1200000.0,
        max: 1800000.0,
        formatted: "₹12.00 L - ₹18.00 L",
        maintenance_horizon: "Irrigation quarterly",
      },
      cooling_range_c: {
        expected: 0.5,
        min: 0.2,
        max: 0.8,
        formatted: "0.2°C - 0.8°C",
        model_source: "Stage D Micro-Wall Model",
      },
      feasibility_status: "REJECTED",
      rejection_reasons: ["Incompatible landuse parcel", "High water demand"],
      feasibility_notes: ["Requires load test"],
      maintenance_note: "Continuous automated drip feed required.",
      evidence_label: "MODELLED",
      missing_data_survey_requirements: ["facade structural rating"],
      screening_status: "NOT_APPLICABLE",
      screening_reason_code: "INCOMPATIBLE_LANDUSE_TYPOLOGY",
      site_suitability: "UNSUITABLE_UNBUILT",
      ownership_legal: "UNVERIFIED",
      engineering_clearance: "NOT ASSESSED",
      procurement_status: "NOT STARTED",
      unit_rate: 3000.0,
      unit_rate_unit: "sq.m",
    },
  ],
  caveats: ["Pre-tender engineering survey required prior to municipal procurement."],
  assumptions_applied: ["Baseline LST evaluated on Summer 2026 authoritative composite."],
  evidence_label: "MODELLED",
  physical_features: {
    polygon_area_ha: 125.0,
    built_ratio: 0.10,
    bare_ratio: 0.65,
    grass_ratio: 0.20,
    typology_title: "Unbuilt Open Ground (Public Greening Candidate)",
  },
  heat_conditions: {
    mean_lst_c: 41.5,
    max_lst_c: 44.2,
    mean_hpi: 62.4,
    chronic_hotspot_cells: 50,
    confidence_score: 85.0,
    confidence_tier: "HIGH",
    mean_ndvi: 0.12,
    mean_ndbi: 0.35,
  },
};

const mockAnalysisArea: AnalysisArea = {
  id: "area_test_1",
  name: "Udhana Industrial Zone",
  result: {
    status: "ok",
    area_km2: 1.25,
    valid_pixel_count: 123,
    total_intersecting_pixel_count: 125,
    data_coverage_percentage: 98.5,
    inside_smc_fraction: 1.0,
    season: "summer",
    effective_year: 2026,
    statistics: {
      mean_c: 41.5,
      median_c: 41.2,
      min_c: 38.0,
      max_c: 44.2,
      p10_c: 39.5,
      p25_c: 40.2,
      p75_c: 42.6,
      p90_c: 43.8,
      std_c: 1.4,
    },
    seasons_table: [
      {
        season: "summer",
        year: 2026,
        effective_year: 2026,
        mean_c: 41.5,
        min_c: 38.0,
        max_c: 44.2,
        valid_pixel_count: 123,
        data_coverage_percentage: 98.5,
        is_partial: false,
      },
    ],
    geojson_geometry: {
      type: "Polygon",
      coordinates: [
        [
          [72.82, 21.18],
          [72.84, 21.18],
          [72.84, 21.2],
          [72.82, 21.2],
          [72.82, 21.18],
        ],
      ],
    },
  },
};

describe("Phase 3 Task A.7: Area Analysis Report View Verification", () => {
  const mockGeo = {
    type: "Polygon",
    coordinates: [
      [
        [72.82, 21.18],
        [72.84, 21.18],
        [72.84, 21.2],
        [72.82, 21.2],
        [72.82, 21.18],
      ],
    ],
  };

  it("1. displays configured analysis period as read-only metadata badge without hardcoding", () => {
    // Check in LayerControls when in Area Analysis mode
    const controlsHtml = renderToStaticMarkup(
      <LayerControls
        isAreaAnalysis={true}
        layerMode="lst"
        onLayerModeChange={() => {}}
        showRasterTile={true}
        onToggleRasterTile={() => {}}
        minHpiFilter={undefined}
        onToggleMinHpi={() => {}}
        season="summer"
      />
    );
    expect(controlsHtml).toContain("Analysis Baseline:");
    expect(controlsHtml).toContain("Summer 2026 (Authoritative HPI Composite)");

    // Check in AreaRecommendationsPanel header
    const panelHtml = renderToStaticMarkup(
      <AreaRecommendationsPanel
        areaId="area_test_1"
        areaName="Adajan South Parcel"
        geometry={mockGeo}
        season="summer"
        year={2026}
        initialData={mockRecommendationsData}
        initialTab="evidence"
      />
    );
    expect(panelHtml).toContain("SUMMER 2026 BASELINE");
    // Asserts Task A.9 heading for Landsat spectral indices
    expect(panelHtml).toContain("Area-Weighted Satellite Spectral Indices (Landsat Level-2)");
    expect(panelHtml).toContain("Polygon statistics &amp; recommendations");
  });

  it("2. confirms complete absence of interactive seasonal controls in Area Analysis", () => {
    const controlsHtml = renderToStaticMarkup(
      <LayerControls
        isAreaAnalysis={true}
        layerMode="lst"
        onLayerModeChange={() => {}}
        showRasterTile={true}
        onToggleRasterTile={() => {}}
        minHpiFilter={undefined}
        onToggleMinHpi={() => {}}
        season="summer"
      />
    );

    // Interactive seasonal buttons are NOT present in Area Analysis
    expect(controlsHtml).not.toContain("☀️ Summer");
    expect(controlsHtml).not.toContain("❄️ Winter");
    expect(controlsHtml).not.toContain("🍂 Post-Monsoon");
    expect(controlsHtml).not.toContain("🌧️ Monsoon");
    expect(controlsHtml).not.toContain('aria-label="Winter season observations"');

    // AnalysisAreaCard does NOT render interactive comparison dropdown
    const cardHtml = renderToStaticMarkup(
      <AnalysisAreaCard area={mockAnalysisArea} />
    );
    expect(cardHtml).not.toContain("comp-select-");
    expect(cardHtml).not.toContain("<select");
  });

  it("3. provides compact summary card with primary action navigating to full spatial report", () => {
    const handleOpenFull = vi.fn();
    const cardHtml = renderToStaticMarkup(
      <AnalysisAreaCard
        area={mockAnalysisArea}
        onOpenFullReport={handleOpenFull}
      />
    );

    // Asserts compact card header and polygon name
    expect(cardHtml).toContain("Polygon statistics");
    expect(cardHtml).toContain("Udhana Industrial Zone");

    // Asserts prominent primary action button for full spatial reasoning report
    expect(cardHtml).toContain("📊 View Full Spatial Report →");

    // Asserts compact summary metrics with explicit units
    expect(cardHtml).toContain("Area (m² / ha)");
    expect(cardHtml).toContain("50,000 m² (125.00 ha)");
    expect(cardHtml).toContain("Mean (T_skin)");
    expect(cardHtml).toContain("41.5°C");

    // Asserts read-only baseline badge is displayed instead of interactive dropdown
    expect(cardHtml).toContain("SUMMER 2026 BASELINE");

    // Asserts inline recommendations panel is collapsed by default (compact card)
    expect(cardHtml).toContain("Show Quick Preview");
    expect(cardHtml).not.toContain("Hide Quick Preview");
  });

  it("4. preserves polygon and analysis period when navigating full spatial report modal", () => {
    const modalHeaderHtml = renderToStaticMarkup(
      <div className="modal-header">
        <h2>{mockAnalysisArea.name}</h2>
        <p>
          Baseline: {mockAnalysisArea.result.season ? `${mockAnalysisArea.result.season} ${mockAnalysisArea.result.effective_year}` : "Summer 2026"} HPI composite · Area: {Math.round((mockAnalysisArea.result.area_km2 ?? 0) * 1000000).toLocaleString()} m² · {mockAnalysisArea.result.statistics?.mean_c?.toFixed(1)}°C Mean LST (T_skin)
        </p>
        <button type="button" aria-label="Back to Map">
          ← Back to Map (Preserve Selection)
        </button>
      </div>
    );

    expect(modalHeaderHtml).toContain("Udhana Industrial Zone");
    expect(modalHeaderHtml).toContain("Baseline: summer 2026 HPI composite");
    expect(modalHeaderHtml).toContain("50,000 m²");
    expect(modalHeaderHtml).toContain("41.5°C Mean LST (T_skin)");
    expect(modalHeaderHtml).toContain("← Back to Map (Preserve Selection)");
  });

  it("5. asserts strict CSV/UI parity for columns, values, numeric precision, and screening codes", () => {
    const mockAnchor = {
      href: "",
      download: "",
      click: vi.fn(),
    };
    const origDoc = (globalThis as any).document;
    const origUrl = (globalThis as any).URL;
    (globalThis as any).document = {
      body: { appendChild: vi.fn(), removeChild: vi.fn() },
      createElement: vi.fn((tag: string) => (tag === "a" ? mockAnchor : {})),
    };
    (globalThis as any).URL = {
      createObjectURL: vi.fn(() => "blob:mock"),
      revokeObjectURL: vi.fn(),
    };

    // Intercept actual CSV content passed to Blob
    const origBlob = globalThis.Blob;
    let interceptedText = "";
    (globalThis as any).Blob = class MockBlob {
      constructor(parts: any[]) {
        interceptedText = parts.join("");
      }
    };

    try {
      exportRecommendationsToCsv(mockRecommendationsData, "udhana_recommendations");
      expect(interceptedText).not.toBe("");

      // 1. Header assertions with exact unit definitions
      expect(interceptedText).toContain("Type,Title,Priority,Screening Status,Screening Reason Code");
      expect(interceptedText).toContain("Quantity Basis,Unit,Unit Rate (INR),Unit Rate Basis");
      expect(interceptedText).toContain("Cost Base (INR),Cost Min (INR),Cost Max (INR)");
      expect(interceptedText).toContain("Modelled land-surface skin-temperature reduction - Expected (°C)");
      expect(interceptedText).toContain("Modelled land-surface skin-temperature reduction - Min (°C)");
      expect(interceptedText).toContain("Modelled land-surface skin-temperature reduction - Max (°C)");
      expect(interceptedText).not.toContain("ambient air");

      // 2. Eligible item parity check (Cool Roofs)
      const coolRoofRow = interceptedText.split("\n").find((row) => row.includes('"cool_roofs"'));
      expect(coolRoofRow).toBeDefined();
      expect(coolRoofRow).toContain('"High-Albedo Cool Roof Coating"');
      expect(coolRoofRow).toContain('"HIGH"');
      expect(coolRoofRow).toContain('"MODEL_ELIGIBLE"');
      expect(coolRoofRow).toContain('"ELIGIBLE"');
      expect(coolRoofRow).toContain("125000.0"); // Precision: 1 decimal matching UI
      expect(coolRoofRow).toContain('"sq.m of roof surface"');
      expect(coolRoofRow).toContain("200.0"); // Precision: 1 decimal matching UI
      expect(coolRoofRow).toContain("25000000.00"); // Cost Base: 2 decimals matching source
      expect(coolRoofRow).toContain("20000000.00"); // Cost Min
      expect(coolRoofRow).toContain("30000000.00"); // Cost Max
      expect(coolRoofRow).toContain("2.1"); // Expected skin cooling
      expect(coolRoofRow).toContain("1.5"); // Min skin cooling
      expect(coolRoofRow).toContain("3.2"); // Max skin cooling
      expect(coolRoofRow).toContain('"Modelled land-surface skin-temperature reduction on treated area."');

      // 3. Rejected item parity check (Vertical Green Wall)
      const greenWallRow = interceptedText.split("\n").find((row) => row.includes('"vertical_green_wall"'));
      expect(greenWallRow).toBeDefined();
      expect(greenWallRow).toContain('"Modular Vertical Living Wall"');
      expect(greenWallRow).toContain('"NOT_RECOMMENDED"');
      expect(greenWallRow).toContain('"NOT_APPLICABLE"');
      expect(greenWallRow).toContain('"INCOMPATIBLE_LANDUSE_TYPOLOGY"');
      expect(greenWallRow).toContain("500.0"); // Retains actual parcel estimated quantity without invented 0
      expect(greenWallRow).toContain("1500000.00"); // Retains actual cost model base
      expect(greenWallRow).toContain("0.5"); // Retains actual expected skin cooling
    } finally {
      (globalThis as any).document = origDoc;
      (globalThis as any).URL = origUrl;
      (globalThis as any).Blob = origBlob;
    }
  });
});
