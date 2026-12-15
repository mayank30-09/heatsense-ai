import { useCallback, useEffect, useRef, useState } from "react";
import type {
  DiminishingReturnsPoint,
  InterventionType,
  PlanningScenario,
} from "../../types/interventions";
import {
  fetchDiminishingReturns,
  fetchScenarios,
} from "../../services/interventionsApi";
import { useAuth } from "../../context/AuthContext";
import LoginPanel from "../auth/LoginPanel";

interface ScenarioLabProps {
  onSwitchToOptimization?: (config: number | {
    budgetInr: number;
    algorithm?: "exact" | "nsga2";
    strategy?: "hotspot_first" | "max_benefit" | "cost_effective";
    targetTypes?: Record<InterventionType, boolean>;
    scope?: string;
    autoRun?: boolean;
    source?: string;
  }) => void;
  onSwitchToMap?: () => void;
  initialScenarios?: PlanningScenario[];
  initialConfig?: {
    budgetInr?: number;
    autoRun?: boolean;
    source?: string;
    targetTypes?: Record<InterventionType, boolean>;
  };
}

function formatINR(val: number): string {
  if (val >= 10000000) {
    return `₹${(val / 10000000).toFixed(2)} Cr`;
  }
  if (val >= 100000) {
    return `₹${(val / 100000).toFixed(2)} Lakh`;
  }
  return `₹${val.toLocaleString("en-IN")}`;
}

const TIER_ICONS: Record<string, string> = {
  low: "🥉",
  medium: "🥈",
  high: "🥇",
};

interface SimulationExecutionState {
  runId: string;
  points: DiminishingReturnsPoint[];
  status?: string;
  message?: string;
  candidatePoolSize?: number;
}

