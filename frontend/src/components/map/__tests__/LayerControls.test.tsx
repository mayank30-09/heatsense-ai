import React from "react";
import { describe, it, expect, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import LayerControls from "../LayerControls";
import CellInspector from "../CellInspector";
import type { ActiveLayerMode, GridCellScoreItem, SeasonName } from "../../../types/heatPriority";
import type { CellLandCoverData } from "../../../types/interventions";

let mockLandCoverOverride: CellLandCoverData | null = null;

vi.mock("react", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react")>();
  return {
    ...actual,
    default: actual,
    useState: <T,>(init: T): [T, (val: T) => void] => {
      if (init === null && mockLandCoverOverride !== null) {
        return [mockLandCoverOverride as unknown as T, () => {}];
      }
      return actual.useState(init);
    },
  };
});

// Helper to traverse pure React virtual DOM tree without @testing-library
function findElement(element: any, predicate: (el: any) => boolean): any {
  if (!element || typeof element !== "object") return null;
  if (predicate(element)) return element;
  if (Array.isArray(element)) {
    for (const child of element) {
      const found = findElement(child, predicate);
      if (found) return found;
    }
    return null;
  }
  if (element.props && element.props.children) {
    return findElement(element.props.children, predicate);
  }
  return null;
}

describe("LayerControls Component (Task A.6 / DEF-07 Alignment)", () => {
  it("renders strictly HPI and Observed LST in the primary thermal selector tablist", () => {
    const html = renderToStaticMarkup(
      <LayerControls
        layerMode="hpi"
        onLayerModeChange={() => {}}
        showRasterTile={true}
        onToggleRasterTile={() => {}}
        minHpiFilter={undefined}
        onToggleMinHpi={() => {}}
        season="summer"
        onSeasonChange={() => {}}
      />
    );

    // Primary thermal tablist modes
    expect(html).toContain("Heat Priority Index (derived, 0-100)");
    expect(html).toContain("Observed LST (Landsat Level-2 ST)");

    // Prohibited layers MUST NOT appear anywhere in the component
    expect(html).not.toContain("Dynamic World");
    expect(html).not.toContain("Land Cover");
    expect(html).not.toContain("NDVI");
    expect(html).not.toContain("NDBI");
    expect(html).not.toContain("NDWI");

    // Confidence / Quality MUST NOT appear in the primary tablist
    expect(html).not.toContain("Confidence / Quality");
  });

  it("renders all four seasonal LST composite options when not in latest_scene mode", () => {
    const html = renderToStaticMarkup(
      <LayerControls
        layerMode="lst"
        onLayerModeChange={() => {}}
        showRasterTile={true}
        onToggleRasterTile={() => {}}
        minHpiFilter={undefined}
        onToggleMinHpi={() => {}}
        season="summer"
        onSeasonChange={() => {}}
      />
    );

    // Coupled seasonal composite selector pills
    expect(html).toContain("Summer");
    expect(html).toContain("Winter");
    expect(html).toContain("Post-Monsoon");
    expect(html).toContain("Monsoon");
  });

  describe("NRT (Near-Real-Time) Scene Interaction Tests", () => {
    it("calls onLayerModeChange('latest_scene') when clicking NRT Scene from baseline", () => {
      const mockOnLayerModeChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "hpi",
        onLayerModeChange: mockOnLayerModeChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });

      const nrtBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Near-Real-Time Landsat")
      );
      expect(nrtBtn).not.toBeNull();
      nrtBtn.props.onClick();
      expect(mockOnLayerModeChange).toHaveBeenCalledWith("latest_scene");
    });

    it("calls onLayerModeChange('hpi') when clicking active NRT Scene toggle (deactivation)", () => {
      const mockOnLayerModeChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "latest_scene",
        onLayerModeChange: mockOnLayerModeChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });

      const nrtBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Near-Real-Time Landsat")
      );
      expect(nrtBtn).not.toBeNull();
      expect(nrtBtn.props["aria-pressed"]).toBe(true);
      nrtBtn.props.onClick();
      expect(mockOnLayerModeChange).toHaveBeenCalledWith("hpi");
    });

    it("ensures NRT remains accessible when switching from Observed LST mode", () => {
      const mockOnLayerModeChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "lst",
        onLayerModeChange: mockOnLayerModeChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "winter",
      });

      const nrtBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Near-Real-Time Landsat")
      );
      expect(nrtBtn).not.toBeNull();
      nrtBtn.props.onClick();
      expect(mockOnLayerModeChange).toHaveBeenCalledWith("latest_scene");
    });
  });

  describe("Chronic Hotspots Persistence Interaction Tests", () => {
    it("calls onLayerModeChange('chronic') when clicking Chronic Hotspots from baseline", () => {
      const mockOnLayerModeChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "hpi",
        onLayerModeChange: mockOnLayerModeChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });

      const chronicBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("historical chronic heat hotspots")
      );
      expect(chronicBtn).not.toBeNull();
      chronicBtn.props.onClick();
      expect(mockOnLayerModeChange).toHaveBeenCalledWith("chronic");
    });

    it("calls onLayerModeChange('hpi') when clicking active Chronic Hotspots toggle (deactivation)", () => {
      const mockOnLayerModeChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "chronic",
        onLayerModeChange: mockOnLayerModeChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });

      const chronicBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("historical chronic heat hotspots")
      );
      expect(chronicBtn).not.toBeNull();
      expect(chronicBtn.props["aria-pressed"]).toBe(true);
      chronicBtn.props.onClick();
      expect(mockOnLayerModeChange).toHaveBeenCalledWith("hpi");
    });

    it("switches correctly from Chronic to NRT and from NRT to Chronic", () => {
      // 1. From Chronic to NRT
      const mockChange1 = vi.fn();
      const vdomChronic = LayerControls({
        layerMode: "chronic",
        onLayerModeChange: mockChange1,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });
      const nrtBtn = findElement(vdomChronic, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Near-Real-Time Landsat")
      );
      nrtBtn.props.onClick();
      expect(mockChange1).toHaveBeenCalledWith("latest_scene");

      // 2. From NRT to Chronic
      const mockChange2 = vi.fn();
      const vdomNRT = LayerControls({
        layerMode: "latest_scene",
        onLayerModeChange: mockChange2,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
      });
      const chronicBtn = findElement(vdomNRT, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("historical chronic heat hotspots")
      );
      chronicBtn.props.onClick();
      expect(mockChange2).toHaveBeenCalledWith("chronic");
    });

    it("maintains distinct controls for Chronic Hotspots (223) and HPI >= 50 filter", () => {
      const mockToggleHpi = vi.fn();
      const mockLayerChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "hpi",
        onLayerModeChange: mockLayerChange,
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: mockToggleHpi,
        season: "summer",
      });

      const hpiFilterBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Filter grid cells by HPI")
      );
      const chronicBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("historical chronic heat hotspots")
      );

      expect(hpiFilterBtn).not.toBeNull();
      expect(chronicBtn).not.toBeNull();

      // Trigger HPI >= 50 toggle
      hpiFilterBtn.props.onClick();
      expect(mockToggleHpi).toHaveBeenCalledTimes(1);
      expect(mockLayerChange).not.toHaveBeenCalled();

      // Trigger Chronic toggle
      chronicBtn.props.onClick();
      expect(mockLayerChange).toHaveBeenCalledWith("chronic");
    });
  });

  describe("Seasonal Switching Interaction Tests", () => {
    it("calls onSeasonChange with exact SeasonName values when clicking seasonal pills in LST mode", () => {
      const mockOnSeasonChange = vi.fn();
      const vdom = LayerControls({
        layerMode: "lst",
        onLayerModeChange: () => {},
        showRasterTile: true,
        onToggleRasterTile: () => {},
        minHpiFilter: undefined,
        onToggleMinHpi: () => {},
        season: "summer",
        onSeasonChange: mockOnSeasonChange,
      });

      // Find Winter button
      const winterBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"]?.includes("Winter season observations")
      );
      expect(winterBtn).not.toBeNull();
      winterBtn.props.onClick();
      expect(mockOnSeasonChange).toHaveBeenCalledWith("winter");

      // Find Monsoon button (exact aria-label match to avoid matching Post-Monsoon)
      const monsoonBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"] === "Monsoon season observations"
      );
      expect(monsoonBtn).not.toBeNull();
      monsoonBtn.props.onClick();
      expect(mockOnSeasonChange).toHaveBeenCalledWith("monsoon");

      // Find Post-Monsoon button (exact aria-label match)
      const postMonsoonBtn = findElement(vdom, (el) =>
        el.type === "button" && el.props?.["aria-label"] === "Post-Monsoon season observations"
      );
      expect(postMonsoonBtn).not.toBeNull();
      postMonsoonBtn.props.onClick();
      expect(mockOnSeasonChange).toHaveBeenCalledWith("post_monsoon");
    });
  });

  describe("Dynamic World Cell Inspection Preservation", () => {
    const fixtureCell: GridCellScoreItem = {
      pixel_id: "R197_C177",
      row_idx: 197,
      col_idx: 177,
      latitude: 21.1702,
      longitude: 72.8311,
      nominal_area_m2: 9284.4,
      nearest_osm_place_name: "Udhana",
      nearest_osm_distance_m: 1998.4,
      heat_priority_score: 64.2,
      thermal_severity_component: 0.8,
      persistence_component: 0.9,
      vegetation_deficit_component: 0.5,
      built_density_component: 0.6,
      confidence_index: 0.92,
      confidence_tier: "HIGH",
      persistence_tier: "chronic",
      is_chronic_hotspot: true,
      hotspot_frequency: 0.95,
      eligibility_status: "ELIGIBLE",
      observed_lst_c: 44.5,
      summer_lst_c: 44.5,
      optical_imputation_flag: "NONE",
    };

    const mockCoveredLandCover: CellLandCoverData = {
      cell_id: "R197_C177",
      season: "summer",
      year: 2024,
      start_date: "2024-03-01",
      end_date: "2024-05-31",
      top_class: "built",
      confidence: 0.852,
      margin: 0.621,
      entropy: 0.412,
      valid_observation_count: 8,
      status: "VALID",
      probabilities: {
        water: 0.01,
        trees: 0.1,
        grass: 0.02,
        flooded_vegetation: 0.0,
        crops: 0.02,
        shrub_and_scrub: 0.0,
        built: 0.7,
        bare: 0.15,
        snow_and_ice: 0.0,
      },
      proportions: {
        water: 0.0,
        trees: 0.1,
        grass: 0.0,
        flooded_vegetation: 0.0,
        crops: 0.0,
        shrub_and_scrub: 0.0,
        built: 0.75,
        bare: 0.15,
        snow_and_ice: 0.0,
      },
      suitability: {
        rule_fired: "DW_BUILT_DENSE",
        suitable_interventions: ["cool_roof"],
        screened_out_interventions: ["urban_forestry"],
        screening_status: "FEASIBLE",
        screening_reason: "High built fraction (70%) provides adequate roof substrate for cool roof coating.",
        feasibility_prerequisite: "Engineering structural slab survey required.",
        scientific_notice: "Dynamic World Sentinel-2 10m LULC screening heuristic.",
        data_confidence: "HIGH",
        thresholds_applied: { built_min: 0.5 },
      },
      attribution: "Dynamic World (Copernicus / Google)",
      citation: "Brown et al. (2022)",
      license: "CC-BY-4.0",
      source_dataset: "GOOGLE/DYNAMICWORLD/V1",
      pipeline_version: "1.0.0",
    };

    it("preserves CellInspector Dynamic World LULC section with honest fallback disclosure for uncovered cells", () => {
      const html = renderToStaticMarkup(
        <CellInspector cell={fixtureCell} onClose={() => {}} />
      );

      // Asserts Dynamic World section header is rendered in CellInspector
      expect(html).toContain("Dynamic World Land Cover (10m LULC)");
      expect(html).toContain("Research Pilot Scope");

      // Asserts honest research pilot scope disclosure (Task A.9)
      expect(html).toContain("Outside Research Pilot Scope");
      expect(html).toContain("370 of 49,747 analytical grid cells");
      expect(html).toContain("0.74% by cell count");
      expect(html).toContain("3.37 km² of 459.55 km² canonical operational area");
      expect(html).toContain("223 canonical chronic heat hotspots and 147 locality-sampled cells");

      // Asserts independent operational screening disclosure
      expect(html).toContain("Independent Operational Screening:");
      expect(html).toContain("Landsat Level-2 optical spectral indices (NDVI, NDBI, NDWI)");
      expect(html).toContain("The audited Summer, Winter, and Post-Monsoon observations show 100% completeness for the examined year-season combinations. Monsoon observations contain seasonal cloud-masking gaps. Completeness varies by year and season.");
    });

    it("renders Dynamic World class names, probabilities, diagnostics, and suitability for covered cells", () => {
      mockLandCoverOverride = mockCoveredLandCover;
      try {
        const html = renderToStaticMarkup(
          <CellInspector cell={fixtureCell} onClose={() => {}} />
        );

        // Asserts Dynamic World panel is rendered with pilot badge (Task A.9)
        expect(html).toContain("Dynamic World Land Cover (10m LULC)");
        expect(html).toContain("Research Pilot (Summer 2024)");
        expect(html).toContain("Pilot Cohort:");
        expect(html).toContain("370 research pilot cells in the Summer 2024 Sentinel-2 composite");

        // Asserts Top Land Cover & Max Probability (explicitly non-calibrated accuracy)
        expect(html).toContain("Top Land Cover");
        expect(html).toContain("built");
        expect(html).toContain("Max Probability: 85.2%");

        // Asserts Model Diagnostics (Entropy dispersion & Overpasses)
        expect(html).toContain("Model Diagnostics");
        expect(html).toContain("Entropy (Dispersion): 0.412");
        expect(html).toContain("8 valid overpasses");

        // Asserts scientific caveats for probability and entropy
        expect(html).toContain("Max probability reflects top-class model confidence, not calibrated field accuracy");
        expect(html).toContain("Entropy reflects probability-distribution dispersion across classes, not proven sub-pixel physical heterogeneity");

        // Asserts Class Mean Probabilities
        expect(html).toContain("Class Mean Probabilities");
        expect(html).toContain("built");
        expect(html).toContain("70%");
        expect(html).toContain("bare");
        expect(html).toContain("15%");
        expect(html).toContain("trees");
        expect(html).toContain("10%");

        // Asserts Suitability screening
        expect(html).toContain("Rule: DW_BUILT_DENSE");
        expect(html).toContain("FEASIBLE");
        expect(html).toContain("High built fraction (70%) provides adequate roof substrate for cool roof coating.");
        expect(html).toContain("Dynamic World Sentinel-2 10m LULC screening heuristic.");

        // Fallback text should NOT be present when covered data exists
        expect(html).not.toContain("Outside Research Pilot Scope");
      } finally {
        mockLandCoverOverride = null;
      }
    });
  });

  describe("Area Analysis Mode Isolation", () => {
    it("isolates Area Analysis mode with baseline notice and no seasonal buttons", () => {
      const html = renderToStaticMarkup(
        <LayerControls
          isAreaAnalysis={true}
          layerMode="lst"
          onLayerModeChange={() => {}}
          showRasterTile={true}
          onToggleRasterTile={() => {}}
          minHpiFilter={undefined}
          onToggleMinHpi={() => {}}
          season="summer"
          onSeasonChange={() => {}}
        />
      );

      expect(html).toContain("Analysis Baseline: <strong>Summer 2026 (Authoritative HPI Composite)</strong>");
      expect(html).not.toContain("☀️ Summer");
      expect(html).not.toContain("❄️ Winter");
      expect(html).not.toContain("🍂 Post-Monsoon");
      expect(html).not.toContain("🌧️ Monsoon");
      expect(html).not.toContain("Heat Priority Index (derived, 0-100)");
    });
  });
});
