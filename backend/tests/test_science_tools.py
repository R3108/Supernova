"""Life-sciences, chemistry and physics tools: checked against textbook and hand-computed values."""

from __future__ import annotations

import math
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from app.config import Settings
from app.services import build_registry
from app.tools.base import ToolContext, ToolError
from app.tools.builtin import chemistry as C
from app.tools.builtin import life_sciences as L
from app.tools.builtin import physics as P

REG = build_registry(Settings(_env_file=None, env="test"))


@pytest.fixture
async def ctx() -> ToolContext:
    return ToolContext(http=httpx.AsyncClient(), user_agent="jarvis-test", caller="agent")


async def run(ctx: ToolContext, name: str, args: dict[str, Any]) -> dict[str, Any]:
    res = await REG.execute(name, args, ctx)
    assert res.ok, res.error
    assert res.data is not None
    return res.data


# ================================================================== clinical trial planner
async def test_trial_two_means_matches_textbook(ctx: ToolContext) -> None:
    # delta / sd = 0.5, alpha 0.05 two-sided, 80% power: 63 per arm (2 * 7.849 / 0.25 = 62.8)
    d = await run(ctx, "clinical_trial_planner",
                  {"endpoint": "mean", "mean_difference": 5, "standard_deviation": 10,
                   "dropout_pct": 10})
    assert (d["control_arm"], d["treatment_arm"]) == (63, 63)
    assert d["enrolled_total"] == 140  # 126 / 0.9
    assert d["budget"] == pytest.approx(sum(d["budget_breakdown"].values()), abs=1)
    labels = [s["label"] for s in d["scenarios"]]
    assert labels == ["Base case", "90% power", "Effect 20% smaller", "Effect 20% larger"]
    assert d["scenarios"][2]["evaluable"] > d["evaluable_total"] > d["scenarios"][3]["evaluable"]


async def test_trial_proportions_and_survival(ctx: ToolContext) -> None:
    d = await run(ctx, "clinical_trial_planner",
                  {"endpoint": "proportion", "control_rate_pct": 40, "treatment_rate_pct": 55})
    assert d["control_arm"] == 173  # Fleiss without continuity correction: 172.8
    s = await run(ctx, "clinical_trial_planner",
                  {"endpoint": "survival", "hazard_ratio": 0.7, "event_probability_pct": 60})
    assert s["events_required"] == 247  # Schoenfeld: 7.849 / (0.25 * ln(0.7)^2)
    assert s["evaluable_total"] >= math.ceil(247 / 0.6)


async def test_trial_unequal_allocation(ctx: ToolContext) -> None:
    d = await run(ctx, "clinical_trial_planner",
                  {"endpoint": "mean", "mean_difference": 5, "standard_deviation": 10,
                   "allocation_ratio": 2})
    # n_c = (1 + 1/2) * 7.849 * 4 = 47.1; n_t = 2 * 47.1 = 94.2
    assert (d["control_arm"], d["treatment_arm"]) == (48, 95)


async def test_trial_requires_endpoint_inputs(ctx: ToolContext) -> None:
    res = await REG.execute("clinical_trial_planner", {"endpoint": "proportion",
                                                       "control_rate_pct": 30}, ctx)
    assert not res.ok and res.error and res.error.code == "invalid_arguments"
    with pytest.raises(ValidationError):
        L.TrialInput(endpoint="survival", hazard_ratio=1, event_probability_pct=50)


# ============================================================= drug pipeline valuation
async def test_pipeline_probabilities_and_risk_adjustment(ctx: ToolContext) -> None:
    d = await run(ctx, "drug_pipeline_valuation", {"assets": [
        {"name": "P1", "phase": "phase1", "peak_sales": 500},
        {"name": "ONC", "phase": "phase2", "peak_sales": 800, "therapeutic_area": "oncology"},
        {"name": "LIC", "phase": "phase3", "peak_sales": 1000, "royalty_pct": 10},
        {"name": "MKT", "phase": "approved", "peak_sales": 100}]})
    by = {a["name"]: a for a in d["assets"]}
    assert by["P1"]["probability_of_approval_pct"] == pytest.approx(52 * .289 * .578 * .906, abs=.1)
    assert by["ONC"]["probability_of_approval_pct"] == pytest.approx(24.6 * .477 * .92, abs=.1)
    assert by["MKT"]["rnpv"] == by["MKT"]["unrisked_npv"] and by["MKT"]["readout_uplift"] is None
    assert by["LIC"]["remaining_rd_cost"] == 0  # partner pays development
    assert by["P1"]["rnpv"] < by["P1"]["unrisked_npv"]
    assert by["ONC"]["value_if_next_phase_succeeds"] > by["ONC"]["rnpv"]
    assert d["portfolio_rnpv"] == pytest.approx(sum(a["rnpv"] for a in d["assets"]), abs=0.5)
    assert d["peak_funding_need"] >= 0