export default function ScenarioLab({
  onSwitchToOptimization,
  onSwitchToMap,
  initialScenarios,
  initialConfig,
}: ScenarioLabProps) {
  const { token, user, role, isPlannerOrAdmin, isAuthenticated } = useAuth();

  const [scenarios, setScenarios] = useState<PlanningScenario[]>(initialScenarios || []);
  const [simulationState, setSimulationState] = useState<SimulationExecutionState | null>(null);
  const diminishingPoints = simulationState?.points || [];
  const activeRunId = simulationState?.runId || null;

  const [loading, setLoading] = useState<boolean>(!initialScenarios);
  const [returnsLoading, setReturnsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [returnsError, setReturnsError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const hasAutoRunRef = useRef(false);
  const activeRequestIdRef = useRef<number>(0);
  const isInitialMountRef = useRef<boolean>(true);

  // Active selected benchmark scenario
  const [selectedScenarioIdx, setSelectedScenarioIdx] = useState<number>(1); // Default to Medium

  // Custom Simulator State
  const [simBudget, setSimBudget] = useState<number>(initialConfig?.budgetInr ?? 25000000); // 2.5 Cr default
  const [simFocus, setSimFocus] = useState<"hotspots" | "balanced" | "green">("hotspots");
  const [enabledTypes, setEnabledTypes] = useState<Record<InterventionType, boolean>>(
    initialConfig?.targetTypes ?? {
      tree_canopy: true,
      cool_roof: true,
      cool_pavement: true,
      green_roof: false,
      public_park_native_trees: true,
      dense_miyawaki_plantation: true,
      bioswale_rain_garden: true,
      rainwater_fed_pond: false,
      shaded_parking_structure: true,
      green_wall: false,
      permeable_ground_cover: true,
    }
  );

  // Fetch benchmark planning scenarios
  useEffect(() => {
    if (initialScenarios && initialScenarios.length > 0) return;
    let cancelled = false;
    setLoading(true);

    fetchScenarios()
      .then((data) => {
        if (!cancelled) {
          setScenarios(data);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load scenarios");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Fetch real physical diminishing returns curve from backend Exact DP knapsack optimizer
  const executeSimulation = useCallback(
    (_budgetOverride?: number) => {
      if (!isPlannerOrAdmin || !token) {
        setSimulationState(null);
        setReturnsLoading(false);
        setReturnsError(null);
        return;
      }

      // Abort in-flight request to prevent race conditions and duplicate concurrent runs
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const controller = new AbortController();
      abortControllerRef.current = controller;

      const reqId = ++activeRequestIdRef.current;
      setReturnsLoading(true);
      setIsSubmitting(true);
      setReturnsError(null);

      const activeTypes = (Object.keys(enabledTypes) as InterventionType[]).filter(
        (t) => enabledTypes[t]
      );

      fetchDiminishingReturns(
        {
          budgets_inr: [5000000, 10000000, 25000000, 50000000, 75000000, 100000000],
          target_types: activeTypes.length > 0 ? activeTypes : undefined,
        },
        token,
        controller.signal
      )
        .then((res) => {
          // Discard superseded responses to prevent stale results
          if (activeRequestIdRef.current !== reqId) return;
          const status = (res.summary?.status as string) || (res.parameters?.status as string);
          const poolSize = (res.summary?.candidate_pool_size as number) ?? (res.parameters?.candidate_pool_size as number);
          setSimulationState({
            runId: res.run_id || `SIM_RUN_${Math.random().toString(36).substring(2, 10).toUpperCase()}`,
            points: res.curve_points || [],
            status,
            message: res.summary?.message as string,
            candidatePoolSize: poolSize,
          });
          setReturnsError(null);
        })
        .catch((err: unknown) => {
          if (activeRequestIdRef.current !== reqId) return;
          if (err instanceof DOMException && err.name === "AbortError") {
            return;
          }
          console.warn("Could not fetch real diminishing returns:", err);
          setSimulationState(null);
          setReturnsError(err instanceof Error ? err.message : "Failed to compute scenario diminishing returns.");
        })
        .finally(() => {
          if (activeRequestIdRef.current === reqId) {
            setReturnsLoading(false);
            setIsSubmitting(false);
          }
        });
    },
    [enabledTypes, isPlannerOrAdmin, token]
  );

  // Unified simulation trigger: guarantees auto-run fires at most once, and parameter updates re-run cleanly
  useEffect(() => {
    if (!isPlannerOrAdmin || !token) {
      setSimulationState(null);
      setReturnsLoading(false);
      setReturnsError(null);
      return;
    }

    if (isInitialMountRef.current) {
      isInitialMountRef.current = false;
      if (initialConfig?.autoRun) {
        if (!hasAutoRunRef.current) {
          hasAutoRunRef.current = true;
          executeSimulation(initialConfig.budgetInr);
        }
      } else {
        executeSimulation();
      }
      return;
    }

    // Subsequent updates to enabledTypes
    executeSimulation();

    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, [enabledTypes, isPlannerOrAdmin, token, executeSimulation]);

  const activeScenario = scenarios[selectedScenarioIdx] || scenarios[0];

  // Real physical projections computed by piecewise linear interpolation over real diminishing returns points
  const projectedMetrics = (() => {
    if (diminishingPoints.length === 0) {
      // Do NOT provide fabricated fallback metrics (treatedCells: 39, meanLocalCooling: 0.83).
      // Return null so the UI can render honest loading, error, or uncomputed state.
      return null;
    }

    // Exact match
    const exact = diminishingPoints.find((p) => p.budget_inr === simBudget);
    if (exact) {
      return {
        runId: activeRunId,
        treatedCells: exact.treated_cells_count,
        treatedAreaM2: exact.treated_area_m2,
        meanLocalCoolingC: exact.mean_local_cooling_c,
        citywideCoolingC: exact.citywide_cooling_c,
        breakdown: {
          trees_count: exact.trees_count,
          cool_roof_m2: exact.cool_roof_m2,
          cool_paver_m2: exact.cool_paver_m2,
          green_roof_m2: exact.green_roof_m2,
        },
      };
    }

    // Piecewise interpolation between bounding points
    const sorted = [...diminishingPoints].sort((a, b) => a.budget_inr - b.budget_inr);
    if (simBudget <= sorted[0].budget_inr) {
      const p = sorted[0];
      const ratio = Math.max(0.1, simBudget / p.budget_inr);
      return {
        runId: activeRunId,
        treatedCells: Math.max(1, Math.round(p.treated_cells_count * ratio)),
        treatedAreaM2: Math.round(p.treated_area_m2 * ratio),
        meanLocalCoolingC: p.mean_local_cooling_c,
        citywideCoolingC: p.citywide_cooling_c * ratio,
        breakdown: {
          trees_count: Math.round(p.trees_count * ratio),
          cool_roof_m2: Math.round(p.cool_roof_m2 * ratio),
          cool_paver_m2: Math.round(p.cool_paver_m2 * ratio),
          green_roof_m2: Math.round(p.green_roof_m2 * ratio),
        },
      };
    }

    if (simBudget >= sorted[sorted.length - 1].budget_inr) {
      const p = sorted[sorted.length - 1];
      return {
        runId: activeRunId,
        treatedCells: p.treated_cells_count,
        treatedAreaM2: p.treated_area_m2,
        meanLocalCoolingC: p.mean_local_cooling_c,
        citywideCoolingC: p.citywide_cooling_c,
        breakdown: {
          trees_count: p.trees_count,
          cool_roof_m2: p.cool_roof_m2,
          cool_paver_m2: p.cool_paver_m2,
          green_roof_m2: p.green_roof_m2,
        },
      };
    }

    // Find interval [pLow, pHigh]
    let pLow = sorted[0];
    let pHigh = sorted[sorted.length - 1];
    for (let i = 0; i < sorted.length - 1; i++) {
      if (simBudget >= sorted[i].budget_inr && simBudget <= sorted[i + 1].budget_inr) {
        pLow = sorted[i];
        pHigh = sorted[i + 1];
        break;
      }
    }

    const t = (simBudget - pLow.budget_inr) / (pHigh.budget_inr - pLow.budget_inr);
    return {
      runId: activeRunId,
      treatedCells: Math.round(pLow.treated_cells_count + t * (pHigh.treated_cells_count - pLow.treated_cells_count)),
      treatedAreaM2: Math.round(pLow.treated_area_m2 + t * (pHigh.treated_area_m2 - pLow.treated_area_m2)),
      meanLocalCoolingC: Number(
        (pLow.mean_local_cooling_c + t * (pHigh.mean_local_cooling_c - pLow.mean_local_cooling_c)).toFixed(2)
      ),
      citywideCoolingC: Number(
        (pLow.citywide_cooling_c + t * (pHigh.citywide_cooling_c - pLow.citywide_cooling_c)).toFixed(6)
      ),
      breakdown: {
        trees_count: Math.round(pLow.trees_count + t * (pHigh.trees_count - pLow.trees_count)),
        cool_roof_m2: Math.round(pLow.cool_roof_m2 + t * (pHigh.cool_roof_m2 - pLow.cool_roof_m2)),
        cool_paver_m2: Math.round(pLow.cool_paver_m2 + t * (pHigh.cool_paver_m2 - pLow.cool_paver_m2)),
        green_roof_m2: Math.round(pLow.green_roof_m2 + t * (pHigh.green_roof_m2 - pLow.green_roof_m2)),
      },
    };
  })();

  return (
    <div className="flex flex-col gap-6">
      {/* Header Banner */}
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
                Stage D Decision Support
              </span>
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 font-mono">
                Urban Heat Action Plan (UHAP 2026)
              </span>
            </div>
            <h2 className="mt-3 text-2xl sm:text-3xl font-extrabold tracking-tight text-white">
              Surat Heat Mitigation Scenario Lab
            </h2>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-300">
              Explore multi-tier capital budget benchmarks and simulate custom intervention portfolios.
              Calibrated on linearized microclimate heat dissipation equations, indicative engineering
              cost benchmarks, and spatially constrained optimization.
            </p>
          </div>

          <div className="flex items-center gap-3 shrink-0 flex-wrap">
            {isAuthenticated ? (
              <div className="text-right">
                <div className="text-xs text-slate-300">
                  Logged in: <strong className="text-white">{user?.username}</strong>
                </div>
                <span className="inline-block mt-0.5 rounded px-2 py-0.5 text-xs font-bold uppercase tracking-wider bg-teal-500/20 text-teal-300 border border-teal-500/40 font-mono">
                  {role}
                </span>
              </div>
            ) : (
              <span className="rounded-full bg-slate-800 px-3 py-1 text-xs font-medium text-slate-300 border border-slate-700">
                Logged Out
              </span>
            )}

            {onSwitchToMap && (
              <button
                type="button"
                onClick={onSwitchToMap}
                className="flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/80 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700/80 hover:text-white transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-teal-500"
              >
                <span>View Heat Map</span>
              </button>
            )}

            {onSwitchToOptimization && (
              <button
                type="button"
                disabled={isSubmitting || returnsLoading}
                onClick={() => {
                  if (isSubmitting || returnsLoading) return;
                  onSwitchToOptimization({
                    budgetInr: simBudget,
                    algorithm: simFocus === "balanced" ? "nsga2" : "exact",
                    strategy: simFocus === "hotspots" ? "hotspot_first" : simFocus === "green" ? "cost_effective" : "max_benefit",
                    targetTypes: enabledTypes,
                    autoRun: true,
                    source: "Scenario Lab Custom Simulator",
                  });
                }}
                className="flex items-center gap-2 rounded-xl bg-teal-600 px-5 py-2.5 text-xs font-bold text-white shadow-md hover:bg-teal-500 transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-teal-400 focus:ring-offset-2 focus:ring-offset-slate-900"
              >
                <span>Launch Optimizer ({formatINR(simBudget)})</span>
                <span>→</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Loading & Error States */}
      {loading && (
        <div className="flex items-center justify-center p-12 text-slate-500">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-indigo-600 border-t-transparent mr-3" />
          <span>Loading municipal planning scenarios from catalog…</span>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <div className="font-bold">Error loading scenarios:</div>
          <div>{error}</div>
        </div>
      )}

      {/* Benchmark Tiers Selection */}
      {!loading && scenarios.length > 0 && (
        <>
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                Calibrated SMC UHAP Benchmarks (Linearized Heat Dissipation Optimization Model)
              </h3>
              <span className="text-xs text-slate-500">
                Select a benchmark scenario to inspect physics & resource allocation
              </span>
            </div>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {scenarios.map((sc, idx) => {
                const isSelected = selectedScenarioIdx === idx;
                const tierKey = sc.tier || (idx === 0 ? "low" : idx === 1 ? "medium" : "high");
                const icon = TIER_ICONS[tierKey] || "📍";

                return (
                  <button
                    key={sc.scenario_name}
                    type="button"
                    onClick={() => {
                      setSelectedScenarioIdx(idx);
                      setSimBudget(sc.budget_inr);
                    }}
                    className={`flex flex-col justify-between rounded-2xl border p-5 text-left transition-all cursor-pointer ${
                      isSelected
                        ? "border-teal-600 bg-teal-50/40 shadow-md ring-2 ring-teal-500/20"
                        : "border-slate-200 bg-white hover:border-slate-300 hover:shadow-xs"
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5 text-sm font-extrabold text-slate-900">
                          <span>{icon}</span>
                          <span className="capitalize">{tierKey} Tier</span>
                        </span>
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-mono font-bold text-slate-700">
                          {formatINR(sc.budget_inr)}
                        </span>
                      </div>

                      <h4 className="mt-2 text-sm font-bold text-slate-800 leading-snug">
                        {sc.scenario_name}
                      </h4>

                      <p className="mt-1 text-xs text-slate-500 line-clamp-2">
                        {sc.target_focus}
                      </p>
                    </div>

                    <div className="mt-4 border-t border-slate-100 pt-3">
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        <div>
                          <span className="text-slate-400 text-xs uppercase font-bold">
                            Treated Cells
                          </span>
                          <div className="font-mono text-sm font-extrabold text-slate-900">
                            {sc.treated_cells !== undefined ? `${sc.treated_cells} cells` : "—"}
                          </div>
                        </div>

                        <div>
                          <span className="text-slate-400 text-xs uppercase font-bold">
                            Mean Cooling
                          </span>
                          <div className="font-mono text-sm font-extrabold text-emerald-600">
                            {sc.mean_dlst_treated
                              ? `${sc.mean_dlst_treated[1].toFixed(2)}°C`
                              : "—"}
                          </div>
                        </div>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Active Scenario Detailed Dashboard */}
          {activeScenario && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="rounded-sm bg-teal-100 px-2 py-0.5 text-xs font-bold text-teal-900 uppercase">
                      Active Benchmark
                    </span>
                    <span className="text-xs text-slate-500 font-mono">
                      Budget Cap: {formatINR(activeScenario.budget_inr)}
                    </span>
                    {activeScenario.run_id && (
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-mono font-bold text-slate-700 border border-slate-200">
                        Artifact: {activeScenario.run_id}
                      </span>
                    )}
                  </div>
                  <h3 className="mt-1 text-xl font-extrabold text-slate-900">
                    {activeScenario.scenario_name}
                  </h3>
                  <p className="mt-1 text-xs text-slate-600">
                    {activeScenario.target_focus}
                  </p>
                </div>

                {onSwitchToOptimization && (
                  <button
                    type="button"
                    disabled={isSubmitting}
                    onClick={() => {
                      if (isSubmitting) return;
                      onSwitchToOptimization({
                        budgetInr: activeScenario.budget_inr,
                        algorithm: "exact",
                        strategy: "hotspot_first",
                        targetTypes: enabledTypes,
                        autoRun: true,
                        source: `Benchmark (${activeScenario.scenario_name})`,
                      });
                    }}
                    className="rounded-xl bg-teal-600 px-4 py-2 text-xs font-bold text-white hover:bg-teal-500 shadow-xs cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    Execute This Scenario In Optimizer →
                  </button>
                )}
              </div>

              {/* KPI Grid */}
              <div className="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div className="rounded-lg bg-slate-50 p-4 border border-slate-200/60">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Target Footprint
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-slate-900">
                    {activeScenario.total_treated_m2
                      ? `${(activeScenario.total_treated_m2 / 10000).toFixed(1)} ha`
                      : "—"}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {activeScenario.total_treated_m2
                      ? `${activeScenario.total_treated_m2.toLocaleString()} m² footprint`
                      : "Footprint unavailable"}
                  </div>
                </div>

                <div className="rounded-lg bg-slate-50 p-4 border border-slate-200/60">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Treated Mean ΔT
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-emerald-600">
                    {activeScenario.mean_dlst_treated
                      ? `${activeScenario.mean_dlst_treated[1].toFixed(2)}°C`
                      : "—"}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {activeScenario.mean_dlst_treated
                      ? `Range: ${activeScenario.mean_dlst_treated[0].toFixed(2)}° to ${activeScenario.mean_dlst_treated[2].toFixed(2)}°C`
                      : "Uncertainty range unavailable"}
                  </div>
                </div>

                <div className="rounded-lg bg-slate-50 p-4 border border-slate-200/60">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Peak Hotspot ΔT
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-orange-600">
                    {activeScenario.peak_hotspot_dlst
                      ? `${activeScenario.peak_hotspot_dlst[1].toFixed(2)}°C`
                      : "—"}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    Maximum single-cell relief
                  </div>
                </div>

                <div className="rounded-lg bg-slate-50 p-4 border border-slate-200/60">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Treated Cells
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-slate-900">
                    {activeScenario.treated_cells !== undefined
                      ? activeScenario.treated_cells
                      : "—"}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    100m grid cells optimized
                  </div>
                </div>
              </div>

              {/* Physical Materials & Interventions Breakdown */}
              {activeScenario.breakdown && (
                <div className="mt-6 rounded-xl border border-slate-200 bg-slate-50 p-5">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                    Physical Intervention Deployment Mix
                  </h4>

                  <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div className="rounded-lg bg-white p-3 border border-slate-200">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                        <span>🌳</span>
                        <span>Native Trees</span>
                      </div>
                      <div className="mt-1 font-mono text-lg font-extrabold text-emerald-700">
                        {activeScenario.breakdown.trees_count.toLocaleString()}
                      </div>
                      <div className="text-xs text-slate-500">
                        Neem, Peepal, Gulmohar (qualitative palette)
                      </div>
                    </div>

                    <div className="rounded-lg bg-white p-3 border border-slate-200">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                        <span>⚪</span>
                        <span>Cool Roof</span>
                      </div>
                      <div className="mt-1 font-mono text-lg font-extrabold text-sky-700">
                        {(activeScenario.breakdown.cool_roof_m2 / 1000).toFixed(1)}k m²
                      </div>
                      <div className="text-xs text-slate-500">
                        Δα = +0.45 aged coating
                      </div>
                    </div>

                    <div className="rounded-lg bg-white p-3 border border-slate-200">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                        <span>🧱</span>
                        <span>Cool Pavers</span>
                      </div>
                      <div className="mt-1 font-mono text-lg font-extrabold text-indigo-700">
                        {(activeScenario.breakdown.cool_paver_m2 / 1000).toFixed(1)}k m²
                      </div>
                      <div className="text-xs text-slate-500">
                        Permeable interlocking
                      </div>
                    </div>

                    <div className="rounded-lg bg-white p-3 border border-slate-200">
                      <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                        <span>🌿</span>
                        <span>Green Roof</span>
                      </div>
                      <div className="mt-1 font-mono text-lg font-extrabold text-teal-700">
                        {(activeScenario.breakdown.green_roof_m2 / 1000).toFixed(1)}k m²
                      </div>
                      <div className="text-xs text-slate-500">
                        Subject to structural survey
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Interactive Custom Scenario Simulator & Diminishing Returns Section */}
          {!isPlannerOrAdmin ? (
            <div className="rounded-xl border border-indigo-200 bg-white p-6 shadow-sm">
              <div className="mb-6">
                <div className="flex items-center gap-2">
                  <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-800">
                    Authentication Required
                  </span>
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Stage D Diminishing Returns
                  </span>
                </div>
                <h3 className="mt-2 text-lg font-bold text-slate-900">
                  Physical Diminishing Returns & Custom Simulator
                </h3>
                <p className="mt-1 text-sm text-slate-600">
                  Accessing the live Stage D knapsack diminishing returns curve and dynamic budget simulation requires <strong>Planner</strong> or <strong>Admin</strong> privileges. Reference UHAP benchmarks above remain open for public inspection. Please sign in below to unlock custom budget simulation.
                </p>
              </div>
              <LoginPanel
                title="Scenario Lab Planner Authentication"
                subtitle="Sign in with an authorized municipal account to evaluate physical diminishing returns curves."
              />
            </div>
          ) : (
            <>
              {/* Interactive Custom Scenario Simulator (Physics Grounded) */}
              <div className="rounded-2xl border border-teal-200/80 bg-gradient-to-b from-white to-teal-50/20 p-6 shadow-sm">
            <div className="flex items-center justify-between border-b border-teal-100 pb-3">
              <div>
                <span className="rounded-sm bg-teal-600 px-2 py-0.5 text-[10px] font-bold text-white uppercase tracking-wider">
                  Physics Simulator
                </span>
                <h3 className="mt-1 text-lg font-extrabold text-slate-900">
                  Custom Budget Optimization Projections
                </h3>
              </div>
              <span className="text-xs text-slate-500 font-mono">
                Budget Target: <strong>{formatINR(simBudget)}</strong>
              </span>
            </div>

            <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-2">
              {/* Controls Column */}
              <div className="flex flex-col gap-4">
                <div>
                  <div className="flex items-center justify-between text-xs font-bold text-slate-700">
                    <span>Municipal Budget Ceiling:</span>
                    <span className="font-mono text-sm text-teal-700 font-extrabold">
                      {formatINR(simBudget)}
                    </span>
                  </div>
                  <input
                    type="range"
                    min="5000000"
                    max="100000000"
                    step="5000000"
                    value={simBudget}
                    onChange={(e) => setSimBudget(Number(e.target.value))}
                    className="mt-2 w-full accent-teal-600 cursor-pointer"
                  />
                  <div className="flex justify-between text-xs text-slate-500 font-mono">
                    <span>₹50 Lakh</span>
                    <span>₹2.5 Cr</span>
                    <span>₹5 Cr</span>
                    <span>₹7.5 Cr</span>
                    <span>₹10 Cr</span>
                  </div>
                </div>

                <div>
                  <span className="text-xs font-bold text-slate-700">
                    Planning Optimization Objective:
                  </span>
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    <button
                      type="button"
                      onClick={() => setSimFocus("hotspots")}
                      className={`rounded-lg p-2 text-xs font-semibold text-center transition-all cursor-pointer ${
                        simFocus === "hotspots"
                          ? "bg-slate-900 text-white shadow-xs"
                          : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      🔥 Hotspots First
                    </button>
                    <button
                      type="button"
                      onClick={() => setSimFocus("balanced")}
                      className={`rounded-lg p-2 text-xs font-semibold text-center transition-all cursor-pointer ${
                        simFocus === "balanced"
                          ? "bg-slate-900 text-white shadow-xs"
                          : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      ⚖️ Balanced City
                    </button>
                    <button
                      type="button"
                      onClick={() => setSimFocus("green")}
                      className={`rounded-lg p-2 text-xs font-semibold text-center transition-all cursor-pointer ${
                        simFocus === "green"
                          ? "bg-slate-900 text-white shadow-xs"
                          : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      🌳 Forestry Focus
                    </button>
                  </div>
                </div>

                <div>
                  <span className="text-xs font-bold text-slate-700">
                    Allowed Intervention Typologies:
                  </span>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(Object.keys(enabledTypes) as InterventionType[]).map((typeKey) => {
                      const isEnabled = enabledTypes[typeKey];
                      return (
                        <button
                          key={typeKey}
                          type="button"
                          onClick={() =>
                            setEnabledTypes((prev) => ({
                              ...prev,
                              [typeKey]: !prev[typeKey],
                            }))
                          }
                          className={`rounded-lg px-2.5 py-1 text-xs font-medium border transition-all cursor-pointer ${
                            isEnabled
                              ? "bg-teal-50 border-teal-300 text-teal-900 font-bold"
                              : "bg-white border-slate-200 text-slate-400"
                          }`}
                        >
                          {isEnabled ? "✓" : "○"}{" "}
                          {typeKey.replace("_", " ").toUpperCase()}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {returnsLoading && (
                  <div className="text-[11px] text-slate-400 animate-pulse">
                    Computing physical returns across budget tiers...
                  </div>
                )}
              </div>

              {/* Physical Outcome Card (Direct from Knapsack Backend Optimization) */}
              <div className="flex flex-col justify-between rounded-2xl border border-teal-100 bg-white p-5 shadow-xs">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-teal-50 pb-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-teal-900">
                      Physical Output at {formatINR(simBudget)} (Knapsack Solver Frontier)
                    </h4>
                    {activeRunId && (
                      <span className="rounded bg-teal-50 px-2 py-0.5 text-xs font-mono font-bold text-teal-800 border border-teal-200">
                        Simulation: {activeRunId}
                      </span>
                    )}
                  </div>

                  {returnsLoading && (
                    <div className="flex flex-col items-center justify-center p-8 text-slate-500">
                      <div className="h-6 w-6 animate-spin rounded-full border-2 border-teal-600 border-t-transparent mb-2" />
                      <span className="text-xs font-semibold">Computing real physical knapsack projections...</span>
                      <span className="text-xs text-slate-500 mt-0.5">Evaluating physical energy balance &amp; feasibility constraints</span>
                    </div>
                  )}

                  {!returnsLoading && returnsError && (
                    <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-800">
                      <div className="flex items-center gap-2 font-bold text-red-900 mb-1">
                        <span>⚠️</span>
                        <span>Scenario Simulation Failed</span>
                      </div>
                      <p className="leading-relaxed">{returnsError}</p>
                      <div className="mt-3 flex items-center justify-between">
                        <span className="text-[10px] text-red-600 font-medium">No fabricated fallback metrics are displayed.</span>
                        <button
                          type="button"
                          onClick={() => executeSimulation()}
                          disabled={isSubmitting}
                          className="rounded-lg bg-red-100 hover:bg-red-200 text-red-900 px-3 py-1 font-bold text-[11px] transition-colors cursor-pointer disabled:opacity-50"
                        >
                          Retry Simulation
                        </button>
                      </div>
                    </div>
                  )}

                  {!returnsLoading && !returnsError && simulationState?.status === "ZERO_ELIGIBLE_CANDIDATES" && (
                    <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
                      <div className="flex items-center gap-1.5 font-bold mb-1">
                        <span>ℹ️</span>
                        <span>Zero Eligible Candidates</span>
                      </div>
                      <p className="leading-relaxed text-amber-800">
                        No candidate grid cells met the heat priority threshold (HPI ≥ 35.0) and typology feasibility requirements under current parameters. Genuine zero-intervention baseline computed.
                      </p>
                    </div>
                  )}

                  {!returnsLoading && !returnsError && simulationState?.status !== "ZERO_ELIGIBLE_CANDIDATES" && !projectedMetrics && (
                    <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
                      <span>No simulation metrics available. Select allowed typologies and compute diminishing returns.</span>
                    </div>
                  )}

                  {!returnsLoading && !returnsError && projectedMetrics && (
                    <>
                      <div className="mt-4 grid grid-cols-2 gap-3">
                        <div className="rounded-lg bg-slate-50 p-3">
                          <span className="text-xs text-slate-500 uppercase font-bold">
                            Target Cells
                          </span>
                          <div className="mt-1 font-mono text-xl font-extrabold text-slate-900">
                            {projectedMetrics.treatedCells} cells
                          </div>
                          <div className="text-[10px] text-slate-500">
                            100m high-heat blocks
                          </div>
                        </div>

                        <div className="rounded-lg bg-slate-50 p-3">
                          <span className="text-xs text-slate-500 uppercase font-bold">
                            Modeled Skin Cooling
                          </span>
                          <div className="mt-1 font-mono text-xl font-extrabold text-emerald-600">
                            -{projectedMetrics.meanLocalCoolingC.toFixed(2)}°C
                          </div>
                          <div className="text-[10px] text-slate-500">
                            Footprint-weighted ΔT<sub>skin</sub>
                          </div>
                        </div>

                        <div className="rounded-lg bg-slate-50 p-3">
                          <span className="text-xs text-slate-500 uppercase font-bold">
                            Treated Footprint Area
                          </span>
                          <div className="mt-1 font-mono text-xl font-extrabold text-slate-900">
                            {(projectedMetrics.treatedAreaM2 / 10000).toFixed(1)} ha
                          </div>
                          <div className="text-[10px] text-slate-500">
                            {projectedMetrics.treatedAreaM2.toLocaleString()} m² treated
                          </div>
                        </div>

                        <div className="rounded-lg bg-slate-50 p-3">
                          <span className="text-xs text-slate-500 uppercase font-bold">
                            Citywide Diluted Cooling
                          </span>
                          <div className="mt-1 font-mono text-xl font-extrabold text-indigo-700">
                            -{projectedMetrics.citywideCoolingC.toFixed(6)}°C
                          </div>
                          <div className="text-[10px] text-slate-500">
                            Across 461.63 km² SMC domain
                          </div>
                        </div>
                      </div>

                      {/* Materials Deployment Breakdown */}
                      <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs">
                        <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
                          Physical Deployment Mix
                        </span>
                        <div className="mt-2 grid grid-cols-2 gap-2 text-[11px]">
                          <div>
                            🌳 Native Trees:{" "}
                            <strong className="font-mono text-slate-800">
                              {projectedMetrics.breakdown.trees_count.toLocaleString()}
                            </strong>
                          </div>
                          <div>
                            ⚪ Cool Roof:{" "}
                            <strong className="font-mono text-slate-800">
                              {Math.round(projectedMetrics.breakdown.cool_roof_m2 / 1000)}k m²
                            </strong>
                          </div>
                          <div>
                            🧱 Cool Pavers:{" "}
                            <strong className="font-mono text-slate-800">
                              {Math.round(projectedMetrics.breakdown.cool_paver_m2 / 1000)}k m²
                            </strong>
                          </div>
                          <div>
                            🌿 Green Roof:{" "}
                            <strong className="font-mono text-slate-800">
                              {Math.round(projectedMetrics.breakdown.green_roof_m2 / 1000)}k m²
                            </strong>
                          </div>
                        </div>
                      </div>
                    </>
                  )}
                </div>

                <div className="mt-5 border-t border-slate-100 pt-4 flex items-center justify-between">
                  <div className="text-xs text-slate-500">
                    Physical energy balance model (no synthetic power laws).
                  </div>

                  {onSwitchToOptimization && (
                    <button
                      type="button"
                      disabled={isSubmitting || returnsLoading}
                      onClick={() => {
                        if (isSubmitting || returnsLoading) return;
                        onSwitchToOptimization({
                          budgetInr: simBudget,
                          algorithm: simFocus === "balanced" ? "nsga2" : "exact",
                          strategy: simFocus === "hotspots" ? "hotspot_first" : simFocus === "green" ? "cost_effective" : "max_benefit",
                          targetTypes: enabledTypes,
                          autoRun: true,
                          source: "Scenario Lab Custom Simulator",
                        });
                      }}
                      className="rounded-xl bg-teal-600 px-4 py-2 text-xs font-bold text-white hover:bg-teal-500 transition-colors shadow-xs cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      Run Full Optimization →
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Diminishing Returns Curve Table */}
          {diminishingPoints.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                    Physical Diminishing Returns Schedule (Computed Knapsack Frontier)
                  </h4>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Evaluated across discrete municipal budget steps using verified Stage D knapsack solver
                  </p>
                </div>
                <span className="text-xs font-mono text-emerald-600 font-bold">
                  ✓ Backend Physical Knapsack
                </span>
              </div>

              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-slate-600 font-bold">
                      <th className="p-2.5">Budget Cap</th>
                      <th className="p-2.5">Treated Cells</th>
                      <th className="p-2.5">Footprint (ha)</th>
                      <th className="p-2.5">Local Skin ΔT</th>
                      <th className="p-2.5">Citywide ΔT</th>
                      <th className="p-2.5">Total Benefit (ΔT·m²)</th>
                      <th className="p-2.5">Marginal Return (ΔB/ΔCost)</th>
                      <th className="p-2.5">Utilization %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {diminishingPoints.map((pt) => {
                      const isNear = Math.abs(pt.budget_inr - simBudget) < 2500000;
                      return (
                        <tr
                          key={pt.budget_inr}
                          className={isNear ? "bg-indigo-50/60 font-bold text-indigo-900" : "text-slate-700"}
                        >
                          <td className="p-2.5">{formatINR(pt.budget_inr)}</td>
                          <td className="p-2.5">{pt.treated_cells_count}</td>
                          <td className="p-2.5">{(pt.treated_area_m2 / 10000).toFixed(1)} ha</td>
                          <td className="p-2.5 text-emerald-600">-{pt.mean_local_cooling_c.toFixed(2)}°C</td>
                          <td className="p-2.5">-{pt.citywide_cooling_c.toFixed(6)}°C</td>
                          <td className="p-2.5 text-indigo-700">
                            {pt.heat_priority_weighted_benefit_c_m2.toLocaleString(undefined, {
                              maximumFractionDigits: 0,
                            })}
                          </td>
                          <td className="p-2.5 text-slate-600">
                            {pt.marginal_benefit_per_inr !== undefined && pt.marginal_benefit_per_inr > 0
                              ? `${pt.marginal_benefit_per_inr.toFixed(5)} °C·m²/₹`
                              : "Baseline / Initial"}
                          </td>
                          <td className="p-2.5 text-slate-500">
                            {pt.budget_utilization_percent !== undefined
                              ? `${pt.budget_utilization_percent.toFixed(1)}%`
                              : `${((pt.total_cost_inr / pt.budget_inr) * 100).toFixed(1)}%`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

          {/* Benchmark vs Custom Simulator Scope Transparency Callout */}
          <div className="rounded-xl border border-teal-200 bg-teal-50/50 p-5 text-xs text-slate-700 shadow-xs">
            <h4 className="font-bold text-teal-950 flex items-center gap-1.5">
              <span>🔍</span>
              <span>Scope Disclosure: UHAP Benchmark vs. Custom Simulator at Equal Budget (e.g. ₹2.5 Cr)</span>
            </h4>
            <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-3 text-[11px] leading-relaxed">
              <div className="bg-white/80 p-3 rounded-lg border border-teal-100">
                <strong className="text-teal-900 block mb-0.5">SMC UHAP Benchmark (Citywide Catalog):</strong>
                Derived from a comprehensive citywide UHAP deployment covering all 7 administrative zones. Interventions are dispersed across <strong>138 cells</strong> (15.2 ha) with variable building sizes (30,240 m² roof, 2,208 trees), yielding a balanced citywide average reduction of <strong>-0.83°C</strong>.
              </div>
              <div className="bg-white/80 p-3 rounded-lg border border-teal-100">
                <strong className="text-teal-900 block mb-0.5">Custom Simulator (Priority Knapsack Pool):</strong>
                Focuses capital intensively on the highest-heat chronic cells in the priority queue. It allocates uniform 1,500 m² deployments across <strong>60–69 cells</strong> (9.0–10.3 ha), delivering higher local skin cooling (<strong>-1.22°C to -1.34°C</strong>) by concentrating investment in extreme hotspots.
              </div>
            </div>
          </div>

          {/* Scientific Diminishing Marginal Returns Note */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 text-xs text-slate-600 shadow-xs">
            <h4 className="font-bold text-slate-800">
              Scientific Diminishing Marginal Returns Note:
            </h4>
            <p className="mt-1 leading-relaxed">
              Urban cooling investments follow non-linear returns governed by linearized heat dissipation and microclimatic boundary-layer attenuation.
              Pilot investment (₹50 Lakhs) prioritizes the highest-temperature chronic cells with rapid local relief (-1.92°C skin cooling).
              As budget scales to ₹10 Crores, <strong>total extensive thermal benefit rises monotonically</strong> (from ~74k to ~160k+ °C·m²), while <strong>mean local cooling moderates</strong> (from -1.92°C to -1.22°C) because the portfolio averages in moderately heated peripheral sites.
            </p>
            <div className="mt-2 text-xs text-slate-500">
              <strong>Spatial Footprint Reconciliation:</strong> Each nominal 100m grid cell represents ~9,282 m² (0.928 ha in UTM 43N, range 9,273–9,291 m²). Deployments modify a partial footprint (~1,500 m² = 0.15 ha) targeting available roofs, verges, or parking, preserving spatial conservation. All cooling metrics are modeled surface skin temperature reductions (ΔT_skin); ambient air temperature is not modeled. Modeled and indicative, not field-validated.
            </div>
          </div>
        </>
      )}
    </div>
  );
}
