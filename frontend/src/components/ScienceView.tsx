import { useState, type ReactElement, type ReactNode } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { csvToToolRecords, splitList } from "../lib/records";
import { Card, Stat, axisProps, compact, fmt, money, tooltipProps, useToolForm } from "./toolkit";
import { ErrorLine, Grade, useTool } from "./securityKit";
import { Bars, Insights, MiniField, Pill, TextForm, pct, type Tone } from "./bizKit";
import { Table, TwoTableForm } from "./opsKit";

// Science lab: life-sciences, chemistry and physics tools for labs, biotech, food, agritech,
// chemical, energy and engineering businesses. Every card runs on sample data.

const num = (v: string): number | undefined => {
  const n = Number(v);
  return v.trim() === "" || !Number.isFinite(n) ? undefined : n;
};

/** "C3H8=44; O2=160" → { C3H8: 44, O2: 160 } */
export function parsePairs(text: string): Record<string, number> {
  const out: Record<string, number> = {};
  for (const part of text.split(/[;,\n]/)) {
    const m = part.split("=");
    if (m.length !== 2) continue;
    const k = m[0].trim();
    const n = Number(m[1]);
    if (k && m[1].trim() !== "" && Number.isFinite(n)) out[k] = n;
  }
  return out;
}

/** "1 kWh -> MJ" lines → conversions */
export function parseConversions(text: string): { value: number; from_unit: string; to_unit: string }[] {
  const out: { value: number; from_unit: string; to_unit: string }[] = [];
  for (const line of text.split("\n")) {
    const m = line.trim().match(/^(-?[\d.]+(?:e-?\d+)?)\s*(.+?)\s*(?:->|→|=>|\bto\b)\s*(.+)$/i);
    if (m && Number.isFinite(Number(m[1]))) out.push({ value: Number(m[1]), from_unit: m[2].trim(), to_unit: m[3].trim() });
  }
  return out;
}

function Chart({ label, children, height = 220 }: { label: string; children: ReactElement; height?: number }) {
  return (
    <figure className="chart" aria-label={label}>
      <ResponsiveContainer width="100%" height={height}>
        {children}
      </ResponsiveContainer>
    </figure>
  );
}

function Section({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  return (
    <section className="science-section" aria-label={title}>
      <h2 className="science-title">{title}</h2>
      <p className="muted small">{intro}</p>
      <div className="card-grid">{children}</div>
    </section>
  );
}

const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--text-muted)"];

// =================================================================== LIFE SCIENCES
interface TrialResult {
  events_required: number | null;
  control_arm: number;
  treatment_arm: number;
  evaluable_total: number;
  enrolled_total: number;
  enrolment_months: number;
  total_months: number;
  budget: number;
  budget_breakdown: Record<string, number>;
  scenarios: { label: string; evaluable: number; enrolled: number; months_total: number; budget: number }[];
  insights: string[];
}