async def test_pipeline_scales_linearly_and_overrides(ctx: ToolContext) -> None:
    base = {"name": "A", "phase": "approved", "peak_sales": 100}
    one = await run(ctx, "drug_pipeline_valuation", {"assets": [base]})
    two = await run(ctx, "drug_pipeline_valuation", {"assets": [{**base, "peak_sales": 200}]})
    assert two["portfolio_rnpv"] == pytest.approx(2 * one["portfolio_rnpv"], rel=1e-3)
    sure = await run(ctx, "drug_pipeline_valuation", {"assets": [{
        "name": "B", "phase": "phase3", "peak_sales": 100,
        "success_probabilities_pct": {"phase3": 100, "filing": 100}}]})
    assert sure["assets"][0]["probability_of_approval_pct"] == 100
    res = await REG.execute("drug_pipeline_valuation", {"assets": [{
        "name": "C", "phase": "phase1", "peak_sales": 1,
        "success_probabilities_pct": {"phase9": 50}}]}, ctx)
    assert not res.ok


# ============================================================ diagnostic test evaluator
async def test_diagnostic_metrics(ctx: ToolContext) -> None:
    d = await run(ctx, "diagnostic_test_evaluator",
                  {"true_positives": 90, "false_positives": 30, "false_negatives": 10,
                   "true_negatives": 870, "target_prevalence_pct": 2})
    assert d["sensitivity"]["value_pct"] == 90
    assert (d["sensitivity"]["low_pct"], d["sensitivity"]["high_pct"]) == pytest.approx(
        (82.56, 94.48), abs=0.02)  # Wilson 95% interval for 90/100
    spec = 870 / 900
    assert d["ppv_pct"] == pytest.approx(.9 * .02 / (.9 * .02 + (1 - spec) * .98) * 100, abs=.01)
    assert d["positive_likelihood_ratio"] == pytest.approx(.9 / (1 - spec), abs=.01)
    assert d["prevalence_curve"][-1]["ppv_pct"] > d["prevalence_curve"][0]["ppv_pct"]
    assert any("false alarms" in i for i in d["insights"])


def test_diagnostic_needs_both_classes() -> None:
    with pytest.raises(ValidationError):
        L.DiagnosticInput(true_positives=0, false_positives=3, false_negatives=0,
                          true_negatives=5)


def test_stat_helpers() -> None:
    assert L.chi2_sf(3.841459, 1) == pytest.approx(0.05, abs=1e-5)
    assert L.chi2_sf(5.991465, 2) == pytest.approx(0.05, abs=1e-5)
    assert L.chi2_sf(0, 3) == 1.0


# ===================================================================== nutrition label
@pytest.mark.parametrize("nutrient,value,label", [
    ("energy_kcal", 3, "0"), ("energy_kcal", 47, "45"), ("energy_kcal", 236, "240"),
    ("fat_g", 0.4, "0g"), ("fat_g", 4.3, "4.5g"), ("fat_g", 7.6, "8g"),
    ("sodium_mg", 3, "0mg"), ("sodium_mg", 62, "60mg"), ("sodium_mg", 143, "140mg"),
    ("cholesterol_mg", 4, "less than 5mg"), ("cholesterol_mg", 23, "25mg"),
    ("protein_g", 0.7, "less than 1g"), ("protein_g", 6.4, "6g")])
def test_fda_rounding(nutrient: str, value: float, label: str) -> None:
    assert L._fda_round(nutrient, value) == label


async def test_nutrition_label(ctx: ToolContext) -> None:
    d = await run(ctx, "nutrition_label", {
        "recipe_name": "Bar", "servings": 4, "price_per_serving": 2,
        "ingredients": [
            {"name": "Rolled oats", "grams": 200, "cost_per_kg": 2,
             "per_100g": {"energy_kcal": 380, "fat_g": 6, "carbohydrate_g": 68,
                          "fiber_g": 10, "protein_g": 13, "sodium_mg": 5}},
            {"name": "Salted butter", "grams": 50, "cost_per_kg": 10,
             "per_100g": {"energy_kcal": 720, "fat_g": 80, "saturated_fat_g": 50,
                          "sodium_mg": 600, "cholesterol_mg": 215}},
            {"name": "Almonds", "grams": 50, "allergens": ["sulphites"],
             "per_100g": {"energy_kcal": 580, "fat_g": 50, "protein_g": 21}}]})
    lines = {ln["nutrient"]: ln for ln in d["us_label"]}
    kcal = (380 * 2 + 720 * .5 + 580 * .5) / 4
    assert lines["Calories"]["per_serving"] == pytest.approx(kcal)
    assert lines["Sodium"]["daily_value_pct"] == round((10 + 300) / 4 / 2300 * 100)
    assert d["serving_size_g"] == 75
    assert d["eu_per_100g"]["salt_g"] == pytest.approx((10 + 300) / 300 * 100 * 2.5 / 1000,
                                                       abs=.01)
    assert set(d["allergens"]) == {"milk", "tree nuts", "sulphites"}
    assert d["uk_traffic_lights"]["fat"] == "red"
    assert d["cost_per_serving"] == pytest.approx((0.4 + 0.5) / 4, abs=0.006)
    assert any("2 of 3" in i for i in d["insights"])


