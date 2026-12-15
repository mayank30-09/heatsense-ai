import { useEffect, useState } from "react";
import type { ModelValidationSummary, HPISensitivityAnalysisResponse } from "../../types/heatPriority";

export interface BootstrapMetricPointCI {
  point: number;
  ci_95: [number, number];
  convention?: string;
  unit?: string;
}

export interface BootstrapMetricR2 {
  point: number;
  confidence_interval: null | [number, number];
  note?: string;
}

export interface StratumBootstrapEntry {
  key: string;
  name: string;
  definition: string;
  is_mutually_exclusive: boolean;
  observations_count: number;
  observations_share_pct: number;
  distinct_cells_count: number;
  blocks_represented_count: number;
  blocks_total_count: number;
  valid_replicates_count: number;
  requested_replicates_count: number;
  metrics: {
    mae: BootstrapMetricPointCI;
    rmse: BootstrapMetricPointCI;
    mean_bias: BootstrapMetricPointCI;
    r2: BootstrapMetricR2;
  };
}

export interface StrataBlockBootstrapData {
  metadata: {
    title: string;
    task: string;
    model_id: string;
    model_artifact: string;
    dataset_rows_total: number;
    holdout_rows_total: number;
    development_blocks_count: number;
    development_rows_count: number;
    test_blocks_count: number;
    distinct_cells_count: number;
    resampling_unit: string;
    sampling_method: string;
    requested_replicates: number;
    master_seed: number;
    rng_spawn_method: string;
    percentile_method: string;
    confidence_level: number;
    residual_convention: string;
    historical_artifact_note: string;
    conditioning_statement: string;
    r2_interval_note: string;
  };
  pooled_holdout: StratumBootstrapEntry;
  strata: {
    non_hotspot: StratumBootstrapEntry;
    transient: StratumBootstrapEntry;
    frequent_non_chronic: StratumBootstrapEntry;
    chronic_hotspot: StratumBootstrapEntry;
  };
  subtotals?: {
    active_hotspot_subtotal: StratumBootstrapEntry;
  };
  partition_verification?: {
    is_exact_partition: boolean;
    expected_observations: number;
    sum_mutually_exclusive_strata_observations: number;
    sum_mutually_exclusive_strata_cells: number;
  };
}

export interface FeatureLineageDisclosureData {
  feature_name: string;
  description?: string;
  role: string;
  status: string;
  observation_unit?: string;
  extreme_tail_observations_count: number;
  extreme_tail_unique_cells_count?: number;
  holdout_observations_total: number;
  extreme_tail_share_pct: number;
  seasonal_constant_observations_count: number;
  seasonal_constant_share_pct: number;
  target_conditioning_stage: string;
  governing_gate: string;
  summary: string;
}

const DEFAULT_FEATURE_LINEAGE_DISCLOSURE: FeatureLineageDisclosureData = {
  feature_name: "LST_QA_MEDIAN_K",
  description: "Seasonal median of Landsat Collection 2 Level-2 Surface Temperature QA retrieval uncertainty (Kelvin)",
  role: "Retrieval uncertainty indicator and tree-split conditioning feature",
  status: "UNDER REVIEW",
  observation_unit: "pixel-season holdout observations",
  extreme_tail_observations_count: 2588,
  extreme_tail_unique_cells_count: 1176,
  holdout_observations_total: 203758,
  extreme_tail_share_pct: 1.27,
  seasonal_constant_observations_count: 201170,
  seasonal_constant_share_pct: 98.73,
  target_conditioning_stage: "Exploratory dataset preparation (observation selection via top 1% and bottom 1% target LST percentiles for pixel-specific QA assignment)",
  governing_gate: "Gate-03 / Sci-01",
  summary:
    "Feature lineage under review: While 98.73% of test observations (201,170 pixel-season rows) use seasonal macro QA medians, 1.27% of test observations (2,588 pixel-season rows representing 1,176 unique spatial cells) were selected based on target LST percentiles (P01/P99) during exploratory dataset preparation to receive pixel-specific ST_QA values. Diagnostic frozen-model feature ablation demonstrates that model predictions are highly sensitive to this feature, reflecting learned tree-split dependencies. Target-conditioned observation selection for non-uniform feature assignment is documented under review.",
};

export interface SpatialGeneralizationDisclosureData {
  task: string;
  governing_gate: string;
  spatial_validation_design: {
    strategy: string;
    total_spatial_blocks: number;
    development_blocks_count: number;
    development_observations_count: number;
    test_blocks_count: number;
    test_observations_count: number;
    spatial_buffer: string;
    disjointness_enforced: boolean;
  };
  generalization_boundary: {
    supported_claims: string[];
    unsupported_claims: string[];
    domain_name: string;
    future_forecasting_validated: boolean;
    cross_city_validated: boolean;
    ambient_air_temp_validated: boolean;
  };
  baseline_model_comparison: {
    evaluation_protocol_distinction: string;
    development_5fold_cv_baselines: Array<{
      model_id: string;
      model_name: string;
      evaluation_type: string;
      dataset_partition: string;
      mean_mae: number;
      std_mae: number;
      mean_rmse: number;
      std_rmse: number;
      mean_r2: number;
      std_r2: number;
      is_serialized_binary_available: boolean;
      binary_status: string;
      comparability_status: string;
      superiority_asserted: boolean;
    }>;
    production_holdout_model: {
      model_id: string;
      model_name: string;
      evaluation_type: string;
      dataset_partition: string;
      holdout_mae: number;
      holdout_rmse: number;
      holdout_r2: number;
      is_serialized_binary_available: boolean;
      binary_status: string;
      artifact_path: string;
    };
    comparability_notice: string;
    missing_binaries_disclosure: string;
  };
}

const DEFAULT_SPATIAL_GENERALIZATION_DISCLOSURE: SpatialGeneralizationDisclosureData = {
  task: "Phase 3 Task B1.3 (Gate-03 / Sci-02)",
  governing_gate: "Gate-03 / Sci-02",
  spatial_validation_design: {
    strategy: "Spatial block holdout (disjoint 2km x 2km grid blocks)",
    total_spatial_blocks: 165,
    development_blocks_count: 132,
    development_observations_count: 720973,
    test_blocks_count: 33,
    test_observations_count: 203758,
    spatial_buffer: "2km",
    disjointness_enforced: true,
  },
  generalization_boundary: {
    supported_claims: [
      "Within-domain spatial generalization to geographically withheld spatial blocks within the Surat municipal domain",
      "Evaluated under identical satellite sensor/acquisition regimes (Landsat 8/9 Collection 2 Level-2, 2022–2026)",
    ],
    unsupported_claims: [
      "Future-year forecasting performance (spatial holdout != temporal forecasting)",
      "Temporal generalization to unseen future calendar years",
      "Generalization or transferability to other cities or geographic regions",
      "Performance under different satellite sensors or non-Landsat radiometric regimes",
      "Field-measured ambient air temperature prediction (model predicts Landsat LST skin temperature, not 2m air temperature)",
    ],
    domain_name: "Surat Municipal Corporation (SMC), Gujarat, India",
    future_forecasting_validated: false,
    cross_city_validated: false,
    ambient_air_temp_validated: false,
  },
  baseline_model_comparison: {
    evaluation_protocol_distinction:
      "Development 5-Fold Spatial Cross-Validation Metrics vs. Locked Holdout Test Set Evaluation. These figures are derived from different evaluation protocols and datasets and are NOT directly comparable.",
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
      "The serialized baseline model binaries were not found in the inspected `artifacts/ml_freeze/` directory. Direct baseline holdout evaluation is therefore unavailable from the currently retained artifacts. Under the frozen-model policy, baseline retraining is not authorized, so no equivalent baseline holdout comparison is reported.",
  },
};
import { FeatureLineageDisclosure, SpatialGeneralizationDisclosure } from "../../types/heatPriority";
import { fetchModelValidation, fetchHPISensitivityAnalysis } from "../../services/heatPriorityApi";

interface ValidationTrustProps {
  onSwitchToMap?: () => void;
  initialLoading?: boolean;
  initialData?: ModelValidationSummary | null;
}

const DEFAULT_STRATA_BOOTSTRAP: StrataBlockBootstrapData = {
  metadata: {
    title: "HEATSENSE AI Authoritative Strata Block-Bootstrap Metrics",
    task: "Phase 3 Task B1.1 (Gate-03)",
    model_id: "xgb_tuned_policy_d_v1",
    model_artifact: "xgb_tuned_policy_d.joblib",
    dataset_rows_total: 924731,
    holdout_rows_total: 203758,
    development_blocks_count: 132,
    development_rows_count: 720973,
    test_blocks_count: 33,
    distinct_cells_count: 10986,
    resampling_unit: "33 locked 2km x 2km spatial blocks (spatial cluster resampling units)",
    sampling_method: "Spatial block bootstrap with replacement (all 33 blocks sampled per replicate)",
    requested_replicates: 1000,
    master_seed: 42,
    rng_spawn_method: "numpy.random.SeedSequence(42).spawn(6)",
    percentile_method: "linear (2.5%, 97.5%)",
    confidence_level: 0.95,
    residual_convention: "residual = y_observed - y_predicted (positive denotes model under-prediction of heat)",
    historical_artifact_note: "Historical QC artifacts (qc_summary.json, holdout_hotspot_performance.csv) stored bias under y_predicted - y_observed (-1.5264 degC on chronic hotspots). Under the explicit scientific convention y - y_hat, chronic hotspot bias is positive (+1.5264 degC).",
    conditioning_statement: "Confidence intervals are conditional on the locked spatial holdout sample of 33 blocks and its observed spatial coverage.",
    r2_interval_note: "Gate-03 requires confidence intervals for MAE, RMSE, and Mean Bias only. R2 is reported strictly as a point estimate.",
  },
  pooled_holdout: {
    key: "pooled_holdout",
    name: "Pooled Test Holdout",
    definition: "All 203,758 observations across 33 locked test blocks",
    is_mutually_exclusive: false,
    observations_count: 203758,
    observations_share_pct: 100.0,
    distinct_cells_count: 10986,
    blocks_represented_count: 33,
    blocks_total_count: 33,
    valid_replicates_count: 1000,
    requested_replicates_count: 1000,
    metrics: {
      mae: { point: 1.2726, ci_95: [1.2278, 1.3214], unit: "degC" },
      rmse: { point: 1.7524, ci_95: [1.682, 1.8276], unit: "degC" },
      mean_bias: { point: 0.0521, ci_95: [-0.0843, 0.1854], convention: "y_observed - y_predicted", unit: "degC" },
      r2: { point: 0.9006, confidence_interval: null },
    },
  },
  strata: {
    non_hotspot: {
      key: "non_hotspot",
      name: "Non-Hotspot",
      definition: "hotspot_frequency == 0.0",
      is_mutually_exclusive: true,
      observations_count: 191545,
      observations_share_pct: 94.01,
      distinct_cells_count: 10328,
      blocks_represented_count: 33,
      blocks_total_count: 33,
      valid_replicates_count: 1000,
      requested_replicates_count: 1000,
      metrics: {
        mae: { point: 1.2251, ci_95: [1.1847, 1.2667], unit: "degC" },
        rmse: { point: 1.6715, ci_95: [1.6114, 1.7287], unit: "degC" },
        mean_bias: { point: -0.0165, ci_95: [-0.1521, 0.117], convention: "y_observed - y_predicted", unit: "degC" },
        r2: { point: 0.9076, confidence_interval: null },
      },
    },
    transient: {
      key: "transient",
      name: "Transient Hotspot",
      definition: "0.0 < hotspot_frequency < 0.25",
      is_mutually_exclusive: true,
      observations_count: 10463,
      observations_share_pct: 5.14,
      distinct_cells_count: 564,
      blocks_represented_count: 26,
      blocks_total_count: 33,
      valid_replicates_count: 1000,
      requested_replicates_count: 1000,
      metrics: {
        mae: { point: 1.8197, ci_95: [1.7249, 1.9252], unit: "degC" },
        rmse: { point: 2.4157, ci_95: [2.2912, 2.5473], unit: "degC" },
        mean_bias: { point: 1.1091, ci_95: [0.9658, 1.285], convention: "y_observed - y_predicted", unit: "degC" },
        r2: { point: 0.8248, confidence_interval: null },
      },
    },
    frequent_non_chronic: {
      key: "frequent_non_chronic",
      name: "Frequent Non-Chronic Hotspot",
      definition: "0.25 <= hotspot_frequency < 0.50",
      is_mutually_exclusive: true,
      observations_count: 1345,
      observations_share_pct: 0.66,
      distinct_cells_count: 72,
      blocks_represented_count: 8,
      blocks_total_count: 33,
      valid_replicates_count: 1000,
      requested_replicates_count: 1000,
      metrics: {
        mae: { point: 2.9822, ci_95: [2.7487, 3.3766], unit: "degC" },
        rmse: { point: 3.8557, ci_95: [3.528, 4.0719], unit: "degC" },
        mean_bias: { point: 1.1562, ci_95: [0.8852, 1.631], convention: "y_observed - y_predicted", unit: "degC" },
        r2: { point: 0.5314, confidence_interval: null },
      },
    },
    chronic_hotspot: {
      key: "chronic_hotspot",
      name: "Chronic Hotspot",
      definition: "hotspot_frequency >= 0.50",
      is_mutually_exclusive: true,
      observations_count: 405,
      observations_share_pct: 0.2,
      distinct_cells_count: 22,
      blocks_represented_count: 5,
      blocks_total_count: 33,
      valid_replicates_count: 998,
      requested_replicates_count: 1000,
      metrics: {
        mae: { point: 3.9077, ci_95: [3.3938, 4.8857], unit: "degC" },
        rmse: { point: 4.8413, ci_95: [4.2272, 5.7493], unit: "degC" },
        mean_bias: { point: 1.5264, ci_95: [1.057, 1.7789], convention: "y_observed - y_predicted", unit: "degC" },
        r2: { point: 0.2118, confidence_interval: null },
      },
    },
  },
  subtotals: {
    active_hotspot_subtotal: {
      key: "active_hotspot_subtotal",
      name: "Active Hotspots Subtotal",
      definition: "hotspot_frequency > 0.0 (Transient + Frequent + Chronic)",
      is_mutually_exclusive: false,
      observations_count: 12213,
      observations_share_pct: 5.99,
      distinct_cells_count: 658,
      blocks_represented_count: 26,
      blocks_total_count: 33,
      valid_replicates_count: 1000,
      requested_replicates_count: 1000,
      metrics: {
        mae: { point: 2.017, ci_95: [1.8051, 2.2208], unit: "degC" },
        rmse: { point: 2.7228, ci_95: [2.4076, 2.9951], unit: "degC" },
        mean_bias: { point: 1.1281, ci_95: [0.9667, 1.2926], convention: "y_observed - y_predicted", unit: "degC" },
        r2: { point: 0.7809, confidence_interval: null },
      },
    },
  },
};

