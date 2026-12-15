"""HEATSENSE AI — Strata Spatial Block-Bootstrap Metrics Generator (Task B1.1 / Gate-03).

Recomputes pooled and stratum-specific regression metrics and generates spatial block-bootstrap
95% confidence intervals from the canonical frozen XGBoost model on the locked test holdout.

Methodology Highlights:
- Resampling Unit: The 33 locked 2km x 2km spatial blocks (spatial cluster resampling units,
  not assumed to be statistically independent).
- Block Sorting: Test block IDs are sorted alphabetically before indexing to guarantee
  deterministic reproducibility across environments and Python hash seeds.
- Replicates: B = 1,000 spatial block bootstrap replicates with replacement (M = 33 blocks).
- Intra-Cluster Preservation: All observations in a sampled block are retained; blocks drawn
  multiple times contribute with full multiplicity.
- Zero-Contribution Strata Clusters: Blocks without observations in a stratum contribute 0 rows.
  Replicates are skipped only if the resulting stratum sample is entirely empty.
- Independent RNG Streams: Generated via `np.random.SeedSequence(42).spawn(...)` for each stratum.
- Percentile Method: Empirical percentiles at 2.5% and 97.5% using NumPy's linear method.
- Residual Convention: Explicitly defined as y_observed - y_predicted (positive denotes
  under-prediction of surface temperature).
- Metric Scope: MAE, RMSE, and Mean Bias are reported with 95% CIs. R2 is reported strictly
  as a point estimate (no R2 confidence interval, adhering to Gate-03 requirements).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import joblib
import numpy as np
from numpy.random import SeedSequence, default_rng
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_DATASET = PROJECT_ROOT / "data" / "processed" / "sensitivity" / "policy_d" / "analysis.parquet"
DEFAULT_SPLIT = PROJECT_ROOT / "artifacts" / "ml_freeze" / "holdout_split.json"
DEFAULT_MODEL = PROJECT_ROOT / "artifacts" / "ml_freeze" / "xgb_tuned_policy_d.joblib"
DEFAULT_OUTPUT = PROJECT_ROOT / "artifacts" / "ml_freeze" / "strata_block_bootstrap_metrics.json"

FEATURE_COLUMNS = ["NDVI", "NDBI", "NDWI", "LST_OBS_COUNT", "LST_QA_MEDIAN_K"]
TARGET_COLUMN = "LST_C"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute authoritative strata block-bootstrap metrics for HEATSENSE AI",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="Policy D analysis parquet")
    parser.add_argument("--split", type=Path, default=DEFAULT_SPLIT, help="Locked holdout split JSON")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="Frozen XGBoost joblib model")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output JSON artifact path")
    parser.add_argument("--replicates", type=int, default=1000, help="Number of bootstrap replicates")
    parser.add_argument("--seed", type=int, default=42, help="Master random seed for SeedSequence")
    return parser.parse_args()


def compute_metrics_and_bootstrap(
    dataset_path: Path = DEFAULT_DATASET,
    split_path: Path = DEFAULT_SPLIT,
    model_path: Path = DEFAULT_MODEL,
    output_path: Path | None = DEFAULT_OUTPUT,
    replicates: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    print(f"Loading dataset from: {dataset_path}")
    df_full = pd.read_parquet(dataset_path)

    print(f"Loading holdout split from: {split_path}")
    with open(split_path, "r", encoding="utf-8") as f:
        split_data = json.load(f)

    # Strictly sort block IDs to guarantee deterministic ordering across environments
    test_blocks = sorted(split_data["test_blocks"])
    dev_blocks = sorted(split_data["development_blocks"])
    assert len(test_blocks) == 33, f"Expected 33 test blocks, got {len(test_blocks)}"
    assert len(dev_blocks) == 132, f"Expected 132 dev blocks, got {len(dev_blocks)}"
    assert set(test_blocks).isdisjoint(set(dev_blocks)), "Fatal: Dev and test blocks overlap!"

    # Filter holdout test dataset
    test_df = df_full[df_full["block_id"].isin(test_blocks)].copy()
    assert len(test_df) == 203758, f"Expected 203,758 test observations, got {len(test_df)}"

    print(f"Loading frozen model from: {model_path}")
    model = joblib.load(model_path)

    # Execute canonical batch inference
    X_test = test_df[FEATURE_COLUMNS]
    y_test = test_df[TARGET_COLUMN].to_numpy(dtype=np.float64)
    preds = model.predict(X_test).astype(np.float64)

    # Explicit residual convention: observed - predicted (positive = heat under-prediction)
    residuals = y_test - preds
    abs_residuals = np.abs(residuals)
    sq_residuals = residuals**2

    # Map blocks to row indices for efficient cluster sampling
    unique_blocks = np.array(test_blocks)
    n_blocks = len(unique_blocks)
    block_series = test_df["block_id"].values
    block_to_idx = {b: np.where(block_series == b)[0] for b in unique_blocks}

    # Strata definitions based on hotspot_frequency f
    f_arr = test_df["hotspot_frequency"].to_numpy()
    strata_definitions = [
        {
            "key": "pooled_holdout",
            "name": "Pooled Test Holdout",
            "definition": "All 203,758 observations across 33 locked test blocks",
            "mask": np.ones(len(test_df), dtype=bool),
            "is_mutually_exclusive": False,
            "category": "pooled",
        },
        {
            "key": "non_hotspot",
            "name": "Non-Hotspot",
            "definition": "hotspot_frequency == 0.0",
            "mask": f_arr == 0.0,
            "is_mutually_exclusive": True,
            "category": "stratum",
        },
        {
            "key": "transient",
            "name": "Transient Hotspot",
            "definition": "0.0 < hotspot_frequency < 0.25",
            "mask": (f_arr > 0.0) & (f_arr < 0.25),
            "is_mutually_exclusive": True,
            "category": "stratum",
        },
        {
            "key": "frequent_non_chronic",
            "name": "Frequent Non-Chronic Hotspot",
            "definition": "0.25 <= hotspot_frequency < 0.50",
            "mask": (f_arr >= 0.25) & (f_arr < 0.50),
            "is_mutually_exclusive": True,
            "category": "stratum",
        },
        {
            "key": "chronic_hotspot",
            "name": "Chronic Hotspot",
            "definition": "hotspot_frequency >= 0.50",
            "mask": f_arr >= 0.50,
            "is_mutually_exclusive": True,
            "category": "stratum",
        },
        {
            "key": "active_hotspot_subtotal",
            "name": "Active Hotspots Subtotal",
            "definition": "hotspot_frequency > 0.0 (transient + frequent + chronic subtotal)",
            "mask": f_arr > 0.0,
            "is_mutually_exclusive": False,
            "category": "subtotal",
        },
    ]

    # Spawn independent deterministic RNG streams for each stratum
    sq = SeedSequence(seed)
    child_seeds = sq.spawn(len(strata_definitions))

    results_dict: dict[str, Any] = {
        "metadata": {
            "title": "HEATSENSE AI Authoritative Strata Block-Bootstrap Metrics",
            "task": "Phase 3 Task B1.1 (Gate-03)",
            "model_id": "xgb_tuned_policy_d_v1",
            "model_artifact": str(model_path.name),
            "dataset_rows_total": len(df_full),
            "holdout_rows_total": len(test_df),
            "development_blocks_count": 132,
            "development_rows_count": len(df_full) - len(test_df),
            "test_blocks_count": 33,
            "distinct_cells_count": int(test_df[["row", "col"]].drop_duplicates().shape[0]),
            "resampling_unit": "33 locked 2km x 2km spatial blocks (spatial cluster resampling units; not assumed statistically independent)",
            "sampling_method": "Spatial block bootstrap with replacement (all 33 blocks sampled per replicate)",
            "requested_replicates": replicates,
            "master_seed": seed,
            "rng_spawn_method": "numpy.random.SeedSequence(42).spawn(6)",
            "percentile_method": "linear (2.5%, 97.5%)",
            "confidence_level": 0.95,
            "residual_convention": "residual = y_observed - y_predicted (positive denotes model under-prediction of heat)",
            "historical_artifact_note": "Historical QC artifacts (qc_summary.json, holdout_hotspot_performance.csv) stored bias under y_predicted - y_observed (-1.5264 degC on chronic hotspots). Under the explicit scientific convention y - y_hat, chronic hotspot bias is positive (+1.5264 degC).",
            "conditioning_statement": "Confidence intervals are conditional on the locked spatial holdout sample of 33 blocks and its observed spatial coverage.",
            "r2_interval_note": "Gate-03 requires confidence intervals for MAE, RMSE, and Mean Bias only. R2 is reported strictly as a point estimate.",
        },
        "pooled_holdout": {},
        "strata": {},
        "subtotals": {},
        "partition_verification": {},
    }

    mutually_exclusive_obs_sum = 0
    mutually_exclusive_cells_sum = 0

    for i, s_spec in enumerate(strata_definitions):
        key = s_spec["key"]
        mask = s_spec["mask"]
        sub_df = test_df[mask]
        n_obs = len(sub_df)
        n_cells = int(sub_df[["row", "col"]].drop_duplicates().shape[0])
        n_blocks_present = int(sub_df["block_id"].nunique())

        if s_spec["is_mutually_exclusive"]:
            mutually_exclusive_obs_sum += n_obs
            mutually_exclusive_cells_sum += n_cells

        y_sub = y_test[mask]
        pred_sub = preds[mask]
        res_sub = residuals[mask]

        # Recomputed Point Estimates
        mae_point = float(mean_absolute_error(y_sub, pred_sub))
        rmse_point = float(root_mean_squared_error(y_sub, pred_sub))
        r2_point = float(r2_score(y_sub, pred_sub))
        bias_point = float(np.mean(res_sub))

        # Block Bootstrap using independent stratum RNG
        rng = default_rng(child_seeds[i])
        boot_maes = []
        boot_rmses = []
        boot_biases = []

        for _ in range(replicates):
            sb = rng.choice(unique_blocks, size=n_blocks, replace=True)
            s_idx = np.concatenate([block_to_idx[b] for b in sb])
            s_mask = mask[s_idx]
            if not np.any(s_mask):
                continue
            b_res = residuals[s_idx][s_mask]
            boot_maes.append(float(np.mean(np.abs(b_res))))
            boot_rmses.append(float(np.sqrt(np.mean(b_res**2))))
            boot_biases.append(float(np.mean(b_res)))

        valid_reps = len(boot_maes)
        ci_mae = [float(np.percentile(boot_maes, 2.5)), float(np.percentile(boot_maes, 97.5))]
        ci_rmse = [float(np.percentile(boot_rmses, 2.5)), float(np.percentile(boot_rmses, 97.5))]
        ci_bias = [float(np.percentile(boot_biases, 2.5)), float(np.percentile(boot_biases, 97.5))]

        entry = {
            "key": key,
            "name": s_spec["name"],
            "definition": s_spec["definition"],
            "is_mutually_exclusive": s_spec["is_mutually_exclusive"],
            "observations_count": n_obs,
            "observations_share_pct": round(n_obs / len(test_df) * 100.0, 2),
            "distinct_cells_count": n_cells,
            "blocks_represented_count": n_blocks_present,
            "blocks_total_count": n_blocks,
            "valid_replicates_count": valid_reps,
            "requested_replicates_count": replicates,
            "metrics": {
                "mae": {
                    "point": round(mae_point, 4),
                    "ci_95": [round(ci_mae[0], 4), round(ci_mae[1], 4)],
                    "unit": "degC",
                },
                "rmse": {
                    "point": round(rmse_point, 4),
                    "ci_95": [round(ci_rmse[0], 4), round(ci_rmse[1], 4)],
                    "unit": "degC",
                },
                "mean_bias": {
                    "point": round(bias_point, 4),
                    "ci_95": [round(ci_bias[0], 4), round(ci_bias[1], 4)],
                    "convention": "y_observed - y_predicted",
                    "unit": "degC",
                },
                "r2": {
                    "point": round(r2_point, 4),
                    "confidence_interval": None,
                    "note": "Point estimate only; R2 interval not required by Gate-03",
                },
            },
        }

        if s_spec["category"] == "pooled":
            results_dict["pooled_holdout"] = entry
        elif s_spec["category"] == "stratum":
            results_dict["strata"][key] = entry
        elif s_spec["category"] == "subtotal":
            results_dict["subtotals"][key] = entry

    # Verify partition completeness
    assert mutually_exclusive_obs_sum == 203758, (
        f"Partition mismatch: 4 strata sum to {mutually_exclusive_obs_sum}, expected 203758"
    )
    assert mutually_exclusive_cells_sum == 10986, (
        f"Cell count mismatch: 4 strata sum to {mutually_exclusive_cells_sum}, expected 10986"
    )

    results_dict["partition_verification"] = {
        "expected_observations": 203758,
        "sum_mutually_exclusive_strata_observations": mutually_exclusive_obs_sum,
        "is_exact_partition": mutually_exclusive_obs_sum == 203758,
        "expected_distinct_cells": 10986,
        "sum_mutually_exclusive_strata_cells": mutually_exclusive_cells_sum,
        "strata_keys": ["non_hotspot", "transient", "frequent_non_chronic", "chronic_hotspot"],
    }

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results_dict, f, indent=2)
        print(f"\nAuthoritative bootstrap metrics persisted to: {output_path}")

    return results_dict


if __name__ == "__main__":
    args = parse_args()
    res = compute_metrics_and_bootstrap(
        dataset_path=args.dataset,
        split_path=args.split,
        model_path=args.model,
        output_path=args.output,
        replicates=args.replicates,
        seed=args.seed,
    )
    pooled = res["pooled_holdout"]["metrics"]
    print("\n" + "=" * 80)
    print("POOLED TEST SET METRICS (N = 203,758):")
    print(f"  MAE  : {pooled['mae']['point']} degC [95% CI: {pooled['mae']['ci_95'][0]}, {pooled['mae']['ci_95'][1]}]")
    print(f"  RMSE : {pooled['rmse']['point']} degC [95% CI: {pooled['rmse']['ci_95'][0]}, {pooled['rmse']['ci_95'][1]}]")
    print(f"  Bias : {pooled['mean_bias']['point']} degC [95% CI: {pooled['mean_bias']['ci_95'][0]}, {pooled['mean_bias']['ci_95'][1]}]")
    print(f"  R2   : {pooled['r2']['point']}")
    print("=" * 80)

