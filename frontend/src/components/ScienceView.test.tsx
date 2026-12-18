import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ScienceView, beamArgs, parseConversions, parsePairs, recipeToIngredients } from "./ScienceView";

class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}

function mockTool(responses: Record<string, unknown>) {
  const calls: { tool: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("ResizeObserver", RO);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const tool = decodeURIComponent(url.split("/")[3]);
      calls.push({ tool, body: JSON.parse(String(init?.body ?? "{}")) });
      const data = responses[tool];
      return new Response(JSON.stringify(data ? { tool, ok: true, data } : { tool, ok: false, error: { code: "x", message: "nope" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const card = (name: string) => screen.getByRole("heading", { name }).closest("section") as HTMLElement;

const CARDS = [
  "Clinical trial planner",
  "Drug pipeline valuation (rNPV)",
  "Diagnostic test evaluator",
  "Survival analysis",
  "Nutrition label",
  "Crop planner",
  "Molecular calculator",
  "Reaction stoichiometry",
  "Solution & buffer prep",
  "Shelf-life predictor",
  "Green chemistry scorecard",
  "Chemical storage planner",
  "Compound lookup (PubChem)",
  "Unit converter",
  "Measurement uncertainty (GUM)",
  "Solar PV designer",
  "Battery storage sizer",
  "Building energy audit",
  "Pipe & pump calculator",
  "Beam calculator",
];

describe("science helpers", () => {
  it("parses key=value pairs and conversion lines", () => {
    expect(parsePairs("C3H8=44; O2 = 160, bad, X=")).toEqual({ C3H8: 44, O2: 160 });
    expect(parseConversions("1 kWh -> MJ\n98.6 degF to degC\nnonsense\n-40 degC → degF")).toEqual([
      { value: 1, from_unit: "kWh", to_unit: "MJ" },
      { value: 98.6, from_unit: "degF", to_unit: "degC" },
      { value: -40, from_unit: "degC", to_unit: "degF" },
    ]);
  });

  it("nests per-100 g nutrients and builds beam sections", () => {
    const ings = recipeToIngredients("name,grams,energy_kcal,fat_g,cost_per_kg\nOats,300,379,6.5,2");
    expect(ings).toEqual([{ name: "Oats", grams: 300, cost_per_kg: 2, per_100g: { energy_kcal: 379, fat_g: 6.5 } }]);
    expect(beamArgs({ support: "simply_supported", span_m: 4, load_type: "point", magnitude: 3, shape: "rectangle", width_mm: 50, height_mm: 150, material: "timber_c24" })).toEqual({
      support: "simply_supported",
      span_m: 4,
      material: "timber_c24",
      loads: [{ type: "point", magnitude: 3, position_m: 2 }],
      section: { shape: "rectangle", width_mm: 50, height_mm: 150 },
    });
  });
});

describe("Science lab tab", () => {
  it("renders three sections and all twenty cards", () => {
    mockTool({});
    render(<ScienceView />);
    for (const s of ["Life sciences", "Chemistry", "Physics & engineering"]) expect(screen.getByRole("heading", { name: s })).toBeInTheDocument();
    for (const name of CARDS) expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  });

  it("balances a reaction from the stoichiometry card", async () => {
    const calls = mockTool({
      reaction_stoichiometry: {
        balanced_equation: "C7H6O3 + C4H6O3 -> C9H8O4 + C2H4O2",
        species: [{ formula: "C9H8O4", role: "product", coefficient: 1, molar_mass: 180.16, charged_g: null, left_over_g: null, theoretical_g: 180.2 }],
        limiting_reagent: "C7H6O3",
        theoretical_yield_g: 180.2,
        percent_yield: 83.2,
        atom_economy_pct: 75,
        e_factor: 0.7,
        raw_material_cost_per_kg_product: 4.1,
        insights: ["C7H6O3 is limiting."],
      },
    });
    render(<ScienceView />);
    const c = card("Reaction stoichiometry");
    fireEvent.click(within(c).getByRole("button", { name: "Balance & calculate" }));
    expect(await within(c).findByText("C7H6O3 + C4H6O3 -> C9H8O4 + C2H4O2")).toBeInTheDocument();
    const body = calls[0].body as { reactant_masses_g: Record<string, number>; desired_product: string; actual_yield_g: number };
    expect(calls[0].tool).toBe("reaction_stoichiometry");
    expect(body.reactant_masses_g).toEqual({ C7H6O3: 138, C4H6O3: 120 });
    expect(body.desired_product).toBe("C9H8O4");
    expect(body.actual_yield_g).toBe(150);
  });

  it("sends survival records with boolean events", async () => {
    const calls = mockTool({
      survival_analysis: {
        groups: [{ group: "New onboarding", subjects: 10, events: 3, median_time: null, survival_at: [{ time: 6, survival_pct: 88, low_pct: 60, high_pct: 97 }], curve: [{ time: 0, survival_pct: 100 }] }],
        log_rank_p_value: 0.03,
        hazard_ratio: 0.4,
        hazard_ratio_groups: ["New onboarding", "Old onboarding"],
        insights: [],
      },
    });
    render(<ScienceView />);
    const c = card("Survival analysis");
    fireEvent.click(within(c).getByRole("button", { name: "Analyse" }));
    expect(await within(c).findByText("not reached")).toBeInTheDocument();
    const body = calls[0].body as { records: { group: string; time: number; event: boolean }[]; time_points: number[] };
    expect(body.records[0]).toEqual({ group: "New onboarding", time: 2, event: true });
    expect(body.records[1].event).toBe(false);
    expect(body.time_points).toEqual([6, 12]);
  });

  it("switches the solution card between modes and only sends that mode's fields", async () => {
    const calls = mockTool({ solution_prep: { steps: [{ label: "Stock solution", amount: 5, unit: "mL" }], serial: [], pka_used: null, base_to_acid_ratio: null, buffer_capacity_mm_per_ph: null, insights: [] } });
    render(<ScienceView />);
    const c = card("Solution & buffer prep");
    fireEvent.change(within(c).getByLabelText("Mode"), { target: { value: "dilution" } });
    fireEvent.click(within(c).getByRole("button", { name: "Calculate recipe" }));
    expect(await within(c).findByText("Stock solution")).toBeInTheDocument();
    expect(calls[0].body).toEqual({ mode: "dilution", stock_concentration: 10, target_concentration: 0.5, volume_ml: 100, unit: "M" });
  });

  it("refuses unit lines it cannot read without calling the server", () => {
    const calls = mockTool({});
    render(<ScienceView />);
    const c = card("Unit converter");
    fireEvent.change(within(c).getByLabelText(/One conversion per line/), { target: { value: "hello world" } });
    fireEvent.click(within(c).getByRole("button", { name: "Convert" }));
    expect(within(c).getByRole("alert")).toHaveTextContent("1 kWh -> MJ");
    expect(calls).toHaveLength(0);
  });

  it("maps pipe fittings into the tool's dictionary", async () => {
    const calls = mockTool({
      pipe_flow_calculator: { velocity_m_s: 4.2, reynolds_number: 211000, regime: "turbulent", total_head_m: 93, pressure_drop_kpa: 814, electrical_kw: 11.8, annual_energy_cost: 7083, size_options: [], insights: [] },
    });
    render(<ScienceView />);
    const c = card("Pipe & pump calculator");
    fireEvent.click(within(c).getByRole("button", { name: "Calculate" }));
    expect(await within(c).findByText("4.2 m/s")).toBeInTheDocument();
    const body = calls[0].body as Record<string, unknown>;
    expect(body.fittings).toEqual({ elbow_90: 8, gate_valve: 2 });
    expect(body).not.toHaveProperty("elbows");
  });
});