# ========================================================================= crop planner
async def test_crop_planner_maths(ctx: ToolContext) -> None:
    d = await run(ctx, "crop_planner", {"crop": "wheat", "area_ha": 10, "target_yield_t_ha": 5,
                                        "crop_price_per_t": 250, "soil_n_kg_ha": 40,
                                        "soil_p2o5_kg_ha": 15, "soil_k2o_kg_ha": 200,
                                        "et0_mm_day": 4, "effective_rain_mm": 300,
                                        "irrigation_efficiency_pct": 80})
    n_need = (28 * 5 - 40) / .65
    assert d["nutrient_need_kg_ha"] == {"N": pytest.approx(n_need, abs=.1), "P2O5": 40.0,
                                        "K2O": 0.0}
    plan = {f["product"]: f for f in d["fertiliser_plan"]}
    dap = 40 / .46
    assert plan["DAP 18-46-0"]["kg_per_ha"] == pytest.approx(dap, abs=.1)
    assert plan["Urea 46-0-0"]["kg_per_ha"] == pytest.approx((n_need - dap * .18) / .46, abs=.1)
    assert not any("potash" in p for p in plan)
    assert d["crop_water_need_mm"] == 0.85 * 4 * 120
    assert d["irrigation_m3"] == pytest.approx((408 - 300) / .8 * 10 * 10, abs=1)
    assert d["revenue"] == 12500
    assert d["break_even_yield_t_ha"] == pytest.approx(sum(d["costs"].values()) / 2500, abs=.01)


async def test_soybean_gets_no_urea(ctx: ToolContext) -> None:
    d = await run(ctx, "crop_planner", {"crop": "soybean", "area_ha": 1,
                                        "target_yield_t_ha": 3, "crop_price_per_t": 400})
    assert all("Urea" not in f["product"] for f in d["fertiliser_plan"])
    assert any("rhizobia" in i for i in d["insights"])


# ==================================================================== survival analysis
async def test_kaplan_meier_by_hand(ctx: ToolContext) -> None:
    recs = [{"time": 1, "event": True}, {"time": 2, "event": False},
            {"time": 3, "event": True}, {"time": 4, "event": True}]
    d = await run(ctx, "survival_analysis", {"records": recs, "time_points": [1, 3, 4]})
    g = d["groups"][0]
    # S(1) = 3/4; S(3) = 0.75 * (1 - 1/2); S(4) = 0
    assert [s["survival_pct"] for s in g["survival_at"]] == [75.0, 37.5, 0.0]
    assert g["median_time"] == 3
    assert d["log_rank_p_value"] is None  # one group


async def test_log_rank(ctx: ToolContext) -> None:
    same = [{"group": grp, "time": t, "event": True} for grp in "AB" for t in (1, 2, 3, 4)]
    d = await run(ctx, "survival_analysis", {"records": same})
    assert d["log_rank_chi2"] == pytest.approx(0, abs=1e-9)
    assert d["log_rank_p_value"] == pytest.approx(1)
    assert d["hazard_ratio"] == pytest.approx(1)
    apart = ([{"group": "A", "time": t, "event": True} for t in range(1, 11)]
             + [{"group": "B", "time": t, "event": True} for t in range(21, 31)])
    d2 = await run(ctx, "survival_analysis", {"records": apart})
    assert d2["log_rank_p_value"] < 0.001
    assert d2["hazard_ratio"] > 1  # A fails earlier


# ===================================================================== formula parsing
@pytest.mark.parametrize("formula,expected", [
    ("H2O", {"H": 2, "O": 1}), ("Ca(OH)2", {"Ca": 1, "O": 2, "H": 2}),
    ("Mg3(PO4)2", {"Mg": 3, "P": 2, "O": 8}), ("K4[Fe(CN)6]", {"K": 4, "Fe": 1, "C": 6, "N": 6}),
    ("CuSO4·5H2O", {"Cu": 1, "S": 1, "O": 9, "H": 10}),
    ("CaSO4.2H2O", {"Ca": 1, "S": 1, "O": 6, "H": 4}), ("SO4^2-", {"S": 1, "O": 4}),
    ("NaCl(aq)", {"Na": 1, "Cl": 1})])
def test_parse_formula(formula: str, expected: dict[str, float]) -> None:
    assert C.parse_formula(formula) == expected


@pytest.mark.parametrize("bad", ["Xx2", "Ca(OH", "Ca)2", "2", "h2o"])
def test_parse_formula_rejects(bad: str) -> None:
    with pytest.raises(ToolError):
        C.parse_formula(bad)


async def test_molecular_calculator(ctx: ToolContext) -> None:
    d = await run(ctx, "molecular_calculator", {"mode": "formula", "mass_g": 18.015,
                                                "formulas": ["C6H12O6", "C8H10N4O2", "H2O"]})
    glucose, caffeine, water = d["results"]
    assert glucose["molar_mass"] == pytest.approx(180.156, abs=1e-3)
    assert caffeine["monoisotopic_mass"] == pytest.approx(194.08038, abs=1e-4)
    assert caffeine["degree_of_unsaturation"] == 6  # purine rings + 2 C=O
    assert water["moles_from_mass"] == pytest.approx(1.0, abs=1e-4)
    emp = await run(ctx, "molecular_calculator", {"mode": "composition",
                                                  "composition_pct": {"C": 40, "H": 6.71,
                                                                      "O": 53.29},
                                                  "molar_mass_hint": 180.16})
    assert (emp["empirical_formula"], emp["molecular_formula"]) == ("CH2O", "C6H12O6")
    # oxygen by difference
    by_diff = await run(ctx, "molecular_calculator", {"mode": "composition",
                                                      "composition_pct": {"C": 40, "H": 6.71}})
    assert by_diff["empirical_formula"] == "CH2O"


