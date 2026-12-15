export interface NormalizationConstants {
  t_min_c: number;
  t_max_c: number;
  ndvi_min: number;
  ndvi_target: number;
  ndbi_min: number;
  ndbi_max: number;
  w_thermal: number;
  w_persistence: number;
  w_vegetation: number;
  w_builtup: number;
  formula: string;
  data_observation_years: string;
  overpass_solar_time: string;
}

export interface HeatPrioritySummary {
  scoring_period: string;
  spec_version: string;
  total_grid_cells: number;
  scored_cells: number;
  mean_hpi: number | null;
  min_hpi: number | null;
  max_hpi: number | null;
  chronic_hotspots_count: number;
  confidence_tier_counts: Record<string, number>;
  persistence_tier_counts: Record<string, number>;
  normalization_constants?: NormalizationConstants;
  seasonal_observation_dates?: Record<string, string>;
}

export interface SeasonalObservationItem {
  season: string;
  season_label: string;
  year: number;
  observed_lst_c: number | null;
  status: string;
  reason?: string | null;
  obs_count?: number | null;
  delta_to_summer_c?: number | null;
}

export interface MultiYearSummerItem {
  year: number;
  observed_lst_c: number | null;
  is_extreme: boolean;
  obs_count?: number | null;
}

export interface GridCellScoreItem {
  pixel_id: string;
  row_idx: number;
  col_idx: number;
  latitude: number;
  longitude: number;
  nearest_osm_place_name: string | null;
  nearest_osm_distance_m: number | null;
  nominal_area_m2?: number | null;
  heat_priority_score: number | null;
  thermal_severity_component: number | null;
  persistence_component: number | null;
  vegetation_deficit_component: number | null;
  built_density_component: number | null;
  confidence_index: number | null;
  confidence_tier: string | null;
  persistence_tier: string | null;
  is_chronic_hotspot: boolean;
  hotspot_frequency: number | null;
  eligibility_status: string | null;
  observed_lst_c: number | null;
  optical_imputation_flag: string | null;
  // Multi-season, baseline, and NRT fields
  active_season?: string | null;
  active_year?: number | null;
  summer_lst_c?: number | null;
  scene_id?: string | null;
  scene_lst_c?: number | null;
  seasonal_observations?: SeasonalObservationItem[];
  summer_history?: MultiYearSummerItem[];
}

export interface GridCellsPaginatedResponse {
  total: number;
  offset: number;
  limit: number;
  items: GridCellScoreItem[];
}

export interface ViewportBBox {
  min_lon: number;
  min_lat: number;
  max_lon: number;
  max_lat: number;
}

export type ActiveLayerMode = "hpi" | "lst" | "chronic" | "latest_scene";

export type SeasonName = "summer" | "winter" | "monsoon" | "post_monsoon";

export interface CellQueryFilters {
  bbox?: ViewportBBox;
  min_hpi?: number;
  is_chronic_hotspot?: boolean;
  confidence_tier?: string;
  persistence_tier?: string;
  locality?: string;
  season?: SeasonName;
  year?: number;
  scene_id?: string;
  limit?: number;
  offset?: number;
}

export interface SceneProvenanceItem {
  collection: string;
  sensor: string;
  scene_id: string;
  date: string;
  time_utc?: string;
  cloud_cover: number;
  path: number;
  row: number;
  passes_cloud_80?: boolean;
}

export interface LSTStats {
  season: SeasonName;
  year: number;
  effective_year: number;
  n_cells: number;
  n_valid: number;
  valid_fraction?: number;
  mean_c: number | null;
  min_c: number | null;
  max_c: number | null;
  p90_c: number | null;
  source: string;
  is_partial: boolean;
  n_scenes?: number;
  first_acquisition_date?: string;
  last_acquisition_date?: string;
  date_window?: string;
  layer_type?: string;
  sensor_source?: string;
  compositing_statistic?: string;
  scenes?: SceneProvenanceItem[];
}

