"""Life-sciences business tools: clinical development, diagnostics, food and agritech.

Deterministic Python (NumPy only for the log-rank covariance). They plan, value and analyse:
none of them gives medical, dietary or agronomic advice, and every default is a published rule
of thumb the user can override.

| tool                      | technique                                                          |
|---------------------------|--------------------------------------------------------------------|
| clinical_trial_planner    | sample size (two proportions, two means, Schoenfeld events), power, |
|                           | dropout, enrolment timeline and budget                              |
| drug_pipeline_valuation   | risk-adjusted NPV (rNPV) with phase success rates, launch curve,    |
|                           | loss of exclusivity and value uplift at the next readout            |
| diagnostic_test_evaluator | sensitivity / specificity with Wilson intervals, PPV / NPV at any   |
|                           | prevalence, likelihood ratios, screening economics                  |
| nutrition_label           | recipe → per-serving nutrients, FDA rounding and %DV, EU per-100 g, |
|                           | UK traffic lights, allergens, food cost and margin                  |
| crop_planner              | nutrient budget → fertiliser products, FAO-56 crop water need,      |
|                           | revenue, margin and break-even yield per hectare                    |
| survival_analysis         | Kaplan-Meier curves, Greenwood intervals, medians, log-rank test    |
"""

from __future__ import annotations

import math
from collections import defaultdict
from statistics import NormalDist
from typing import Literal

import numpy as np
from pydantic import Field, model_validator

from app.tools.base import Tool, ToolContext, ToolError, ToolInput, ToolOutput

_N = NormalDist()


def _r(x: float, n: int = 2) -> float:
    return round(x, n)


def _z(p: float) -> float:
    return _N.inv_cdf(p)