# ============================================================== reaction stoichiometry
@pytest.mark.parametrize("eq,coefs", [
    ("C3H8 + O2 -> CO2 + H2O", [1, 5, 3, 4]),
    ("Fe2O3 + CO = Fe + CO2", [1, 3, 2, 3]),
    ("KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2", [2, 16, 2, 2, 8, 5]),
    ("2 H2 + O2 → 2 H2O", [2, 1, 2]),
    ("C6H12O6 + O2 -> CO2 + H2O", [1, 6, 6, 6])])
def test_balance(eq: str, coefs: list[int]) -> None:
    r, p = C._split_equation(eq)
    assert C.balance(r, p) == coefs


def test_written_coefficients_kept_when_balanced() -> None:
    # aspirin synthesis balances in more than one way; 1:1:1:1 as written is accepted
    eq = "C7H6O3 + C4H6O3 -> C9H8O4 + C2H4O2"
    r, p = C._parse_equation(eq)
    assert C.is_balanced(r, p)
    d = C.stoichiometry(C.StoichInput(equation=eq, reactant_masses_g={"C7H6O3": 138.12}))
    assert d.balanced_equation == eq
    assert d.theoretical_yield_g == pytest.approx(180.16, abs=0.02)
    doubled = C.stoichiometry(C.StoichInput(equation="4 H2 + 2 O2 -> 4 H2O"))
    assert doubled.balanced_equation == "2H2 + O2 -> 2H2O"
    wrong = C.stoichiometry(C.StoichInput(equation="H2 + O2 -> H2O"))
    assert wrong.balanced_equation == "2H2 + O2 -> 2H2O"


@pytest.mark.parametrize("eq", ["H2 + O2 -> NaCl", "H2 + O2 -> H2O + H2O2 + O3"])
def test_balance_refuses(eq: str) -> None:
    r, p = C._split_equation(eq)
    with pytest.raises(ToolError) as exc:
        C.balance(r, p)
    assert exc.value.code == "cannot_balance"


async def test_stoichiometry_yield_and_cost(ctx: ToolContext) -> None:
    d = await run(ctx, "reaction_stoichiometry", {
        "equation": "C3H8 + O2 -> CO2 + H2O", "reactant_masses_g": {"C3H8": 44.097, "O2": 500},
        "desired_product": "CO2", "actual_yield_g": 120, "price_per_kg": {"C3H8": 1.0}})
    assert d["limiting_reagent"] == "C3H8"
    assert d["theoretical_yield_g"] == pytest.approx(3 * 44.009, abs=1e-3)
    assert d["percent_yield"] == pytest.approx(120 / (3 * 44.009) * 100, abs=.01)
    assert d["atom_economy_pct"] == pytest.approx(3 * 44.009 / (44.097 + 5 * 31.998) * 100,
                                                  abs=.01)
    assert d["e_factor"] == pytest.approx((44.097 + 500 - 120) / 120, abs=1e-3)
    assert d["raw_material_cost_per_kg_product"] == pytest.approx(0.044097 / 0.12, abs=.01)
    res = await REG.execute("reaction_stoichiometry", {"equation": "H2 + O2 -> H2O",
                                                       "reactant_masses_g": {"N2": 5}}, ctx)
    assert not res.ok and res.error and res.error.code == "invalid_arguments"


# ======================================================================= solution prep
async def test_solution_prep_modes(ctx: ToolContext) -> None:
    m = await run(ctx, "solution_prep", {"mode": "molarity", "target_concentration": 0.5,
                                         "volume_ml": 250, "formula": "NaCl",
                                         "purity_pct": 99})
    assert m["steps"][0]["amount"] == pytest.approx(0.5 * 0.25 * 58.44 / 0.99, abs=1e-3)
    dil = await run(ctx, "solution_prep", {"mode": "dilution", "stock_concentration": 1,
                                           "target_concentration": 0.1, "volume_ml": 100})
    assert [s["amount"] for s in dil["steps"]] == [10, 90]
    ser = await run(ctx, "solution_prep", {"mode": "serial", "stock_concentration": 1000,
                                           "dilution_factor": 2, "steps": 3, "volume_ml": 1})
    assert [t["concentration"] for t in ser["serial"]] == [500, 250, 125]
    assert ser["steps"][1]["amount"] == 1  # equal volumes for a 2-fold series


async def test_buffer_recipe(ctx: ToolContext) -> None:
    d = await run(ctx, "solution_prep", {"mode": "buffer", "buffer": "phosphate", "ph": 7.2,
                                         "buffer_molarity": 0.1, "volume_ml": 1000})
    assert d["base_to_acid_ratio"] == pytest.approx(1)
    assert d["steps"][0]["amount"] == pytest.approx(0.05 * 119.98, abs=1e-3)
    assert d["buffer_capacity_mm_per_ph"] == pytest.approx(2.303 * 0.1 / 4 * 1000, abs=.1)
    tris = await run(ctx, "solution_prep", {"mode": "buffer", "buffer": "tris", "ph": 7.5,
                                            "buffer_molarity": 0.05, "volume_ml": 500,
                                            "temperature_c": 37})
    assert tris["pka_used"] == pytest.approx(8.07 - 0.028 * 12)
    far = await run(ctx, "solution_prep", {"mode": "buffer", "buffer": "acetate", "ph": 7,
                                           "buffer_molarity": 0.1, "volume_ml": 100})
    assert any("more than 1 unit" in i for i in far["insights"])
    assert far["steps"][0]["unit"] == "mL"  # glacial acetic acid is measured by volume


