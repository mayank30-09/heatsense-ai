import { useEffect, useMemo, useState } from "react";

interface ScienceGlossaryModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface GlossaryEntry {
  term: string;
  abbreviation?: string;
  category: "Remote Sensing" | "Index Formulation" | "Climatology" | "Intervention Physics";
  summary: string;
  details: string;
  reference?: string;
}

const GLOSSARY_ENTRIES: GlossaryEntry[] = [
  {
    term: "Land Surface Temperature vs. 2m Ambient Air Temperature",
    abbreviation: "LST (T_skin) vs. T_air",
    category: "Remote Sensing",
    summary:
      "Radiant radiometric skin temperature of physical ground surfaces (~10:30 local solar time, about 11:00 IST) is physically distinct from ambient 2 m air temperature.",
    details:
      "Landsat 8/9 TIRS-2 measures thermal infrared radiation emitted by surfaces (asphalt, concrete RCC roofs, vegetative canopy, water). During morning summer overpasses in Surat (~10:30 local solar time / ~11:00 IST), dark dry impervious surfaces often reach 48°C–54°C. In contrast, standard weather stations measure ambient air temperature at 2 m above ground, which is moderated by atmospheric convective mixing and typically measures 8°C–12°C cooler than sunlit surfaces during peak solar irradiance.",
    reference: "Voogt & Oke (2003); USGS Landsat Collection 2 Level-2 Surface Temperature",
  },
  {
    term: "Heat Priority Index",
    abbreviation: "HPI (Stage C)",
    category: "Index Formulation",
    summary:
      "Canonical 0–100 composite prioritization score combining four transparent physical layers without opaque black-box collapse.",
    details:
      "HPI = 100 × (0.40 × T_norm + 0.30 × P_persist + 0.15 × V_deficit + 0.15 × B_density). Normalized using verified baseline constants: LST normalized over [30.0°C, 50.0°C], Vegetation Deficit over NDVI [0.05, 0.45], Built-Up Density over NDBI [-0.25, 0.15], and Multi-Year Heat Persistence [0.0, 1.0]. Missing summer LST results in strict NULL score to prevent synthetic imputation.",
    reference: "SMC Urban Heat Action Plan (UHAP 2026); gis/heat_priority/scoring.py",
  },
  {
    term: "Multi-Year Heat Persistence",
    abbreviation: "P_persist",
    category: "Climatology",
    summary:
      "Fraction of observed summer seasons where a 100m grid cell ranks among the citywide upper thermal deciles.",
    details:
      "Calculated across multi-year validated satellite overpasses across Surat. Categorized into four persistence tiers: Chronic Hotspot (frequency ≥ 0.50 with multi-year recurrence), Frequent Hotspot (0.35–0.50), Occasional Hotspot (0.20–0.35), and Transient Extreme (< 0.20). Distinguishes persistent structural microclimate traps from transient meteorological heat spikes.",
    reference: "gis/heat_priority/persistence.py",
  },
  {
    term: "Chronic Heat Hotspots",
    abbreviation: "223 Cells (SMC)",
    category: "Index Formulation",
    summary:
      "Highest-priority 100m analytical grid cells exhibiting persistent extreme heat vulnerability across consecutive years.",
    details:
      "In Surat, exactly 223 cells satisfy the strict multi-year chronic criteria: hotspot frequency ≥ 0.50, at least 3 hot seasons, at least 2 distinct observation years, and at least 4 qualifying observation seasons. These 223 cells receive top priority for Stage D municipal cooling interventions.",
    reference: "Stage C Verified Catalog; Table stage_c_hpi_scores",
  },
  {
    term: "Quality & Confidence Index",
    abbreviation: "C_i (Quality Tier)",
    category: "Remote Sensing",
    summary:
      "Observational reliability rating [0.0, 1.0] reflecting QA saturation masks, cloud contamination distance, and clear-sky pass frequency.",
    details:
      "Derived from Landsat QA_PIXEL cloud/shadow masks and QA_RADSAT thermal radiometric saturation flags. Classified into four operational tiers: HIGH (C_i ≥ 0.85, primary policy grade), MODERATE (0.70 ≤ C_i < 0.85), LOW (0.50 ≤ C_i < 0.70), and INSUFFICIENT (C_i < 0.50, excluded from municipal intervention prioritization).",
    reference: "gis/heat_priority/quality.py",
  },
  {
    term: "Seasonal Composite vs. Single Scene",
    abbreviation: "Composite vs. Single Overpass",
    category: "Remote Sensing",
    summary:
      "Multi-scene pixel-wise median composites provide stable baseline climatology; single scenes provide near-real-time snapshots.",
    details:
      "Seasonal composites aggregate multiple cloud-free overpasses over a 3-month seasonal window (e.g., 22 scenes for Summer 2026, 14 scenes for Post-Monsoon 2025) using pixel-wise median filtering to eliminate transient cloud shadows and smoke anomalies. In contrast, single scenes capture an instantaneous snapshot (~10:30 local solar time / ~11:00 IST) for rapid post-event inspection.",
    reference: "gis/gee/seasonal_features.py; backend/app/api/v1/rasters.py",
  },
  {
    term: "Linearized Microclimate Heat Dissipation Model",
    abbreviation: "Linearized Energy Balance (h_eff = 45.6 W/m²·K)",
    category: "Intervention Physics",
    summary:
      "First-order linearized 1D steady-state surface energy balance; strictly modeled surface skin temperature (LST) upper bound, not ambient 2m air temperature.",
    details:
      "Stage D estimates local skin cooling using a simplified, uncalibrated heat dissipation equation (ΔT_cell = min(Cap_max, f_treated · |ΔT_skin| · C_attenuation · η_cell · contrast)) with effective conductance h_eff = 45.6 W/(m²·K) [DERIVED] and peak clear-sky solar irradiance I = 870 W/m² [ASSUMPTION]. Direct coating skin drop is |ΔT_skin| = (I · Δα) / h_eff = 8.59°C with aged albedo shift Δα = 0.45 [ASSUMPTION; ASTM D7897 is a laboratory weathering test protocol, not an albedo-shift value]. At the 100m cell scale, cooling incorporates an uncalibrated heuristic attenuation factor C_attenuation = 0.372 [ASSUMPTION], radiometric coupling η_cell = 1.00 [ASSUMPTION; range 0.75–1.00], thermal contrast [DERIVED], and an empirical saturation cap of 2.50 K [ASSUMPTION]. Footprint reconciliation: The production code derives dynamic rooftop areas per cell from building footprints (clamped at 80% of cell), not a static global constant. An illustrative 18% footprint fraction yields ~0.57°C (0.18 · 8.59 · 0.372); 15% represents the minimum built density eligibility threshold in rules.py (yielding ~0.48°C). Extensive thermal benefit is defined in code as benefit = A_roof · ΔT_cell (K·m²) and scales with roof area squared (proportional to A_roof²). This is strictly a modeled surface skin temperature reduction (LST upper bound); ambient 2m air temperature is unmodeled and in-situ air cooling is substantially smaller (~0.30°C–0.80°C).",
    reference: "docs/scientific/intervention_mechanics.md; gis/interventions/cooling_effects.py",
  },
  {
    term: "Physical Parameters Register (Gate-04)",
    abbreviation: "Gate-04 Parameters Register",
    category: "Intervention Physics",
    summary:
      "Authoritative register of physical constants, derivations, and empirical assumptions governing Stage D microclimatic cooling calculations.",
    details:
      "Catalog of 8 core physical parameters: (1) Aged cool roof albedo shift Δα = 0.45 [ASSUMPTION; ASTM D7897 is weathering protocol, not albedo shift]; (2) Solar irradiance I = 870 W/m² [ASSUMPTION; clear-sky May 15 overpass]; (3) Conductance h_eff = 45.6 W/(m²·K) [DERIVED; hc=38.9 + hr=6.5]; (4) Footprint dilution attenuation = 0.372 [ASSUMPTION; uncalibrated heuristic]; (5) Radiometric coupling η = 1.00 [ASSUMPTION; canyon range 0.75–1.00]; (6) Thermal contrast [DERIVED; LST/38.0, range 0.85–1.20]; (7) Roof fraction ranges [DERIVED; dynamic per-cell building footprint 2%–80%]; (8) Saturation cap = 2.50 K [ASSUMPTION; empirical cell-scale ceiling]. All cooling quantities are modeled surface skin temperature reductions (LST upper bound), not 2m air temperature. Extensive thermal benefit is defined as benefit = A_roof · ΔT_cell (K·m²) and scales with roof area squared (A_roof²).",
    reference: "docs/scientific/intervention_mechanics.md; backend /api/v1/heat-priority/model-validation",
  },
  {
    term: "Intervention Cost Accounting & Multiplier Decomposition (Gate-04)",
    abbreviation: "Cost Multiplier (1.3817 Baseline)",
    category: "Intervention Physics",
    summary:
      "Additive line-item capital markups (1.3817 linear baseline) and non-linear mobilization setup scaling; all rates are indicative unverified benchmarks.",
    details:
      "Decomposes the 1.3817 multiplier into additive components: 1.00 Direct + 0.06 Design + 0.1908 GST (18% on Direct+Design) + 0.1272 Contingency (12% on Direct+Design) + 0.0037 Flat Setup ≈ 1.3817. In production (costs.py), setup scales non-linearly with area (scaled_setup = base_setup · max(1.0, sqrt(area / ref_area))), resulting in typology- and scale-dependent markups (Cool Roof ~1.389x, Cool Pavement ~1.395x, Tree Canopy ~1.418x–1.441x, Green Roof ~1.441x). All direct rates (Cool Roof ₹300/m², Tree Canopy ₹2,000/tree, Cool Pavement ₹400/m², Green Roof ₹3,000/m²) are indicative benchmarks unverified against CPWD/SMC schedule documents. Eliminates legacy sequential compounding errors (1.4709x) and clarifies that water tanker delivery is strictly an Opex activity (3-year maintenance), not double-counted in Capex.",
    reference: "docs/scientific/cost_methodology.md; backend /api/v1/interventions/cost-methodology",
  },
  {
    term: "Canonical 100m Analytical Grid & Resolution",
    abbreviation: "100m Grid",
    category: "Remote Sensing",
    summary:
      "100 m is the analysis/reporting grid. Landsat TIRS native thermal sampling is about 100 m (distributed at 30 m); 30 m optical indices are aggregated to the grid. Cells are not building- or street-level measurements.",
    details:
      "100 m is the analysis/reporting grid. Landsat TIRS native thermal sampling is about 100 m (distributed at 30 m); 30 m optical indices are aggregated to the grid. Cells are not building- or street-level measurements.",
    reference: "USGS Landsat 8/9 Level-2 Science Product Guide; SMC Analytical Domain",
  },
];