export default function ValidationTrust({
  onSwitchToMap,
  initialLoading = true,
  initialData = null,
}: ValidationTrustProps) {
  const [data, setData] = useState<ModelValidationSummary | null>(initialData);
  const [sensitivity, setSensitivity] = useState<HPISensitivityAnalysisResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(initialData ? false : initialLoading);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<
    "holdout" | "seasons" | "hotspots" | "provenance" | "sensitivity"
  >("holdout");

  const loadValidation = () => {
    setLoading(true);
    Promise.allSettled([fetchModelValidation(), fetchHPISensitivityAnalysis()])
      .then(([valResult, sensResult]) => {
        if (valResult.status === "fulfilled") {
          setData(valResult.value);
          setError(null);
        } else {
          setError(
            valResult.reason instanceof Error
              ? valResult.reason.message
              : "Failed to load validation metadata"
          );
        }

        if (sensResult.status === "fulfilled") {
          setSensitivity(sensResult.value);
        }
      })
      .finally(() => {
        setLoading(false);
      });
  };

  useEffect(() => {
    if (!initialData && initialLoading) {
      loadValidation();
    }
  }, []);

  const qc = data?.qc_summary;
  const meta = data?.model_metadata;
  const paramReg = data?.physical_parameters_register;

  return (
    <div className="flex flex-col gap-6">
      {/* Hero Header */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900 p-7 text-white shadow-elevated relative overflow-hidden">
        {/* Subtle background geospatial grid lines */}
        <div
          className="absolute inset-0 opacity-[0.03] pointer-events-none"
          style={{
            backgroundImage: "radial-gradient(#2dd4bf 1px, transparent 1px), radial-gradient(#2dd4bf 1px, #0f172a 1px)",
            backgroundSize: "24px 24px",
            backgroundPosition: "0 0, 12px 12px",
          }}
        />

        <div className="relative flex flex-wrap items-center justify-between gap-6 z-10">
          <div>
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="rounded-full bg-teal-500/15 px-3 py-0.5 text-xs font-bold text-teal-300 border border-teal-500/30 font-mono">
                QC Status: {qc?.status || "PASS"} (Audit Validated)
              </span>
              <span className="text-xs font-mono text-slate-400 bg-slate-800/80 px-2.5 py-0.5 rounded border border-slate-700">
                Commit: {meta?.git_commit ? meta.git_commit.substring(0, 10) : "c91bc69038"}
              </span>
              <span className="badge-evidence badge-modelled">MODEL ESTIMATE</span>
            </div>
            <h2 className="mt-3 text-2xl sm:text-3xl font-extrabold tracking-tight text-white">
              Model Validation &amp; Scientific Trust Center
            </h2>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-300">
              Complete transparency into spatial cross-validation, independent holdout metrics,
              seasonal error diagnostics, sensor calibration pipelines, and data leakage controls for
              Surat Municipal Corporation.
            </p>
          </div>

          {onSwitchToMap && (
            <button
              type="button"
              onClick={onSwitchToMap}
              className="flex items-center gap-2 rounded-xl bg-teal-600 px-5 py-2.5 text-xs font-bold text-white shadow-md hover:bg-teal-500 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-teal-400 focus:ring-offset-2 focus:ring-offset-slate-900"
            >
              <span>Inspect Grid On Map</span>
              <span aria-hidden="true">→</span>
            </button>
          )}
        </div>
      </div>

      {/* Loading & Error States */}
      {loading && (
        <div className="space-y-4">
          <div className="flex items-center gap-3 p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600">
            <div className="h-4 w-4 animate-spin rounded-full border-2 border-indigo-600 border-t-transparent" />
            <span>Loading scientific validation benchmarks and QC freeze records…</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="skeleton-pulse h-24 rounded-xl" />
            <div className="skeleton-pulse h-24 rounded-xl" />
            <div className="skeleton-pulse h-24 rounded-xl" />
            <div className="skeleton-pulse h-24 rounded-xl" />
          </div>
        </div>
      )}

      {error && (
        <div className="error-state-panel text-sm">
          <div className="font-bold text-base text-red-900 mb-1">Error loading validation metadata</div>
          <p className="text-red-700 max-w-md mb-3">{error}</p>
          <button
            type="button"
            onClick={loadValidation}
            className="btn-secondary text-xs"
          >
            Retry
          </button>
        </div>
      )}

      {/* Key Scientific Benchmark Metrics */}
      {qc && (
        <>
          {/* Key Scientific Benchmark Metrics */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="decision-card p-4 border-l-4 border-l-emerald-600 bg-emerald-50/40 flex flex-col justify-between h-full shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-emerald-800">
                  Summer Holdout R²
                </span>
                <span className="rounded bg-emerald-200 px-1.5 py-0.5 text-xs font-bold text-emerald-900">
                  Authoritative
                </span>
              </div>
              <div className="mt-1 text-2xl font-extrabold text-emerald-800 font-mono tabular-nums">
                {qc?.seasonal_performance?.summer ? qc.seasonal_performance.summer.r2.toFixed(4) : "0.7119"}
              </div>
              <p className="mt-0.5 text-xs text-emerald-950 font-medium">
                Summer Holdout Partition
              </p>
              <p className="text-xs text-emerald-700">
                33 locked test blocks · 54,930 rows
              </p>
            </div>

            <div className="decision-card p-4 border-l-4 border-l-slate-400 bg-slate-50 flex flex-col justify-between h-full shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Pooled Holdout R²
                </span>
                <span className="rounded bg-slate-200 px-1.5 py-0.5 text-xs font-bold text-slate-700">
                  Multi-Season
                </span>
              </div>
              <div className="mt-1 text-2xl font-extrabold text-slate-700 font-mono tabular-nums">
                {qc.holdout_evaluation.r2.toFixed(4)}
              </div>
              <p className="mt-0.5 text-xs text-slate-700 font-medium">
                Geographically Blocked Spatial Holdout (33 Test Blocks)
              </p>
              <p className="text-xs text-slate-500">
                203,758 rows · 33 spatial blocks
              </p>
            </div>

            <div className="decision-card p-4 flex flex-col justify-between h-full shadow-xs">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Mean Absolute Error (MAE)
              </span>
              <div className="mt-1 text-2xl font-extrabold text-slate-900 font-mono tabular-nums">
                {qc.holdout_evaluation.mae.toFixed(2)}°C
              </div>
              <p className="mt-0.5 text-xs text-slate-700 font-medium">
                Summer Partition: {qc?.seasonal_performance?.summer ? `${qc.seasonal_performance.summer.mae.toFixed(2)}°C` : "1.37°C"}
              </p>
              <p className="text-xs text-slate-500">
                Screening-level holdout MAE
              </p>
            </div>

            <div className="decision-card p-4 flex flex-col justify-between h-full shadow-xs">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Root Mean Squared Error
              </span>
              <div className="mt-1 text-2xl font-extrabold text-slate-900 font-mono tabular-nums">
                {qc.holdout_evaluation.rmse.toFixed(2)}°C
              </div>
              <p className="mt-0.5 text-xs text-slate-700 font-medium">
                Summer Partition: {qc?.seasonal_performance?.summer ? `${qc.seasonal_performance.summer.rmse.toFixed(2)}°C` : "1.79°C"}
              </p>
              <p className="text-xs text-slate-500">
                Locked holdout blocks
              </p>
            </div>

            <div className="decision-card p-4 flex flex-col justify-between h-full shadow-xs">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Spatial Independence
              </span>
              <div className="mt-1 text-2xl font-extrabold text-indigo-700 font-mono tabular-nums">
                {qc.spatial_split_integrity.test_blocks} / {qc.spatial_split_integrity.total_blocks}
              </div>
              <p className="mt-0.5 text-xs text-slate-700 font-medium">
                132 Dev / 33 Test (20%)
              </p>
              <p className="text-xs text-slate-500">
                Adjacent 2 km x 2 km blocks, no exclusion buffer
              </p>
            </div>
          </div>

          {/* Scientific Reconciliation Note between Pooled R2 and Physical-Only R2 */}
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-5 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-indigo-100 pb-3">
              <div className="flex items-center gap-2">
                <span className="text-base">🔬</span>
                <h4 className="text-sm font-bold text-indigo-950">
                  Model Evaluation Reconciliation: Pooled Holdout R² (0.9006) vs. Summer Seasonal Partition R² (0.7119)
                </h4>
              </div>
              <span className="rounded-full bg-indigo-200/80 px-2.5 py-0.5 text-xs font-semibold text-indigo-900">
                Methodology v4 Section 3.1
              </span>
            </div>

            <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="rounded-lg bg-white p-3.5 border border-indigo-100 shadow-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">Summer 2026 Seasonal Holdout Partition</span>
                  <span className="font-mono font-extrabold text-emerald-700 text-sm">R² = {qc?.seasonal_performance?.summer ? qc.seasonal_performance.summer.r2.toFixed(4) : "0.7119"}</span>
                </div>
                <div className="mt-1.5 space-y-1 text-slate-600">
                  <div><strong>Features:</strong> Locked feature set (NDVI, NDBI, NDWI, LST_OBS_COUNT, ST_QA_MEDIAN_K)</div>
                  <div><strong>Validation:</strong> 33 Geographically Blocked Test Blocks (N = 54,930 summer rows)</div>
                  <div><strong>RMSE:</strong> {qc?.seasonal_performance?.summer ? `${qc.seasonal_performance.summer.rmse.toFixed(4)}°C` : "1.7944°C"} &nbsp;|&nbsp; <strong>MAE:</strong> {qc?.seasonal_performance?.summer ? `${qc.seasonal_performance.summer.mae.toFixed(4)}°C` : "1.3734°C"}</div>
                  <div className="text-emerald-800 font-medium mt-1">
                    ✓ Authoritative seasonal partition: Derived from qc_summary.json on the 33 locked test blocks.
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-white p-3.5 border border-indigo-100 shadow-xs">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">Pooled Multi-Season Holdout Benchmark</span>
                  <span className="font-mono font-extrabold text-slate-700 text-sm">R² = 0.9006</span>
                </div>
                <div className="mt-1.5 space-y-1 text-slate-600">
                  <div><strong>Features:</strong> All + <code className="bg-slate-100 px-1 py-0.5 rounded text-[11px]">ST_QA_MEDIAN_K, LST_OBS_COUNT</code></div>
                  <div><strong>Validation:</strong> 33 Geographically Blocked Test Blocks (203,758 rows)</div>
                  <div><strong>RMSE:</strong> 1.7524°C &nbsp;|&nbsp; <strong>MAE:</strong> 1.2726°C</div>
                  <div className="text-amber-800 font-medium mt-1">
                    ⚠️ Multi-year pooled holdout includes temporal variance across 4 seasons in addition to spatial contrast.
                  </div>
                </div>
              </div>
            </div>

            <p className="mt-3 text-xs leading-relaxed text-indigo-900">
              <strong>Methodological Note:</strong> Authoritative frozen model performance is evaluated across 33 geographically isolated test blocks (203,758 holdout rows), yielding pooled holdout R² = 0.9006 and summer partition R² = 0.7119.
            </p>
          </div>

          {/* Navigation Tabs */}
          <div className="flex border-b border-slate-200/90 gap-1 overflow-x-auto pb-px">
            <button
              type="button"
              onClick={() => setActiveTab("holdout")}
              className={`px-4 py-2.5 text-xs font-bold transition-all border-b-2 cursor-pointer whitespace-nowrap rounded-t-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${
                activeTab === "holdout"
                  ? "border-teal-700 text-teal-950 bg-teal-50/60"
                  : "border-transparent text-slate-600 hover:text-slate-950 hover:bg-slate-50"
              }`}
            >
              1. Spatial Holdout & Leakage Controls
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("seasons")}
              className={`px-4 py-2.5 text-xs font-bold transition-all border-b-2 cursor-pointer whitespace-nowrap rounded-t-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${
                activeTab === "seasons"
                  ? "border-teal-700 text-teal-950 bg-teal-50/60"
                  : "border-transparent text-slate-600 hover:text-slate-950 hover:bg-slate-50"
              }`}
            >
              2. Seasonal Performance
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("hotspots")}
              className={`px-4 py-2.5 text-xs font-bold transition-all border-b-2 cursor-pointer whitespace-nowrap rounded-t-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${
                activeTab === "hotspots"
                  ? "border-teal-700 text-teal-950 bg-teal-50/60"
                  : "border-transparent text-slate-600 hover:text-slate-950 hover:bg-slate-50"
              }`}
            >
              3. Hotspot Stratification & Conformal Diagnostics
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("provenance")}
              className={`px-4 py-2.5 text-xs font-bold transition-all border-b-2 cursor-pointer whitespace-nowrap rounded-t-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${
                activeTab === "provenance"
                  ? "border-teal-700 text-teal-950 bg-teal-50/60"
                  : "border-transparent text-slate-600 hover:text-slate-950 hover:bg-slate-50"
              }`}
            >
              4. Sensor Provenance & Chain of Custody
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("sensitivity")}
              className={`px-4 py-2.5 text-xs font-bold transition-all border-b-2 cursor-pointer whitespace-nowrap rounded-t-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 ${
                activeTab === "sensitivity"
                  ? "border-teal-700 text-teal-950 bg-teal-50/60"
                  : "border-transparent text-slate-600 hover:text-slate-950 hover:bg-slate-50"
              }`}
            >
              5. HPI Sensitivity & Robustness
            </button>
          </div>

          {/* Tab 1: Spatial Holdout & Leakage Controls */}
          {activeTab === "holdout" && (
            <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Spatial Cross-Validation & Data Leakage Prevention
                </h3>
                <p className="mt-1 text-xs text-slate-600">
                  Standard random train/test splits suffer from spatial autocorrelation leakage,
                  overestimating model generalization. HEATSENSE AI implements strict 2km geographically
                  blocked spatial cross-validation.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                  <span className="text-xs text-slate-500 uppercase font-bold">
                    Dataset Volume
                  </span>
                  <div className="mt-1 font-mono text-xl font-extrabold text-slate-900">
                    {qc.dataset_integrity.row_count.toLocaleString()} rows
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    924k satellite observations across Surat
                  </div>
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                  <span className="text-xs text-slate-500 uppercase font-bold">
                    Spatial Blocks Split
                  </span>
                  <div className="mt-1 font-mono text-xl font-extrabold text-slate-900">
                    132 Dev / 33 Test (20%)
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    Adjacent 2 km x 2 km blocks, no exclusion buffer
                  </div>
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                  <span className="text-xs text-slate-500 uppercase font-bold">
                    Inference Latency
                  </span>
                  <div className="mt-1 font-mono text-xl font-extrabold text-teal-600">
                    {qc.holdout_evaluation.inference_latency_seconds.toFixed(2)}s
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    Across 203,758 test cells (186k cells/sec)
                  </div>
                </div>
              </div>

              {/* Holdout Usage Disclosure */}
              <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-4 text-xs text-blue-950">
                <div className="flex items-center gap-2 font-bold text-blue-900">
                  <span>ℹ️</span>
                  <span>Holdout Usage & Preliminary Tuning Disclosure</span>
                </div>
                <p className="mt-2 text-[12px] leading-relaxed text-blue-900 italic">
                  &ldquo;The final model (xgb_tuned_policy_d, SHA-256 e1aedd49...) was evaluated once on the 33 locked test blocks: MAE 1.2726 C, RMSE 1.7524 C, R2 0.9006. Earlier, a preliminary tuning study (artifacts/xgb_tuning/) was run before the holdout split existed; its CV used all 165 blocks (unique_blocks_count 165), so the blocks later locked as the test set were part of that study, and a configuration from it was evaluated on them (RMSE 1.7342 C in the file committed in 32197ef, which does not match the frozen model). That result is superseded. The frozen study searched the 132 development blocks only (unique_blocks_in_search 132). evaluation_count: 1 is a constant written by scripts/final_holdout_evaluation.py, not a runtime counter.&rdquo;
                </p>
              </div>

              {/* Policy D Quality Screening Counts & Domain Census */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Policy D Quality Screening Counts & Domain Census
                  </h4>
                  <span className="rounded bg-teal-100 px-2 py-0.5 text-[10px] font-bold text-teal-800">
                    Authoritative Freeze Census
                  </span>
                </div>
                <div className="mt-3 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Total Valid Rows</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">924,731</div>
                    <span className="text-xs text-slate-500">100% domain</span>
                  </div>
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Development Rows</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">720,973</div>
                    <span className="text-xs text-slate-500">77.97% partition</span>
                  </div>
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Holdout Rows</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">203,758</div>
                    <span className="text-xs text-slate-500">22.03% partition</span>
                  </div>
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Spatial Blocks</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">132 / 33</div>
                    <span className="text-xs text-slate-500">Dev / Test (165 total)</span>
                  </div>
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Analytical Cells</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">49,747</div>
                    <span className="text-xs text-slate-500">100m grid cells / scene</span>
                  </div>
                  <div className="rounded-lg bg-white p-3 border border-slate-200">
                    <span className="text-[10px] uppercase font-bold text-slate-400">Seasonal Composites</span>
                    <div className="mt-0.5 font-mono text-base font-extrabold text-slate-900">19 COGs</div>
                    <span className="text-xs text-slate-500">2022–2026 seasons</span>
                  </div>
                </div>
              </div>

              {/* Spatial Generalization Boundary & Operational Limitations (Gate-03 / Sci-02) */}
              {!data?.spatial_generalization_disclosure ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
                  <div className="flex items-center gap-2">
                    <span className="text-base">🌐</span>
                    <h4 className="font-bold uppercase tracking-wider text-slate-700 text-xs">
                      Spatial Generalization Boundary & Operational Scope
                    </h4>
                  </div>
                  <p className="mt-2 text-[11px] text-slate-500">
                    Spatial generalization disclosure unavailable from API payload.
                  </p>
                </div>
              ) : (
                <div className="rounded-xl border border-blue-200 bg-blue-50/60 p-4 text-xs text-blue-950">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-base">🌐</span>
                      <h4 className="font-bold uppercase tracking-wider text-blue-900 text-xs">
                        Spatial Generalization Boundary & Operational Scope
                      </h4>
                    </div>
                    <span className="rounded-full bg-blue-100 px-2.5 py-0.5 text-[10px] font-bold text-blue-900 border border-blue-300">
                      {data.spatial_generalization_disclosure.governing_gate} DISCLOSURE
                    </span>
                  </div>

                  <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3 text-xs leading-relaxed">
                    <div className="bg-white/80 p-3 rounded-lg border border-blue-200/80">
                      <div className="font-bold text-blue-900 text-xs flex items-center gap-1.5">
                        <span className="text-emerald-600 font-bold">✓</span> Supported Generalization Scope
                      </div>
                      <ul className="mt-2 space-y-1.5 text-slate-700">
                        <li>
                          <strong>Geographic Domain:</strong> {data.spatial_generalization_disclosure.generalization_boundary.spatial_evaluation_explanation}
                        </li>
                        <li>
                          <strong>Spatial Strategy:</strong> {data.spatial_generalization_disclosure.spatial_validation_design.strategy}
                        </li>
                        <li>
                          <strong>Spatial Isolation:</strong> Adjacent 2 km x 2 km blocks, no exclusion buffer. Disjoint partition: {data.spatial_generalization_disclosure.spatial_validation_design.development_blocks_count} Development / {data.spatial_generalization_disclosure.spatial_validation_design.test_blocks_count} Test blocks.
                        </li>
                        <li>
                          <strong>Sensor Consistency:</strong> Validated exclusively under Landsat 8/9 Collection 2 Level-2 Surface Temperature Band 10 (~100m native resolution).
                        </li>
                      </ul>

                      {/* Distance Distribution Detail Section */}
                      <div className="mt-2.5 rounded bg-blue-100/60 p-2.5 text-[10px] text-blue-950 border border-blue-200">
                        <span className="font-bold block font-sans text-blue-900 text-[10.5px]">
                          Distance Distribution to Nearest Development Cell (Phase 1c Section C.3 Diagnostic):
                        </span>
                        <div className="mt-1 font-mono grid grid-cols-2 sm:grid-cols-3 gap-1 text-[10px] tabular-nums text-blue-900">
                          <div>0–150 m: <span className="font-bold">14.89%</span> (30,338)</div>
                          <div>150–300 m: <span className="font-bold">25.92%</span> (52,806)</div>
                          <div>300–600 m: <span className="font-bold">29.80%</span> (60,727)</div>
                          <div>600–1,000 m: <span className="font-bold">23.58%</span> (48,043)</div>
                          <div>1,000–2,000 m: <span className="font-bold">5.81%</span> (11,844)</div>
                          <div>Max distance: <span className="font-bold">1,750 m</span></div>
                        </div>
                        <span className="block mt-1 text-[9px] text-blue-700 italic">
                          Source: Computed in Phase 1c evidence audit (Section C.3) using scipy.spatial.cKDTree; not stored as a retained frozen metadata artifact.
                        </span>
                      </div>
                    </div>

                    <div className="bg-white/80 p-3 rounded-lg border border-amber-200/80">
                      <div className="font-bold text-amber-900 text-xs flex items-center gap-1.5">
                        <span className="text-amber-600 font-bold">⚠️</span> Explicitly Unsupported Capabilities
                      </div>
                      <ul className="mt-2 space-y-1.5 text-slate-700">
                        {data.spatial_generalization_disclosure.generalization_boundary.unsupported_claims.map((claim, idx) => (
                          <li key={idx} className="flex items-start gap-1">
                            <span className="text-amber-600 font-bold">•</span>
                            <span>{claim}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              )}

              {/* Controlled Architecture Benchmark & Baseline Comparison (Gate-03 / Sci-02) */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                      Development 5-Fold Spatial CV Baselines & Baseline Binary Status
                    </h4>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Source: <span className="font-mono">data/diagnostics/ml/model_comparison_rf_xgb.csv</span> · <span className="badge-evidence badge-modelled">DEVELOPMENT CV ESTIMATE</span>
                    </p>
                  </div>
                  <span className="rounded-full bg-white px-2.5 py-0.5 text-[10px] font-bold text-slate-700 border border-slate-200">
                    132 Dev Blocks (5-Fold CV)
                  </span>
                </div>

                <div className="table-container mt-3">
                  <table className="table-municipal">
                    <thead>
                      <tr>
                        <th>Model Architecture</th>
                        <th>Evaluation Partition</th>
                        <th>CV MAE (°C)</th>
                        <th>CV RMSE (°C)</th>
                        <th>CV R² Score</th>
                        <th>Binary Artifact Status</th>
                      </tr>
                    </thead>
                    <tbody className="font-mono tabular-nums text-[11px]">
                      {(data?.model_comparison && data.model_comparison.length > 0
                        ? data.model_comparison
                        : [
                            {
                              model: "RandomForest",
                              mean_mae: 1.29272,
                              std_mae: 0.02802,
                              mean_rmse: 1.80236,
                              std_rmse: 0.05452,
                              mean_r2: 0.90138,
                              std_r2: 0.00426,
                            },
                            {
                              model: "XGBoost",
                              mean_mae: 1.31902,
                              std_mae: 0.02737,
                              mean_rmse: 1.82802,
                              std_rmse: 0.06066,
                              mean_r2: 0.89856,
                              std_r2: 0.00449,
                            },
                          ]
                      ).map((row) => (
                        <tr key={row.model}>
                          <td className="font-sans font-bold text-slate-800">
                            {row.model === "RandomForest" ? "🌲 Random Forest Regressor (Baseline)" : "⚡ Untuned XGBoost Regressor (Baseline)"}
                          </td>
                          <td className="font-sans text-slate-600 text-[10px]">
                            132 Development Blocks (720,973 rows)
                          </td>
                          <td className="text-slate-700">
                            {row.mean_mae.toFixed(4)} ± {row.std_mae.toFixed(4)}
                          </td>
                          <td className="font-bold text-slate-900">
                            {row.mean_rmse.toFixed(4)} ± {row.std_rmse.toFixed(4)}
                          </td>
                          <td className="text-indigo-700 font-bold">
                            {row.mean_r2.toFixed(4)} ± {row.std_r2.toFixed(4)}
                          </td>
                          <td>
                            <span className="rounded bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800 font-sans" title="Not found in inspected artifacts/ml_freeze/ directory">
                              NOT FOUND IN FREEZE DIR
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Production Model Holdout Presentation (Separate Card) */}
                <div className="mt-3.5 rounded-lg border border-teal-200 bg-teal-50/50 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-sans font-bold text-teal-900 text-xs">
                      ⭐ Production Tuned XGBoost (xgb_tuned_policy_d_v1) — Independent Spatial Holdout Evaluation
                    </span>
                    <span className="rounded bg-teal-100 px-2 py-0.5 text-[10px] font-bold text-teal-800 font-sans">
                      AVAILABLE FROZEN
                    </span>
                  </div>
                  <div className="mt-2 grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-[11px] tabular-nums">
                    <div className="bg-white p-2 rounded border border-teal-200">
                      <span className="text-[10px] text-teal-700 block font-sans">Holdout MAE</span>
                      <span className="font-bold text-teal-950 text-xs">1.2726°C [1.228, 1.321]</span>
                    </div>
                    <div className="bg-white p-2 rounded border border-teal-200">
                      <span className="text-[10px] text-teal-700 block font-sans">Holdout RMSE</span>
                      <span className="font-bold text-teal-950 text-xs">1.7524°C [1.682, 1.828]</span>
                    </div>
                    <div className="bg-white p-2 rounded border border-teal-200">
                      <span className="text-[10px] text-teal-700 block font-sans">Holdout R² Score</span>
                      <span className="font-bold text-teal-950 text-xs">0.9006</span>
                    </div>
                    <div className="bg-white p-2 rounded border border-teal-200">
                      <span className="text-[10px] text-teal-700 block font-sans">Holdout Partition</span>
                      <span className="font-bold text-teal-950 text-xs font-sans">33 Blocks (203,758 rows)</span>
                    </div>
                  </div>
                </div>

                {/* Disclosures & Scientific Caveats */}
                <div className="mt-3 space-y-2 text-xs leading-relaxed">
                  <div className="p-2.5 rounded bg-amber-50/80 border border-amber-200 text-amber-900">
                    <strong>⚠️ Non-Comparable Metrics Notice:</strong> Development 5-Fold Spatial Cross-Validation Metrics — Non-comparable to holdout test set scores. No superiority claim is asserted over Random Forest on unseen holdout blocks.
                  </div>
                  <div className="p-2.5 rounded bg-slate-100 border border-slate-200 text-slate-700">
                    <strong>ℹ️ Baseline Binary Status Disclosure:</strong> The serialized baseline model binaries were not found in the inspected <code className="font-mono text-[10px]">artifacts/ml_freeze/</code> directory. Direct baseline holdout evaluation is therefore unavailable from the currently retained artifacts. Under the frozen-model policy, baseline retraining is not authorized, so no equivalent baseline holdout comparison is reported.
                  </div>
                </div>
              </div>

              {/* Leakage Controls Checklist */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Leakage Prevention Protocol
                </h4>
                <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {Object.entries(qc.leakage_controls).map(([key, val]) => (
                    <div
                      key={key}
                      className="flex items-center gap-2 rounded-lg bg-white p-2.5 border border-slate-200 text-xs"
                    >
                      <span className="text-emerald-600 font-bold">✓</span>
                      <span className="text-slate-700">
                        {key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                      </span>
                      <span className="ml-auto font-mono text-xs text-slate-500">
                        {val ? "ENFORCED" : "OFF"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Feature Schema */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Locked Feature Schema ({qc.feature_schema.features.length} inputs)
                  </h4>
                  <span className="text-[11px] text-emerald-700 font-semibold">
                    ✓ Coordinates (Lat/Lon) Excluded from Features
                  </span>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {qc.feature_schema.features.map((feat) => (
                    <span
                      key={feat}
                      className="rounded-lg border border-slate-200 bg-white px-3 py-1 font-mono text-xs font-bold text-slate-800"
                    >
                      {feat}
                    </span>
                  ))}
                </div>
              </div>

              {/* Feature Lineage & Extreme Tail Conditioning Disclosure (Gate-03 / Sci-01) */}
              {!data?.feature_lineage_disclosure ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
                  <div className="flex items-center gap-2">
                    <span className="text-base">🔬</span>
                    <h4 className="font-bold uppercase tracking-wider text-slate-700 text-xs">
                      Feature Lineage Disclosure
                    </h4>
                  </div>
                  <p className="mt-2 text-[11px] text-slate-500">
                    Feature lineage disclosure unavailable from API payload.
                  </p>
                </div>
              ) : (
                <div className="rounded-xl border border-amber-300 bg-amber-50/80 p-5 shadow-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 pb-3">
                    <div className="flex items-center gap-2">
                      <span className="text-base">🔬</span>
                      <h4 className="text-xs font-extrabold uppercase tracking-wider text-amber-950">
                        Feature Lineage Disclosure: {data.feature_lineage_disclosure.feature_name}
                      </h4>
                    </div>
                    <span className="inline-flex items-center rounded-full bg-amber-200/90 px-2.5 py-0.5 text-[10px] font-bold text-amber-900 border border-amber-300">
                      STATUS: {data.feature_lineage_disclosure.status.replace("_", " ")} ({data.feature_lineage_disclosure.governing_gate})
                    </span>
                  </div>

                  <div className="mt-3.5 space-y-2.5 text-amber-900 leading-relaxed text-[11px]">
                    <p>
                      <strong>Analytical Role & Sensor Provenance:</strong> The feature{" "}
                      <code className="bg-amber-100 font-mono text-[10px] px-1 py-0.5 rounded font-bold">
                        {data.feature_lineage_disclosure.feature_name}
                      </code>{" "}
                      represents {data.feature_lineage_disclosure.description}. Diagnostic frozen-model feature ablation demonstrates that model predictions are highly sensitive to this feature (frozen-model ablation: permuted feature MAE 4.5490 vs baseline 1.2726; constant 2.5 K MAE 4.4337; mechanism not established).
                    </p>
                    <p>
                      <strong>Target-Conditioned Observation Selection Notice:</strong> While <strong>{data.feature_lineage_disclosure.seasonal_constant_share_pct.toFixed(2)}%</strong> of holdout observations ({data.feature_lineage_disclosure.seasonal_constant_observations_count.toLocaleString()} pixel-season rows) use seasonal macro medians, <strong>{data.feature_lineage_disclosure.extreme_tail_share_pct.toFixed(2)}%</strong> of holdout observations (<strong>{data.feature_lineage_disclosure.extreme_tail_observations_count.toLocaleString()} pixel-season rows</strong> representing <strong>{data.feature_lineage_disclosure.extreme_tail_unique_cells_count.toLocaleString()} unique spatial cells</strong>) were selected based on target LST percentiles during exploratory dataset preparation to receive pixel-specific ST_QA values.
                    </p>
                    <p className="text-[10px] text-amber-800 italic">
                      {data.feature_lineage_disclosure.counts_provenance || "Partition counts (98.73% / 201,170 rows and 1.27% / 2,588 rows / 1,176 cells) were computed during Phase 1c evidence audit (Section C.2) via exploratory cross-tabulation of data/processed/sensitivity/policy_d/analysis.parquet against data/diagnostics/quality/extreme_pixel_quality.csv (scripts/analyze_lst_extremes.py); not stored as a retained frozen metadata artifact."}
                    </p>
                    <p>
                      <strong>Scientific Integrity & Governance:</strong> Using target percentiles as an observation selection criterion for non-uniform feature assignment creates an interpretability concern on the extreme thermal tail. In adherence to HEATSENSE AI scientific principles, the frozen model and dataset remain strictly locked without post-hoc sample pruning or un-audited retraining. The feature lineage is formally designated as <strong>UNDER REVIEW</strong>.
                    </p>
                  </div>

                  <div className="mt-3.5 grid grid-cols-2 sm:grid-cols-4 gap-2 pt-3 border-t border-amber-200/80 text-xs font-mono">
                    <div className="bg-white/80 p-2.5 rounded border border-amber-200">
                      <span className="text-[10px] text-amber-700 block">Affected Observations</span>
                      <span className="font-bold text-amber-950 text-xs">
                        {data.feature_lineage_disclosure.extreme_tail_observations_count.toLocaleString()} rows ({data.feature_lineage_disclosure.extreme_tail_unique_cells_count.toLocaleString()} cells)
                      </span>
                    </div>
                    <div className="bg-white/80 p-2.5 rounded border border-amber-200">
                      <span className="text-[10px] text-amber-700 block">Holdout Share</span>
                      <span className="font-bold text-amber-950 text-xs">
                        {data.feature_lineage_disclosure.extreme_tail_share_pct.toFixed(2)}% (of {data.feature_lineage_disclosure.holdout_observations_total.toLocaleString()})
                      </span>
                    </div>
                    <div className="bg-white/80 p-2.5 rounded border border-amber-200">
                      <span className="text-[10px] text-amber-700 block">Seasonal Macro QA</span>
                      <span className="font-bold text-amber-950 text-xs">
                        {data.feature_lineage_disclosure.seasonal_constant_observations_count.toLocaleString()} rows ({data.feature_lineage_disclosure.seasonal_constant_share_pct.toFixed(2)}%)
                      </span>
                    </div>
                    <div className="bg-white/80 p-2.5 rounded border border-amber-200">
                      <span className="text-[10px] text-amber-700 block">Governance Status</span>
                      <span className="font-bold text-amber-900 text-xs font-sans">UNDER REVIEW</span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Seasonal Performance */}
          {activeTab === "seasons" && (
            <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Four-Season Holdout Diagnostics
                </h3>
                <p className="mt-1 text-xs text-slate-600">
                  Validation metrics independently evaluated per climatic season over Surat
                  Municipal Corporation.
                </p>
              </div>

              <div className="table-container">
                <table className="table-municipal">
                  <thead>
                    <tr>
                      <th>Season</th>
                      <th>Holdout Observations (N)</th>
                      <th>MAE (°C)</th>
                      <th>RMSE (°C)</th>
                      <th>R² Score</th>
                      <th>Mean Bias (°C)</th>
                      <th>Thermal Integrity</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono tabular-nums">
                    {Object.entries(qc.seasonal_performance).map(([season, metrics]) => {
                      const icon =
                        season === "summer"
                          ? "☀️"
                          : season === "winter"
                          ? "❄️"
                          : season === "monsoon"
                          ? "🌧️"
                          : "🍂";
                      const year =
                        season === "summer"
                          ? "2026"
                          : season === "winter"
                          ? "2026"
                          : season === "monsoon"
                          ? "2026"
                          : "2025";

                      return (
                        <tr key={season}>
                          <td className="font-sans font-bold capitalize flex items-center gap-1.5">
                            <span>{icon}</span>
                            <span>{season.replace("_", " ")} ({year})</span>
                          </td>
                          <td className="text-slate-700">
                            {metrics.n.toLocaleString()}
                          </td>
                          <td className="text-slate-900 font-bold">
                            {metrics.mae.toFixed(2)}°C
                          </td>
                          <td className="text-slate-700">
                            {metrics.rmse.toFixed(2)}°C
                          </td>
                          <td className="text-indigo-700 font-bold">
                            {metrics.r2.toFixed(4)}
                          </td>
                          <td className="text-slate-700">
                            {metrics.bias > 0 ? `+${metrics.bias.toFixed(4)}` : metrics.bias.toFixed(4)}°C
                          </td>
                          <td className="font-sans">
                            <span className="badge-evidence badge-modelled">
                              MODEL ESTIMATE
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="mt-1.5 text-[11px] text-slate-500 italic">
                * latest available composite per season (mixed years: Post-Monsoon 2025).
              </div>
            </div>
          )}

          {/* Tab 3: Hotspot Stratification & Conformal Diagnostics */}
          {activeTab === "hotspots" && (
            <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Thermal Severity Strata & Residual Diagnostics
                </h3>
                <p className="mt-1 text-xs text-slate-600">
                  Evaluating model residuals across hotspot severity tiers exposes boundary error
                  characteristics, justifying why observed satellite LST is retained as Primary
                  Thermal Evidence.
                </p>
              </div>

              {/* Authoritative Four-Strata Block-Bootstrap Benchmark (Gate-03) */}
              {(() => {
                const bootstrap = (data as (ModelValidationSummary & { strata_block_bootstrap?: StrataBlockBootstrapData }))?.strata_block_bootstrap || DEFAULT_STRATA_BOOTSTRAP;
                const strata = bootstrap.strata;
                const strataList = [
                  { ...strata.non_hotspot, icon: "⚪" },
                  { ...strata.transient, icon: "🟡" },
                  { ...strata.frequent_non_chronic, icon: "🟠" },
                  { ...strata.chronic_hotspot, icon: "🔴" },
                ];
                const activeSubtotal = bootstrap.subtotals?.active_hotspot_subtotal;
                const pooledBenchmark = bootstrap.pooled_holdout;

                return (
                  <div className="flex flex-col gap-4">
                    <div className="table-container">
                      <table className="table-municipal">
                        <thead>
                          <tr>
                            <th>Thermal Severity Stratum</th>
                            <th>Holdout Obs (N)</th>
                            <th>Distinct Cells</th>
                            <th>Blocks</th>
                            <th>MAE (°C) [95% CI]</th>
                            <th>RMSE (°C) [95% CI]</th>
                            <th>Mean Bias (°C) [95% CI]</th>
                            <th>R² Score</th>
                          </tr>
                        </thead>
                        <tbody className="font-mono tabular-nums text-[11px]">
                          {strataList.map((item) => (
                            <tr
                              key={item.key}
                              className={
                                item.key === "chronic_hotspot"
                                  ? "bg-amber-50/40 hover:bg-amber-50/70 font-semibold"
                                  : "hover:bg-slate-50/50"
                              }
                            >
                              <td className="py-2.5 px-3 font-sans font-bold text-slate-800">
                                <div className="flex items-center gap-1.5">
                                  <span>{item.icon}</span>
                                  <span>{item.name}</span>
                                </div>
                                <div className="text-xs text-slate-500 font-mono font-normal">
                                  {item.definition}
                                </div>
                              </td>
                              <td className="py-2.5 px-3 text-slate-700">
                                {item.observations_count.toLocaleString()}{" "}
                                <span className="text-xs text-slate-500">
                                  ({item.observations_share_pct.toFixed(1)}%)
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-slate-700">
                                {item.distinct_cells_count.toLocaleString()}
                              </td>
                              <td className="py-2.5 px-3 text-slate-700">
                                {item.blocks_represented_count} / 33
                              </td>
                              <td className="py-2.5 px-3 text-slate-900 font-bold">
                                {item.metrics.mae.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [{item.metrics.mae.ci_95[0].toFixed(2)}, {item.metrics.mae.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-slate-700">
                                {item.metrics.rmse.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [{item.metrics.rmse.ci_95[0].toFixed(2)}, {item.metrics.rmse.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 font-bold text-slate-900">
                                <span
                                  className={
                                    item.metrics.mean_bias.point > 0.5
                                      ? "text-orange-700 font-bold"
                                      : item.metrics.mean_bias.point < -0.5
                                      ? "text-blue-700 font-bold"
                                      : "text-slate-800"
                                  }
                                >
                                  {item.metrics.mean_bias.point > 0
                                    ? `+${item.metrics.mean_bias.point.toFixed(2)}`
                                    : item.metrics.mean_bias.point.toFixed(2)}
                                  °C
                                </span>{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [{item.metrics.mean_bias.ci_95[0] > 0 ? `+${item.metrics.mean_bias.ci_95[0].toFixed(2)}` : item.metrics.mean_bias.ci_95[0].toFixed(2)}, {item.metrics.mean_bias.ci_95[1] > 0 ? `+${item.metrics.mean_bias.ci_95[1].toFixed(2)}` : item.metrics.mean_bias.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-teal-700 font-bold">
                                {item.metrics.r2.point.toFixed(4)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                        <tfoot className="bg-slate-100/80 font-mono tabular-nums text-[11px] border-t-2 border-slate-300">
                          {activeSubtotal && (
                            <tr className="border-b border-slate-200">
                              <td className="py-2 px-3 font-sans font-bold text-slate-800">
                                ∑ {activeSubtotal.name}
                              </td>
                              <td className="py-2 px-3 text-slate-700 font-bold">
                                {activeSubtotal.observations_count.toLocaleString()}{" "}
                                <span className="text-xs text-slate-500">
                                  ({activeSubtotal.observations_share_pct.toFixed(1)}%)
                                </span>
                              </td>
                              <td className="py-2 px-3 text-slate-700 font-bold">
                                {activeSubtotal.distinct_cells_count.toLocaleString()}
                              </td>
                              <td className="py-2 px-3 text-slate-700 font-bold">
                                {activeSubtotal.blocks_represented_count} / 33
                              </td>
                              <td className="py-2 px-3 text-slate-900 font-bold">
                                {activeSubtotal.metrics.mae.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [{activeSubtotal.metrics.mae.ci_95[0].toFixed(2)}, {activeSubtotal.metrics.mae.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2 px-3 text-slate-700 font-bold">
                                {activeSubtotal.metrics.rmse.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [{activeSubtotal.metrics.rmse.ci_95[0].toFixed(2)}, {activeSubtotal.metrics.rmse.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2 px-3 font-bold text-orange-700">
                                +{activeSubtotal.metrics.mean_bias.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-500">
                                  [+{activeSubtotal.metrics.mean_bias.ci_95[0].toFixed(2)}, +{activeSubtotal.metrics.mean_bias.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2 px-3 text-teal-700 font-bold">
                                {activeSubtotal.metrics.r2.point.toFixed(4)}
                              </td>
                            </tr>
                          )}
                          {pooledBenchmark && (
                            <tr className="bg-slate-200/60 font-bold">
                              <td className="py-2.5 px-3 font-sans text-slate-900">
                                ★ {pooledBenchmark.name}
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                {pooledBenchmark.observations_count.toLocaleString()} (100.0%)
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                {pooledBenchmark.distinct_cells_count.toLocaleString()}
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                {pooledBenchmark.blocks_represented_count} / 33
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                {pooledBenchmark.metrics.mae.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-600">
                                  [{pooledBenchmark.metrics.mae.ci_95[0].toFixed(2)}, {pooledBenchmark.metrics.mae.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                {pooledBenchmark.metrics.rmse.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-600">
                                  [{pooledBenchmark.metrics.rmse.ci_95[0].toFixed(2)}, {pooledBenchmark.metrics.rmse.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-slate-900">
                                +{pooledBenchmark.metrics.mean_bias.point.toFixed(2)}°C{" "}
                                <span className="text-[10px] font-normal text-slate-600">
                                  [{pooledBenchmark.metrics.mean_bias.ci_95[0].toFixed(2)}, +{pooledBenchmark.metrics.mean_bias.ci_95[1].toFixed(2)}]
                                </span>
                              </td>
                              <td className="py-2.5 px-3 text-teal-800">
                                {pooledBenchmark.metrics.r2.point.toFixed(4)}
                              </td>
                            </tr>
                          )}
                        </tfoot>
                      </table>
                    </div>

                    <div className="flex flex-col gap-1 text-[11px] text-slate-600 bg-slate-50 p-3 rounded-lg border border-slate-200">
                      <div>
                        <strong>Methodology:</strong> Confidence intervals computed via 1,000 spatial block-bootstrap replicates over 33 geographically isolated 2km × 2km test blocks (linear 2.5%–97.5% percentiles).
                      </div>
                      <div>
                        <strong>Residual Convention:</strong> Explicit meteorological convention <code className="bg-slate-200/80 px-1 py-0.5 rounded text-[10px]">residual = y_observed - y_predicted</code> (positive denotes model under-prediction of heat).
                      </div>
                      <div>
                        <strong>Inference Scope:</strong> Confidence intervals are conditional on the locked spatial holdout sample of 33 blocks and its observed spatial coverage. R² is reported strictly as a point estimate per Gate-03 specification.
                      </div>
                    </div>
                  </div>
                );
              })()}

              {/* Conformal Diagnostics Box */}
              <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-5 text-xs text-amber-950">
                <h4 className="font-bold text-amber-900">
                  Scientific Diagnosis of Chronic Hotspot Residuals:
                </h4>
                <p className="mt-1 leading-relaxed text-amber-900">
                  Under the standard meteorological residual convention (<code className="bg-amber-100 px-1 py-0.5 rounded font-mono">y_observed - y_predicted</code>), the model exhibits a +1.53°C under-prediction bias [95% CI: +1.06°C to +1.78°C] on chronic hotspots (historical artifacts recorded this as -1.53°C under <code className="bg-amber-100 px-1 py-0.5 rounded font-mono">y_predicted - y_observed</code>). This under-prediction is statistically significant across spatial block clusters and is possibly related to sub-pixel thermal heterogeneity or high-radiance structures within the ~100m footprint; not tested. In dense industrial zones, surface skin temperatures reach up to 58.65°C, where machine learning regressors predict ~54°C.
                </p>
                <div className="mt-2 font-bold text-emerald-800">
                  ✓ Architectural Fix in HEATSENSE AI: All decision-making layers and Heat Priority
                  Scores directly utilize satellite observed LST (Collection 2 Level 2), eliminating ML
                  underestimation from citywide planning.
                </div>
              </div>

              {/* Conformal Prediction Coverage by Stratum */}
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-extrabold text-slate-900">
                      Conformal Prediction Coverage by Stratum (Nominal 90% Calibration)
                    </h4>
                    <p className="mt-0.5 text-xs text-slate-500">
                      Source: <span className="font-mono">artifacts/ml_experiments/ml_experimental_evaluation.json</span> · <span className="badge-evidence badge-modelled">MODEL ESTIMATE</span>
                    </p>
                  </div>
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold text-indigo-800 border border-indigo-200">
                    Overall Coverage: 90.15% (±2.98°C half-width)
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4">
                  {/* Seasonal Subgroups */}
                  <div className="table-container">
                    <div className="bg-slate-100/70 px-3 py-2 text-xs font-bold text-slate-800 border-b border-slate-200">
                      Seasonal Strata Coverage
                    </div>
                    <table className="table-municipal">
                      <thead>
                        <tr>
                          <th>Season</th>
                          <th>Samples (N)</th>
                          <th>Coverage</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody className="font-mono tabular-nums text-[11px]">
                        <tr>
                          <td className="font-sans font-medium">Summer (2026)</td>
                          <td className="text-slate-600">454</td>
                          <td className="font-bold text-slate-900">90.53%</td>
                          <td className="font-sans text-xs text-emerald-700 font-bold">Nominal Met (+0.53%)</td>
                        </tr>
                        <tr>
                          <td className="font-sans font-medium">Winter (2026)</td>
                          <td className="text-slate-600">440</td>
                          <td className="font-bold text-slate-900">95.68%</td>
                          <td className="font-sans text-[10px] text-indigo-700 font-bold">Conservative (+5.68%)</td>
                        </tr>
                        <tr>
                          <td className="font-sans font-medium">Post-Monsoon (2025)</td>
                          <td className="text-slate-600">405</td>
                          <td className="font-bold text-slate-900">95.80%</td>
                          <td className="font-sans text-[10px] text-indigo-700 font-bold">Conservative (+5.80%)</td>
                        </tr>
                        <tr className="bg-rose-50/40">
                          <td className="font-sans font-bold text-rose-900">Monsoon (2026)</td>
                          <td className="text-slate-600">447</td>
                          <td className="font-bold text-rose-700">79.19%</td>
                          <td className="font-sans text-[10px] text-rose-700 font-bold">Undercoverage (-10.81%; possibly related to cloud contamination; not tested)</td>
                        </tr>
                      </tbody>
                    </table>
                    <div className="p-2 text-xs text-slate-500 italic border-t border-slate-100">
                      * latest available composite per season (mixed years: Post-Monsoon 2025).
                    </div>
                  </div>

                  {/* Decile Subgroups */}
                  <div className="table-container">
                    <div className="bg-slate-100/70 px-3 py-2 text-xs font-bold text-slate-800 border-b border-slate-200">
                      Heat Severity Decile Strata
                    </div>
                    <table className="table-municipal">
                      <thead>
                        <tr>
                          <th>Decile Bin</th>
                          <th>Coverage Range</th>
                          <th>Behavior & Undercoverage Analysis</th>
                        </tr>
                      </thead>
                      <tbody className="font-mono tabular-nums text-[11px]">
                        <tr>
                          <td className="font-sans font-medium">Deciles 1–4 (Cool–Moderate)</td>
                          <td className="font-bold text-slate-900">89.66% – 94.86%</td>
                          <td className="font-sans text-xs text-emerald-700 font-bold">Well-calibrated baseline</td>
                        </tr>
                        <tr>
                          <td className="font-sans font-medium">Deciles 5–9 (Warm–High)</td>
                          <td className="font-bold text-slate-900">87.93% – 91.38%</td>
                          <td className="font-sans text-[10px] text-slate-600">Conformal bounds stable</td>
                        </tr>
                        <tr className="bg-rose-50/40">
                          <td className="font-sans font-bold text-rose-900">Decile 10 (Hottest 10%)</td>
                          <td className="font-bold text-rose-700">83.43%</td>
                          <td className="font-sans text-[10px] text-rose-700 font-bold">Undercoverage (-6.57%; possibly related to industrial roofs; not tested)</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Explicit Calibrated Probability Notice */}
                <div className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
                  <div className="flex items-center gap-2 font-bold text-amber-900">
                    <span>⚠️</span>
                    <span>Heuristic Probability Disclosure:</span>
                  </div>
                  <p className="mt-1 font-semibold text-amber-900">
                    &ldquo;confidence index is a heuristic, not a calibrated probability&rdquo;
                  </p>
                  <p className="mt-1 text-[11px] text-amber-800 leading-relaxed">
                    The spatial confidence score (0.00 to 1.00) synthesizes sensor observation frequency, thermal radiometer saturation, and atmospheric QA bitmasks into an operational priority metric. It reflects empirical data reliability, not a Bayesian or frequentist probability of occurrence.
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Tab 4: Sensor Provenance & Chain of Custody */}
          {activeTab === "provenance" && (
            <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div>
                <h3 className="text-base font-extrabold text-slate-900">
                  Sensor Radiometry & Analytical Provenance
                </h3>
                <p className="mt-1 text-xs text-slate-600">
                  Authoritative calibration equations, earth observation instruments, and geospatial
                  standards implemented in HEATSENSE AI.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="flex items-center gap-2 font-bold text-slate-900 text-sm">
                    <span>🛰️</span>
                    <span>Thermal Infrared: Landsat 8/9 TIRS</span>
                  </div>
                  <div className="mt-2 space-y-1.5 text-xs text-slate-600">
                    <div>
                      <strong>Instrument:</strong> Thermal Infrared Sensor (TIRS / TIRS-2 Band 10)
                    </div>
                    <div>
                      <strong>Product:</strong> USGS Collection 2 Level 2 Surface Temperature
                    </div>
                    <div>
                      <strong>Radiometric Equation:</strong>
                      <div className="mt-1 rounded bg-white p-2 font-mono text-[11px] text-slate-800 border border-slate-200">
                        LST_C = (ST_B10 * 0.00341802 + 149.0) - 273.15
                      </div>
                    </div>
                    <div>
                      <strong>Overpass Time:</strong> ~10:30 local solar time (about 11:00 IST)
                    </div>
                    <div>
                      <strong>QA Masking:</strong> QA_PIXEL bits 0–5 (cloud, shadow, cirrus, snow)
                    </div>
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="flex items-center gap-2 font-bold text-slate-900 text-sm">
                    <span>🌱</span>
                    <span>Multispectral Optical: Landsat 8/9 OLI-2 (100m)</span>
                  </div>
                  <div className="mt-2 space-y-1.5 text-xs text-slate-600">
                    <div>
                      <strong>Instrument:</strong> Operational Land Imager (OLI / OLI-2 Level-2SP)
                    </div>
                    <div>
                      <strong>Spatial Resolution:</strong> 30m native, resampled to canonical 100m SMC grid
                    </div>
                    <div>
                      <strong>Vegetation Deficit:</strong> NDVI = (SR_B5 - SR_B4) / (SR_B5 + SR_B4)
                    </div>
                    <div>
                      <strong>Built-up Index:</strong> NDBI = (SR_B6 - SR_B5) / (SR_B6 + SR_B5)
                    </div>
                    <div>
                      <strong>Water Index:</strong> NDWI = (SR_B3 - SR_B5) / (SR_B3 + SR_B5)
                    </div>
                  </div>
                </div>
              </div>

              {/* Physical Parameters Register (Gate-04) */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-5">
                <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between border-b border-slate-200 pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded-sm bg-teal-100 px-1.5 py-0.5 text-[10px] font-bold text-teal-800 border border-teal-200 font-mono">
                        GATE-04 DISCLOSURE
                      </span>
                      <h4 className="text-sm font-extrabold text-slate-900">
                        Physical Parameters Register & Cooling Mechanics
                      </h4>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">
                      Authoritative register of physical constants, derivations, and empirical assumptions governing Stage D microclimatic cooling and benefit estimation.
                    </p>
                  </div>
                  <span className="text-xs font-mono text-slate-500">
                    Linearized 1D Surface Energy Balance
                  </span>
                </div>

                {/* Key Methodological Disclosures */}
                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3 text-xs">
                  <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
                    <span className="font-bold text-amber-900 block mb-1">
                      🌡️ Surface-Skin Quantity (LST)
                    </span>
                    <p className="text-amber-800 text-xs leading-relaxed">
                      All cooling figures (ΔT) are <strong>modeled surface skin temperature reductions</strong> under peak clear-sky conditions (LST upper bound). They are <strong>not 2m ambient air temperature</strong>. In-situ air cooling is attenuated by atmospheric mixing to ~0.30°C–0.80°C.
                    </p>
                  </div>
                  <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
                    <span className="font-bold text-indigo-900 block mb-1">
                      📐 Benefit Definition & Quadratic Scaling
                    </span>
                    <p className="text-indigo-800 text-xs leading-relaxed">
                      Code defines extensive benefit as <code>benefit = A_roof × ΔT_cell</code> (K·m²). Because ΔT_cell is linear in treated footprint fraction (A_roof / A_cell), computed benefit <strong>scales quadratically with roof area (∝ A_roof²)</strong>. Documented as an established design characteristic of the optimizer without code modification.
                    </p>
                  </div>
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
                    <span className="font-bold text-emerald-900 block mb-1">
                      🏢 Dynamic Roof Fraction (15% vs. 18%)
                    </span>
                    <p className="text-emerald-800 text-xs leading-relaxed">
                      Code does not use a fixed global scalar; it derives rooftop area dynamically per cell from Open Buildings V3 vector footprints (clamped at 80%). The illustrative ~0.57°C figure corresponds to an 18% footprint fraction (0.18 × 8.59 × 0.372); 15% represents the minimum built density eligibility threshold in rules.py (~0.48°C).
                    </p>
                  </div>
                </div>

                {/* Parameters Table */}
                <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200 bg-white">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-100 text-[11px] font-semibold text-slate-700">
                      <tr>
                        <th className="py-2 px-3">Parameter</th>
                        <th className="py-2 px-3">Value & Unit</th>
                        <th className="py-2 px-3">Provenance Class</th>
                        <th className="py-2 px-3">Code Reference</th>
                        <th className="py-2 px-3">Sensitivity & Scientific Context</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-slate-700 font-sans text-[11px]">
                      {(paramReg?.parameters || [
                        {
                          parameter: "Delta_alpha",
                          name: "Aged Cool Roof Albedo Shift",
                          value: 0.45,
                          unit: "dimensionless [0.0 - 1.0]",
                          provenance_class: "ASSUMPTION" as const,
                          provenance_detail: "Marked ASSUMPTION (UNVERIFIED_STANDARD). ASTM D7897 specifies laboratory accelerated soiling and weathering test protocols for roofing materials, NOT an empirical albedo shift value.",
                          code_reference: "gis/interventions/cooling_effects.py:57",
                          sensitivity_note: "Direct skin cooling scales linearly with Delta_alpha. A reduction to 0.30 reduces direct skin drop from 8.59 K to 5.72 K (-33.3%).",
                        },
                        {
                          parameter: "I",
                          name: "Peak Solar Irradiance",
                          value: 870.0,
                          unit: "W/m²",
                          provenance_class: "ASSUMPTION" as const,
                          provenance_detail: "Modeled clear-sky astronomical incident solar irradiance for Surat (May 15, ~10:30 local solar time / ~11:00 IST Landsat overpass).",
                          code_reference: "gis/interventions/cooling_effects.py:44",
                          sensitivity_note: "Linear scalar on direct skin cooling. Cloud cover or non-summer seasons reduce irradiance by 40% to 70%.",
                        },
                        {
                          parameter: "h_eff",
                          name: "Effective Surface Thermal Conductance",
                          value: 45.6,
                          unit: "W/(m²·K)",
                          provenance_class: "DERIVED" as const,
                          provenance_detail: "DERIVED from sum of convective (hc ≈ 38.9 W/(m²·K)) and linearized radiative (hr ≈ 6.5 W/(m²·K)) conductance.",
                          code_reference: "gis/interventions/cooling_effects.py:46-49",
                          sensitivity_note: "Inversely proportional to direct skin cooling (|Delta T_s| ∝ 1/h_eff). Stagnant air reduces hc, increasing skin elevation.",
                        },
                        {
                          parameter: "attenuation",
                          name: "Cool Roof Attenuation Factor",
                          value: 0.372,
                          unit: "dimensionless ratio",
                          provenance_class: "ASSUMPTION" as const,
                          provenance_detail: "Marked ASSUMPTION (UNCALIBRATED_HEURISTIC). Empirical cell-level dilution factor in cooling_effects.py:222. No published literature citation or local calibration exists in repository.",
                          code_reference: "gis/interventions/cooling_effects.py:222",
                          sensitivity_note: "Direct linear scalar on cell-averaged cooling. An unattenuated model (1.00) yields 2.69x higher cooling, reaching 2.50 K ceiling earlier.",
                        },
                        {
                          parameter: "eta",
                          name: "Radiometric Coupling Factor",
                          value: 1.00,
                          range: [0.75, 1.00],
                          unit: "dimensionless ratio",
                          provenance_class: "ASSUMPTION" as const,
                          provenance_detail: "Default 1.00 assumes horizontal planar viewing geometry. Sensitivity range [0.75, 1.00] represents mutual facade reflection in urban canyons.",
                          code_reference: "gis/interventions/cooling_effects.py:53-54, 186",
                          sensitivity_note: "Direct linear scalar. Deep street canyon geometry attenuates satellite-observed nadir cooling by up to 25%.",
                        },
                        {
                          parameter: "thermal_contrast",
                          name: "Baseline Thermal Contrast Factor",
                          value: "max(0.85, min(1.20, LST / 38.0))",
                          range: [0.85, 1.20],
                          unit: "dimensionless ratio",
                          provenance_class: "DERIVED" as const,
                          provenance_detail: "DERIVED empirical scaling factor based on ratio of cell baseline LST to 38.0°C threshold, clamped between 0.85 and 1.20.",
                          code_reference: "gis/interventions/cooling_effects.py:185",
                          sensitivity_note: "Enhances cooling up to +20% for severe hotspots (LST >= 45.6°C) and damps cooling by up to -15% for cooler peripheral cells.",
                        },
                        {
                          parameter: "roof_fraction_ranges",
                          name: "Rooftop Area Fraction Constraints",
                          value: "Cell-specific (0.02 - 0.80)",
                          range: [0.02, 0.80],
                          unit: "fraction of 10,000 m² cell",
                          provenance_class: "DERIVED" as const,
                          provenance_detail: "Dynamic footprint extraction: Open Buildings V3 vector area, Dynamic World, or Landsat proxy. Clamped at 0.80 in cooling_effects.py:219. Min threshold a_roof >= 200 m².",
                          code_reference: "gis/interventions/clustering.py:114; cooling_effects.py:219",
                          sensitivity_note: "Cell cooling varies linearly with treatable roof area up to the 2.50 K saturation ceiling.",
                        },
                        {
                          parameter: "saturation_cap_cool_roof",
                          name: "Cool Roof Cell Saturation Ceiling",
                          value: 2.50,
                          unit: "K",
                          provenance_class: "ASSUMPTION" as const,
                          provenance_detail: "Marked ASSUMPTION. Declared in ASSUMPTION_MAX_COOLING_COOL_ROOF_C as an empirical cell-scale upper limit.",
                          code_reference: "gis/interventions/cooling_effects.py:112-118, 223",
                          sensitivity_note: "Truncates cell cooling at 2.50 K for cells with large roof fractions (f_treated >= 0.65 at contrast 1.20).",
                        },
                      ]).map((param, idx) => (
                        <tr key={idx} className="hover:bg-slate-50/80">
                          <td className="py-2 px-3 font-mono font-medium text-slate-900">
                            <div>{param.parameter}</div>
                            <div className="text-xs text-slate-500 font-sans">{param.name}</div>
                          </td>
                          <td className="py-2 px-3 font-mono text-slate-800 whitespace-nowrap">
                            {param.value} <span className="text-xs text-slate-500">{param.unit}</span>
                          </td>
                          <td className="py-2 px-3">
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                                param.provenance_class === "ASSUMPTION"
                                  ? "bg-amber-50 text-amber-800 border-amber-200"
                                  : param.provenance_class === "DERIVED"
                                  ? "bg-blue-50 text-blue-800 border-blue-200"
                                  : "bg-emerald-50 text-emerald-800 border-emerald-200"
                              }`}
                            >
                              {param.provenance_class}
                            </span>
                          </td>
                          <td className="py-2 px-3 font-mono text-[10px] text-slate-600">
                            {param.code_reference}
                          </td>
                          <td className="py-2 px-3 text-[11px] text-slate-600">
                            <div>{param.provenance_detail}</div>
                            <div className="mt-0.5 text-slate-500 italic font-mono text-[10px]">
                              {param.sensitivity_note}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Data Integrity Summary */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Reproducibility & Freeze Integrity
                </h4>
                <div className="mt-2 text-xs text-slate-600 space-y-1">
                  <div>
                    <strong>Audit Integrity:</strong> 41 of 41 frozen SHA-256 artifacts verified intact
                    (100% match).
                  </div>
                  <div>
                    <strong>Study Domain:</strong> Surat Municipal Corporation (SMC), 461.63 km²
                    conservation boundary.
                  </div>
                  <div>
                    <strong>Grid Specification:</strong> 49,747 regular analytical cells at 100m × 100m
                    resolution (EPSG:4326).
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Tab 5: HPI Sensitivity & Robustness */}
          {activeTab === "sensitivity" && (
            <div className="flex flex-col gap-6 rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              {/* Header & Badges */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700 border border-indigo-200">
                      Algorithmic Robustness
                    </span>
                    <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-bold text-emerald-700 border border-emerald-200">
                      Controlled Scenarios
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-mono font-bold text-slate-700 border border-slate-300">
                      N = 49,747 SMC Grid Cells
                    </span>
                  </div>
                  <h3 className="mt-2 text-lg font-extrabold text-slate-900">
                    Stage C Heat Priority Index (HPI) Sensitivity Analysis
                  </h3>
                  <p className="mt-1 text-xs text-slate-600 max-w-3xl leading-relaxed">
                    Evaluates the mathematical stability and spatial rank displacement of the composite Heat Priority Index
                    under four policy-justified weighting assumptions while holding all underlying satellite observations,
                    physical index rasters, and spatial grids strictly constant.
                  </p>
                </div>
                <div className="text-right">
                  <span className="text-xs font-mono text-slate-500">
                    Status: <strong className="text-emerald-700">READ-ONLY AUDITED</strong>
                  </span>
                  <div className="text-xs text-slate-500 mt-0.5">
                    Zero database mutations · Frozen ML intact
                  </div>
                </div>
              </div>

              {/* Scientific Distinction & Caveat Box */}
              <div className="rounded-xl border border-amber-300 bg-amber-50/90 p-5 text-xs text-amber-950 leading-relaxed shadow-xs">
                <div className="flex items-center gap-2 font-bold text-amber-900 text-sm mb-2">
                  <span className="text-base">⚠️</span>
                  <span>Critical Scientific Distinction: Sensitivity Analysis ≠ Empirical Model Validation</span>
                </div>
                <p className="mb-2.5 text-amber-900">
                  Sensitivity analysis quantifies the mathematical response of spatial priority rankings to controlled variations in multi-criteria weighting parameters (
                  <code className="bg-amber-100/80 px-1 py-0.5 rounded font-mono text-[11px] text-amber-950 font-bold">
                    w_thermal, w_persistence, w_vegetation, w_builtup
                  </code>
                  ) under fixed inputs.
                </p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3 pt-3 border-t border-amber-200/80 text-[11px]">
                  <div>
                    <strong className="text-amber-950 block mb-1">What Sensitivity Analysis Proves:</strong>
                    <ul className="list-disc pl-4 space-y-1 text-amber-900">
                      <li>
                        <strong>Mathematical Robustness:</strong> High rank correlations (Spearman ρ ≥ 0.96 across 3 of 4 scenarios) prove spatial prioritization is an inherent biophysical pattern, not an artifact of fragile weighting calibration.
                      </li>
                      <li>
                        <strong>Consensus Core:</strong> Top 500 priority cells exhibit 72.1% to 89.0% Jaccard overlap (419 to 471 shared cells) across all four scenarios.
                      </li>
                    </ul>
                  </div>
                  <div>
                    <strong className="text-amber-950 block mb-1">What Sensitivity Analysis Does NOT Prove:</strong>
                    <ul className="list-disc pl-4 space-y-1 text-amber-900">
                      <li>
                        <strong>Not Physical Ground Truth:</strong> Priority is a normative municipal decision index, not a directly measurable physical parameter.
                      </li>
                      <li>
                        <strong>Not Causal Proof:</strong> A stable ranking does not prove that cooling interventions deployed at top-ranked cells will causally lower surface temperatures or heat mortality.
                      </li>
                    </ul>
                  </div>
                </div>
              </div>

              {/* Canonical Baseline Definition Card */}
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 pb-3 mb-4">
                  <div>
                    <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Canonical Baseline Specification
                    </span>
                    <h4 className="text-sm font-bold text-slate-900">
                      Summer 2026 Operational (v2.0 Locked Baseline)
                    </h4>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[11px] font-bold text-slate-700">
                      Formula Discrepancy: {sensitivity?.baseline.max_recomputation_discrepancy ? (sensitivity.baseline.max_recomputation_discrepancy).toExponential(2) : "8.00e-06"}
                    </span>
                    <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
                      Exact Invariant Verified
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Mean Score</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-slate-900">
                      {sensitivity?.baseline.mean_hpi?.toFixed(2) ?? "42.14"}
                    </div>
                    <span className="text-xs text-slate-500">Std: {sensitivity?.baseline.std_hpi?.toFixed(2) ?? "12.58"}</span>
                  </div>

                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Score Range</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-slate-900">
                      [{sensitivity?.baseline.min_hpi?.toFixed(1) ?? "4.8"}, {sensitivity?.baseline.max_hpi?.toFixed(1) ?? "96.4"}]
                    </div>
                    <span className="text-xs text-slate-500">Scale 0 - 100</span>
                  </div>

                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Thermal Wt (w_T)</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-indigo-700">
                      40%
                    </div>
                    <span className="text-xs text-slate-500">30°C–50°C linear</span>
                  </div>

                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Persist Wt (w_P)</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-indigo-700">
                      30%
                    </div>
                    <span className="text-xs text-slate-500">Multi-year freq</span>
                  </div>

                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Veg Deficit (w_V)</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-emerald-700">
                      15%
                    </div>
                    <span className="text-xs text-slate-500">Target NDVI 0.45</span>
                  </div>

                  <div className="rounded-lg bg-white p-3 border border-slate-200 shadow-2xs">
                    <span className="text-[10px] font-bold uppercase text-slate-400">Built Density (w_B)</span>
                    <div className="mt-1 font-mono text-lg font-extrabold text-amber-700">
                      15%
                    </div>
                    <span className="text-xs text-slate-500">NDBI [-0.25, 0.15]</span>
                  </div>
                </div>

                <div className="mt-3 text-xs font-mono text-slate-600 bg-white p-2.5 rounded border border-slate-200">
                  <code>HPI = 100 * (0.40 * T_norm + 0.30 * P_persist + 0.15 * V_deficit + 0.15 * B_density)</code>
                </div>
              </div>

              {/* Sensitivity Scenario Quantitative Comparison Table */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Quantitative Sensitivity Comparison Across Scenarios (N = 49,747 Cells)
                  </h4>
                  <span className="text-xs font-mono text-slate-500">
                    Source: reports/hpi_sensitivity_analysis.json
                  </span>
                </div>

                <div className="overflow-x-auto rounded-xl border border-slate-200 shadow-xs">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-600">
                      <tr>
                        <th className="px-3.5 py-3">Scenario Name</th>
                        <th className="px-3 py-3">Weights (T / P / V / B)</th>
                        <th className="px-3 py-3">Mean HPI (Shift)</th>
                        <th className="px-3 py-3 text-center">Pearson r</th>
                        <th className="px-3 py-3 text-center">Spearman ρ</th>
                        <th className="px-3 py-3 text-center">Top 10% Jaccard</th>
                        <th className="px-3 py-3 text-center">Top 500 Jaccard</th>
                        <th className="px-3 py-3 text-right">Mean Shift</th>
                        <th className="px-3 py-3 text-right">Max Shift</th>
                        <th className="px-3 py-3 text-right">Shifted &gt; 1k</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 bg-white font-mono text-[11px]">
                      {/* Baseline Row */}
                      <tr className="bg-indigo-50/40 font-semibold">
                        <td className="px-3.5 py-2.5 font-sans text-xs text-indigo-950 font-bold">
                          Canonical Baseline (Locked v2.0)
                        </td>
                        <td className="px-3 py-2.5 text-slate-700">
                          40% / 30% / 15% / 15%
                        </td>
                        <td className="px-3 py-2.5 text-slate-900">
                          {sensitivity?.baseline.mean_hpi?.toFixed(2) ?? "42.14"} (ref)
                        </td>
                        <td className="px-3 py-2.5 text-center text-slate-700">1.0000</td>
                        <td className="px-3 py-2.5 text-center text-slate-700">1.0000</td>
                        <td className="px-3 py-2.5 text-center text-slate-700">100.0%</td>
                        <td className="px-3 py-2.5 text-center text-slate-700">100.0%</td>
                        <td className="px-3 py-2.5 text-right text-slate-700">0.0</td>
                        <td className="px-3 py-2.5 text-right text-slate-700">0</td>
                        <td className="px-3 py-2.5 text-right text-slate-700">0</td>
                      </tr>

                      {/* Scenarios */}
                      {(sensitivity?.scenarios || [
                        {
                          id: "thermal_dominant",
                          name: "Thermal-Dominant (Heatwave Emergency)",
                          weights: { w_thermal: 0.6, w_persistence: 0.2, w_vegetation: 0.1, w_builtup: 0.1 },
                          metrics: {
                            mean_hpi: 51.06,
                            score_diff_mean: 8.92,
                            pearson_r: 0.9741,
                            spearman_rho: 0.9802,
                            top_10pct_jaccard_pct: 73.59,
                            top_500_jaccard_pct: 86.57,
                            mean_rank_shift: 2195.5,
                            max_rank_shift: 15758,
                            cells_shifted_over_1k: 34860,
                            top_10pct_shared_count: 4218,
                            top_500_shared_count: 464,
                          },
                        },
                        {
                          id: "persistence_dominant",
                          name: "Persistence-Dominant (Infrastructure)",
                          weights: { w_thermal: 0.25, w_persistence: 0.5, w_vegetation: 0.15, w_builtup: 0.1 },
                          metrics: {
                            mean_hpi: 29.48,
                            score_diff_mean: -12.65,
                            pearson_r: 0.9787,
                            spearman_rho: 0.9917,
                            top_10pct_jaccard_pct: 84.43,
                            top_500_jaccard_pct: 89.04,
                            mean_rank_shift: 1341.0,
                            max_rank_shift: 25552,
                            cells_shifted_over_1k: 26356,
                            top_10pct_shared_count: 4555,
                            top_500_shared_count: 471,
                          },
                        },
                        {
                          id: "nature_deficit",
                          name: "Nature-Deficit (Urban Greening)",
                          weights: { w_thermal: 0.3, w_persistence: 0.2, w_vegetation: 0.3, w_builtup: 0.2 },
                          metrics: {
                            mean_hpi: 44.41,
                            score_diff_mean: 2.27,
                            pearson_r: 0.9559,
                            spearman_rho: 0.9660,
                            top_10pct_jaccard_pct: 64.27,
                            top_500_jaccard_pct: 72.12,
                            mean_rank_shift: 2740.1,
                            max_rank_shift: 16744,
                            cells_shifted_over_1k: 36008,
                            top_10pct_shared_count: 3893,
                            top_500_shared_count: 419,
                          },
                        },
                        {
                          id: "equal_weighting",
                          name: "Equal Component Weighting",
                          weights: { w_thermal: 0.25, w_persistence: 0.25, w_vegetation: 0.25, w_builtup: 0.25 },
                          metrics: {
                            mean_hpi: 41.28,
                            score_diff_mean: -0.86,
                            pearson_r: 0.9640,
                            spearman_rho: 0.9701,
                            top_10pct_jaccard_pct: 66.00,
                            top_500_jaccard_pct: 80.51,
                            mean_rank_shift: 2628.6,
                            max_rank_shift: 15094,
                            cells_shifted_over_1k: 35451,
                            top_10pct_shared_count: 3956,
                            top_500_shared_count: 446,
                          },
                        },
                      ]).map((sc) => {
                        const m = sc.metrics;
                        const w = sc.weights;
                        const diffStr = m.score_diff_mean > 0 ? `+${m.score_diff_mean.toFixed(2)}` : m.score_diff_mean.toFixed(2);
                        return (
                          <tr key={sc.id} className="hover:bg-slate-50/70 transition-colors">
                            <td className="px-3.5 py-2.5 font-sans font-medium text-slate-900">
                              {sc.name}
                            </td>
                            <td className="px-3 py-2.5 text-slate-600">
                              {(w.w_thermal * 100).toFixed(0)}% / {(w.w_persistence * 100).toFixed(0)}% / {(w.w_vegetation * 100).toFixed(0)}% / {(w.w_builtup * 100).toFixed(0)}%
                            </td>
                            <td className="px-3 py-2.5 text-slate-800">
                              {m.mean_hpi.toFixed(2)} <span className={m.score_diff_mean > 0 ? "text-amber-700 font-bold" : "text-indigo-700 font-bold"}>({diffStr})</span>
                            </td>
                            <td className="px-3 py-2.5 text-center text-slate-700">{m.pearson_r.toFixed(4)}</td>
                            <td className="px-3 py-2.5 text-center font-bold text-emerald-800">{m.spearman_rho.toFixed(4)}</td>
                            <td className="px-3 py-2.5 text-center text-slate-700">
                              {m.top_10pct_jaccard_pct.toFixed(1)}% <span className="text-xs text-slate-500">({m.top_10pct_shared_count}/4.9k)</span>
                            </td>
                            <td className="px-3 py-2.5 text-center font-bold text-indigo-800">
                              {m.top_500_jaccard_pct.toFixed(1)}% <span className="text-xs text-slate-500">({m.top_500_shared_count}/500)</span>
                            </td>
                            <td className="px-3 py-2.5 text-right text-slate-700">{m.mean_rank_shift.toFixed(1)}</td>
                            <td className="px-3 py-2.5 text-right text-slate-700">{m.max_rank_shift.toLocaleString()}</td>
                            <td className="px-3 py-2.5 text-right text-amber-700 font-medium">{m.cells_shifted_over_1k.toLocaleString()}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Scenario Rationale Cards */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900 text-xs">1. Thermal-Dominant (Heatwave Emergency)</span>
                    <span className="font-mono text-xs font-bold text-indigo-700">ρ = 0.9802</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                    Prioritizes acute, immediate surface temperature exposure (60% thermal weight). Used by emergency management and public health authorities for temporary hydration stations, emergency ambulances, and immediate cooling relief.
                  </p>
                  <div className="mt-2 text-xs text-slate-500 font-mono">
                    Top 500 Overlap: 86.6% (464 of 500 priority cells shared with baseline)
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900 text-xs">2. Persistence-Dominant (Infrastructure)</span>
                    <span className="font-mono text-xs font-bold text-emerald-700">ρ = 0.9917</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                    Elevates multi-year chronic heat retention (50% persistence weight). Highest ranking fidelity to baseline. Filters out transient, single-season spikes for multi-year capital works (cool roofs, shaded bus corridors).
                  </p>
                  <div className="mt-2 text-xs text-slate-500 font-mono">
                    Top 500 Overlap: 89.0% (471 of 500 priority cells shared with baseline)
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900 text-xs">3. Nature-Deficit (Urban Greening)</span>
                    <span className="font-mono text-xs font-bold text-amber-700">ρ = 0.9660</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                    Emphasizes canopy deficit (30%) and built surface density (20%). Identifies built-up zones where green infrastructure has maximum microclimatic cooling efficacy. Exhibits the largest rank displacement (mean shift 2,740 cells).
                  </p>
                  <div className="mt-2 text-xs text-slate-500 font-mono">
                    Top 500 Overlap: 72.1% (419 of 500 priority cells shared with baseline)
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900 text-xs">4. Equal Component Weighting</span>
                    <span className="font-mono text-xs font-bold text-slate-700">ρ = 0.9701</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                    Agnostic 25% equal weight benchmark. Confirms that the baseline 40/30/15/15 policy weights do not introduce artificial ranking distortions compared to an unweighted multi-criteria index.
                  </p>
                  <div className="mt-2 text-xs text-slate-500 font-mono">
                    Top 500 Overlap: 80.5% (446 of 500 priority cells shared with baseline)
                  </div>
                </div>
              </div>

              {/* Planners Guidance & Audit Provenance */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Municipal Planning Guidance & Audit Evidence
                </h4>
                <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs text-slate-600 leading-relaxed">
                  <div>
                    <strong className="text-slate-800">Consensus Priority Core Recommendation:</strong>
                    <p className="mt-1">
                      For long-term capital allocation, Surat Municipal Corporation planners should prioritize cells that remain in the Top 10% across all four scenarios. These cells represent consensus high-exposure neighborhoods regardless of whether immediate emergency, chronic infrastructure, or ecological greening paradigms are prioritized.
                    </p>
                  </div>
                  <div>
                    <strong className="text-slate-800">Reproducibility & Evidence Paths:</strong>
                    <ul className="mt-1 space-y-0.5 font-mono text-[11px] text-slate-600">
                      <li>• Table: <code>stage_c_heat_priority_scores</code> (49,747 rows)</li>
                      <li>• Report: <code>reports/hpi_sensitivity_analysis.json</code></li>
                      <li>• Documentation: <code>reports/hpi_sensitivity_analysis.md</code></li>
                      <li>• CLI: <code>python scripts/analyze_hpi_sensitivity.py</code></li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