def test_solution_validation() -> None:
    with pytest.raises(ValidationError):
        C.SolutionInput(mode="molarity", target_concentration=1, volume_ml=10)  # no MW
    with pytest.raises(ValidationError):
        C.SolutionInput(mode="dilution", stock_concentration=1, target_concentration=2,
                        volume_ml=10)


# ================================================================ shelf-life predictor
async def test_shelf_life_recovers_arrhenius(ctx: ToolContext) -> None:
    ea, a_fac = 80_000.0, 1e12
    obs = []
    for tc in (40, 50, 60):
        k = a_fac * math.exp(-ea / (C.R_GAS * (tc + 273.15)))
        for t in (0, 1, 2, 3, 6):
            obs.append({"temperature_c": tc, "time": t, "value": 100 * math.exp(-k * t)})
    d = await run(ctx, "shelf_life_predictor", {"observations": obs, "spec_limit": 90,
                                                "order": "first"})
    k25 = a_fac * math.exp(-ea / (C.R_GAS * 298.15))
    assert d["activation_energy_kj_mol"] == pytest.approx(80, abs=0.1)
    assert d["shelf_life"] == pytest.approx(math.log(100 / 90) / k25, rel=1e-3)
    assert d["shelf_life_by_zone"]["refrigerated 5 C"] > d["shelf_life"] \
        > d["shelf_life_by_zone"]["zone IV 30 C"]
    auto = await run(ctx, "shelf_life_predictor", {"observations": obs, "spec_limit": 90})
    assert auto["order"] == "first"


async def test_shelf_life_single_temperature_uses_q10(ctx: ToolContext) -> None:
    obs = [{"temperature_c": 40, "time": t, "value": 100 - 2 * t} for t in (0, 1, 2, 3)]
    d = await run(ctx, "shelf_life_predictor", {"observations": obs, "spec_limit": 90,
                                                "order": "zero", "q10": 2})
    # k(40) = 2/month; k(25) = 2 * 2^-1.5; life = 10 / k
    assert d["shelf_life"] == pytest.approx(10 / (2 * 2 ** -1.5), abs=0.01)
    assert d["activation_energy_kj_mol"] is None


# =========================================================== green chemistry scorecard
async def test_green_metrics(ctx: ToolContext) -> None:
    d = await run(ctx, "green_chemistry_scorecard", {
        "process_name": "Step 1", "product_mass_kg": 1, "industry": "pharma",
        "materials": [{"name": "SM", "mass_kg": 2, "role": "reactant"},
                      {"name": "DCM", "mass_kg": 8, "role": "solvent"},
                      {"name": "Water", "mass_kg": 9, "role": "water"},
                      {"name": "Ethanol", "mass_kg": 10, "role": "workup",
                       "recycled_pct": 50}]})
    assert d["pmi"] == pytest.approx(2 + 8 + 9 + 5)
    assert d["e_factor"] == pytest.approx(23)
    assert d["e_factor_excluding_water"] == pytest.approx(14)
    dcm = next(s for s in d["solvents"] if s["name"] == "DCM")
    assert dcm["classification"] == "hazardous" and "2-MeTHF" in dcm["substitute"]
    assert any("Replace DCM" in i for i in d["insights"])
    assert 0 <= d["score"] <= 100 and d["grade"] in "ABCDE"


def test_solvent_aliases() -> None:
    assert C.solvent_class("Methylene chloride")[0] == "hazardous"
    assert C.solvent_class("IPA")[0] == "recommended"
    assert C.solvent_class("unobtainium")[0] is None


# ============================================================ chemical storage planner
async def test_storage_conflicts(ctx: ToolContext) -> None:
    d = await run(ctx, "chemical_storage_planner", {"chemicals": [
        {"name": "Hydrochloric acid", "location": "C1"},
        {"name": "Sodium hydroxide", "location": "C1"},
        {"name": "Acetone", "location": "C2", "quantity": 150},
        {"name": "Hydrogen peroxide", "location": "C3"},
        {"name": "Widget X", "location": "C3", "hazard_classes": ["flammable"]},
        {"name": "Unknownium", "location": "C4"}]})
    pairs = {(c["location"], c["chemical_a"], c["chemical_b"]) for c in d["conflicts"]}
    assert ("C1", "Hydrochloric acid", "Sodium hydroxide") in pairs
    assert ("C3", "Hydrogen peroxide", "Widget X") in pairs
    assert not any(c["location"] == "C2" for c in d["conflicts"])
    assert d["unknown"] == ["Unknownium"]
    assert d["flammable_quantity_by_location"]["C2"] == 150
    assert any("exceeds" in i for i in d["insights"])