# ------------------------------------------------------------------ shared statistics
def _gammainc_upper(s: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(s, x) (series / continued fraction)."""
    if x <= 0:
        return 1.0
    gln = math.lgamma(s)
    if x < s + 1:
        term = total = 1.0 / s
        a = s
        for _ in range(500):
            a += 1
            term *= x / a
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return max(0.0, 1.0 - total * math.exp(-x + s * math.log(x) - gln))
    b = x + 1 - s
    c = 1 / 1e-300
    d = 1 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - s)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return min(1.0, math.exp(-x + s * math.log(x) - gln) * h)


def chi2_sf(x: float, df: int) -> float:
    return _gammainc_upper(df / 2, x / 2)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


# ================================================================ clinical trial planner
class TrialInput(ToolInput):
    endpoint: Literal["proportion", "mean", "survival"] = Field(
        description="Primary endpoint: 'proportion' (response or event rate), 'mean' "
                    "(continuous outcome) or 'survival' (time to event, log-rank).")
    control_rate_pct: float | None = Field(default=None, gt=0, lt=100,
                                           description="proportion: expected rate in the "
                                                       "control arm, %.")
    treatment_rate_pct: float | None = Field(default=None, gt=0, lt=100,
                                             description="proportion: expected rate in the "
                                                         "treatment arm, %.")
    mean_difference: float | None = Field(default=None, description="mean: smallest "
                                          "difference worth detecting, in outcome units.")
    standard_deviation: float | None = Field(default=None, gt=0, description="mean: outcome "
                                             "standard deviation, same units.")
    hazard_ratio: float | None = Field(default=None, gt=0, lt=10, description="survival: "
                                       "target hazard ratio, e.g. 0.7.")
    event_probability_pct: float | None = Field(default=None, gt=0, le=100,
                                                description="survival: share of patients "
                                                            "expected to have the event "
                                                            "during the study, %.")
    alpha: float = Field(default=0.05, gt=0, lt=0.5, description="Significance level.")
    power_pct: float = Field(default=80, ge=50, lt=100, description="Target power, %.")
    two_sided: bool = Field(default=True, description="Two-sided test (usual for "
                                                      "regulators).")
    allocation_ratio: float = Field(default=1, ge=0.25, le=4,
                                    description="Treatment patients per control patient.")
    dropout_pct: float = Field(default=10, ge=0, lt=80, description="Expected dropout, %; "
                                                                    "enrolment is inflated "
                                                                    "for it.")
    sites: int = Field(default=10, ge=1, le=2000, description="Recruiting sites.")
    patients_per_site_month: float = Field(default=1.5, gt=0, le=200,
                                           description="Enrolment rate per active site per "
                                                       "month.")
    startup_months: float = Field(default=6, ge=0, le=60, description="Months from protocol "
                                  "to first patient (approvals, site activation).")
    followup_months: float = Field(default=6, ge=0, le=120, description="Follow-up after the "
                                   "last patient is enrolled.")
    cost_per_patient: float = Field(default=15000, ge=0, le=1e8,
                                    description="All-in cost per enrolled patient.")
    site_cost_per_month: float = Field(default=3000, ge=0, le=1e8,
                                       description="Monitoring and site fees per site per "
                                                   "month while active.")
    fixed_costs: float = Field(default=500000, ge=0, le=1e11,
                               description="Fixed costs: CRO set-up, data management, "
                                           "statistics, regulatory.")

    @model_validator(mode="after")
    def _need(self) -> TrialInput:
        need = {"proportion": ("control_rate_pct", "treatment_rate_pct"),
                "mean": ("mean_difference", "standard_deviation"),
                "survival": ("hazard_ratio", "event_probability_pct")}[self.endpoint]
        missing = [f for f in need if getattr(self, f) is None]
        if missing:
            raise ValueError(f"{self.endpoint} endpoint needs " + " and ".join(missing))
        if self.endpoint == "proportion" and self.control_rate_pct == self.treatment_rate_pct:
            raise ValueError("control and treatment rates must differ")
        if self.endpoint == "mean" and not self.mean_difference:
            raise ValueError("mean_difference must not be zero")
        if self.endpoint == "survival" and self.hazard_ratio == 1:
            raise ValueError("hazard_ratio must differ from 1")
        return self


class TrialScenario(ToolOutput):
    label: str
    evaluable: int
    enrolled: int
    months_total: float
    budget: float


class TrialOutput(ToolOutput):
    endpoint: str
    effect_size: float
    events_required: int | None
    control_arm: int
    treatment_arm: int
    evaluable_total: int
    enrolled_total: int
    enrolment_months: float
    total_months: float
    budget: float
    budget_breakdown: dict[str, float]
    cost_per_evaluable_patient: float
    scenarios: list[TrialScenario]
    insights: list[str]


def _trial_n(a: TrialInput, power: float, shrink: float = 1.0) -> tuple[float, float, float | None]:
    """Return (control n, effect size, events) for the given power and effect shrink."""
    za = _z(1 - a.alpha / (2 if a.two_sided else 1))
    zb = _z(power)
    k = a.allocation_ratio
    if a.endpoint == "proportion":
        p1 = (a.control_rate_pct or 0) / 100
        p2t = (a.treatment_rate_pct or 0) / 100
        p2 = p1 + (p2t - p1) * shrink
        pbar = (p1 + k * p2) / (1 + k)
        d = abs(p2 - p1)
        n = (za * math.sqrt(pbar * (1 - pbar) * (1 + 1 / k))
             + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2) / k)) ** 2 / d ** 2
        return n, d, None
    if a.endpoint == "mean":
        delta = abs(a.mean_difference or 0) * shrink
        sd = a.standard_deviation or 1
        n = (1 + 1 / k) * (za + zb) ** 2 * sd ** 2 / delta ** 2
        return n, delta / sd, None
    hr = math.exp(math.log(a.hazard_ratio or 1) * shrink)
    p = k / (1 + k)
    events = (za + zb) ** 2 / (p * (1 - p) * math.log(hr) ** 2)
    total = events / ((a.event_probability_pct or 100) / 100)
    return total / (1 + k), hr, events


def plan_trial(a: TrialInput) -> TrialOutput:
    def build(power: float, shrink: float = 1.0) -> tuple[int, int, int, float, float,
                                                          dict[str, float], float, float | None]:
        nc_raw, eff, ev = _trial_n(a, power, shrink)
        nc = math.ceil(nc_raw - 1e-9)
        nt = math.ceil(nc_raw * a.allocation_ratio - 1e-9)
        evaluable = nc + nt
        enrolled = math.ceil(evaluable / (1 - a.dropout_pct / 100) - 1e-9)
        enrol_m = enrolled / (a.sites * a.patients_per_site_month)
        months = a.startup_months + enrol_m + a.followup_months
        parts = {"patients": enrolled * a.cost_per_patient,
                 "sites": a.sites * a.site_cost_per_month * (enrol_m + a.followup_months),
                 "fixed": a.fixed_costs}
        return nc, nt, enrolled, enrol_m, months, parts, eff, ev

    power = a.power_pct / 100
    nc, nt, enrolled, enrol_m, months, parts, eff, ev = build(power)
    budget = sum(parts.values())
    scen: list[TrialScenario] = []
    for label, pw, sh in (("Base case", power, 1.0), ("90% power", 0.9, 1.0),
                          ("Effect 20% smaller", power, 0.8),
                          ("Effect 20% larger", power, 1.2)):
        if label == "90% power" and abs(power - 0.9) < 1e-9:
            continue
        if a.endpoint == "proportion" and sh != 1.0:
            p1 = (a.control_rate_pct or 0) / 100
            p2 = p1 + ((a.treatment_rate_pct or 0) / 100 - p1) * sh
            if not 0 < p2 < 1:
                continue
        c, t, e, _em, m, pr, _ef, _ev = build(pw, sh)
        scen.append(TrialScenario(label=label, evaluable=c + t, enrolled=e,
                                  months_total=_r(m, 1), budget=_r(sum(pr.values()), 0)))
    events = math.ceil(ev - 1e-9) if ev is not None else None
    ins = [f"{nc + nt} evaluable patients ({nc} control, {nt} treatment) give "
           f"{a.power_pct:g}% power at alpha {a.alpha:g} "
           f"({'two' if a.two_sided else 'one'}-sided); enrol {enrolled} to allow "
           f"{a.dropout_pct:g}% dropout."]
    if events is not None:
        ins.append(f"The log-rank test needs {events} events; the analysis is event-driven, "
                   "so slower event accrual delays the readout, not the sample size.")
    ins.append(f"Enrolment takes about {enrol_m:.1f} months at {a.sites} sites x "
               f"{a.patients_per_site_month:g}/month; readout in about {months:.1f} months.")
    smaller = next((s for s in scen if s.label == "Effect 20% smaller"), None)
    if smaller:
        ins.append(f"If the true effect is 20% smaller you would need {smaller.evaluable} "
                   f"evaluable patients ({smaller.evaluable / (nc + nt):.1f}x): consider an "
                   "interim sample-size re-estimation.")
    if enrol_m > 24:
        ins.append("Enrolment over two years: add sites or broaden eligibility; slow trials "
                   "lose value to competitors and patent life.")
    big = max(parts, key=lambda k: parts[k])
    ins.append(f"Largest cost line: {big} ({parts[big] / budget * 100:.0f}% of "
               f"{budget:,.0f}). Planning estimate: a biostatistician should confirm the "
               "design.")
    return TrialOutput(endpoint=a.endpoint, effect_size=_r(eff, 4), events_required=events,
                       control_arm=nc, treatment_arm=nt, evaluable_total=nc + nt,
                       enrolled_total=enrolled, enrolment_months=_r(enrol_m, 1),
                       total_months=_r(months, 1), budget=_r(budget, 0),
                       budget_breakdown={k: _r(v, 0) for k, v in parts.items()},
                       cost_per_evaluable_patient=_r(budget / (nc + nt), 0),
                       scenarios=scen, insights=ins)


class ClinicalTrialPlannerTool(Tool[TrialInput, TrialOutput]):
    name = "clinical_trial_planner"
    description = ("Plan a two-arm clinical or product trial: sample size and events for a "
                   "proportion, mean or time-to-event endpoint at a chosen power and alpha, "
                   "dropout inflation, enrolment timeline from sites and rates, total budget, "
                   "and what-if scenarios (90% power, smaller or larger effect).")
    input_model = TrialInput
    output_model = TrialOutput
    category = "life_sciences"

    async def run(self, args: TrialInput, ctx: ToolContext) -> TrialOutput:
        return plan_trial(args)


# ============================================================== drug pipeline valuation
Phase = Literal["preclinical", "phase1", "phase2", "phase3", "filing", "approved"]
_PHASES: list[str] = ["preclinical", "phase1", "phase2", "phase3", "filing"]
# Probability of moving to the next phase. Clinical phases: BIO / Informa / QLS "Clinical
# Development Success Rates 2011-2020"; preclinical -> phase 1 is a common planning value.
_POS: dict[str, dict[str, float]] = {
    "all": {"preclinical": 0.60, "phase1": 0.520, "phase2": 0.289, "phase3": 0.578,
            "filing": 0.906},
    "oncology": {"preclinical": 0.60, "phase1": 0.488, "phase2": 0.246, "phase3": 0.477,
                 "filing": 0.920},
}


class PhaseAssumption(ToolInput):
    years: float = Field(gt=0, le=15, description="Duration of the phase, years.")
    cost: float = Field(ge=0, le=1e6, description="Cost of the phase, in the same money "
                                                  "units as peak sales.")


def _default_phases() -> dict[str, PhaseAssumption]:
    return {"preclinical": PhaseAssumption(years=1.5, cost=5),
            "phase1": PhaseAssumption(years=1.5, cost=25),
            "phase2": PhaseAssumption(years=2.5, cost=60),
            "phase3": PhaseAssumption(years=3, cost=250),
            "filing": PhaseAssumption(years=1, cost=5)}


class PipelineAsset(ToolInput):
    name: str = Field(min_length=1, max_length=80, description="Programme or product name.")
    phase: Phase = Field(description="Current stage: preclinical, phase1, phase2, phase3, "
                                     "filing (under regulatory review) or approved.")
    peak_sales: float = Field(gt=0, le=1e6, description="Expected peak annual sales if "
                                                        "approved (e.g. in millions).")
    therapeutic_area: Literal["all", "oncology"] = Field(
        default="all", description="Benchmark success rates: 'all' indications or "
                                   "'oncology'.")
    success_probabilities_pct: dict[str, float] | None = Field(
        default=None, description="Optional overrides of phase success rates, %, keyed by "
                                  "preclinical, phase1, phase2, phase3, filing.")
    years_to_peak: float = Field(default=5, ge=1, le=15, description="Years from launch to "
                                                                     "peak sales.")
    exclusivity_years_after_launch: float = Field(default=10, ge=1, le=25,
                                                  description="Years of market exclusivity "
                                                              "after launch (patent, data "
                                                              "protection).")
    royalty_pct: float | None = Field(default=None, gt=0, le=60,
                                      description="If out-licensed: royalty on partner "
                                                  "sales, %. Then development costs are "
                                                  "treated as the partner's.")

    @model_validator(mode="after")
    def _probs(self) -> PipelineAsset:
        for k, v in (self.success_probabilities_pct or {}).items():
            if k not in _PHASES:
                raise ValueError(f"unknown phase '{k}' in success_probabilities_pct")
            if not 0 < v <= 100:
                raise ValueError("success probabilities must be in (0, 100]")
        return self


class PipelineInput(ToolInput):
    assets: list[PipelineAsset] = Field(min_length=1, max_length=40,
                                        description="Pipeline programmes to value.")
    discount_rate_pct: float = Field(default=10, ge=0, le=40,
                                     description="Annual discount rate (cost of capital), %.")
    tax_rate_pct: float = Field(default=21, ge=0, le=60, description="Tax rate on profits, %.")
    cogs_pct: float = Field(default=15, ge=0, le=90, description="Cost of goods, % of sales.")
    sga_pct: float = Field(default=25, ge=0, le=90, description="Selling, general and "
                                                                "admin, % of sales.")
    phase_assumptions: dict[str, PhaseAssumption] | None = Field(
        default=None, description="Optional overrides of phase years and cost, keyed by "
                                  "preclinical, phase1, phase2, phase3, filing. Defaults: "
                                  "1.5y/5, 1.5y/25, 2.5y/60, 3y/250, 1y/5.")
    horizon_years: int = Field(default=30, ge=10, le=50, description="Valuation horizon.")

    @model_validator(mode="after")
    def _ph(self) -> PipelineInput:
        for k in self.phase_assumptions or {}:
            if k not in _PHASES:
                raise ValueError(f"unknown phase '{k}' in phase_assumptions")
        if self.cogs_pct + self.sga_pct >= 100:
            raise ValueError("cogs_pct + sga_pct must be below 100")
        return self


class AssetValue(ToolOutput):
    name: str
    phase: str
    probability_of_approval_pct: float
    launch_year: float
    unrisked_npv: float
    rnpv: float
    remaining_rd_cost: float
    risked_rd_cost: float
    value_if_next_phase_succeeds: float | None
    readout_uplift: float | None
    share_of_portfolio_pct: float


class YearFlow(ToolOutput):
    year: int
    risked_cash_flow: float


class PipelineOutput(ToolOutput):
    assets: list[AssetValue]
    portfolio_rnpv: float
    portfolio_unrisked_npv: float
    risked_rd_spend: float
    value_by_phase: dict[str, float]
    cash_flows: list[YearFlow]
    peak_funding_need: float
    insights: list[str]


def _asset_flows(asset: PipelineAsset, start_phase: str, a: PipelineInput,
                 phases: dict[str, PhaseAssumption]) -> tuple[list[float], list[float], float,
                                                              float, float, float]:
    """Yearly (risked, unrisked) cash flows from start_phase; plus LoA, launch, R&D costs."""
    horizon = a.horizon_years
    risked = [0.0] * (horizon + 1)
    unrisked = [0.0] * (horizon + 1)
    pos = dict(_POS[asset.therapeutic_area])
    pos.update({k: v / 100 for k, v in (asset.success_probabilities_pct or {}).items()})
    order = _PHASES[_PHASES.index(start_phase):] if start_phase in _PHASES else []
    t = 0.0
    reach = 1.0
    rd = rd_risked = 0.0
    licensed = asset.royalty_pct is not None
    for ph in order:
        pa = phases[ph]
        if not licensed and pa.cost:
            steps = max(1, math.ceil(pa.years * 4))
            for i in range(steps):
                ti = t + (i + 0.5) * pa.years / steps
                yr = min(horizon, int(ti))
                c = pa.cost / steps
                risked[yr] -= c * reach
                unrisked[yr] -= c
            rd += pa.cost
            rd_risked += pa.cost * reach
        t += pa.years
        reach *= pos[ph]
    loa = reach
    launch = t
    margin = ((asset.royalty_pct or 0) / 100 if licensed
              else 1 - (a.cogs_pct + a.sga_pct) / 100) * (1 - a.tax_rate_pct / 100)
    loe = launch + asset.exclusivity_years_after_launch
    for yr in range(horizon + 1):
        on_market = min(1.0, max(0.0, yr + 1 - launch))
        if on_market <= 0:
            continue
        mid = max(float(yr), launch) + on_market / 2
        since = mid - launch
        if mid < loe:
            sales = asset.peak_sales * min(1.0, since / asset.years_to_peak)
        else:
            after = mid - loe
            level = asset.peak_sales * min(1.0, (loe - launch) / asset.years_to_peak)
            sales = level * 0.3 * 0.5 ** after if after < 6 else 0.0
        cf = sales * margin * on_market
        risked[yr] += cf * loa
        unrisked[yr] += cf
    return risked, unrisked, loa, launch, rd, rd_risked


def _npv(flows: list[float], rate: float) -> float:
    return float(sum(cf / (1 + rate) ** (yr + 0.5) for yr, cf in enumerate(flows)))


def value_pipeline(a: PipelineInput) -> PipelineOutput:
    phases = _default_phases()
    phases.update(a.phase_assumptions or {})
    rate = a.discount_rate_pct / 100
    rows: list[AssetValue] = []
    total = [0.0] * (a.horizon_years + 1)
    by_phase: dict[str, float] = defaultdict(float)
    rd_total = 0.0
    for asset in a.assets:
        start = asset.phase if asset.phase != "approved" else "approved"
        risked, unrisked, loa, launch, rd, rd_r = _asset_flows(asset, start, a, phases)
        rnpv = _npv(risked, rate)
        unpv = _npv(unrisked, rate)
        nxt_val = uplift = None
        if start in _PHASES:
            idx = _PHASES.index(start)
            nxt = _PHASES[idx + 1] if idx + 1 < len(_PHASES) else "approved"
            nr, _u, _l, _la, _rd, _rr = _asset_flows(asset, nxt, a, phases)
            shift = phases[start].years
            nxt_val = _npv(nr, rate) / (1 + rate) ** shift
            uplift = nxt_val - rnpv
        for i, cf in enumerate(risked):
            total[i] += cf
        by_phase[asset.phase] += rnpv
        rd_total += rd_r
        rows.append(AssetValue(name=asset.name, phase=asset.phase,
                               probability_of_approval_pct=_r(loa * 100, 1),
                               launch_year=_r(launch, 1), unrisked_npv=_r(unpv, 1),
                               rnpv=_r(rnpv, 1), remaining_rd_cost=_r(rd, 1),
                               risked_rd_cost=_r(rd_r, 1),
                               value_if_next_phase_succeeds=(_r(nxt_val, 1)
                                                             if nxt_val is not None else None),
                               readout_uplift=_r(uplift, 1) if uplift is not None else None,
                               share_of_portfolio_pct=0.0))
    port = sum(r.rnpv for r in rows)
    pos_sum = sum(max(0.0, r.rnpv) for r in rows) or 1.0
    for r in rows:
        r.share_of_portfolio_pct = _r(max(0.0, r.rnpv) / pos_sum * 100, 1)
    rows.sort(key=lambda r: -r.rnpv)
    cum = 0.0
    trough = 0.0
    for cf in total:
        cum += cf
        trough = min(trough, cum)
    last = max((i for i, cf in enumerate(total) if abs(cf) > 1e-9), default=0)
    flows = [YearFlow(year=i, risked_cash_flow=_r(cf, 1)) for i, cf in enumerate(total)
             if i <= last]
    ins = [f"Portfolio rNPV {port:,.1f} vs {sum(r.unrisked_npv for r in rows):,.1f} if "
           "everything succeeded: the gap is the price of development risk."]
    top = rows[0]
    ins.append(f"{top.name} carries {top.share_of_portfolio_pct:.0f}% of the value "
               f"(approval chance {top.probability_of_approval_pct:.0f}%).")
    if top.share_of_portfolio_pct >= 60 and len(rows) > 1:
        ins.append("Value is concentrated in one programme: a single failure would erase "
                   "most of it. Consider partnering it or adding shots on goal.")
    best_up = max((r for r in rows if r.readout_uplift is not None),
                  key=lambda r: r.readout_uplift or 0, default=None)
    if best_up and best_up.readout_uplift:
        ins.append(f"Biggest value inflection: a positive {best_up.phase} readout for "
                   f"{best_up.name} would add about {best_up.readout_uplift:,.1f}; time "
                   "financing after it, not before.")
    neg = [r.name for r in rows if r.rnpv < 0]
    if neg:
        ins.append("Negative rNPV (costs outweigh risked returns): " + ", ".join(neg)
                   + ". Out-license, redesign or stop.")
    ins.append(f"Cumulative risked cash bottoms at {trough:,.1f}: that is roughly the "
               "funding the plan needs. Success rates are industry averages "
               "(BIO/Informa 2011-2020); use programme-specific evidence where you have it.")
    return PipelineOutput(assets=rows, portfolio_rnpv=_r(port, 1),
                          portfolio_unrisked_npv=_r(sum(r.unrisked_npv for r in rows), 1),
                          risked_rd_spend=_r(rd_total, 1),
                          value_by_phase={k: _r(v, 1) for k, v in by_phase.items()},
                          cash_flows=flows, peak_funding_need=_r(-trough, 1), insights=ins)


class DrugPipelineValuationTool(Tool[PipelineInput, PipelineOutput]):
    name = "drug_pipeline_valuation"
    description = ("Value a drug, biotech or medtech pipeline with risk-adjusted NPV (rNPV): "
                   "phase success rates (industry benchmarks or your own), phase costs and "
                   "durations, launch ramp, loss of exclusivity, royalties for out-licensed "
                   "assets, the value uplift of each next readout, portfolio cash flows and "
                   "peak funding need.")
    input_model = PipelineInput
    output_model = PipelineOutput
    category = "life_sciences"

    async def run(self, args: PipelineInput, ctx: ToolContext) -> PipelineOutput:
        return value_pipeline(args)


# ============================================================ diagnostic test evaluator
class DiagnosticInput(ToolInput):
    true_positives: int = Field(ge=0, le=10_000_000, description="Diseased (or defective) "
                                "cases the test flagged.")
    false_positives: int = Field(ge=0, le=10_000_000, description="Healthy cases the test "
                                 "flagged.")
    false_negatives: int = Field(ge=0, le=10_000_000, description="Diseased cases the test "
                                 "missed.")
    true_negatives: int = Field(ge=0, le=10_000_000, description="Healthy cases the test "
                                "cleared.")
    target_prevalence_pct: float | None = Field(default=None, gt=0, lt=100,
                                                description="Prevalence in the population "
                                                            "where the test will be used, %. "
                                                            "Defaults to the study's.")
    population: int = Field(default=10000, ge=100, le=1_000_000_000,
                            description="People (or units) screened, for the economics.")
    cost_per_test: float = Field(default=0, ge=0, le=1e7, description="Cost of one test.")
    cost_per_false_positive: float = Field(default=0, ge=0, le=1e9,
                                           description="Follow-up cost of a false alarm.")
    cost_per_false_negative: float = Field(default=0, ge=0, le=1e9,
                                           description="Cost of a missed case.")

    @model_validator(mode="after")
    def _counts(self) -> DiagnosticInput:
        if self.true_positives + self.false_negatives == 0:
            raise ValueError("need at least one diseased case (true_positives + "
                             "false_negatives > 0)")
        if self.true_negatives + self.false_positives == 0:
            raise ValueError("need at least one healthy case (true_negatives + "
                             "false_positives > 0)")
        return self


class Interval(ToolOutput):
    value_pct: float
    low_pct: float
    high_pct: float


class PrevalencePoint(ToolOutput):
    prevalence_pct: float
    ppv_pct: float
    npv_pct: float


class DiagnosticOutput(ToolOutput):
    sensitivity: Interval
    specificity: Interval
    accuracy_pct: float
    study_prevalence_pct: float
    prevalence_used_pct: float
    ppv_pct: float
    npv_pct: float
    positive_likelihood_ratio: float | None
    negative_likelihood_ratio: float | None
    diagnostic_odds_ratio: float | None
    youden_index: float
    f1_score: float
    per_population: dict[str, float]
    total_cost: float
    cost_per_case_found: float | None
    prevalence_curve: list[PrevalencePoint]
    insights: list[str]


def _ppv_npv(sens: float, spec: float, prev: float) -> tuple[float, float]:
    tp = sens * prev
    fp = (1 - spec) * (1 - prev)
    tn = spec * (1 - prev)
    fn = (1 - sens) * prev
    return (tp / (tp + fp) if tp + fp else 0.0, tn / (tn + fn) if tn + fn else 0.0)


def evaluate_diagnostic(a: DiagnosticInput) -> DiagnosticOutput:
    tp, fp, fn, tn = a.true_positives, a.false_positives, a.false_negatives, a.true_negatives
    pos, neg = tp + fn, tn + fp
    sens, spec = tp / pos, tn / neg
    s_lo, s_hi = wilson(tp, pos)
    c_lo, c_hi = wilson(tn, neg)
    n = pos + neg
    study_prev = pos / n
    prev = a.target_prevalence_pct / 100 if a.target_prevalence_pct else study_prev
    ppv, npv = _ppv_npv(sens, spec, prev)
    lr_pos = sens / (1 - spec) if spec < 1 else None
    lr_neg = (1 - sens) / spec if spec > 0 else None
    dor = (lr_pos / lr_neg) if lr_pos is not None and lr_neg not in (None, 0) else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
    m = a.population
    exp_tp, exp_fn = sens * prev * m, (1 - sens) * prev * m
    exp_fp, exp_tn = (1 - spec) * (1 - prev) * m, spec * (1 - prev) * m
    cost = (m * a.cost_per_test + exp_fp * a.cost_per_false_positive
            + exp_fn * a.cost_per_false_negative)
    curve = []
    for p in (0.1, 0.5, 1, 2, 5, 10, 20, 30, 50):
        pv, nv = _ppv_npv(sens, spec, p / 100)
        curve.append(PrevalencePoint(prevalence_pct=p, ppv_pct=_r(pv * 100, 1),
                                     npv_pct=_r(nv * 100, 2)))
    ins = [f"Sensitivity {sens * 100:.1f}% (95% CI {s_lo * 100:.1f}-{s_hi * 100:.1f}), "
           f"specificity {spec * 100:.1f}% ({c_lo * 100:.1f}-{c_hi * 100:.1f}) from {n} "
           "cases."]
    ins.append(f"At {prev * 100:.2g}% prevalence, a positive result is right "
               f"{ppv * 100:.0f}% of the time and a negative {npv * 100:.1f}%.")
    if ppv < 0.5:
        ins.append(f"Most positives are false alarms ({exp_fp:,.0f} per {m:,} screened vs "
                   f"{exp_tp:,.0f} true cases): use it as a rule-out or triage test with "
                   "confirmatory testing, or target a higher-risk population.")
    if lr_pos is not None and lr_pos >= 10:
        ins.append(f"LR+ {lr_pos:.1f}: a positive result strongly rules the condition in.")
    if lr_neg is not None and lr_neg <= 0.1:
        ins.append(f"LR- {lr_neg:.2f}: a negative result strongly rules it out.")
    if min(pos, neg) < 50:
        ins.append(f"Small validation set ({pos} positive, {neg} negative cases): the "
                   "intervals are wide; regulators usually expect larger, prospective "
                   "studies.")
    cpf = cost / exp_tp if exp_tp and cost else None
    if cpf:
        ins.append(f"Screening {m:,} costs about {cost:,.0f}, or {cpf:,.0f} per true case "
                   "found.")
    return DiagnosticOutput(
        sensitivity=Interval(value_pct=_r(sens * 100, 2), low_pct=_r(s_lo * 100, 2),
                             high_pct=_r(s_hi * 100, 2)),
        specificity=Interval(value_pct=_r(spec * 100, 2), low_pct=_r(c_lo * 100, 2),
                             high_pct=_r(c_hi * 100, 2)),
        accuracy_pct=_r((tp + tn) / n * 100, 2), study_prevalence_pct=_r(study_prev * 100, 2),
        prevalence_used_pct=_r(prev * 100, 3), ppv_pct=_r(ppv * 100, 2),
        npv_pct=_r(npv * 100, 3),
        positive_likelihood_ratio=_r(lr_pos, 2) if lr_pos is not None else None,
        negative_likelihood_ratio=_r(lr_neg, 3) if lr_neg is not None else None,
        diagnostic_odds_ratio=_r(dor, 1) if dor is not None else None,
        youden_index=_r(sens + spec - 1, 3), f1_score=_r(f1, 3),
        per_population={"true_positives": _r(exp_tp, 1), "false_positives": _r(exp_fp, 1),
                        "false_negatives": _r(exp_fn, 1), "true_negatives": _r(exp_tn, 1)},
        total_cost=_r(cost, 0), cost_per_case_found=_r(cpf, 0) if cpf else None,
        prevalence_curve=curve, insights=ins)


class DiagnosticTestEvaluatorTool(Tool[DiagnosticInput, DiagnosticOutput]):
    name = "diagnostic_test_evaluator"
    description = ("Evaluate a diagnostic, screening or quality-inspection test from its "
                   "confusion matrix: sensitivity and specificity with 95% Wilson "
                   "intervals, PPV and NPV at the target prevalence and across a prevalence "
                   "curve, likelihood ratios, Youden index, F1, and screening economics "
                   "(cost per case found).")
    input_model = DiagnosticInput
    output_model = DiagnosticOutput
    category = "life_sciences"

    async def run(self, args: DiagnosticInput, ctx: ToolContext) -> DiagnosticOutput:
        return evaluate_diagnostic(args)


# ===================================================================== nutrition label
_NUTRIENTS = ("energy_kcal", "fat_g", "saturated_fat_g", "trans_fat_g", "cholesterol_mg",
              "sodium_mg", "carbohydrate_g", "fiber_g", "sugars_g", "added_sugars_g",
              "protein_g")
# FDA daily values (21 CFR 101.9, 2016 rule) for adults and children 4+.
_DV = {"fat_g": 78, "saturated_fat_g": 20, "cholesterol_mg": 300, "sodium_mg": 2300,
       "carbohydrate_g": 275, "fiber_g": 28, "added_sugars_g": 50, "protein_g": 50}
_ALLERGENS = {
    "milk": ("milk", "butter", "cheese", "cream", "yogurt", "yoghurt", "whey", "casein",
             "ghee", "paneer"),
    "egg": ("egg", "mayonnaise", "meringue"),
    "fish": ("fish", "salmon", "tuna", "cod", "anchov", "sardine"),
    "shellfish": ("shrimp", "prawn", "crab", "lobster", "shellfish", "mussel", "oyster"),
    "tree nuts": ("almond", "cashew", "walnut", "pecan", "pistachio", "hazelnut",
                  "macadamia", "brazil nut"),
    "peanuts": ("peanut",),
    "wheat / gluten": ("wheat", "flour", "bread", "semolina", "pasta", "barley", "rye",
                       "couscous", "breadcrumb"),
    "soy": ("soy", "tofu", "edamame", "miso", "tempeh"),
    "sesame": ("sesame", "tahini"),
}


class NutrientsPer100g(ToolInput):
    energy_kcal: float = Field(ge=0, le=900, description="Energy, kcal per 100 g.")
    fat_g: float = Field(default=0, ge=0, le=100, description="Total fat, g per 100 g.")
    saturated_fat_g: float = Field(default=0, ge=0, le=100, description="Saturated fat, g.")
    trans_fat_g: float = Field(default=0, ge=0, le=100, description="Trans fat, g.")
    cholesterol_mg: float = Field(default=0, ge=0, le=5000, description="Cholesterol, mg.")
    sodium_mg: float = Field(default=0, ge=0, le=40000, description="Sodium, mg.")
    carbohydrate_g: float = Field(default=0, ge=0, le=100, description="Total "
                                                                       "carbohydrate, g.")
    fiber_g: float = Field(default=0, ge=0, le=100, description="Dietary fibre, g.")
    sugars_g: float = Field(default=0, ge=0, le=100, description="Total sugars, g.")
    added_sugars_g: float = Field(default=0, ge=0, le=100, description="Added sugars, g.")
    protein_g: float = Field(default=0, ge=0, le=100, description="Protein, g.")


class Ingredient(ToolInput):
    name: str = Field(min_length=1, max_length=80, description="Ingredient name.")
    grams: float = Field(gt=0, le=1e6, description="Amount in the recipe, grams.")
    per_100g: NutrientsPer100g = Field(description="Nutrients per 100 g of this ingredient "
                                                   "(from the supplier spec or a food "
                                                   "composition database).")
    cost_per_kg: float | None = Field(default=None, ge=0, le=1e6,
                                      description="Purchase cost per kg, optional.")
    allergens: list[str] = Field(default_factory=list, max_length=12,
                                 description="Allergens declared by the supplier, optional.")


class NutritionInput(ToolInput):
    recipe_name: str = Field(min_length=1, max_length=100, description="Product name.")
    ingredients: list[Ingredient] = Field(min_length=1, max_length=80,
                                          description="Recipe ingredients with nutrients.")
    servings: float = Field(gt=0, le=10000, description="Servings the recipe makes.")
    cooked_weight_g: float | None = Field(default=None, gt=0, le=1e7,
                                          description="Finished weight after cooking (water "
                                                      "loss), optional.")
    price_per_serving: float | None = Field(default=None, gt=0, le=1e6,
                                            description="Selling price per serving, "
                                                        "optional, for food-cost margin.")


class LabelLine(ToolOutput):
    nutrient: str
    per_serving: float
    label_value: str
    daily_value_pct: int | None
    per_100g: float


class NutritionOutput(ToolOutput):
    recipe_name: str
    serving_size_g: float
    us_label: list[LabelLine]
    eu_per_100g: dict[str, float]
    uk_traffic_lights: dict[str, Literal["green", "amber", "red"]]
    allergens: list[str]
    claims: list[str]
    cost_per_serving: float | None
    food_cost_pct: float | None
    insights: list[str]


def _fda_round(nutrient: str, v: float) -> str:
    if nutrient == "energy_kcal":
        return "0" if v < 5 else str(int(5 * round(v / 5))) if v <= 50 else \
            str(int(10 * round(v / 10)))
    if nutrient in ("fat_g", "saturated_fat_g", "trans_fat_g"):
        if v < 0.5:
            return "0g"
        return f"{round(v * 2) / 2:g}g" if v < 5 else f"{round(v):g}g"
    if nutrient == "cholesterol_mg":
        if v < 2:
            return "0mg"
        return "less than 5mg" if v <= 5 else f"{int(5 * round(v / 5))}mg"
    if nutrient == "sodium_mg":
        if v < 5:
            return "0mg"
        return f"{int(5 * round(v / 5))}mg" if v <= 140 else f"{int(10 * round(v / 10))}mg"
    if v < 0.5:
        return "0g"
    return "less than 1g" if v < 1 else f"{round(v):g}g"


_LABEL_NAMES = {"energy_kcal": "Calories", "fat_g": "Total fat",
                "saturated_fat_g": "Saturated fat", "trans_fat_g": "Trans fat",
                "cholesterol_mg": "Cholesterol", "sodium_mg": "Sodium",
                "carbohydrate_g": "Total carbohydrate", "fiber_g": "Dietary fiber",
                "sugars_g": "Total sugars", "added_sugars_g": "Added sugars",
                "protein_g": "Protein"}


def nutrition_label(a: NutritionInput) -> NutritionOutput:
    raw = sum(i.grams for i in a.ingredients)
    final = a.cooked_weight_g or raw
    totals = {k: 0.0 for k in _NUTRIENTS}
    for ing in a.ingredients:
        per = ing.per_100g.model_dump()
        for k in _NUTRIENTS:
            totals[k] += per[k] * ing.grams / 100
    serving = final / a.servings
    per_serv = {k: v / a.servings for k, v in totals.items()}
    per100 = {k: v / final * 100 for k, v in totals.items()}
    lines: list[LabelLine] = []
    for k in _NUTRIENTS:
        dv = _DV.get(k)
        lines.append(LabelLine(nutrient=_LABEL_NAMES[k], per_serving=_r(per_serv[k], 2),
                               label_value=_fda_round(k, per_serv[k]),
                               daily_value_pct=round(per_serv[k] / dv * 100) if dv else None,
                               per_100g=_r(per100[k], 2)))
    salt = per100["sodium_mg"] * 2.5 / 1000
    eu = {"energy_kj": _r(per100["energy_kcal"] * 4.184, 0),
          "energy_kcal": _r(per100["energy_kcal"], 0), "fat_g": _r(per100["fat_g"], 1),
          "saturates_g": _r(per100["saturated_fat_g"], 1),
          "carbohydrate_g": _r(per100["carbohydrate_g"], 1),
          "sugars_g": _r(per100["sugars_g"], 1), "fibre_g": _r(per100["fiber_g"], 1),
          "protein_g": _r(per100["protein_g"], 1), "salt_g": _r(salt, 2)}

    def light(v: float, low: float, high: float) -> Literal["green", "amber", "red"]:
        return "green" if v <= low else "red" if v > high else "amber"

    # UK FSA front-of-pack criteria for foods, per 100 g.
    uk = {"fat": light(per100["fat_g"], 3, 17.5),
          "saturates": light(per100["saturated_fat_g"], 1.5, 5),
          "sugars": light(per100["sugars_g"], 5, 22.5), "salt": light(salt, 0.3, 1.5)}
    found: set[str] = set()
    for ing in a.ingredients:
        nm = ing.name.lower()
        for allergen, words in _ALLERGENS.items():
            if any(w in nm for w in words):
                found.add(allergen)
        for decl in ing.allergens:
            found.add(decl.strip().lower())
    claims: list[str] = []
    if per_serv["fat_g"] < 0.5:
        claims.append("Fat free (US: <0.5 g per serving)")
    elif per_serv["fat_g"] <= 3:
        claims.append("Low fat (US: <=3 g per serving)")
    if per_serv["sodium_mg"] <= 140:
        claims.append("Low sodium (US: <=140 mg per serving)")
    if per_serv["fiber_g"] >= 5:
        claims.append("High fiber (US: >=5 g per serving)")
    elif per_serv["fiber_g"] >= 2.5:
        claims.append("Good source of fiber (US: >=2.5 g per serving)")
    if per_serv["protein_g"] >= 10:
        claims.append("High protein (US: >=20% DV per serving)")
    if per100["sugars_g"] <= 5:
        claims.append("Low sugar (EU: <=5 g per 100 g)")
    costed = [i for i in a.ingredients if i.cost_per_kg is not None]
    cps = (sum((i.cost_per_kg or 0) * i.grams / 1000 for i in costed) / a.servings
           if costed else None)
    fc = cps / a.price_per_serving * 100 if cps is not None and a.price_per_serving else None
    ins = [f"{a.recipe_name}: {a.servings:g} servings of {serving:.0f} g, "
           f"{_fda_round('energy_kcal', per_serv['energy_kcal'])} kcal each."]
    reds = [k for k, v in uk.items() if v == "red"]
    if reds:
        ins.append("UK traffic lights show red for " + ", ".join(reds)
                   + ": reformulate or expect a 'high in' signal on pack.")
    big = max(_DV, key=lambda k: per_serv[k] / _DV[k])
    if per_serv[big] / _DV[big] >= 0.2:
        ins.append(f"{_LABEL_NAMES[big]} is {per_serv[big] / _DV[big] * 100:.0f}% of the "
                   "daily value per serving (20%+ counts as high).")
    if found:
        ins.append("Declare allergens: " + ", ".join(sorted(found))
                   + ". Keyword detection is a prompt, not a substitute for supplier specs.")
    if costed and len(costed) < len(a.ingredients):
        ins.append(f"Cost covers {len(costed)} of {len(a.ingredients)} ingredients.")
    if fc is not None:
        ins.append(f"Food cost {fc:.0f}% of price"
                   + (": above the usual 25-35% target." if fc > 35 else "."))
    if a.cooked_weight_g and a.cooked_weight_g < raw:
        ins.append(f"Cooking loss {(1 - a.cooked_weight_g / raw) * 100:.0f}% is applied to "
                   "per-100 g values; nutrient losses in cooking are not modelled.")
    ins.append("Values are calculated from ingredient data; regulators accept calculation "
               "for most foods, but lab analysis is safer for claims.")
    return NutritionOutput(recipe_name=a.recipe_name, serving_size_g=_r(serving, 1),
                           us_label=lines, eu_per_100g=eu, uk_traffic_lights=uk,
                           allergens=sorted(found), claims=claims,
                           cost_per_serving=_r(cps, 2) if cps is not None else None,
                           food_cost_pct=_r(fc, 1) if fc is not None else None, insights=ins)


class NutritionLabelTool(Tool[NutritionInput, NutritionOutput]):
    name = "nutrition_label"
    description = ("Build a nutrition label from a recipe: per-serving nutrients with FDA "
                   "rounding and % daily values, EU per-100 g table with salt, UK "
                   "front-of-pack traffic lights, allergen detection, eligible nutrient "
                   "claims, cost per serving and food-cost %. For food and beverage "
                   "businesses.")
    input_model = NutritionInput
    output_model = NutritionOutput
    category = "life_sciences"

    async def run(self, args: NutritionInput, ctx: ToolContext) -> NutritionOutput:
        return nutrition_label(args)


# ========================================================================= crop planner
# Approximate nutrient uptake per tonne of harvested product (kg N, P2O5, K2O), average crop
# coefficient over the season (FAO-56 style) and season length. Rough agronomic averages.
_CROPS: dict[str, tuple[float, float, float, float, int]] = {
    "maize": (25, 10, 20, 1.0, 125),
    "wheat": (28, 11, 21, 0.85, 120),
    "rice": (20, 10, 25, 1.1, 120),
    "soybean": (0, 15, 30, 0.85, 110),
    "potato": (4, 1.6, 7, 0.9, 110),
    "tomato": (3, 1, 5, 0.85, 120),
    "cotton": (40, 15, 35, 0.85, 160),
}


class CropInput(ToolInput):
    crop: Literal["maize", "wheat", "rice", "soybean", "potato", "tomato", "cotton"] = Field(
        description="Crop.")
    area_ha: float = Field(gt=0, le=1e6, description="Planted area, hectares.")
    target_yield_t_ha: float = Field(gt=0, le=200, description="Target yield, tonnes per "
                                                               "hectare.")
    crop_price_per_t: float = Field(gt=0, le=1e6, description="Expected farm-gate price per "
                                                              "tonne.")
    soil_n_kg_ha: float = Field(default=0, ge=0, le=1000, description="Plant-available N "
                                "from the soil test, kg/ha.")
    soil_p2o5_kg_ha: float = Field(default=0, ge=0, le=1000, description="Available P2O5, "
                                   "kg/ha.")
    soil_k2o_kg_ha: float = Field(default=0, ge=0, le=2000, description="Available K2O, "
                                  "kg/ha.")
    n_efficiency_pct: float = Field(default=65, gt=10, le=100, description="Share of "
                                    "applied N the crop recovers, %.")
    et0_mm_day: float = Field(default=5, gt=0, le=15, description="Reference "
                              "evapotranspiration ET0, mm/day (from a local weather "
                              "station).")
    effective_rain_mm: float = Field(default=0, ge=0, le=5000, description="Effective "
                                     "rainfall over the season, mm.")
    irrigation_efficiency_pct: float = Field(default=75, gt=20, le=100, description="Drip "
                                             "~90, sprinkler ~75, flood ~50.")
    urea_price_per_kg: float = Field(default=0.5, ge=0, le=100, description="Urea (46% N) "
                                     "price per kg.")
    dap_price_per_kg: float = Field(default=0.7, ge=0, le=100, description="DAP (18-46-0) "
                                    "price per kg.")
    mop_price_per_kg: float = Field(default=0.45, ge=0, le=100, description="Muriate of "
                                    "potash (60% K2O) price per kg.")
    water_cost_per_m3: float = Field(default=0.05, ge=0, le=100, description="Irrigation "
                                     "water and pumping cost per m3.")
    other_costs_per_ha: float = Field(default=600, ge=0, le=1e6, description="Seed, "
                                      "protection, labour, machinery, land per hectare.")
    nutrient_uptake_per_t: list[float] | None = Field(
        default=None, min_length=3, max_length=3,
        description="Optional override: kg N, P2O5, K2O taken up per tonne of yield.")


class FertiliserLine(ToolOutput):
    product: str
    kg_per_ha: float
    total_kg: float
    cost: float


class CropOutput(ToolOutput):
    crop: str
    nutrient_need_kg_ha: dict[str, float]
    fertiliser_plan: list[FertiliserLine]
    crop_water_need_mm: float
    irrigation_need_mm: float
    irrigation_m3: float
    revenue: float
    costs: dict[str, float]
    margin: float
    margin_per_ha: float
    break_even_yield_t_ha: float
    price_sensitivity: dict[str, float]
    insights: list[str]


def plan_crop(a: CropInput) -> CropOutput:
    n_t, p_t, k_t, kc, days = _CROPS[a.crop]
    if a.nutrient_uptake_per_t:
        n_t, p_t, k_t = a.nutrient_uptake_per_t
    y = a.target_yield_t_ha
    n_need = max(0.0, n_t * y - a.soil_n_kg_ha) / (a.n_efficiency_pct / 100)
    p_need = max(0.0, p_t * y - a.soil_p2o5_kg_ha)
    k_need = max(0.0, k_t * y - a.soil_k2o_kg_ha)
    dap = p_need / 0.46
    n_from_dap = dap * 0.18
    urea = max(0.0, n_need - n_from_dap) / 0.46
    mop = k_need / 0.60
    plan = [FertiliserLine(product=p, kg_per_ha=_r(kg, 1), total_kg=_r(kg * a.area_ha, 0),
                           cost=_r(kg * a.area_ha * price, 0))
            for p, kg, price in (("DAP 18-46-0", dap, a.dap_price_per_kg),
                                 ("Urea 46-0-0", urea, a.urea_price_per_kg),
                                 ("Muriate of potash 0-0-60", mop, a.mop_price_per_kg))
            if kg > 0]
    etc = kc * a.et0_mm_day * days
    irr = max(0.0, etc - a.effective_rain_mm) / (a.irrigation_efficiency_pct / 100)
    m3 = irr * 10 * a.area_ha
    revenue = y * a.area_ha * a.crop_price_per_t
    costs = {"fertiliser": sum(f.cost for f in plan), "water": m3 * a.water_cost_per_m3,
             "other": a.other_costs_per_ha * a.area_ha}
    total = sum(costs.values())
    margin = revenue - total
    be = total / (a.area_ha * a.crop_price_per_t)
    sens = {f"price {s:+d}%": _r(revenue * (1 + s / 100) - total, 0) for s in (-20, -10, 10)}
    ins = [f"{a.area_ha:g} ha of {a.crop} at {y:g} t/ha: revenue {revenue:,.0f}, costs "
           f"{total:,.0f}, margin {margin:,.0f} ({margin / a.area_ha:,.0f}/ha)."]
    ins.append(f"Break-even yield {be:.2f} t/ha ({be / y * 100:.0f}% of target).")
    if a.crop == "soybean":
        ins.append("Soybean fixes its own nitrogen with rhizobia: inoculate seed instead of "
                   "applying N.")
    ins.append(f"Crop water need about {etc:.0f} mm (Kc {kc} x ET0 {a.et0_mm_day:g} x "
               f"{days} days); irrigate {irr:.0f} mm gross after rain, {m3:,.0f} m3.")
    if a.irrigation_efficiency_pct < 70 and m3:
        drip = max(0.0, etc - a.effective_rain_mm) / 0.9 * 10 * a.area_ha
        ins.append(f"Drip irrigation would cut water to about {drip:,.0f} m3 "
                   f"({(1 - drip / m3) * 100:.0f}% less).")
    if margin < 0:
        ins.append("Negative margin at this price: check contracts, hedge, or switch crop.")
    ins.append("Uptake values and Kc are regional averages; follow your soil lab and local "
               "extension service for real rates and split applications.")
    return CropOutput(crop=a.crop,
                      nutrient_need_kg_ha={"N": _r(n_need, 1), "P2O5": _r(p_need, 1),
                                           "K2O": _r(k_need, 1)},
                      fertiliser_plan=plan, crop_water_need_mm=_r(etc, 0),
                      irrigation_need_mm=_r(irr, 0), irrigation_m3=_r(m3, 0),
                      revenue=_r(revenue, 0), costs={k: _r(v, 0) for k, v in costs.items()},
                      margin=_r(margin, 0), margin_per_ha=_r(margin / a.area_ha, 0),
                      break_even_yield_t_ha=_r(be, 2), price_sensitivity=sens,
                      insights=[i for i in ins if i])


class CropPlannerTool(Tool[CropInput, CropOutput]):
    name = "crop_planner"
    description = ("Agritech planner for a field or farm: nutrient budget from target yield "
                   "and soil test turned into DAP, urea and potash quantities and cost, "
                   "FAO-56 crop water need and irrigation volume, revenue, margin per "
                   "hectare, break-even yield and price sensitivity.")
    input_model = CropInput
    output_model = CropOutput
    category = "life_sciences"

    async def run(self, args: CropInput, ctx: ToolContext) -> CropOutput:
        return plan_crop(args)


# ==================================================================== survival analysis
class SurvivalRecord(ToolInput):
    group: str = Field(default="all", min_length=1, max_length=60,
                       description="Group or arm label.")
    time: float = Field(ge=0, le=1e7, description="Follow-up time until the event or "
                                                  "censoring (days, months...).")
    event: bool = Field(description="True if the event happened (death, churn, failure); "
                                    "false if censored (still fine at last follow-up).")


class SurvivalInput(ToolInput):
    records: list[SurvivalRecord] = Field(min_length=2, max_length=20000,
                                          description="One row per subject.")
    time_points: list[float] = Field(default_factory=list, max_length=12,
                                     description="Times at which to report survival, "
                                                 "e.g. [6, 12, 24].")
    time_unit: str = Field(default="months", max_length=20, description="Unit label.")


class CurvePoint(ToolOutput):
    time: float
    survival_pct: float
    at_risk: int


class SurvivalAt(ToolOutput):
    time: float
    survival_pct: float
    low_pct: float
    high_pct: float


class GroupSurvival(ToolOutput):
    group: str
    subjects: int
    events: int
    censored: int
    median_time: float | None
    survival_at: list[SurvivalAt]
    curve: list[CurvePoint]
    observed_events: float
    expected_events: float


class SurvivalOutput(ToolOutput):
    groups: list[GroupSurvival]
    log_rank_chi2: float | None
    log_rank_p_value: float | None
    hazard_ratio: float | None
    hazard_ratio_groups: list[str]
    insights: list[str]


def _km(times: list[float], events: list[bool]) -> tuple[list[tuple[float, float, int, float]],
                                                         float | None]:
    """Kaplan-Meier steps (time, S, at risk, Greenwood var sum) and median."""
    pairs = sorted(zip(times, events, strict=True))
    n = len(pairs)
    s = 1.0
    gw = 0.0
    steps = [(0.0, 1.0, n, 0.0)]
    i = 0
    median = None
    while i < n:
        t = pairs[i][0]
        d = c = 0
        while i < n and pairs[i][0] == t:
            if pairs[i][1]:
                d += 1
            else:
                c += 1
            i += 1
        at_risk = n - (i - d - c)
        if d:
            s *= 1 - d / at_risk
            if at_risk > d:
                gw += d / (at_risk * (at_risk - d))
            steps.append((t, s, at_risk, gw))
            if median is None and s <= 0.5:
                median = t
    return steps, median


def survival_analysis(a: SurvivalInput) -> SurvivalOutput:
    groups: dict[str, list[SurvivalRecord]] = defaultdict(list)
    for r in a.records:
        groups[r.group].append(r)
    if len(groups) > 10:
        raise ToolError("At most 10 groups.", code="invalid_arguments")
    names = sorted(groups)
    # log-rank over all distinct event times
    event_times = sorted({r.time for r in a.records if r.event})
    k = len(names)
    obs = np.zeros(k)
    exp = np.zeros(k)
    var = np.zeros((k, k))
    for t in event_times:
        n_i = np.array([sum(1 for r in groups[g] if r.time >= t) for g in names], float)
        d_i = np.array([sum(1 for r in groups[g] if r.time == t and r.event) for g in names],
                       float)
        n, d = n_i.sum(), d_i.sum()
        if n <= 0:
            continue
        obs += d_i
        exp += d * n_i / n
        if n > 1:
            f = d * (n - d) / (n * n * (n - 1))
            var += f * (np.diag(n_i * n) - np.outer(n_i, n_i))
    chi2 = p = hr = None
    if k >= 2 and event_times:
        diff = (obs - exp)[:-1]
        v = var[:-1, :-1]
        try:
            chi2 = float(diff @ np.linalg.solve(v, diff))
            p = chi2_sf(chi2, k - 1)
        except np.linalg.LinAlgError:
            chi2 = p = None
        if k == 2 and exp[0] > 0 and exp[1] > 0 and obs[1] > 0:
            hr = float((obs[0] / exp[0]) / (obs[1] / exp[1]))
    rows: list[GroupSurvival] = []
    for gi, g in enumerate(names):
        rec = groups[g]
        steps, med = _km([r.time for r in rec], [r.event for r in rec])
        at: list[SurvivalAt] = []
        for tp in a.time_points:
            st = max((s for s in steps if s[0] <= tp), key=lambda s: s[0])
            sv, gw = st[1], st[3]
            if 0 < sv < 1 and gw > 0:
                # log-log interval, stays in (0, 1)
                se = math.sqrt(gw) / abs(math.log(sv))
                lo = sv ** math.exp(1.96 * se)
                hi = sv ** math.exp(-1.96 * se)
            else:
                lo = hi = sv
            at.append(SurvivalAt(time=tp, survival_pct=_r(sv * 100, 1),
                                 low_pct=_r(lo * 100, 1), high_pct=_r(hi * 100, 1)))
        step = max(1, len(steps) // 60)
        curve = [CurvePoint(time=_r(t, 3), survival_pct=_r(sv * 100, 2), at_risk=nr)
                 for t, sv, nr, _ in steps[::step]]
        if steps[-1][0] != curve[-1].time:
            t, sv, nr, _ = steps[-1]
            curve.append(CurvePoint(time=_r(t, 3), survival_pct=_r(sv * 100, 2), at_risk=nr))
        ev = sum(1 for r in rec if r.event)
        rows.append(GroupSurvival(group=g, subjects=len(rec), events=ev,
                                  censored=len(rec) - ev, median_time=med, survival_at=at,
                                  curve=curve, observed_events=_r(float(obs[gi]), 1),
                                  expected_events=_r(float(exp[gi]), 2)))
    u = a.time_unit
    ins = []
    for row in rows:
        med_txt = (f"median {row.median_time:g} {u}" if row.median_time is not None
                   else "median not reached")
        ins.append(f"{row.group}: {row.subjects} subjects, {row.events} events, {med_txt}.")
    if p is not None:
        verdict = ("a statistically significant difference" if p < 0.05
                   else "no significant difference")
        ins.append(f"Log-rank chi2 {chi2:.2f}, p = {p:.4f}: {verdict} between groups.")
    if hr is not None:
        ins.append(f"Hazard ratio {names[0]} vs {names[1]} about {hr:.2f} "
                   f"({'lower' if hr < 1 else 'higher'} event rate in {names[0]}); "
                   "O/E estimate, use Cox regression for adjusted effects.")
    if any(row.censored / row.subjects > 0.5 for row in rows):
        ins.append("Over half the subjects in some group are censored: late-time estimates "
                   "are uncertain.")
    return SurvivalOutput(groups=rows, log_rank_chi2=_r(chi2, 3) if chi2 is not None else None,
                          log_rank_p_value=_r(p, 5) if p is not None else None,
                          hazard_ratio=_r(hr, 3) if hr is not None else None,
                          hazard_ratio_groups=names[:2] if hr is not None else [],
                          insights=ins)


class SurvivalAnalysisTool(Tool[SurvivalInput, SurvivalOutput]):
    name = "survival_analysis"
    description = ("Time-to-event analysis for patients, customers or equipment: "
                   "Kaplan-Meier curves per group with censoring, median time, survival at "
                   "chosen times with 95% intervals, log-rank test across groups and an "
                   "observed/expected hazard ratio. Works for clinical outcomes, customer "
                   "churn and failure data.")
    input_model = SurvivalInput
    output_model = SurvivalOutput
    category = "life_sciences"

    async def run(self, args: SurvivalInput, ctx: ToolContext) -> SurvivalOutput:
        return survival_analysis(args)