export default function ScienceGlossaryModal({
  isOpen,
  onClose,
}: ScienceGlossaryModalProps) {
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [searchTerm, setSearchTerm] = useState<string>("");

  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const categories = useMemo(() => {
    return ["ALL", "Remote Sensing", "Index Formulation", "Climatology", "Intervention Physics"];
  }, []);

  const filteredEntries = useMemo(() => {
    return GLOSSARY_ENTRIES.filter((entry) => {
      const matchesCategory = selectedCategory === "ALL" || entry.category === selectedCategory;
      const matchesSearch =
        !searchTerm.trim() ||
        entry.term.toLowerCase().includes(searchTerm.toLowerCase()) ||
        (entry.abbreviation && entry.abbreviation.toLowerCase().includes(searchTerm.toLowerCase())) ||
        entry.summary.toLowerCase().includes(searchTerm.toLowerCase());
      return matchesCategory && matchesSearch;
    });
  }, [selectedCategory, searchTerm]);

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="glossary-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs"
    >
      <div className="relative max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200/90 bg-white p-5 sm:p-7 shadow-2xl scrollbar-thin">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-slate-100 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-bold text-teal-800 border border-teal-200 font-mono">
                Scientific Reference
              </span>
              <span className="text-xs text-slate-500 font-mono">HEATSENSE AI Standards</span>
            </div>
            <h2 id="glossary-modal-title" className="mt-1 text-2xl font-extrabold text-slate-900 tracking-tight">
              Science &amp; Metric Glossary
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Authoritative definitions, thermodynamic grounding, and remote sensing standards for Surat Municipal Corporation.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close glossary modal"
            className="rounded-full p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer focus:outline-none focus:ring-2 focus:ring-teal-600 transition-colors"
          >
            ✕
          </button>
        </div>

        {/* Filter & Search Bar */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1">
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setSelectedCategory(cat)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-all cursor-pointer ${
                  selectedCategory === cat
                    ? "bg-slate-900 text-white shadow-2xs font-bold"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {cat === "ALL" ? "All Categories" : cat}
              </button>
            ))}
          </div>

          <div className="relative">
            <input
              type="text"
              placeholder="Search concepts, terms..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-48 sm:w-56 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 placeholder-slate-500 focus:border-teal-600 focus:outline-none focus:ring-1 focus:ring-teal-600"
            />
            {searchTerm && (
              <button
                type="button"
                onClick={() => setSearchTerm("")}
                className="absolute right-2 top-1.5 text-xs text-slate-400 hover:text-slate-600"
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* Entry List */}
        <div className="mt-5 space-y-4">
          {filteredEntries.map((entry) => (
            <div
              key={entry.term}
              className="rounded-xl border border-slate-200/90 bg-slate-50/60 p-4 transition-all hover:border-teal-300 hover:bg-white hover:shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-sm font-extrabold text-slate-900">
                    {entry.term}
                  </h3>
                  {entry.abbreviation && (
                    <span className="rounded-md bg-slate-200/80 px-2 py-0.5 font-mono text-xs font-bold text-slate-700">
                      {entry.abbreviation}
                    </span>
                  )}
                </div>

                <span className="rounded-full bg-white px-2 py-0.5 text-xs font-bold text-teal-800 border border-teal-200">
                  {entry.category}
                </span>
              </div>

              <p className="mt-2 text-xs font-semibold text-slate-900 leading-relaxed">
                {entry.summary}
              </p>

              <p className="mt-1.5 text-xs text-slate-600 leading-relaxed">
                {entry.details}
              </p>

              {entry.reference && (
                <div className="mt-2 text-xs text-slate-500 italic">
                  Reference: {entry.reference}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="mt-6 flex justify-end border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="btn-primary text-xs"
          >
            Close Glossary
          </button>
        </div>
      </div>
    </div>
  );
}
