import { describe, it, expect, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import HPIDashboardView from "../HPIDashboardView";
import type { HeatPrioritySummary } from "../../../types/heatPriority";

const mockSummary: HeatPrioritySummary = {
  scoring_period: "Summer 2026",
  spec_version: "Stage C Specification",
  total_grid_cells: 49747,
  scored_cells: 49747,
  mean_hpi: 42.14,
  min_hpi: 4.83,
  max_hpi: 96.39,
  chronic_hotspots_count: 223,
  confidence_tier_counts: { HIGH: 48500, MODERATE: 1247 },
  persistence_tier_counts: { CHRONIC: 223, FREQUENT: 1540, TRANSIENT: 4200 },
  normalization_constants: {
    w_thermal: 0.4,
    w_persistence: 0.3,
    w_vegetation: 0.15,
    w_builtup: 0.15,
    formula: "HPI = 100 * (0.40 * T_norm + 0.30 * P_persist + 0.15 * V_deficit + 0.15 * B_density)",
    t_min_c: 30.0,
    t_max_c: 50.0,
    ndvi_min: 0.05,
    ndvi_target: 0.45,
    ndbi_min: -0.25,
    ndbi_max: 0.15,
    data_observation_years: "2021–2026 (Summer, Winter, Monsoon); 2021–2025 (Post-Monsoon)",
    overpass_solar_time: "~10:30 local solar time (about 11:00 IST)",
  },
};

describe("HPIDashboardView Component Tests", () => {
  it("renders loading skeleton states when loading is true", () => {
    const html = renderToStaticMarkup(
      <HPIDashboardView
        onSwitchToMap={vi.fn()}
        initialLoading={true}
        initialSummary={null}
      />
    );
    expect(html).toContain("skeleton-box");
    expect(html).not.toContain("Authoritative Grid Cells");
  });

  it("renders KPI summary card values and titles accurately when data is loaded", () => {
    const html = renderToStaticMarkup(
      <HPIDashboardView
        onSwitchToMap={vi.fn()}
        initialSummary={mockSummary}
        initialLoading={false}
      />
    );

    // KPI 1: Authoritative Grid Cells
    expect(html).toContain("Authoritative Grid Cells");
    expect(html).toContain("49,747");
    expect(html).toContain("9,282 m²");

    // KPI 2: Mean HPI Score
    expect(html).toContain("Mean Heat Priority Score");
    expect(html).toContain("42.1");
    expect(html).toContain("Range: 4.8 to 96.4");

    // KPI 3: Chronic Hotspots
    expect(html).toContain("Chronic Hotspots");
    expect(html).toContain("223");

    // KPI 4: Observational Quality
    expect(html).toContain("Observational Quality");
  });

  it("renders error state and retry button when an error occurs", () => {
    const html = renderToStaticMarkup(
      <HPIDashboardView
        onSwitchToMap={vi.fn()}
        initialLoading={false}
        initialSummary={null}
        initialError="Database gateway timeout (504)"
      />
    );

    expect(html).toContain("Failed to Load Dashboard Data");
    expect(html).toContain("Database gateway timeout (504)");
    expect(html).toContain("Retry Connection");
  });

  it("renders map CTA button and science glossary trigger", () => {
    const html = renderToStaticMarkup(
      <HPIDashboardView
        onSwitchToMap={vi.fn()}
        initialSummary={mockSummary}
        initialLoading={false}
      />
    );

    expect(html).toContain("Explore Interactive Heat Map");
    expect(html).toContain("Science Glossary");
    expect(html).toContain("Surat Municipal Corporation · Heat Priority Index (HPI)");
  });
});