function TrialCard() {
  const { form, result } = useToolForm<TrialResult>("clinical_trial_planner", [
    { name: "endpoint", label: "Endpoint", initial: "proportion", options: ["proportion", "mean", "survival"] },
    { name: "control_rate_pct", label: "Control rate %", initial: 40, optional: true },
    { name: "treatment_rate_pct", label: "Treatment rate %", initial: 55, optional: true },
    { name: "mean_difference", label: "Mean difference", initial: "", optional: true },
    { name: "standard_deviation", label: "Standard deviation", initial: "", optional: true },
    { name: "hazard_ratio", label: "Hazard ratio", initial: "", optional: true },
    { name: "event_probability_pct", label: "Patients with event %", initial: "", optional: true },
    { name: "power_pct", label: "Power", initial: 80, suffix: "%" },
    { name: "dropout_pct", label: "Dropout", initial: 10, suffix: "%" },
    { name: "sites", label: "Sites", initial: 12 },
    { name: "patients_per_site_month", label: "Patients / site / month", initial: 1.5 },
    { name: "cost_per_patient", label: "Cost per patient", initial: 15000 },
  ]);
  return (
    <Card title="Clinical trial planner" subtitle="Sample size and events for a proportion, mean or time-to-event endpoint, with dropout, enrolment timeline, budget and what-if scenarios.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Evaluable patients" value={`${result.control_arm} + ${result.treatment_arm}`} />
            <Stat label="Enrol" value={fmt(result.enrolled_total)} />
            <Stat label="Readout" value={`${fmt(result.total_months, 1)} months`} />
            <Stat label="Budget" value={compact.format(result.budget)} />
          </div>
          {result.events_required != null && <p className="small">Events needed for the log-rank test: {result.events_required}</p>}
          <Table label="Scenarios" head={["Scenario", "Evaluable", "Enrolled", "Months", "Budget"]} rows={result.scenarios.map((s) => [s.label, s.evaluable, s.enrolled, fmt(s.months_total, 1), money.format(s.budget)])} />
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

interface PipelineResult {
  assets: { name: string; phase: string; probability_of_approval_pct: number; launch_year: number; unrisked_npv: number; rnpv: number; readout_uplift: number | null; share_of_portfolio_pct: number }[];
  portfolio_rnpv: number;
  portfolio_unrisked_npv: number;
  risked_rd_spend: number;
  peak_funding_need: number;
  cash_flows: { year: number; risked_cash_flow: number }[];
  insights: string[];
}

const SAMPLE_PIPELINE = `name,phase,peak_sales,therapeutic_area,royalty_pct
ONC-101,phase2,900,oncology,
CNS-207,phase1,600,all,
DERM-12,phase3,350,all,
Partnered-AB,phase3,1200,all,12
Lead generic,approved,120,all,`;

function PipelineCard() {
  const [csv, setCsv] = useState(SAMPLE_PIPELINE);
  const [rate, setRate] = useState("10");
  const { data, error, loading, run } = useTool<PipelineResult>("drug_pipeline_valuation");
  return (
    <Card title="Drug pipeline valuation (rNPV)" subtitle="Risk-adjusted NPV with phase success rates, costs, launch ramp and loss of exclusivity; value uplift at each next readout and peak funding need.">
      <TextForm id="pipe-csv" label="Assets (CSV): name, phase (preclinical/phase1/phase2/phase3/filing/approved), peak_sales (millions), therapeutic_area (all/oncology), royalty_pct" value={csv} onChange={setCsv} busy={loading} action="Value pipeline" onSubmit={() => void run({ assets: csvToToolRecords(csv, { text: ["name", "phase", "therapeutic_area"] }), discount_rate_pct: Number(rate) })}>
        <MiniField id="pipe-rate" label="Discount rate %" value={rate} onChange={setRate} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Portfolio rNPV" value={fmt(data.portfolio_rnpv, 1)} />
            <Stat label="If all succeed" value={fmt(data.portfolio_unrisked_npv, 1)} />
            <Stat label="Risked R&D" value={fmt(data.risked_rd_spend, 1)} />
            <Stat label="Peak funding need" value={fmt(data.peak_funding_need, 1)} />
          </div>
          <Table
            label="Assets"
            head={["Asset", "Phase", "P(approval)", "Launch (yr)", "rNPV", "Readout uplift", "Share"]}
            rows={data.assets.map((a) => [a.name, a.phase, pct(a.probability_of_approval_pct, 1), fmt(a.launch_year, 1), <Pill tone={a.rnpv >= 0 ? "good" : "bad"}>{fmt(a.rnpv, 1)}</Pill>, a.readout_uplift == null ? "—" : fmt(a.readout_uplift, 1), pct(a.share_of_portfolio_pct)])}
          />
          <Chart label="Risk-adjusted portfolio cash flow by year">
            <LineChart data={data.cash_flows} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="year" {...axisProps} />
              <YAxis width={48} {...axisProps} axisLine={false} />
              <Tooltip {...tooltipProps} formatter={(v: unknown) => fmt(Number(v), 1)} />
              <Line dataKey="risked_cash_flow" name="Risked cash flow" stroke="var(--series-1)" strokeWidth={2} dot={false} />
            </LineChart>
          </Chart>
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface DiagResult {
  sensitivity: { value_pct: number; low_pct: number; high_pct: number };
  specificity: { value_pct: number; low_pct: number; high_pct: number };
  prevalence_used_pct: number;
  ppv_pct: number;
  npv_pct: number;
  positive_likelihood_ratio: number | null;
  negative_likelihood_ratio: number | null;
  total_cost: number;
  cost_per_case_found: number | null;
  prevalence_curve: { prevalence_pct: number; ppv_pct: number; npv_pct: number }[];
  insights: string[];
}

function DiagnosticCard() {
  const { form, result } = useToolForm<DiagResult>("diagnostic_test_evaluator", [
    { name: "true_positives", label: "True positives", initial: 92 },
    { name: "false_positives", label: "False positives", initial: 25 },
    { name: "false_negatives", label: "False negatives", initial: 8 },
    { name: "true_negatives", label: "True negatives", initial: 875 },
    { name: "target_prevalence_pct", label: "Target prevalence %", initial: 2, optional: true },
    { name: "population", label: "People screened", initial: 10000 },
    { name: "cost_per_test", label: "Cost per test", initial: 15 },
    { name: "cost_per_false_positive", label: "Cost per false alarm", initial: 250 },
  ]);
  return (
    <Card title="Diagnostic test evaluator" subtitle="Sensitivity and specificity with 95% intervals, PPV / NPV at your real prevalence, likelihood ratios and screening cost per case found.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Sensitivity" value={`${fmt(result.sensitivity.value_pct, 1)}% (${fmt(result.sensitivity.low_pct, 1)}–${fmt(result.sensitivity.high_pct, 1)})`} />
            <Stat label="Specificity" value={`${fmt(result.specificity.value_pct, 1)}% (${fmt(result.specificity.low_pct, 1)}–${fmt(result.specificity.high_pct, 1)})`} />
            <Stat label={`PPV at ${fmt(result.prevalence_used_pct, 2)}%`} value={pct(result.ppv_pct, 1)} tone={result.ppv_pct >= 50 ? "good" : "warn"} />
            <Stat label="NPV" value={pct(result.npv_pct, 2)} />
          </div>
          <Bars label="Positive predictive value by prevalence" items={result.prevalence_curve.map((p) => ({ key: String(p.prevalence_pct), label: `${p.prevalence_pct}% prevalence`, value: p.ppv_pct, display: `PPV ${fmt(p.ppv_pct, 1)}%`, tone: p.ppv_pct >= 50 ? "good" : "warn" }))} max={100} />
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

interface SurvivalResult {
  groups: { group: string; subjects: number; events: number; median_time: number | null; survival_at: { time: number; survival_pct: number; low_pct: number; high_pct: number }[]; curve: { time: number; survival_pct: number }[] }[];
  log_rank_p_value: number | null;
  hazard_ratio: number | null;
  hazard_ratio_groups: string[];
  insights: string[];
}

const SAMPLE_SURVIVAL = `group,time,event
New onboarding,2,yes
New onboarding,5,no
New onboarding,7,yes
New onboarding,11,no
New onboarding,12,no
New onboarding,14,yes
New onboarding,18,no
New onboarding,20,no
New onboarding,24,no
New onboarding,24,no
Old onboarding,1,yes
Old onboarding,2,yes
Old onboarding,3,yes
Old onboarding,4,no
Old onboarding,6,yes
Old onboarding,6,yes
Old onboarding,9,yes
Old onboarding,10,no
Old onboarding,13,yes
Old onboarding,24,no`;

function SurvivalCard() {
  const [csv, setCsv] = useState(SAMPLE_SURVIVAL);
  const [points, setPoints] = useState("6, 12");
  const { data, error, loading, run } = useTool<SurvivalResult>("survival_analysis");
  return (
    <Card title="Survival analysis" subtitle="Kaplan-Meier curves, medians and a log-rank test for patients, customers (churn) or equipment (failures), with censoring.">
      <TextForm
        id="surv-csv"
        label="Subjects (CSV): group, time, event (yes = event happened, no = still fine at last follow-up)"
        value={csv}
        onChange={setCsv}
        busy={loading}
        action="Analyse"
        onSubmit={() =>
          void run({
            records: csvToToolRecords(csv, { text: ["group"], bool: ["event"] }),
            time_points: splitList(points).map(Number).filter(Number.isFinite),
          })
        }
      >
        <MiniField id="surv-pts" label="Report at times" value={points} onChange={setPoints} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Log-rank p" value={data.log_rank_p_value == null ? "—" : fmt(data.log_rank_p_value, 4)} tone={data.log_rank_p_value != null && data.log_rank_p_value < 0.05 ? "good" : undefined} />
            <Stat label={data.hazard_ratio_groups.length ? `Hazard ratio ${data.hazard_ratio_groups.join(" vs ")}` : "Hazard ratio"} value={fmt(data.hazard_ratio, 2)} />
          </div>
          <Chart label="Kaplan-Meier survival curves">
            <LineChart margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="time" type="number" {...axisProps} />
              <YAxis domain={[0, 100]} width={40} {...axisProps} axisLine={false} />
              <Tooltip {...tooltipProps} formatter={(v: unknown) => `${fmt(Number(v), 1)}%`} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {data.groups.map((g, i) => (
                <Line key={g.group} data={g.curve} dataKey="survival_pct" name={g.group} type="stepAfter" stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={false} />
              ))}
            </LineChart>
          </Chart>
          <Table
            label="Groups"
            head={["Group", "Subjects", "Events", "Median", ...(data.groups[0]?.survival_at.map((s) => `S(${s.time})`) ?? [])]}
            rows={data.groups.map((g) => [g.group, g.subjects, g.events, g.median_time == null ? "not reached" : fmt(g.median_time, 1), ...g.survival_at.map((s) => `${fmt(s.survival_pct, 1)}%`)])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface NutritionResult {
  serving_size_g: number;
  us_label: { nutrient: string; label_value: string; daily_value_pct: number | null }[];
  eu_per_100g: Record<string, number>;
  uk_traffic_lights: Record<string, "green" | "amber" | "red">;
  allergens: string[];
  claims: string[];
  cost_per_serving: number | null;
  food_cost_pct: number | null;
  insights: string[];
}

const SAMPLE_RECIPE = `name,grams,energy_kcal,fat_g,saturated_fat_g,sodium_mg,carbohydrate_g,fiber_g,sugars_g,added_sugars_g,protein_g,cost_per_kg
Rolled oats,300,379,6.5,1.1,6,67.7,10.1,1,0,13.2,2
Honey,120,304,0,0,4,82.4,0.2,82.1,82.1,0.3,8
Almonds,100,579,49.9,3.8,1,21.6,12.5,4.4,0,21.2,14
Butter,50,717,81,51,643,0.1,0,0.1,0,0.9,10
Dark chocolate chips,60,546,31,19,24,61,7,48,48,4.9,12`;

const NUTRIENT_COLS = ["energy_kcal", "fat_g", "saturated_fat_g", "trans_fat_g", "cholesterol_mg", "sodium_mg", "carbohydrate_g", "fiber_g", "sugars_g", "added_sugars_g", "protein_g"];
const LIGHT_TONE: Record<string, Tone> = { green: "good", amber: "warn", red: "bad" };

export function recipeToIngredients(csv: string): Record<string, unknown>[] {
  return csvToToolRecords(csv, { text: ["name"], list: ["allergens"] }).map((row) => {
    const per: Record<string, unknown> = {};
    const ing: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(row)) {
      if (NUTRIENT_COLS.includes(k)) per[k] = v;
      else ing[k] = v;
    }
    return { ...ing, per_100g: per };
  });
}

function NutritionCard() {
  const [csv, setCsv] = useState(SAMPLE_RECIPE);
  const [name, setName] = useState("Granola bar");
  const [servings, setServings] = useState("12");
  const [price, setPrice] = useState("2.5");
  const { data, error, loading, run } = useTool<NutritionResult>("nutrition_label");
  return (
    <Card title="Nutrition label" subtitle="Recipe to label: FDA-rounded values and % daily value, EU per-100 g table, UK traffic lights, allergens, claims and food cost.">
      <TextForm
        id="nut-csv"
        label="Ingredients (CSV): name, grams, then nutrients per 100 g (energy_kcal, fat_g, saturated_fat_g, sodium_mg, carbohydrate_g, fiber_g, sugars_g, added_sugars_g, protein_g), cost_per_kg"
        value={csv}
        onChange={setCsv}
        busy={loading}
        action="Build label"
        onSubmit={() => {
          const args: Record<string, unknown> = { recipe_name: name || "Recipe", servings: Number(servings), ingredients: recipeToIngredients(csv) };
          if (num(price) !== undefined) args.price_per_serving = num(price);
          void run(args);
        }}
      >
        <MiniField id="nut-name" label="Product" value={name} onChange={setName} />
        <MiniField id="nut-serv" label="Servings" value={servings} onChange={setServings} />
        <MiniField id="nut-price" label="Price / serving" value={price} onChange={setPrice} placeholder="optional" />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Serving" value={`${fmt(data.serving_size_g, 0)} g`} />
            <Stat label="Cost / serving" value={data.cost_per_serving == null ? "—" : fmt(data.cost_per_serving, 2)} />
            <Stat label="Food cost" value={pct(data.food_cost_pct, 0)} tone={data.food_cost_pct == null ? undefined : data.food_cost_pct <= 35 ? "good" : "warn"} />
          </div>
          <Table label="US label (per serving)" head={["Nutrient", "Label", "% DV"]} rows={data.us_label.map((l) => [l.nutrient, l.label_value, l.daily_value_pct == null ? "" : `${l.daily_value_pct}%`])} />
          <p className="small">
            UK front of pack:{" "}
            {Object.entries(data.uk_traffic_lights).map(([k, v]) => (
              <Pill key={k} tone={LIGHT_TONE[v]}>
                {k}
              </Pill>
            ))}
          </p>
          {data.allergens.length > 0 && <p className="small">Contains: {data.allergens.join(", ")}</p>}
          {data.claims.length > 0 && <p className="small">Eligible claims: {data.claims.join("; ")}</p>}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface CropResult {
  nutrient_need_kg_ha: Record<string, number>;
  fertiliser_plan: { product: string; kg_per_ha: number; total_kg: number; cost: number }[];
  crop_water_need_mm: number;
  irrigation_m3: number;
  revenue: number;
  margin: number;
  margin_per_ha: number;
  break_even_yield_t_ha: number;
  insights: string[];
}

function CropCard() {
  const { form, result } = useToolForm<CropResult>("crop_planner", [
    { name: "crop", label: "Crop", initial: "maize", options: ["maize", "wheat", "rice", "soybean", "potato", "tomato", "cotton"] },
    { name: "area_ha", label: "Area", initial: 40, suffix: "ha" },
    { name: "target_yield_t_ha", label: "Target yield", initial: 9, suffix: "t/ha" },
    { name: "crop_price_per_t", label: "Price per tonne", initial: 210 },
    { name: "soil_n_kg_ha", label: "Soil N", initial: 40, suffix: "kg/ha" },
    { name: "soil_p2o5_kg_ha", label: "Soil P₂O₅", initial: 25, suffix: "kg/ha" },
    { name: "soil_k2o_kg_ha", label: "Soil K₂O", initial: 120, suffix: "kg/ha" },
    { name: "et0_mm_day", label: "ET₀", initial: 5, suffix: "mm/day" },
    { name: "effective_rain_mm", label: "Effective rain", initial: 250, suffix: "mm" },
    { name: "irrigation_efficiency_pct", label: "Irrigation efficiency", initial: 75, suffix: "%" },
  ]);
  return (
    <Card title="Crop planner" subtitle="Agritech: fertiliser products from a nutrient budget, FAO-56 crop water need, irrigation volume, margin per hectare and break-even yield.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Margin" value={money.format(result.margin)} tone={result.margin >= 0 ? "good" : "bad"} />
            <Stat label="Per hectare" value={money.format(result.margin_per_ha)} />
            <Stat label="Break-even yield" value={`${fmt(result.break_even_yield_t_ha, 2)} t/ha`} />
            <Stat label="Irrigation" value={`${compact.format(result.irrigation_m3)} m³`} />
          </div>
          <Table label="Fertiliser plan" head={["Product", "kg/ha", "Total kg", "Cost"]} rows={result.fertiliser_plan.map((f) => [f.product, fmt(f.kg_per_ha, 1), money.format(f.total_kg), money.format(f.cost)])} />
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

// ======================================================================== CHEMISTRY
interface MolResult {
  results: { input: string; hill_formula: string; molar_mass: number; monoisotopic_mass: number | null; degree_of_unsaturation: number | null; moles_from_mass: number | null; composition: { element: string; mass_pct: number }[] }[];
  insights: string[];
}

function MolecularCard() {
  const [text, setText] = useState("C8H10N4O2\nCa(OH)2\nCuSO4·5H2O\nC9H8O4");
  const [mass, setMass] = useState("10");
  const { data, error, loading, run } = useTool<MolResult>("molecular_calculator");
  return (
    <Card title="Molecular calculator" subtitle="Molar mass, mass composition, monoisotopic mass, unsaturation and grams ↔ moles for formulas with groups and hydrates.">
      <TextForm
        id="mol-f"
        label="Formulas (one per line)"
        value={text}
        onChange={setText}
        busy={loading}
        rows={4}
        action="Calculate"
        onSubmit={() => {
          const args: Record<string, unknown> = { mode: "formula", formulas: splitList(text) };
          if (num(mass) !== undefined) args.mass_g = num(mass);
          void run(args);
        }}
      >
        <MiniField id="mol-mass" label="Mass to convert (g)" value={mass} onChange={setMass} placeholder="optional" />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <Table
            label="Formulas"
            head={["Formula", "Hill", "g/mol", "Exact mass", "DBE", "Moles", "Composition"]}
            rows={data.results.map((r) => [r.input, r.hill_formula, fmt(r.molar_mass, 3), r.monoisotopic_mass == null ? "—" : fmt(r.monoisotopic_mass, 4), r.degree_of_unsaturation == null ? "—" : fmt(r.degree_of_unsaturation, 1), r.moles_from_mass == null ? "—" : fmt(r.moles_from_mass, 5), <span className="small">{r.composition.map((c) => `${c.element} ${fmt(c.mass_pct, 1)}%`).join(", ")}</span>])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface StoichResult {
  balanced_equation: string;
  species: { formula: string; role: string; coefficient: number; molar_mass: number; charged_g: number | null; left_over_g: number | null; theoretical_g: number | null }[];
  limiting_reagent: string | null;
  theoretical_yield_g: number | null;
  percent_yield: number | null;
  atom_economy_pct: number;
  e_factor: number | null;
  raw_material_cost_per_kg_product: number | null;
  insights: string[];
}

function StoichCard() {
  const [eq, setEq] = useState("C7H6O3 + C4H6O3 -> C9H8O4 + C2H4O2");
  const [masses, setMasses] = useState("C7H6O3=138; C4H6O3=120");
  const [product, setProduct] = useState("C9H8O4");
  const [actual, setActual] = useState("150");
  const [prices, setPrices] = useState("C7H6O3=3.2; C4H6O3=1.4");
  const { data, error, loading, run } = useTool<StoichResult>("reaction_stoichiometry");
  return (
    <Card title="Reaction stoichiometry" subtitle="Balance any equation exactly, then limiting reagent, yields, atom economy, E-factor and raw-material cost per kg of product.">
      <TextForm
        id="st-eq"
        label="Reaction (balanced or not), e.g. A + B -> C + D"
        value={eq}
        onChange={setEq}
        busy={loading}
        rows={2}
        action="Balance & calculate"
        onSubmit={() => {
          const args: Record<string, unknown> = { equation: eq, reactant_masses_g: parsePairs(masses), price_per_kg: parsePairs(prices) };
          if (product.trim()) args.desired_product = product.trim();
          if (num(actual) !== undefined) args.actual_yield_g = num(actual);
          void run(args);
        }}
      >
        <MiniField id="st-m" label="Grams charged (A=1; B=2)" value={masses} onChange={setMasses} />
        <MiniField id="st-p" label="Desired product" value={product} onChange={setProduct} />
        <MiniField id="st-a" label="Isolated (g)" value={actual} onChange={setActual} placeholder="optional" />
        <MiniField id="st-c" label="Price / kg (A=1)" value={prices} onChange={setPrices} placeholder="optional" />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <p className="mono">{data.balanced_equation}</p>
          <div className="stats">
            <Stat label="Limiting reagent" value={data.limiting_reagent ?? "—"} />
            <Stat label="Theoretical yield" value={data.theoretical_yield_g == null ? "—" : `${fmt(data.theoretical_yield_g, 2)} g`} />
            <Stat label="Yield" value={pct(data.percent_yield, 1)} />
            <Stat label="Atom economy" value={pct(data.atom_economy_pct, 1)} tone={data.atom_economy_pct >= 70 ? "good" : data.atom_economy_pct >= 50 ? "warn" : "bad"} />
          </div>
          <Table label="Species" head={["Species", "Role", "Coef.", "g/mol", "Charged g", "Left over g", "Theoretical g"]} rows={data.species.map((s) => [s.formula, s.role, s.coefficient, fmt(s.molar_mass, 2), s.charged_g == null ? "—" : fmt(s.charged_g, 2), s.left_over_g == null ? "—" : fmt(s.left_over_g, 2), s.theoretical_g == null ? "—" : fmt(s.theoretical_g, 2)])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface SolutionResult {
  steps: { label: string; amount: number; unit: string }[];
  serial: { tube: number; concentration: number }[];
  pka_used: number | null;
  base_to_acid_ratio: number | null;
  buffer_capacity_mm_per_ph: number | null;
  insights: string[];
}

const SOLUTION_FIELDS: Record<string, [string, string, string][]> = {
  molarity: [
    ["formula", "Formula", "NaCl"],
    ["target_concentration", "Concentration", "0.5"],
    ["volume_ml", "Volume (mL)", "250"],
    ["purity_pct", "Purity %", "99.5"],
  ],
  dilution: [
    ["stock_concentration", "Stock concentration", "10"],
    ["target_concentration", "Target concentration", "0.5"],
    ["volume_ml", "Final volume (mL)", "100"],
  ],
  serial: [
    ["stock_concentration", "Stock concentration", "1000"],
    ["dilution_factor", "Fold per step", "10"],
    ["steps", "Tubes", "6"],
    ["volume_ml", "Volume per tube (mL)", "0.9"],
  ],
  buffer: [
    ["ph", "pH", "7.4"],
    ["buffer_molarity", "Buffer molarity (M)", "0.05"],
    ["volume_ml", "Volume (mL)", "1000"],
    ["temperature_c", "Temperature (°C)", "25"],
  ],
};

function SolutionCard() {
  const [mode, setMode] = useState("buffer");
  const [buffer, setBuffer] = useState("tris");
  const [unit, setUnit] = useState("M");
  const [modeValues, setModeValues] = useState<Record<string, Record<string, string>>>(() =>
    Object.fromEntries(Object.entries(SOLUTION_FIELDS).map(([m, fs]) => [m, Object.fromEntries(fs.map(([k, , v]) => [k, v]))])),
  );
  const { data, error, loading, run } = useTool<SolutionResult>("solution_prep");
  const fields = SOLUTION_FIELDS[mode];
  const submit = () => {
    const args: Record<string, unknown> = { mode };
    for (const [k] of fields) {
      const v = modeValues[mode][k];
      if (k === "formula") {
        if (v.trim()) args.formula = v.trim();
      } else if (num(v) !== undefined) args[k] = num(v);
    }
    if (mode === "buffer") args.buffer = buffer;
    if (mode === "molarity" || mode === "dilution") args.unit = unit;
    void run(args);
  };
  return (
    <Card title="Solution & buffer prep" subtitle="What to weigh for molar, mg/mL or % solutions, C1V1 dilutions, serial dilution series and buffer recipes with temperature-corrected pKa.">
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="inline-fields">
          <MiniField id="sol-mode" label="Mode" value={mode} onChange={setMode} options={[["buffer", "Buffer recipe"], ["molarity", "Weigh a solution"], ["dilution", "Dilution (C1V1)"], ["serial", "Serial dilution"]]} />
          {mode === "buffer" && <MiniField id="sol-buf" label="Buffer" value={buffer} onChange={setBuffer} options={[["acetate", "Acetate (pKa 4.76)"], ["mes", "MES (6.15)"], ["phosphate", "Phosphate (7.20)"], ["hepes", "HEPES (7.48)"], ["tris", "Tris (8.07)"], ["carbonate", "Carbonate (10.33)"]]} />}
          {(mode === "molarity" || mode === "dilution") && <MiniField id="sol-unit" label="Unit" value={unit} onChange={setUnit} options={[["M", "M"], ["mM", "mM"], ["uM", "µM"], ["mg/mL", "mg/mL"], ["%w/v", "% w/v"]]} />}
          {fields.map(([k, label]) => (
            <MiniField key={`${mode}-${k}`} id={`sol-${mode}-${k}`} label={label} value={modeValues[mode][k]} onChange={(v) => setModeValues((mv) => ({ ...mv, [mode]: { ...mv[mode], [k]: v } }))} />
          ))}
        </div>
        <div className="form-actions">
          <button className="btn primary" disabled={loading}>
            {loading ? "Working…" : "Calculate recipe"}
          </button>
        </div>
      </form>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          {data.pka_used != null && (
            <div className="stats">
              <Stat label="pKa used" value={fmt(data.pka_used, 2)} />
              <Stat label="Base : acid" value={fmt(data.base_to_acid_ratio, 3)} />
              <Stat label="Capacity" value={`${fmt(data.buffer_capacity_mm_per_ph, 1)} mM/pH`} />
            </div>
          )}
          <Table label="Recipe" head={["Step", "Amount"]} rows={data.steps.map((s) => [s.label, `${fmt(s.amount, 4)} ${s.unit}`])} />
          {data.serial.length > 0 && <Table label="Dilution series" head={["Tube", "Concentration"]} rows={data.serial.map((t) => [t.tube, String(t.concentration)])} />}
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface ShelfResult {
  order: string;
  fits: { temperature_c: number; points: number; rate_constant: number; r_squared: number; time_to_limit: number | null }[];
  activation_energy_kj_mol: number | null;
  q10_at_storage: number | null;
  shelf_life: number | null;
  shelf_life_conservative: number | null;
  shelf_life_by_zone: Record<string, number | null>;
  insights: string[];
}

const SAMPLE_STABILITY = `temperature_c,time,value
40,0,100.1
40,1,98.0
40,3,94.3
40,6,88.4
50,0,99.9
50,1,95.4
50,2,91.4
50,3,87.1
60,0,100.0
60,0.5,95.1
60,1,90.3
60,1.5,86.1`;

function ShelfCard() {
  const [csv, setCsv] = useState(SAMPLE_STABILITY);
  const [spec, setSpec] = useState("90");
  const [storage, setStorage] = useState("25");
  const { data, error, loading, run } = useTool<ShelfResult>("shelf_life_predictor");
  return (
    <Card title="Shelf-life predictor" subtitle="Accelerated stability → degradation rate per temperature, Arrhenius activation energy, shelf life at storage and per ICH climate zone.">
      <TextForm id="sh-csv" label="Stability results (CSV): temperature_c, time (months), value (e.g. assay % of label)" value={csv} onChange={setCsv} busy={loading} action="Predict shelf life" onSubmit={() => void run({ observations: csvToToolRecords(csv), spec_limit: Number(spec), storage_temperature_c: Number(storage) })}>
        <MiniField id="sh-spec" label="Spec limit" value={spec} onChange={setSpec} />
        <MiniField id="sh-st" label="Storage °C" value={storage} onChange={setStorage} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Shelf life" value={data.shelf_life == null ? "—" : `${fmt(data.shelf_life, 1)} months`} />
            <Stat label="Conservative (95%)" value={data.shelf_life_conservative == null ? "—" : `${fmt(data.shelf_life_conservative, 1)} months`} />
            <Stat label="Activation energy" value={data.activation_energy_kj_mol == null ? "—" : `${fmt(data.activation_energy_kj_mol, 0)} kJ/mol`} />
            <Stat label="Q10" value={fmt(data.q10_at_storage, 2)} />
          </div>
          <Bars label="Shelf life by storage condition" items={Object.entries(data.shelf_life_by_zone).map(([k, v]) => ({ key: k, label: k, value: v ?? 0, display: v == null ? "—" : `${fmt(v, 1)} mo` }))} />
          <Table label={`Fits (${data.order} order)`} head={["°C", "Points", "Rate", "R²", "Reaches limit"]} rows={data.fits.map((f) => [f.temperature_c, f.points, String(f.rate_constant), fmt(f.r_squared, 4), f.time_to_limit == null ? "—" : fmt(f.time_to_limit, 2)])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface GreenResult {
  pmi: number;
  e_factor: number;
  e_factor_excluding_water: number;
  solvent_intensity: number;
  solvents: { name: string; mass_kg: number; classification: string; substitute: string | null }[];
  benchmark: string;
  score: number;
  grade: string;
  waste_cost: number;
  insights: string[];
}

const SAMPLE_PROCESS = `name,mass_kg,role,recycled_pct
Carboxylic acid,8,reactant,
Amine,6,reactant,
HATU,15,reagent,
DIPEA,7,reagent,
DMF,120,solvent,
Dichloromethane,90,workup,
Ethyl acetate,150,workup,60
Water,300,water,`;

const CLASS_TONE: Record<string, Tone> = { recommended: "good", problematic: "warn", hazardous: "bad", "highly hazardous": "bad" };

function GreenCard() {
  const [csv, setCsv] = useState(SAMPLE_PROCESS);
  const [product, setProduct] = useState("10");
  const [ae, setAe] = useState("72");
  const [industry, setIndustry] = useState("pharma");
  const { data, error, loading, run } = useTool<GreenResult>("green_chemistry_scorecard");
  return (
    <Card title="Green chemistry scorecard" subtitle="PMI and E-factor against sector benchmarks, CHEM21-style solvent classes with greener swaps, recycling credit and an A–E grade.">
      <TextForm
        id="gr-csv"
        label="Inputs per batch (CSV): name, mass_kg, role (reactant/reagent/catalyst/solvent/workup/water), recycled_pct"
        value={csv}
        onChange={setCsv}
        busy={loading}
        action="Score process"
        onSubmit={() => {
          const args: Record<string, unknown> = { process_name: "Process", product_mass_kg: Number(product), industry, materials: csvToToolRecords(csv, { text: ["name", "role"] }), waste_disposal_cost_per_kg: 1.2 };
          if (num(ae) !== undefined) args.atom_economy_pct = num(ae);
          void run(args);
        }}
      >
        <MiniField id="gr-prod" label="Product kg" value={product} onChange={setProduct} />
        <MiniField id="gr-ae" label="Atom economy %" value={ae} onChange={setAe} placeholder="optional" />
        <MiniField id="gr-ind" label="Sector" value={industry} onChange={setIndustry} options={[["pharma", "Pharma"], ["fine_chemicals", "Fine chemicals"], ["bulk_chemicals", "Bulk chemicals"], ["oil_refining", "Oil refining"]]} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="result-head">
            <Grade grade={data.grade} score={data.score} />
            <div className="stats">
              <Stat label="PMI" value={fmt(data.pmi, 1)} />
              <Stat label="E-factor" value={`${fmt(data.e_factor, 1)} (${fmt(data.e_factor_excluding_water, 1)} dry)`} />
              <Stat label="Waste cost / batch" value={money.format(data.waste_cost)} />
            </div>
          </div>
          <p className="small muted">{data.benchmark}</p>
          <Table label="Solvents" head={["Solvent", "kg (net)", "Class", "Greener option"]} rows={data.solvents.map((s) => [s.name, fmt(s.mass_kg, 1), <Pill tone={CLASS_TONE[s.classification] ?? "neutral"}>{s.classification}</Pill>, s.substitute ?? "—"])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface StorageResult {
  chemicals: { name: string; hazard_classes: string[]; inferred: boolean; storage_group: string; location: string }[];
  conflicts: { location: string; chemical_a: string; chemical_b: string; risk: string }[];
  unknown: string[];
  insights: string[];
}

const SAMPLE_STORE = `name,location,quantity,hazard_classes
Acetone,Cabinet A,60,
Ethanol,Cabinet A,40,
Nitric acid,Cabinet A,5,
Hydrochloric acid,Cabinet B,10,
Sodium hydroxide,Cabinet B,8,
Hydrogen peroxide,Cabinet C,10,
Sodium metal,Cabinet C,0.5,
Resin R-7,Shelf 2,25,flammable;toxic`;

function StorageCard() {
  const [csv, setCsv] = useState(SAMPLE_STORE);
  const { data, error, loading, run } = useTool<StorageResult>("chemical_storage_planner");
  return (
    <Card title="Chemical storage planner" subtitle="Storage group per chemical and incompatible pairs kept together (acids/bases, oxidizers/flammables, water-reactives), plus flammable limits.">
      <TextForm id="cs-csv" label="Inventory (CSV): name, location, quantity, hazard_classes (a;b, blank = infer for common chemicals)" value={csv} onChange={setCsv} busy={loading} action="Check storage" onSubmit={() => void run({ chemicals: csvToToolRecords(csv, { text: ["name", "location"], list: ["hazard_classes"] }) })} />
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Conflicts" value={fmt(data.conflicts.length)} tone={data.conflicts.length ? "bad" : "good"} />
            <Stat label="Unknown hazards" value={fmt(data.unknown.length)} tone={data.unknown.length ? "warn" : undefined} />
          </div>
          {data.conflicts.length > 0 && <Table label="Separate these" head={["Location", "Chemicals", "Risk"]} rows={data.conflicts.map((c) => [c.location, `${c.chemical_a} + ${c.chemical_b}`, c.risk])} />}
          <Table label="Storage groups" head={["Chemical", "Hazards", "Store in"]} rows={data.chemicals.map((c) => [c.name, c.hazard_classes.join(", ") + (c.inferred ? " (inferred)" : ""), <span className="small">{c.storage_group}</span>])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface CompoundResult {
  compounds: { query: string; found: boolean; formula: string | null; molecular_weight: number | null; xlogp: number | null; tpsa: number | null; h_bond_donors: number | null; h_bond_acceptors: number | null; lipinski_violations: number | null; url: string | null }[];
  insights: string[];
}

function CompoundCard() {
  const [names, setNames] = useState("caffeine, ibuprofen, citric acid, menthol");
  const { data, error, loading, run } = useTool<CompoundResult>("compound_lookup");
  return (
    <Card title="Compound lookup (PubChem)" subtitle="Formula, weight, logP, polar surface area, H-bond donors and acceptors, and drug-likeness screens from NIH PubChem.">
      <TextForm id="cp-names" label="Compound names (comma separated, up to 10)" value={names} onChange={setNames} busy={loading} rows={2} mono={false} action="Look up" onSubmit={() => void run({ names: splitList(names).slice(0, 10) })} />
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <Table
            label="Compounds"
            head={["Name", "Formula", "g/mol", "logP", "TPSA", "HBD/HBA", "Lipinski"]}
            rows={data.compounds.map((c) => [
              c.url ? (
                <a href={c.url} target="_blank" rel="noreferrer">
                  {c.query}
                </a>
              ) : (
                c.query
              ),
              c.found ? (c.formula ?? "—") : "not found",
              fmt(c.molecular_weight, 2),
              fmt(c.xlogp, 1),
              fmt(c.tpsa, 1),
              c.found ? `${c.h_bond_donors ?? "—"}/${c.h_bond_acceptors ?? "—"}` : "—",
              c.lipinski_violations == null ? "—" : <Pill tone={c.lipinski_violations <= 1 ? "good" : "warn"}>{c.lipinski_violations} violations</Pill>,
            ])}
          />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

// =========================================================== PHYSICS & ENGINEERING
interface UnitResult {
  results: { value: number; from_unit: string; to_unit: string; result: number | null; quantity: string | null; error: string | null }[];
  insights: string[];
}

function UnitCard() {
  const [text, setText] = useState("1 kWh -> MJ\n120 psi -> bar\n350 degF -> degC\n0.17 BTU/(h*ft^2*degF) -> W/(m^2*K)\n60 mph -> km/h\n5 kg -> m");
  const [localError, setLocalError] = useState<string | null>(null);
  const { data, error, loading, run } = useTool<UnitResult>("unit_converter");
  return (
    <Card title="Unit converter" subtitle="Dimensional analysis across SI, imperial and compound units (energy, pressure, U-values, viscosity, temperature); refuses mismatched dimensions.">
      <TextForm
        id="uc-text"
        label="One conversion per line: value unit -> unit"
        value={text}
        onChange={setText}
        busy={loading}
        action="Convert"
        onSubmit={() => {
          const conv = parseConversions(text);
          setLocalError(conv.length ? null : "Write lines like: 1 kWh -> MJ");
          if (conv.length) void run({ conversions: conv.slice(0, 30) });
        }}
      />
      <ErrorLine error={localError ?? error} />
      {data && (
        <div className="result">
          <Table label="Conversions" head={["From", "To", "Quantity"]} rows={data.results.map((r) => [`${r.value} ${r.from_unit}`, r.result == null ? <Pill tone="bad">{r.error}</Pill> : `${r.result.toPrecision(8).replace(/\.?0+$/, "")} ${r.to_unit}`, r.quantity ?? "—"])} />
        </div>
      )}
    </Card>
  );
}

interface UncResult {
  result: string;
  combined_standard_uncertainty: number;
  coverage_k: number;
  relative_expanded_pct: number | null;
  effective_dof: number | null;
  budget: { name: string; standard_uncertainty: number; sensitivity: number; variance_share_pct: number }[];
  monte_carlo_interval_95: number[];
  gum_vs_monte_carlo_agree: boolean | null;
  insights: string[];
}

const SAMPLE_UNC = `name,value,uncertainty,kind,distribution,degrees_of_freedom
m,25.32,0.02,expanded_k2,normal,
d,1.502,0.001,half_width,rectangular,
h,5.01,0.005,standard,normal,9`;

function UncertaintyCard() {
  const [csv, setCsv] = useState(SAMPLE_UNC);
  const [formula, setFormula] = useState("m / (pi * (d/2)**2 * h)");
  const [unit, setUnit] = useState("g/cm³");
  const { data, error, loading, run } = useTool<UncResult>("measurement_uncertainty");
  return (
    <Card title="Measurement uncertainty (GUM)" subtitle="Uncertainty budget for any formula: sensitivity coefficients, each input's share, expanded uncertainty with Welch-Satterthwaite, and a Monte Carlo check.">
      <TextForm
        id="mu-csv"
        label="Inputs (CSV): name, value, uncertainty, kind (standard / expanded_k2 / half_width), distribution (normal / rectangular / triangular), degrees_of_freedom"
        value={csv}
        onChange={setCsv}
        busy={loading}
        action="Build budget"
        onSubmit={() => void run({ formula, result_unit: unit, variables: csvToToolRecords(csv, { text: ["name", "kind", "distribution"] }) })}
      >
        <MiniField id="mu-f" label="Formula" value={formula} onChange={setFormula} />
        <MiniField id="mu-u" label="Result unit" value={unit} onChange={setUnit} />
      </TextForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <p className="mono">{data.result}</p>
          <div className="stats">
            <Stat label="Standard uncertainty" value={String(data.combined_standard_uncertainty)} />
            <Stat label="Relative (expanded)" value={pct(data.relative_expanded_pct, 3)} />
            <Stat label="Monte Carlo 95%" value={data.monte_carlo_interval_95.length ? data.monte_carlo_interval_95.join(" – ") : "—"} tone={data.gum_vs_monte_carlo_agree == null ? undefined : data.gum_vs_monte_carlo_agree ? "good" : "warn"} />
          </div>
          <Bars label="Share of variance" items={data.budget.map((b) => ({ key: b.name, label: b.name, value: b.variance_share_pct, display: `${fmt(b.variance_share_pct, 1)}%` }))} max={100} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface SolarResult {
  system_kw: number;
  panels: number;
  roof_area_needed_m2: number;
  performance_ratio_pct: number;
  first_year_kwh: number;
  capex: number;
  simple_payback_years: number | null;
  npv: number;
  irr_pct: number | null;
  lcoe: number;
  co2_avoided_tonnes: number;
  years: { year: number; cumulative_cash: number }[];
  insights: string[];
}

function SolarCard() {
  const { form, result } = useToolForm<SolarResult>("solar_pv_designer", [
    { name: "peak_sun_hours", label: "Peak sun hours", initial: 5.2, suffix: "kWh/m²/day" },
    { name: "annual_consumption_kwh", label: "Annual use", initial: 48000, suffix: "kWh", optional: true },
    { name: "system_kw", label: "Or system size", initial: "", suffix: "kWp", optional: true },
    { name: "cost_per_watt", label: "Installed cost", initial: 0.85, suffix: "/Wp" },
    { name: "electricity_price", label: "Grid price", initial: 0.16, suffix: "/kWh" },
    { name: "export_price", label: "Export price", initial: 0.05, suffix: "/kWh" },
    { name: "self_consumption_pct", label: "Used on site", initial: 75, suffix: "%" },
    { name: "incentive_pct", label: "Incentive", initial: 0, suffix: "%" },
  ]);
  return (
    <Card title="Solar PV designer" subtitle="Size a PV system, estimate yield with temperature and system losses, then payback, NPV, IRR, LCOE and CO₂ avoided over its life.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="System" value={`${fmt(result.system_kw, 2)} kWp · ${result.panels} panels`} />
            <Stat label="Year-1 output" value={`${compact.format(result.first_year_kwh)} kWh`} />
            <Stat label="Payback" value={result.simple_payback_years == null ? "none" : `${fmt(result.simple_payback_years, 1)} years`} tone={result.simple_payback_years != null && result.simple_payback_years <= 8 ? "good" : "warn"} />
            <Stat label="IRR / LCOE" value={`${pct(result.irr_pct, 1)} · ${fmt(result.lcoe, 3)}/kWh`} />
          </div>
          <Chart label="Cumulative cash position by year">
            <LineChart data={result.years} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="year" {...axisProps} />
              <YAxis tickFormatter={(v) => compact.format(v)} width={52} {...axisProps} axisLine={false} />
              <Tooltip {...tooltipProps} />
              <Line dataKey="cumulative_cash" name="Cumulative cash" stroke="var(--series-3)" strokeWidth={2} dot={false} />
            </LineChart>
          </Chart>
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

interface BatteryResult {
  options: { capacity_kwh: number; power_kw: number; annual_savings: number; peak_reduction_kw: number; cycles_per_year: number; life_years: number; capex: number; npv: number; payback_years: number | null }[];
  recommended_kwh: number | null;
  schedule: { hour: number; load_kw: number; solar_kw: number; charge_kw: number; discharge_kw: number; grid_kw: number }[];
  insights: string[];
}

function BatteryCard() {
  const { form, result } = useToolForm<BatteryResult>("battery_storage_sizer", [
    { name: "hourly_load_kw", label: "Hourly load, kW (24 values)", initial: "20, 18, 18, 18, 18, 22, 30, 45, 60, 65, 66, 68, 66, 66, 64, 62, 70, 85, 90, 80, 60, 40, 30, 24", kind: "numbers", wide: true },
    { name: "hourly_solar_kw", label: "Hourly solar, kW (24 values)", initial: "0, 0, 0, 0, 0, 0, 2, 8, 18, 28, 34, 38, 38, 34, 28, 18, 8, 2, 0, 0, 0, 0, 0, 0", kind: "numbers", wide: true, optional: true },
    { name: "peak_price", label: "Peak price", initial: 0.32, suffix: "/kWh" },
    { name: "offpeak_price", label: "Off-peak price", initial: 0.11, suffix: "/kWh" },
    { name: "peak_hours", label: "Peak hours", initial: "16, 17, 18, 19, 20", kind: "numbers" },
    { name: "demand_charge_per_kw_month", label: "Demand charge", initial: 12, suffix: "/kW·mo" },
    { name: "battery_cost_per_kwh", label: "Battery cost", initial: 320, suffix: "/kWh" },
  ]);
  return (
    <Card title="Battery storage sizer" subtitle="Simulates a day of solar self-consumption, time-of-use arbitrage and peak shaving for several battery sizes, then compares savings, life and NPV.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Recommended" value={result.recommended_kwh == null ? "none pays back" : `${fmt(result.recommended_kwh)} kWh`} tone={result.recommended_kwh == null ? "warn" : "good"} />
          </div>
          <Table label="Battery options" head={["kWh", "kW", "Savings / yr", "Peak cut", "Cycles / yr", "Life", "Cost", "NPV", "Payback"]} rows={result.options.map((o) => [fmt(o.capacity_kwh), fmt(o.power_kw, 1), money.format(o.annual_savings), `${fmt(o.peak_reduction_kw, 1)} kW`, fmt(o.cycles_per_year), `${fmt(o.life_years, 1)} y`, money.format(o.capex), <Pill tone={o.npv >= 0 ? "good" : "bad"}>{money.format(o.npv)}</Pill>, o.payback_years == null ? "—" : `${fmt(o.payback_years, 1)} y`])} />
          <Chart label="Grid import with and without the battery">
            <LineChart data={result.schedule.map((h) => ({ ...h, before: Math.max(0, h.load_kw - h.solar_kw) }))} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="hour" {...axisProps} />
              <YAxis width={40} {...axisProps} axisLine={false} />
              <Tooltip {...tooltipProps} formatter={(v: unknown) => `${fmt(Number(v), 1)} kW`} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line dataKey="before" name="Grid before" stroke="var(--text-muted)" strokeDasharray="4 4" dot={false} />
              <Line dataKey="grid_kw" name="Grid with battery" stroke="var(--series-1)" strokeWidth={2} dot={false} />
            </LineChart>
          </Chart>
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

interface BuildingResult {
  heat_loss_coefficient_w_per_k: number;
  breakdown: { name: string; heat_loss_w_per_k: number; share_pct: number }[];
  design_heat_load_kw: number;
  annual_heat_demand_kwh: number;
  annual_heating_cost: number;
  annual_co2_kg: number;
  upgrades: { name: string; annual_saving: number; co2_saved_kg: number; cost: number; payback_years: number | null }[];
  heat_pump_switch: Record<string, number> | null;
  insights: string[];
}

const SAMPLE_ELEMENTS = `name,area_m2,u_value
walls,420,1.5
roof,600,1.8
windows,90,4.8
floor,600,0.7`;
const SAMPLE_UPGRADES = `name,element,new_value,cost
Roof insulation,roof,0.18,24000
Double glazing,windows,1.4,40000
Draught proofing,air_tightness,0.5,6000
Cavity wall fill,walls,0.4,15000`;

function BuildingCard() {
  const [els, setEls] = useState(SAMPLE_ELEMENTS);
  const [ups, setUps] = useState(SAMPLE_UPGRADES);
  const [hdd, setHdd] = useState("2600");
  const [vol, setVol] = useState("3600");
  const [ach, setAch] = useState("1.0");
  const [system, setSystem] = useState("gas_boiler");
  const [fuel, setFuel] = useState("0.07");
  const { data, error, loading, run } = useTool<BuildingResult>("building_energy_audit");
  return (
    <Card title="Building energy audit" subtitle="Fabric and ventilation heat loss, design load, annual heating cost and CO₂, payback-ranked upgrades and a heat-pump comparison.">
      <TwoTableForm
        idA="be-els"
        labelA="Envelope (CSV): name, area_m2, u_value (W/m²K)"
        valueA={els}
        onChangeA={setEls}
        idB="be-ups"
        labelB="Upgrades (CSV): name, element (or air_tightness), new_value, cost"
        valueB={ups}
        onChangeB={setUps}
        busy={loading}
        action="Run audit"
        onSubmit={() =>
          void run({
            elements: csvToToolRecords(els, { text: ["name"] }),
            upgrades: csvToToolRecords(ups, { text: ["name", "element"] }),
            heating_degree_days: Number(hdd),
            volume_m3: Number(vol),
            air_changes_per_hour: Number(ach),
            heating_system: system,
            fuel_price_per_kwh: Number(fuel),
          })
        }
      >
        <MiniField id="be-hdd" label="Heating degree days" value={hdd} onChange={setHdd} />
        <MiniField id="be-vol" label="Volume m³" value={vol} onChange={setVol} />
        <MiniField id="be-ach" label="Air changes / h" value={ach} onChange={setAch} />
        <MiniField id="be-sys" label="Heating" value={system} onChange={setSystem} options={[["gas_boiler", "Gas boiler"], ["oil_boiler", "Oil boiler"], ["electric_resistance", "Electric"], ["heat_pump", "Heat pump"]]} />
        <MiniField id="be-fuel" label="Fuel price / kWh" value={fuel} onChange={setFuel} />
      </TwoTableForm>
      <ErrorLine error={error} />
      {data && (
        <div className="result">
          <div className="stats">
            <Stat label="Heat loss" value={`${fmt(data.heat_loss_coefficient_w_per_k)} W/K`} />
            <Stat label="Design load" value={`${fmt(data.design_heat_load_kw, 1)} kW`} />
            <Stat label="Heating cost / yr" value={money.format(data.annual_heating_cost)} />
            <Stat label="CO₂ / yr" value={`${compact.format(data.annual_co2_kg)} kg`} />
          </div>
          <Bars label="Where the heat goes" items={data.breakdown.map((b) => ({ key: b.name, label: b.name, value: b.share_pct, display: `${fmt(b.share_pct)}%` }))} max={100} />
          <Table label="Upgrades by payback" head={["Measure", "Saving / yr", "CO₂ saved", "Cost", "Payback"]} rows={data.upgrades.map((u) => [u.name, money.format(u.annual_saving), `${compact.format(u.co2_saved_kg)} kg`, money.format(u.cost), u.payback_years == null ? "—" : <Pill tone={u.payback_years <= 7 ? "good" : u.payback_years <= 15 ? "warn" : "bad"}>{fmt(u.payback_years, 1)} y</Pill>])} />
          <Insights items={data.insights} />
        </div>
      )}
    </Card>
  );
}

interface PipeResult {
  velocity_m_s: number;
  reynolds_number: number;
  regime: string;
  total_head_m: number;
  pressure_drop_kpa: number;
  electrical_kw: number;
  annual_energy_cost: number;
  size_options: { inner_diameter_mm: number; velocity_m_s: number; total_head_m: number; electrical_kw: number; annual_energy_cost: number }[];
  insights: string[];
}

function PipeCard() {
  const { form, result } = useToolForm<PipeResult>(
    "pipe_flow_calculator",
    [
      { name: "flow_rate_m3_h", label: "Flow", initial: 30, suffix: "m³/h" },
      { name: "inner_diameter_mm", label: "Inside diameter", initial: 50, suffix: "mm" },
      { name: "length_m", label: "Length", initial: 200, suffix: "m" },
      { name: "material", label: "Material", initial: "commercial_steel", options: ["commercial_steel", "stainless_steel", "pvc", "copper", "hdpe", "cast_iron", "galvanized", "concrete"] },
      { name: "fluid", label: "Fluid", initial: "water_20c", options: ["water_20c", "water_60c", "seawater", "glycol_30pct", "diesel", "hydraulic_oil", "air_20c"] },
      { name: "elbows", label: "90° elbows", initial: 8 },
      { name: "valves", label: "Gate valves", initial: 2 },
      { name: "elevation_gain_m", label: "Lift", initial: 10, suffix: "m" },
      { name: "operating_hours_per_year", label: "Hours / year", initial: 4000 },
      { name: "electricity_price", label: "Electricity", initial: 0.15, suffix: "/kWh" },
    ],
    ({ elbows, valves, ...rest }) => ({ ...rest, fittings: { elbow_90: elbows, gate_valve: valves } }),
  );
  return (
    <Card title="Pipe & pump calculator" subtitle="Velocity, Reynolds number, Colebrook friction, pipe and fitting losses, pump power and the yearly energy cost of each pipe size.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Velocity" value={`${fmt(result.velocity_m_s, 2)} m/s`} tone={result.velocity_m_s > 3 ? "warn" : "good"} />
            <Stat label="Head" value={`${fmt(result.total_head_m, 1)} m`} />
            <Stat label="Pump power" value={`${fmt(result.electrical_kw, 2)} kW`} />
            <Stat label="Energy / yr" value={money.format(result.annual_energy_cost)} />
          </div>
          <p className="small muted">
            Re {fmt(result.reynolds_number)} ({result.regime}), pressure drop {fmt(result.pressure_drop_kpa, 1)} kPa
          </p>
          <Table label="Pipe size options" head={["ID mm", "m/s", "Head m", "kW", "Energy / yr"]} rows={result.size_options.map((o) => [fmt(o.inner_diameter_mm, 1), fmt(o.velocity_m_s, 2), fmt(o.total_head_m, 1), fmt(o.electrical_kw, 2), money.format(o.annual_energy_cost)])} />
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

interface BeamResult {
  reactions: Record<string, number>;
  max_moment_knm: number;
  max_shear_kn: number;
  max_deflection_mm: number;
  bending_stress_mpa: number;
  stress_utilisation_pct: number;
  deflection_utilisation_pct: number;
  deflection_ratio: number | null;
  passes: boolean;
  diagram: { x_m: number; shear_kn: number; moment_knm: number; deflection_mm: number }[];
  insights: string[];
}

export function beamArgs(a: Record<string, unknown>): Record<string, unknown> {
  const { load_type, magnitude, position_m, shape, width_mm, height_mm, i_cm4, w_cm3, ...rest } = a;
  const load: Record<string, unknown> = { type: load_type, magnitude };
  if (load_type === "point") load.position_m = position_m ?? Number(rest.span_m) / 2;
  const section: Record<string, unknown> = shape === "custom" ? { shape, i_cm4, w_cm3 } : { shape, width_mm, height_mm };
  return { ...rest, loads: [load], section };
}

function BeamCard() {
  const { form, result } = useToolForm<BeamResult>(
    "beam_calculator",
    [
      { name: "support", label: "Support", initial: "simply_supported", options: ["simply_supported", "cantilever", "fixed_fixed"] },
      { name: "span_m", label: "Span", initial: 5, suffix: "m" },
      { name: "load_type", label: "Load", initial: "udl", options: ["udl", "point"] },
      { name: "magnitude", label: "Load size", initial: 6, suffix: "kN or kN/m" },
      { name: "position_m", label: "Point load at", initial: "", suffix: "m", optional: true },
      { name: "material", label: "Material", initial: "timber_c24", options: ["timber_c24", "glulam_gl24h", "steel_s275", "steel_s355", "aluminium_6061_t6"] },
      { name: "shape", label: "Section", initial: "rectangle", options: ["rectangle", "custom"] },
      { name: "width_mm", label: "Width", initial: 75, suffix: "mm", optional: true },
      { name: "height_mm", label: "Depth", initial: 225, suffix: "mm", optional: true },
      { name: "i_cm4", label: "I (custom)", initial: "", suffix: "cm⁴", optional: true },
      { name: "w_cm3", label: "W (custom)", initial: "", suffix: "cm³", optional: true },
    ],
    beamArgs,
  );
  return (
    <Card title="Beam calculator" subtitle="Shear, moment and deflection for simply supported, cantilever or fixed beams in timber, steel or aluminium, with a pass/fail check and the section needed.">
      {form}
      {result && (
        <div className="result">
          <div className="stats">
            <Stat label="Verdict" value={result.passes ? "Passes" : "Fails"} tone={result.passes ? "good" : "bad"} />
            <Stat label="Max moment" value={`${fmt(result.max_moment_knm, 2)} kNm`} />
            <Stat label="Stress used" value={pct(result.stress_utilisation_pct)} tone={result.stress_utilisation_pct <= 100 ? "good" : "bad"} />
            <Stat label="Deflection" value={`${fmt(result.max_deflection_mm, 1)} mm (${pct(result.deflection_utilisation_pct)})`} tone={result.deflection_utilisation_pct <= 100 ? "good" : "bad"} />
          </div>
          <Chart label="Bending moment and deflection along the beam">
            <LineChart data={result.diagram} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="x_m" type="number" {...axisProps} />
              <YAxis yAxisId="m" width={44} {...axisProps} axisLine={false} />
              <YAxis yAxisId="d" orientation="right" reversed width={44} {...axisProps} axisLine={false} />
              <Tooltip {...tooltipProps} formatter={(v: unknown) => fmt(Number(v), 2)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line yAxisId="m" dataKey="moment_knm" name="Moment (kNm)" stroke="var(--series-1)" strokeWidth={2} dot={false} />
              <Line yAxisId="d" dataKey="deflection_mm" name="Deflection (mm)" stroke="var(--series-2)" strokeWidth={2} dot={false} />
            </LineChart>
          </Chart>
          <Insights items={result.insights} />
        </div>
      )}
    </Card>
  );
}

export function ScienceView() {
  return (
    <section className="finance science" aria-label="Science lab">
      <header className="page-head">
        <h1>Science lab</h1>
        <p className="muted">
          Life-science, chemistry and physics tools for labs, biotech, food, agritech, chemical, energy and engineering businesses. Every card runs on sample
          data; paste your own, or ask Jarvis in chat. Results are planning estimates: a qualified professional signs off medical, safety and structural
          decisions.
        </p>
      </header>
      <Section title="Life sciences" intro="Clinical development, diagnostics, survival statistics, food labelling and farm planning.">
        <TrialCard />
        <PipelineCard />
        <DiagnosticCard />
        <SurvivalCard />
        <NutritionCard />
        <CropCard />
      </Section>
      <Section title="Chemistry" intro="Formulas, reactions, solutions, stability, sustainability, safe storage and compound data.">
        <MolecularCard />
        <StoichCard />
        <SolutionCard />
        <ShelfCard />
        <GreenCard />
        <StorageCard />
        <CompoundCard />
      </Section>
      <Section title="Physics & engineering" intro="Units, measurement uncertainty, solar, batteries, building energy, pumping and structures.">
        <UnitCard />
        <UncertaintyCard />
        <SolarCard />
        <BatteryCard />
        <BuildingCard />
        <PipeCard />
        <BeamCard />
      </Section>
    </section>
  );
}
