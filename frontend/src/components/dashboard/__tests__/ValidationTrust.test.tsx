import { describe, it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import ValidationTrust from "../ValidationTrust";
import type { ModelValidationSummary } from "../../../types/heatPriority";

const mockValidationData: ModelValidationSummary = {
  qc_summary: {
    status: "PASS",
    dataset_integrity: {
      dataset_path: "data/processed/sensitivity/policy_d/analysis.parquet",
      row_count: 924731,
      spatial_blocks: 165,
      target: "LST_DAY_C",
      policy: "Policy D",
    },
    spatial_split_integrity: {
      total_blocks: 165,
      development_blocks: 132,
      test_blocks: 33,
      test_ratio: 0.2,
      disjointness_verified: true,
      coverage_verified: true,
      deterministic: true,
    },
    leakage_controls: {
      no_target_leakage: true,
      spatial_disjointness: true,
      no_temporal_leakage: true,
    },
    feature_schema: {
      target: "LST_DAY_C",
      features: ["NDVI_SUMMER", "NDBI_SUMMER"],
      coordinates_excluded: true,
    },
    holdout_evaluation: {
      evaluation_count: 203758,
      test_blocks: 33,
      test_rows: 203758,
      mae: 1.2726,
      rmse: 1.7524,
      r2: 0.9006,
      inference_latency_seconds: 0.12,
    },
    seasonal_performance: {
      Summer: { n: 50940, mae: 1.45, rmse: 1.95, r2: 0.88, bias: 0.12 },
    },
    hotspot_performance: {
      "Chronic Hotspot": { n: 405, mae: 3.91, rmse: 4.84, r2: 0.21, bias: 1.53 },
    },
    residual_diagnostics: {
      cold_bias_in_chronic_hotspots: 1.5264,
      spatial_clustering_of_residuals: "MORAN_I_SLIGHT",
      primary_evidence_retained: "holdout_hotspot_performance.csv",
    },
    known_limitations: [
      "Spatial block holdout without exclusion buffer allows boundary proximity.",
      "LST_QA_MEDIAN_K extreme tail target conditioning under review.",
    ],
  },
  model_metadata: {
    model_id: "xgb_tuned_policy_d_v1",
    git_commit: "26e8aeba15e162901a84c3aa7ea0871222541f3b",
    timestamp_utc: "2026-10-24T18:00:00Z",
    best_development_cv_rmse: 1.7524,
    best_parameters: {
      n_estimators: 300,
      max_depth: 8,
      learning_rate: 0.05,
    },
  },
  physical_parameters_register: {
    task: "Task B2.2 (Gate-04)",
    governing_gate: "Gate-04",
    framework: "Surface Energy Balance",
    governing_equation: "Delta T_cell = Delta T_skin * f * eta",
    skin_cooling_equation: "Delta T_skin = 8.59 * contrast",
    metric_scope: "Surface skin cooling",
    benefit_formulation: {
      definition: "Extensive thermal benefit",
      units: "K·m²",
      source_code_reference: "gis/interventions/cooling_effects.py:216",
      scaling_behavior: "Quadratic up to cap, linear after",
    },
    roof_fraction_reconciliation: {
      code_logic: "18% statutory GST",
      glossary_15_vs_18_pct: "Reconciled to 18%",
    },
    parameters: [
      {
        parameter: "COOL_ROOF_DELTA_T_SKIN",
        name: "Cool Roof Surface Cooling",
        value: 8.59,
        unit: "°C",
        provenance_class: "SOURCED",
        provenance_detail: "Empirical field trial & literature calibration",
        code_reference: "gis/interventions/cooling_effects.py:216",
        sensitivity_note: "Linear sensitivity to albedo contrast",
      },
    ],
  },
  spatial_generalization_disclosure: {
    task: "Phase 3 Task B1.3 (Gate-03 / Sci-02)",
    governing_gate: "Gate-03 / Sci-02",
    spatial_validation_design: {
      strategy: "Spatial block holdout (adjacent 2 km x 2 km grid blocks; no inter-block exclusion buffer applied)",
      total_spatial_blocks: 165,
      development_blocks_count: 132,
      development_observations_count: 720973,
      test_blocks_count: 33,
      test_observations_count: 203758,
      block_dimensions: "2 km x 2 km",
      exclusion_buffer: "None applied",
      disjointness_enforced: true,
      distance_to_development_distribution: {
        source: "Phase 1c Section C.3 Diagnostic",
        maximum_observed_distance_m: 1750,
        bins: [
          { bin_m: "0–150 m", share_pct: 14.89, observations_count: 30338 },
          { bin_m: "150–300 m", share_pct: 25.92, observations_count: 52806 },
          { bin_m: "300–600 m", share_pct: 29.8, observations_count: 60727 },
          { bin_m: "600–1,000 m", share_pct: 23.58, observations_count: 48043 },
          { bin_m: "1,000–2,000 m", share_pct: 5.81, observations_count: 11844 },
        ],
      },
    },
    generalization_boundary: {
      supported_claims: [
        "Within-domain spatial generalization to geographically withheld spatial blocks within the Surat municipal domain",
      ],
      unsupported_claims: [
        "Future-year forecasting performance (spatial holdout != temporal forecasting)",
        "Generalization or transferability to other cities or geographic regions",
        "Field-measured ambient air temperature prediction (model predicts Landsat LST skin temperature, not 2m air temperature)",
      ],
      domain_name: "Surat Municipal Corporation (SMC), Gujarat, India",
      spatial_evaluation_explanation: "Within-domain spatial blocks only",
      future_forecasting_validated: false,
      cross_city_validated: false,
      ambient_air_temp_validated: false,
    },
    baseline_model_comparison: {
      evaluation_protocol_distinction:
        "Development 5-Fold Spatial Cross-Validation Metrics vs. Locked Holdout Test Set Evaluation.",
      development_5fold_cv_baselines: [
        {
          model_id: "rf_baseline_v1",
          model_name: "Random Forest Regressor",
          evaluation_type: "5-Fold Spatial Block Cross-Validation on Development Set",
          dataset_partition: "132 Development Blocks (720,973 rows)",
          mean_mae: 1.2927,
          std_mae: 0.028,
          mean_rmse: 1.8024,
          std_rmse: 0.0545,
          mean_r2: 0.9014,
          std_r2: 0.0043,
          is_serialized_binary_available: false,
          binary_status: "NOT_FOUND_IN_FREEZE_DIR",
          comparability_status: "NON_COMPARABLE_DEV_METRIC",
          superiority_asserted: false,
        },
        {
          model_id: "xgb_baseline_v1",
          model_name: "Untuned XGBoost Regressor",
          evaluation_type: "5-Fold Spatial Block Cross-Validation on Development Set",
          dataset_partition: "132 Development Blocks (720,973 rows)",
          mean_mae: 1.319,
          std_mae: 0.0274,
          mean_rmse: 1.828,
          std_rmse: 0.0607,
          mean_r2: 0.8986,
          std_r2: 0.0045,
          is_serialized_binary_available: false,
          binary_status: "NOT_FOUND_IN_FREEZE_DIR",
          comparability_status: "NON_COMPARABLE_DEV_METRIC",
          superiority_asserted: false,
        },
      ],
      production_holdout_model: {
        model_id: "xgb_tuned_policy_d_v1",
        model_name: "Tuned XGBoost Regressor (Production)",
        evaluation_type: "Single Independent Spatial Holdout Evaluation",
        dataset_partition: "33 Locked Test Blocks (203,758 rows)",
        holdout_mae: 1.2726,
        holdout_rmse: 1.7524,
        holdout_r2: 0.9006,
        is_serialized_binary_available: true,
        binary_status: "AVAILABLE_FROZEN",
        artifact_path: "artifacts/ml_freeze/xgb_tuned_policy_d.joblib",
      },
      comparability_notice:
        "Development 5-Fold Spatial Cross-Validation Metrics — Non-comparable to holdout test set scores. No superiority claim is asserted over Random Forest on unseen holdout blocks.",
      missing_binaries_disclosure:
        "The serialized baseline model binaries were not found in the inspected artifacts/ml_freeze/ directory.",
    },
  },
  feature_lineage_disclosure: {
    feature_name: "LST_QA_MEDIAN_K",
    description: "Seasonal median of Landsat Collection 2 Level-2 Surface Temperature QA retrieval uncertainty (Kelvin)",
    role: "Retrieval uncertainty indicator and tree-split conditioning feature",
    status: "UNDER REVIEW",
    governing_gate: "Gate-03 / Sci-01",
    observation_unit: "pixel-season holdout observations",
    extreme_tail_observations_count: 2588,
    extreme_tail_unique_cells_count: 1176,
    holdout_observations_total: 203758,
    extreme_tail_share_pct: 1.27,
    seasonal_constant_observations_count: 201170,
    seasonal_constant_share_pct: 98.73,
    target_conditioning_stage: "Exploratory dataset preparation",
    summary: "Feature lineage under review: 1.27% of test observations (2,588 rows) received pixel-specific ST_QA values.",
  },
};

describe("ValidationTrust Component Tests", () => {
  it("renders all 5 validation tabs with correct labels", () => {
    const html = renderToStaticMarkup(
      <ValidationTrust initialData={mockValidationData} initialLoading={false} />
    );
    expect(html).toContain("1. Spatial Holdout &amp; Leakage Controls");
    expect(html).toContain("2. Seasonal Performance");
    expect(html).toContain("3. Hotspot Stratification &amp; Conformal Diagnostics");
    expect(html).toContain("4. Sensor Provenance &amp; Chain of Custody");
    expect(html).toContain("5. HPI Sensitivity &amp; Robustness");
  });

  it("renders Gate-03 scientific governance and disclosure badges", () => {
    const html = renderToStaticMarkup(
      <ValidationTrust initialData={mockValidationData} initialLoading={false} />
    );
    expect(html).toContain("Gate-03 / Sci-01");
    expect(html).toContain("Gate-03 / Sci-02");
    expect(html).toContain("MODEL ESTIMATE");
    expect(html).toContain("Policy D");
  });

  it("renders spatial generalization boundary disclosures and distance distribution percentages", () => {
    const html = renderToStaticMarkup(
      <ValidationTrust initialData={mockValidationData} initialLoading={false} />
    );
    // Check spatial holdout design strategy description
    expect(html).toContain("adjacent 2 km x 2 km grid blocks");
    expect(html).toContain("no inter-block exclusion buffer applied");

    // Check empirical distance distribution percentages
    expect(html).toContain("14.89%"); // 0–150 m
    expect(html).toContain("25.92%"); // 150–300 m
    expect(html).toContain("29.80%"); // 300–600 m
    expect(html).toContain("23.58%"); // 600–1,000 m
    expect(html).toContain("5.81%");  // 1,000–2,000 m
    expect(html).toContain("1,750");  // Max observed 1,750 m
  });

  it("renders target-conditioned observation disclosure (LST_QA_MEDIAN_K)", () => {
    const html = renderToStaticMarkup(
      <ValidationTrust initialData={mockValidationData} initialLoading={false} />
    );
    expect(html).toContain("LST_QA_MEDIAN_K");
    expect(html).toContain("2,588");
    expect(html).toContain("1.27%");
    expect(html).toContain("201,170");
    expect(html).toContain("98.73%");
    expect(html).toContain("UNDER REVIEW");
  });

  it("renders baseline model comparison and non-comparability notices", () => {
    const html = renderToStaticMarkup(
      <ValidationTrust initialData={mockValidationData} initialLoading={false} />
    );
    expect(html).toContain("Random Forest Regressor");
    expect(html).toContain("Untuned XGBoost Regressor");
    expect(html).toContain("Production Tuned XGBoost");
    expect(html).toContain("Non-comparable");
  });
});