# ===================================================================== compound lookup
@respx.mock
async def test_compound_lookup(ctx: ToolContext) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "/name/caffeine/" in str(request.url):
            return httpx.Response(200, json={"PropertyTable": {"Properties": [{
                "CID": 2519, "MolecularFormula": "C8H10N4O2", "MolecularWeight": "194.19",
                "ExactMass": "194.0804", "IUPACName": "1,3,7-trimethylpurine-2,6-dione",
                "InChIKey": "RYYVLZVUVIJVGH-UHFFFAOYSA-N", "XLogP": -0.1, "TPSA": 58.4,
                "HBondDonorCount": 0, "HBondAcceptorCount": 3, "RotatableBondCount": 0}]}})
        return httpx.Response(404, json={"Fault": {"Code": "PUGREST.NotFound"}})

    respx.get(url__startswith="https://pubchem.ncbi.nlm.nih.gov/").mock(side_effect=handler)
    d = await run(ctx, "compound_lookup", {"names": ["caffeine", "notarealthing"]})
    caf, miss = d["compounds"]
    assert caf["found"] and caf["molecular_weight"] == 194.19 and caf["cid"] == 2519
    assert caf["lipinski_violations"] == 0 and caf["veber_pass"] is True
    assert caf["url"].endswith("/2519")
    assert not miss["found"]
    assert any("Not found: notarealthing" in i for i in d["insights"])


def test_compound_name_validation() -> None:
    with pytest.raises(ValidationError):
        C.CompoundInput(names=["../../etc/passwd"])
    assert C.CompoundInput(names=["2,4-D", "vitamin B12"]).names == ["2,4-D", "vitamin B12"]


# ====================================================================== unit converter
@pytest.mark.parametrize("value,src,dst,expected", [
    (1, "kWh", "MJ", 3.6), (100, "psi", "kPa", 689.4757293), (0, "degC", "degF", 32),
    (98.6, "degF", "degC", 37), (300, "K", "degC", 26.85), (1, "atm", "mmHg", 760.0),
    (60, "mph", "km/h", 96.56064), (1, "W/(m^2*K)", "BTU/(h*ft^2*degF)", 0.1761102),
    (1, "kΩ", "ohm", 1000), (5, "µm", "m", 5e-6), (1, "BTU/(lb*degF)", "J/(kg*K)", 4186.8),
    (1, "m2", "ft^2", 10.7639104), (1, "hp", "kW", 0.745699872), (1, "gal", "L", 3.785411784),
    (1000, "rpm", "rad/s", 104.7197551), (1, "N*m", "J", 1), (2, "kW h", "kWh", 2)])
def test_conversions(value: float, src: str, dst: str, expected: float) -> None:
    r = P.convert(P.Conversion(value=value, from_unit=src, to_unit=dst))
    assert r.error is None, r.error
    assert r.result == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize("src,dst,fragment", [("kg", "m", "Cannot convert mass"),
                                              ("-500", "K", "Unexpected"),
                                              ("furlongs", "m", "Unknown unit")])
def test_conversion_errors(src: str, dst: str, fragment: str) -> None:
    r = P.convert(P.Conversion(value=1, from_unit=src, to_unit=dst))
    assert r.result is None and r.error and fragment in r.error


def test_below_absolute_zero() -> None:
    r = P.convert(P.Conversion(value=-300, from_unit="degC", to_unit="K"))
    assert r.error and "absolute zero" in r.error


# ============================================================ measurement uncertainty
async def test_uncertainty_sum_and_product(ctx: ToolContext) -> None:
    d = await run(ctx, "measurement_uncertainty", {"formula": "a + b", "variables": [
        {"name": "a", "value": 10, "uncertainty": 3}, {"name": "b", "value": 20,
                                                       "uncertainty": 4}]})
    assert d["combined_standard_uncertainty"] == pytest.approx(5)
    assert d["coverage_k"] == 2 and d["expanded_uncertainty"] == pytest.approx(10)
    assert d["budget"][0]["name"] == "b" and d["budget"][0]["variance_share_pct"] == 64
    assert d["gum_vs_monte_carlo_agree"] is True
    prod = await run(ctx, "measurement_uncertainty", {"formula": "x * y", "variables": [
        {"name": "x", "value": 2, "uncertainty": 0.02},
        {"name": "y", "value": 5, "uncertainty": 1, "kind": "half_width",
         "distribution": "rectangular"}], "monte_carlo_trials": 0})
    u_y = 1 / math.sqrt(3)
    assert prod["combined_standard_uncertainty"] == pytest.approx(
        math.hypot(5 * 0.02, 2 * u_y), rel=1e-5)
    assert prod["monte_carlo_mean"] is None


async def test_uncertainty_dof_and_validation(ctx: ToolContext) -> None:
    d = await run(ctx, "measurement_uncertainty", {"formula": "r", "variables": [
        {"name": "r", "value": 1, "uncertainty": 0.1, "degrees_of_freedom": 4}],
        "monte_carlo_trials": 0})
    assert d["effective_dof"] == 4
    assert d["coverage_k"] == pytest.approx(2.776, abs=0.02)  # t(0.975, 4)
    bad = await REG.execute("measurement_uncertainty", {"formula": "a + z", "variables": [
        {"name": "a", "value": 1, "uncertainty": 0.1}]}, ctx)
    assert not bad.ok and "not a declared variable" in bad.error.message  # type: ignore[union-attr]
    evil = await REG.execute("measurement_uncertainty", {"formula": "__import__('os')",
                                                         "variables": [
        {"name": "a", "value": 1, "uncertainty": 0.1}]}, ctx)
    assert not evil.ok
    with pytest.raises(ValidationError):
        P.UncertaintyInput(formula="pi", variables=[P.UncVariable(name="pi", value=1,
                                                                  uncertainty=0)])