export interface ModelValidationSummary {
  qc_summary: {
    status: string;
    dataset_integrity: {
      dataset_path: string;
      row_count: number;
      spatial_blocks: number;
      target: string;
      policy: string;
    };
    spatial_split_integrity: {
      total_blocks: number;
      development_blocks: number;
      test_blocks: number;
      test_ratio: number;
      disjointness_verified: boolean;
      coverage_verified: boolean;
      deterministic: boolean;
    };
    leakage_controls: Record<string, boolean>;
    feature_schema: {
      target: string;
      features: string[];
      coordinates_excluded: boolean;
    };
    holdout_evaluation: {
      evaluation_count: number;
      test_blocks: number;
      test_rows: number;
      mae: number;
      rmse: number;
      r2: number;
      inference_latency_seconds: number;
    };
    seasonal_performance: Record<
      string,
      { n: number; mae: number; rmse: number; r2: number; bias: number }
    >;
    hotspot_performance: Record<
      string,
      { n: number; mae: number; rmse: number; r2: number; bias: number }
    >;
    residual_diagnostics: {
      cold_bias_in_chronic_hotspots: number;
      spatial_clustering_of_residuals: string;
      primary_evidence_retained: string;
    };
    known_limitations: string[];
  };
  model_metadata: {
    model_id: string;
    git_commit?: string;
    timestamp_utc?: string;
    best_development_cv_rmse?: number;
    best_parameters?: Record<string, any>;
    environment?: Record<string, string>;
  };
  model_comparison?: Array<{
    model: string;
    mean_mae: number;
    std_mae: number;
    mean_rmse: number;
    std_rmse: number;
    mean_r2: number;
    std_r2: number;
  }>;
  conformal_calibration?: {
    nominal_coverage: number;
    overall_empirical_coverage: number;
    interval_half_width: number;
    interval_full_width: number;
    n_samples: number;
    subgroups?: {
      season?: Record<string, { n_samples: number; coverage: number; width: number; coverage_gap: number }>;
      heat_decile?: Record<string, { n_samples: number; coverage: number; width: number; coverage_gap: number }>;
    };
  };
  model_evaluations?: {
    pooled_multi_season: {
      name: string;
      features: string[];
      validation_strategy: string;
      r2: number;
      rmse: number;
      mae: number;
      sample_size: number;
      scientific_assessment: string;
    };
    spatial_physical_only: {
      name: string;
      features: string[];
      validation_strategy: string;
      r2: number;
      rmse: number;
      mae: number;
      variance_explained_pct: number;
      scientific_assessment: string;
    };
    reconciliation_note: string;
  };
  feature_lineage_disclosure?: FeatureLineageDisclosure;
  spatial_generalization_disclosure?: SpatialGeneralizationDisclosure;
  physical_parameters_register?: PhysicalParametersRegister;
}

export interface FeatureLineageAblationFindings {
  evaluation_type: string;
  baseline_mae: number;
  constant_2_5k_mae: number;
  zero_mae: number;
  permuted_mae?: number;
  seasonal_median_mae?: number;
  numerical_sensitivity_confirmed: boolean;
  mechanism?: string;
}

export interface FeatureLineageDisclosure {
  feature_name: string;
  description: string;
  role: string;
  status: string;
  governing_gate: string;
  observation_unit: string;
  extreme_tail_observations_count: number;
  extreme_tail_unique_cells_count: number;
  holdout_observations_total: number;
  extreme_tail_share_pct: number;
  seasonal_constant_observations_count: number;
  seasonal_constant_share_pct: number;
  counts_provenance?: string;
  target_conditioning_stage: string;
  summary: string;
  ablation_findings?: FeatureLineageAblationFindings;
}

export interface DistanceBin {
  bin_m: string;
  share_pct: number;
  observations_count: number;
}

export interface DistanceToDevelopmentDistribution {
  source: string;
  bins: DistanceBin[];
  maximum_observed_distance_m: number;
}