# ==================================================================== solar PV designer
async def test_solar_ideal_system(ctx: ToolContext) -> None:
    d = await run(ctx, "solar_pv_designer", {
        "peak_sun_hours": 4, "system_kw": 10, "panel_watts": 500, "avg_ambient_temp_c": 3,
        "inverter_efficiency_pct": 100, "system_losses_pct": 0, "degradation_pct_per_year": 0,
        "cost_per_watt": 1, "self_consumption_pct": 100, "electricity_price": 0.2,
        "price_escalation_pct": 0, "om_cost_per_kw_year": 0, "lifetime_years": 10})
    assert d["panels"] == 20 and d["performance_ratio_pct"] == 100
    assert d["first_year_kwh"] == 10 * 4 * 365
    assert d["first_year_savings"] == pytest.approx(14600 * 0.2)
    assert d["simple_payback_years"] == pytest.approx(10000 / 2920, abs=0.05)
    assert d["lifetime_kwh"] == 146000


async def test_solar_sizing_from_consumption(ctx: ToolContext) -> None:
    d = await run(ctx, "solar_pv_designer", {"peak_sun_hours": 5,
                                             "annual_consumption_kwh": 9000})
    assert 95 <= d["consumption_offset_pct"] <= 110
    assert d["irr_pct"] is not None and d["npv"] > 0
    with pytest.raises(ValidationError):
        P.SolarInput(peak_sun_hours=5)


# ================================================================ battery storage sizer
FLAT_LOAD = [3.0] * 24


async def test_battery_no_spread_no_value(ctx: ToolContext) -> None:
    d = await run(ctx, "battery_storage_sizer", {"hourly_load_kw": FLAT_LOAD,
                                                 "hourly_price": [0.2] * 24})
    assert d["recommended_kwh"] is None
    assert all(o["daily_savings"] == 0 for o in d["options"])


async def test_battery_tou_arbitrage(ctx: ToolContext) -> None:
    d = await run(ctx, "battery_storage_sizer", {
        "hourly_load_kw": FLAT_LOAD, "peak_price": 0.5, "offpeak_price": 0.1,
        "peak_hours": [17, 18, 19, 20], "battery_cost_per_kwh": 150,
        "candidate_sizes_kwh": [10, 20], "round_trip_efficiency_pct": 90})
    ten = d["options"][0]
    # 10 kWh x 90% DoD = 9 kWh delivered at 0.5, charged with 10 kWh at 0.1
    assert ten["daily_savings"] == pytest.approx(9 * 0.5 - 10 * 0.1, abs=0.01)
    assert d["recommended_kwh"] is not None


async def test_battery_demand_charge_never_raises_peak(ctx: ToolContext) -> None:
    load = [2.0] * 17 + [6.0] * 4 + [2.0] * 3
    d = await run(ctx, "battery_storage_sizer", {
        "hourly_load_kw": load, "demand_charge_per_kw_month": 15, "peak_price": 0.3,
        "offpeak_price": 0.1, "candidate_sizes_kwh": [8, 16]})
    for opt in d["options"]:
        assert opt["peak_reduction_kw"] > 0
    assert max(h["grid_kw"] for h in d["schedule"]) <= 6.0 + 1e-6


async def test_battery_solar_self_consumption(ctx: ToolContext) -> None:
    solar = [0.0] * 8 + [6.0] * 8 + [0.0] * 8
    d = await run(ctx, "battery_storage_sizer", {
        "hourly_load_kw": FLAT_LOAD, "hourly_solar_kw": solar, "hourly_price": [0.3] * 24,
        "export_price": 0.0, "candidate_sizes_kwh": [10]})
    o = d["options"][0]
    assert o["daily_savings"] == pytest.approx(9 * 0.3, abs=0.01)  # free solar shifted
    assert sum(h["charge_kw"] for h in d["schedule"][8:16]) == pytest.approx(10, abs=0.01)


# ================================================================ building energy audit
async def test_building_heat_loss(ctx: ToolContext) -> None:
    d = await run(ctx, "building_energy_audit", {
        "elements": [{"name": "walls", "area_m2": 100, "u_value": 1.0}],
        "volume_m3": 300, "air_changes_per_hour": 1, "heating_degree_days": 2000,
        "upgrades": [{"name": "Insulate", "element": "walls", "new_value": 0.5, "cost": 1000},
                     {"name": "Seal", "element": "air_tightness", "new_value": 0.5,
                      "cost": 99999}]})
    h = 100 + 0.33 * 300
    assert d["heat_loss_coefficient_w_per_k"] == pytest.approx(h)
    demand = h * 2000 * 24 / 1000
    assert d["annual_heat_demand_kwh"] == pytest.approx(demand, abs=1)
    assert d["annual_heating_cost"] == pytest.approx(demand / 0.9 * 0.08, abs=1)
    ins = d["upgrades"][0]
    assert ins["name"] == "Insulate"
    assert ins["annual_saving"] == pytest.approx(50 * 48 / 0.9 * 0.08, abs=1)
    assert d["heat_pump_switch"]["annual_electricity_kwh"] == pytest.approx(demand / 3, abs=1)
    res = await REG.execute("building_energy_audit", {
        "elements": [{"name": "walls", "area_m2": 1, "u_value": 1}], "heating_degree_days": 1,
        "upgrades": [{"name": "x", "element": "roof", "new_value": 1, "cost": 1}]}, ctx)
    assert not res.ok


# ================================================================= pipe flow calculator
def test_friction_factor() -> None:
    assert P.friction_factor(1000, 0) == pytest.approx(0.064)
    assert P.friction_factor(1e5, 0) == pytest.approx(0.0180, abs=2e-4)  # Moody, smooth pipe
    assert P.friction_factor(1e6, 0.001) == pytest.approx(0.0199, abs=3e-4)


async def test_pipe_flow(ctx: ToolContext) -> None:
    d = await run(ctx, "pipe_flow_calculator", {"flow_rate_m3_h": 36, "inner_diameter_mm": 100,
                                                "length_m": 100, "fittings": {"elbow_90": 4},
                                                "elevation_gain_m": 5})
    v = 0.01 / (math.pi * 0.01 / 4)
    assert d["velocity_m_s"] == pytest.approx(v, abs=1e-3)
    assert d["regime"] == "turbulent"
    vh = v * v / (2 * 9.80665)
    assert d["fittings_head_m"] == pytest.approx(4 * 0.75 * vh, abs=1e-3)
    assert d["total_head_m"] == pytest.approx(d["friction_head_m"] + d["fittings_head_m"] + 5,
                                              abs=1e-3)
    assert d["hydraulic_kw"] == pytest.approx(998.2 * 9.80665 * 0.01 * d["total_head_m"] / 1000,
                                              rel=1e-3)
    costs = [o["annual_energy_cost"] for o in d["size_options"]]
    assert costs == sorted(costs, reverse=True)  # bigger pipe, less pumping energy
    with pytest.raises(ValidationError):
        P.PipeInput(flow_rate_m3_h=1, inner_diameter_mm=10, length_m=1, fittings={"bogus": 1})


# ====================================================================== beam calculator
STEEL_SECTION = {"shape": "custom", "i_cm4": 8356, "w_cm3": 557}


@pytest.mark.parametrize("support,load,m_max,defl", [
    # w = 10 kN/m, L = 6 m, E = 210 GPa, I = 8356 cm4
    ("simply_supported", {"type": "udl", "magnitude": 10}, 45, 5 * 10e3 * 6 ** 4 / 384),
    ("fixed_fixed", {"type": "udl", "magnitude": 10}, 30, 10e3 * 6 ** 4 / 384),
    ("simply_supported", {"type": "point", "magnitude": 20, "position_m": 3}, 30,
     20e3 * 6 ** 3 / 48),
    ("cantilever", {"type": "point", "magnitude": 5, "position_m": 6}, 30, 5e3 * 6 ** 3 / 3),
    ("cantilever", {"type": "udl", "magnitude": 2}, 36, 2e3 * 6 ** 4 / 8)])
async def test_beam_closed_forms(ctx: ToolContext, support: str, load: dict[str, Any],
                                 m_max: float, defl: float) -> None:
    d = await run(ctx, "beam_calculator", {"support": support, "span_m": 6, "loads": [load],
                                           "section": STEEL_SECTION,
                                           "include_self_weight": False})
    ei = 210e9 * 8356e-8
    assert d["max_moment_knm"] == pytest.approx(m_max, rel=2e-3)
    assert d["max_deflection_mm"] == pytest.approx(defl / ei * 1000, rel=5e-3)
    assert d["bending_stress_mpa"] == pytest.approx(m_max * 1e3 / 557e-6 / 1e6, rel=2e-3)


async def test_beam_failure_and_self_weight(ctx: ToolContext) -> None:
    d = await run(ctx, "beam_calculator", {
        "support": "simply_supported", "span_m": 4, "material": "timber_c24",
        "loads": [{"type": "udl", "magnitude": 5}],
        "section": {"shape": "rectangle", "width_mm": 50, "height_mm": 150}})
    assert d["self_weight_kn_m"] == pytest.approx(420 * 0.05 * 0.15 * 9.80665 / 1000, abs=1e-4)
    assert d["passes"] is False
    assert d["required_w_cm3"] > d["section_properties"]["w_cm3"]
    assert any("Fails on" in i for i in d["insights"])
    with pytest.raises(ValidationError):
        P.BeamInput(support="cantilever", span_m=2,
                    loads=[P.BeamLoad(type="point", magnitude=1, position_m=3)],
                    section=P.BeamSection(shape="rectangle", width_mm=10, height_mm=10))


# =========================================================================== exposure
def test_science_tools_offered_to_agent() -> None:
    offered = {s["function"]["name"] for s in REG.openai_specs()}
    assert {"clinical_trial_planner", "molecular_calculator", "beam_calculator",
            "compound_lookup", "unit_converter"} <= offered