export interface SpatialValidationDesign {
  strategy: string;
  total_spatial_blocks: number;
  development_blocks_count: number;
  development_observations_count: number;
  test_blocks_count: number;
  test_observations_count: number;
  block_dimensions: string;
  exclusion_buffer: string;
  disjointness_enforced: boolean;
  distance_to_development_distribution?: DistanceToDevelopmentDistribution;
}

export interface GeneralizationBoundary {
  supported_claims: string[];
  unsupported_claims: string[];
  domain_name: string;
  spatial_evaluation_explanation: string;
  future_forecasting_validated: boolean;
  cross_city_validated: boolean;
  ambient_air_temp_validated: boolean;
}

export interface Development5FoldCVBaseline {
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
}

export interface ProductionHoldoutModel {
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
}

export interface BaselineModelComparison {
  evaluation_protocol_distinction: string;
  development_5fold_cv_baselines: Development5FoldCVBaseline[];
  production_holdout_model: ProductionHoldoutModel;
  comparability_notice: string;
  missing_binaries_disclosure: string;
}

export interface SpatialGeneralizationDisclosure {
  task: string;
  governing_gate: string;
  spatial_validation_design: SpatialValidationDesign;
  generalization_boundary: GeneralizationBoundary;
  baseline_model_comparison: BaselineModelComparison;
}

export interface SensitivityScenarioMetrics {
  mean_hpi: number;
  std_hpi: number;
  min_hpi: number;
  max_hpi: number;
  score_diff_mean: number;
  score_diff_abs_mean: number;
  pearson_r: number;
  spearman_rho: number;
  top_10pct_jaccard_pct: number;
  top_500_jaccard_pct: number;
  mean_rank_shift: number;
  max_rank_shift: number;
  cells_shifted_over_1k: number;
  cells_shifted_over_5k: number;
  top_10pct_shared_count: number;
  top_500_shared_count: number;
}

export interface SensitivityScenario {
  id: string;
  name: string;
  weights: {
    w_thermal: number;
    w_persistence: number;
    w_vegetation: number;
    w_builtup: number;
  };
  formula: string;
  policy_rationale: string;
  metrics: SensitivityScenarioMetrics;
}

export interface HPISensitivityAnalysisResponse {
  analysis_name: string;
  generated_at_utc: string;
  status: string;
  evidence_paths: Record<string, string>;
  baseline: {
    total_cells: number;
    mean_hpi: number;
    std_hpi: number;
    min_hpi: number;
    max_hpi: number;
    median_hpi: number;
    chronic_hotspots_count: number;
    max_recomputation_discrepancy: number;
    weights: {
      w_thermal: number;
      w_persistence: number;
      w_vegetation: number;
      w_builtup: number;
    };
    formula: string;
  };
  scenarios: SensitivityScenario[];
  scientific_caveats: {
    sensitivity_vs_validation: string;
    no_retraining_or_mutation: string;
    policy_guidance: string;
  };
}

export interface PhysicalParameterItem {
  parameter: string;
  name: string;
  value: number | string;
  range?: [number, number];
  unit: string;
  provenance_class: "ASSUMPTION" | "DERIVED" | "SOURCED";
  provenance_detail: string;
  code_reference: string;
  sensitivity_note: string;
}

export interface BenefitFormulation {
  definition: string;
  units: string;
  source_code_reference: string;
  scaling_behavior: string;
}

export interface RoofFractionReconciliation {
  code_logic: string;
  glossary_15_vs_18_pct: string;
}

export interface PhysicalParametersRegister {
  task: string;
  governing_gate: string;
  framework: string;
  governing_equation: string;
  skin_cooling_equation: string;
  metric_scope: string;
  benefit_formulation: BenefitFormulation;
  roof_fraction_reconciliation: RoofFractionReconciliation;
  parameters: PhysicalParameterItem[];
}

